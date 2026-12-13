"""No daemon, local parser or network required for IPC failure tests."""

import asyncio
import struct
from unittest.mock import AsyncMock, Mock

import pytest

from app.core.config import get_settings
from app.services import extraction
from app.services.extraction import InvalidDocument, extract_text
from parser_worker import server
from tests.test_document_lifecycle import queue
from tests.test_retrieval import authorized as authorized


class Peer:
    def __init__(self, reply):
        self.reply = reply
        self.sent = b""

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def connect(self, path):
        if isinstance(self.reply, Exception):
            raise self.reply

    def settimeout(self, seconds):
        assert 0 <= seconds <= 30

    def recv(self, count):
        assert count <= 65536
        self.reply, result = self.reply[count:], self.reply[:count]
        return result

    def sendall(self, data):
        self.sent += data


def peers(monkeypatch, *replies):
    sockets = [Peer(data) for data in replies]
    monkeypatch.setattr(extraction.socket, "AF_UNIX", 1, raising=False)
    factory = Mock(side_effect=sockets)
    monkeypatch.setattr(extraction.socket, "socket", factory)
    return sockets


CLEAN = b"stream: OK\0"


@pytest.mark.parametrize(
    "error",
    [
        FileNotFoundError(),
        ConnectionRefusedError(),
        TimeoutError(),
        b"stream: Eicar FOUND\0",
        b"stream: ERROR\0",
        b"stream: OK",
        b"",
    ],
)
def test_scanner_must_confirm_clean_before_parsing(monkeypatch, error):
    peers(monkeypatch, error)
    with pytest.raises(InvalidDocument):
        extract_text(b"data", "text/plain")
    assert extraction.socket.socket.call_count == 1


@pytest.mark.parametrize(
    "error",
    [
        FileNotFoundError(),
        ConnectionRefusedError(),
        TimeoutError(),
        b"\0\0",
        b"\0" * 4,
        struct.pack("!I", 4_000_001),
        b"\0\0\0\2x",
        b"\0\0\0\1\xff",
        pytest.param(
            struct.pack("!I", 1_000_001) + b"a" * 1_000_001, id="too-many-characters"
        ),
    ],
)
def test_parser_failure_has_no_local_fallback(monkeypatch, error):
    peers(monkeypatch, CLEAN, error)
    with pytest.raises(InvalidDocument):
        extract_text(b"data", "text/plain")


def test_both_services_receive_the_same_bytes_and_only_bounded_frames(monkeypatch):
    scan, parser = peers(monkeypatch, CLEAN, b"\0\0\0\3abc")
    assert extract_text(b"abc", "text/plain") == "abc"
    assert scan.sent == b"zINSTREAM\0\0\0\0\3abc" + b"\0" * 4
    assert parser.sent == b"T\0\0\0\3abc"
    with pytest.raises(InvalidDocument):
        extract_text(b"x" * (get_settings().max_upload_bytes + 1), "text/plain")


@pytest.mark.parametrize("header", [b"P\xff\xff\xff\xff", b"X\0\0\0\1", b"P\0\0\0\2x"])
def test_supervisor_rejects_bad_frame_before_fork(monkeypatch, header):
    spawn = AsyncMock()
    monkeypatch.setattr(server, "supervise", spawn)

    async def run():
        reader = asyncio.StreamReader()
        reader.feed_data(header)
        reader.feed_eof()
        writer = Mock(drain=AsyncMock())
        await server.handle(reader, writer)
        writer.write.assert_called_once_with(b"\0" * 4)
        writer.close.assert_called_once()
        spawn.assert_not_called()

    asyncio.run(run())


@pytest.mark.parametrize("failure", ["timeout", "disconnect", "oversize", "crash"])
def test_supervisor_reaps_entire_group(monkeypatch, failure):
    kill = Mock()
    monkeypatch.setattr(server.os, "killpg", kill, raising=False)
    monkeypatch.setattr(server.signal, "SIGKILL", 9, raising=False)
    child = Mock(pid=99, wait=AsyncMock(return_value=1))
    spawn = AsyncMock(return_value=child)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    child.stdin.drain = AsyncMock()
    child.stdout.read = AsyncMock(
        side_effect=([b"x" * 65536, b""] if failure == "oversize" else [b"", b""])
    )
    monkeypatch.setattr(server, "MAX_OUTPUT", 100)

    async def run():
        reader = asyncio.StreamReader()
        if failure == "disconnect":
            reader.feed_eof()
        if failure == "timeout":
            monkeypatch.setattr(asyncio, "wait", AsyncMock(return_value=(set(), set())))
        with pytest.raises(ValueError):
            await server.supervise(reader, b"Tdata")

    asyncio.run(run())
    kill.assert_called_once_with(99, 9)
    child.wait.assert_awaited()
    assert spawn.call_args.kwargs["close_fds"]
    assert spawn.call_args.kwargs["start_new_session"]
    assert spawn.call_args.kwargs["env"] == {}


def test_scanner_timeout_prevents_publication(authorized, monkeypatch):
    operation = queue(authorized)
    scan = Mock(side_effect=TimeoutError)
    parser = Mock()
    monkeypatch.setattr(extraction, "_scan", scan)
    monkeypatch.setattr(extraction, "_parse", parser)
    assert authorized.run_worker()
    scan.assert_called_once()
    parser.assert_not_called()
    assert authorized.get(f"/documents/{operation}/status").json()["status"] == "failed"
    assert not authorized.get("/documents").json()
