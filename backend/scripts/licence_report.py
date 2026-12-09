"""Licence report for every Python and JavaScript dependency (runtime and dev).

Writes docs/licences.md from the locked dependency sets:

- Python: the packages `uv export --frozen` lists for the backend (runtime: without the dev
  group; dev: the rest), with each licence read from the installed package metadata
  (License-Expression, else a short License field, else the trove classifiers).
- JavaScript: every package in frontend/package-lock.json, with the `license` field npm
  records there (`dev: true` marks dev-only packages).

`--check` regenerates the report in memory and fails (exit 1) when
- a licence is AGPL, GPL (not LGPL) or SSPL, or is not on the allowed list (CLAUDE.md rule 11),
- a licence cannot be determined (unknown), or
- the committed docs/licences.md differs from the regenerated report (stale).

No network access: everything comes from the lockfiles and the installed environment.
"""

from __future__ import annotations

import argparse
import importlib.metadata as metadata
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "docs" / "licences.md"
PACKAGE_LOCK = ROOT / "frontend" / "package-lock.json"

# SPDX identifiers allowed by CLAUDE.md rule 11: permissive, LGPL-compatible, MPL-2.0 (used
# unmodified), plus permissive data and font licences (CC-BY-4.0 for caniuse-lite data,
# OFL-1.1 for the Inter font files).
ALLOWED = {
    "0BSD",
    "Apache-2.0",
    "BlueOak-1.0.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "CC-BY-4.0",
    "CC0-1.0",
    "ISC",
    "LGPL-2.1-or-later",
    "LGPL-3.0-or-later",
    "MIT",
    "MIT-CMU",
    "MPL-2.0",
    "OFL-1.1",
    "PSF-2.0",
    "Python-2.0",
    "Unlicense",
}
FORBIDDEN = re.compile(r"\b(AGPL|SSPL)|(?<!L)GPL", re.IGNORECASE)

# Free-text licence strings seen in package metadata, mapped to SPDX.
ALIASES = {
    "apache 2.0": "Apache-2.0",
    "apache software license": "Apache-2.0",
    "apache license 2.0": "Apache-2.0",
    "mit license": "MIT",
    "psfl": "PSF-2.0",
    "python software foundation license": "PSF-2.0",
    "mozilla public license 2.0 (mpl 2.0)": "MPL-2.0",
}

# Packages whose metadata is unusable or absent on this platform; each entry was read from
# the package's PyPI page and licence files by hand. A new package never lands here
# silently: --check fails until it is reviewed and added.
REVIEWED = {
    # Windows-only (sys_platform == 'win32'); not installed on macOS or Linux.
    "colorama": ("BSD-3-Clause", "Windows only; PyPI metadata: BSD License"),
    # License field "BSD-3-Clause, Apache-2.0, dependency licenses": the wheel bundles a
    # PDFium binary (BSD-3-Clause / Apache-2.0) and the libraries listed in its
    # licenses/BUILD_LICENSES (read 2026-12-09): FreeType (FTL), libjpeg-turbo, libpng,
    # libtiff, OpenJPEG, lcms2, zlib, HarfBuzz, abseil, ICU (Unicode licence), LLVM libc
    # (Apache-2.0 with LLVM exception). The only GPL text is the GCC runtime exception in
    # the musl build, which this project does not install.
    "pypdfium2": (
        "BSD-3-Clause AND Apache-2.0",
        "bundled PDFium libraries reviewed by hand (permissive)",
    ),
}


@dataclass(frozen=True)
class Dep:
    ecosystem: str
    name: str
    version: str
    scope: str  # runtime | dev
    licence: str
    note: str = ""


def normalise(raw: str) -> str:
    text = " ".join(raw.split()).strip()
    return ALIASES.get(text.lower(), text)


def python_licence(name: str) -> tuple[str, str]:
    key = name.lower().replace("_", "-")
    if key in REVIEWED:
        return REVIEWED[key]
    try:
        md = metadata.metadata(name)
    except metadata.PackageNotFoundError:
        return "UNKNOWN", "not installed"
    expression = md.get("License-Expression")
    if expression:
        return normalise(expression), ""
    field = (md.get("License") or "").strip()
    if field and "\n" not in field and len(field) <= 40:
        return normalise(field), ""
    classifiers = [
        c.split(" :: ")[-1]
        for c in md.get_all("Classifier") or []
        if c.startswith("License ::") and c != "License :: OSI Approved"
    ]
    if len(classifiers) == 1:
        return normalise(classifiers[0]), "from trove classifier"
    return "UNKNOWN", "no usable licence metadata"


def uv_export(*extra: str) -> dict[str, str]:
    out = subprocess.run(  # noqa: S603 - fixed argument list
        [  # noqa: S607 - uv on PATH (the task runner's tool)
            "uv",
            "export",
            "--frozen",
            "--no-hashes",
            "--no-emit-project",
            "--no-header",
            "--no-annotate",
            *extra,
        ],
        cwd=ROOT / "backend",
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    pins: dict[str, str] = {}
    for line in out.splitlines():
        line = line.split(";")[0].strip()
        if "==" in line:
            name, version = line.split("==", 1)
            pins[name.strip()] = version.strip()
    return pins


def python_deps() -> list[Dep]:
    runtime = uv_export("--no-dev")
    everything = uv_export("--all-groups")
    deps = []
    for name, version in everything.items():
        licence, note = python_licence(name)
        scope = "runtime" if name in runtime else "dev"
        deps.append(Dep("Python", name, version, scope, licence, note))
    return deps


def js_deps() -> list[Dep]:
    lock = json.loads(PACKAGE_LOCK.read_text())
    deps = []
    for path, entry in lock["packages"].items():
        if not path:
            continue
        name = path.rsplit("node_modules/", 1)[-1]
        scope = "dev" if entry.get("dev") else "runtime"
        platform = "platform-specific binary" if entry.get("os") or entry.get("cpu") else ""
        licence = normalise(entry.get("license") or "UNKNOWN")
        deps.append(Dep("JavaScript", name, entry.get("version", "?"), scope, licence, platform))
    return deps


def verdict(licence: str) -> str | None:
    """None when allowed; otherwise the reason it is not.

    An OR expression passes when one alternative is wholly allowed (the project takes that
    licence); an AND expression needs every part allowed.
    """
    if licence == "UNKNOWN":
        return "unknown licence"
    options = [o.strip("() ") for o in licence.strip("()").split(" OR ")]
    for option in options:
        parts = [p.strip("() ") for p in option.split(" AND ")]
        if all(p in ALLOWED for p in parts):
            return None
    if FORBIDDEN.search(licence):
        return f"forbidden licence (AGPL, GPL or SSPL): {licence}"
    return f"not allowed: {licence}"


EXTERNAL = """\
## Tools and assets outside the lockfiles

| Component | Licence | How it is used |
|---|---|---|
| Tesseract OCR | Apache-2.0 | Separate process (`tesseract` CLI); Homebrew locally, apt in CI \
and in the Docker image built in CI, which is never published (ADR 0026). |
| gitleaks | MIT | Separate CLI for secret scanning, locally and in CI. |
| uv | MIT OR Apache-2.0 | Python environment and lockfile manager (CLI). |
| Node.js / npm | MIT / Artistic-2.0 | Toolchain (CLI). |
| Playwright browsers (Chromium, WebKit) | BSD-3-Clause / LGPL-2.1 and BSD | \
Test-only binaries downloaded by Playwright; never shipped. |
| Inter font files | OFL-1.1 | Self-hosted woff2 from the npm package listed below. |
| Lucide icons | ISC | npm package listed below. |
"""


def render(deps: list[Dep]) -> str:
    lines = [
        "# Dependency licences",
        "",
        "Generated by `make licences` (`backend/scripts/licence_report.py`) from `backend/uv.lock`",
        "and `frontend/package-lock.json`. Do not edit by hand. CI runs `make licences-check`,",
        "which fails on AGPL, GPL (other than LGPL), SSPL, any licence not on the allowed list,",
        "an unknown licence, or a stale report (CLAUDE.md rule 11).",
        "",
        "Allowed: " + ", ".join(sorted(ALLOWED)) + ". MPL-2.0 packages are used unmodified.",
        "",
    ]
    for ecosystem in ("Python", "JavaScript"):
        group = sorted(
            (d for d in deps if d.ecosystem == ecosystem),
            key=lambda d: (d.scope != "runtime", d.name.lower()),
        )
        counts: dict[str, int] = {}
        for d in group:
            counts[d.licence] = counts.get(d.licence, 0) + 1
        runtime = sum(d.scope == "runtime" for d in group)
        lines += [
            f"## {ecosystem} ({len(group)} packages: "
            f"{runtime} runtime, {len(group) - runtime} dev)",
            "",
            "By licence: "
            + ", ".join(
                f"{k} {v}" for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
            )
            + ".",
            "",
            "| Package | Version | Scope | Licence | Note |",
            "|---|---|---|---|---|",
        ]
        lines += [f"| {d.name} | {d.version} | {d.scope} | {d.licence} | {d.note} |" for d in group]
        lines.append("")
    lines.append(EXTERNAL)
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="verify policy and freshness")
    args = parser.parse_args()
    deps = python_deps() + js_deps()
    problems = [
        f"{d.ecosystem} {d.name}@{d.version}: {v}" for d in deps if (v := verdict(d.licence))
    ]
    report = render(deps)
    if args.check:
        if REPORT.read_text() != report:
            problems.append("docs/licences.md is stale: run `make licences`")
    else:
        REPORT.write_text(report)
        print(f"wrote {REPORT.relative_to(ROOT)} ({len(deps)} packages)")
    for problem in problems:
        print(f"LICENCE POLICY: {problem}", file=sys.stderr)
    if args.check and not problems:
        print(f"licences ok: {len(deps)} packages, none forbidden or unknown")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
