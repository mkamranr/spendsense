"""Upload validation: identify the real file type from its bytes (never trust the
extension alone) and reject anything unsafe to process."""

import io
import zipfile
from pathlib import PurePath

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_XLSX_UNCOMPRESSED = 100 * 1024 * 1024
MAX_ZIP_ENTRIES = 2_000

EXTENSIONS = {".pdf": "pdf", ".csv": "csv", ".txt": "csv", ".xlsx": "xlsx", ".xls": "xls"}


class UnsupportedFile(ValueError):
    """Raised with a message that is safe to show the user."""


def sniff(filename: str, data: bytes) -> str:
    ext = PurePath(filename).suffix.lower()
    declared = EXTENSIONS.get(ext)
    if declared is None:
        raise UnsupportedFile("Unsupported file type. Upload a PDF, CSV, XLS or XLSX statement.")
    if not data:
        raise UnsupportedFile("The file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UnsupportedFile("The file is larger than the 10 MB limit.")

    if data.startswith(b"%PDF-"):
        actual = "pdf"
    elif data.startswith(b"PK\x03\x04"):
        actual = _check_xlsx(data)
    elif data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        from app.parsers.protection import is_encrypted_ooxml

        # A password-protected .xlsx is an OLE container too; it's unlocked later.
        actual = "xlsx" if is_encrypted_ooxml(data) else "xls"
        if actual == "xlsx" and declared == "xls":
            actual = "xls"  # renamed: msoffcrypto handles both, and the unlocked file is re-checked
    elif _looks_like_text(data):
        actual = "csv"
    else:
        actual = "unknown"

    if actual != declared:
        raise UnsupportedFile(
            f"The file's contents don't match its .{ext.lstrip('.')} extension. Re-export the statement and try again."
        )
    return actual


def check_unlocked(file_type: str, data: bytes) -> str:
    """Re-validates a decrypted file with the same limits as an upload (an encrypted
    spreadsheet can hide a zip bomb). Returns the real type of the unlocked content."""
    if not data or len(data) > MAX_UPLOAD_BYTES * 5:
        raise UnsupportedFile("The unlocked statement is empty or too large.")
    if file_type == "pdf":
        if not data.startswith(b"%PDF-"):
            raise UnsupportedFile("The unlocked file isn't a PDF.")
        return "pdf"
    if data.startswith(b"PK\x03\x04"):
        if _check_xlsx(data) != "xlsx":
            raise UnsupportedFile("The unlocked file isn't an Excel workbook.")
        return "xlsx"
    if data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "xls"
    raise UnsupportedFile("The unlocked file isn't an Excel workbook.")


def _check_xlsx(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ZIP_ENTRIES or sum(i.file_size for i in infos) > MAX_XLSX_UNCOMPRESSED:
                raise UnsupportedFile("This spreadsheet is unusually large when unpacked and was rejected.")
            names = {i.filename for i in infos}
            if any(n.startswith("/") or ".." in PurePath(n).parts for n in names):
                raise UnsupportedFile("This spreadsheet contains unsafe file paths and was rejected.")
            if "xl/workbook.xml" not in names:
                return "zip"
    except zipfile.BadZipFile as exc:
        raise UnsupportedFile("The spreadsheet is damaged and could not be opened.") from exc
    return "xlsx"


def _looks_like_text(data: bytes) -> bool:
    head = data[:8192]
    if b"\x00" in head:
        return False
    for enc in ("utf-8-sig", "cp1252"):
        try:
            head.decode(enc)
            return True
        except UnicodeDecodeError:
            continue
    return False


def safe_display_name(filename: str) -> str:
    name = PurePath(filename.replace("\\", "/")).name
    cleaned = "".join(ch for ch in name if ch.isprintable() and ch not in '<>:"|?*')
    return (cleaned or "statement")[:255]
