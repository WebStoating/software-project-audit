"""Pinned report image: build, and run WeasyPrint on audit/raw/report/ with no network."""
from __future__ import annotations

import hashlib
import json
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import ASSETS_DIR, SKILL_VERSION

DOCKERFILE = ASSETS_DIR / "report.Dockerfile"
TOOL_VERSIONS = ASSETS_DIR / "tool-versions.json"
RENDER_SCRIPT = ASSETS_DIR / "render_pdf.py"
BUILD_TIMEOUT = 1800
RENDER_TIMEOUT = 600
REPORT_USER = "10001:10001"


def image_tag(*parts: bytes) -> str:
    """Tag that changes whenever a pin, the Dockerfile or the in-image render script changes."""
    h = hashlib.sha256(b"".join(parts)).hexdigest()[:12]
    return "software-project-audit-report:%s-%s" % (SKILL_VERSION, h)


REPORT_IMAGE = image_tag(TOOL_VERSIONS.read_bytes(), DOCKERFILE.read_bytes(), RENDER_SCRIPT.read_bytes())


@dataclass
class CompletedRun:
    exit_code: Optional[int]
    stdout: str
    stderr: str
    timed_out: bool
    duration_s: float


def _text(data) -> str:
    if data is None:
        return ""
    return data.decode("utf-8", errors="replace") if isinstance(data, bytes) else data


def run(argv: list, timeout: int) -> CompletedRun:
    """Run argv (never a shell). Never raises on non-zero exit, timeout or a missing executable."""
    start = time.monotonic()
    try:
        r = subprocess.run(argv, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        return CompletedRun(None, _text(exc.stdout), _text(exc.stderr), True, time.monotonic() - start)
    except OSError as exc:
        return CompletedRun(None, "", "%s: %s" % (type(exc).__name__, exc), False, time.monotonic() - start)
    return CompletedRun(r.returncode, _text(r.stdout), _text(r.stderr), False, time.monotonic() - start)


def load_versions() -> dict:
    return json.loads(TOOL_VERSIONS.read_text(encoding="utf-8"))


def _env_name(name: str) -> str:
    return name.upper().replace("-", "_")


def requirements(pins: dict) -> str:
    """pip requirements text: every package in the image, transitive ones included, version- and hash-locked."""
    return "\n".join("%s==%s %s" % (name, pin["version"], " ".join("--hash=sha256:%s" % h for h in pin["sha256"]))
                     for name, pin in pins.items())


def build_args(versions: dict) -> list:
    pairs = [("BASE_IMAGE", versions["base_image"]), ("PY_REQUIREMENTS", requirements(versions["pip"]))]
    for name in ("weasyprint", "pypdfium2"):
        pairs.append(("PY_%s_VERSION" % _env_name(name), versions["pip"][name]["version"]))
    for name, font in versions["fonts"].items():
        prefix = "FONT_" + _env_name(name)
        pairs += [(prefix + "_URL", font["url"]), (prefix + "_SHA256", font["sha256"]),
                  (prefix + "_FILES", " ".join(font["files"]))]
    argv = []
    for key, value in pairs:
        argv += ["--build-arg", "%s=%s" % (key, value)]
    return argv


def docker_available() -> bool:
    return run(["docker", "info", "--format", "{{.ServerVersion}}"], timeout=60).exit_code == 0


def image_exists(tag: str) -> bool:
    return run(["docker", "image", "inspect", tag], timeout=60).exit_code == 0


def build_image(force: bool = False) -> CompletedRun:
    if not force and image_exists(REPORT_IMAGE):
        return CompletedRun(0, "%s already present" % REPORT_IMAGE, "", False, 0.0)
    argv = ["docker", "build", "-t", REPORT_IMAGE, *build_args(load_versions()),
            "-f", str(DOCKERFILE), str(ASSETS_DIR)]
    return run(argv, timeout=BUILD_TIMEOUT)


def render_argv(work: Path) -> list:
    """WeasyPrint container: only the report work folder is mounted; no network, read-only root."""
    return ["docker", "run", "--rm", "--user", REPORT_USER, "--network", "none", "--read-only",
            "--tmpfs", "/tmp", "-v", "%s:/work" % Path(work).resolve(), REPORT_IMAGE]


def render(work: Path) -> CompletedRun:
    return run(render_argv(work), timeout=RENDER_TIMEOUT)
