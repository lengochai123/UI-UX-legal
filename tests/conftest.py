"""Cấu hình chung cho test.

Ép chạy ở chế độ MOCK: test không được phụ thuộc API key hay mạng.
Muốn test luồng LLM thật thì chạy riêng, không đưa vào bộ test tự động.
"""
import os

os.environ["LLM_API_KEY"] = ""      # phải set TRƯỚC khi import app.core.config
os.environ["GOOGLE_API_KEY"] = ""   # không gọi Google thật khi test
os.environ["GOOGLE_CSE_ID"] = ""
os.environ["MONGO_TIMEOUT_MS"] = "300"
os.environ["MOCK_TOKEN_DELAY"] = "0"   # bỏ độ trễ giả lập -> test chạy nhanh

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _force_mock_llm(monkeypatch):
    from app.services import pipeline
    monkeypatch.setattr(pipeline, "LLM_API_KEY", "", raising=False)
