#!/usr/bin/env python3
"""Load, validate, and merge a project's optional project.toml metadata.

The file is OPTIONAL: every key has a default, so tooling never breaks on a
project without one. This module is the single source of truth for the schema —
the `scad` CLI shells out to it and site_assets.py imports it.

Usage:
    project_meta.py PROJECT_DIR --json    # merged metadata, defaults applied
    project_meta.py PROJECT_DIR --parts   # one line per part: name<TAB>mode<TAB>define...
    project_meta.py PROJECT_DIR --checks  # JSON list of [[checks]]
    project_meta.py PROJECT_DIR --sweeps  # JSON list of [[sweeps]]
    project_meta.py PROJECT_DIR --check   # validate; warnings to stderr

Exit codes:
    0  success (including: file absent, or warnings only)
    1  validation error / unreadable file
    2  bad CLI usage
"""
import argparse
import json
import re
import sys
import tomllib
from pathlib import Path

NAME_RE = re.compile(r"^[a-z0-9-]+$")

# Schema: dict -> table of typed keys, ("list", T) -> list of T. A tuple of
# types means "any of". Keys absent from the schema produce warnings (typo
# catcher), wrong types produce errors.
PRINT_KEYS = {
    "material": str,
    "layer_height_mm": (int, float),
    "infill": (str, int, float),
    "infill_pattern": str,
    "walls": int,
    "supports": bool,
    "brim": str,
    "brim_mm": (int, float),
    "center": ("list", (int, float)),
    "settings": ("list", str),
}
BRIMS = ("none", "outer", "inner", "both")

SCHEMA = {
    "project": {
        "title": str,
        "description": str,
        "status": str,
        "printed": bool,
        "tags": ("list", str),
    },
    "parts": {
        "name": str,
        "defines": ("list", str),
        "render_only": bool,
        "expect_bodies": int,
        "expect_euler": int,
        "expect_z0": bool,
        "expect_stable": bool,
        "max_overhang_area": (int, float),
        "max_unsupported_ceiling": (int, float),
        "min_wall_mm": (int, float),
        "overhang_deg": (int, float),
        "max_bed": ("list", (int, float)),
        "print": PRINT_KEYS,
    },
    "checks": {
        "name": str,
        "defines": ("list", str),
        "expect_empty": bool,
        "expect_bodies": int,
        "expect_euler": int,
        "expect_z0": bool,
        "expect_stable": bool,
        "max_overhang_area": (int, float),
        "max_unsupported_ceiling": (int, float),
        "min_wall_mm": (int, float),
        "overhang_deg": (int, float),
        "max_bed": ("list", (int, float)),
    },
    "sweeps": {
        "name": str,
        "var": str,
        "values": ("list", (str, int, float)),
        "defines": ("list", str),
        "expect_empty": bool,
        "expect_bodies": int,
        "expect_euler": int,
        "expect_z0": bool,
        "expect_stable": bool,
        "overhang_deg": (int, float),
        "max_overhang_area": (int, float),
        "max_unsupported_ceiling": (int, float),
        "min_wall_mm": (int, float),
        "max_bed": ("list", (int, float)),
    },
    "print": {
        **PRINT_KEYS,
        "orientation": str,
        "notes": str,
        "max_bed": ("list", (int, float)),
    },
    "bom": {
        "name": str,
        "qty": int,
        "spec": str,
        "link": str,
    },
    "links": {
        "label": str,
        "url": str,
    },
}
ARRAY_TABLES = {"parts", "checks", "sweeps", "bom", "links"}
STATUSES = ("wip", "released")

PART_CHECK_KEYS = (
    "expect_bodies",
    "expect_euler",
    "expect_z0",
    "expect_stable",
    "max_overhang_area",
    "max_unsupported_ceiling",
    "min_wall_mm",
    "overhang_deg",
    "max_bed",
)


def _matches_type(val, spec):
    """Strict runtime type check where bool never satisfies int or float."""
    if spec is bool:
        return isinstance(val, bool)
    if spec is int:
        return isinstance(val, int) and not isinstance(val, bool)
    if spec is float:
        return isinstance(val, float)
    if isinstance(spec, tuple):
        return any(_matches_type(val, s) for s in spec)
    return isinstance(val, spec)


def _check_table(table, spec, where, errors, warnings):
    if not isinstance(table, dict):
        errors.append(f"{where}: expected a table")
        return
    for key, val in table.items():
        if key not in spec:
            warnings.append(f"{where}: unknown key '{key}' (typo?)")
            continue
        want = spec[key]
        if isinstance(want, dict):
            _check_table(val, want, f"{where}.{key}", errors, warnings)
            continue
        if isinstance(want, tuple) and len(want) == 2 and want[0] == "list":
            elem_type = want[1]
            if not isinstance(val, list) or not all(_matches_type(v, elem_type) for v in val):
                errors.append(f"{where}.{key}: expected list matching {elem_type!r}")
        elif not _matches_type(val, want):
            errors.append(f"{where}.{key}: wrong type {type(val).__name__}")

        if key == "max_bed" and isinstance(val, list):
            if len(val) != 3 or not all(_matches_type(v, (int, float)) and v > 0 for v in val):
                errors.append(f"{where}.max_bed: expected 3 positive numbers [W, D, H]")
        if key == "brim" and val not in BRIMS:
            errors.append(f"{where}.brim: must be one of {BRIMS}, got {val!r}")
        if key == "center" and isinstance(val, list) and len(val) != 2:
            errors.append(f"{where}.center: expected [X, Y]")


def validate(raw):
    """Return (errors, warnings) lists for a parsed project.toml dict."""
    errors, warnings = [], []
    for key, val in raw.items():
        if key not in SCHEMA:
            warnings.append(f"unknown table '{key}' (typo?)")
        elif key in ARRAY_TABLES:
            if not isinstance(val, list):
                errors.append(f"'{key}' must be an array of tables ([[{key}]])")
                continue
            seen_names = set()
            for i, entry in enumerate(val):
                where = f"{key}[{i}]"
                _check_table(entry, SCHEMA[key], where, errors, warnings)
                if not isinstance(entry, dict):
                    continue
                if key in ("parts", "checks", "sweeps"):
                    pname = entry.get("name")
                    if not isinstance(pname, str) or not NAME_RE.match(pname):
                        errors.append(
                            f"{where}.name: required, lowercase letters/digits/hyphens only (got {pname!r})"
                        )
                    elif pname in seen_names:
                        errors.append(f"{where}.name: duplicate '{pname}'")
                    else:
                        seen_names.add(pname)
                if key == "sweeps":
                    var = entry.get("var")
                    if not isinstance(var, str) or not var:
                        errors.append(f"{where}.var: required non-empty string")
                    vals = entry.get("values")
                    if not isinstance(vals, list) or not vals:
                        errors.append(f"{where}.values: required non-empty list")
        else:
            if not isinstance(val, dict):
                errors.append(f"'{key}' must be a table ([{key}])")
                continue
            _check_table(val, SCHEMA[key], key, errors, warnings)

    proj = raw.get("project")
    status = proj.get("status") if isinstance(proj, dict) else None
    if status is not None and status not in STATUSES:
        errors.append(f"project.status must be one of {STATUSES}, got '{status}'")
    for i, item in enumerate(raw.get("bom", []) if isinstance(raw.get("bom"), list) else []):
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            errors.append(f"bom[{i}]: 'name' is required")
    for i, lnk in enumerate(raw.get("links", []) if isinstance(raw.get("links"), list) else []):
        if not isinstance(lnk, dict) or not isinstance(lnk.get("label"), str) or not isinstance(lnk.get("url"), str):
            errors.append(f"links[{i}]: both 'label' and 'url' are required")
    return errors, warnings


def readme_first_paragraph(projdir):
    """Best-effort one-liner from README.md: first non-heading paragraph,
    markdown links flattened to their text."""
    readme = projdir / "README.md"
    if not readme.is_file():
        return ""
    lines, started = [], False
    for line in readme.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if not started:
            if not s or s.startswith("#") or s.startswith("!["):
                continue
            started = True
        elif not s:
            break
        lines.append(s)
    text = " ".join(lines)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)  # [text](url) -> text
    return re.sub(r"[*_`]", "", text).strip()


def _normalize_part(p):
    out = {
        "name": p["name"],
        "defines": p.get("defines", ['part="%s"' % p["name"]]),
        "render_only": bool(p.get("render_only", False)),
    }
    for k in PART_CHECK_KEYS:
        if k in p:
            out[k] = p[k]
    if "print" in p:
        out["print"] = p["print"]
    return out


def load(projdir):
    """Parsed + merged metadata for one project dir, defaults applied.
    Raises on unparseable TOML; call validate() separately for schema issues."""
    projdir = Path(projdir)
    name = projdir.name
    toml_path = projdir / "project.toml"
    raw = tomllib.loads(toml_path.read_text(encoding="utf-8")) if toml_path.is_file() else {}
    proj = raw.get("project", {}) if isinstance(raw.get("project", {}), dict) else {}
    parts = raw.get("parts", []) if isinstance(raw.get("parts", []), list) else []
    checks = raw.get("checks", []) if isinstance(raw.get("checks", []), list) else []
    sweeps = raw.get("sweeps", []) if isinstance(raw.get("sweeps", []), list) else []
    return {
        "name": name,
        "has_toml": toml_path.is_file(),
        "title": proj.get("title") or name,
        "description": proj.get("description") or readme_first_paragraph(projdir),
        "status": proj.get("status", "wip"),
        "printed": bool(proj.get("printed", False)),
        "tags": proj.get("tags", []),
        "parts": [
            _normalize_part(p)
            for p in parts
            if isinstance(p, dict) and isinstance(p.get("name"), str)
        ],
        "checks": [dict(c) for c in checks if isinstance(c, dict)],
        "sweeps": [dict(s) for s in sweeps if isinstance(s, dict)],
        "print": raw.get("print", {}),
        "bom": raw.get("bom", []),
        "links": raw.get("links", []),
        "_raw": raw,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description="Load/validate projects/<name>/project.toml.")
    p.add_argument("projdir", help="path to the project directory")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--json", action="store_true", help="emit merged metadata as JSON")
    g.add_argument("--parts", action="store_true", help="emit 'name<TAB>mode<TAB>define...' per part")
    g.add_argument("--checks", action="store_true", help="emit [[checks]] JSON list")
    g.add_argument("--sweeps", action="store_true", help="emit [[sweeps]] JSON list")
    g.add_argument("--check", action="store_true", help="validate the file")
    args = p.parse_args(argv)

    projdir = Path(args.projdir)
    if not projdir.is_dir():
        print(f"error: not a directory: {projdir}", file=sys.stderr)
        return 1
    try:
        meta = load(projdir)
    except (tomllib.TOMLDecodeError, OSError) as e:
        print(f"error: {projdir / 'project.toml'}: {e}", file=sys.stderr)
        return 1

    if args.check:
        if not meta["has_toml"]:
            print(f"{meta['name']}: no project.toml (fine — defaults apply)")
            return 0
        errors, warnings = validate(meta["_raw"])
        for w in warnings:
            print(f"warning: {w}", file=sys.stderr)
        for e in errors:
            print(f"error: {e}", file=sys.stderr)
        if errors:
            return 1
        print(f"{meta['name']}: project.toml ok"
              + (f" ({len(warnings)} warning(s))" if warnings else ""))
        return 0

    if args.parts:
        for part in meta["parts"]:
            mode = "render" if part["render_only"] else "build"
            print("\t".join([part["name"], mode, *part["defines"]]))
        return 0
    if args.checks:
        print(json.dumps(meta["checks"]))
        return 0
    if args.sweeps:
        print(json.dumps(meta["sweeps"]))
        return 0

    meta.pop("_raw")
    json.dump(meta, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
