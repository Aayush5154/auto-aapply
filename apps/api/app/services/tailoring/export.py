"""Optional DOCX → PDF conversion through a locally installed LibreOffice."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

_CANDIDATES = (
    "soffice",
    "libreoffice",
    "/usr/bin/soffice",
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
)


def find_soffice() -> str | None:
    for candidate in _CANDIDATES:
        if os.path.isabs(candidate):
            if Path(candidate).is_file():
                return candidate
        else:
            found = shutil.which(candidate)
            if found:
                return found
    return None


def docx_to_pdf(data: bytes, *, timeout: int = 90) -> tuple[bytes | None, dict]:
    binary = find_soffice()
    if binary is None:
        return None, {
            "available": False,
            "reason": (
                "PDF export needs LibreOffice. It is not installed here, so the DOCX "
                "download is the editable output."
            ),
        }

    with tempfile.TemporaryDirectory(prefix="autoapply-pdf-") as workdir:
        source = Path(workdir) / "tailored.docx"
        profile = Path(workdir) / "profile"
        source.write_bytes(data)
        command = [
            binary,
            "--headless",
            "--norestore",
            f"-env:UserInstallation={profile.as_uri()}",
            "--convert-to",
            "pdf",
            "--outdir",
            workdir,
            str(source),
        ]
        try:
            completed = subprocess.run(
                command, capture_output=True, timeout=timeout, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return None, {"available": True, "reason": f"PDF conversion failed: {exc}"}

        output = Path(workdir) / "tailored.pdf"
        if completed.returncode != 0 or not output.is_file():
            detail = (completed.stderr or b"").decode("utf-8", "ignore")[-300:]
            return None, {"available": True, "reason": f"PDF conversion failed. {detail}".strip()}

        return output.read_bytes(), {"available": True, "binary": binary}
