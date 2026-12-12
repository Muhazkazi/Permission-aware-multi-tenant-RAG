"""Generate the TypeScript contract without a running server or credentials."""

import json
import subprocess
from pathlib import Path

from app.main import app

root = Path(__file__).resolve().parent
cli = root / "node_modules/openapi-typescript/bin/cli.js"
result = subprocess.run(
    ["node", str(cli)],
    input=json.dumps(app.openapi()).encode(),
    stdout=subprocess.PIPE,
    check=True,
)
(root / "src/lib/api.d.ts").write_bytes(result.stdout.replace(b"\r\n", b"\n"))

