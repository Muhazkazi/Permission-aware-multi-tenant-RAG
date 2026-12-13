"""Download a verified MiniLM directory on a connected build machine."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from app.services.minilm import FILES, MODEL, REVISION, directory, verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", nargs="?", type=Path, default=directory(MODEL))
    root = parser.parse_args().destination
    if not root.exists():
        root.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=root.parent) as tmp:
            stage = Path(tmp) / "model"
            with httpx.Client(follow_redirects=True, timeout=120) as client:
                for name in FILES:
                    url = f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}"
                    path = stage / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with client.stream("GET", url) as response, path.open("xb") as out:
                        response.raise_for_status()
                        for data in response.iter_bytes():
                            out.write(data)
            verify(stage)
            stage.rename(root)
    verify(root)
    print(f"Verified {MODEL} at {REVISION}.")


if __name__ == "__main__":
    main()
