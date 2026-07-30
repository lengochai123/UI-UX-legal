"""Kiểm thử service kiểm chứng nguồn — chạy ở chế độ không có API key."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import websearch

PID = "Quốc hội::45/2019/QH14::Bộ luật::dieu-35"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _clear_cache():
    websearch._CACHE.clear()


def test_build_query():
    q = websearch.build_query({
        "dieu_so": "Điều 35",
        "ten_van_ban": "Bộ luật Lao động 2019",
        "so_hieu_van_ban": "45/2019/QH14",
    })
    assert '"Điều 35"' in q
    assert '"Bộ luật Lao động"' in q      # năm bị bỏ để không thu hẹp quá mức
    assert "45/2019/QH14" in q


def test_khong_co_key_thi_tra_link_thu_cong(monkeypatch):
    monkeypatch.setattr(websearch.config, "GOOGLE_API_KEY", "")
    monkeypatch.setattr(websearch.config, "GOOGLE_CSE_ID", "")
    assert websearch.is_enabled() is False


def test_manual_links_co_trang_chinh_thong():
    links = websearch.manual_links('"Điều 35" "Bộ luật Lao động"')
    sources = {l["source"] for l in links}
    assert "vbpl.vn" in sources
    assert "thuvienphapluat.vn" in sources
    assert all(l["link"].startswith("https://") for l in links)


def test_verify_endpoint(client, monkeypatch):
    monkeypatch.setattr(websearch.config, "GOOGLE_API_KEY", "")
    r = client.get("/verify", params={"parent_id": PID})
    assert r.status_code == 200
    data = r.json()
    assert data["mode"] == "manual"          # không có key -> chế độ thủ công
    assert data["items"]
    assert "Điều 35" in data["query"]
    assert {"title", "link", "snippet", "source"} <= set(data["items"][0])


def test_verify_404(client):
    assert client.get("/verify", params={"parent_id": "khong-co"}).status_code == 404


def test_search_endpoint(client):
    r = client.get("/search", params={"q": "Điều 35 Bộ luật Lao động"})
    assert r.status_code == 200
    assert r.json()["items"]


def test_search_query_rong(client):
    assert client.get("/search", params={"q": "   "}).status_code == 400


def test_health_bao_che_do_search(client):
    body = client.get("/health").json()
    assert body["web_search"] in ("google", "manual")


def test_cache_hoat_dong(client):
    """Gọi 2 lần cùng truy vấn -> lần 2 lấy từ cache (tiết kiệm quota 100/ngày)."""
    import asyncio
    q = "test cache truy vấn"
    asyncio.get_event_loop_policy().new_event_loop().run_until_complete(
        websearch.search(q)
    )
    assert q in websearch._CACHE
