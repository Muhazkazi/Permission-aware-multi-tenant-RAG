"""Bounded clients for the two isolated, offline file services."""

import socket
import struct
from contextlib import contextmanager
from time import monotonic

from app.core.config import get_settings

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
KINDS = {"text/plain": b"T", "application/pdf": b"P", DOCX: b"W"}
MAX_TEXT_CHARS = 1_000_000
MAX_RESPONSE = 4 * MAX_TEXT_CHARS


class InvalidDocument(ValueError):
    """Untrusted content or an unavailable service. Never expose peer output."""


@contextmanager
def _connect(path, seconds):
    deadline = monotonic() + seconds
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
        peer.settimeout(seconds)
        peer.connect(str(path))
        yield peer, deadline


def _receive(peer, deadline, count):
    result = bytearray()
    while len(result) < count:
        peer.settimeout(max(0, deadline - monotonic()))
        part = peer.recv(min(65536, count - len(result)))
        if not part:
            raise InvalidDocument
        result.extend(part)
    return bytes(result)


def _scan(data):
    # clamd zINSTREAM. Accept only a complete, exact clean reply.
    with _connect(get_settings().clamav_socket, 30) as (peer, deadline):
        peer.sendall(b"zINSTREAM\0")
        for start in range(0, len(data), 65536):
            block = data[start : start + 65536]
            peer.settimeout(max(0, deadline - monotonic()))
            peer.sendall(struct.pack("!I", len(block)) + block)
        peer.sendall(b"\0" * 4)
        clean = b"stream: OK\0"
        if _receive(peer, deadline, len(clean)) != clean:
            raise InvalidDocument


def _parse(kind, data):
    with _connect(get_settings().parser_socket, 20) as (peer, deadline):
        peer.sendall(kind + struct.pack("!I", len(data)))
        peer.sendall(data)
        size = int.from_bytes(_receive(peer, deadline, 4), "big")
        if not 0 < size <= MAX_RESPONSE:
            raise InvalidDocument
        return _receive(peer, deadline, size)


def extract_text(data: bytes, media_type: str) -> str:
    if media_type not in KINDS or not 0 < len(data) <= get_settings().max_upload_bytes:
        raise InvalidDocument
    try:
        _scan(data)
        result = _parse(KINDS[media_type], data)
        if not 0 < len(result) <= MAX_RESPONSE:
            raise InvalidDocument
        text = result.decode("utf-8-sig")
    except (OSError, UnicodeError, AttributeError):
        raise InvalidDocument from None
    if media_type == "text/plain" and text.lstrip().startswith("%PDF-"):
        raise InvalidDocument
    if (
        len(text) > MAX_TEXT_CHARS
        or not any(char.isalnum() for char in text)
        or any(
            (ord(char) < 32 and char not in "\t\r\n\f") or 127 <= ord(char) <= 159
            for char in text
        )
    ):
        raise InvalidDocument
    return text
