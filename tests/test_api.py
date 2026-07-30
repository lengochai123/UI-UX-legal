"""Kiểm thử HTTP API bằng TestClient (không cần chạy server thật)."""
import json

import pytest
from fastapi.testclient import TestClient

from app.main import app

PID_DIEU_35 = "Quốc hội::45/2019/QH14::Bộ luật::dieu-35"
PID_HET_HIEU_LUC = "Quốc hội::10/2012/QH13::Bộ luật::dieu-37"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:      # kích hoạt lifespan -> store.init()
        yield c


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["store_backend"] in ("json", "mongodb")


def test_serve_frontend(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "split" in r.text.lower() or "Trợ lý Pháp luật" in r.text


def test_documents(client):
    docs = client.get("/documents").json()
    assert len(docs) >= 18
    assert {"parent_id", "dieu_so", "ten_van_ban", "status"} <= set(docs[0])
    assert all("noi_dung" not in d for d in docs)     # danh mục không kèm toàn văn


def test_documents_loc_con_hieu_luc(client):
    tat_ca = client.get("/documents").json()
    con = client.get("/documents", params={"only_hieu_luc": "true"}).json()
    assert len(con) < len(tat_ca)
    assert all(d["status"] == "con_hieu_luc" for d in con)


def test_document_detail(client):
    d = client.get("/document", params={"parent_id": PID_DIEU_35}).json()
    assert d["dieu_so"] == "Điều 35"
    assert d["ten_van_ban"] == "Bộ luật Lao động 2019"
    assert d["chuong"] == "Chương III"
    assert len(d["noi_dung"]) > 100


def test_document_het_hieu_luc(client):
    d = client.get("/document", params={"parent_id": PID_HET_HIEU_LUC}).json()
    assert d["status"] == "het_hieu_luc"
    assert d["van_ban_thay_the"] == "45/2019/QH14"


def test_document_404(client):
    assert client.get("/document", params={"parent_id": "khong-ton-tai"}).status_code == 404


def test_ask_cau_hoi_rong(client):
    assert client.post("/ask", json={"question": "   "}).status_code in (400, 422)
    assert client.post("/ask", json={"question": ""}).status_code == 422


def _doc_sse(text: str) -> list[dict]:
    return [json.loads(l[6:]) for l in text.splitlines() if l.startswith("data: ")]


def test_ask_streaming(client):
    r = client.post("/ask", json={"question": "nghỉ việc báo trước bao nhiêu ngày"})
    assert r.status_code == 200
    events = _doc_sse(r.text)
    kinds = [e["type"] for e in events]

    assert kinds.count("token") > 10
    assert kinds[-1] == "done"
    assert "citations" in kinds

    cites = next(e for e in events if e["type"] == "citations")["items"]
    assert cites, "phải trả về ít nhất 1 trích dẫn"
    assert {"tag", "parent_id", "score"} <= set(cites[0])


def test_citation_parent_id_ton_tai_trong_store(client):
    """Khóa nối 2 màn hình: parent_id trong citation phải mở được ở /document."""
    r = client.post("/ask", json={"question": "ly hôn chia tài sản"})
    cites = next(e for e in _doc_sse(r.text) if e["type"] == "citations")["items"]
    for c in cites:
        assert client.get("/document", params={"parent_id": c["parent_id"]}).status_code == 200
