"""Host probe for the .NET SDK. `dotnet --version` runs the SDK resolver (honouring global.json). It is not project
code only while global.json does not point sdk.paths into the project: the planner checks that first."""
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


def project_local_sdk(start: Path, project: Path) -> "tuple | None":
    """(global.json relative path, entries) when the global.json the SDK resolver would use, from start up to the
    project root, points `sdk.paths` anywhere but the installed SDK ($host$): such an SDK is project code."""
    import json

    d = Path(start)
    project = Path(project)
    while True:
        gj = d / "global.json"
        if gj.is_file():
            try:
                data = json.loads(gj.read_text(encoding="utf-8-sig", errors="replace"))
            except ValueError:
                return None
            sdk = data.get("sdk") if isinstance(data, dict) else None
            paths = sdk.get("paths") if isinstance(sdk, dict) else None
            if isinstance(paths, list):
                local = [str(p) for p in paths if str(p) != "$host$"]
                if local:
                    return gj.relative_to(project).as_posix(), local
            return None  # the resolver stops at the first global.json
        if d == project or d.parent == d:
            return None
        d = d.parent
