#!/usr/bin/env python3
"""Offline, version-exact documentation lookup for BOSL2 and cadastrophe libs.

Scans every colon-separated directory in OPENSCADPATH for `BOSL2/*.scad` and
`cadastrophe/*.scad`, parsing BOSL2-style docblock comments directly from the
installed source so signatures never drift from `flake.lock`.

Usage:
    bosl2_docs.py <query> [--examples] [--list] [--file MOD] [--json] [--all]

Exit codes:
    0  at least one match found
    1  no matches found / OPENSCADPATH empty
    2  bad CLI usage
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

HEADER_RE = re.compile(
    r"^//\s*(Function&Module|Module|Function|Constant):\s*(.+?)\s*$"
)
SECTION_RE = re.compile(
    r"^//\s*(Synopsis|SynTags|Topics|See Also|Usage|Description|Arguments|Example(?:\([^)]*\))?):\s*(.*)$"
)
LIBS = ("BOSL2", "cadastrophe")


def iter_lib_files(file_filter=None):
    """Yield (lib_name, filename, Path) across unique OPENSCADPATH entries."""
    raw_path = os.environ.get("OPENSCADPATH", "")
    seen_dirs = set()
    seen_files = set()

    for entry in raw_path.split(os.pathsep):
        if not entry:
            continue
        base = Path(entry)
        if not base.is_dir():
            continue
        base_real = base.resolve()
        if base_real in seen_dirs:
            continue
        seen_dirs.add(base_real)

        for lib in LIBS:
            lib_dir = base / lib
            if not lib_dir.is_dir():
                continue
            for scad in sorted(lib_dir.glob("*.scad")):
                if file_filter:
                    filt = file_filter.removesuffix(".scad").lower()
                    if scad.stem.lower() != filt and scad.name.lower() != filt:
                        continue
                key = (lib, scad.name)
                if key in seen_files:
                    continue
                seen_files.add(key)
                yield lib, scad.name, scad


def parse_scad_docs(lib, filename, path):
    """Parse BOSL2-style docblocks from a single .scad file."""
    entries = []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return entries

    cur = None
    cur_section = None

    def flush():
        nonlocal cur, cur_section
        if cur is not None:
            for k in ("usage", "description", "arguments", "examples"):
                cur[k] = [ln.rstrip() for ln in cur[k]]
            entries.append(cur)
        cur = None
        cur_section = None

    for line in lines:
        m_hdr = HEADER_RE.match(line)
        if m_hdr:
            flush()
            raw_sym = m_hdr.group(2).strip()
            name = raw_sym.rstrip("()")
            cur = {
                "lib": lib,
                "file": filename,
                "kind": m_hdr.group(1),
                "symbol": raw_sym,
                "name": name,
                "synopsis": "",
                "see_also": "",
                "usage": [],
                "description": [],
                "arguments": [],
                "examples": [],
            }
            cur_section = None
            continue

        if cur is None:
            continue

        if not line.startswith("//"):
            flush()
            continue

        m_sec = SECTION_RE.match(line)
        if m_sec:
            sec, rest = m_sec.group(1), m_sec.group(2).strip()
            if sec == "Synopsis":
                cur["synopsis"] = rest
                cur_section = "synopsis"
            elif sec == "See Also":
                cur["see_also"] = rest
                cur_section = "see_also"
            elif sec == "Usage":
                cur_section = "usage"
                if rest:
                    cur["usage"].append(rest)
            elif sec == "Description":
                cur_section = "description"
                if rest:
                    cur["description"].append(rest)
            elif sec == "Arguments":
                cur_section = "arguments"
                if rest:
                    cur["arguments"].append(rest)
            elif sec.startswith("Example"):
                cur_section = "examples"
                cur["examples"].append(f"[{sec}] {rest}".rstrip())
            else:
                cur_section = "other"
            continue

        body = line[2:]
        if body.startswith("   "):
            body = body[3:]
        elif body.startswith(" "):
            body = body[1:]

        if cur_section == "synopsis" and body.strip():
            cur["synopsis"] = (cur["synopsis"] + " " + body.strip()).strip()
        elif cur_section == "see_also" and body.strip():
            cur["see_also"] = (cur["see_also"] + " " + body.strip()).strip()
        elif cur_section in ("usage", "description", "arguments", "examples"):
            cur[cur_section].append(body)

    flush()
    return entries


def load_all_docs(file_filter=None):
    docs = []
    for lib, filename, path in iter_lib_files(file_filter=file_filter):
        docs.extend(parse_scad_docs(lib, filename, path))
    return docs


def format_entry(e, show_examples=False):
    lines = [
        f"{e['lib']}/{e['file']} — {e['kind']}: {e['symbol']}",
    ]
    if e["synopsis"]:
        lines.append(f"  Synopsis: {e['synopsis']}")
    if e["usage"]:
        lines.append("  Usage:")
        for ln in e["usage"]:
            lines.append(f"    {ln}" if ln else "")
    if e["description"]:
        lines.append("  Description:")
        for ln in e["description"]:
            lines.append(f"    {ln}" if ln else "")
    if e["arguments"]:
        lines.append("  Arguments:")
        for ln in e["arguments"]:
            lines.append(f"    {ln}" if ln else "")
    if e["see_also"]:
        lines.append(f"  See Also: {e['see_also']}")
    if show_examples and e["examples"]:
        lines.append("  Examples:")
        for ln in e["examples"]:
            lines.append(f"    {ln}" if ln else "")
    return "\n".join(lines)


def search_docs(docs, query, allow_exact=True):
    q_clean = query.strip().rstrip("()").lower()
    if allow_exact:
        exact = [e for e in docs if e["name"].lower() == q_clean]
        if exact:
            return exact, True
    matches = [
        e
        for e in docs
        if q_clean in e["name"].lower() or q_clean in e["synopsis"].lower()
    ]
    matches.sort(key=lambda e: (0 if q_clean in e["name"].lower() else 1, e["lib"], e["name"].lower()))
    return matches, False


def main(argv=None):
    p = argparse.ArgumentParser(description="Search offline BOSL2 and cadastrophe OpenSCAD docs.")
    p.add_argument("query", help="symbol name or keyword substring")
    p.add_argument("--examples", action="store_true", help="include Example blocks for exact matches")
    p.add_argument("--list", action="store_true", help="list matching symbols instead of full docblock")
    p.add_argument("--file", dest="file_filter", default=None, help="limit search to one module file (e.g. shapes3d)")
    p.add_argument("--json", action="store_true", help="emit JSON output")
    p.add_argument("--all", action="store_true", help="show all list matches (default cap: 40)")
    args = p.parse_args(argv)

    docs = load_all_docs(file_filter=args.file_filter)
    if not docs:
        msg = "no BOSL2/cadastrophe libraries found on OPENSCADPATH"
        if args.json:
            print(json.dumps({"ok": False, "error": msg, "matches": []}))
        else:
            print(f"error: {msg}", file=sys.stderr)
        return 1

    matches, is_exact = search_docs(docs, args.query, allow_exact=not args.list)
    if not matches:
        if args.json:
            print(json.dumps({"ok": False, "query": args.query, "exact": False, "matches": []}))
        else:
            print(f"No matches for '{args.query}'.", file=sys.stderr)
        return 1

    if args.json:
        out = matches if args.all or is_exact else matches[:40]
        print(json.dumps({"ok": True, "query": args.query, "exact": is_exact, "matches": out}, indent=2))
        return 0

    if is_exact and not args.list:
        print("\n\n".join(format_entry(e, show_examples=args.examples) for e in matches))
        return 0

    shown = matches if args.all else matches[:40]
    for e in shown:
        syn = f" — {e['synopsis']}" if e["synopsis"] else ""
        print(f"{e['lib']}/{e['file']}: {e['symbol']}{syn}")
    if len(matches) > len(shown):
        print(f"... ({len(matches) - len(shown)} more; pass --all to show all)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
