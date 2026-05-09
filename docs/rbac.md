# Phân Quyền User trong LibreChat (RBAC)

## 1. Tổng Quan Kiến Trúc

LibreChat dùng **hai lớp phân quyền** chồng nhau:

| Lớp | Mục đích | Ví dụ |
|-----|----------|-------|
| **SystemRoles + Permissions** | Kiểm soát tính năng người dùng cuối | Tạo agent, chia sẻ prompt, dùng web search |
| **SystemCapabilities** | Kiểm soát quyền truy cập admin panel | Quản lý users, roles, configs, agents |

---

## 2. Roles Cơ Bản (SystemRoles)

Chỉ có **2 roles tích hợp sẵn** (system roles):

```
SystemRoles.ADMIN  →  "ADMIN"
SystemRoles.USER   →  "USER"
```

### Quy tắc gán role khi đăng ký:
```js
// api/server/services/AuthService.js:228
role: isFirstRegisteredUser ? SystemRoles.ADMIN : SystemRoles.USER
```
> **User đăng ký đầu tiên** tự động thành **ADMIN**. Mọi user sau đó là **USER**.

---

## 3. Cấu Trúc Permission

### PermissionTypes (loại tính năng):
```
PROMPTS          - Tạo/dùng/chia sẻ prompt
BOOKMARKS        - Đánh dấu hội thoại
AGENTS           - Tạo/dùng/chia sẻ AI Agent
MEMORIES         - Tính năng ghi nhớ
MULTI_CONVO      - Chat đa luồng cùng lúc
TEMPORARY_CHAT   - Chat tạm không lưu
RUN_CODE         - Chạy code interpreter
WEB_SEARCH       - Tìm kiếm web
PEOPLE_PICKER    - Xem danh sách users/groups/roles
MARKETPLACE      - Truy cập marketplace
FILE_SEARCH      - Tìm kiếm file
FILE_CITATIONS   - Trích dẫn file trong agents
MCP_SERVERS      - Dùng/tạo/chia sẻ MCP server
REMOTE_AGENTS    - Tích hợp agent API bên ngoài
SKILLS           - Tạo/dùng/chia sẻ Skills
```

### Permissions (hành động):
```
USE          - Được phép sử dụng tính năng
CREATE       - Được tạo mới
UPDATE       - Được cập nhật
READ         - Được đọc
SHARE        - Chia sẻ với người dùng khác (trong org)
SHARE_PUBLIC - Chia sẻ công khai với tất cả
VIEW_USERS   - Xem danh sách users (peoplePicker)
VIEW_GROUPS  - Xem danh sách groups
VIEW_ROLES   - Xem danh sách roles
OPT_OUT      - Từ chối tính năng (memories)
```

---

## 4. Mặc Định Theo Role

### ADMIN — Có tất cả quyền:
| Tính năng | USE | CREATE | SHARE | SHARE_PUBLIC |
|-----------|-----|--------|-------|--------------|
| PROMPTS | ✅ | ✅ | ✅ | ✅ |
| AGENTS | ✅ | ✅ | ✅ | ✅ |
| MCP_SERVERS | ✅ | ✅ | ✅ | ✅ |
| REMOTE_AGENTS | ✅ | ✅ | ✅ | ✅ |
| SKILLS | ✅ | ✅ | ✅ | ✅ |
| MEMORIES | ✅ (+ READ, UPDATE, OPT_OUT) | | | |
| MARKETPLACE | ✅ | | | |
| PEOPLE_PICKER | VIEW_USERS, VIEW_GROUPS, VIEW_ROLES đều ✅ | | | |

### USER — Chỉ được USE (không CREATE, không SHARE):
| Tính năng | USE | CREATE | SHARE | SHARE_PUBLIC |
|-----------|-----|--------|-------|--------------| 
| PROMPTS | ✅ | ❌ | ❌ | ❌ |
| AGENTS | ✅ | ❌ | ❌ | ❌ |
| MCP_SERVERS | ✅ | ❌ | ❌ | ❌ |
| REMOTE_AGENTS | ❌ | ❌ | ❌ | ❌ |
| SKILLS | ✅ | ❌ | ❌ | ❌ |
| MARKETPLACE | ✅ | | | |
| PEOPLE_PICKER | VIEW_USERS/GROUPS/ROLES đều ❌ | | | |

---

## 5. SystemCapabilities — Quyền Admin Panel

Đây là quyền **cao hơn**, dùng để kiểm soát admin features:

```
access:admin      - Truy cập admin panel
read:users        - Xem danh sách users
manage:users      - Chỉnh sửa/xóa users (ngầm định read:users)
read:groups       - Xem groups
manage:groups     - Quản lý groups
read:roles        - Xem roles
manage:roles      - Chỉnh sửa permissions theo role
read:configs      - Xem cấu hình hệ thống
manage:configs    - Chỉnh sửa cấu hình
assign:configs    - Gán cấu hình cho user/group/role
read:usage        - Xem thống kê sử dụng
read:agents       - Xem agents (admin view)
manage:agents     - Quản lý agents toàn hệ thống
manage:mcpservers - Quản lý MCP servers
read:prompts      - Xem prompts (admin view)
manage:prompts    - Quản lý prompts
read:skills       - Xem skills (admin view)
manage:skills     - Quản lý skills
```

### Implication Chain (kế thừa quyền):
```
manage:users    → read:users
manage:groups   → read:groups
manage:roles    → read:roles
manage:configs  → read:configs
manage:agents   → read:agents
manage:prompts  → read:prompts
manage:skills   → read:skills
```

---

## 6. Middleware & API Flow

### Kiểm tra JWT:
```
requireJwtAuth   → xác thực token JWT → populate req.user
```

### Kiểm tra role ADMIN thô:
```js
// api/server/middleware/roles/admin.js
function checkAdmin(req, res, next) {
  if (req.user.role !== SystemRoles.ADMIN) return res.status(403)
}
```

### Kiểm tra Capabilities (tinh vi hơn):
```js
// api/server/middleware/roles/capabilities.js
const manageRoles = requireCapability(SystemCapabilities.MANAGE_ROLES);
// Dùng trong routes như:
router.put('/:roleName/agents', manageRoles, handler);
```

---

## 7. API Endpoints Liên Quan

### Lấy thông tin role:
```
GET /api/roles/:roleName
```
- USER chỉ xem được role của **chính mình**
- Cần `read:roles` capability để xem role khác

### Cập nhật permissions theo role (đều cần `manage:roles`):
```
PUT /api/roles/:roleName/prompts
PUT /api/roles/:roleName/agents
PUT /api/roles/:roleName/memories
PUT /api/roles/:roleName/people-picker
PUT /api/roles/:roleName/mcp-servers
PUT /api/roles/:roleName/marketplace
PUT /api/roles/:roleName/remote-agents
PUT /api/roles/:roleName/skills
```

---

## 8. Tuỳ Chỉnh Qua librechat.yaml

Bạn có thể override mặc định qua file `librechat.yaml`. Ví dụ bật/tắt tính năng cho toàn hệ thống trong section `interface`:

```yaml
# librechat.yaml
interface:
  agents:
    use: true      # ← mapping → AGENTS.USE
    create: true   # ← mapping → AGENTS.CREATE
    share: false   # ← mapping → AGENTS.SHARE
    public: false  # ← mapping → AGENTS.SHARE_PUBLIC
  prompts:
    use: true
    create: true
  webSearch: false  # ← tắt web search cho tất cả
  multiConvo: true
```

> **Lưu ý:** Cấu hình trong `interface` của YAML **seed** vào database permissions khi khởi động. Sau đó có thể chỉnh lại qua Admin Panel.

---

## 9. Cách Thay Đổi Role Của User

### Qua Admin Panel (UI):
1. Đăng nhập với tài khoản ADMIN
2. Vào **Admin** → **Users**
3. Tìm user → Click **Edit** → Thay đổi role

### Qua MongoDB trực tiếp:
```js
db.users.updateOne(
  { email: "user@example.com" },
  { $set: { role: "ADMIN" } }
)
```

### Qua API (cần MANAGE_USERS capability):
```
PATCH /api/admin/users/:userId
{ "role": "ADMIN" }
```

---

## 10. Sơ Đồ Luồng Phân Quyền

```
User đăng nhập
     ↓
requireJwtAuth → populate req.user (role, capabilities)
     ↓
Route handler
     ├── checkAdmin (simple)     → role === "ADMIN" ?
     └── requireCapability(cap)  → hasCapabilityForPrincipals() ?
                                       ↓
                                  getUserPrincipals(user)
                                  → [userId, roleId, groupIds...]
                                       ↓
                                  Query SystemGrant collection
                                  → check nếu có grant cho capability
```

---

## 11. Ghi Chú Thực Tế

- **Không thể xóa ADMIN và USER** (system roles — protected)
- **Custom roles** có thể tạo thêm (ngoài ADMIN/USER) từ Admin Panel
- Khi xóa custom role, users thuộc role đó sẽ bị **tự động chuyển về USER**
- Roles được **cache** (`CacheKeys.ROLES`) để tránh query DB mỗi request
- Permission resolution priority: DB value → YAML interface → roleDefaults

---

## 12. File Tham Khảo

| File | Nội dung |
|------|----------|
| `packages/data-provider/src/roles.ts` | Định nghĩa `SystemRoles`, `roleDefaults` |
| `packages/data-provider/src/permissions.ts` | Định nghĩa `PermissionTypes`, `Permissions`, schemas |
| `packages/data-schemas/src/admin/capabilities.ts` | Định nghĩa `SystemCapabilities` |
| `packages/data-schemas/src/methods/role.ts` | Logic CRUD cho roles |
| `packages/data-schemas/src/types/role.ts` | TypeScript interface `IRole` |
| `api/server/middleware/roles/admin.js` | Middleware `checkAdmin` |
| `api/server/middleware/roles/capabilities.js` | Middleware `requireCapability` |
| `api/server/routes/roles.js` | API endpoints quản lý roles |
| `api/server/services/AuthService.js` | Logic đăng ký + gán role |
