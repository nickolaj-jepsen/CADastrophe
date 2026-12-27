# CADastrophe

A monorepo of parametric OpenSCAD projects. Each part lives at
`projects/<name>/<name>.scad` (load-bearing — the flake auto-discovers it and
`nix build .#<name>` exports its STL + 3MF).

## Working here
- **Enter the dev shell first:** `nix develop` (or direnv). It puts `scad`,
  `openscad`, Python+trimesh, ImageMagick, `f3d`, `ruff`, and `BOSL2` +
  `cadastrophe` on `OPENSCADPATH`. Invoke `openscad` inside the shell so
  libraries resolve.
- **Modelling playbook:** read `.claude/skills/openscad/SKILL.md` before creating,
  editing, or debugging models under `projects/`.
- **Pre-print audit:** read `.claude/skills/cad-audit/SKILL.md` before declaring
  a physical/functional part ready to print or reviewing a rev-2 rework.
- **Core loop:** `scad inspect <name> --all --heatmap --bed-map --json`
  (single Manifold build + geometry/printability checks + echoes/warnings + renders)
  → fix → `scad check <name>`.

## Tools (`scad help`)
- `scad new <name>` — scaffold from BOSL2 + `lib/cadastrophe/` + `project.toml`.
- `scad inspect <name>` — single-build geometry + echoes/warnings + visuals (`--json`).
- `scad render <name>` — PNG/SVG views (`--all`, `--all6`, `--views`, `--section x|y|z[=off]`, `--section-2d`, `--cutaway`, `--heatmap`, `--bed-map`, `--focus`).
- `scad verify <name>` — strict Manifold/printability gate (`--expect-empty`, `--expect-z0`, `--expect-bodies`, `--max-bed`, `--json`, `--all-parts`).
- `scad check [<name>|--all]` — validate `project.toml`, `[[parts]]`, `[[checks]]`, and `[[sweeps]]`.
- `scad sweep <name> --sweep var=v1,v2,...` — test parameter extremes in one run.
- `scad diff <name> [ref]` — numeric delta + `BEFORE | AFTER | DIFF` image.
- `scad docs <query>` — offline, version-exact `BOSL2` and `cadastrophe` docs.
- `scad build <name|--all>` — export STL + lazy-union 3MF (plus `<name>-<part>.*` for non-`render_only` `[[parts]]`).
- `scad validate <name|--all>` — check `project.toml` against the schema.
- `scad index [--write|--check]` — sync or verify project list in `README.md`.
- `scad site [--serve] [--skip-render] [--force] [--artifacts DIR] [--jobs N]` — run the parallel Python asset/render pipeline (`scripts/site_assets.py`, cached + optional `--artifacts` reuse for CI) and build the Astro gallery site in `site/` into `_site/` (with locally bundled on-demand `three.js` and Shiki-highlighted `.scad` source).
- `scad slice <name> [--part P]` — slice with your installed Bambu Studio and the settings in `project.toml` and `printers/<printer>.toml`, check the first layer and its brim against the bed, and save a Studio project to `output/`.

## Conventions
- **Millimetres**, always. Resolution via `$fa = 2; $fs = 0.5;`.
- Reuse `lib/cadastrophe/fdm.scad` (`foot_relief`, `teardrop_hole`, `bed_bore_countersink`, `bed_clip`) and `hardware.scad` (`M*_CLEAR`, `PROFILE_8040_*`, `BED_BAMBU_A1`).
- Keep surfaces clean — functional geometry only (skip cosmetic text/debossing).
- `output/` is gitignored. Commit only source and `project.toml` — no preview images are committed (the gallery site renders all imagery from source).
- **Metadata lives in `projects/<name>/project.toml`** (all keys optional): `title`, `description`, `status`, `printed`, `tags`, `print` (incl. `max_bed`), `bom`, `links`, `[[parts]]`, `[[checks]]`, and `[[sweeps]]`. Run `scad validate <name>` after editing.
- **`printed` honesty rule:** `printed` is orthogonal to `status` — set `printed = true` ONLY after a real test print of the committed geometry (absent/`false` shows "not yet printed").
- **Print records:** `printers/<printer>.md` holds what is true of a printer, `projects/<name>/PRINTS.md` what happened in each print. Read both before giving print advice. Add an entry for every print the user reports, also a failed one, and keep causes as guesses until a print that changed only that one thing has shown them.
- **Assembled views:** a `[[parts]]` entry with `render_only = true` is for the gallery only: pictures plus a coloured 3MF for the 3D viewer (built by `scad site`, keeps `color()`), never a download. `scad check` only makes sure it compiles without warnings.
- `nix flake check` is the CI gate; `git add` a new project before `nix build` or `nix flake check`.
- **Publishing is automatic:** pushes to `main` rebuild all STL/3MF into the rolling `latest` GitHub release and deploy the gallery site (GitHub Pages) via `.github/workflows/publish.yml`.
