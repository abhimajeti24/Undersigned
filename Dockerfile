# One image for both programs. It starts the website. For the MCP server, replace the command with:
#   python -m contracts.mcp_server
FROM node:22-slim AS web
WORKDIR /web
ENV CI=true
RUN corepack enable
COPY web/package.json web/pnpm-lock.yaml web/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY web ./
RUN pnpm build

FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim
WORKDIR /app
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 MODEL_CACHE=/app/.models HOST=0.0.0.0
ENV PATH="/app/.venv/bin:$PATH"
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --locked --no-dev
# Put the search model inside the image, so a new copy of the app does not download it on start.
RUN python -c "from contracts import search; search.embed_query('ready')"
COPY checklists ./checklists
COPY migrations ./migrations
COPY --from=web /web/dist ./web/dist
RUN useradd --no-create-home app
USER app
CMD ["python", "-m", "contracts.web"]
