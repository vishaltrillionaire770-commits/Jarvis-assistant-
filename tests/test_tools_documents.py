import pytest

from jarvis.tools.documents import DocumentGeneratorTool


def test_make_pdf(tmp_path):
    pytest.importorskip("reportlab")
    tool = DocumentGeneratorTool()
    out = tmp_path / "r.pdf"
    r = tool.execute(
        kind="pdf",
        path=str(out),
        content={"title": "Test Report", "sections": [{"heading": "H", "body": "body text"}]},
    )
    assert r.ok
    assert out.exists() and out.stat().st_size > 0
    assert out.read_bytes()[:4] == b"%PDF"


def test_make_docx(tmp_path):
    pytest.importorskip("docx")
    tool = DocumentGeneratorTool()
    out = tmp_path / "r.docx"
    r = tool.execute(kind="docx", path=str(out), content={"title": "T", "sections": [{"heading": "H", "body": "b"}]})
    assert r.ok
    assert out.exists() and out.stat().st_size > 0


def test_make_xlsx(tmp_path):
    pytest.importorskip("openpyxl")
    tool = DocumentGeneratorTool()
    out = tmp_path / "r.xlsx"
    r = tool.execute(kind="xlsx", path=str(out), content={"headers": ["A", "B"], "rows": [[1, 2]]})
    assert r.ok
    assert out.exists() and out.stat().st_size > 0


def test_unknown_kind(tmp_path):
    tool = DocumentGeneratorTool()
    r = tool.execute(kind="pptx", path=str(tmp_path / "x"), content={})
    assert not r.ok
