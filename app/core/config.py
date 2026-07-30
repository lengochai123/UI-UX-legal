"""Cấu hình tập trung — mọi biến môi trường và đường dẫn đều đọc từ đây."""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # không có python-dotenv vẫn chạy được
    def load_dotenv(*_a, **_kw):
        return False

# ---------------------------------------------------------------- Đường dẫn
BASE_DIR = Path(__file__).resolve().parents[2]      # gốc project
DATA_DIR = BASE_DIR / "data"
STATIC_DIR = BASE_DIR / "static"
RAW_DOCS_PATH = DATA_DIR / "raw_documents.json"

load_dotenv(BASE_DIR / ".env")

# ---------------------------------------------------------------- LLM (hệ 2)
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "30"))     # giây — tránh treo request

# ---------------------------------------------------------------- Store (hệ 1)
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "legal_rag")
MONGO_COLLECTION = "parent_chunks"
MONGO_TIMEOUT_MS = int(os.getenv("MONGO_TIMEOUT_MS", "2000"))

# ---------------------------------------------------------------- Retrieval
TOP_K = int(os.getenv("TOP_K", "2"))
# Độ trễ giả lập giữa các token khi chạy mock (đặt 0 khi chạy test)
MOCK_TOKEN_DELAY = float(os.getenv("MOCK_TOKEN_DELAY", "0.02"))
UU_TIEN_CON_HIEU_LUC = os.getenv("UU_TIEN_CON_HIEU_LUC", "true").lower() == "true"
