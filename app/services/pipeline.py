"""
app/services/pipeline.py — Giả lập Phân hệ 2 (Retrieval + LLM).

HỢP ĐỒNG TÍCH HỢP: khi hệ 2 hoàn thành, chỉ thay thân 2 hàm dưới đây,
KHÔNG sửa app/main.py, app/api/routes.py, static/index.html.

  - retrieve(question)              -> hybrid search + rerank thật
  - stream_answer(question, cites)  -> Ollama Qwen3 streaming

Dữ liệu Điều luật lấy từ store (đã parse từ raw_documents.json hoặc MongoDB).
"""
import asyncio
import re

from app.core import config
from app.ingest import parser as legal_parser

# ------------------------------------------------------------ Nguồn dữ liệu

# Parse sẵn lúc import để retrieve() chạy đồng bộ được.
# Khi có MongoDB, store.py vẫn là nguồn chính thức cho get_parent().
_CHUNKS = legal_parser.parse_all()
_BY_ID = {c["parent_id"]: c for c in _CHUNKS}


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]+", text.lower(), flags=re.UNICODE)


def _tag_of(chunk: dict) -> str:
    """Nhãn trích dẫn hiển thị trên UI: 'Điều 35, Bộ luật Lao động 2019'."""
    return f'{chunk["dieu_so"]}, {chunk["ten_van_ban"]}'


# ------------------------------------------------------------ Retrieval (hệ 2)

def retrieve(question: str, top_k: int | None = None,
             uu_tien_con_hieu_luc: bool | None = None) -> list[dict]:
    """Giả lập hybrid retrieval bằng chấm điểm keyword.

    Trả về đúng schema citation mà hệ 2 sẽ trả:
        [{"tag", "parent_id", "score"}, ...]
    """
    top_k = config.TOP_K if top_k is None else top_k
    if uu_tien_con_hieu_luc is None:
        uu_tien_con_hieu_luc = config.UU_TIEN_CON_HIEU_LUC

    q_tokens = set(_tokenize(question))
    scored = []

    for c in _CHUNKS:
        kw = set()
        for k in c.get("keywords", []):
            kw.update(_tokenize(k))
        title = set(_tokenize(c.get("tieu_de", "")))
        body = set(_tokenize(c.get("noi_dung", "")))

        score = 3 * len(q_tokens & title) + 2 * len(q_tokens & kw) + len(q_tokens & body)

        # Temporal filter: hạ điểm văn bản hết hiệu lực (hệ 2 sẽ lọc bằng metadata Qdrant)
        if uu_tien_con_hieu_luc and c.get("status") != "con_hieu_luc":
            score *= 0.3

        if score > 0:
            scored.append((score, c))

    if not scored:
        return []

    scored.sort(key=lambda x: x[0], reverse=True)
    max_score = scored[0][0]

    return [
        {
            "tag": _tag_of(c),
            "parent_id": c["parent_id"],
            "score": round(s / max_score, 2),
        }
        for s, c in scored[:top_k]
    ]


# ------------------------------------------------------------ LLM

LLM_API_KEY = config.LLM_API_KEY
LLM_BASE_URL = config.LLM_BASE_URL
LLM_MODEL = config.LLM_MODEL

_SYSTEM_PROMPT = (
    "Bạn là trợ lý pháp luật Việt Nam. CHỈ trả lời dựa trên các điều luật "
    "được cung cấp trong context, luôn nêu rõ Điều và tên Luật khi trích dẫn "
    "(in đậm bằng **...**). Nếu điều luật được đánh dấu HẾT HIỆU LỰC, phải "
    "cảnh báo người dùng. Nếu context không đủ thông tin, nói rõ là không tìm "
    "thấy quy định phù hợp. Trả lời ngắn gọn, dễ hiểu."
)


def _build_context(citations: list[dict]) -> str:
    parts = []
    for c in citations:
        d = _BY_ID.get(c["parent_id"])
        if not d:
            continue
        canh_bao = "" if d["status"] == "con_hieu_luc" else " [HẾT HIỆU LỰC]"
        parts.append(
            f'{d["dieu_so"]}, {d["ten_van_ban"]} (số {d["so_hieu_van_ban"]}, '
            f'hiệu lực {d["ngay_hieu_luc"]}){canh_bao}\n'
            f'{d["tieu_de"]}\n{d["noi_dung"]}'
        )
    return "\n\n---\n\n".join(parts)


def _build_answer_mock(question: str, citations: list[dict]) -> str:
    """Câu trả lời giả lập khi không có LLM."""
    if not citations:
        return (
            "Xin lỗi, tôi chưa tìm thấy điều luật phù hợp với câu hỏi của bạn "
            "trong cơ sở dữ liệu hiện tại. Bạn có thể thử hỏi về: nghỉ phép năm, "
            "chấm dứt hợp đồng lao động, thu hồi đất, bồi thường đất, lãi suất vay, "
            "chia tài sản khi ly hôn."
        )

    parts = ["Dựa trên các văn bản pháp luật liên quan, tôi xin trả lời như sau:\n"]
    for c in citations:
        d = _BY_ID.get(c["parent_id"])
        if not d:
            continue
        excerpt = d["noi_dung"].split("\n")[0]
        canh_bao = ""
        if d["status"] != "con_hieu_luc":
            canh_bao = (f' ⚠️ *Lưu ý: văn bản này đã HẾT HIỆU LỰC, được thay thế bởi '
                        f'{d.get("van_ban_thay_the") or "văn bản khác"}.*')
        parts.append(
            f'Theo **{_tag_of(d)}** ({d["tieu_de"]}): {excerpt} '
            f'(Số {d["so_hieu_van_ban"]}, {d["co_quan_ban_hanh"]} ban hành ngày '
            f'{d["ngay_ban_hanh"]}, hiệu lực từ {d["ngay_hieu_luc"]}).{canh_bao}\n'
        )
    parts.append("\nNhấn vào nguồn trích dẫn bên dưới để xem toàn văn điều luật gốc.")
    return "\n".join(parts)


async def _stream_llm_api(question: str, citations: list[dict]):
    """LLM thật qua API chuẩn OpenAI (OpenAI, Groq, OpenRouter, DeepSeek...)."""
    from openai import AsyncOpenAI

    # timeout bắt buộc: không có thì API treo sẽ làm đứng luôn request của người dùng
    client = AsyncOpenAI(
        api_key=LLM_API_KEY,
        base_url=LLM_BASE_URL,
        timeout=config.LLM_TIMEOUT,
        max_retries=1,
    )
    context = _build_context(citations) or "(không tìm thấy điều luật liên quan)"
    stream = await client.chat.completions.create(
        model=LLM_MODEL,
        stream=True,
        temperature=0.2,
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user",
             "content": f"Điều luật liên quan:\n{context}\n\nCâu hỏi: {question}"},
        ],
    )
    async for chunk in stream:
        delta = chunk.choices[0].delta.content
        if delta:
            yield delta


async def _stream_mock(question: str, citations: list[dict]):
    answer = _build_answer_mock(question, citations)
    for token in re.split(r"(\s+)", answer):
        if token:
            yield token
            if config.MOCK_TOKEN_DELAY:
                await asyncio.sleep(config.MOCK_TOKEN_DELAY)


async def stream_answer(question: str, citations: list[dict]):
    """Có LLM_API_KEY -> gọi API thật; không có hoặc lỗi -> fallback mock.
    Khi thi (yêu cầu chạy local): thay nhánh API bằng Ollama Qwen3 streaming.
    """
    if LLM_API_KEY:
        try:
            async for token in _stream_llm_api(question, citations):
                yield token
            return
        except Exception as e:
            yield f"\n\n*(Lỗi gọi LLM API: {e} — chuyển sang câu trả lời mock)*\n\n"
    async for token in _stream_mock(question, citations):
        yield token
