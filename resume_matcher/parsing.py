"""Text extraction from uploaded resume / JD files (PDF, DOCX, TXT).

extract_text() raises FileParseError with a {field, code, message} dict so the API and UI can
report problems the same way as validation errors.
"""
from __future__ import annotations

import io
from pathlib import PurePath

MAX_FILE_BYTES = 5 * 1024 * 1024  # 5 MB per file
MAX_FILES = 20                    # per /rank request
SUPPORTED_EXTENSIONS = (".pdf", ".docx", ".txt")


class FileParseError(ValueError):
    def __init__(self, field: str, code: str, message: str):
        self.error = {"field": field, "code": code, "message": message}
        super().__init__(f"{field}: {message}")


class _Unreadable(Exception):
    """Internal: the parser could not decode the file."""


def _extension(filename: str) -> str:
    return PurePath(filename or "").suffix.lower()


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ValueError("encrypted")
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except (PdfReadError, ValueError, KeyError, TypeError) as exc:
        raise _Unreadable from exc


def _docx_text(data: bytes) -> str:
    import zipfile

    from docx import Document

    try:
        doc = Document(io.BytesIO(data))
    except (zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise _Unreadable from exc
    lines = [p.text for p in doc.paragraphs]
    for table in doc.tables:                       # skills are often laid out in tables
        for row in table.rows:
            lines.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(lines)


def _txt_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


_PARSERS = {".pdf": _pdf_text, ".docx": _docx_text, ".txt": _txt_text}


def extract_text(filename: str, data: bytes, field: str = "file") -> str:
    """Return plain text from a PDF, DOCX or TXT file's bytes."""
    ext = _extension(filename)
    if ext not in _PARSERS:
        raise FileParseError(field, "unsupported_type",
                             f"{filename or 'File'}: unsupported file type {ext or '(none)'}. "
                             f"Use one of: {', '.join(SUPPORTED_EXTENSIONS)}.")
    if not data:
        raise FileParseError(field, "empty", f"{filename} is empty.")
    if len(data) > MAX_FILE_BYTES:
        raise FileParseError(field, "file_too_large",
                             f"{filename} is {len(data) / 1_048_576:.1f} MB; the limit is "
                             f"{MAX_FILE_BYTES // 1_048_576} MB.")
    try:
        text = _PARSERS[ext](data)
    except _Unreadable:
        raise FileParseError(field, "unreadable_file",
                             f"{filename} could not be read as {ext[1:].upper()}. It may be corrupt, "
                             "password-protected or mislabelled.") from None
    if not text.strip():
        raise FileParseError(field, "no_readable_text",
                             f"{filename} contains no extractable text. If it is a scanned document, "
                             "run OCR first.")
    return text
