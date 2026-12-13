"""Structured text and DOCX through the same queued publication path."""

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from sqlalchemy import select

from app.db.models import Document, DocumentChunk
from app.services.chunking import chunk_text
from app.services.docx_worker import DOCX, W
from app.services.extraction import InvalidDocument, extract_text
from tests.test_retrieval import actor, search
from tests.test_retrieval import authorized as authorized


def docx(body, *, extra=None, preamble=""):
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            f'<Types><Override PartName="/word/document.xml" '
            f'ContentType="{DOCX}.main+xml"/></Types>',
        )
        archive.writestr(
            "word/document.xml",
            f'{preamble}<w:document xmlns:w="{W[1:-1]}"><w:body>'
            f"{body}</w:body></w:document>",
        )
        if extra:
            archive.writestr(*extra)
    return buffer.getvalue()


def paragraph(text):
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


def test_heading_paragraph_and_sentence_boundaries():
    text = "# Travel\n\nBook early. Pay later. More text here.\n\n# Fees\n\nRates vary."
    chunks = chunk_text(text, 24, 4)
    assert chunks[0] == "# Travel\n\nBook early."
    assert chunks[-1] == "# Fees\n\nRates vary."
    assert all(len(c) <= 24 and c in text for c in chunks)
    assert chunk_text("FIRST\nFirst.\nSECOND\nSecond.", 100, 10) == [
        "FIRST\nFirst.\n",
        "SECOND\nSecond.",
    ]
    paragraphs = chunk_text("First paragraph.\n\nNext one. Another.", 28, 0)
    assert paragraphs == ["First paragraph.\n\n", "Next one. Another."]
    assert chunk_text("One. Two. Three. Four.", 16, 6) == ["One. Two. Three.", " Four."]
    assert chunk_text("One. Two. More.", 11, 5) == ["One. Two.", " Two. More."]
    with pytest.raises(ValueError, match="too many"):
        chunk_text("# Heading\n" * 4100, 100, 0)


def test_docx_worker_preserves_headings_runs_tables_and_scope(authorized, sessions):
    raw = docx(
        '<w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr>'
        "<w:r><w:t>Travel</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>Book </w:t></w:r><w:r><w:t>early.</w:t></w:r></w:p>"
        "<w:tbl><w:tr><w:tc>"
        + paragraph("Refund within 30 days.")
        + "</w:tc></w:tr></w:tbl>"
    )
    headers = {"X-Filename": "Travel.DOCX", "Content-Type": DOCX}
    assert (
        authorized.post(
            "/documents/upload",
            headers={**headers, "Content-Type": "application/pdf"},
            content=raw,
        ).status_code
        == 415
    )
    response = authorized.post("/documents/upload", headers=headers, content=raw)
    assert response.status_code == 202 and authorized.run_worker()
    (hit,) = search(authorized)
    assert hit["document_id"] == response.json()["document_id"]
    assert hit["chunk_text"] == "## Travel\n\nBook early.\n\nRefund within 30 days."
    assert hit["content_type"] == DOCX
    _, authorized.headers["Authorization"] = actor(sessions)
    assert search(authorized) == []


@pytest.mark.parametrize(
    "data",
    [
        b"not a package",
        docx("<w:p>"),
        docx(paragraph("Text"), extra=("../escape", b"no")),
        docx(paragraph("Text"), extra=("word/vbaProject.bin", b"no")),
        docx(paragraph("Text"), extra=("word/media/large", b"a" * 90_000)),
        docx(paragraph("&x;"), preamble='<!DOCTYPE foo [<!ENTITY x "no">]>'),
        docx("<w:p/>"),
    ],
)
def test_invalid_docx_is_rejected(data):
    with pytest.raises(InvalidDocument):
        extract_text(data, DOCX)


def test_failed_docx_never_publishes(authorized, sessions):
    response = authorized.post(
        "/documents/upload",
        headers={"X-Filename": "unsafe.docx", "Content-Type": DOCX},
        content=docx(paragraph("Never publish."), extra=("word/document.XML", b"x")),
    )
    assert response.status_code == 202 and authorized.run_worker()
    with sessions() as db:
        assert db.get(Document, response.json()["document_id"]).status == "failed"
        assert db.scalar(select(DocumentChunk)) is None
    assert not search(authorized)
