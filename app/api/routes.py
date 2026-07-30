"""app/api/routes.py — Toàn bộ HTTP endpoints của Phân hệ 3.

  GET  /                     -> frontend split-screen
  POST /ask                  -> SSE streaming: token dần + citations
  GET  /document?parent_id=  -> toàn văn 1 Điều luật (màn hình phải)
  GET  /documents            -> danh mục Điều luật
  GET  /health               -> trạng thái + backend store đang dùng
"""
import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.core import config
from app.services import pipeline, websearch
from app.services.store import store

router = APIRouter()


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)


def _sse(data: dict) -> str:
    """Đóng gói 1 event theo chuẩn Server-Sent Events."""
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/", include_in_schema=False)
async def index():
    return FileResponse(config.STATIC_DIR / "index.html")


@router.post("/ask")
async def ask(req: AskRequest):
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Câu hỏi rỗng")

    citations = pipeline.retrieve(question)

    async def event_stream():
        try:
            async for token in pipeline.stream_answer(question, citations):
                yield _sse({"type": "token", "content": token})
            yield _sse({"type": "citations", "items": citations})
        except Exception as e:                      # không để stream chết im lặng
            yield _sse({"type": "error", "message": str(e)})
        yield _sse({"type": "done"})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/documents")
async def list_documents(only_hieu_luc: bool = False):
    """Danh mục Điều luật. `?only_hieu_luc=true` để bỏ văn bản hết hiệu lực."""
    return await store.list_documents(only_hieu_luc=only_hieu_luc)


@router.get("/document")
async def get_document(parent_id: str):
    """Toàn văn 1 Điều luật.

    Dùng query param vì parent_id chứa ký tự '/' (số hiệu dạng 45/2019/QH14)
    -> không đặt được trong path parameter.
    """
    doc = await store.get_parent(parent_id)
    if doc is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy văn bản: {parent_id}")
    return doc


@router.get("/verify")
async def verify(parent_id: str):
    """Kiểm chứng nguồn: tìm điều luật này trên web để người dùng tự đối chiếu.

    Có GOOGLE_API_KEY + GOOGLE_CSE_ID -> kết quả Google Custom Search.
    Không có -> link tra cứu thủ công (vẫn dùng được).
    """
    doc = await store.get_parent(parent_id)
    if doc is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy văn bản: {parent_id}")
    return await websearch.verify_document(doc)


@router.get("/search")
async def search(q: str):
    """Tìm kiếm web tự do (dùng khi người dùng muốn tra thêm)."""
    q = q.strip()
    if not q:
        raise HTTPException(status_code=400, detail="Truy vấn rỗng")
    return await websearch.search(q)


@router.get("/document/{parent_id:path}", include_in_schema=False)
async def get_document_by_path(parent_id: str):
    """Alias tương thích ngược (chỉ dùng được khi parent_id không chứa '/')."""
    return await get_document(parent_id)


@router.get("/health")
async def health():
    return {
        "status": "ok",
        "store_backend": store.backend,
        "llm": "api" if config.LLM_API_KEY else "mock",
        "web_search": "google" if websearch.is_enabled() else "manual",
    }
