# Phân hệ 3 — Backend API & UI/UX (Legal RAG)

Bản hoàn chỉnh độc lập của Phân hệ 3: **split-screen UI thật** + **MongoDB (tự fallback JSON)** + SSE streaming. Hệ 1, 2 được giả lập bởi `mock_pipeline.py`.

## Cấu trúc

| File | Vai trò |
|---|---|
| `static/index.html` | **Frontend split-screen**: chat trái (streaming + Source Tag), toàn văn luật phải |
| `main.py` | FastAPI: serve UI, `/ask` (SSE), `/document?parent_id=`, `/documents`, `/health` |
| `store.py` | Data layer: MongoDB (motor) — tự seed, **tự fallback parse tại chỗ nếu không có Mongo** |
| `parser.py` | **Hierarchical Parser**: bản ghi crawl (text phẳng) → Parent Chunks cấp Điều |
| `raw_documents.json` | Dữ liệu thô đúng format crawl vbpl.vn (6 văn bản, trường `markdown` là text phẳng) |
| `mock_pipeline.py` | Giả lập hệ 2: `retrieve()`, `stream_answer()` |
| `app.py` | (Tùy chọn) UI Chainlit bản cũ |

Xem cấu trúc parse được: `python parser.py`

## Chạy

```bash
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

Mở **http://localhost:8000** — split-screen sẵn sàng. Không cần cài gì thêm: không có MongoDB thì hệ thống tự dùng JSON (xem góc phải header: `store: json` hoặc `store: mongodb`).

Có MongoDB (tùy chọn):
```bash
# docker run -d -p 27017:27017 mongo
MONGO_URI=mongodb://localhost:27017 uvicorn main:app --port 8000
```

### Dùng LLM thật qua API key (tùy chọn, để test — khi thi thay bằng Ollama)

```bash
# Windows CMD
set LLM_API_KEY=your-key
python -m uvicorn main:app --reload --port 8000

# PowerShell
$env:LLM_API_KEY="your-key"; python -m uvicorn main:app --reload --port 8000
```

Mặc định gọi Groq (`llama-3.3-70b-versatile`, có gói miễn phí). Đổi provider bằng
`LLM_BASE_URL` + `LLM_MODEL` (tương thích mọi API chuẩn OpenAI: OpenRouter, DeepSeek...).
Không có key hoặc API lỗi → **tự fallback về mock**, hệ thống không bao giờ chết.

Câu hỏi thử: nghỉ việc báo trước bao nhiêu ngày · lãi suất cho vay tối đa · ly hôn chia tài sản · thu hồi đất trường hợp nào.

## Luồng hoạt động

1. Người dùng gõ câu hỏi → `POST /ask` → backend stream SSE từng token, kết thúc bằng event `citations`.
2. UI hiển thị token real-time, render Source Tag (kèm score) dưới câu trả lời.
3. Click tag (hoặc chọn từ danh mục) → `GET /document/{parent_id}` → toàn văn điều luật hiện ở màn phải. Nguồn số 1 tự mở sẵn.

Định dạng SSE:
```
data: {"type": "token", "content": "Dựa"}
...
data: {"type": "citations", "items": [{"tag": "...", "parent_id": "...", "score": 1.0}]}
data: {"type": "done"}
```

## Luồng dữ liệu

```
raw_documents.json          parser.py                    store.py
(RawDocument, text thuần) → (regex Chương/Điều/Khoản) → (MongoDB | tại chỗ)
                                     ↓
                          Parent Chunks (cấp Điều)
```

`RawDocument` là dữ liệu hệ 1 crawl về — `noi_dung` là **text thuần** chứa nhiều Điều.
`parser.py` tách thành Parent Chunk cấp Điều, kế thừa metadata văn bản, đồng thời
trích `ngay_hieu_luc` và `van_ban_thay_the` bằng regex từ Điều khoản thi hành.

## Hợp đồng tích hợp với hệ 1, 2

**Hệ 1 (Data):** ghi Parent Chunks vào MongoDB `legal_rag.parent_chunks`, khóa `parent_id`, theo đúng schema `parser.PARENT_SCHEMA` — xong, không cần sửa gì phía hệ 3.

⚠️ **Lưu ý quan trọng:** `parent_id` chứa dấu `/` (do số hiệu dạng `45/2019/QH14`) nên endpoint dùng **query param** `/document?parent_id=...`, không dùng path param.

**Hệ 2 (Retrieval + LLM):** thay ruột 2 hàm trong `mock_pipeline.py`:
- `retrieve(question)` → hybrid search + rerank thật, trả `[{"tag", "parent_id", "score"}]`
- `stream_answer(question, citations)` → async generator đọc stream từ Ollama Qwen3

`main.py`, `store.py`, `static/index.html` **không đổi dòng nào** khi tích hợp.

## Đã test

- SSE streaming end-to-end (token dần + citations đúng schema)
- Retrieve đúng điều luật theo từ khóa (nghỉ việc → Điều 35 BLLĐ, ly hôn → Điều 59 LHNGĐ)
- Fallback JSON khi không có MongoDB
- 404 với `parent_id` không tồn tại, 400 với câu hỏi rỗng
- Serve frontend tại `/`, danh mục văn bản tại `/documents`
