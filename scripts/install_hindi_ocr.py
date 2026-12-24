"""Explicitly provision Hindi OCR from a pinned official Tesseract release.

The signed 4.1.0 release points to this exact commit:
https://github.com/tesseract-ocr/tessdata_fast/releases/tag/4.1.0
Git verifies the commit/tree/blob objects over HTTPS. We record the resulting
SHA-256, verify the local engine can load the model, and only then install it.
No application/runtime network operation is involved.
"""
from hashlib import sha1, sha256
import os
from pathlib import Path
import re
import subprocess
import tempfile

import pymupdf

REPO = "https://github.com/tesseract-ocr/tessdata_fast.git"
COMMIT = "65727574dfcd264acbb0c3e07860e4e9e9b22185"
MAX_BYTES = 6_000_000


def verified_blob(blob, oid):
    if not 0 < len(blob) <= MAX_BYTES:
        raise ValueError("Hindi language data exceeds the permitted model size.")
    # Git's object identity is SHA-1 of its typed, length-prefixed data. The
    # release commit binds the tree, which binds this exact blob identity.
    if sha1(b"blob " + str(len(blob)).encode() + b"\0" + blob).hexdigest() != oid:
        raise ValueError("Downloaded Hindi model does not match the pinned commit's blob.")
    return sha256(blob).hexdigest()


def install():
    runtime = Path(__file__).resolve().parents[1] / ".runtime"
    folder = runtime / "tessdata"
    if runtime.is_symlink() or folder.is_symlink():
        raise ValueError("Use the local workspace OCR directory, not a symbolic link.")
    folder.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_CONFIG_COUNT", "GIT_SSL_NO_VERIFY", "GIT_CONFIG_PARAMETERS"):
        env.pop(key, None)
    # No clone checkout, credentials, redirected repository, or remote scripts.
    with tempfile.TemporaryDirectory(prefix=".hindi-model-", dir=folder) as tmp:
        stage = Path(tmp)
        repo = stage / "git"

        def git(*args, timeout=90):
            return subprocess.run(
                ["git", "-c", "http.sslVerify=true", "-c", "http.followRedirects=false",
                 "-c", "credential.helper=", "-c", "http.lowSpeedLimit=1024", "-c", "http.lowSpeedTime=15",
                 *args], env=env, check=True, capture_output=True, timeout=timeout,
            ).stdout

        git("init", "--bare", str(repo), timeout=10)
        git("-C", str(repo), "remote", "add", "origin", REPO, timeout=10)
        git("-C", str(repo), "config", "remote.origin.promisor", "true", timeout=10)
        git("-C", str(repo), "config", "remote.origin.partialclonefilter", "blob:none", timeout=10)
        git("-C", str(repo), "fetch", "--depth=1", "--filter=blob:none", "--no-tags", "origin", COMMIT)
        if git("-C", str(repo), "rev-parse", "FETCH_HEAD", timeout=10).decode().strip() != COMMIT:
            raise ValueError("Tesseract release commit did not match the reviewed pin.")
        oid = git("-C", str(repo), "rev-parse", f"{COMMIT}:hin.traineddata", timeout=10).decode().strip()
        if not re.fullmatch(r"[a-f0-9]{40}", oid):
            raise ValueError("Unexpected Tesseract blob identity.")
        if not 0 < int(git("-C", str(repo), "cat-file", "-s", oid)) <= MAX_BYTES:
            raise ValueError("Hindi language data exceeds the permitted model size.")
        blob = git("-C", str(repo), "cat-file", "blob", oid)
        digest = verified_blob(blob, oid)
        model = stage / "hin.traineddata"
        model.write_bytes(blob)
        probe = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 64, 64), False)
        probe.clear_with(255)
        probe.pdfocr_tobytes(language="hin", tessdata=str(stage))
        model.replace(folder / "hin.traineddata")
        receipt = stage / "hin.traineddata.sha256"
        receipt.write_text(f"{digest}  hin.traineddata\n# commit {COMMIT}; git blob {oid}\n")
        receipt.replace(folder / "hin.traineddata.sha256")
        print(f"Hindi OCR model installed and successfully loaded. SHA-256: {digest}")


if __name__ == "__main__":
    try:
        install()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        # Do not include credentials or external response bodies in diagnostics.
        raise SystemExit(f"Hindi OCR installation failed ({type(exc).__name__}); existing local language files were not replaced.")
