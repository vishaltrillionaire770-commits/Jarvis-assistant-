"""
Document generation tool (requirement #5/#9): PDF, Word, Excel.

Uses reportlab (PDF), python-docx (Word) and openpyxl (Excel) — all three
are real, widely used libraries (listed in requirements.txt) that produce
genuinely openable files, not placeholders.
"""
from __future__ import annotations

from pathlib import Path

from .base import Tool, ToolResult


class DocumentGeneratorTool(Tool):
    name = "document_generator"
    description = (
        "Generate a real PDF, Word (.docx) or Excel (.xlsx) file from structured "
        "content. kind: 'pdf' | 'docx' | 'xlsx'. "
        "content: for pdf/docx, {'title': str, 'sections': [{'heading': str, 'body': str}]}; "
        "for xlsx, {'sheet_name': str, 'headers': [str], 'rows': [[..]]}"
    )
    requires = []  # checked per-kind below, since each format has its own lib
    parameters = {
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": ["pdf", "docx", "xlsx"]},
            "path": {"type": "string"},
            "content": {"type": "object"},
        },
        "required": ["kind", "path", "content"],
    }

    def available(self):
        # Reported per-kind at run time instead, since a user may have only
        # some of the three libraries installed.
        return True, None

    def run(self, kind: str, path: str, content: dict) -> ToolResult:
        out = Path(path).expanduser().resolve()
        out.parent.mkdir(parents=True, exist_ok=True)

        if kind == "pdf":
            return self._make_pdf(out, content)
        if kind == "docx":
            return self._make_docx(out, content)
        if kind == "xlsx":
            return self._make_xlsx(out, content)
        return ToolResult(ok=False, error=f"Unknown kind '{kind}'")

    @staticmethod
    def _make_pdf(out: Path, content: dict) -> ToolResult:
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
        except ImportError as exc:
            return ToolResult(ok=False, error=f"reportlab not installed: {exc}")

        styles = getSampleStyleSheet()
        doc = SimpleDocTemplate(str(out), pagesize=A4)
        flow = [Paragraph(content.get("title", "Report"), styles["Title"]), Spacer(1, 16)]
        for section in content.get("sections", []):
            flow.append(Paragraph(section.get("heading", ""), styles["Heading2"]))
            flow.append(Spacer(1, 6))
            flow.append(Paragraph(section.get("body", "").replace("\n", "<br/>"), styles["BodyText"]))
            flow.append(Spacer(1, 12))
        doc.build(flow)
        return ToolResult(ok=True, output=str(out))

    @staticmethod
    def _make_docx(out: Path, content: dict) -> ToolResult:
        try:
            from docx import Document
        except ImportError as exc:
            return ToolResult(ok=False, error=f"python-docx not installed: {exc}")

        d = Document()
        d.add_heading(content.get("title", "Report"), level=0)
        for section in content.get("sections", []):
            d.add_heading(section.get("heading", ""), level=1)
            d.add_paragraph(section.get("body", ""))
        d.save(str(out))
        return ToolResult(ok=True, output=str(out))

    @staticmethod
    def _make_xlsx(out: Path, content: dict) -> ToolResult:
        try:
            from openpyxl import Workbook
        except ImportError as exc:
            return ToolResult(ok=False, error=f"openpyxl not installed: {exc}")

        wb = Workbook()
        ws = wb.active
        ws.title = content.get("sheet_name", "Sheet1")
        headers = content.get("headers", [])
        if headers:
            ws.append(headers)
        for row in content.get("rows", []):
            ws.append(row)
        wb.save(str(out))
        return ToolResult(ok=True, output=str(out))
