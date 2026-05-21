# BCTC MCP Server

FastMCP server for internal/demo RAG over Vietnamese annual financial report OCR data from `tinixai/ocr_annual_financials`.

The dataset is listed as CC BY-NC 4.0, so this pilot is intended for non-commercial internal/demo use.

## Tools

- `search_bctc`: semantic search over indexed OCR chunks with ticker/year/report filters.
- `analyze_bctc`: returns an evidence pack grouped by financial topics for one ticker/year.
- `extract_bctc_metrics`: extracts core financial metrics with citations and confidence.
- `compare_bctc`: compares one ticker across years or multiple tickers in one year.

## Run

When running from the command line, the server loads dotenv values from:

1. `BCTC_ENV_FILE` or `ENV_FILE` if set
2. `.env` in the current working directory
3. `.env` in `bctc-mcp-server`
4. `.env` in the LibreChat repo root

Exported shell variables override values from dotenv files.

The Docker service runs FastMCP with Streamable HTTP:

```bash
docker compose up -d qdrant bctc-mcp-server
```

LibreChat should point to:

```yaml
mcpServers:
  bctc-financial:
    type: streamable-http
    url: http://bctc-mcp-server:8001/mcp
```

Health check:

```bash
docker compose exec bctc-mcp-server python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:8001/health').read().decode())"
```

When running in the default compose network, the service is internal-only and does not expose a host port.

## Ingest Pilot Data

The ingestion script downloads selected OCR TXT files from Hugging Face, chunks them, embeds them, and upserts points into Qdrant.

```bash
cd bctc-mcp-server
DRY_RUN=1 python -m bctc_mcp_server.ingest
python -m bctc_mcp_server.ingest
```

Use a specific dotenv file:

```bash
BCTC_ENV_FILE=/Users/teq-namle/SourceCode/01_SUN/LibreChat/.env python -m bctc_mcp_server.ingest
```

Defaults:

- Dataset: `tinixai/ocr_annual_financials`
- Tickers: `FPT,HPG,VCB,TCB,MWG`
- Years: `2022,2023,2024,2025`
- Collection: `librechat_shared_kb`
- Entity ID: `bctc-financial`

Useful overrides:

```bash
TICKERS=FPT,MWG YEARS=2023,2024 MAX_FILES=5 python -m bctc_mcp_server.ingest
```
