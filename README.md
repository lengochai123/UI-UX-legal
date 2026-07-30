# Phân hệ 3 — Backend API & UI/UX (Legal RAG)

Hệ thống RAG tra cứu pháp luật Việt Nam. Phân hệ 3 chạy **độc lập hoàn toàn**: Phân hệ 1 (Data Pipeline) và Phân hệ 2 (Retrieval + LLM) hiện được giả lập, tích hợp sau chỉ cần thay 2 hàm.

## Chạy

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000     # hoặc: python run.py
```

Mở **http://localhost:8000**. Không cần MongoDB, không cần API key — hệ thống tự fallback và vẫn demo đầy đủ.

Cấu hình (tùy chọn): copy `.env.example` → `.env` rồi điền.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `LLM_API_KEY` | *(rỗng)* | Có key → gọi LLM thật; rỗng hoặc lỗi → mock |
| `LLM_BASE_URL` | `https://api.groq.com/openai/v1` | Đổi sang `https://api.openai.com/v1` nếu dùng OpenAI |
| `LLM_MODEL` | `llama-3.3-70b-versatile` | VD: `gpt-4o-mini` |
| `MONGO_URI` | `mongodb://localhost:27017` | Không kết nối được → tự parse tại chỗ từ JSON |
| `TOP_K` | `2` | Số điều luật đưa vào context |

## Cấu trúc

```
├── app/
│   ├── main.py               # Khởi tạo FastAPI
│   ├── api/routes.py         # Toàn bộ endpoints
│   ├── core/config.py        # Đọc .env, đường dẫn
│   ├── ingest/parser.py      # ⟵ HỆ 1: parse text thô → Parent Chunks cấp Điều
│   └── services/
│       ├── pipeline.py       # ⟵ HỆ 2: retrieve + LLM streaming (đang mock)
│       └── store.py          # Document Store: MongoDB, fallback JSON
├── data/raw_documents.json   # Dữ liệu thô đúng format crawl vbpl.vn
├── static/index.html         # Frontend split-screen (single-file)
├── tests/                    # 21 test — pytest
├── docs/BAO_CAO_PHAN_HE_3.md
├── run.py · Dockerfile · requirements.txt
```

## Endpoints

| Method | Path | Mô tả |
|---|---|---|
| GET | `/` | Frontend split-screen |
| POST | `/ask` | SSE streaming: token dần + event `citations` |
| GET | `/document?parent_id=` | Toàn văn 1 Điều luật |
| GET | `/documents?only_hieu_luc=` | Danh mục Điều luật |
| GET | `/health` | Trạng thái + store backend + chế độ LLM |
| GET | `/docs` | Swagger UI (FastAPI tự sinh) |

⚠️ `/document` dùng **query param** vì `parent_id` chứa dấu `/` (số hiệu dạng `45/2019/QH14`).

Định dạng SSE:
```
data: {"type": "token", "content": "Dựa"}
data: {"type": "citations", "items": [{"tag": "...", "parent_id": "...", "score": 1.0}]}
data: {"type": "done"}
```

## Luồng dữ liệu

```
data/raw_documents.json   app/ingest/parser.py        app/services/store.py
(bản ghi crawl vbpl,   →  (tách Chương/Điều/Khoản,  →  (MongoDB | parse tại chỗ)
 markdown = text phẳng)    lọc tham chiếu chéo)
```

Parser xử lý được các ca khó của dữ liệu thật: text phẳng không xuống dòng, tham chiếu chéo (`quy định tại Điều 29` không bị nhận nhầm thành Điều mới), văn bản cũ không có tiêu đề Điều, tự suy ra trạng thái hết hiệu lực từ quan hệ thay thế giữa các văn bản.

Xem kết quả parse: `python -m app.ingest.parser`

## Tích hợp hệ 1, 2

**Hệ 1** — ghi Parent Chunks vào MongoDB `legal_rag.parent_chunks`, khóa `parent_id`, theo `parser.PARENT_SCHEMA`. Không cần sửa gì phía hệ 3.

**Hệ 2** — thay thân 2 hàm trong `app/services/pipeline.py`:

```python
def retrieve(question) -> [{"tag", "parent_id", "score"}]   # hybrid search + rerank
async def stream_answer(question, citations)                # Ollama Qwen3 stream
```

`parent_id` trong citation của hệ 2 **phải khớp chính xác** `parent_id` trong store của hệ 1 — đây là khóa nối hai màn hình.

## Test

```bash
pytest              # 21 test: parser (11) + API (10)
```

Test luôn chạy ở chế độ mock (xem `tests/conftest.py`), không phụ thuộc mạng hay API key.

## Deploy

Docker (Render, Railway, HF Spaces trả phí):
```bash
docker build -t legal-rag . && docker run -p 7860:7860 legal-rag
```

Render free tier: Build `pip install -r requirements.txt`, Start `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, thêm `LLM_API_KEY` ở tab Environment.
