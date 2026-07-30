"""
app/ingest/parser.py — Hierarchical Parser: dữ liệu crawl thô -> Parent Chunks (cấp Điều).

Đầu vào: bản ghi crawl từ vbpl.vn (xem raw_documents.json)
    doc_name, scope, source_url, api_url, title, legal_type, legal_area,
    doc_number (list), issue_date, issuing_authority, markdown

    ⚠️ `markdown` là TEXT PHẲNG — toàn bộ văn bản nằm trên một dòng, không có
    ký tự xuống dòng. Vì vậy KHÔNG dùng được regex neo đầu dòng (`^Điều`).

Đầu ra: Parent Chunk cấp Điều (xem PARENT_SCHEMA cuối file).

Chạy `python -m app.ingest.parser` để xem kết quả parse + báo cáo kiểm tra.
"""
import json
import re
import unicodedata

from app.core import config

RAW_PATH = config.RAW_DOCS_PATH

# ============================================================ Regex

# Điều trong text phẳng: KHÔNG neo đầu dòng.
# Bắt cả "Điều 1." / "Điều 1. -" / "Điều 35a." / "Điều 2:"
RE_DIEU = re.compile(r"Điều\s+(\d+[a-zA-ZĐđ]?)\s*[.\-–:]")

# Chương / Mục — chữ số La Mã hoặc số thường
RE_CHUONG = re.compile(r"Chương\s+([IVXLCDM]+|\d+)\b")
RE_MUC = re.compile(r"\bMục\s+(\d+)\b")

# Ngày hiệu lực trong Điều khoản thi hành
RE_HIEU_LUC = re.compile(
    r"có hiệu lực(?:\s+thi hành)?\s+(?:kể\s+)?từ ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})",
    re.IGNORECASE,
)

# "Bộ luật Lao động số 10/2012/QH13 hết hiệu lực" -> văn bản BỊ thay thế
RE_BI_THAY_THE = re.compile(
    r"(?:Luật|Bộ luật|Nghị định|Thông tư|Pháp lệnh|Quyết định)[^.;]{0,80}?"
    r"số\s+([\w./\-Đđ]+)[^.;]{0,60}?hết hiệu lực",
    re.IGNORECASE,
)

# Ngày ban hành ghi trong văn bản: "Hà Nội, ngày 27 tháng 03 năm 1950"
RE_NGAY_BAN_HANH = re.compile(r"ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})")

# Từ khóa cho biết "Điều N" chỉ là THAM CHIẾU CHÉO, không phải tiêu đề Điều
_REF_WORDS = {
    "tại", "theo", "của", "và", "các", "khoản", "điểm", "trong", "từ", "đến",
    "quy", "định", "nêu", "với", "này", "sau", "trên", "dưới", "hoặc",
}

# Khối chữ ký / nơi nhận ở CUỐI văn bản.
# Lưu ý: các cụm này (VD 'BỘ TRƯỞNG') cũng xuất hiện ở PHẦN ĐẦU văn bản,
# nên chỉ cắt khi vị trí nằm ở cuối (xem _cut_footer).
RE_CHU_KY = re.compile(
    r"(?:\./\.)?\s*(?:CHỦ TỊCH QUỐC HỘI|CHỦ TỊCH NƯỚC|BỘ TRƯỞNG|THỦ TƯỚNG|"
    r"TM\. CHÍNH PHỦ|KT\. BỘ TRƯỞNG|TM\. ỦY BAN|Nơi nhận)\b",
)


def _cut_footer(text: str) -> str:
    """Cắt khối chữ ký ở cuối văn bản.

    Chỉ cắt khi cụm chữ ký nằm ở 25% cuối VÀ sau nó có '(Đã ký)' hoặc rất ngắn —
    tránh cắt nhầm 'BỘ TRƯỞNG BỘ LAO ĐỘNG' ở phần mở đầu văn bản.
    """
    n = len(text)
    for m in reversed(list(RE_CHU_KY.finditer(text))):
        if m.start() < n * 0.75:
            break
        duoi = text[m.start():]
        if "(Đã ký)" in duoi or len(duoi) < 200:
            return text[:m.start()].rstrip(" ./")
    return text


# ============================================================ Chuẩn hóa

def clean_text(text: str) -> str:
    """Làm sạch text crawl: NFC, bỏ ký tự vô hình, gộp khoảng trắng."""
    if not text:
        return ""
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\xa0", " ").replace("­", "")   # nbsp, soft hyphen
    text = text.replace("​", "").replace("﻿", "")  # zero-width, BOM
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\s*\n\s*", "\n", text)
    return text.strip()


# ============================================================ Nhận diện Điều thật

def _prev_token(text: str, pos: int) -> str:
    """Từ đứng ngay trước vị trí pos."""
    before = text[max(0, pos - 60):pos].rstrip()
    if not before:
        return ""
    m = re.search(r"([^\s]+)$", before)
    return m.group(1) if m else ""


def _is_heading(text: str, pos: int) -> bool:
    """Quyết định 'Điều N' tại pos là TIÊU ĐỀ Điều hay chỉ là tham chiếu chéo.

    Chấp nhận khi:
      - ở đầu văn bản, hoặc
      - từ trước là dấu câu kết thúc (. ; : ! ? ) " /), hoặc
      - từ trước viết HOA toàn bộ (đuôi tiêu đề Chương/Mục), hoặc
      - từ trước kết thúc bằng dấu câu.
    Loại bỏ khi từ trước là từ dẫn tham chiếu (tại, theo, khoản, của...)
    hoặc là một con số (VD: 'khoản 4 Điều 97').
    """
    tok = _prev_token(text, pos)
    if not tok:
        return True

    # 1) Kết thúc câu -> chắc chắn là tiêu đề Điều mới.
    #    Phải kiểm tra TRƯỚC danh sách từ dẫn, vì 'quy định.' cũng kết thúc câu.
    if tok[-1] in ".;:!?)\"'/":
        return True

    # 2) Đuôi tiêu đề Chương/Mục viết HOA: '...LAO ĐỘNG Điều 35'
    letters = [c for c in tok if c.isalpha()]
    if letters and all(c.isupper() for c in letters):
        return True

    # 3) Từ dẫn tham chiếu: 'tại Điều 29', 'theo Điều 169'
    if tok.lower().strip(",()\"'") in _REF_WORDS:
        return False

    # 4) Số đứng trước: 'khoản 4 Điều 97'
    if re.fullmatch(r"[\d./\-]+", tok):
        return False

    return False


def find_dieu_positions(text: str) -> list[tuple[int, int, str]]:
    """Trả về [(vị trí bắt đầu, vị trí kết thúc match, số Điều)] của các Điều THẬT.

    Ba tầng lọc: dấu hiệu tiêu đề -> số Điều tăng dần -> bỏ trùng.
    """
    candidates = [
        (m.start(), m.end(), m.group(1))
        for m in RE_DIEU.finditer(text)
        if _is_heading(text, m.start())
    ]

    # Số Điều trong một văn bản luôn tăng dần -> loại tham chiếu lọt lưới
    kept: list[tuple[int, int, str]] = []
    last_num = 0
    for start, end, so in candidates:
        num = int(re.match(r"\d+", so).group())
        if num > last_num:
            kept.append((start, end, so))
            last_num = num
    return kept


# Hư từ — tiêu đề Điều không bao giờ kết thúc bằng các từ này.
# Dùng để phát hiện cắt nhầm giữa câu ở văn bản cũ (không có tiêu đề Điều).
_HU_TU_CUOI = {
    "các", "của", "và", "một", "những", "cho", "với", "để", "trong", "theo",
    "là", "có", "bị", "được", "sẽ", "thì", "mà", "như", "tại", "từ", "đến",
    "về", "do", "bởi", "này", "đó", "hoặc", "nếu", "khi", "trên", "dưới",
}


def _cat_giua_cau(tieu_de: str) -> bool:
    """True nếu chuỗi kết thúc bằng hư từ -> chắc chắn bị cắt giữa câu."""
    words = tieu_de.rstrip(" ,;:").split()
    return bool(words) and words[-1].lower() in _HU_TU_CUOI


def _tach_tieu_de(segment: str) -> tuple[str, str]:
    """Tách 'tiêu đề Điều' khỏi 'nội dung' trong text phẳng.

    Hai chiến lược:
      1. Có khoản đánh số -> tiêu đề là phần trước mốc '1.'
         'Nghỉ hằng năm 1. Người lao động...' -> ('Nghỉ hằng năm', '1. Người...')
      2. Không có khoản -> tiêu đề kết thúc ngay trước TỪ VIẾT HOA tiếp theo
         (câu nội dung luôn bắt đầu bằng chữ hoa)
         'Phạm vi điều chỉnh Bộ luật Lao động quy định...'
              -> ('Phạm vi điều chỉnh', 'Bộ luật Lao động quy định...')
    """
    segment = segment.strip()
    if not segment:
        return "", ""

    # Chiến lược 1: mốc khoản "1."
    m = re.search(r"\s(?=1\.\s)", segment)
    if m and m.start() < 250:
        return segment[:m.start()].strip(), segment[m.start():].strip()

    # Chiến lược 2: từ viết hoa mở đầu câu nội dung
    words = segment.split(" ")
    for i in range(1, len(words)):
        w = words[i]
        if not w or not w[0].isalpha() or not w[0].isupper():
            continue
        tieu_de = " ".join(words[:i]).strip(" ,;:-–")
        body = " ".join(words[i:]).strip()
        # Tiêu đề hợp lệ: >= 2 từ, <= 120 ký tự, còn nội dung, và không cắt giữa câu
        if i >= 2 and len(tieu_de) <= 120 and body and not _cat_giua_cau(tieu_de):
            return tieu_de, body
        break

    # Văn bản cũ không có tiêu đề Điều (VD: 'Điều 1. -Kể từ ngày ký...')
    return "", segment


def _count_khoan(body: str) -> int:
    """Đếm số khoản ('1.', '2.', ...) tăng dần trong nội dung Điều."""
    count, expect = 0, 1
    for m in re.finditer(r"(?:^|[.;:]\s|\s)(\d{1,2})\.\s+(?=[A-ZĐÀ-Ỹa-zà-ỹ])", body):
        if int(m.group(1)) == expect:
            count += 1
            expect += 1
    return count


# ============================================================ Metadata

_PREFIXES = ("Bộ luật", "Luật", "Nghị định", "Thông tư", "Pháp lệnh",
             "Quyết định", "Nghị quyết", "Chỉ thị", "Hiến pháp")


def build_ten_van_ban(raw: dict) -> str:
    """Tên hiển thị trong trích dẫn.

    - Luật/Bộ luật  -> 'Bộ luật Lao động 2019'  (title + năm ban hành)
    - Loại khác     -> 'Nghị định 24/LĐ-NĐ'     (loại + số hiệu)
    """
    title = (raw.get("title") or "").strip()
    legal_type = (raw.get("legal_type") or "").strip()
    so_hieu = get_so_hieu(raw)
    nam = (raw.get("issue_date") or "")[:4]

    if legal_type in ("Luật", "Bộ luật", "Hiến pháp"):
        ten = title if title.startswith(_PREFIXES) else f"{legal_type} {title}"
        return f"{ten} {nam}".strip()
    return f"{legal_type} {so_hieu}".strip() or title


def get_so_hieu(raw: dict) -> str:
    """doc_number là list ở cấp parquet -> lấy phần tử đầu."""
    dn = raw.get("doc_number")
    if isinstance(dn, list):
        return dn[0] if dn else ""
    return dn or ""


def build_doc_id(raw: dict) -> str:
    """id = {authority}::{doc_number}::{legal_type} (theo contract hệ 1)."""
    return f'{raw.get("issuing_authority", "")}::{get_so_hieu(raw)}::{raw.get("legal_type", "")}'


def extract_ngay_hieu_luc(text: str, raw: dict) -> str | None:
    """Regex ngày hiệu lực từ Điều khoản thi hành. Không có -> None."""
    m = RE_HIEU_LUC.search(text)
    if m:
        d, mo, y = m.groups()
        return f"{y}-{int(mo):02d}-{int(d):02d}"
    return None


def extract_vb_bi_thay_the(text: str) -> str | None:
    """Số hiệu văn bản BỊ văn bản này thay thế (để suy ra trạng thái hiệu lực)."""
    m = RE_BI_THAY_THE.search(text)
    return m.group(1).strip() if m else None


def extract_keywords(tieu_de: str, body: str, top_k: int = 10) -> list[str]:
    """Từ khóa thô phục vụ mock retrieval. Hệ 2 sẽ thay bằng BM25/embedding."""
    stop = {
        "của", "và", "các", "này", "theo", "trong", "cho", "được", "khi", "thì",
        "hoặc", "tại", "với", "về", "có", "không", "người", "quy", "định",
        "trường", "hợp", "điều", "khoản", "sau", "đây", "phải", "từ", "đến",
        "một", "những", "bằng", "nếu", "mà", "như", "đối", "việc",
    }
    words = re.findall(r"[^\W\d_]+", tieu_de.lower(), re.UNICODE)
    kws = [w for w in words if len(w) >= 3 and w not in stop]

    freq: dict[str, int] = {}
    for w in re.findall(r"[^\W\d_]+", body.lower(), re.UNICODE):
        if len(w) >= 4 and w not in stop:
            freq[w] = freq.get(w, 0) + 1

    seen, out = set(), []
    for w in kws + [w for w, _ in sorted(freq.items(), key=lambda x: -x[1])[:top_k]]:
        if w not in seen:
            seen.add(w)
            out.append(w)
    return out[:15]


def _chuong_positions(text: str) -> list[tuple[int, str]]:
    return [(m.start(), f"Chương {m.group(1)}") for m in RE_CHUONG.finditer(text)]


def _find_chuong(pos: int, chuongs: list[tuple[int, str]]) -> str | None:
    found = None
    for start, name in chuongs:
        if start < pos:
            found = name
        else:
            break
    return found


# ============================================================ Parser chính

def parse_document(raw: dict) -> list[dict]:
    """1 bản ghi crawl -> list Parent Chunks (mỗi Điều 1 chunk)."""
    text = clean_text(raw.get("markdown") or raw.get("noi_dung") or "")
    if not text:
        return []

    text_body = _cut_footer(text).strip()

    doc_id = build_doc_id(raw)
    ten_van_ban = build_ten_van_ban(raw)
    so_hieu = get_so_hieu(raw)
    ngay_hieu_luc = extract_ngay_hieu_luc(text_body, raw)
    chuongs = _chuong_positions(text_body)
    positions = find_dieu_positions(text_body)

    chunks: list[dict] = []
    for i, (start, end, so_dieu) in enumerate(positions):
        next_start = positions[i + 1][0] if i + 1 < len(positions) else len(text_body)
        segment = text_body[end:next_start].strip(" -–.")

        tieu_de, body = _tach_tieu_de(segment)

        # Bỏ tiêu đề Chương bị dính vào cuối nội dung Điều trước
        body = re.sub(r"\s*Chương\s+(?:[IVXLCDM]+|\d+)\s*$", "", body).strip()
        body = re.sub(r"\s*Chương\s+(?:[IVXLCDM]+|\d+)\s+[A-ZĐÀ-Ỹ\s,]{4,}$", "", body).strip()

        chunks.append({
            # --- Khóa & liên kết ---
            "parent_id": f"{doc_id}::dieu-{so_dieu.lower()}",
            "doc_id": doc_id,
            "doc_name": raw.get("doc_name"),
            # --- Metadata văn bản ---
            "ten_van_ban": ten_van_ban,
            "title": raw.get("title"),
            "so_hieu_van_ban": so_hieu,
            "loai_van_ban": raw.get("legal_type"),
            "linh_vuc": raw.get("legal_area"),
            "pham_vi": raw.get("scope"),
            "co_quan_ban_hanh": raw.get("issuing_authority"),
            "ngay_ban_hanh": raw.get("issue_date"),
            "ngay_hieu_luc": ngay_hieu_luc,
            "status": "con_hieu_luc",        # cập nhật ở parse_all()
            "van_ban_thay_the": None,        # cập nhật ở parse_all()
            "web_url": raw.get("source_url"),
            "api_url": raw.get("api_url"),
            # --- Vị trí trong cấu trúc ---
            "chuong": _find_chuong(start, chuongs),
            "dieu_so": f"Điều {so_dieu}",
            "tieu_de": tieu_de,
            # --- Nội dung ---
            "noi_dung": body,
            "so_khoan": _count_khoan(body),
            "keywords": extract_keywords(tieu_de, body),
        })

    return chunks


def parse_all(raw_docs: list[dict] | None = None) -> list[dict]:
    """Parse toàn bộ + suy ra trạng thái hiệu lực bằng quan hệ giữa các văn bản.

    Bản ghi crawl KHÔNG có sẵn `status`. Cách suy ra: nếu văn bản A tuyên bố
    'văn bản số X hết hiệu lực' thì mọi chunk của X -> het_hieu_luc,
    van_ban_thay_the = số hiệu của A.
    """
    if raw_docs is None:
        with open(RAW_PATH, encoding="utf-8") as f:
            raw_docs = json.load(f)

    chunks: list[dict] = []
    thay_the: dict[str, str] = {}   # {số hiệu bị thay thế: số hiệu thay thế nó}

    for raw in raw_docs:
        text = clean_text(raw.get("markdown") or raw.get("noi_dung") or "")
        bi_thay_the = extract_vb_bi_thay_the(text)
        if bi_thay_the:
            thay_the[bi_thay_the] = get_so_hieu(raw)
        chunks.extend(parse_document(raw))

    for c in chunks:
        moi = thay_the.get(c["so_hieu_van_ban"])
        if moi:
            c["status"] = "het_hieu_luc"
            c["van_ban_thay_the"] = moi

    return chunks


def split_child_chunks(parent: dict) -> list[dict]:
    """Parent -> Child chunks theo Khoản (phục vụ embedding của hệ 1).
    Phân hệ 3 không dùng trực tiếp, để đây làm tham chiếu contract.
    """
    body = parent["noi_dung"]
    marks = [
        m for m in re.finditer(r"(?:^|[.;:]\s|\s)(\d{1,2})\.\s+(?=[A-ZĐÀ-Ỹa-zà-ỹ])", body)
    ]
    # Chỉ giữ các mốc tăng dần 1,2,3...
    kept, expect = [], 1
    for m in marks:
        if int(m.group(1)) == expect:
            kept.append(m)
            expect += 1

    if not kept:
        segments = [(None, body)]
    else:
        segments = []
        for i, m in enumerate(kept):
            end = kept[i + 1].start() if i + 1 < len(kept) else len(body)
            segments.append((m.group(1), body[m.start():end].strip()))

    return [
        {
            "child_id": f'{parent["parent_id"]}::khoan-{so or idx}',
            "parent_id": parent["parent_id"],
            "khoan_so": f"Khoản {so}" if so else None,
            "text": text,
            # metadata cho temporal filter khi lưu vào Qdrant
            "ngay_ban_hanh": parent["ngay_ban_hanh"],
            "ngay_hieu_luc": parent["ngay_hieu_luc"],
            "status": parent["status"],
        }
        for idx, (so, text) in enumerate(segments, 1)
    ]


# ============================================================ Kiểm tra chất lượng

def validate(chunks: list[dict]) -> dict:
    """Báo cáo kiểm tra — chạy sau mỗi lần parse để phát hiện regex hỏng."""
    by_doc: dict[str, list[dict]] = {}
    for c in chunks:
        by_doc.setdefault(c["doc_id"], []).append(c)

    canh_bao = []
    for doc_id, items in by_doc.items():
        nums = [int(re.match(r"\d+", c["dieu_so"].split()[1]).group()) for c in items]
        if nums != sorted(nums):
            canh_bao.append(f"{doc_id}: số Điều không tăng dần {nums}")

        # Văn bản cũ (trước ~1990) không đặt tiêu đề cho Điều -> KHÔNG phải lỗi.
        # Chỉ cảnh báo khi trong cùng văn bản có Điều khác lại CÓ tiêu đề
        # (thiếu không đồng nhất = dấu hiệu parse sai).
        co_tieu_de = any(c["tieu_de"] for c in items)

        for c in items:
            if len(c["noi_dung"]) < 20:
                canh_bao.append(f'{c["parent_id"]}: nội dung quá ngắn ({len(c["noi_dung"])} ký tự)')
            if co_tieu_de and not c["tieu_de"]:
                canh_bao.append(f'{c["parent_id"]}: thiếu tiêu đề')
            if c["ngay_hieu_luc"] and c["ngay_ban_hanh"] and c["ngay_hieu_luc"] < c["ngay_ban_hanh"]:
                canh_bao.append(f'{c["parent_id"]}: ngày hiệu lực < ngày ban hành')

    return {
        "so_van_ban": len(by_doc),
        "so_dieu": len(chunks),
        "so_dieu_het_hieu_luc": sum(1 for c in chunks if c["status"] != "con_hieu_luc"),
        "so_dieu_khong_tieu_de": sum(1 for c in chunks if not c["tieu_de"]),
        "canh_bao": canh_bao,
    }


PARENT_SCHEMA = {
    "parent_id": "str — <doc_id>::dieu-<số>. KHÓA NỐI với citation của hệ 2",
    "doc_id": "str — {issuing_authority}::{doc_number[0]}::{legal_type}",
    "doc_name": "str — mã bản ghi crawl",
    "ten_van_ban": "str — tên hiển thị khi trích dẫn",
    "title": "str — title gốc từ crawl",
    "so_hieu_van_ban": "str — doc_number[0]",
    "loai_van_ban": "str — legal_type",
    "linh_vuc": "str — legal_area",
    "pham_vi": "str — scope (trung_uong | dia_phuong)",
    "co_quan_ban_hanh": "str — issuing_authority",
    "ngay_ban_hanh": "str YYYY-MM-DD — issue_date",
    "ngay_hieu_luc": "str YYYY-MM-DD | None — regex từ Điều khoản thi hành",
    "status": "con_hieu_luc | het_hieu_luc — suy ra từ quan hệ thay thế",
    "van_ban_thay_the": "str | None — số hiệu văn bản thay thế nó",
    "web_url": "str — source_url",
    "api_url": "str",
    "chuong": "str | None",
    "dieu_so": "str — VD: Điều 35",
    "tieu_de": "str",
    "noi_dung": "str — toàn văn Điều",
    "so_khoan": "int",
    "keywords": "list[str]",
}


if __name__ == "__main__":
    chunks = parse_all()
    report = validate(chunks)

    print(f'Đã parse {report["so_dieu"]} Điều từ {report["so_van_ban"]} văn bản '
          f'({report["so_dieu_het_hieu_luc"]} Điều đã hết hiệu lực)\n')

    cur = None
    for c in chunks:
        if c["doc_id"] != cur:
            cur = c["doc_id"]
            print(f'\n=== {c["ten_van_ban"]}  [{c["so_hieu_van_ban"]}] '
                  f'· hiệu lực: {c["ngay_hieu_luc"] or "—"} · {c["status"]} ===')
        print(f'  {c["dieu_so"]:<9} | {c["chuong"] or "-":<12} | {c["so_khoan"]} khoản '
              f'| {c["tieu_de"][:52]}')

    print("\n--- Kiểm tra ---")
    if report["canh_bao"]:
        for w in report["canh_bao"]:
            print("  ⚠️", w)
    else:
        print("  ✅ Không phát hiện bất thường")
