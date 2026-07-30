# BÁO CÁO KỸ THUẬT — PHÂN HỆ 3: BACKEND API & UI/UX

**Dự án:** Hệ thống RAG Tra cứu Pháp luật Việt Nam
**Phạm vi:** Phân hệ 3 (Backend API + Giao diện người dùng)
**Trạng thái:** Hoàn thành, chạy độc lập, sẵn sàng tích hợp Phân hệ 1 & 2
**Ngày:** 26/07/2026

---

## 1. Tóm tắt

Phân hệ 3 đã hoàn thành và **chạy được độc lập** — không cần chờ Phân hệ 1 (Data Pipeline) và Phân hệ 2 (Retrieval + LLM) hoàn thiện. Toàn bộ hai phân hệ đó hiện được giả lập bằng một lớp mock có cùng interface với bản thật, nên khi tích hợp chỉ cần thay phần thân của 3 hàm, không sửa API và UI.

Tổng khối lượng: ~970 dòng code, 4 module chính, chạy bằng 1 lệnh duy nhất.

| Hạng mục | Trạng thái |
|---|---|
| FastAPI backend + SSE streaming | ✅ Hoàn thành, đã test |
| Giao diện split-screen (chat trái / toàn văn luật phải) | ✅ Hoàn thành |
| Source Tag → hiển thị toàn văn điều luật gốc | ✅ Hoàn thành + highlight từ khóa |
| Document Store (MongoDB + fallback JSON) | ✅ Hoàn thành |
| Tích hợp LLM qua API (OpenAI/Groq) | ✅ Hoàn thành, có fallback mock |
| UX nâng cao (responsive, dừng stream, copy, lịch sử) | ✅ Hoàn thành |

---

## 2. Những việc đã làm

### 2.1 Kiến trúc và phân lớp

Thiết kế theo nguyên tắc **tách lớp phụ thuộc**: mọi thứ liên quan đến Phân hệ 1 và 2 được gom vào một chỗ duy nhất (`mock_pipeline.py`, `store.py`), phần còn lại (API, UI) không biết dữ liệu đến từ đâu.

```
static/index.html  ──HTTP/SSE──►  main.py (FastAPI)
                                     │
                        ┌────────────┴────────────┐
                        ▼                         ▼
              mock_pipeline.py              store.py
           (giả lập hệ 2: retrieve,     (giả lập hệ 1: MongoDB
            LLM streaming)               hoặc fallback JSON)
```

### 2.2 Danh sách file

| File | Dòng | Vai trò |
|---|---|---|
| `static/index.html` | 516 | Frontend split-screen (HTML/CSS/JS thuần, single-file) |
| `mock_pipeline.py` | 157 | Giả lập retrieval + LLM; tự chuyển sang LLM thật khi có API key |
| `main.py` | 105 | FastAPI: `/`, `/ask` (SSE), `/document/{id}`, `/documents`, `/health` |
| `store.py` | 83 | Data layer: MongoDB (motor) với cơ chế tự fallback JSON |
| `mock_data.json` | — | 6 điều luật thật (Đất đai, Lao động, Dân sự, Hôn nhân & Gia đình) |
| `.env` / `.env.example` | — | Cấu hình API key, MongoDB (đã gitignore) |
| `Dockerfile` | — | Deploy container |

### 2.3 Chức năng đã triển khai

**Backend:**

- `POST /ask` — Server-Sent Events, đẩy từng token khi LLM sinh, kết thúc bằng event `citations` chứa metadata trích dẫn.
- `GET /document/{parent_id}` — trả toàn văn điều luật cho màn hình phải.
- `GET /documents` — danh mục văn bản để người dùng duyệt trực tiếp.
- `GET /health` — trạng thái + backend store đang dùng (`json` hay `mongodb`).

**Frontend:**

- Split-screen 2 cột: chat trái, toàn văn luật phải.
- Hiển thị token real-time kèm con trỏ nhấp nháy.
- Source Tag (Điều + tên Luật + điểm liên quan), click → mở toàn văn ở màn phải, tự tô sáng từ khóa trong câu hỏi và cuộn đến vị trí khớp.
- Responsive: dưới 900px chuyển thành 2 tab.
- Nút dừng sinh câu trả lời, copy câu trả lời, lịch sử chat lưu localStorage, gợi ý câu hỏi, chỉ báo trạng thái kết nối.

---

## 3. Khó khăn gặp phải và cách giải quyết

### 3.1 Phụ thuộc chéo giữa 3 phân hệ — không thể bắt đầu nếu chờ nhau

**Vấn đề:** Phân hệ 3 nằm cuối luồng, về lý thuyết phải chờ hệ 1 có dữ liệu và hệ 2 có retrieval mới bắt đầu được. Nếu chờ thật thì cả 3 người sẽ dồn việc vào cuối, không kịp thời gian.

**Cách giải quyết:** Chốt **contract JSON** giữa 3 phân hệ trước, rồi viết một lớp mock tuân thủ đúng contract đó. Cụ thể định nghĩa 3 hàm với chữ ký cố định:

```python
retrieve(question) -> [{"tag", "parent_id", "score"}]
stream_answer(question, citations) -> async generator yield token
get_parent(parent_id) -> dict theo schema parent chunk
```

**Kết quả:** Phân hệ 3 phát triển song song hoàn toàn độc lập. Khi hệ 1, 2 xong chỉ thay phần thân 3 hàm này, `main.py` / `store.py` / `index.html` không đổi một dòng.

---

### 3.2 Chainlit không hỗ trợ split-screen — spec ban đầu không khả thi

**Vấn đề:** Thiết kế ban đầu chọn Chainlit làm UI vì nhanh, nhưng Chainlit **không có** cơ chế chia màn hình 2 cột thật sự. Chỉ có "side panel" trượt ra khi click element — không đúng yêu cầu hiển thị song song liên tục.

**Cách giải quyết:** Làm 2 bước.

1. **Bản MVP** dùng Chainlit + side panel để có demo chạy sớm (`app.py`).
2. **Bản chính thức** thay bằng frontend HTML/CSS/JS tự viết, do FastAPI serve trực tiếp tại `/`. Split-screen đúng spec, kiểm soát hoàn toàn giao diện, không phụ thuộc version của framework bên thứ ba.

**Đánh dấu quan trọng:** Backend không thay đổi khi đổi frontend — đây là lợi ích trực tiếp của việc tách lớp ở mục 3.1.

---

### 3.3 Streaming vỡ khi truyền qua nhiều tầng

**Vấn đề:** Luồng dữ liệu đi qua 3 tầng (LLM → FastAPI → trình duyệt). Rủi ro: proxy hoặc trình duyệt gom buffer, người dùng phải chờ toàn bộ câu trả lời mới thấy chữ — mất hoàn toàn ý nghĩa của streaming, đặc biệt nghiêm trọng khi thi vì Ollama chạy CPU sinh rất chậm.

**Cách giải quyết:**

- Phía backend: thêm header `Cache-Control: no-cache` và `X-Accel-Buffering: no` để chặn nginx/proxy gom buffer.
- Phía frontend: không dùng `EventSource` (không hỗ trợ POST), mà đọc thủ công qua `resp.body.getReader()`, tự xử lý buffer theo delimiter `\n\n` và **giữ lại phần chưa trọn vẹn** cho lần đọc kế tiếp — tránh lỗi parse JSON khi một event bị cắt giữa hai chunk mạng.

**Kiểm chứng:** Test bằng `curl -N`, xác nhận 273 event token được đẩy dần thay vì đến cùng lúc.

---

### 3.4 Chưa có MongoDB nhưng vẫn phải viết đúng kiến trúc

**Vấn đề:** Kiến trúc yêu cầu Document Store là MongoDB (hệ 1 sẽ ghi vào). Nhưng lúc phát triển chưa có Mongo, mà nếu code cứng theo JSON thì sau này phải viết lại.

**Cách giải quyết:** Viết `store.py` với cơ chế **thử Mongo trước, tự fallback JSON**:

- Khởi động app → ping MongoDB với timeout 2 giây.
- Kết nối được → dùng Mongo, tự seed mock data nếu collection trống (không ghi đè dữ liệu thật của hệ 1), tạo index trên `parent_id`.
- Không kết nối được → im lặng chuyển sang JSON, app vẫn chạy bình thường.
- Endpoint `/health` báo rõ đang dùng backend nào, hiển thị luôn trên header UI.

**Kết quả:** Không ai trong nhóm phải cài MongoDB để chạy demo, nhưng code đã sẵn sàng nhận dữ liệu thật.

---

### 3.5 Chưa có model LLM để test chất lượng câu trả lời

**Vấn đề:** Mock trả câu trả lời ghép cứng — đủ để test UI nhưng không biết luồng RAG thật (bơm context điều luật vào prompt) có hoạt động không.

**Cách giải quyết:** Thêm nhánh gọi LLM qua API chuẩn OpenAI (tương thích cả OpenAI, Groq, OpenRouter, DeepSeek — chỉ đổi `LLM_BASE_URL`). Cơ chế tự chọn:

- Có `LLM_API_KEY` → gọi API thật, bơm toàn văn điều luật tìm được vào prompt, kèm system prompt yêu cầu chỉ trả lời dựa trên context và bắt buộc trích dẫn Điều/Luật.
- Không có key **hoặc API lỗi** → hiển thị cảnh báo rồi tự quay về mock. Hệ thống không bao giờ sập giữa buổi demo.

**Lưu ý khi thi:** Nếu thể lệ bắt buộc chạy local/offline, thay nhánh API bằng Ollama Qwen3 — chỉ sửa một hàm.

---

### 3.6 Các lỗi môi trường trong quá trình cài đặt

| Lỗi | Nguyên nhân | Cách xử lý |
|---|---|---|
| `Router.__init__() got an unexpected keyword argument 'on_startup'` | FastAPI cũ chạy với Starlette mới (Starlette đã bỏ tham số này) | Nâng cấp và ghim `fastapi>=0.115.6` trong `requirements.txt` |
| `numpy` build từ source thất bại, thiếu compiler C++ | Chainlit yêu cầu `numpy<2.0`, bản này không có wheel cho Python 3.13 | Gỡ Chainlit khỏi `requirements.txt` — frontend HTML tự viết không cần đến |
| API key lộ khi cấu hình | Dán key trực tiếp vào code | Chuyển sang `.env` + `python-dotenv`, thêm `.env` vào `.gitignore`, tạo `.env.example` để chia sẻ cấu trúc |

---

### 3.7 Deploy: Hugging Face Spaces đã chuyển sang trả phí

**Vấn đề:** Kế hoạch ban đầu deploy lên HF Spaces với SDK Docker, nhưng HF hiện chỉ còn Static Space miễn phí — không chạy được FastAPI.

**Cách giải quyết:** Khảo sát các nền tảng thay thế:

| Nền tảng | Chi phí | Ưu / Nhược |
|---|---|---|
| **Render Free** | Miễn phí vô thời hạn | Ngủ sau 15 phút, cold start 30–60s |
| **Railway** | $5 credit trial 30 ngày | Không ngủ, mượt hơn, nhưng hết trial phải trả phí |
| **ngrok** | Miễn phí | Có link ngay trong 1 phút, tắt terminal là hết |

Đã chuẩn bị sẵn `Dockerfile` (dùng được cho cả Render và Railway). Khuyến nghị: demo nội bộ dùng ngrok, demo dài hạn dùng Render.

---

## 4. Contract tích hợp với Phân hệ 1 & 2

Phần này là **cam kết interface** — hai phân hệ kia chỉ cần tuân thủ, không phải đọc code của Phân hệ 3.

### 4.1 Phân hệ 1 (Data Pipeline)

Ghi Parent Chunks vào MongoDB, database `legal_rag`, collection `parent_chunks`, khóa duy nhất `parent_id`. Schema bắt buộc:

```json
{
  "parent_id": "bo-luat-lao-dong-2019_dieu-35",
  "law_name": "Bộ luật Lao động 2019",
  "law_no": "45/2019/QH14",
  "article_no": "Điều 35",
  "article_title": "Quyền đơn phương chấm dứt hợp đồng lao động...",
  "full_text": "1. Người lao động có quyền...",
  "issued_date": "2019-11-20",
  "effective_date": "2021-01-01"
}
```

Làm đúng schema này là xong — Phân hệ 3 không cần sửa gì.

### 4.2 Phân hệ 2 (Retrieval + LLM)

Thay thân 2 hàm trong `mock_pipeline.py`:

```python
def retrieve(question: str) -> list[dict]:
    # Hybrid search (Dense + Sparse) → Intersection Pool → Rerank
    # Trả về: [{"tag": "Điều 35, Bộ luật Lao động 2019",
    #           "parent_id": "...", "score": 0.92}, ...]

async def stream_answer(question, citations):
    # Gọi Ollama Qwen3 với stream=True, yield từng token
```

**Điểm mấu chốt:** `parent_id` trong citations của hệ 2 **phải khớp chính xác** `parent_id` trong store của hệ 1. Đây là khóa nối hai màn hình — sai là màn phải không hiển thị được gì.

---

## 5. Kiểm thử đã thực hiện

| Trường hợp | Kết quả |
|---|---|
| SSE streaming end-to-end | ✅ 273 event token đẩy dần, không gom buffer |
| Retrieval đúng ngữ nghĩa | ✅ "nghỉ việc" → Điều 35 BLLĐ; "ly hôn" → Điều 59 LHNGĐ |
| Fallback JSON khi không có MongoDB | ✅ App chạy bình thường, `/health` báo `store: json` |
| Fallback mock khi API key sai | ✅ Hiện cảnh báo trong chat, tiếp tục trả lời bằng mock |
| `parent_id` không tồn tại | ✅ HTTP 404, UI hiện thông báo lỗi |
| Câu hỏi rỗng | ✅ HTTP 400 |
| Câu hỏi ngoài phạm vi | ✅ Trả lời "không tìm thấy quy định", không bịa |
| Cú pháp JavaScript frontend | ✅ `node --check` pass |
| Serve frontend + danh mục văn bản | ✅ HTTP 200 |

---

## 6. Việc còn lại

**Phụ thuộc phân hệ khác:**

- Tích hợp retrieval thật của hệ 2 (thay `retrieve`).
- Tích hợp Ollama Qwen3 (thay `stream_answer`) — bắt buộc nếu thể lệ yêu cầu chạy offline.
- Kết nối MongoDB có dữ liệu thật từ hệ 1 (không cần sửa code).

**Có thể làm độc lập nếu còn thời gian:**

- Hội thoại đa lượt (nhớ ngữ cảnh câu hỏi trước) — cần hệ 2 hỗ trợ query rewriting theo lịch sử.
- Highlight chính xác **khoản** được LLM trích dẫn thay vì highlight từ khóa (cần hệ 2 trả thêm vị trí ký tự).
- Nút đánh giá câu trả lời (👍/👎) để thu thập dữ liệu cải thiện.
- Xuất câu trả lời kèm trích dẫn ra PDF.

---

## 7. Hướng dẫn chạy nhanh

```bash
cd 3_tieng_va_mat_a_phuc
python -m pip install -r requirements.txt

# Tùy chọn: điền LLM_API_KEY vào file .env để dùng LLM thật
python -m uvicorn main:app --reload --port 8000
```

Mở **http://localhost:8000**. Không cần MongoDB, không cần API key — hệ thống tự fallback và vẫn demo đầy đủ mọi tính năng giao diện.
