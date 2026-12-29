"""ADM25 Reports & Analytics service with CSV, genuine XLSX (stdlib zipfile), and PDF exports."""

import io
import zipfile
from collections.abc import Sequence
from datetime import UTC, date, datetime, time
from html import escape as html_escape
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from fastapi import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError
from app.models.applications import Application
from app.models.awards import Nomination
from app.models.collaboration import CollaborationEnquiry
from app.models.events import EventRegistration
from app.models.identity import User
from app.models.laboratory import LabEnquiry
from app.models.payments import PaymentRecord
from app.models.publishing import PublishingEnquiry
from app.services.admin_crud import build_csv_response, csv_safe_cell
from app.services.audit_service import AuditService

VALID_REPORT_NAMES: tuple[str, ...] = (
    "applications",
    "users",
    "payments",
    "events",
    "nominations",
    "enquiries",
)
VALID_EXPORT_FORMATS: tuple[str, ...] = ("csv", "xlsx", "pdf")

REPORT_TITLES: dict[str, str] = {
    "applications": "Applications Report",
    "users": "Registered Users Report",
    "payments": "Manual Payment Records Report",
    "events": "Event Registrations Report",
    "nominations": "Award Nominations Report",
    "enquiries": "Cross-Module Enquiries Report",
}


def _parse_date(raw: str) -> date | None:
    cleaned = (raw or "").strip()
    if not cleaned:
        return None
    try:
        return date.fromisoformat(cleaned)
    except ValueError:
        return None


def _col_letter(idx: int) -> str:
    """Convert 0-based column index to Excel column letters (A, B, ..., AA)."""
    out = ""
    n = idx + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _build_xlsx_bytes(
    sheet_name: str, headers: Sequence[str], rows: Sequence[Sequence[Any]]
) -> bytes:
    """Generate a valid minimal OOXML .xlsx workbook using Python stdlib only."""
    safe_sheet = xml_escape((sheet_name or "Report")[:31])
    sheet_rows_xml: list[str] = []

    def _row_xml(row_idx: int, cells: Sequence[Any]) -> str:
        cell_xml = []
        for col_idx, val in enumerate(cells):
            ref = f"{_col_letter(col_idx)}{row_idx}"
            text = xml_escape(csv_safe_cell(val))
            cell_xml.append(f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>')
        return f'<row r="{row_idx}">{"".join(cell_xml)}</row>'

    sheet_rows_xml.append(_row_xml(1, headers))
    for i, r in enumerate(rows, start=2):
        sheet_rows_xml.append(_row_xml(i, r))

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{safe_sheet}" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )
    worksheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows_xml)}</sheetData>'
        "</worksheet>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/worksheets/sheet1.xml", worksheet)
    return buf.getvalue()


def _pdf_escape(text: str) -> str:
    ascii_text = text.encode("latin-1", errors="replace").decode("latin-1")
    return ascii_text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_minimal_pdf(title: str, headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> bytes:
    """Pure-Python valid PDF 1.4 fallback when WeasyPrint native libs are unavailable."""
    lines: list[str] = [title, f"Columns: {' | '.join(str(h) for h in headers)}", "-" * 80]
    for r in rows[:45]:
        lines.append(" | ".join(str(c) if c is not None else "" for c in r)[:110])
    if len(rows) > 45:
        lines.append(f"... ({len(rows) - 45} more rows omitted; use CSV/XLSX for full dataset)")

    content_parts = ["BT", "/F1 10 Tf", "40 760 Td", "14 TL"]
    for i, line in enumerate(lines):
        esc = _pdf_escape(line)
        if i == 0:
            content_parts.append(f"({esc}) Tj")
        else:
            content_parts.append(f"T* ({esc}) Tj")
    content_parts.append("ET")
    stream_bytes = "\n".join(content_parts).encode("latin-1")

    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("latin-1")
        + stream_bytes
        + b"\nendstream endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "latin-1"
        )
    )
    return bytes(out)


def _build_pdf_bytes(title: str, headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> bytes:
    """Use WeasyPrint when system GTK libs exist, else fallback to minimal PDF 1.4."""
    try:
        from weasyprint import HTML

        th_html = "".join(f"<th>{html_escape(str(h))}</th>" for h in headers)
        body_html = "".join(
            "<tr>"
            + "".join(f"<td>{html_escape(str(c if c is not None else ''))}</td>" for c in r)
            + "</tr>"
            for r in rows
        )
        doc_html = (
            "<!doctype html><html><head><meta charset='utf-8'>"
            "<style>body{font-family:sans-serif;font-size:10px;}"
            "table{width:100%;border-collapse:collapse;margin-top:12px;}"
            "th,td{border:1px solid #cbd5e1;padding:4px;text-align:left;}"
            "th{background:#f1f5f9;}</style></head><body>"
            f"<h1>{html_escape(title)}</h1>"
            f"<table><thead><tr>{th_html}</tr></thead><tbody>{body_html}</tbody></table>"
            "</body></html>"
        )
        return bytes(HTML(string=doc_html).write_pdf())
    except (ImportError, OSError):
        return _build_minimal_pdf(title, headers, rows)


class AdminReportsService:
    """Computes date-filtered platform analytics and exports CSV, XLSX, and PDF reports."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditService(db)

    def _date_bounds(
        self, date_from: str = "", date_to: str = ""
    ) -> tuple[datetime | None, datetime | None]:
        d_from = _parse_date(date_from)
        d_to = _parse_date(date_to)
        start = datetime.combine(d_from, time.min, tzinfo=UTC) if d_from else None
        end = datetime.combine(d_to, time.max, tzinfo=UTC) if d_to else None
        return start, end

    def get_summary_cards(self) -> dict[str, int]:
        def _cnt(stmt: Any) -> int:
            return int(self.db.scalar(stmt) or 0)

        return {
            "applications": _cnt(
                select(func.count(Application.id)).where(Application.deleted_at.is_(None))
            ),
            "users": _cnt(select(func.count(User.id)).where(User.deleted_at.is_(None))),
            "payments": _cnt(select(func.count(PaymentRecord.id))),
            "events": _cnt(
                select(func.count(EventRegistration.id)).where(
                    EventRegistration.deleted_at.is_(None)
                )
            ),
            "nominations": _cnt(
                select(func.count(Nomination.id)).where(Nomination.deleted_at.is_(None))
            ),
            "enquiries": (
                _cnt(select(func.count(LabEnquiry.id)).where(LabEnquiry.deleted_at.is_(None)))
                + _cnt(
                    select(func.count(PublishingEnquiry.id)).where(
                        PublishingEnquiry.deleted_at.is_(None)
                    )
                )
                + _cnt(
                    select(func.count(CollaborationEnquiry.id)).where(
                        CollaborationEnquiry.deleted_at.is_(None)
                    )
                )
            ),
        }

    def build_report(
        self,
        report_name: str,
        *,
        date_from: str = "",
        date_to: str = "",
    ) -> tuple[str, list[str], list[list[Any]]]:
        if report_name not in VALID_REPORT_NAMES:
            raise BadRequestError(f"Unknown report '{report_name}'.")
        start, end = self._date_bounds(date_from, date_to)
        title = REPORT_TITLES[report_name]

        if report_name == "applications":
            stmt = select(Application).where(Application.deleted_at.is_(None))
            if start:
                stmt = stmt.where(Application.created_at >= start)
            if end:
                stmt = stmt.where(Application.created_at <= end)
            items = list(self.db.scalars(stmt.order_by(Application.id.desc()).limit(2000)).all())
            headers = ["Reference No", "Entity Type", "Status", "Created At"]
            rows = [
                [
                    a.reference_no,
                    a.entity_type,
                    a.status,
                    a.created_at.isoformat() if a.created_at else "",
                ]
                for a in items
            ]
            return title, headers, rows

        if report_name == "users":
            stmt = select(User).where(User.deleted_at.is_(None))
            if start:
                stmt = stmt.where(User.created_at >= start)
            if end:
                stmt = stmt.where(User.created_at <= end)
            items = list(self.db.scalars(stmt.order_by(User.id.desc()).limit(2000)).all())
            headers = ["ID", "Full Name", "Email", "Organization", "Active", "Verified", "Created"]
            rows = [
                [
                    u.id,
                    u.full_name,
                    u.email,
                    u.organization,
                    "yes" if u.is_active else "no",
                    "yes" if u.email_verified else "no",
                    u.created_at.isoformat() if u.created_at else "",
                ]
                for u in items
            ]
            return title, headers, rows

        if report_name == "payments":
            stmt = select(PaymentRecord)
            if start:
                stmt = stmt.where(PaymentRecord.created_at >= start)
            if end:
                stmt = stmt.where(PaymentRecord.created_at <= end)
            items = list(self.db.scalars(stmt.order_by(PaymentRecord.id.desc()).limit(2000)).all())
            headers = ["Reference", "Type", "Amount", "Currency", "Status", "Note", "Created"]
            rows = [
                [
                    p.reference_no,
                    p.payable_type,
                    str(p.amount),
                    p.currency,
                    p.status,
                    p.reference_note,
                    p.created_at.isoformat() if p.created_at else "",
                ]
                for p in items
            ]
            return title, headers, rows

        if report_name == "events":
            stmt = select(EventRegistration).where(EventRegistration.deleted_at.is_(None))
            if start:
                stmt = stmt.where(EventRegistration.created_at >= start)
            if end:
                stmt = stmt.where(EventRegistration.created_at <= end)
            items = list(
                self.db.scalars(stmt.order_by(EventRegistration.id.desc()).limit(2000)).all()
            )
            headers = ["Ref", "Participant", "Email", "Ticket", "Attendance", "Certificate"]
            rows = [
                [
                    r.reference_no,
                    r.participant_name,
                    r.participant_email,
                    r.ticket_type,
                    r.attendance_status,
                    r.certificate_no,
                ]
                for r in items
            ]
            return title, headers, rows

        if report_name == "nominations":
            stmt = select(Nomination).where(Nomination.deleted_at.is_(None))
            if start:
                stmt = stmt.where(Nomination.created_at >= start)
            if end:
                stmt = stmt.where(Nomination.created_at <= end)
            items = list(self.db.scalars(stmt.order_by(Nomination.id.desc()).limit(2000)).all())
            headers = ["Ref", "Nominee", "Email", "Type", "Organization", "Status"]
            rows = [
                [
                    n.reference_no,
                    n.nominee_name,
                    n.nominee_email,
                    n.nominee_type,
                    n.organization,
                    n.status,
                ]
                for n in items
            ]
            return title, headers, rows

        # enquiries (combined Lab + Publishing + Collaboration)
        combined: list[list[Any]] = []
        for e in self.db.scalars(
            select(LabEnquiry).where(LabEnquiry.deleted_at.is_(None)).limit(700)
        ).all():
            combined.append(["laboratory", e.reference_no, e.email, e.status])
        for e in self.db.scalars(
            select(PublishingEnquiry).where(PublishingEnquiry.deleted_at.is_(None)).limit(700)
        ).all():
            combined.append(["publishing", e.reference_no, e.contact_email, e.status])
        for e in self.db.scalars(
            select(CollaborationEnquiry).where(CollaborationEnquiry.deleted_at.is_(None)).limit(700)
        ).all():
            combined.append(["collaboration", e.reference_no, e.email, e.status])
        return title, ["Module", "Reference", "Email", "Status"], combined

    def export_report(
        self,
        actor: User,
        report_name: str,
        *,
        fmt: str = "csv",
        date_from: str = "",
        date_to: str = "",
    ) -> Response:
        clean_fmt = (fmt or "csv").strip().lower()
        if clean_fmt not in VALID_EXPORT_FORMATS:
            raise BadRequestError("Format must be one of: csv, xlsx, pdf.")
        title, headers, rows = self.build_report(report_name, date_from=date_from, date_to=date_to)
        self.audit.record(
            action="admin.report.export",
            actor=actor,
            entity_type="report",
            change_summary={"report": report_name, "format": clean_fmt, "rows": len(rows)},
            commit=True,
        )

        if clean_fmt == "csv":
            return build_csv_response(headers, rows, filename=f"{report_name}-report.csv")
        if clean_fmt == "xlsx":
            payload = _build_xlsx_bytes(report_name.title(), headers, rows)
            return Response(
                content=payload,
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={
                    "Content-Disposition": f'attachment; filename="{report_name}-report.xlsx"',
                    "X-Content-Type-Options": "nosniff",
                },
            )
        pdf_bytes = _build_pdf_bytes(title, headers, rows)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{report_name}-report.pdf"',
                "X-Content-Type-Options": "nosniff",
            },
        )
