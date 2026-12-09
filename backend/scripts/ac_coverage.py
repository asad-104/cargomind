"""Acceptance-criteria coverage matrix: every AC in docs/spec.md → the tests that cite it.

A test cites an AC with `AC-nn` (or a range `AC-nn to AC-mm`) in a comment on its header
line, in its docstring, in a comment directly above it, or in a `# --- section (AC-nn) ---`
comment that covers the tests after it. File-level citations (a module docstring or file
header comment) are listed separately. ACs with no test are listed only with a reason in
GAPS below.

Writes docs/ac-coverage.md; `--check` fails when an AC has neither a test nor a documented
gap, when a gap is documented for an AC that is now tested, or when the file is stale.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "docs" / "spec.md"
REPORT = ROOT / "docs" / "ac-coverage.md"
REF = re.compile(r"AC-(\d+)(?:\s*(?:to|\u2013|-)\s*AC-(\d+))?")
SPEC_AC = re.compile(r"^- \*\*AC-(\d+)\*\*\s*(?:\*\([^)]*\)\*\s*)?(.*)$")

# ACs verified by a manual or procedural check rather than an automated test.
GAPS: dict[int, str] = {}


def refs(text: str) -> set[int]:
    out: set[int] = set()
    for start, end in REF.findall(text):
        first = int(start)
        out.update(range(first, int(end) + 1) if end else [first])
    return out


def spec_acs() -> dict[int, str]:
    acs: dict[int, str] = {}
    for line in SPEC.read_text().splitlines():
        m = SPEC_AC.match(line)
        if m:
            title = re.sub(r"[*`]", "", m.group(2)).strip()
            acs[int(m.group(1))] = title if len(title) <= 90 else title[:87].rstrip() + "…"
    return acs


def _python(path: Path, tests: dict[int, set[str]], files: dict[int, set[str]]) -> None:
    rel = path.relative_to(ROOT).as_posix()
    source = path.read_text()
    lines = source.splitlines()
    tree = ast.parse(source)
    doc = ast.get_docstring(tree) or ""
    for ac in refs(doc):
        files[ac].add(rel)
    section: set[int] = set()
    section_at = 0
    functions = sorted(
        (n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")),
        key=lambda n: n.lineno,
    )
    for node in functions:
        top = min([node.lineno, *(d.lineno for d in node.decorator_list)])
        for i in range(section_at, top - 1):
            if lines[i].lstrip().startswith("# ---"):
                section = refs(lines[i])
        section_at = top - 1
        header = "\n".join(lines[top - 1 : node.body[0].lineno - 1])
        # Comments inside the body that mark which assertion proves an AC.
        body_comments = "\n".join(
            line.split("#", 1)[1]
            for line in lines[node.body[0].lineno - 1 : node.end_lineno or node.lineno]
            if "#" in line
        )
        above = []
        i = top - 2
        while (
            i >= 0
            and lines[i].lstrip().startswith("#")
            and not lines[i].lstrip().startswith("# ---")
        ):
            above.append(lines[i])
            i -= 1
        found = (
            refs(header)
            | refs(ast.get_docstring(node) or "")
            | refs("\n".join(above))
            | refs(body_comments)
        )
        for ac in found | section:
            tests[ac].add(f"{rel}::{node.name}")


_JS_TEST = re.compile(r"""^\s*(?:test|it)(?:\.\w+)?\(\s*[`"']([^`"']+)""")


def _javascript(path: Path, tests: dict[int, set[str]], files: dict[int, set[str]]) -> None:
    rel = path.relative_to(ROOT).as_posix()
    lines = path.read_text().splitlines()
    first_test = next((i for i, ln in enumerate(lines) if _JS_TEST.match(ln)), len(lines))
    header = [ln for ln in lines[:first_test] if ln.lstrip().startswith(("/*", "*", "//"))]
    for ac in refs("\n".join(header)):
        files[ac].add(rel)
    section: set[int] = set()
    starts = [i for i, line in enumerate(lines) if _JS_TEST.match(line)]
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("// ---"):
            section = refs(stripped)
        m = _JS_TEST.match(line)
        if not m:
            continue
        above = []
        j = i - 1
        while j >= 0 and lines[j].strip().startswith(("//", "*", "/*")):
            above.append(lines[j])
            j -= 1
        end = next((k for k in starts if k > i), len(lines))
        body = "\n".join(
            ln.split("//", 1)[1] for ln in lines[i + 1 : end] if "//" in ln and "://" not in ln
        )
        for ac in refs(line) | refs("\n".join(above)) | refs(body) | section:
            tests[ac].add(f"{rel} > {m.group(1)}")


def collect() -> tuple[dict[int, set[str]], dict[int, set[str]]]:
    tests: dict[int, set[str]] = defaultdict(set)
    files: dict[int, set[str]] = defaultdict(set)
    for path in sorted((ROOT / "backend" / "tests").glob("test_*.py")):
        _python(path, tests, files)
    frontend = ROOT / "frontend"
    for pattern in ("src/**/*.test.ts", "src/**/*.test.tsx", "tests/**/*.spec.ts"):
        for path in sorted(frontend.glob(pattern)):
            _javascript(path, tests, files)
    return tests, files


def render(acs: dict[int, str], tests: dict[int, set[str]], files: dict[int, set[str]]) -> str:
    covered = sum(1 for ac in acs if tests.get(ac))
    file_only = sum(1 for ac in acs if not tests.get(ac) and files.get(ac))
    lines = [
        "# Acceptance-criteria coverage",
        "",
        "Generated by `make ac-coverage` (`backend/scripts/ac_coverage.py`) from `docs/spec.md`",
        "and the AC citations in the test files. Do not edit by hand. `make check` fails when",
        "an AC has neither a test nor a documented gap, or when this file is stale.",
        "",
        f"**{len(acs)} ACs:** {covered} cited by named tests, {file_only} by a test file only,",
        f"{len(acs) - covered - file_only} documented gaps.",
        "",
        "| AC | Criterion | Tests |",
        "|---|---|---|",
    ]
    for ac, title in sorted(acs.items()):
        named = sorted(tests.get(ac, ()))
        if named:
            cell = "<br>".join(f"`{t}`" for t in named)
        elif files.get(ac):
            cell = "file: " + ", ".join(f"`{f}`" for f in sorted(files[ac]))
        else:
            cell = f"**Gap:** {GAPS.get(ac, 'no test')}"
        lines.append(f"| AC-{ac:02d} | {title.replace('|', '/')} | {cell} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="AC coverage matrix")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    acs = spec_acs()
    tests, files = collect()
    problems = []
    for ac in acs:
        has = bool(tests.get(ac) or files.get(ac))
        if not has and ac not in GAPS:
            problems.append(f"AC-{ac:02d} has no test and no documented gap")
        if has and ac in GAPS:
            problems.append(f"AC-{ac:02d} is tested now: remove its gap entry")
    report = render(acs, tests, files)
    if args.check:
        if not REPORT.exists() or REPORT.read_text() != report:
            problems.append("docs/ac-coverage.md is stale: run `make ac-coverage`")
    else:
        REPORT.write_text(report)
        print(f"wrote {REPORT.relative_to(ROOT)} ({len(acs)} ACs)")
    for p in problems:
        print(f"AC COVERAGE: {p}", file=sys.stderr)
    if args.check and not problems:
        print(f"ac coverage ok: {len(acs)} ACs")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
