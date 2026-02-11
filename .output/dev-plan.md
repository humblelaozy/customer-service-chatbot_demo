# 客服填单系统 — 开发步骤清单

**版本**：V1.1（知识库管理升级版）  
**依据**：`.output/PRD.md`（原型三「卡片与分区」+ 知识库管理升级）  
**更新日期**：2026-02-07  
**原则**：按页面分步开发，每步完成「接口设计 → 后端 → 前端 → 用户测试」，**测试通过后再进入下一步**。

---

## 前置约定

- **技术栈**：前端 Vue 3 + TypeScript；后端 Python 3.11+ / FastAPI / PyCore；数据库 SQLite + aiosqlite。
- **单步节奏**：接口设计 → 后端实现 → 前端实现 → 用户测试 → ✅ 通过后进入下一界面。
- **测试记录**：建议在项目内维护 `测试接口.txt`（或等价文档），记录每步接口/页面测试结果。

---

## 阶段 0：基础准备（无独立页面，必须先完成）

在开发「登录页」之前完成，为后续所有页面提供基础设施。

| 序号 | 内容 | 产出/验收 |
|------|------|-----------|
| 0.1 | **数据库设计** | 表结构确定：user、session、ticket、message、qa、vector_chunk、quality_score（与 PRD 数据契约一致） |
| 0.2 | **ORM 与建表** | SQLAlchemy 模型、迁移或 `create_all`，本地可连库、表存在 |
| 0.3 | **配置与认证基础** | app.toml 等：database_url、JWT/ session 密钥、LLM/embedding 配置；认证方式选定（JWT 或 Session），依赖 `get_current_user` 可用（可先写死或查 user 表） |
| 0.4 | **测试账号** | 至少一个可用账号（如 PRD：admin/123456），可写死或入库 |

**阶段 0 验收**：后端能启动，能连库，认证依赖可被路由使用（不要求已有登录页）。

---

## 步骤 1：登录页

**目标**：用户输入账密登录，成功后进入员工端（或带顶栏的默认页）。

### 1.1 接口设计

| 方法 | 路径 | 说明 | 请求体/参数 | 响应 |
|------|------|------|-------------|------|
| POST | `/api/auth/login` | 登录 | `username`, `password` | token + 用户信息（或 session 成功标识） |
| GET  | `/api/auth/me`（可选） | 当前用户信息 | 需认证 | 用户 id、username 等 |

### 1.2 后端开发

- 路由：`auth` 路由（如 `app/api/routes/auth.py` 或 `routes_auth.py`）。
- 逻辑：校验用户名密码（测试账号或 user 表），签发 JWT / 写 Session，返回约定结构。
- 错误：401、错误码与文案（如「用户名或密码错误」）。

### 1.3 前端开发

- 登录页：卡片式布局（与 PRD 原型一致），输入用户名、密码，登录按钮。
- 请求：调用 `POST /api/auth/login`，保存 token（或 session）。
- 成功：跳转到员工端（或带顶栏的默认首页）。

### 1.4 用户测试

- [ ] 使用 admin/123456 登录成功，跳转正确。
- [ ] 错误账密返回明确错误提示。
- [ ] 未登录访问需认证接口返回 401（若已实现 /auth/me 或受保护路由）。

**✅ 步骤 1 通过后，再进入步骤 2。**

---

## 步骤 2：员工端

**目标**：顶栏（员工端/坐席/质检/知识库 + 当前用户）、左侧会话列表、中间聊天区、发送消息得智能回复、转人工生成工单。

### 2.1 接口设计

| 方法 | 路径 | 说明 | 请求体/参数 | 响应 |
|------|------|------|-------------|------|
| GET  | `/api/sessions` | 当前用户的会话列表 | 需认证 | `[{ session_id, title, updated_at, is_finished, ticket_id? }]` |
| POST | `/api/sessions` | 创建新会话 | 可选 title | `{ session_id, title }` |
| GET  | `/api/sessions/{session_id}/messages` | 某会话的消息列表 | 需认证 | `[{ role, content, created_at }]` |
| POST | `/api/sessions/{session_id}/chat` | 发送一条消息并得到回复（QA→意图→向量→LLM） | `{ query }` | `{ user_message, assistant_message }` 或流式（若做） |
| POST | `/api/sessions/{session_id}/transfer` | 转人工（创建工单，会话标记已转人工） | 无 | `{ ticket_id }` |

### 2.2 后端开发

- 路由：`sessions` 相关路由。
- 服务：回复链（QA 检索 → 意图识别 → 向量检索 → LLM）、会话与消息持久化、转人工时创建工单（status=未解决）。
- 依赖：QA 表、向量表、LLM/Embedding（可先 mock 或简化，保证流程通）。

### 2.3 前端开发

- 公共布局：顶栏（四个入口 Tab + 当前用户），未选时默认进入员工端。
- 员工端页面：左侧「会话列表」卡片（●/○ 区分已完成/进行中，+ 新对话），中间「当前会话」卡片（消息流 + 输入框 + 发送），底部操作卡片「转人工」。

### 2.4 用户测试

- [ ] 会话列表正确展示，新建会话、切换会话正常。
- [ ] 发送消息能收到回复（QA 命中或向量+LLM 回复）。
- [ ] 转人工后当前会话显示已转人工/工单号，坐席端后续能见到该工单（可到步骤 3 再完整验证）。

**✅ 步骤 2 通过后，再进入步骤 3。**

---

## 步骤 3：坐席端

**目标**：左侧工单列表（Tab：未解决/解决中/已解决），中间工单对话，坐席回复与员工端双向同步，智能回答、完结填单。

### 3.1 接口设计

| 方法 | 路径 | 说明 | 请求体/参数 | 响应 |
|------|------|------|-------------|------|
| GET  | `/api/tickets` | 工单列表 | `status?`（未解决/解决中/已解决） | `[{ ticket_id, session_id, user_id, status, created_at }]` |
| GET  | `/api/tickets/{ticket_id}` | 工单详情（含会话摘要等） | 需认证 | 工单信息 |
| GET  | `/api/tickets/{ticket_id}/messages` | 工单消息列表（员工+助手+坐席） | 需认证 | `[{ role, content, created_at, source? }]` |
| POST | `/api/tickets/{ticket_id}/reply` | 坐席回复 | `{ content }` | `{ message_id }` 或消息对象 |
| POST | `/api/tickets/{ticket_id}/smart-reply` | 智能回答（向量+LLM 建议） | 可选 `context` | `{ suggested_reply }`（或直接写入消息按产品定） |
| POST | `/api/tickets/{ticket_id}/close` | 完结填单 | 无 | 工单 status=已解决 |

### 3.2 后端开发

- 路由：`tickets` 相关路由。
- 服务：工单列表按状态筛选、消息列表按 ticket 查、坐席回复写入 message（role=agent）、智能回答服务（当前对话关键词+向量检索+LLM）、完结更新工单状态。
- 消息同步：MVP 可用短轮询（如 GET messages）；V2 可改为 WebSocket。

### 3.3 前端开发

- 坐席端页面：左侧「工单列表」卡片（Tab：未解决 | 解决中 | 已解决），中间「工单对话」卡片（消息流 + 回复输入 + 发送），操作卡片「智能回答」「完结填单」。

### 3.4 用户测试

- [ ] 工单列表按 Tab 正确筛选，选中工单加载对话。
- [ ] 坐席回复后，员工端（刷新或轮询）能看到新消息。
- [ ] 智能回答能给出建议并可用（填入或发送）。
- [ ] 完结填单后工单进入「已解决」，员工端会话只读（若已实现只读逻辑）。

**✅ 步骤 3 通过后，再进入步骤 4。**

---

## 步骤 4：质检

**目标**：左侧已完成工单列表，中间评分卡片（准确度/态度/时效 1–5 + 评语），提交评分。

### 4.1 接口设计

| 方法 | 路径 | 说明 | 请求体/参数 | 响应 |
|------|------|------|-------------|------|
| GET  | `/api/quality/tickets` | 已解决工单列表（待质检） | 需认证 | `[{ ticket_id, session_id, created_at, closed_at }]` |
| GET  | `/api/quality/tickets/{ticket_id}/score` | 某工单是否已评分（可选） | 需认证 | 有则返回评分详情 |
| POST | `/api/quality/tickets/{ticket_id}/score` | 提交评分 | `accuracy_score, attitude_score, timeliness_score, comment?` | 成功标识 |

### 4.2 后端开发

- 路由：`quality` 相关路由。
- 服务：查询 status=已解决 的工单；写入 quality_score 表（ticket_id、三项 1–5、comment）。

### 4.3 前端开发

- 质检页面：左侧「已完成工单」卡片，中间「评分」卡片（准确度/态度/时效 各 1–5 单选，评语输入，提交评分按钮）。

### 4.4 用户测试

- [ ] 仅展示已解决工单，选中工单可查看对话（若需）。
- [ ] 三项分数与评语可填写并提交成功，再次进入该工单可看到已评分（若实现 GET score）。

**✅ 步骤 4 通过后，再进入步骤 5。**

---

## 步骤 5：知识库（知识管理平台）

**目标**：完整知识管理平台，包括文件上传处理、文件管理、切片管理（查看/编辑/删除）、QA 管理（查看/编辑/删除）、手动知识录入、检索测试。

> 步骤 5 拆分为 5 个子步骤（5a-5e），按顺序开发，每个子步骤完成「后端 → 前端 → 用户测试」。

---

### 步骤 5a：文件管理（上传 + 文件列表 + 删除）

#### 5a.1 接口设计

| 方法 | 路径 | 说明 | 请求体/参数 | 响应 |
|------|------|------|-------------|------|
| POST | `/api/knowledge/upload` | 上传 .md 文件 | multipart/form-data, file | `{ file_name, status, chunks_count, qa_count }` |
| GET | `/api/knowledge/files` | 已上传文件列表 | 需认证 | `[{ id, file_name, status, chunks_count, qa_count, created_at }]` |
| DELETE | `/api/knowledge/files/{file_name}` | 删除文件（级联清除切片+QA） | 需认证 | `{ deleted_chunks, deleted_qa }` |

#### 5a.2 后端开发

- 路由：`knowledge` 路由中新增 files 端点。
- 服务：上传流程不变（切片→向量化+QA 生成）；新增文件列表查询（upload_records 表）；新增文件删除（级联清除向量库中 source_file 匹配的切片 + qa_pairs 中 source 匹配的 QA）。

#### 5a.3 前端开发

- 知识库页面改为 Tab 式多面板布局，首个 Tab "文件管理"。
- 上传区（拖拽/选择 .md） + 已上传文件列表（文件名、状态、切片数、QA 数、时间、删除按钮）。
- 删除文件需二次确认弹窗。

#### 5a.4 用户测试

- [ ] 上传 .md 成功，返回处理结果（切片数、QA 数）。
- [ ] 文件列表正确展示所有已上传文件。
- [ ] 删除文件后，文件从列表消失，对应的切片和 QA 也被清除。

**✅ 5a 通过后进入 5b。**

---

### 步骤 5b：切片管理（查看/编辑/删除）

#### 5b.1 接口设计

| 方法 | 路径 | 说明 | 请求体/参数 | 响应 |
|------|------|------|-------------|------|
| GET | `/api/knowledge/chunks` | 切片列表 | ?source_file=xx&page=1&page_size=20 | `{ items: [{id,content,source_file,chunk_index,created_at}], total, page, page_size }` |
| PUT | `/api/knowledge/chunks/{chunk_id}` | 编辑切片（重新向量化） | `{ content }` | `{ id, content, source_file }` |
| DELETE | `/api/knowledge/chunks/{chunk_id}` | 删除单个切片 | 需认证 | `{ success }` |

#### 5b.2 后端开发

- 路由：chunks 端点（列表、编辑、删除）。
- 服务：查询向量库切片（支持 source_file 筛选和分页）；编辑切片时重新计算 embedding 并更新向量库；删除切片从向量库移除。

#### 5b.3 前端开发

- Tab "切片管理" 面板：文件筛选下拉 + 切片列表（序号、内容预览截断100字、来源文件、操作按钮）。
- 点击"编辑"展开编辑区（textarea + 保存/取消）；保存时提示"将重新向量化"。
- 删除需二次确认。

#### 5b.4 用户测试

- [ ] 切片列表正确展示，筛选功能正常。
- [ ] 编辑切片内容并保存成功，内容更新。
- [ ] 删除切片后从列表消失。

**✅ 5b 通过后进入 5c。**

---

### 步骤 5c：QA 管理（查看/编辑/删除）

#### 5c.1 接口设计

| 方法 | 路径 | 说明 | 请求体/参数 | 响应 |
|------|------|------|-------------|------|
| GET | `/api/knowledge/qa` | QA 列表 | ?source=xx&is_manual=true&page=1&page_size=20 | `{ items: [{id,question,answer,source,is_manual,created_at}], total, page, page_size }` |
| PUT | `/api/knowledge/qa/{qa_id}` | 编辑 QA | `{ question, answer }` | `{ id, question, answer, source }` |
| DELETE | `/api/knowledge/qa/{qa_id}` | 删除 QA | 需认证 | `{ success }` |

#### 5c.2 后端开发

- 路由：qa 端点（列表、编辑、删除）。
- 服务：查询 qa_pairs 表（支持 source 筛选、is_manual 筛选、分页）；编辑更新 question/answer 和 updated_at；删除从 qa_pairs 表移除。
- 数据模型变更：QA 表增加 `is_manual`(bool)、`updated_at`(datetime) 字段。

#### 5c.3 前端开发

- Tab "QA 管理" 面板：来源筛选下拉（含"手动录入"选项）+ QA 列表（问题预览、答案预览、来源、类型标签 AI/手动、操作按钮）。
- 点击"编辑"展开编辑区（问题 + 答案两个 textarea + 保存/取消）。
- 删除需二次确认。

#### 5c.4 用户测试

- [ ] QA 列表正确展示，筛选功能正常（按来源、按类型）。
- [ ] 编辑 QA 问答内容并保存成功。
- [ ] 删除 QA 后从列表消失。

**✅ 5c 通过后进入 5d。**

---

### 步骤 5d：手动录入

#### 5d.1 接口设计

| 方法 | 路径 | 说明 | 请求体/参数 | 响应 |
|------|------|------|-------------|------|
| POST | `/api/knowledge/manual/qa` | 手动添加 QA 对 | `{ question, answer, source? }` | `{ id, question, answer, source, is_manual }` |
| POST | `/api/knowledge/manual/chunk` | 手动添加文本片段（自动向量化） | `{ content, source? }` | `{ id, content, source_file }` |

#### 5d.2 后端开发

- 路由：manual 端点。
- 服务：手动 QA — 写入 qa_pairs 表，is_manual=true，source 默认"手动录入"；手动文本片段 — 计算 embedding 后写入向量库，source_file 默认"手动录入"。

#### 5d.3 前端开发

- Tab "手动录入" 面板：模式切换（录入 QA 对 / 录入文本片段）。
- QA 模式：问题 + 答案 + 来源标注（选填）+ 提交按钮。
- 文本片段模式：文本内容 + 来源标注（选填）+ 提交按钮（提示"将自动向量化"）。
- 底部显示最近 5 条手动录入记录。

#### 5d.4 用户测试

- [ ] 手动录入 QA 对成功，在 "QA 管理" Tab 中可见（类型标签为"手动"）。
- [ ] 手动录入文本片段成功，在 "切片管理" Tab 中可见（来源为"手动录入"）。
- [ ] 员工端对话可命中手动录入的 QA 或切片内容。

**✅ 5d 通过后进入 5e。**

---

### 步骤 5e：检索测试

#### 5e.1 接口设计

| 方法 | 路径 | 说明 | 请求体/参数 | 响应 |
|------|------|------|-------------|------|
| POST | `/api/knowledge/search-test` | 检索测试 | `{ query, top_k? }` | `{ chunks: [{content, score, source_file}], qa: [{question, answer, source}] }` |

#### 5e.2 后端开发

- 路由：search-test 端点。
- 服务：接收 query，并行执行向量检索（embed query → 向量库 cosine search top_k）+ QA 关键词匹配（qa_pairs 表 LIKE 搜索 top_k），返回两组结果。纯查询，不写入任何数据。

#### 5e.3 前端开发

- Tab "检索测试" 面板：查询输入框 + 检索按钮。
- 结果双栏布局：左栏"向量检索结果"（Top-5 切片 + 相似度分数 + 来源）、右栏"QA 匹配结果"（Top-5 问答对 + 来源）。

#### 5e.4 用户测试

- [ ] 输入查询，返回向量检索和 QA 匹配结果。
- [ ] 新上传或手动录入的知识能被正确检索到。
- [ ] 检索操作不产生新数据。

**✅ 步骤 5e 通过后，整站 MVP 开发完成。**

---

## 步骤总览

| 步骤 | 页面 | 接口设计 | 后端 | 前端 | 用户测试 |
|------|------|----------|------|------|----------|
| 0 | （基础） | — | 库表、配置、认证、测试账号 | — | 后端启动、认证可用 |
| 1 | 登录 | 1.1 | 1.2 | 1.3 | 1.4 |
| 2 | 员工端 | 2.1 | 2.2 | 2.3 | 2.4 |
| 3 | 坐席端 | 3.1 | 3.2 | 3.3 | 3.4 |
| 4 | 质检 | 4.1 | 4.2 | 4.3 | 4.4 |
| 5a | 知识库 — 文件管理 | 5a.1 | 5a.2 | 5a.3 | 5a.4 |
| 5b | 知识库 — 切片管理 | 5b.1 | 5b.2 | 5b.3 | 5b.4 |
| 5c | 知识库 — QA 管理 | 5c.1 | 5c.2 | 5c.3 | 5c.4 |
| 5d | 知识库 — 手动录入 | 5d.1 | 5d.2 | 5d.3 | 5d.4 |
| 5e | 知识库 — 检索测试 | 5e.1 | 5e.2 | 5e.3 | 5e.4 |

---

## 备注

- **后端虚拟环境**：推荐使用 venv。在项目根目录执行 `sh scripts/setup_venv.sh` 创建 `.venv` 并安装依赖；激活后启动后端（macOS/Linux: `source .venv/bin/activate`，Windows: `.venv\Scripts\activate`）。**不激活也可启动**：`sh scripts/run_backend.sh`（会使用 `.venv` 内的 Python 执行 uvicorn）。`.venv/` 已加入 `.gitignore`。
- **接口设计**：可与后端实现合并为「先定契约再编码」；若前后端分离协作，建议先出 OpenAPI/Swagger 或共享类型。
- **测试**：每步建议更新 `测试接口.txt`（或等价文档），标记通过/失败与问题，便于回归。
- **依赖**：步骤 2 依赖阶段 0 与步骤 1；步骤 3 依赖工单数据（来自步骤 2 转人工）；步骤 4 依赖已解决工单（来自步骤 3 完结）；步骤 5 可与 2–4 共用同一顶栏与认证，业务相对独立。
- **版本与 CHANGELOG**：每完成一步或一个里程碑，可更新版本号与 `docs/CHANGELOG.md`（若存在）。
