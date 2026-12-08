"""File → raw tables or page text. No interpretation happens here."""

import csv
import io
from datetime import date, datetime

from app.parsers.base import Extracted, ExtractionError

MAX_PDF_PAGES = 60
MAX_ROWS = 50_000
_MIN_TEXT_CHARS_PER_PAGE = 40


def extract(file_type: str, data: bytes) -> Extracted:
    if file_type == "csv":
        return _csv(data)
    if file_type == "xlsx":
        return _xlsx(data)
    if file_type == "xls":
        return _xls(data)
    if file_type == "pdf":
        return _pdf(data)
    raise ExtractionError("Unsupported file type.")


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return repr(value) if value != int(value) else f"{int(value)}.00"
    return str(value).strip()


# ---------- CSV ----------

def _csv(data: bytes) -> Extracted:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = []
    for i, row in enumerate(csv.reader(io.StringIO(text), dialect)):
        if i >= MAX_ROWS:
            break
        rows.append([c.strip() for c in row])
    return Extracted(tables=[rows])


# ---------- Excel ----------

def _xlsx(data: bytes) -> Extracted:
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 - openpyxl raises many types
        raise ExtractionError("The Excel file could not be opened. Is it password-protected?") from exc
    tables = []
    for ws in wb.worksheets:
        rows = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i >= MAX_ROWS:
                break
            rows.append([_cell(v) for v in row])
        if any(any(c for c in r) for r in rows):
            tables.append(rows)
    wb.close()
    return Extracted(tables=tables)


def _xls(data: bytes) -> Extracted:
    import xlrd

    try:
        book = xlrd.open_workbook(file_contents=data)
    except Exception as exc:  # noqa: BLE001
        raise ExtractionError("The XLS file could not be opened. Try saving it as XLSX or CSV.") from exc
    tables = []
    for sheet in book.sheets():
        rows = []
        for r in range(min(sheet.nrows, MAX_ROWS)):
            out = []
            for c in range(sheet.ncols):
                cell = sheet.cell(r, c)
                if cell.ctype == xlrd.XL_CELL_DATE:
                    out.append(xlrd.xldate.xldate_as_datetime(cell.value, book.datemode).date().isoformat())
                else:
                    out.append(_cell(cell.value))
            rows.append(out)
        tables.append(rows)
    return Extracted(tables=tables)


# ---------- PDF (text layer, then OCR fallback) ----------

def _pdf(data: bytes) -> Extracted:
    import pymupdf

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001
        raise ExtractionError("The PDF is damaged and could not be opened.") from exc
    with doc:
        if doc.needs_pass:
            raise ExtractionError("This PDF is password-protected. Remove the password and upload it again.")
        if doc.page_count > MAX_PDF_PAGES:
            raise ExtractionError(f"Statements longer than {MAX_PDF_PAGES} pages aren't supported.")
        pages = _pdf_text(data)
        if sum(len(p.strip()) for p in pages) >= _MIN_TEXT_CHARS_PER_PAGE * max(1, doc.page_count) // 2:
            return Extracted(pages=pages, page_count=doc.page_count)
        ocr_pages, confidence = _ocr(doc)
        return Extracted(pages=ocr_pages, page_count=doc.page_count, used_ocr=True, ocr_confidence=confidence)


def _pdf_text(data: bytes) -> list[str]:
    import pdfplumber

    pages = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            pages.append(page.extract_text(layout=False, x_tolerance=1.5) or "")
    return pages


MAX_OCR_PIXELS = 12_000_000  # an A4 page at 300 dpi is ~8.7M; a giant page must not exhaust memory


def _ocr_dpi(width_pt: float, height_pt: float) -> int:
    """300 dpi, lowered for oversized pages so one page never renders past MAX_OCR_PIXELS."""
    area_in2 = max(width_pt, 1) * max(height_pt, 1) / (72 * 72)
    return max(10, min(300, int((MAX_OCR_PIXELS / area_in2) ** 0.5)))


def _ocr(doc) -> tuple[list[str], float | None]:  # noqa: ANN001 - pymupdf.Document
    import pytesseract
    from PIL import Image

    pages, confidences = [], []
    for page in doc:
        pix = page.get_pixmap(dpi=_ocr_dpi(page.rect.width, page.rect.height), colorspace="gray")
        img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
        data = pytesseract.image_to_data(img, config="--psm 6", output_type=pytesseract.Output.DICT)
        lines: dict[tuple[int, int, int], list[str]] = {}
        for i, word in enumerate(data["text"]):
            if not word.strip():
                continue
            key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            lines.setdefault(key, []).append(word)
            conf = float(data["conf"][i])
            if conf >= 0:
                confidences.append(conf)
        pages.append("\n".join(" ".join(ws) for _, ws in sorted(lines.items())))
    mean = sum(confidences) / len(confidences) / 100 if confidences else None
    if not any(p.strip() for p in pages):
        raise ExtractionError("No readable text was found, even with OCR. Try a clearer scan or a CSV export.")
    return pages, mean
