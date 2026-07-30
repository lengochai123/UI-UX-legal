"""
main.py — FastAPI Backend (Phân hệ 3).

Chạy:  uvicorn main:app --reload --port 8000
UI:    mở http://localhost:8000  (frontend split-screen)

Endpoints:
  GET  /                     -> frontend split-screen (static/index.html)
  POST /ask                  -> SSE streaming: token dần + citations cuối cùng
  GET  /document/{parent_id} -> toàn văn điều luật (màn hình phải)
  GET  /documents            -> danh sách văn bản trong store
  GET  /health               -> trạng thái + backend store đang dùng
"""
import json
from contextlib import asynccontextmanager
from pathlib import Path

# Nạp .env TRƯỚC khi import pipeline/store (chúng đọc env lúc import)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # không có python-dotenv vẫn chạy được, dùng biến môi trường hệ thống

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

import mock_pipeline as pipeline
from store import store

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    backend = await store.init()
    print(f"[store] Document store backend: {backend}")
    yield


app = FastAPI(title="Legal RAG Backend (Phân hệ 3)", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class AskRequest(BaseModel):
    question: str


def _sse(data: dict) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/ask")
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
        except Exception as e:  # không để stream chết im lặng
            yield _sse({"type": "error", "message": str(e)})
        yield _sse({"type": "done"})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/documents")
async def list_documents(only_hieu_luc: bool = False):
    """Danh mục Điều luật. `?only_hieu_luc=true` để lọc bỏ văn bản hết hiệu lực."""
    return await store.list_documents(only_hieu_luc=only_hieu_luc)


@app.get("/document")
async def get_document(parent_id: str):
    """Toàn văn 1 Điều luật.

    Dùng query param vì parent_id chứa ký tự '/' (số hiệu văn bản dạng 45/2019/QH14)
    -> không thể đặt trong path parameter.
    """
    doc = await store.get_parent(parent_id)
    if doc is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy văn bản: {parent_id}")
    return doc


@app.get("/document/{parent_id:path}")
async def get_document_by_path(parent_id: str):
    """Alias tương thích ngược (chỉ dùng được khi parent_id không có '/')."""
    return await get_document(parent_id)


@app.get("/health")
async def health():
    return {"status": "ok", "store_backend": store.backend}
