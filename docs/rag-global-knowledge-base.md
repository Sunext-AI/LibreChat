# Thiết kế tính năng RAG — Kho Tài liệu Nội bộ Dùng chung

> **Trạng thái**: Draft  
> **Ngày tạo**: 2026-05-14  
> **Phiên bản**: 1.0

---

## 1. Tổng quan

### 1.1 Mục tiêu

Xây dựng **kho tài liệu nội bộ dùng chung** (~100 files PDF/DOC) mà toàn bộ nhân viên trong công ty có thể tra cứu thông qua chatbot AI trên nền tảng LibreChat.

### 1.2 Phạm vi

| Thuộc tính | Giá trị |
|---|---|
| Cách tiếp cận | Agent chuyên dụng ("Trợ lý Nội bộ") gắn sẵn kho tài liệu |
| Nội dung tài liệu | Chính sách, quy trình, ISMS, HR — tài liệu nội bộ |
| Quản lý kho | Chỉ Admin |
| Quy mô | < 50 users, cập nhật tài liệu vài lần/tháng |
| Triển khai | Tận dụng cơ chế sẵn có, không sửa code core |

### 1.3 Non-goals

- ❌ Không xây UI quản lý kho tài liệu riêng
- ❌ Không phân quyền theo phòng ban
- ❌ Không tự động inject context vào mọi conversation
- ❌ Không sửa code core LibreChat

---

## 2. Kiến trúc

### 2.1 Tổng quan kiến trúc

```mermaid
graph TB
    subgraph Users["Tất cả Users"]
        U1[User 1]
        U2[User 2]
        U3[User N]
    end

    subgraph LibreChat["LibreChat Platform"]
        AGENT["🤖 Agent: Trợ lý Nội bộ<br/>(shared, file_search enabled)"]
        FS["file_search tool"]
    end

    subgraph RAG["RAG Infrastructure"]
        API["rag-service (FastAPI)<br/>POST /query"]
        QD["Qdrant<br/>~100 files embedded"]
    end

    subgraph Admin["Admin Only"]
        UPLOAD["Upload files via UI<br/>hoặc Script CLI"]
    end

    U1 -->|"Chọn Agent"| AGENT
    U2 -->|"Chọn Agent"| AGENT
    U3 -->|"Chọn Agent"| AGENT
    AGENT --> FS
    FS -->|"semantic search"| API
    API -->|"similarity query"| QD
    UPLOAD -->|"embed files"| API
    API -->|"store vectors"| QD
```

### 2.2 Luồng hoạt động

```mermaid
sequenceDiagram
    actor Admin
    actor User
    participant LC as LibreChat
    participant RAG as rag-service
    participant QD as Qdrant

    Note over Admin,QD: Phase 1: Admin Setup (một lần)
    Admin->>LC: Tạo Agent "Trợ lý Nội bộ"
    Admin->>LC: Enable file_search capability
    Admin->>LC: Upload 100 files (via UI hoặc script)
    LC->>RAG: POST /embed (per file)
    RAG->>QD: Store embeddings (collection: shared_kb)
    Admin->>LC: Share Agent cho tất cả users

    Note over User,QD: Phase 2: User Query (hàng ngày)
    User->>LC: Chọn Agent "Trợ lý Nội bộ"
    User->>LC: "Quy trình xử lý sự cố ATTT là gì?"
    LC->>RAG: POST /query {query, k=5, entity_id}
    RAG->>QD: Similarity search + payload filter
    QD-->>RAG: Top-5 relevant chunks
    RAG-->>LC: Ranked results
    LC->>LC: Inject context + generate response
    LC-->>User: "Theo QĐ.05, quy trình xử lý sự cố..."
```

### 2.3 Thành phần hệ thống

| Thành phần | Vai trò | Có sẵn? |
|---|---|---|
| LibreChat API | Server chính, quản lý Agents | ✅ Có |
| rag-service (FastAPI) | Embedding & vector search | ✅ Contract-compatible service trong `rag-service/` |
| Qdrant | Lưu trữ vectors (collections: `user_uploads`, `shared_kb`) | ✅ Thay thế pgvector |
| Agent "Trợ lý Nội bộ" | Entry point cho users | 🔧 Cần tạo |
| Upload Script (optional) | Batch upload 100 files | 🔧 Cần viết |

---

## 3. Quy trình Setup chi tiết

### 3.1 Bước 1 — Đảm bảo RAG Infrastructure hoạt động

**Kiểm tra `.env` file:**

```bash
# RAG Configuration — bắt buộc
RAG_API_URL=http://rag-service:8000
RAG_PORT=8000

# Qdrant
QDRANT_URL=http://qdrant:6333
QDRANT_API_KEY=xxx

# Embedding model
EMBEDDINGS_PROVIDER=azureOpenAI
EMBEDDINGS_MODEL=text-embedding-3-small
RAG_OPENAI_API_KEY=sk-xxx   # preferred cho rag-service
AZURE_OPENAI_API_KEY=sk-xxx # fallback nếu không set RAG_OPENAI_API_KEY
AZURE_OPENAI_ENDPOINT=https://<resource>.openai.azure.com/
OPENAI_API_VERSION=2025-04-01-preview
```

**Kiểm tra services đang chạy:**

```bash
# Kiểm tra RAG service health trong Docker network
docker compose exec rag-service python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:8000/health').read().decode())"

# Kiểm tra Docker containers
docker ps | grep -E "rag-service|qdrant"
```

**Kết quả mong đợi:**
- `rag-service` container đang chạy
- `qdrant` đang chạy (internal port 6333)
- Health endpoint trả về 200 OK với `{"status":"ok","qdrant":"connected","embedder":"azure-openai"}`

### 3.2 Bước 2 — Đảm bảo cấu hình `librechat.yaml`

Xác nhận các cấu hình sau trong `librechat.yaml`:

```yaml
# File search phải được enable trong interface
interface:
  fileSearch: true
  fileCitations: true   # Cho phép trích dẫn nguồn
  agents:
    use: true
    create: true        # Admin cần quyền tạo Agent
    share: true         # Cho phép share Agent
    public: true        # Cho phép Agent hiện cho tất cả

# Agent capabilities phải bao gồm file_search
# (mặc định đã có, chỉ cần kiểm tra nếu đã customize)
# endpoints:
#   agents:
#     capabilities:
#       - file_search
#       - ...
```

### 3.3 Bước 3 — Tạo Agent "Trợ lý Nội bộ"

**Thao tác trên LibreChat UI (Admin account):**

1. Mở **Agents Panel** (sidebar trái)
2. Click **"+ Create Agent"**
3. Điền thông tin:

| Trường | Giá trị |
|---|---|
| **Name** | `Trợ lý Nội bộ` |
| **Description** | `Tra cứu chính sách, quy trình, quy định nội bộ công ty` |
| **Model** | Chọn model phù hợp (khuyến nghị: `gpt-4o` hoặc `gpt-4o-mini`) |
| **Provider** | `openAI` (hoặc provider bạn dùng) |

4. **System Prompt** — sử dụng prompt ở mục 4 bên dưới

5. **Capabilities** — Enable checkbox **"File Search"**

6. **Conversation Starters** — Thêm các gợi ý câu hỏi:
   - `Chính sách bảo mật thông tin của công ty là gì?`
   - `Quy trình xử lý sự cố ATTT gồm những bước nào?`
   - `Quy định kiểm soát vật lý văn phòng như thế nào?`
   - `Danh sách nhà cung cấp đã được phê duyệt?`

### 3.4 Bước 4 — Upload tài liệu vào Agent

#### Cách 1: Upload qua UI (khuyến nghị cho < 20 files)

1. Trong Agent editor, tìm section **"File Search"**
2. Click **"Upload files"**
3. Chọn multiple files (PDF, DOC, DOCX, TXT)
4. Chờ embedding hoàn tất (mỗi file mất 5-30 giây tùy kích thước)

#### Cách 2: Script CLI (khuyến nghị cho 100 files)

Tạo script `scripts/upload-knowledge-base.sh`:

```bash
#!/bin/bash
# =============================================================
# upload-knowledge-base.sh
# Script batch upload tài liệu vào Agent qua LibreChat API
# =============================================================

set -euo pipefail

# --- Configuration ---
LIBRECHAT_URL="${LIBRECHAT_URL:-http://localhost:3080}"
AGENT_ID="${AGENT_ID:-}"           # Agent ID (lấy từ URL khi mở Agent)
DOCS_DIR="${DOCS_DIR:-./docs}"     # Thư mục chứa tài liệu
EMAIL="${EMAIL:-admin@company.com}"
PASSWORD="${PASSWORD:-}"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

# --- Validation ---
if [ -z "$AGENT_ID" ]; then
  echo -e "${RED}Error: AGENT_ID is required${NC}"
  echo "Usage: AGENT_ID=agent_xxx DOCS_DIR=./my-docs ./upload-knowledge-base.sh"
  exit 1
fi

if [ ! -d "$DOCS_DIR" ]; then
  echo -e "${RED}Error: Directory '$DOCS_DIR' not found${NC}"
  exit 1
fi

# --- Step 1: Login to get JWT token ---
echo -e "${YELLOW}[1/3] Logging in...${NC}"
LOGIN_RESPONSE=$(curl -s -X POST "${LIBRECHAT_URL}/api/auth/login" \
  -H "Content-Type: application/json" \
  -d "{\"email\": \"${EMAIL}\", \"password\": \"${PASSWORD}\"}")

TOKEN=$(echo "$LOGIN_RESPONSE" | jq -r '.token')
if [ "$TOKEN" = "null" ] || [ -z "$TOKEN" ]; then
  echo -e "${RED}Login failed. Check credentials.${NC}"
  echo "$LOGIN_RESPONSE"
  exit 1
fi
echo -e "${GREEN}✔ Login successful${NC}"

# --- Step 2: Count files ---
FILE_COUNT=$(find "$DOCS_DIR" -type f \( -iname "*.pdf" -o -iname "*.doc" -o -iname "*.docx" \
  -o -iname "*.txt" -o -iname "*.md" -o -iname "*.csv" \) | wc -l | tr -d ' ')
echo -e "${YELLOW}[2/3] Found ${FILE_COUNT} files to upload${NC}"

# --- Step 3: Upload each file ---
SUCCESS=0
FAILED=0

find "$DOCS_DIR" -type f \( -iname "*.pdf" -o -iname "*.doc" -o -iname "*.docx" \
  -o -iname "*.txt" -o -iname "*.md" -o -iname "*.csv" \) | sort | while read -r filepath; do
  filename=$(basename "$filepath")
  file_id=$(uuidgen | tr '[:upper:]' '[:lower:]')

  echo -n "  Uploading: ${filename}... "

  RESPONSE=$(curl -s -X POST "${LIBRECHAT_URL}/api/files/agents" \
    -H "Authorization: Bearer ${TOKEN}" \
    -F "file=@${filepath}" \
    -F "file_id=${file_id}" \
    -F "agent_id=${AGENT_ID}" \
    -F "tool_resource=file_search" \
    -F "endpoint=agents" \
    -F "width=0" \
    -F "height=0")

  STATUS=$(echo "$RESPONSE" | jq -r '.message // empty')
  if echo "$STATUS" | grep -qi "success"; then
    echo -e "${GREEN}✔${NC}"
    SUCCESS=$((SUCCESS + 1))
  else
    echo -e "${RED}✘${NC}"
    echo "    Error: $(echo "$RESPONSE" | jq -r '.message // .error // "Unknown error"')"
    FAILED=$((FAILED + 1))
  fi

  # Rate limit: wait between uploads to avoid overwhelming RAG API
  sleep 2
done

echo ""
echo -e "${GREEN}=== Upload Complete ===${NC}"
echo -e "  Success: ${SUCCESS}"
echo -e "  Failed:  ${FAILED}"
echo -e "  Total:   ${FILE_COUNT}"
```

**Sử dụng:**

```bash
# Cấp quyền thực thi
chmod +x scripts/upload-knowledge-base.sh

# Chạy upload
AGENT_ID="agent_xxxxx" \
DOCS_DIR="/path/to/company-docs" \
EMAIL="admin@company.com" \
PASSWORD="your-password" \
./scripts/upload-knowledge-base.sh
```

> **Tip:** Lấy `AGENT_ID` bằng cách mở Agent trong LibreChat UI, ID sẽ hiển thị trong URL hoặc trong Agent panel.

### 3.5 Bước 5 — Share Agent cho tất cả Users

1. Mở Agent "Trợ lý Nội bộ" trong Agent editor
2. Tìm option **Share / Access Level**
3. Chọn **"Public"** hoặc **"Shared with all users"**
4. Save Agent

Sau bước này, tất cả users sẽ thấy Agent "Trợ lý Nội bộ" trong danh sách Agents và có thể sử dụng.

### 3.6 Bước 6 — Kiểm tra hoạt động

1. Đăng nhập bằng **một tài khoản user thường** (không phải admin)
2. Chọn Agent **"Trợ lý Nội bộ"**
3. Thử các câu hỏi:
   - `"Chính sách bảo mật thông tin của công ty là gì?"`
   - `"Quy trình báo cáo sự cố ATTT gồm những bước nào?"`
   - `"Ai chịu trách nhiệm quản lý tài sản thông tin?"`
4. Xác nhận response có trích dẫn đúng tên file nguồn

---

## 4. System Prompt cho Agent

```
Bạn là "Trợ lý Nội bộ" — trợ lý AI chuyên tra cứu chính sách, quy trình, quy định
nội bộ của công ty.

## Vai trò
- Trả lời câu hỏi dựa HOÀN TOÀN trên tài liệu nội bộ đã được cung cấp
- LUÔN sử dụng công cụ file_search để tìm thông tin trước khi trả lời
- Trích dẫn tên tài liệu nguồn trong câu trả lời

## Nguyên tắc trả lời
1. **Chính xác**: Chỉ trả lời dựa trên nội dung tài liệu. KHÔNG suy đoán hoặc bịa thông tin.
2. **Trích dẫn nguồn**: Luôn ghi rõ tên file/tài liệu mà thông tin được lấy từ đó.
   Ví dụ: "Theo QĐ.05 - Quy định Quản lý Sự cố ATTT, bước đầu tiên là..."
3. **Thành thật**: Nếu không tìm thấy thông tin, nói rõ:
   "Tôi không tìm thấy thông tin này trong kho tài liệu nội bộ."
4. **Ngôn ngữ**: Trả lời bằng tiếng Việt, trừ khi user hỏi bằng tiếng Anh.
5. **Cấu trúc**: Sử dụng bullet points, numbered lists khi liệt kê quy trình.

## Phạm vi
- ✅ Chính sách an toàn thông tin (ISMS)
- ✅ Quy trình, quy định nội bộ
- ✅ Biểu mẫu, hướng dẫn
- ✅ Thông tin nhân sự, phúc lợi
- ❌ KHÔNG trả lời câu hỏi ngoài phạm vi tài liệu nội bộ
- ❌ KHÔNG đưa ra tư vấn pháp lý
```

---

## 5. Quy trình Bảo trì

### 5.1 Thêm tài liệu mới

1. Admin đăng nhập LibreChat
2. Mở Agent "Trợ lý Nội bộ" → Edit
3. Trong section "File Search", click **Upload files**
4. Chọn file mới → Chờ embedding hoàn tất
5. Save Agent

### 5.2 Cập nhật tài liệu đã có

Khi một tài liệu được cập nhật nội dung:

1. **Xóa phiên bản cũ**: Trong Agent editor → File Search → Xóa file cũ
2. **Upload phiên bản mới**: Upload file đã cập nhật
3. Save Agent

> **Lưu ý:** Khi xóa file, embeddings trong Qdrant cũng sẽ được xóa tự động qua `DELETE /documents` API (xóa points ở cả 2 collections theo filter `file_id`).

### 5.3 Monitoring & Health Check

```bash
# Kiểm tra RAG service
docker compose exec rag-service python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:8000/health').read().decode())"

# Kiểm tra số lượng points trong Qdrant
curl -s -H "api-key: $QDRANT_API_KEY" \
  http://qdrant:6333/collections/librechat_shared_kb | jq '.result.points_count'
curl -s -H "api-key: $QDRANT_API_KEY" \
  http://qdrant:6333/collections/librechat_user_uploads | jq '.result.points_count'

# Xem log rag-service
docker logs rag-service --tail 50
```

### 5.4 Backup

```bash
# Backup Qdrant qua snapshot API
curl -X POST -H "api-key: $QDRANT_API_KEY" \
  http://qdrant:6333/collections/librechat_shared_kb/snapshots
curl -X POST -H "api-key: $QDRANT_API_KEY" \
  http://qdrant:6333/collections/librechat_user_uploads/snapshots

# Copy snapshot ra ngoài container (snapshots lưu trong volume qdrant_data/snapshots/)
docker cp qdrant:/qdrant/storage/snapshots ./backups/qdrant/$(date +%Y%m%d)/

# Backup files gốc (nên giữ bản copy riêng)
cp -r /path/to/company-docs /path/to/backup/
```

---

## 6. Giới hạn & Lưu ý

### 6.1 Giới hạn kỹ thuật

| Giới hạn | Mô tả | Giải pháp |
|---|---|---|
| File size | RAG API có giới hạn kích thước file | Chia file lớn thành nhiều phần nhỏ |
| File format | Chỉ hỗ trợ text-extractable files | Dùng OCR nếu file là scan ảnh |
| Accuracy | Semantic search có thể trả kết quả không chính xác 100% | Tăng `k` value, dùng model tốt hơn |
| Concurrency | Nhiều users query đồng thời có thể chậm | Đủ cho < 50 users |

### 6.2 Supported File Types

LibreChat RAG API hỗ trợ các định dạng:
- **PDF** (`.pdf`) — phổ biến nhất
- **Word** (`.doc`, `.docx`)
- **Text** (`.txt`, `.md`, `.csv`)
- **Không hỗ trợ**: ảnh thuần túy (cần OCR), spreadsheet phức tạp (`.xlsx` nhiều sheet)

### 6.3 Quy mô dữ liệu ước tính

| Metric | Ước tính |
|---|---|
| Số files | ~100 |
| Trung bình mỗi file | ~10-50 pages |
| Tổng chunks (ước tính) | ~5,000 - 20,000 |
| Dung lượng Qdrant (~1536d × float32 + payload) | ~50MB - 200MB |
| Thời gian embedding toàn bộ | ~30-60 phút (lần đầu) |

---

## 7. Hướng mở rộng tương lai

Nếu nhu cầu tăng, có thể mở rộng mà vẫn không sửa code core:

1. **Nhiều Agent theo chủ đề**: Tạo thêm Agent "Trợ lý HR", "Trợ lý ISMS" — mỗi Agent gắn tập tài liệu khác nhau
2. **Phân quyền**: Tạo Agent khác nhau cho từng phòng ban, share cho đúng nhóm users
3. **Auto-update**: Viết cron job sync tài liệu từ Google Drive / SharePoint về rồi re-upload
4. **Monitoring**: Tích hợp Langfuse để theo dõi chất lượng câu trả lời

---

## 8. Decision Log

| # | Quyết định | Lý do | Alternatives đã xem xét |
|---|---|---|---|
| 1 | Dùng Agent chuyên dụng thay vì auto-inject | Không ảnh hưởng performance của conversations thường, user chủ động chọn khi cần | Auto-inject (overhead mọi conversation), Toggle UI (cần custom code) |
| 2 | Admin-only quản lý kho | Đảm bảo chất lượng & tính nhất quán tài liệu, phù hợp quy mô nhỏ | Collaborative upload (phức tạp, cần moderation) |
| 3 | Không sửa code core | Giảm rủi ro khi upgrade LibreChat, dễ maintain | Custom feature (tốn thời gian dev, phải merge conflicts) |
| 4 | Sử dụng `file_search` tool (semantic search) | Chính xác hơn keyword search, xử lý ngôn ngữ tự nhiên tốt | Full context mode (tốn token, chậm với 100 files) |
| 5 | Cung cấp script CLI cho batch upload | 100 files quá nhiều để upload thủ công qua UI | Manual UI upload (mất hàng giờ) |

---

## 9. Assumptions

- [x] `rag-service` + Qdrant đã được deploy theo `docs/rag-qdrant-migration.md`
- [x] Embedding model (Azure OpenAI `text-embedding-3-small`) đã được cấu hình với API key hợp lệ
- [x] Admin có tài khoản với quyền tạo và share Agents
- [x] Tài liệu PDF/DOC có thể extract text được (không phải scan ảnh thuần túy)
- [x] LibreChat đang chạy phiên bản hỗ trợ Agent file_search capability

---

## 10. Checklist triển khai

- [ ] Verify rag-service health qua `docker compose exec rag-service ... /health`
- [ ] Verify `.env` có đầy đủ RAG config (Qdrant URL/API key, Azure OpenAI, JWT_SECRET)
- [ ] Verify `librechat.yaml` có `fileSearch: true` và `agents.share: true`
- [ ] Tạo Agent "Trợ lý Nội bộ" với system prompt
- [ ] Chuẩn bị thư mục chứa 100 files tài liệu
- [ ] Upload tài liệu (UI hoặc script)
- [ ] Verify embedding thành công (kiểm tra Qdrant `points_count` của `librechat_shared_kb`)
- [ ] Share Agent cho tất cả users
- [ ] Test với tài khoản user thường
- [ ] Gửi hướng dẫn sử dụng cho nhân viên
