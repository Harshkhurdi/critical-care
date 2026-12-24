"""Integrity contract for the optional release-pinned offline OCR installer."""
from hashlib import sha1, sha256
from pathlib import Path
import runpy

import pytest


def test_hindi_installer_verifies_git_blob_before_computing_sha256():
    functions = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts" / "install_hindi_ocr.py"))
    verify = functions["verified_blob"]
    sample = b"synthetic test bytes (not language data)"
    oid = sha1(b"blob " + str(len(sample)).encode() + b"\0" + sample).hexdigest()
    assert verify(sample, oid) == sha256(sample).hexdigest()
    with pytest.raises(ValueError, match="pinned commit"):
        verify(sample + b"!", oid)
    with pytest.raises(ValueError, match="permitted model size"):
        verify(b"", oid)
