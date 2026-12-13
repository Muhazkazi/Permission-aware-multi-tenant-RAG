"""Short-lived parser. No service credentials, mounted data or inherited sockets."""

import sys


def parse(kind, data):
    if kind == b"P":
        from parser_worker.pdf import extract
    elif kind == b"W":
        from parser_worker.docx import extract
    elif kind == b"T":
        return data.decode("utf-8-sig")
    else:
        raise ValueError
    return extract(data)


if __name__ == "__main__":
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (384 * 1024**2,) * 2)
    resource.setrlimit(resource.RLIMIT_CPU, (14, 15))
    try:
        stream = sys.stdin.buffer
        output = parse(stream.read(1), stream.read(32 * 1024**2))
        if not 0 < len(output) <= 1_000_000:
            raise ValueError
        sys.stdout.buffer.write(output.encode())
    except Exception:
        sys.exit(1)
