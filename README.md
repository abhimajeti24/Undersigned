# Undersigned

Upload a lease or a job offer and see which clauses could hurt you, each with the exact words from the contract.

![A finding about the deposit on the right, and the clause it comes from highlighted in the lease on the left](docs/images/review.webp)

It checks a contract against a list (13 checks for leases, 15 for job offers), answers questions, compares two versions and puts the dates into your calendar. It also runs as a separate [MCP](https://modelcontextprotocol.io) server, so that AI apps can use your reviewed contracts.

> **Status, December 2026.** Everything below is built and tested, but not yet deployed. The language model has so far been replaced by a stand-in in all tests. See [what is missing](#what-is-missing).

## Three things that are different

1. **Code checks every quote, not the AI.** The model has to name the passage and copy the words. An ordinary function then looks for them in the original text. If they are not there after a second attempt, you don't get to see the answer. [quotes.py](src/contracts/quotes.py), [ask.py](src/contracts/ask.py)
2. **"That isn't in your contract" is only said after reading all of it.** Finding nothing in a search proves nothing. So the app reads the whole contract before it gives this answer. [ask.py](src/contracts/ask.py)
3. **The database keeps people apart, not the code of the app.** Row-level security in Postgres hides other people's rows even if a query forgets the filter. The tests check every table. [001_init.sql](migrations/001_init.sql), [test_db.py](tests/test_db.py)

## Measured

Search on [LegalBench-RAG](https://arxiv.org/abs/2408.10343) (mini): 776 questions over 72 legal documents. Recall says how much of the right passage was found when every method may return the same 8,000 characters.

| Method | All documents at once | 95% range | Within the right document |
|---|---|---|---|
| Fixed pieces of 500 characters | 26% | 24 to 29% | 54% |
| Split at clauses | 35% | 32 to 38% | 57% |
| **Clauses with the document's name** (used) | **54%** | 51 to 57% | **60%** |
| The same, plus keyword search | 46% | 42 to 48% | 60% |
| The same, plus keywords and reranking | 50% | 47 to 52% | 55% |

Hybrid search and reranking are standard advice. Here both made results worse, so the app uses neither. The reason, as far as we can tell: keyword search alone was much weaker (33%), and rank fusion counts both lists equally.

What these numbers do **not** say: the benchmark has business contracts and privacy policies, not leases. The app only searches within one contract, so the right-hand column is closer to its use. And search quality is not answer quality. That is measured separately and still open.

Reproduce it without an API key. The first run downloads about 300 MB. We used a graphics chip, and on a processor alone it takes much longer:

```bash
uv run python evals/retrieval.py
```

## How it works

```mermaid
flowchart LR
  P[PDF] --> T[Text with positions] --> C[Clauses] --> V[(Postgres + pgvector)]
  Q[Question] --> S[Search] --> M[Claude]
  V --> S
  M --> K{Quote in the text?}
  K -- yes --> A[Answer with highlight]
  K -- no --> R[One more attempt] --> K2{Quote in the text?}
  K2 -- yes --> A
  K2 -- no --> N[Answer withheld]
  M -- not enough found --> W[Read the whole contract] --> K
```

| Part | Built with |
|---|---|
| Website and API | FastAPI, server-sent events. [web.py](src/contracts/web.py) |
| Review with a pause for your decisions | LangGraph, state saved in Postgres. [review.py](src/contracts/review.py) |
| Model | Claude through the official SDK, structured output, prompt caching. [model.py](src/contracts/model.py) |
| Search | `bge-small-en-v1.5` on the server's own processor. No contract text goes to a second provider. [search.py](src/contracts/search.py) |
| Data | Neon Postgres with pgvector and row-level security. [db.py](src/contracts/db.py) |
| Sign-in | WorkOS AuthKit. [auth.py](src/contracts/auth.py) |
| MCP server | Five read-only tools, sessionless, OAuth. [mcp_server.py](src/contracts/mcp_server.py) |
| Interface | React without a UI library. The landing page shows the sample lease in Three.js, with GSAP, Lenis and one picture rendered in Blender. [web](web), [look](DESIGN.md) |

## Run it yourself

You need [uv](https://docs.astral.sh/uv/), Node 22 with [pnpm](https://pnpm.io), and a Postgres database with pgvector. A free [Neon](https://neon.com) project works. Use its direct address, without `-pooler`.

```bash
uv sync
cd web && pnpm install && pnpm build && cd ..

# Create the tables. The first run prints the app's own DATABASE_URL, with fewer rights than the owner.
OWNER_DATABASE_URL=postgresql://... uv run python -m contracts.db
export DATABASE_URL=postgresql://contract_app:...
```

**Without an AI key.** Everything is real except the model, whose answers are prepared for the sample lease:

```bash
uv run python scripts/run_without_ai.py
```

Open <http://localhost:8000> and upload `web/public/sample/lease-v1.pdf`. At <http://localhost:8000/sample> there is a finished review to look at, without signing in.

**With Claude:**

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
DEV_LOGIN=1 uv run python -m contracts.web
```

`DEV_LOGIN=1` signs you in without a password. It refuses to start on anything but your own computer.

**As an MCP server on your computer.** Claude Code, for example, connects like this. Use the full path to Python:

```bash
claude mcp add undersigned --env DATABASE_URL=postgresql://... -- /full/path/.venv/bin/python -m contracts.mcp_server --local
```

Then ask: "Which contracts do I have, and what did the review find?"

### Tests

```bash
export TEST_OWNER_DATABASE_URL=postgresql://...   # a separate database, not the one you use
export TEST_DATABASE_URL=...                      # the address that contracts.db prints for it
uv run pytest -n 6
```

Tests of the live model cost money and never start by themselves. The list is at the top of [evals/run.py](evals/run.py):

```bash
uv run python evals/run.py answers --limit 5    # a cheap first look
uv run python evals/run.py answers              # 60 development questions. 40 more are locked away
uv run python evals/run.py answers --whole      # the same without search: is search worth it at all?
uv run python evals/run.py review
uv run python evals/run.py attacks              # 20 contracts and questions with hidden instructions
```

## Deploy

One container image runs both programs. The commands are for Google Cloud Run.

<details>
<summary>Website</summary>

1. Create the tables in the production database as above.
2. In WorkOS, add `https://YOUR-ADDRESS/auth/callback` as a redirect address.
3. Store `database-url`, `session-secret` (at least 32 random characters), `anthropic-key` and `workos-key` in Secret Manager.
4. Deploy:

```bash
gcloud run deploy undersigned --source . --region asia-southeast1 \
  --memory 1Gi --cpu 1 --cpu-boost --timeout 900 --max-instances 3 --allow-unauthenticated \
  --set-env-vars PUBLIC_URL=https://YOUR-ADDRESS,ALLOWED_HOSTS=YOUR-ADDRESS,WORKOS_CLIENT_ID=... \
  --set-secrets DATABASE_URL=database-url:1,SESSION_SECRET=session-secret:1,ANTHROPIC_API_KEY=anthropic-key:1,WORKOS_API_KEY=workos-key:1
```

| Variable | Default | Meaning |
|---|---|---|
| `USER_DAILY_LIMIT` | 60 | Credits per person and day |
| `APP_DAILY_LIMIT` | 600 | Credits for everyone together, so the bill has a ceiling |
| `DATABASE_CONNECTIONS` | 10 | For each container |
| `MODEL` | `claude-opus-5-6` | Measure again after changing it |

Also set a monthly spending limit with the model provider. It is the only one that no mistake of ours can get around.

</details>

<details>
<summary>MCP server</summary>

1. In WorkOS, create the permission `contracts:read` and add it to the default scopes for MCP under Connect, Configuration.
2. Register the server's exact address, such as `https://MCP-ADDRESS/mcp`, as a resource indicator. It must match `MCP_URL` to the character, including a slash at the end.
3. Deploy the same image with another command:

```bash
gcloud run deploy undersigned-mcp --image IMAGE --region asia-southeast1 --allow-unauthenticated \
  --command python --args=-m,contracts.mcp_server \
  --set-env-vars MCP_URL=https://MCP-ADDRESS/mcp,AUTHKIT_DOMAIN=https://YOURS.authkit.app,PUBLIC_URL=https://YOUR-ADDRESS \
  --set-secrets DATABASE_URL=database-url:1
```

4. Check that `curl -i -X POST https://MCP-ADDRESS/mcp` answers 401 with a `www-authenticate` header. Then connect: `claude mcp add --transport http undersigned https://MCP-ADDRESS/mcp`

It gets neither the model key nor the session secret, because it needs neither.

</details>

## What is missing

- **Not yet run against the live model.** So there are no figures for the quality of answers, reviews or resistance to hidden instructions. The tests for them are ready.
- **The 100 test questions were written with an AI** and have not been approved by a person yet. The evaluation prints this with each result.
- **Not yet tried in reality:** signing in through WorkOS, the MCP server with an AI app, the container image, the workflow for the live model tests, and a screen reader.
- **Scans are rejected**, with an explanation. There is no text recognition.
- **English only.** Search and checklists are made for English contracts.
- **A review runs within the web request.** This limits how many can run at once. Beyond that, reviews need a queue and separate workers.
- **It is not legal advice.** The app points out clauses. It doesn't know the law of your country.

## License

[MIT](LICENSE)
