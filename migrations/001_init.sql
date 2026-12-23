-- Every table with user data has row-level security. The app connects as contract_app, which does not
-- own the tables and cannot skip the policies, so a query that forgets to filter by user returns
-- nothing instead of someone else's contract. The current user is the app.user setting.
--
-- LangGraph's own tables are created before this file runs (see db.migrate).

create extension if not exists vector;

create table users (
    id text primary key check (id <> ''),
    created_at timestamptz not null default now()
);

create table contracts (
    id uuid primary key default gen_random_uuid(),
    owner text not null references users on delete cascade,
    name text not null check (length(name) between 1 and 200),
    kind text,
    text text not null,
    pages jsonb not null,      -- for each page: start and end in text, width and height
    pdf bytea not null,
    timeline jsonb,            -- dates and rules found in the text, with the reader's corrections
    created_at timestamptz not null default now()
);
create index on contracts (owner, created_at desc);

create table chunks (
    contract_id uuid not null references contracts on delete cascade,
    n int not null,
    start_at int not null,
    end_at int not null check (end_at > start_at),
    embedding vector(384) not null,
    primary key (contract_id, n)
    -- No vector index on purpose. A search looks at one contract, so an exact scan is fast and complete.
);

-- One review is one LangGraph thread with the same id.
create table reviews (
    id uuid primary key default gen_random_uuid(),
    contract_id uuid not null references contracts on delete cascade,
    stage text not null default 'working'
        check (stage in ('working', 'kind', 'decisions', 'done', 'failed')),
    guess text,
    kind text,
    findings jsonb not null default '[]',
    decisions jsonb not null default '{}',
    problem text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create index on reviews (contract_id, created_at desc);

-- Only dates the reader approved.
create table deadlines (
    id uuid primary key default gen_random_uuid(),
    contract_id uuid not null references contracts on delete cascade,
    label text not null,
    day date not null,
    note text not null default '',
    start_at int,
    end_at int
);
create index on deadlines (contract_id, day);

create table comparisons (
    old_id uuid not null references contracts on delete cascade,
    new_id uuid not null references contracts on delete cascade,
    explanations jsonb not null,
    primary key (old_id, new_id)
);
create index on comparisons (new_id);

-- How much model work each user started today. It is not linked to users, because otherwise deleting
-- an account and signing in again would reset the limit. Rows are dropped after a day.
create table usage (
    owner text not null,
    day date not null default current_date,
    used int not null,
    primary key (owner, day)
);

alter table users enable row level security;
alter table contracts enable row level security;
alter table chunks enable row level security;
alter table reviews enable row level security;
alter table deadlines enable row level security;
alter table comparisons enable row level security;
alter table usage enable row level security;
alter table checkpoints enable row level security;
alter table checkpoint_blobs enable row level security;
alter table checkpoint_writes enable row level security;

create policy own on users to contract_app
    using (id = (select current_setting('app.user', true)));
create policy own on contracts to contract_app
    using (owner = (select current_setting('app.user', true)));

-- These look at contracts, where the policy above applies again, so only your own are visible.
create policy own on chunks to contract_app
    using (exists (select 1 from contracts c where c.id = contract_id));
create policy own on reviews to contract_app
    using (exists (select 1 from contracts c where c.id = contract_id));
create policy own on deadlines to contract_app
    using (exists (select 1 from contracts c where c.id = contract_id));
create policy own on comparisons to contract_app
    using (exists (select 1 from contracts c where c.id = old_id)
       and exists (select 1 from contracts c where c.id = new_id));
create policy own on checkpoints to contract_app
    using (exists (select 1 from reviews r where r.id::text = thread_id));
create policy own on checkpoint_blobs to contract_app
    using (exists (select 1 from reviews r where r.id::text = thread_id));
create policy own on checkpoint_writes to contract_app
    using (exists (select 1 from reviews r where r.id::text = thread_id));

grant usage on schema public to contract_app;
grant select, insert, update, delete on
    users, contracts, chunks, reviews, deadlines, comparisons,
    checkpoints, checkpoint_blobs, checkpoint_writes
    to contract_app;
grant select on checkpoint_migrations to contract_app;
-- usage has no policy and no grant, so the app can only reach it through take_credit.

-- Saved agent state goes when its review goes, whichever way the review was deleted.
create function forget_thread() returns trigger
    language plpgsql security definer set search_path = pg_catalog, public as $$
begin
    delete from checkpoints where thread_id = old.id::text;
    delete from checkpoint_blobs where thread_id = old.id::text;
    delete from checkpoint_writes where thread_id = old.id::text;
    return null;
end $$;
create trigger forget_thread after delete on reviews
    for each row execute function forget_thread();

-- Reserve some of today's allowance. False means the user or the whole app has reached the limit.
create function take_credit(amount int, user_limit int, app_limit int) returns boolean
    language plpgsql security definer set search_path = pg_catalog, public as $$
declare
    who text := current_setting('app.user', true);
begin
    if coalesce(who, '') = '' or amount < 1 then
        return false;
    end if;
    perform pg_advisory_xact_lock(hashtext('take_credit'));
    delete from usage where day < current_date;
    if (select coalesce(sum(used), 0) from usage where owner = who) + amount > user_limit
        or (select coalesce(sum(used), 0) from usage) + amount > app_limit then
        return false;
    end if;
    insert into usage (owner, used) values (who, amount)
        on conflict (owner, day) do update set used = usage.used + amount;
    return true;
end $$;
revoke all on function take_credit from public;
grant execute on function take_credit to contract_app;
revoke all on function forget_thread from public;
