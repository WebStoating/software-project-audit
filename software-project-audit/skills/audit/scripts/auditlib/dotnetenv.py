"""Host probe for the .NET SDK. `dotnet --version` runs the SDK's resolver (honouring global.json), not project code."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


def sdk_version(cwd: Path, env: dict) -> "str | None":
    exe = shutil.which("dotnet", path=env.get("PATH"))
    if not exe:
        return None
    probe_env = dict(env, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1", DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1")
    try:
        r = subprocess.run([exe, "--version"], cwd=str(cwd), capture_output=True, text=True, env=probe_env, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    text = (r.stdout or "").strip()
    return text.splitlines()[-1].strip() if r.returncode == 0 and text else None
