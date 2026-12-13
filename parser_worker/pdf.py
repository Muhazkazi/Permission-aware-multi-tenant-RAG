"""Bounded PDF extraction subprocess. Input and output use binary pipes."""

from io import BytesIO

MAX_TEXT_CHARS = 1_000_000


def extract(data: bytes) -> str:
    if not data.startswith(b"%PDF-") or not data.rstrip().endswith(b"%%EOF"):
        raise ValueError
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(data), strict=True)
    if reader.is_encrypted or len(reader.pages) > 200:
        raise ValueError
    pages = []
    total = 0
    for page in reader.pages:
        text = page.extract_text()
        total += len(text) + 1
        if total > MAX_TEXT_CHARS:
            raise ValueError
        pages.append(text)
    return "\n".join(pages)
