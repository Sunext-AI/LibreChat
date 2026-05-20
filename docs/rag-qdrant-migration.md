# Migration: pgvector → Qdrant cho chức năng RAG

> **Trạng thái**: Implemented — contract-first `rag-service` + Qdrant
> **Ngày tạo**: 2026-05-17
> **Phiên bản**: 1.0
> **Tác giả**: SUN team
> **Liên quan**: thay thế stack RAG hiện tại (xem `docs/rag-global-knowledge-base.md`)

---

## 1. Tóm tắt

Tài liệu này mô tả kế hoạch thay thế hoàn toàn RAG backend hiện tại của LibreChat (`librechat-rag-api` + PostgreSQL/pgvector) bằng một service Python/FastAPI tự xây sử dụng **Qdrant** làm vector store. Service mới giữ nguyên HTTP contract mà LibreChat đang gọi nên **không cần sửa code core LibreChat** (chỉ đổi env `RAG_API_URL`).

### 1.1 Động cơ

| # | Lý do | Diễn giải |
|---|---|---|
| M1 | Hiệu năng / scale lớn hơn | pgvector đủ cho POC nhưng Qdrant tối ưu cho HNSW, query latency thấp ổn định khi tăng quy mô |
| M2 | Loại Postgres khỏi stack | Stack hiện tại: Mongo + Meilisearch + Postgres. Sau khi đổi: Mongo + Meilisearch + Qdrant — Postgres chỉ phục vụ RAG nên không còn lý do giữ |
| M3 | Cần tính năng nâng cao của Qdrant | Payload filtering với index thật, quantization, snapshots, multi-collection, gRPC interface khi cần |

### 1.2 Phạm vi

- **Trong scope**: thay thế toàn bộ rag_api hiện tại (cả user uploads lẫn shared knowledge base)
- **Re-embed**: tất cả tài liệu hiện có (~100 files shared + user uploads) sẽ được upload lại
- **Deployment**: self-hosted Qdrant trong docker-compose
- **Quy mô target**: <50 users, ~100 shared files + ~500 user uploads, query p95 < 1s, single-node Qdrant, backup daily

### 1.3 Non-goals (phase 1)

- ❌ KHÔNG sửa code core LibreChat (`/api`, `/packages/*`, `/client`)
- ❌ KHÔNG hybrid search (dense + BM25)
- ❌ KHÔNG re-ranking với cross-encoder
- ❌ KHÔNG OCR cho PDF scan thuần ảnh
- ❌ KHÔNG multi-tenant cross-org
- ❌ KHÔNG zero-downtime migration (chấp nhận downtime ~1 giờ)

---

## 2. Hiện trạng

LibreChat backend gọi `rag_api` qua HTTP, `rag_api` (Python) đọc/ghi pgvector:

```
LibreChat api ──HTTP──▶ rag_api (Python, registry image)
                            └─▶ PostgreSQL + pgvector (langchain_pg_embedding)
```

**Endpoint LibreChat gọi** (verified trong code):
- `GET  /health` — `packages/api/src/app/checks.ts:139`
- `POST /embed` (multipart) — `api/server/services/Files/VectorDB/crud.js:88`
- `POST /query` (json) — `api/app/clients/tools/util/fileSearch.js:119`
- `DELETE /documents` (json body) — `api/server/services/Files/VectorDB/crud.js:27`
- `POST /text` (multipart) — `packages/api/src/files/text.ts:95`

Auth: Bearer JWT short-lived ký bằng `JWT_SECRET` của LibreChat.

**Vấn đề**: `librechat-rag-api` upstream chỉ hỗ trợ pgvector và atlas-mongo, **không** hỗ trợ Qdrant. Vì vậy phải tự xây service mới (xem mục 3).

---

## 3. Kiến trúc đích

### 3.1 Container topology

```
┌──────────────────────────────────────────────────────────┐
│                       Docker Network                     │
├──────────────────────────────────────────────────────────┤
│  LibreChat (api)  ──HTTP──▶  rag-service:8000            │
│       │                          │                       │
│       │                          ├─▶ Azure OpenAI (HTTPS)│
│       │                          └─▶ qdrant:6333         │
│       │                                  │               │
│       │                                  └─ volume:      │
│       │                                     qdrant_data  │
│  mongodb  meilisearch                                    │
└──────────────────────────────────────────────────────────┘
```

### 3.2 Service thay đổi

| Service | Trạng thái | Ghi chú |
|---|---|---|
| `rag_api` (image `librechat-rag-api-dev-lite`) | **REMOVED** | Thay bằng `rag-service` |
| `vectordb` (pgvector) | **REMOVED** | Volume `pgdata2` xóa sau cutover 1 ngày |
| `rag-service` | **NEW** | Build từ `rag-service/Dockerfile` |
| `qdrant` | **NEW** | Official `qdrant/qdrant:v1.12.0` |
| `api` (LibreChat) | unchanged | Chỉ đổi env `RAG_API_URL` |

### 3.3 Source code layout

```
LibreChat/
├── rag-service/                       ← NEW dir (Python, ngoài monorepo TS)
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py                    ← FastAPI entry
│   │   ├── config.py                  ← env settings (pydantic-settings)
│   │   ├── auth.py                    ← JWT validation
│   │   ├── routes/
│   │   │   ├── embed.py
│   │   │   ├── query.py
│   │   │   ├── documents.py
│   │   │   ├── text.py
│   │   │   └── health.py
│   │   ├── pipeline/
│   │   │   ├── parser.py              ← Docling wrapper
│   │   │   ├── chunker.py
│   │   │   └── embedder.py            ← Azure OpenAI batched
│   │   ├── store/
│   │   │   ├── qdrant.py              ← Qdrant client + collection bootstrap
│   │   │   └── collections.py         ← schema constants
│   │   ├── jobs.py                    ← MongoDB job state
│   │   └── models.py                  ← Pydantic request/response
│   └── tests/
│       ├── unit/
│       ├── integration/
│       └── fixtures/                  ← sample.pdf, sample.docx
└── docs/
    ├── rag-qdrant-migration.md        ← Tài liệu này
    └── rag-global-knowledge-base.md   ← Sẽ cập nhật stack reference
```

Service Python đứng **ngoài monorepo TypeScript** vì khác toolchain (uv/poetry vs npm); không vi phạm CLAUDE.md (chỉ ràng buộc `/api`, `/packages/*`, `/client`).

---

## 4. Data model (Qdrant)

### 4.1 Collections

Hai collections, cùng schema, routing server-side dựa trên có/không có `entity_id`:

| Collection | Mục đích | Cách phân biệt |
|---|---|---|
| `librechat_user_uploads` | File user tự upload trong conversation | request KHÔNG có `entity_id` |
| `librechat_shared_kb` | File gắn vào Agent share (vd. "Trợ lý Nội bộ") | request CÓ `entity_id` |

### 4.2 Vector config

```yaml
vectors:
  size: 1536               # text-embedding-3-small
  distance: Cosine
  on_disk: false
hnsw_config:
  m: 16
  ef_construct: 100
optimizers_config:
  default_segment_number: 2
quantization_config: null   # bật scalar quantization khi > 100K points
```

### 4.3 Point schema

```python
{
  "id": "<uuid-v5(NAMESPACE, file_id:chunk_index)>",
  "vector": [1536 floats],
  "payload": {
    "file_id":     "abc-123",        # required, INDEXED keyword
    "user_id":     "65f1...",        # required, INDEXED keyword
    "entity_id":   "agent_xxx",      # shared_kb only, INDEXED keyword
    "source":      "ATTT-2025.pdf",  # filename cho citation
    "page":        7,                 # nullable
    "chunk_index": 12,
    "text":        "...nội dung chunk..."
  }
}
```

### 4.4 Query response (đúng contract LibreChat)

```python
# /query trả: list[ [ {metadata, page_content}, distance ] ]
[
  [{"metadata": {"source": "ATTT-2025.pdf", "page": 7}, "page_content": "..."}, 0.23],
  ...
]
```

Map từ Qdrant: `payload.source → metadata.source`, `payload.page → metadata.page`, `payload.text → page_content`, `1 - score → distance`.

---

## 5. API contract

Tuân thủ byte-for-byte với contract `rag_api` hiện tại.

### 5.1 `GET /health`

```json
{ "status": "ok", "qdrant": "connected", "embedder": "azure-openai" }
```

LibreChat chỉ check status 200.

### 5.2 `POST /embed` (multipart/form-data)

**Fields:**
- `file` (binary, required)
- `file_id` (string, required)
- `entity_id` (string, optional) → routing collection
- `storage_metadata` (JSON string, optional)

**Flow:**
1. Validate JWT → extract `user_id`
2. Save file → `/tmp/<file_id>/<filename>`
3. Detect MIME; nếu unsupported → trả `{known_type: false, status: false}`
4. Tạo job MongoDB `rag_jobs` (status=pending)
5. Schedule `BackgroundTask(parse_chunk_embed_upsert)`
6. Trả 200 ngay: `{known_type: true, status: true, file_id, message: "embedding scheduled"}`

**Quan trọng**: LibreChat code (`VectorDB/crud.js:103`) yêu cầu `known_type` và `status` để set flag `embedded=true` trên MongoDB record.

### 5.3 `POST /query` (application/json)

**Request:** `{ file_id, query, k, entity_id? }`

**Flow:**
1. Validate JWT → `user_id`
2. Collection = `entity_id ? shared_kb : user_uploads`
3. `embed(query) → query_vector`
4. `qdrant.search(collection, query_vector, limit=k, query_filter=...)`
   - Filter must: `file_id == request.file_id`
   - Filter must: `entity_id == request.entity_id` HOẶC `user_id == jwt.user_id`
5. Map kết quả → format LibreChat expect

### 5.4 `DELETE /documents` (application/json)

**Request:** array trực tiếp `[file_id1, file_id2, ...]` (không bọc object)

**Flow:** xóa points ở **cả 2 collections** với filter `file_id IN [...]`. Trả `{deleted: N}`.

### 5.5 `POST /text` (multipart)

Chỉ extract text bằng Docling, trả raw text. KHÔNG embed.

### 5.6 `GET /documents/{file_id}/context`

Compatibility endpoint cho cấu hình `RAG_USE_FULL_CONTEXT=true` trong LibreChat.

**Flow:**
1. Validate JWT → `user_id`
2. Đọc toàn bộ chunks trong `librechat_user_uploads` theo `file_id + user_id`
3. Sort theo `chunk_index`
4. Trả raw string context

### 5.7 Auth

Tất cả route trừ `/health` cần `Authorization: Bearer <jwt>`. JWT HS256 ký bằng `JWT_SECRET` (share với LibreChat).

---

## 6. Document processing pipeline

```
file ─[1] Docling parse ─[2] HybridChunker ─[3] Azure embed batched ─[4] Qdrant upsert
                                                                          │
                                                                          └─▶ /tmp cleanup
```

### 6.1 Parsing (Docling)

```python
from docling.document_converter import DocumentConverter

converter = DocumentConverter()           # singleton, init at startup
result = converter.convert(file_path)
doc = result.document
```

**Supported MIME**: `pdf`, `docx`, `pptx`, `xlsx`, `md`, `txt`, `html`. MIME khác → `known_type: false`.

Implementation note: service thử Docling trước nếu dependency optional `docling` được cài. Docker image mặc định dùng parser nhẹ (`pypdf`, `python-docx`, `python-pptx`, `openpyxl`, text/html) để tránh kéo `torch`/CUDA vào image production.

**Cold start**: Docling lazy-load models (~5-10s). Warmup tại startup event:

```python
@app.on_event("startup")
async def warmup():
    converter.initialize_pipeline(InputFormat.PDF)
```

### 6.2 Chunking (HybridChunker)

```python
from docling_core.transforms.chunker import HybridChunker
chunker = HybridChunker(tokenizer="cl100k_base", max_tokens=512, merge_peers=True)
chunks = list(chunker.chunk(doc))
```

Structure-aware chunker giữ heading hierarchy, không cắt giữa câu/section. `max_tokens=512` cân bằng recall/precision.

### 6.3 Embedding (Azure, batched + retry)

```python
BATCH_SIZE = 64
SEMAPHORE = asyncio.Semaphore(4)   # max 4 concurrent calls

@retry(
    retry=retry_if_exception_type((RateLimitError, APITimeoutError)),
    wait=wait_exponential(multiplier=1, min=2, max=30),
    stop=stop_after_attempt(3),
)
async def embed_batch(texts):
    async with SEMAPHORE:
        return await azure_client.embeddings.create(
            model=settings.EMBEDDINGS_MODEL,
            input=texts,
        )
```

### 6.4 Upsert Qdrant

```python
points = [
    PointStruct(
        id=str(uuid5(NAMESPACE, f"{file_id}:{i}")),
        vector=vec,
        payload={
            "file_id": file_id, "user_id": user_id, "entity_id": entity_id,
            "source": source_filename, "page": chunk.page_no,
            "chunk_index": i, "text": chunk.text,
        },
    )
    for i, (chunk, vec) in enumerate(zip(chunks, vectors))
]
qdrant.upsert(collection_name=target, points=points, wait=True)
```

Idempotency: UUID v5 deterministic → re-embed cùng file_id không nhân đôi.

### 6.5 Failure handling per stage

| Stage | Failure | Behavior |
|---|---|---|
| Parse | Docling crash | Log + job `status=failed`, không upsert |
| Embed | Azure 429 sau 3 retries | Mark chunk failed, upsert phần thành công |
| Upsert | Qdrant down | Retry 3 lần, sau đó job `status=failed` |

---

## 7. Authentication & Security

### 7.1 JWT validation

LibreChat tạo JWT qua `generateShortLivedToken(userId)`, expire ngắn (~2 phút), claim `id` = userId.

```python
# app/auth.py
from jose import jwt

def verify_jwt(token: str) -> str:
    payload = jwt.decode(
        token, settings.JWT_SECRET,
        algorithms=["HS256"],
        options={"require": ["id", "exp"]},
    )
    return payload["id"]
```

### 7.2 Secrets

```yaml
rag-service environment:
  JWT_SECRET=${JWT_SECRET}                    # share với LibreChat
  RAG_ENV_FILE=/app/.env                      # optional khi chạy standalone/mount .env
  QDRANT_URL=http://qdrant:6333
  QDRANT_API_KEY=${QDRANT_API_KEY}            # internal-only
  RAG_OPENAI_API_KEY=${RAG_OPENAI_API_KEY}     # preferred
  AZURE_OPENAI_API_KEY=${AZURE_OPENAI_API_KEY} # fallback
  AZURE_OPENAI_ENDPOINT=${AZURE_OPENAI_ENDPOINT}
  RAG_OPENAI_BASEURL=${RAG_OPENAI_BASEURL}     # fallback endpoint
  OPENAI_API_VERSION=${OPENAI_API_VERSION}
  EMBEDDINGS_MODEL=text-embedding-3-small
  MONGO_URI=mongodb://mongodb:27017/LibreChat
  MAX_FILE_SIZE=52428800                       # 50MB
```

### 7.3 Network isolation

- Qdrant KHÔNG expose port ra host
- `rag-service` chỉ accessible từ LibreChat container qua Docker network
- Qdrant API key bật → defense-in-depth

### 7.4 Authorization

- `user_uploads`: filter Qdrant `user_id == jwt.id` (bắt buộc, ngăn cross-user read)
- `shared_kb`: filter `entity_id == request.entity_id` (LibreChat đã authorize quyền truy cập Agent trước khi gọi tool)

⚠️ **Risk**: nếu attacker forge JWT (cùng secret) + entity_id → đọc shared_kb. Mitigation: token short-lived theo LibreChat (hiện mặc định `5m`), rotate `JWT_SECRET` định kỳ.

### 7.5 Input validation

- File size ≤ 50MB
- MIME whitelist: pdf/docx/pptx/xlsx/md/txt/html
- Query length ≤ 4000 chars
- `k` clamp [1, 50]
- `file_id` regex UUID/nanoid

---

## 8. Error handling & resilience

### 8.1 Error categories

| HTTP | Khi nào | LibreChat behavior |
|---|---|---|
| 400 | Bad input | Toast user |
| 401 | JWT invalid/expired | Re-login |
| 404 | Document không tồn tại | Silent skip |
| 413 | File > 50MB | Toast giới hạn |
| 422 | Pydantic validation | Toast detail |
| 500 | Qdrant down, Azure timeout | Retry 1 lần rồi báo error |
| 503 | Service starting (Docling warmup) | Retry sau 5s |

### 8.2 Job durability (mitigation cho BackgroundTask)

`rag_jobs` collection trong MongoDB (đã có sẵn):

```python
{
  _id: file_id,
  user_id, entity_id, source_filename,
  status: "pending" | "parsing" | "embedding" | "upserting" | "done" | "failed",
  attempts: int,
  error: str?,
  created_at, updated_at,
}
```

Khi container restart → scan jobs có status ∈ {pending, parsing, embedding, upserting} và `attempts < 3` → re-enqueue. Idempotent nhờ UUID v5.

Endpoint admin/ops (không thuộc contract LibreChat):
- `GET /jobs/{file_id}` — trạng thái 1 job
- `GET /jobs/stats` — tổng quan {done, failed, pending}
- `/metrics` — Prometheus metrics

### 8.3 Graceful shutdown

SIGTERM handler chờ BackgroundTasks finish (max 30s) trước khi exit qua FastAPI `lifespan` event.

### 8.4 Out of scope

- ❌ Distributed transaction Qdrant ↔ MongoDB (eventual consistency OK)
- ❌ Dead letter queue (admin replay tay khi failed)

---

## 9. Testing strategy

Triết lý CLAUDE.md: **real logic over mocks**.

### 9.1 Pyramid

```
                    ┌──────────────┐
                    │  E2E (1-2)   │  LibreChat → rag-service → Qdrant
                    ├──────────────┤
                    │ Integration  │  FastAPI TestClient + real Qdrant (in-memory) + mocked Azure
                    │   (~15-20)   │
                    ├──────────────┤
                    │     Unit     │  chunker, auth, mappers
                    │   (~30-40)   │
                    └──────────────┘
```

### 9.2 Test infra

- **Qdrant**: `QdrantClient(":memory:")` — native in-memory mode, không cần Docker
- **MongoDB**: `mongomock-motor` hoặc `testcontainers[mongodb]` (CI có Docker)
- **Azure OpenAI**: mock duy nhất ở interface boundary (`Embedder.embed_batch`)
- **Docling**: real Docling + fixture files (`tests/fixtures/sample.pdf`, `sample.docx`)

### 9.3 Test scenarios

**Unit**: `auth.py`, `chunker.py`, `mappers.py`, `routing.py`, `uuid.py`

**Integration**:
- embed → wait done → query → assert content
- delete 1 file → query không thấy chunks
- user A embed, user B query cùng file_id → 0 results (isolation)
- shared_kb 2 agents khác nhau không cross-contaminate
- embed cùng file 2 lần → cùng số points (idempotent)
- restart app → jobs pending được resume
- Qdrant down → /health 503
- thiếu Bearer → 401

**E2E** (opt-in, nightly): smoke test full docker-compose

### 9.4 Coverage target

- 80%+ branches cho `pipeline/`, `store/`
- 100% cho `auth.py`

---

## 10. Deployment & migration

### 10.1 Cutover (≤ 60 phút downtime)

```
T-1 ngày — Prepare
  ├─ Build & push image rag-service:0.1.0
  ├─ Backup pgvector: docker exec vectordb pg_dump → backup_pgvector_<date>.sql
  ├─ Backup .env
  ├─ List Agent IDs + file_ids hiện có
  └─ Thông báo downtime 1h cho user

T-0 — Cutover
  1. docker compose stop api
  2. docker compose stop rag_api vectordb
  3. Apply docker-compose.yml mới
  4. Update .env: RAG_API_URL=http://rag-service:8000
  5. docker compose up -d qdrant  →  wait :6333/healthz
  6. docker compose up -d rag-service  →  wait /health
  7. docker compose up -d api
  8. Smoke test: login → upload 1 file → query → assert citation
  9. Re-embed batch: bash scripts/reupload-knowledge-base.sh
  10. Verify: GET /jobs/stats → done == expected

T+1 ngày — Cleanup
  ├─ docker volume rm librechat_pgdata2
  └─ Tag release rag-service v0.1.0
```

### 10.2 Rollback

```
1. docker compose stop api rag-service qdrant
2. git checkout HEAD~1 -- docker-compose.yml
3. Revert .env RAG_API_URL
4. docker compose up -d vectordb rag_api api
   (pgdata2 volume nguyên vẹn vì chưa xóa)
5. Smoke test với pgvector
```

RTO rollback ~10 phút, RPO 0 (data nguyên vẹn cho đến T+1).

### 10.3 docker-compose snippet (mới)

```yaml
services:
  qdrant:
    container_name: qdrant
    image: qdrant/qdrant:v1.12.0
    restart: always
    environment:
      QDRANT__SERVICE__API_KEY: ${QDRANT_API_KEY}
    volumes:
      - qdrant_data:/qdrant/storage
    # KHÔNG expose port ra host

  rag-service:
    container_name: rag-service
    build: ./rag-service
    restart: always
    environment:
      - JWT_SECRET=${JWT_SECRET}
      - QDRANT_URL=http://qdrant:6333
      - QDRANT_API_KEY=${QDRANT_API_KEY}
      - MONGO_URI=mongodb://mongodb:27017/LibreChat
      - RAG_OPENAI_API_KEY=${RAG_OPENAI_API_KEY}
      - AZURE_OPENAI_API_KEY=${AZURE_OPENAI_API_KEY}
      - AZURE_OPENAI_ENDPOINT=${AZURE_OPENAI_ENDPOINT}
      - RAG_OPENAI_BASEURL=${RAG_OPENAI_BASEURL}
      - OPENAI_API_VERSION=${OPENAI_API_VERSION}
      - EMBEDDINGS_MODEL=text-embedding-3-small
      - MAX_FILE_SIZE=52428800
    depends_on: [qdrant, mongodb]

volumes:
  qdrant_data:
```

### 10.4 Observability (phase 1, minimal)

- **Logs**: structured JSON qua `structlog`, level INFO, include `file_id`/`user_id`/`job_id`
- **Metrics**: `prometheus-fastapi-instrumentator` → `/metrics`
  - `rag_embeds_total{status}`
  - `rag_query_total`
  - `rag_query_latency_seconds` (histogram)
  - `rag_jobs_failed_total`
- **Tracing**: skip (phase 2 nếu cần)
- **Healthchecks**: docker-compose `healthcheck` cho cả qdrant và rag-service

### 10.5 Backup

- **Qdrant**: daily snapshot qua `POST /collections/{name}/snapshots`, lưu `./backups/qdrant/<date>.tar`. Cron container nhẹ chạy 02:00 mỗi đêm.
- **MongoDB**: dùng cơ chế backup hiện hữu (không thay đổi)

---

## 11. Assumptions

1. ✅ Service mới share `JWT_SECRET` với LibreChat backend (giống `rag_api` hiện tại)
2. ✅ Có quota Azure OpenAI để re-embed ~600 files (~30-60 phút, ~$3-10)
3. ✅ Tài liệu PDF/DOCX hiện có **không phải scan thuần ảnh** (Docling không xử lý OCR)
4. ✅ Storage cho Docker volume Qdrant: ~10K chunks × 1536d float32 ≈ 60MB vectors + payloads ≈ <1GB
5. ✅ Có cửa sổ downtime ~1 giờ để cutover
6. ✅ Doc `rag-global-knowledge-base.md` sẽ được cập nhật (không duplicate)
7. ⚠️ Docling cold start ~5-10s lần đầu → warmup tại startup
8. ⚠️ Nếu bật extra `docling`, image có thể lớn hơn đáng kể; image mặc định tránh dependency `torch`/CUDA

---

## 12. Risks & Mitigations

| # | Risk | Mức độ | Mitigation |
|---|---|---|---|
| R1 | Docling parse PDF lỗi với layout phức tạp | Medium | Fallback sang `pypdf` cho text-only PDF; log để admin biết |
| R2 | Azure OpenAI rate limit khi re-embed batch lớn | High | Semaphore max 4 concurrent, retry exponential 3x, batch 64 |
| R3 | Container crash giữa BackgroundTask → job mất | Medium | MongoDB `rag_jobs` + resume khi restart (Decision #16) |
| R4 | JWT_SECRET leak → attacker forge token | High | JWT short-lived (2 phút), rotate secret quarterly |
| R5 | Qdrant volume corrupt | Low | Daily snapshot, restore từ snapshot trong < 5 phút |
| R6 | Image size Docling lớn → triển khai chậm | Low | Multi-stage Dockerfile, cache layers |
| R7 | Cutover fail → mất shared KB | High | Pgdata2 giữ 1 ngày sau cutover, rollback ~10 phút |
| R8 | Re-embed cost vượt ngân sách Azure | Low | Ước tính: 600 files × ~20 chunks × ~$0.00002/1K tokens ≈ <$5 |

---

## 13. Decision Log

| # | Decision | Alternatives đã xem xét | Lý do chọn |
|---|---|---|---|
| 1 | Xây service mới Python/FastAPI, KHÔNG fork rag_api | Fork & thêm Qdrant adapter; sửa LibreChat core; chờ upstream PR | Kiểm soát toàn bộ, không lệ thuộc upstream maintenance; rag_api upstream chỉ hỗ trợ pgvector/atlas-mongo |
| 2 | Python + FastAPI | Node/TS, Go | Hệ sinh thái RAG trưởng thành nhất (Docling, Azure SDK), tương đồng rag_api cũ |
| 3 | Giữ Azure OpenAI text-embedding-3-small (1536d) | text-embedding-3-large; multilingual self-host; pluggable layer | YAGNI; không thay đổi domain hiện có; chi phí thấp |
| 4 | Re-embed toàn bộ từ đầu | Migrate vectors từ pgvector; dual-write | Đơn giản, không risk mapping sai; chỉ ~30-60 phút |
| 5 | Qdrant self-hosted trong docker-compose | Qdrant Cloud; Kubernetes/Helm | Đồng bộ stack hiện tại, không phát sinh cost cloud, dữ liệu nội bộ |
| 6 | Thay thế toàn bộ rag_api | Song song 2 backend; pilot trước | Stack đơn giản, không phải maintain 2 vector stores |
| 7 | 2 collections (`user_uploads`, `shared_kb`) | Single collection filter; 1 collection/user | Cân bằng giữa isolation và đơn giản; routing rõ ràng theo `entity_id` |
| 8 | Scale target hiện tại + 12 tháng đệm | Trung hạn / production cluster | YAGNI; single-node Qdrant đủ |
| 9 | Document parser: Docling | LangChain loaders; Unstructured.io; llama-index | Layout-aware, structure-preserving cho PDF có heading; xử lý bảng biểu tốt cho ISMS/HR docs |
| 10 | Service Python ngoài monorepo TS | Tích hợp vào /packages | Toolchain khác (uv/poetry vs npm); không vi phạm CLAUDE.md |
| 11 | UUID v5 deterministic point ID | UUID v4 random | Idempotent re-embed |
| 12 | Payload indexes cho file_id/user_id/entity_id | Không index (full scan) | Filter selectivity cao, query nhanh |
| 13 | Tắt on_disk, tắt quantization phase 1 | Bật quantization | <1GB dataset, không cần |
| 14 | HybridChunker (structure-aware) | RecursiveCharacterTextSplitter | Tận dụng Docling structure → chunks ngữ nghĩa tốt hơn |
| 15 | `max_tokens=512` | 256, 1024 | Cân bằng recall (đủ context) & precision (không quá lớn) |
| 16 | Job state vào MongoDB `rag_jobs` | Redis; in-memory | Mitigation BackgroundTask mất khi crash; leverage Mongo có sẵn |
| 17 | Share JWT_SECRET với LibreChat | Tự issue API key riêng | Giữ contract cũ, không thêm cơ chế auth |
| 18 | Qdrant API key bật mặc định | Để open | Defense-in-depth |
| 19 | Resume background jobs từ MongoDB khi restart | Bỏ qua, user re-upload | Tự động phục hồi, UX tốt hơn |
| 20 | Light circuit breaker | Hystrix-style | YAGNI cho scale này |
| 21 | Qdrant in-memory cho test | Testcontainers docker | Tốc độ, không cần Docker trong CI |
| 22 | Real Docling trên fixture | Mock Docling | CLAUDE.md: real logic over mocks |
| 23 | Mock Azure ở interface boundary | No mock | Không kiểm soát được external service |
| 24 | Cutover có downtime (~1h), không zero-downtime | Pilot/dual-write | Đã chốt ở scope; YAGNI |
| 25 | Pgdata2 volume giữ 1 ngày sau cutover | Xóa ngay | An toàn rollback |
| 26 | Prometheus metrics, không tracing phase 1 | OpenTelemetry full | Đủ cho < 50 users |

---

## 14. Implementation roadmap

### Phase 1 — Scaffolding (1-2 ngày)
- [ ] Tạo thư mục `rag-service/` với pyproject, Dockerfile, FastAPI skeleton
- [ ] Setup auth (JWT validation, test với LibreChat real token)
- [ ] Setup Qdrant client + collection bootstrap (idempotent)
- [ ] Healthcheck endpoint hoạt động

### Phase 2 — Core pipeline (3-4 ngày)
- [ ] Docling parser wrapper + warmup
- [ ] HybridChunker integration
- [ ] Azure embedder với batching + retry + semaphore
- [ ] Qdrant upsert với UUID v5
- [ ] MongoDB `rag_jobs` collection + state machine
- [ ] BackgroundTask pipeline

### Phase 3 — API endpoints (2-3 ngày)
- [ ] `POST /embed`
- [ ] `POST /query`
- [ ] `DELETE /documents`
- [ ] `POST /text`
- [ ] Admin `GET /jobs/*`

### Phase 4 — Testing (2-3 ngày)
- [ ] Unit tests (30-40)
- [ ] Integration tests (15-20)
- [ ] E2E smoke test với LibreChat thật

### Phase 5 — Deployment (1 ngày)
- [ ] Cập nhật docker-compose.yml
- [ ] Cập nhật deploy-compose.yml
- [ ] Cập nhật .env.example
- [ ] Cập nhật `docs/rag-global-knowledge-base.md` (references stack mới)
- [ ] Cron container backup Qdrant
- [ ] CI/CD: build + push image

### Phase 6 — Cutover (½ ngày)
- [ ] Pre-cutover backup
- [ ] Stop rag_api/vectordb, deploy rag-service/qdrant
- [ ] Re-upload via `scripts/reupload-knowledge-base.sh`
- [ ] Smoke test
- [ ] Monitor 24h

### Phase 7 — Cleanup (T+1)
- [ ] Xóa volume pgdata2
- [ ] Tag release v0.1.0
- [ ] Post-mortem nếu có issue

**Total estimate**: ~10-15 ngày engineering.

---

## 15. Checklist triển khai

### Pre-implementation
- [ ] Doc này được phê duyệt
- [ ] JWT_SECRET đã có trong .env
- [ ] Azure OpenAI quota đủ embed batch
- [ ] List file_ids hiện có trong DB để re-embed

### Implementation
- [ ] `rag-service/` scaffold xong
- [ ] Tests passing (coverage ≥ 80% pipeline/store, 100% auth)
- [ ] Local docker-compose `docker compose up` không lỗi
- [ ] Smoke test local: upload PDF → query → citation đúng

### Pre-cutover
- [ ] Image `rag-service:0.1.0` build + push registry
- [ ] Backup pgvector
- [ ] Backup .env
- [ ] Thông báo user downtime

### Cutover
- [ ] Stop api/rag_api/vectordb
- [ ] Apply docker-compose mới
- [ ] Bring up qdrant → rag-service → api
- [ ] Smoke test sau mỗi service
- [ ] Re-upload kho tài liệu
- [ ] Verify `/jobs/stats`

### Post-cutover (T+1)
- [ ] Monitor metrics 24h
- [ ] Xóa pgdata2 volume
- [ ] Tag v0.1.0
- [ ] Cập nhật `rag-global-knowledge-base.md`

---

## 16. Tham khảo

- Qdrant docs: https://qdrant.tech/documentation/
- Qdrant GitHub: https://github.com/qdrant/qdrant
- Docling: https://github.com/DS4SD/docling
- LibreChat RAG API upstream: https://github.com/danny-avila/rag_api
- text-embedding-3-small: https://platform.openai.com/docs/guides/embeddings
- File liên quan trong repo:
  - `docs/rag-global-knowledge-base.md` — kho tài liệu nội bộ
  - `api/server/services/Files/VectorDB/crud.js` — embed/delete contract
  - `api/app/clients/tools/util/fileSearch.js` — query contract
  - `packages/api/src/app/checks.ts` — health check contract
  - `packages/api/src/files/text.ts` — text extraction contract
