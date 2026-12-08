"""Validates uploaded files before anything touches Pandas or the database.

CSV and JSON are text formats and are sniffed for NUL bytes; XLSX/XLS are
ZIP/OLE2 containers and are sniffed for their magic numbers. JSON encoding
(UTF-8) and document shape are checked by the ingestion service.

Trusts nothing about the client: not the filename, not the declared Content-Type,
not the claimed size. Extension is checked, then the actual byte content is
sniffed (magic numbers for the binary formats) so a relabeled file can't sneak
through just because someone renamed it to .csv.
"""

from dataclasses import dataclass

from app.utils.errors import ValidationFailedError

ALLOWED_EXTENSIONS: dict[str, str] = {
    ".csv": "csv",
    ".xlsx": "xlsx",
    ".xls": "xls",
    ".json": "json",
}

# ZIP local file header -- .xlsx is a ZIP container (OOXML).
_XLSX_MAGIC = b"PK\x03\x04"
# OLE2 Compound File Binary magic -- legacy .xls format.
_XLS_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


@dataclass(frozen=True)
class ValidatedUpload:
    filename: str
    source_type: str
    content: bytes


def _extension_of(filename: str) -> str:
    idx = filename.rfind(".")
    return filename[idx:].lower() if idx != -1 else ""


def validate_extension(filename: str) -> str:
    """Returns the source_type ("csv"/"xlsx"/"xls") for an allowed extension, else raises."""
    if not filename:
        raise ValidationFailedError(
            code="UNSUPPORTED_FILE_TYPE",
            message="No filename was provided with the upload.",
        )
    ext = _extension_of(filename)
    source_type = ALLOWED_EXTENSIONS.get(ext)
    if source_type is None:
        raise ValidationFailedError(
            code="UNSUPPORTED_FILE_TYPE",
            message=(
                "Only CSV, Excel (.csv, .xlsx, .xls) and JSON (.json) files are supported."
            ),
            details={"filename": filename},
        )
    return source_type


def validate_not_empty(content: bytes) -> None:
    if len(content) == 0:
        raise ValidationFailedError(code="EMPTY_FILE", message="The uploaded file is empty.")


def validate_file_size(content: bytes, max_size_mb: int) -> None:
    max_bytes = max_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise ValidationFailedError(
            code="FILE_TOO_LARGE",
            message=f"The uploaded file exceeds the maximum allowed size of {max_size_mb} MB.",
            details={"max_size_mb": max_size_mb},
        )


def validate_content_matches_extension(content: bytes, source_type: str) -> None:
    """Sniffs the actual bytes so a renamed/mislabeled file is rejected rather than
    silently mis-parsed (or worse, treated as executable by a downstream tool)."""
    if source_type == "xlsx":
        if not content.startswith(_XLSX_MAGIC):
            raise ValidationFailedError(
                code="INVALID_DATASET",
                message="The file does not look like a valid .xlsx workbook.",
            )
    elif source_type == "xls":
        if not content.startswith(_XLS_MAGIC):
            raise ValidationFailedError(
                code="INVALID_DATASET",
                message="The file does not look like a valid legacy .xls workbook.",
            )
    elif source_type in ("csv", "json"):
        # Neither text format has a magic number. Reject obvious binary content
        # (e.g. a renamed .xlsx/.xls/image) by checking for NUL bytes, which
        # never appear in UTF-8 text or valid JSON.
        if b"\x00" in content[:8192]:
            raise ValidationFailedError(
                code="INVALID_DATASET",
                message=(
                    "The file does not look like a valid CSV (binary content detected)."
                    if source_type == "csv"
                    else "The file does not look like valid JSON (binary content detected)."
                ),
            )


def validate_upload(filename: str, content: bytes, max_size_mb: int) -> ValidatedUpload:
    source_type = validate_extension(filename)
    validate_not_empty(content)
    validate_file_size(content, max_size_mb)
    validate_content_matches_extension(content, source_type)
    return ValidatedUpload(filename=filename, source_type=source_type, content=content)
