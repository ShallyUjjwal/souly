"""Export a dashboard using only persisted, verified analysis results.

No SQL is executed and no value is regenerated. The export serializes exactly
the rows already stored on each widget's Analysis. Spreadsheet formula
injection is neutralized in both formats.
"""

from __future__ import annotations

import csv
import io
from decimal import Decimal

from openpyxl import Workbook

from app.models import Analysis, Dashboard, DashboardItem
from app.services.analysis_export_service import result_from_analysis
from app.utils.errors import ValidationFailedError

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_MEDIA_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def _safe(value: object) -> object:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        return f"'{value}"
    return value


def _items(db, dashboard: Dashboard) -> list[tuple[DashboardItem, Analysis]]:
    rows = (
        db.query(DashboardItem)
        .filter_by(dashboard_id=dashboard.id)
        .order_by(DashboardItem.position_y, DashboardItem.position_x)
        .all()
    )
    result: list[tuple[DashboardItem, Analysis]] = []
    for item in rows:
        analysis = db.get(Analysis, item.analysis_id)
        if analysis is not None and analysis.execution_status == "completed":
            result.append((item, analysis))
    if not result:
        raise ValidationFailedError(
            code="DASHBOARD_NOT_EXPORTABLE",
            message="This dashboard has no completed widget results to export.",
        )
    return result


def export_dashboard(db, dashboard: Dashboard, fmt: str) -> tuple[bytes, str, str]:
    if fmt not in _MEDIA_TYPES:
        raise ValidationFailedError(
            code="INVALID_EXPORT_FORMAT",
            message="Export format must be csv or xlsx.",
        )
    rows = _items(db, dashboard)
    if fmt == "csv":
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer)
        writer.writerow(["widget", "widget_type", "row", "column", "value"])
        for item, analysis in rows:
            result = result_from_analysis(analysis)
            for row_index, row in enumerate(result.rows, start=1):
                for column in result.columns:
                    writer.writerow(
                        [
                            _safe(item.title or "Widget"),
                            item.item_type,
                            row_index,
                            column.name,
                            _safe(row.get(column.name)),
                        ]
                    )
        data = buffer.getvalue().encode("utf-8-sig")
    else:
        workbook = Workbook()
        workbook.remove(workbook.active)
        used: set[str] = set()
        for item, analysis in rows:
            result = result_from_analysis(analysis)
            base = "".join(ch for ch in (item.title or "Widget") if ch.isalnum() or ch in " -_")[:24] or "Widget"
            title = base
            counter = 2
            while title in used:
                title = f"{base[:26]} {counter}"[:31]
                counter += 1
            used.add(title)
            sheet = workbook.create_sheet(title=title[:31])
            sheet.append([column.name for column in result.columns])
            for row in result.rows:
                sheet.append([_safe(row.get(column.name)) for column in result.columns])
            sheet.freeze_panes = "A2"
        buffer = io.BytesIO()
        workbook.save(buffer)
        data = buffer.getvalue()
    safe_name = "".join(ch for ch in dashboard.name if ch.isalnum() or ch in " -_")[:60].strip() or "dashboard"
    return data, _MEDIA_TYPES[fmt], f"dashboard-{safe_name}.{fmt}"
