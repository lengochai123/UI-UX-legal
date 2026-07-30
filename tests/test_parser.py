"""Kiểm thử Hierarchical Parser — tập trung vào các ca dễ sai nhất."""
import pytest

from app.ingest import parser


@pytest.fixture(scope="module")
def chunks():
    return parser.parse_all()


def test_parse_ra_du_van_ban(chunks):
    doc_ids = {c["doc_id"] for c in chunks}
    assert len(doc_ids) == 6
    assert len(chunks) >= 18


def test_khong_bat_nham_tham_chieu_cheo(chunks):
    """'quy định tại Điều 29', 'khoản 4 Điều 97' KHÔNG được tách thành Điều mới."""
    bllđ = [c["dieu_so"] for c in chunks if c["so_hieu_van_ban"] == "45/2019/QH14"]
    assert bllđ == ["Điều 1", "Điều 35", "Điều 36", "Điều 113", "Điều 220"]
    for nham in ("Điều 29", "Điều 97", "Điều 138", "Điều 169", "Điều 16"):
        assert nham not in bllđ


def test_so_dieu_tang_dan(chunks):
    by_doc: dict[str, list[int]] = {}
    for c in chunks:
        num = int(c["dieu_so"].split()[1].rstrip("abcđ"))
        by_doc.setdefault(c["doc_id"], []).append(num)
    for doc_id, nums in by_doc.items():
        assert nums == sorted(nums), f"{doc_id}: số Điều không tăng dần"


def test_tach_dung_tieu_de(chunks):
    d = {c["parent_id"]: c for c in chunks}
    bl = "Quốc hội::45/2019/QH14::Bộ luật"
    assert d[f"{bl}::dieu-1"]["tieu_de"] == "Phạm vi điều chỉnh"
    assert d[f"{bl}::dieu-113"]["tieu_de"] == "Nghỉ hằng năm"
    assert d[f"{bl}::dieu-113"]["so_khoan"] == 4


def test_van_ban_cu_khong_co_tieu_de(chunks):
    """Nghị định 1950 không có tiêu đề Điều -> để rỗng, không cắt giữa câu."""
    nd = [c for c in chunks if c["so_hieu_van_ban"] == "24/LĐ-NĐ"]
    assert len(nd) == 3
    for c in nd:
        assert c["tieu_de"] == ""
        assert len(c["noi_dung"]) > 20


def test_suy_ra_trang_thai_het_hieu_luc(chunks):
    cu = [c for c in chunks if c["so_hieu_van_ban"] == "10/2012/QH13"]
    assert cu and all(c["status"] == "het_hieu_luc" for c in cu)
    assert all(c["van_ban_thay_the"] == "45/2019/QH14" for c in cu)

    moi = [c for c in chunks if c["so_hieu_van_ban"] == "45/2019/QH14"]
    assert all(c["status"] == "con_hieu_luc" for c in moi)


def test_trich_ngay_hieu_luc(chunks):
    d = {c["so_hieu_van_ban"]: c for c in chunks}
    assert d["45/2019/QH14"]["ngay_hieu_luc"] == "2021-01-01"
    assert d["31/2024/QH15"]["ngay_hieu_luc"] == "2025-01-01"


def test_ten_van_ban_dung_quy_uoc(chunks):
    tens = {c["so_hieu_van_ban"]: c["ten_van_ban"] for c in chunks}
    assert tens["45/2019/QH14"] == "Bộ luật Lao động 2019"
    assert tens["31/2024/QH15"] == "Luật Đất đai 2024"
    assert tens["24/LĐ-NĐ"] == "Nghị định 24/LĐ-NĐ"


def test_parent_id_duy_nhat(chunks):
    ids = [c["parent_id"] for c in chunks]
    assert len(ids) == len(set(ids))


def test_validate_khong_canh_bao(chunks):
    assert parser.validate(chunks)["canh_bao"] == []


def test_child_chunks(chunks):
    d113 = next(c for c in chunks if c["parent_id"].endswith("45/2019/QH14::Bộ luật::dieu-113"))
    children = parser.split_child_chunks(d113)
    assert len(children) == 4
    assert children[0]["khoan_so"] == "Khoản 1"
    assert all(c["parent_id"] == d113["parent_id"] for c in children)
