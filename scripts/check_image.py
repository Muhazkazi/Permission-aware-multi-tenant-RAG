"""Run inside the disposable Linux image via verify-image.ps1."""

import os
import subprocess
import sys
from base64 import b64decode
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from alembic.config import Config
from alembic.script import ScriptDirectory

from app.main import app
from app.services import extraction
from app.services.extraction import DOCX, W, extract_text
from app.services.private_storage import tenant_directory

assert "/documents/upload" in app.openapi()["paths"]
assert "site-packages" in Path(extraction.__file__).parts
assert find_spec("pypdf") is None
assert find_spec("parser_worker") is None
os.chdir("/app")
assert (
    ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    == "20261214_0016"
)
for module in (
    "app.worker",
    "scripts.company",
    "scripts.sso",
    "scripts.feedback_totals",
    "scripts.change_read_grant",
    "scripts.change_classification",
    "scripts.reindex",
    "scripts.reconcile",
    "scripts.provision_embeddings",
):
    subprocess.run([sys.executable, "-m", module, "--help"], check=True)
subprocess.run([sys.executable, "-m", "pip", "check"], check=True)

# Static one-page PDF fixture generated with PdfWriter in the test environment.
pdf = b64decode(
    b"JVBERi0xLjMKJeLjz9MKMSAwIG9iago8PAovUHJvZHVjZXIgKHB5cGRmKQo+PgplbmRvYmoK"
    b"MiAwIG9iago8PAovVHlwZSAvUGFnZXMKL0NvdW50IDEKL0tpZHMgWyA0IDAgUiBdCj4+CmVu"
    b"ZG9iagozIDAgb2JqCjw8Ci9UeXBlIC9DYXRhbG9nCi9QYWdlcyAyIDAgUgo+PgplbmRvYmoK"
    b"NCAwIG9iago8PAovVHlwZSAvUGFnZQovUmVzb3VyY2VzIDw8Ci9Gb250IDw8Ci9GMSA8PAov"
    b"VHlwZSAvRm9udAovU3VidHlwZSAvVHlwZTEKL0Jhc2VGb250IC9IZWx2ZXRpY2EKPj4KPj4K"
    b"Pj4KL01lZGlhQm94IFsgMC4wIDAuMCAyMDAgMjAwIF0KL1BhcmVudCAyIDAgUgovQ29udGVu"
    b"dHMgNSAwIFIKPj4KZW5kb2JqCjUgMCBvYmoKPDwKL0xlbmd0aCAzMgo+PgpzdHJlYW0KQlQg"
    b"L0YxIDEyIFRmIChzbW9rZSBjaGVjaykgVGogRVQKZW5kc3RyZWFtCmVuZG9iagp4cmVmCjAg"
    b"NgowMDAwMDAwMDAwIDY1NTM1IGYgCjAwMDAwMDAwMTUgMDAwMDAgbiAKMDAwMDAwMDA1NCAw"
    b"MDAwMCBuIAowMDAwMDAwMTEzIDAwMDAwIG4gCjAwMDAwMDAxNjIgMDAwMDAgbiAKMDAwMDAw"
    b"MDM0MyAwMDAwMCBuIAp0cmFpbGVyCjw8Ci9TaXplIDYKL1Jvb3QgMyAwIFIKL0luZm8gMSAw"
    b"IFIKPj4Kc3RhcnR4cmVmCjQyNQolJUVPRgo="
)
assert extract_text(pdf, "application/pdf").strip() == "smoke check"

word = BytesIO()
with ZipFile(word, "w") as archive:
    archive.writestr(
        "[Content_Types].xml",
        f'<Types><Override PartName="/word/document.xml" '
        f'ContentType="{DOCX}.main+xml"/></Types>',
    )
    archive.writestr(
        "word/document.xml",
        f'<w:document xmlns:w="{W[1:-1]}"><w:body><w:p><w:r><w:t>smoke check'
        "</w:t></w:r></w:p></w:body></w:document>",
    )
assert extract_text(word.getvalue(), DOCX) == "smoke check"

with TemporaryDirectory() as tmp:
    root = Path(tmp) / "private"
    with tenant_directory(root, "a" * 64) as fd:
        assert os.fstat(fd).st_mode & 0o777 == 0o700
    # A link at a generated tenant component must fail closed.
    (root / ("b" * 64)).symlink_to(Path(tmp), target_is_directory=True)
    try:
        with tenant_directory(root, "b" * 64):
            raise AssertionError("Accepted tenant symlink")
    except OSError:
        pass
    if os.geteuid() == 0:
        os.chown(root, 65534, -1)
        try:
            with tenant_directory(root, "a" * 64):
                raise AssertionError("Accepted foreign owner")
        except ValueError:
            pass
        os.chown(root, 0, -1)
    root.chmod(0o755)
    try:
        with tenant_directory(root, "a" * 64):
            raise AssertionError("Accepted public root")
    except ValueError:
        pass
print("Verified wheel, upload route, migration, PDF and DOCX extraction and storage")
