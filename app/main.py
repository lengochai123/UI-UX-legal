"""app/main.py — Khởi tạo FastAPI application.

Chạy:  uvicorn app.main:app --reload --port 8000
UI:    http://localhost:8000
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api.routes import router
from app.core import config
from app.services.store import store


@asynccontextmanager
async def lifespan(_app: FastAPI):
    backend = await store.init()
    print(f"[store] Document store backend: {backend}")
    print(f'[llm]   Chế độ: {"API" if config.LLM_API_KEY else "mock"}')
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Legal RAG — Phân hệ 3 (Backend API & UI)",
        version=__version__,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")
    return app


app = create_app()
