"""Structure-aware windows with strict character, count and output budgets."""

import re
from bisect import bisect_right

HEADING = re.compile(
    r"(?m)^[ \t]{0,3}(?:#{1,6}[ \t]+\S|[A-Z][A-Z0-9 &/-]{2,79}:?[ \t]*\r?$)"
)
PARAGRAPH = re.compile(r"\r?\n[ \t]*\r?\n|\f")
SENTENCE = re.compile(r'[.!?。！？]["’”)]*(?=\s|$)|\n')
WORD = re.compile(r"[ \t]+")
HEADING_LINE = re.compile(r"[^\n]*\n\s*")


def validate_windows(size: int, overlap: int) -> None:
    if size < 1 or overlap < 0 or 4 * overlap > 3 * size:
        raise ValueError("CHUNK_OVERLAP must be between zero and 75% of CHUNK_SIZE.")


def _budget(count, chars):
    if count > 4096:
        raise ValueError("Document requires too many chunks.")
    if 4 * chars > 8 * 1024 * 1024:
        raise ValueError("Generated chunks exceed the output budget.")


def chunk_text(text: str, size: int, overlap: int) -> list[str]:
    validate_windows(size, overlap)
    step = size - overlap
    windows = 1 + (max(0, len(text) - size) + step - 1) // step
    _budget(windows, len(text) + (windows - 1) * overlap)

    # Plan spans before allocating any chunk strings. Never carry overlap
    # across a heading. Prefer whole paragraphs and sentences within a section.
    spans = []
    chars = 0
    sections = [m.start() for m in HEADING.finditer(text)]
    start = 0
    for stop in [*sections, len(text)]:
        heading = (
            HEADING_LINE.match(text, start, stop)
            if HEADING.match(text, start, stop)
            else None
        )
        body = heading.end() if heading else start
        edges = (
            [
                [m.end() for m in rule.finditer(text, start, stop)]
                for rule in (PARAGRAPH, SENTENCE, WORD)
            ]
            if stop - start > size
            else []
        )
        while start < stop:
            end = min(stop, start + size)
            boundary = None
            if end < stop:
                for boundaries in edges:
                    pos = bisect_right(boundaries, end)
                    if pos and boundaries[pos - 1] > max(body, start + overlap):
                        end = boundaries[pos - 1]
                        boundary = boundaries
                        break
            chars += end - start
            spans.append((start, end))
            _budget(len(spans), chars)
            if end == stop:
                start = stop
                break
            # Repeat complete sentences or words when a boundary is available.
            if boundary is not None:
                candidates = edges[2] if boundary is edges[2] else edges[1]
                pos = bisect_right(candidates, max(start, end - overlap - 1))
                start = min(end, candidates[pos]) if pos < len(candidates) else end
            else:
                start = end - overlap
    return [part for a, b in spans if (part := text[a:b]).strip()]
