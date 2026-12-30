<img src="site/public/favicon.svg" width="96" height="96" alt="CADastrophe logo: a little boat going down by the stern">

# CADastrophe

Various 3d models and experiments in OpenSCAD, built with BOSL2, shared FDM
helpers, and Nix reproducibility.

**Browse the gallery:** <https://nickolaj-jepsen.github.io/CADastrophe/> — every
project with interactive 3D preview, multi-view renders, print settings, BOM,
and download links.

**Download printables:** STL + 3MF for every project are attached to the
[`latest` release](https://github.com/nickolaj-jepsen/CADastrophe/releases/tag/latest),
rebuilt automatically on every push to `main`. Stable URLs:
`https://github.com/nickolaj-jepsen/CADastrophe/releases/download/latest/<file>`.

## Quick start

```sh
nix develop                  # or: direnv allow (auto-loads the shell)
scad list                    # see projects
scad new my-part             # scaffold projects/my-part/ (.scad + README + project.toml)
scad inspect my-part --all   # single-build geometry report + echoes/warnings + renders
scad check --all             # run project.toml checks, parts, and sweeps
scad docs cuboid             # offline version-exact BOSL2 + cadastrophe docs
scad sweep my-part --sweep w=20,30,40 --expect-z0
scad diff my-part HEAD       # numeric + boolean vol + visual delta against a git ref
scad slice my-part           # slice with Bambu Studio, check the first layer, save a project to print
scad clean my-part           # remove generated files inside projects/my-part/output/
scad site --serve            # build the gallery site locally and preview on :8000
```

Reproducible exports straight from source:

```sh
nix build .#ebrake-bracket   # -> result/ebrake-bracket.stl + .3mf
nix build                    # the whole gallery (all STL + 3MF)
nix flake check              # geometry gate, checks, sweeps, tests, index check
```

## Project metadata

Each project may carry a `projects/<name>/project.toml` (all keys optional):
title, description, status (`wip`/`released`), `printed`, tags, print settings
(including `max_bed`), a bill of materials, related links, `[[parts]]` entries
that add per-part `<name>-<part>.stl/.3mf` artifacts (or `render_only = true`
gallery views), `[[checks]]` (including `expect_empty = true` collision checks),
and `[[sweeps]]`. `scad validate <name|--all>` checks the schema;
`scad check --all` executes all checks and sweeps.

## Print records

[`printers/bambu-a1.md`](printers/bambu-a1.md) holds what is true of the printer:
places to avoid on the bed, starting settings and precautions. A project's
`PRINTS.md` lists its real prints, failed ones too. A new printer gets its own page.

`scad slice` reads the printer's presets and places to avoid from the `.toml` file
next to that page, and a part's brim, position and other settings from `[print]` or
the part's own `print` in `project.toml`. It uses the Bambu Studio you have installed.

## Shared library

Reusable FDM helpers and hardware constants live in
[`lib/cadastrophe/`](lib/cadastrophe/) (`fdm.scad`, `hardware.scad`, and
`ghosts.scad` with stand-in hardware for assembly views) and are mounted on
`OPENSCADPATH` automatically.

## Automation

- **CI** (`.github/workflows/ci.yml`): PRs run `nix flake check` and
  `scad validate --all`.
- **Publish** (`.github/workflows/publish.yml`): pushes to `main` rebuild all
  artifacts, replace the rolling `latest` release, and deploy the gallery site
  to GitHub Pages.

## Projects

<!-- projects:start -->
- **[bag-comb](projects/bag-comb/)** — A snap-slot strip that zip-ties to a perforated steel panel and holds six 50–80 l bags.
- **[ebrake-bracket](projects/ebrake-bracket/)** — An L-bracket that mounts a USB hall-effect handbrake to a GT Omega PRIME Lite 8040 side rail.
- **[magnet-puck](projects/magnet-puck/)** — A puck with two slide-in ring magnets that hooks into a perforated steel panel and pinches one 50–80 l bag to it.
- **[stream-deck-mount](projects/stream-deck-mount/)** — Holds a Stream Deck Mk1 upright beside the wheel of a GT Omega PRIME Lite, reaching 16 cm forward from the upright.
- **[uniflag](projects/uniflag/)** — Mounts a Pimoroni Cosmic Unicorn running uniflag on a GT Omega PRIME Lite upright, angled 25°.
- **[uniflag-wing](projects/uniflag-wing/)** — Holds a Pimoroni Cosmic Unicorn on an 8040 upright, angled 25°, with open buttons and the USB cable hidden behind.
- **[x52-docks](projects/x52-docks/)** — Swaps a Saitek X52 joystick with the handbrake on a GT Omega PRIME Lite: both drop into one dock, and the throttle has its own stand.
<!-- projects:end -->

The [gallery site](https://nickolaj-jepsen.github.io/CADastrophe/) is the
canonical, always-current list.

## License

The code, including `lib/` and the site, is licensed under
[GPL-3.0-or-later](LICENSE). Everything in `projects/`, and the STL and 3MF
files built from it, is dedicated to the public domain under
[CC0 1.0](projects/LICENSE).

## Agentic development

Repository rules live in [`AGENTS.md`](AGENTS.md) (`CLAUDE.md` symlinks to it),
with skills at [`.claude/skills/openscad/`](.claude/skills/openscad/SKILL.md)
and [`.claude/skills/cad-audit/`](.claude/skills/cad-audit/SKILL.md) (mirrored
under `.agents/skills/`).
