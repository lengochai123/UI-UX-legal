"""
app/services/store.py — Data layer (Document Store) của Phân hệ 3.

Nguồn dữ liệu theo thứ tự ưu tiên:
  1. MongoDB `legal_rag.parent_chunks`  (hệ 1 sẽ ghi vào đây)
  2. Parse tại chỗ từ raw_documents.json bằng parser.py (fallback khi chưa có Mongo)

Khi hệ 1 hoàn thành: hệ 1 ghi parent chunks vào collection trên, đúng schema
`parser.PARENT_SCHEMA` — Phân hệ 3 không cần sửa gì.

Cấu hình qua .env (xem app/core/config.py):
  MONGO_URI   (mặc định: mongodb://localhost:27017)
  MONGO_DB    (mặc định: legal_rag)
"""
from app.core import config
from app.ingest import parser as legal_parser

MONGO_URI = config.MONGO_URI
MONGO_DB = config.MONGO_DB
COLLECTION = config.MONGO_COLLECTION
MONGO_TIMEOUT_MS = config.MONGO_TIMEOUT_MS

# Các trường tóm tắt (không kèm noi_dung) cho danh mục văn bản
_SUMMARY_FIELDS = (
    "parent_id", "doc_id", "ten_van_ban", "title", "so_hieu_van_ban",
    "loai_van_ban", "linh_vuc", "pham_vi", "co_quan_ban_hanh", "ngay_ban_hanh",
    "ngay_hieu_luc", "status", "van_ban_thay_the", "chuong", "dieu_so",
    "tieu_de", "so_khoan", "web_url",
)


class DocumentStore:
    def __init__(self):
        self.backend = "json"          # "mongodb" | "json"
        self._collection = None
        self._local: dict[str, dict] = {}

    async def init(self) -> str:
        """Gọi 1 lần lúc khởi động. Trả về tên backend đang dùng."""
        # Luôn parse sẵn từ raw để dùng làm seed / fallback
        chunks = legal_parser.parse_all()
        self._local = {c["parent_id"]: c for c in chunks}
        print(f"[parser] Đã parse {len(chunks)} Điều từ raw_documents.json")

        try:
            from motor.motor_asyncio import AsyncIOMotorClient

            client = AsyncIOMotorClient(MONGO_URI, serverSelectionTimeoutMS=MONGO_TIMEOUT_MS)
            await client.admin.command("ping")
            self._collection = client[MONGO_DB][COLLECTION]

            # Seed nếu trống — không ghi đè dữ liệu thật của hệ 1
            if await self._collection.count_documents({}) == 0:
                await self._collection.insert_many([dict(c) for c in self._local.values()])
            await self._collection.create_index("parent_id", unique=True)
            self.backend = "mongodb"
        except Exception:
            self._collection = None
            self.backend = "json"

        return self.backend

    async def get_parent(self, parent_id: str) -> dict | None:
        if self._collection is not None:
            doc = await self._collection.find_one({"parent_id": parent_id}, {"_id": 0})
            if doc:
                return doc
        return self._local.get(parent_id)

    async def list_documents(self, only_hieu_luc: bool = False) -> list[dict]:
        """Danh mục Điều (không kèm toàn văn) cho UI duyệt."""
        if self._collection is not None:
            docs = await self._collection.find({}, {"_id": 0}).to_list(2000)
        else:
            docs = list(self._local.values())
        if only_hieu_luc:
            docs = [d for d in docs if d.get("status") == "con_hieu_luc"]
        return [{k: d.get(k) for k in _SUMMARY_FIELDS} for d in docs]

    def all_local(self) -> list[dict]:
        """Dữ liệu đã parse tại chỗ — dùng cho mock retrieval (đồng bộ)."""
        return list(self._local.values())


store = DocumentStore()
