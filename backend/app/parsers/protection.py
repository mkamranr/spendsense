"""Password-protected statements.

Banks usually email statements as password-protected PDFs (sometimes Excel). On upload
we check for protection; a file that needs a password is stored as received (it is
still encrypted) and waits for the user. When they type the password we decrypt in
memory, and the unlocked copy replaces the encrypted one.

The password is only ever a local variable here: it is never stored, logged, put in
an exception message, audited or sent to the worker.
"""

import io
from dataclasses import dataclass

OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
# Excel's built-in "VelvetSweatshop" key only write-protects a file; anyone can open it.
_EXCEL_DEFAULT_PASSWORD = "VelvetSweatshop"
MAX_PASSWORD_LENGTH = 128


class WrongPassword(ValueError):
    """The password didn't open the file. Carries no detail about the password."""


class ProtectionError(ValueError):
    """The file is protected in a way we can't open. The message is safe to show."""


@dataclass(frozen=True)
class Check:
    needs_password: bool
    data: bytes  # the bytes to store: decrypted when no user password was needed


def is_encrypted_ooxml(data: bytes) -> bool:
    """An encrypted .xlsx is an OLE container holding an 'EncryptedPackage' stream."""
    if not data.startswith(OLE_MAGIC):
        return False
    import olefile

    try:
        with olefile.OleFileIO(io.BytesIO(data)) as ole:
            return ole.exists("EncryptedPackage") and ole.exists("EncryptionInfo")
    except Exception:  # noqa: BLE001 - olefile raises many types on damaged input
        return False


def check(file_type: str, data: bytes) -> Check:
    """Called on upload. Files protected only by an owner (permissions) password, or by
    Excel's default key, open without asking and are stored decrypted."""
    if file_type == "pdf":
        return _check_pdf(data)
    if file_type in ("xlsx", "xls"):
        return _check_office(data)
    return Check(False, data)


def unlock(file_type: str, data: bytes, password: str) -> bytes:
    """Decrypts with the user's password. Raises WrongPassword or ProtectionError."""
    if not password or len(password) > MAX_PASSWORD_LENGTH:
        raise WrongPassword()
    if file_type == "pdf":
        return _unlock_pdf(data, password)
    if file_type in ("xlsx", "xls"):
        return _unlock_office(data, password)
    raise ProtectionError("This file type can't be password-protected.")


# ---------- PDF ----------

def _open_pdf(data: bytes):  # noqa: ANN202 - pymupdf.Document
    import pymupdf

    try:
        return pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001
        raise ProtectionError("The PDF is damaged and could not be opened.") from exc


def _decrypted_pdf(doc) -> bytes:  # noqa: ANN001
    import pymupdf

    try:
        return doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_NONE, garbage=1)
    except Exception as exc:  # noqa: BLE001
        raise ProtectionError("The PDF opened, but an unlocked copy couldn't be made.") from exc


def _check_pdf(data: bytes) -> Check:
    with _open_pdf(data) as doc:
        if doc.needs_pass:
            return Check(True, data)
        if doc.is_encrypted or (doc.metadata or {}).get("encryption"):  # owner password only: store a clean copy
            return Check(False, _decrypted_pdf(doc))
        return Check(False, data)


def _unlock_pdf(data: bytes, password: str) -> bytes:
    with _open_pdf(data) as doc:
        if not doc.needs_pass:
            return _decrypted_pdf(doc)
        # Exact password first; then without surrounding spaces from copy-pasting.
        for candidate in dict.fromkeys((password, password.strip())):
            if candidate and doc.authenticate(candidate):
                return _decrypted_pdf(doc)
    raise WrongPassword()


# ---------- Excel (.xlsx agile/standard encryption, .xls RC4) ----------

def _office(data: bytes):  # noqa: ANN202 - msoffcrypto OfficeFile
    import msoffcrypto

    try:
        return msoffcrypto.OfficeFile(io.BytesIO(data))
    except Exception:  # noqa: BLE001 - not an OLE/OOXML container msoffcrypto knows
        return None


def _office_encrypted(data: bytes) -> bool:
    office = _office(data)
    if office is None:
        return False
    try:
        return bool(office.is_encrypted())
    except Exception:  # noqa: BLE001
        return False


def _try_office(data: bytes, password: str) -> bytes | None:
    office = _office(data)
    if office is None:
        return None
    out = io.BytesIO()
    try:
        office.load_key(password=password, verify_password=True)
        office.decrypt(out)
    except Exception:  # noqa: BLE001 - msoffcrypto signals a wrong key with several types
        return None
    return out.getvalue() or None


def _check_office(data: bytes) -> Check:
    if not _office_encrypted(data):
        return Check(False, data)
    opened = _try_office(data, _EXCEL_DEFAULT_PASSWORD)
    if opened is not None:
        return Check(False, opened)
    return Check(True, data)


def _unlock_office(data: bytes, password: str) -> bytes:
    if not _office_encrypted(data):
        return data
    for candidate in dict.fromkeys((password, password.strip())):
        if candidate:
            opened = _try_office(data, candidate)
            if opened is not None:
                return opened
    raise WrongPassword()
