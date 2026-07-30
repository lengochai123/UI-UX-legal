"""app/services/websearch.py — Kiểm chứng nguồn bằng Google Custom Search.

Mục đích: người dùng đọc toàn văn điều luật ở màn phải, đồng thời thấy các
đường dẫn tới trang pháp luật chính thống để tự đối chiếu — chống việc hệ
thống trích dẫn sai hoặc dùng văn bản đã hết hiệu lực.

Có GOOGLE_API_KEY + GOOGLE_CSE_ID -> gọi API thật.
Không có / lỗi / hết quota -> trả về link tra cứu thủ công (vẫn dùng được).
"""
import time
import urllib.parse

import httpx

from app.core import config

ENDPOINT = "https://www.googleapis.com/customsearch/v1"

# Cache theo truy vấn: Google CSE free chỉ 100 lượt/ngày, không nên gọi lặp
_CACHE: dict[str, tuple[float, dict]] = {}
_CACHE_TTL = 60 * 60 * 6        # 6 giờ


def is_enabled() -> bool:
    return bool(config.GOOGLE_API_KEY and config.GOOGLE_CSE_ID)


def build_query(doc: dict) -> str:
    """Truy vấn kiểm chứng từ metadata điều luật.

    VD: '"Điều 35" "Bộ luật Lao động" 45/2019/QH14'
    Đặt trong ngoặc kép để Google khớp chính xác cụm.
    """
    parts = [f'"{doc.get("dieu_so", "")}"']
    ten = doc.get("ten_van_ban") or ""
    # Bỏ năm ở cuối để không thu hẹp quá mức
    ten_goc = ten.rsplit(" ", 1)[0] if ten[-4:].isdigit() else ten
    if ten_goc:
        parts.append(f'"{ten_goc}"')
    if doc.get("so_hieu_van_ban"):
        parts.append(doc["so_hieu_van_ban"])
    return " ".join(p for p in parts if p.strip('"'))


def manual_links(query: str) -> list[dict]:
    """Link tra cứu thủ công — dùng khi không có API key hoặc API lỗi."""
    q = urllib.parse.quote(query)
    return [
        {
            "title": "Tìm trên Google",
            "link": f"https://www.google.com/search?q={q}",
            "snippet": "Mở kết quả tìm kiếm đầy đủ trong tab mới.",
            "source": "google.com",
        },
        {
            "title": "Tra cứu tại vbpl.vn (Cơ sở dữ liệu quốc gia)",
            "link": f"https://www.google.com/search?q={q}+site:vbpl.vn",
            "snippet": "Nguồn chính thức của Bộ Tư pháp.",
            "source": "vbpl.vn",
        },
        {
            "title": "Tra cứu tại Thư viện Pháp luật",
            "link": f"https://www.google.com/search?q={q}+site:thuvienphapluat.vn",
            "snippet": "Bản đối chiếu phổ biến, có ghi chú hiệu lực.",
            "source": "thuvienphapluat.vn",
        },
    ]


def _domain(url: str) -> str:
    try:
        return urllib.parse.urlparse(url).netloc.replace("www.", "")
    except Exception:
        return ""


def _sort_trusted(items: list[dict]) -> list[dict]:
    """Đẩy kết quả từ trang chính thống lên đầu."""
    order = {d: i for i, d in enumerate(config.SEARCH_TRUSTED_SITES)}
    return sorted(items, key=lambda x: order.get(x["source"], 99))


async def search(query: str) -> dict:
    """Trả về {"mode": "api"|"manual", "query": ..., "items": [...], "note": ...}."""
    now = time.time()
    cached = _CACHE.get(query)
    if cached and now - cached[0] < _CACHE_TTL:
        return cached[1]

    if not is_enabled():
        result = {
            "mode": "manual",
            "query": query,
            "items": manual_links(query),
            "note": "Chưa cấu hình GOOGLE_API_KEY/GOOGLE_CSE_ID — hiển thị link tra cứu thủ công.",
        }
        _CACHE[query] = (now, result)
        return result

    params = {
        "key": config.GOOGLE_API_KEY,
        "cx": config.GOOGLE_CSE_ID,
        "q": query,
        "num": min(config.SEARCH_NUM_RESULTS, 10),
        "hl": "vi",
        "lr": "lang_vi",
    }
    try:
        async with httpx.AsyncClient(timeout=config.SEARCH_TIMEOUT) as client:
            resp = await client.get(ENDPOINT, params=params)
            resp.raise_for_status()
            data = resp.json()

        items = [
            {
                "title": it.get("title", ""),
                "link": it.get("link", ""),
                "snippet": it.get("snippet", ""),
                "source": _domain(it.get("link", "")),
            }
            for it in data.get("items", [])
        ]
        result = {
            "mode": "api",
            "query": query,
            "items": _sort_trusted(items),
            "note": None if items else "Không tìm thấy kết quả phù hợp.",
        }
    except Exception as e:
        # Hết quota (429) hoặc lỗi mạng -> vẫn cho người dùng đường tra cứu
        result = {
            "mode": "manual",
            "query": query,
            "items": manual_links(query),
            "note": f"Không gọi được Google Search ({type(e).__name__}) — dùng link tra cứu thủ công.",
        }

    _CACHE[query] = (now, result)
    return result


async def verify_document(doc: dict) -> dict:
    """Kiểm chứng một điều luật: sinh truy vấn từ metadata rồi tìm kiếm."""
    return await search(build_query(doc))
