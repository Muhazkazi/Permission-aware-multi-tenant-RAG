"""Single-flight Unix socket supervisor. Only the child imports file parsers."""

import asyncio
import os
import signal
import sys
from contextlib import suppress
from pathlib import Path

SOCKET = Path("/run/parser/parse.sock")
MAX_INPUT = 32 * 1024**2
MAX_OUTPUT = 4_000_000


async def exchange(child, data):
    child.stdin.write(data)
    await child.stdin.drain()
    child.stdin.close()
    output = bytearray()
    while part := await child.stdout.read(65536):
        if len(output) + len(part) > MAX_OUTPUT:
            raise ValueError
        output.extend(part)
    if await child.wait() or not output or len(output.decode()) > 1_000_000:
        raise ValueError
    return output


async def supervise(reader, data):
    child = await asyncio.create_subprocess_exec(
        sys.executable,
        "-B",
        "-m",
        "parser_worker.child",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        close_fds=True,
        env={},
        start_new_session=True,
    )
    result = asyncio.create_task(exchange(child, data))
    disconnected = asyncio.create_task(reader.read(1))
    try:
        done, _ = await asyncio.wait(
            [result, disconnected], timeout=15, return_when=asyncio.FIRST_COMPLETED
        )
        if result not in done or disconnected in done:
            raise ValueError
        return result.result()
    finally:
        with suppress(ProcessLookupError):
            os.killpg(child.pid, signal.SIGKILL)
        disconnected.cancel()
        result.cancel()
        await asyncio.gather(result, disconnected, return_exceptions=True)
        # Drain the pipe so a full asyncio buffer cannot prevent wait() completing.
        while await child.stdout.read(65536):
            pass
        await child.wait()


async def handle(reader, writer):
    try:
        async with asyncio.timeout(5):
            header = await reader.readexactly(5)
            size = int.from_bytes(header[1:], "big")
            if header[:1] not in (b"P", b"W", b"T") or not 0 < size <= MAX_INPUT:
                raise ValueError
            data = header[:1] + await reader.readexactly(size)
        output = await supervise(reader, data)
    except Exception:
        output = b""  # Fixed error frame. Never echo exception or content.
    try:
        writer.write(len(output).to_bytes(4, "big") + output)
        await asyncio.wait_for(writer.drain(), 2)
    except (OSError, TimeoutError):
        pass
    finally:
        writer.close()


async def main():
    import fcntl
    import socket

    os.umask(0o077)
    # Never unlink a live supervisor's socket or an unexpected file.
    with SOCKET.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if SOCKET.is_socket():
            SOCKET.unlink()
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            listener.bind(str(SOCKET))
            listener.listen(8)
            listener.setblocking(False)
            loop = asyncio.get_running_loop()
            while True:
                conn, _ = await loop.sock_accept(listener)
                await handle(*await asyncio.open_unix_connection(sock=conn))


if __name__ == "__main__":
    asyncio.run(main())
