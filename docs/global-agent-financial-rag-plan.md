# Global Agent Financial RAG Pilot

> Status: Ready for implementation  
> Dataset: `tinixai/ocr_annual_financials`  
> Scope: internal/demo pilot only

## Summary

- Build a LibreChat Global Agent that uses RAG over `tinixai/ocr_annual_financials` for Vietnamese company/report lookup.
- Pilot scope: `FPT`, `HPG`, `VCB`, `TCB`, `MWG`, years `2022-2025`.
- Dataset use is internal/demo only because Hugging Face lists the dataset as `CC BY-NC 4.0`.
- Admin creates and shares the Agent manually in LibreChat UI; implementation receives `AGENT_ID`.
- TXT OCR files are preferred over PDFs to keep pilot ingestion fast and cheap.

## Design

- Add an offline script, `scripts/ingest_hf_financial_rag.py`, that:
  - Reads env/config for `AGENT_ID`, Mongo URI, Qdrant URL/API key, embedding settings, tickers, and years.
  - Uses Hugging Face tree/resolve APIs to fetch `ocr_results/{ticker}/{year}/**/*_extracted.txt`.
  - Creates deterministic `file_id` values from dataset paths.
  - Chunks OCR text around 512 tokens and prepends ticker/year/report/source metadata before embedding.
  - Upserts vectors into Qdrant collection `librechat_shared_kb` with `entity_id=AGENT_ID`.
  - Upserts Mongo `File` records with `embedded=true`, `source=vectordb`, `context=agents`, and owner set to the Agent author.
  - Updates the Agent's `tool_resources.file_search.file_ids` idempotently.
- Do not change LibreChat chat runtime or `file_search` flow for the pilot.
- Include Qdrant payload metadata: `ticker`, `year`, `report_name`, `source_path`, `source`, `chunk_index`, and `text`.

## Operator Runbook

1. Admin creates and shares the Global Agent in LibreChat UI, then copies its `agent_id`.
2. Run a dry-run discovery:

```bash
AGENT_ID=agent_xxx DRY_RUN=1 MAX_FILES=5 python3 scripts/ingest_hf_financial_rag.py
```

3. Run the pilot ingest after confirming Mongo, Qdrant, and embedding env values:

```bash
AGENT_ID=agent_xxx \
MONGO_URI=mongodb://localhost:27017/LibreChat \
QDRANT_URL=http://localhost:6333 \
AZURE_OPENAI_ENDPOINT=https://<resource>.openai.azure.com/ \
RAG_OPENAI_API_KEY=<key> \
OPENAI_API_VERSION=2025-04-01-preview \
python3 scripts/ingest_hf_financial_rag.py
```

4. Optional overrides: `TICKERS=FPT,HPG`, `YEARS=2023,2024`, `MAX_FILES=10`, `CHUNK_TOKENS=512`, `MIN_CHARS=200`.

The script loads `.env` by default before reading config. Set `ENV_FILE=/path/to/.env` to use another file. Already-exported shell variables take precedence over `.env` values. The script requires `pymongo` for Mongo synchronization and uses direct HTTP for Hugging Face, Qdrant, and embedding requests.

5. Diagnose an Agent that does not appear to use RAG:

```bash
VERIFY_ONLY=1 python3 scripts/ingest_hf_financial_rag.py
```

This checks whether the Agent has `file_search`, whether `tool_resources.file_search.file_ids` is populated, whether matching Mongo `File` records exist and are owned by the Agent author, and whether Qdrant has points for `entity_id=AGENT_ID`. If `RAG_API_URL` and `JWT_SECRET` are set, it also calls `rag-service /query` directly.

## Test Plan

- Unit tests:
  - Hugging Face path filtering by ticker/year.
  - Deterministic `file_id` generation.
  - Chunk metadata prefixing.
  - Idempotent point/file/resource generation.
- Integration-oriented checks:
  - Qdrant upsert payload shape against the same collection schema used by `rag-service`.
  - Mongo Agent/File update behavior through deterministic update documents.
  - `/query` smoke test with `entity_id=AGENT_ID` after a real pilot ingest.
- Acceptance test:
  - User selects the shared Global Agent and asks: `FPT 2024 báo cáo hợp nhất có thông tin gì về doanh thu/lợi nhuận?`
  - Response cites the correct OCR report filename/source.

## Assumptions

- Existing `rag-service` + Qdrant setup remains the active RAG backend.
- Admin manually creates/shares the Global Agent and provides `AGENT_ID`.
- Pilot targets internal/demo use, not commercial use.
- TXT OCR files are preferred over PDFs.
- Dense vector search only is acceptable for pilot; no reranker or hybrid BM25 in this phase.

## Decision Log

| # | Decision | Why | Alternatives |
|---|---|---|---|
| 1 | Use pilot subset | Reduces embedding cost and validates retrieval quality first | Full dataset |
| 2 | Direct Qdrant ingest | Avoids LibreChat upload API overhead for static batch data | LibreChat API upload |
| 3 | Offline script | Smaller security surface than an admin HTTP endpoint | `rag-service` admin endpoint |
| 4 | Manual Agent creation | Keeps sharing and ownership in existing UI/admin workflow | Script-created Agent |
| 5 | Metadata prefix in chunk text | Helps ticker/year/report queries without changing `file_search` | Payload-only metadata |
