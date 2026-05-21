# Policy MCP Server

FastMCP server for internal/demo RAG over company policy, procedure, guideline, and form Markdown files under `rag-data-test/md`.

## Tools

- `search_policy`: semantic search over indexed Markdown chunks with department/document type/source filters.
- `list_policy_filters`: lists discovered departments, document types, source types, and status counts.
- `get_policy_document`: returns indexed metadata and chunks for one exact source path.

## Run

When running from the command line, the server loads dotenv values from:

1. `POLICY_ENV_FILE` or `ENV_FILE` if set
2. `.env` in the current working directory
3. `.env` in `policy-mcp-server`
4. `.env` in the LibreChat repo root

Exported shell variables override values from dotenv files.

The Docker service runs FastMCP with Streamable HTTP:

```bash
docker compose up -d qdrant policy-mcp-server
```

LibreChat can point to the local server:

```yaml
mcpServers:
  company-policy:
    type: streamable-http
    url: http://localhost:8002/mcp
```

When LibreChat runs inside the same compose network, use:

```yaml
mcpServers:
  company-policy:
    type: streamable-http
    url: http://policy-mcp-server:8002/mcp
```

Health check:

```bash
docker compose exec policy-mcp-server python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:8002/health').read().decode())"
```

## Ingest Markdown Data

The ingestion script reads local Markdown, chunks it, embeds it, and upserts points into Qdrant.

```bash
PYTHONPATH=policy-mcp-server/src DRY_RUN=1 python -m policy_mcp_server.ingest
PYTHONPATH=policy-mcp-server/src python -m policy_mcp_server.ingest
```

Use a specific dotenv file:

```bash
POLICY_ENV_FILE=/Users/teq-namle/SourceCode/01_SUN/LibreChat/.env python -m policy_mcp_server.ingest
```

Defaults:

- Data dir: `rag-data-test/md`
- Collection: `librechat_shared_kb`
- Entity ID: `company-policy`
- Chunk size: `512` words
- Min content length: `200` chars

Useful overrides:

```bash
POLICY_DATA_DIR=/Users/teq-namle/SourceCode/01_SUN/LibreChat/rag-data-test/md \
MAX_FILES=20 \
DRY_RUN=1 \
PYTHONPATH=policy-mcp-server/src python -m policy_mcp_server.ingest
```
