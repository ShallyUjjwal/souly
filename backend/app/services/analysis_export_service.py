"""Export a persisted, verified analysis result to CSV or XLSX.

This service never executes SQL and never regenerates a number. It reads the
``result`` already stored on the Analysis row (the same rows the UI renders) and
serializes exactly those values.

Spreadsheet formula injection
-----------------------------
A dataset value such as ``=HYPERLINK(...)`` must not become a live formula when
opened in Excel. Every string beginning with ``=``, ``+``, ``-``, ``@``, tab or
carriage return is prefixed with a single quote before serialization. This is
applied in both CSV and XLSX so a downloaded file cannot turn untrusted cell
content into an executable spreadsheet formula.
"""

from __future__ import annotations

import csv
import io
from decimal import Decimal

from openpyxl import Workbook

from app.models import Analysis
from app.schemas.analysis_result import AnalysisResult
from app.utils.errors import SoulyError

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
EXPORT_MEDIA_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def _safe_text(value: object) -> object:
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        return f"'{value}"
    return value


def _display_value(value: object) -> object:
    """Preserve exact decimals as text; leave other values JSON-safe."""
    if isinstance(value, Decimal):
        return format(value, "f")
    return _safe_text(value)


def result_from_analysis(analysis: Analysis) -> AnalysisResult:
    data = (analysis.result_metadata or {}).get("result")
    if analysis.execution_status != "completed" or not data:
        raise SoulyError(
            code="ANALYSIS_NOT_EXPORTABLE",
            message="Only a completed, verified analysis can be exported.",
            status_code=409,
        )
    return AnalysisResult.model_validate(data)


def build_csv(result: AnalysisResult) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow([column.name for column in result.columns])
    for row in result.rows:
        writer.writerow([_display_value(row.get(column.name)) for column in result.columns])
    # UTF-8 BOM keeps Excel from mis-decoding non-ASCII labels.
    return buffer.getvalue().encode("utf-8-sig")


def build_xlsx(result: AnalysisResult) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Analysis result"
    sheet.append([column.name for column in result.columns])
    for row in result.rows:
        sheet.append([_display_value(row.get(column.name)) for column in result.columns])

    # Keep the file readable without pretending to be a formatted report.
    for index, column in enumerate(result.columns, start=1):
        values = [str(column.name)] + [str(row.get(column.name, "")) for row in result.rows[:100]]
        sheet.column_dimensions[sheet.cell(row=1, column=index).column_letter].width = min(
            max(len(value) for value in values) + 2, 40
        )
    sheet.freeze_panes = "A2"

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()

