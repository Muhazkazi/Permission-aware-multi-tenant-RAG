"""Read only the main Word document in a bounded, isolated subprocess."""

import re
import sys
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from defusedxml import ElementTree

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def extract(data: bytes) -> str:
    if not data.startswith(b"PK\x03\x04"):
        raise ValueError
    with ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > 1024 or sum(f.file_size for f in entries) > 32 * 1024**2:
            raise ValueError
        seen = set()
        for entry in entries:
            name = entry.filename.casefold()
            if (
                name in seen
                or name.startswith("/")
                or ".." in name.split("/")
                or "\\" in name
                or ":" in name
                or entry.flag_bits & 1
                or name.endswith("vbaproject.bin")
                or entry.compress_type not in (ZIP_DEFLATED, ZIP_STORED)
                or entry.file_size > 200 * max(1, entry.compress_size)
            ):
                raise ValueError
            seen.add(name)
        if archive.getinfo("[Content_Types].xml").file_size > 256 * 1024:
            raise ValueError
        types = ElementTree.fromstring(
            archive.read("[Content_Types].xml"), forbid_dtd=True
        )
        if not any(
            item.get("PartName") == "/word/document.xml"
            and item.get("ContentType") == DOCX + ".main+xml"
            for item in types
        ):
            raise ValueError
        if archive.getinfo("word/document.xml").file_size > 8 * 1024**2:
            raise ValueError
        paragraphs = []
        total = 0
        with archive.open("word/document.xml") as source:
            for _, element in ElementTree.iterparse(source, forbid_dtd=True):
                if element.tag != W + "p":
                    continue
                style = element.find(f"{W}pPr/{W}pStyle")
                prefix = ""
                if style is not None:
                    value = style.get(W + "val", "")
                    heading = re.fullmatch(r"Heading\s*([1-9])", value, re.I)
                    if heading:
                        prefix = "#" * min(6, int(heading[1])) + " "
                    elif value.lower() == "title":
                        prefix = "# "
                pieces = []
                for node in element.iter():
                    if node.tag == W + "t":
                        pieces.append(node.text or "")
                    elif node.tag == W + "tab":
                        pieces.append("\t")
                    elif node.tag in (W + "br", W + "cr"):
                        pieces.append("\n")
                text = "".join(pieces).strip()
                if text:
                    total += len(prefix) + len(text) + 2
                    if total > 1_000_000:
                        raise ValueError
                    paragraphs.append(prefix + text)
                element.clear()
        return "\n\n".join(paragraphs)


if __name__ == "__main__":
    if sys.platform.startswith("linux"):
        import resource

        memory = 384 * 1024**2
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    try:
        sys.stdout.buffer.write(extract(sys.stdin.buffer.read()).encode("utf-8"))
    except Exception:
        sys.exit(1)
