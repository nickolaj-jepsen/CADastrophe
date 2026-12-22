# shellcheck shell=bash
# scad — OpenSCAD project tool for the CADastrophe repo.
#
# This file is the body of a flake `writeShellApplication`. The wrapper provides
# `set -euo pipefail`, a PATH containing openscad/python3/magick/montage/coreutils/
# f3d/xvfb-run/git/gawk, and exports OPENSCADPATH (BOSL2 + cadastrophe libs),
# SCAD_LIB (this scripts directory), and F3D_EGL_VENDOR (Mesa software EGL).
# Run `scad help` for usage.

set -euo pipefail

SCAD_LIB="${SCAD_LIB:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
REPORT_PY="$SCAD_LIB/geometry_report.py"
META_PY="$SCAD_LIB/project_meta.py"
DOCS_PY="$SCAD_LIB/bosl2_docs.py"
DIAG_PY="$SCAD_LIB/mesh_diag.py"
FONT="DejaVu-Sans"
IMGSIZE="${SCAD_IMGSIZE:-900,900}"
SS_IMGSIZE="${SCAD_SS_IMGSIZE:-2700,2700}"   # 3× supersample source for the OpenSCAD assembly hero
COLORSCHEME="${SCAD_COLORSCHEME:-Tomorrow}"

die() { echo "scad: $*" >&2; exit 1; }

validate_name() {
  case "$1" in
    "" | -* | *[!a-z0-9-]*) die "invalid project name '$1' (lowercase letters, digits, hyphens only)" ;;
  esac
}

validate_tag() {
  case "$1" in
    "" | -* | *[!a-z0-9-]*) die "invalid --tag '$1' (lowercase letters, digits, hyphens only)" ;;
  esac
}

# One temp dir per invocation, removed on ANY exit. Always call init_tmp directly
# (never inside $(...)) so cleanup_tmp sees SCAD_TMP.
SCAD_TMP=""
cleanup_tmp() {
  if [ -n "${SCAD_TMP:-}" ]; then
    rm -rf "$SCAD_TMP"
  fi
  return 0
}
trap cleanup_tmp EXIT
init_tmp() {
  if [ -z "$SCAD_TMP" ]; then
    SCAD_TMP="$(mktemp -d)"
  fi
}

make_subdir() {
  init_tmp
  mktemp -d "$SCAD_TMP/sub.XXXXXX"
}

view_rot() {
  case "$1" in
    iso)    echo "55,0,25" ;;
    front)  echo "90,0,0" ;;
    back)   echo "90,0,180" ;;
    right)  echo "90,0,90" ;;
    left)   echo "90,0,270" ;;
    top)    echo "0,0,0" ;;
    bottom) echo "180,0,0" ;;
    *)      return 1 ;;
  esac
}

# Repo root: nearest ancestor holding both flake.nix and projects/ (else $PWD).
find_root() {
  local d="$PWD"
  while [ "$d" != "/" ]; do
    if [ -e "$d/flake.nix" ] && [ -d "$d/projects" ]; then
      printf '%s\n' "$d"
      return 0
    fi
    d="$(dirname "$d")"
  done
  printf '%s\n' "$PWD"
}

ROOT="$(find_root)"

# Expose local lib/ on OPENSCADPATH so `include <cadastrophe/...>` works even
# before rebuilding the flake dev shell.
if [ -d "$ROOT/lib" ]; then
  if [ -n "${OPENSCADPATH:-}" ]; then
    case ":$OPENSCADPATH:" in
      *":$ROOT/lib:"*) ;;
      *) export OPENSCADPATH="$ROOT/lib:$OPENSCADPATH" ;;
    esac
  else
    export OPENSCADPATH="$ROOT/lib"
  fi
fi

project_scad() {
  validate_name "$1"
  local f="$ROOT/projects/$1/$1.scad"
  [ -f "$f" ] || die "no such project '$1' (expected $f)"
  printf '%s\n' "$f"
}

project_outdir() {
  validate_name "$1"
  local d="$ROOT/projects/$1/output"
  mkdir -p "$d"
  printf '%s\n' "$d"
}

# Emit each [[parts]] entry from project.toml as "name<TAB>mode<TAB>define...",
# where mode is "build" (export STL/3MF + render) or "render" (render-only).
project_parts() {
  python3 "$META_PY" "$ROOT/projects/$1" --parts
}

SCAD_DEFINES=()
SCAD_TAG=""
SCAD_ALLOW_WARNINGS=0
SCAD_CAMERA=""
SCAD_FOCUS=""
SCAD_FROM_SCAD=0

openscad_common_flags() {
  local -n _out_arr="$1"
  _out_arr=(--backend=Manifold --enable=predictible-output)
  if [ "$SCAD_ALLOW_WARNINGS" != 1 ]; then
    _out_arr+=(--hardwarnings)
  fi
}

has_color_calls() {
  grep -qE '\bcolor[[:space:]]*\(' "$1"
}

# Headless binary-STL export (Manifold). Needs no GL/display.
# Args: scad out [summary_json] [stderr_log]
build_stl() {
  local scad="$1" out="$2" summary="${3:-}" errlog="${4:-}"
  local flags=() d
  openscad_common_flags flags
  flags+=(--export-format=binstl)
  for d in "${SCAD_DEFINES[@]}"; do flags+=(-D "$d"); done
  if [ -n "$summary" ]; then
    flags+=(--summary=all --summary-file="$summary")
  fi
  if [ -n "$errlog" ]; then
    env -u DISPLAY -u WAYLAND_DISPLAY QT_QPA_PLATFORM=offscreen \
      openscad "${flags[@]}" -o "$out" "$scad" 2>"$errlog"
  else
    env -u DISPLAY -u WAYLAND_DISPLAY QT_QPA_PLATFORM=offscreen \
      openscad "${flags[@]}" -o "$out" "$scad"
  fi
}

# Headless 3MF export with lazy-union so slicers can split multi-body objects.
build_3mf() {
  local scad="$1" out="$2"
  local flags=() d
  openscad_common_flags flags
  flags+=(--enable=lazy-union)
  for d in "${SCAD_DEFINES[@]}"; do flags+=(-D "$d"); done
  env -u DISPLAY -u WAYLAND_DISPLAY QT_QPA_PLATFORM=offscreen \
    openscad "${flags[@]}" -o "$out" "$scad"
}

# Prepare a render source file. When the source has no color() calls and an STL
# already exists, wrap import(stl) so Manifold CSG runs only once per command.
prepare_render_src() {
  local scad="$1" stl="${2:-}"
  if [ "$SCAD_FROM_SCAD" != 1 ] && [ -n "$stl" ] && [ -f "$stl" ] && ! has_color_calls "$scad"; then
    local sub wrap
    sub="$(make_subdir)"
    wrap="$sub/import.scad"
    printf 'import("%s");\n' "$stl" > "$wrap"
    printf '%s\n' "$wrap"
  else
    printf '%s\n' "$scad"
  fi
}

# Headless PNG render of one view. rot = "rx,ry,rz".
render_png() {
  local scad="$1" out="$2" rot="$3"
  shift 3
  local defs=() cam_args=() d
  if [ "${SCAD_RENDER_IS_WRAPPER:-0}" != 1 ]; then
    for d in "${SCAD_DEFINES[@]}"; do defs+=(-D "$d"); done
  fi
  if [ -n "$SCAD_CAMERA" ]; then
    cam_args=(--camera="$SCAD_CAMERA")
  elif [ -n "$SCAD_FOCUS" ]; then
    local fx fy fz fdist
    IFS=',' read -r fx fy fz fdist <<<"$SCAD_FOCUS"
    cam_args=(--camera="$fx,$fy,$fz,$rot,$fdist")
  else
    cam_args=(--camera="0,0,0,$rot,0" --viewall --autocenter)
  fi
  env -u DISPLAY -u WAYLAND_DISPLAY QT_QPA_PLATFORM=offscreen \
    openscad --backend=Manifold --render \
      "${cam_args[@]}" \
      --projection=ortho --view=axes,scales \
      --colorscheme="$COLORSCHEME" --imgsize="$IMGSIZE" \
      "${defs[@]}" "$@" -o "$out" "$scad"
}

bbox_line() { python3 "$REPORT_PY" "$1" --bbox; }

overlay_bbox_text() {
  local png="$1" text="$2"
  magick "$png" -font "$FONT" -pointsize 20 -fill white \
    -undercolor '#000000aa' -gravity SouthWest \
    -annotate +10+10 "$text" "$png"
}

overlay_bbox() {
  overlay_bbox_text "$1" "bbox  $2 mm"
}

# Headless, GPU-free STL->PNG via f3d (PBR + SSAO). Primary backend is EGL on
# Mesa's llvmpipe (no display, no Xvfb); fallback is GLX inside a virtual X
# server. __EGL_VENDOR_LIBRARY_FILENAMES (F3D_EGL_VENDOR, exported by the flake)
# is the load-bearing var that makes a GPU-less CI runner pick llvmpipe.
f3d_headless() {  # model out [extra f3d args...]
  local model="$1" out="$2"; shift 2
  local opts=(
    "$model" --output "$out" --resolution "$IMGSIZE" --up=+Z
    --ambient-occlusion --tone-mapping --anti-aliasing=ssaa
    --grid --grid-unit=10 --grid-color="#d5d9de" --background-color="#eef0f2"
    "$@"
  )
  if env __EGL_VENDOR_LIBRARY_FILENAMES="${F3D_EGL_VENDOR:-}" \
         LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe \
         f3d --rendering-backend=egl "${opts[@]}" >/dev/null 2>&1; then
    return 0
  fi
  echo "scad: f3d EGL render failed, retrying under Xvfb+GLX" >&2
  env LIBGL_ALWAYS_SOFTWARE=1 __GLX_VENDOR_LIBRARY_NAME=mesa \
    xvfb-run -a -s "-screen 0 1024x1024x24" \
      f3d --rendering-backend=glx "${opts[@]}"
}

# One gallery view from an STL. iso is the perspective hero angle; the
# orthographic faces (front/top/right) match the OpenSCAD view_rot conventions.
f3d_png() {  # stl out view
  local stl="$1" out="$2" view="$3"
  case "$view" in
    iso)   f3d_headless "$stl" "$out" --camera-direction=-1,1,-0.7 ;;
    front) f3d_headless "$stl" "$out" --camera-orthographic --camera-direction=0,1,0 ;;
    top)   f3d_headless "$stl" "$out" --camera-orthographic --camera-direction=0,0,-1 ;;
    right) f3d_headless "$stl" "$out" --camera-orthographic --camera-direction=-1,0,0 ;;
    *)     die "f3d_png: unknown view '$view'" ;;
  esac
}

# Supersampled OpenSCAD render for render-only views that have no STL (the
# assembly hero): render at SS_IMGSIZE and downscale to IMGSIZE for clean edges.
# iso is perspective to match the f3d hero; no axis/scale overlay — a context shot.
render_png_ss() {  # scad out view
  local scad="$1" out="$2" view="$3" rot proj=ortho ss
  rot="$(view_rot "$view")" || die "render_png_ss: unknown view '$view'"
  [ "$view" = iso ] && proj=perspective
  ss="${out%.png}.ss.png"
  local defs=() d
  for d in "${SCAD_DEFINES[@]}"; do defs+=(-D "$d"); done
  env -u DISPLAY -u WAYLAND_DISPLAY QT_QPA_PLATFORM=offscreen \
    openscad --backend=Manifold --render \
      --camera="0,0,0,$rot,0" --viewall --autocenter \
      --projection="$proj" --colorscheme="$COLORSCHEME" --imgsize="$SS_IMGSIZE" \
      "${defs[@]}" -o "$ss" "$scad"
  magick "$ss" -filter Lanczos -resize "${IMGSIZE/,/x}" "$out"
  rm -f "$ss"
}

parse_section_spec() {
  local spec="$1" axis offset=""
  axis="${spec%%=*}"
  if [[ "$spec" == *=* ]]; then
    offset="${spec#*=}"
    [[ "$offset" =~ ^-?[0-9]+(\.[0-9]+)?$ ]] || die "invalid section offset '$offset' in '$spec'"
  fi
  case "$axis" in
    x|y|z) ;;
    *) die "section axis must be x, y, or z (optional =offset), got '$spec'" ;;
  esac
  printf '%s %s\n' "$axis" "$offset"
}

render_cut() {
  local base="$1" outdir="$2" stl="$3" bbox="$4" section_spec="$5" cutaway="$6"
  local centre cx cy cz ext_max big sub cutscad out
  centre="$(python3 "$REPORT_PY" "$stl" --center)"
  read -r cx cy cz <<<"$centre"
  ext_max="$(python3 "$REPORT_PY" "$stl" --extents-max)"
  big="$(python3 -c 'import sys; print(f"{4.0 * float(sys.argv[1]) + 100.0:.2f}")' "$ext_max")"
  sub="$(make_subdir)"
  cutscad="$sub/cut.scad"

  if [ "$cutaway" = 1 ]; then
    out="$outdir/${base}_cutaway.png"
    {
      printf 'big = %s; cx = %s; cy = %s; cz = %s;\n' "$big" "$cx" "$cy" "$cz"
      printf 'difference() {\n  import("%s");\n' "$stl"
      printf '  translate([cx, cy, cz]) cube(big);\n}\n'
    } > "$cutscad"
  else
    local axis offset off
    read -r axis offset <<<"$(parse_section_spec "$section_spec")"
    if [ -n "$offset" ]; then
      case "$axis" in
        x) cx="$offset" ;;
        y) cy="$offset" ;;
        z) cz="$offset" ;;
      esac
    fi
    out="$outdir/${base}_section_${axis}.png"
    case "$axis" in
      x) off="[cx - big, cy - big/2, cz - big/2]" ;;
      y) off="[cx - big/2, cy - big, cz - big/2]" ;;
      z) off="[cx - big/2, cy - big/2, cz - big]" ;;
    esac
    {
      printf 'big = %s; cx = %s; cy = %s; cz = %s;\n' "$big" "$cx" "$cy" "$cz"
      printf 'intersection() {\n  import("%s");\n' "$stl"
      printf '  translate(%s) cube(big);\n}\n' "$off"
    } > "$cutscad"
  fi
  SCAD_RENDER_IS_WRAPPER=1 render_png "$cutscad" "$out" "$(view_rot iso)"
  SCAD_RENDER_IS_WRAPPER=0
  overlay_bbox "$out" "$bbox"
  echo "$out"
}

render_section_2d() {
  local base="$1" outdir="$2" stl="$3" bbox="$4" section_spec="$5"
  local axis offset centre cx cy cz cut_pos sub secscad svg png
  read -r axis offset <<<"$(parse_section_spec "$section_spec")"
  centre="$(python3 "$REPORT_PY" "$stl" --center)"
  read -r cx cy cz <<<"$centre"
  if [ -n "$offset" ]; then
    cut_pos="$offset"
  else
    case "$axis" in
      x) cut_pos="$cx" ;;
      y) cut_pos="$cy" ;;
      z) cut_pos="$cz" ;;
    esac
  fi

  sub="$(make_subdir)"
  secscad="$sub/sec2d.scad"
  svg="$outdir/${base}_section2d_${axis}.svg"
  png="$outdir/${base}_section2d_${axis}.png"

  case "$axis" in
    z)
      printf 'projection(cut = true) translate([0, 0, -(%s)]) import("%s");\n' "$cut_pos" "$stl" > "$secscad"
      ;;
    x)
      printf 'projection(cut = true) rotate([0, -90, 0]) translate([-(%s), 0, 0]) import("%s");\n' "$cut_pos" "$stl" > "$secscad"
      ;;
    y)
      printf 'projection(cut = true) rotate([90, 0, 0]) translate([0, -(%s), 0]) import("%s");\n' "$cut_pos" "$stl" > "$secscad"
      ;;
  esac

  env -u DISPLAY -u WAYLAND_DISPLAY QT_QPA_PLATFORM=offscreen \
    openscad --backend=Manifold -o "$svg" "$secscad"

  local w h
  IFS=',' read -r w h <<<"$IMGSIZE"
  magick -density 150 -background white "$svg" -gravity center -resize "${w}x${h}" -extent "${w}x${h}" \
    -fill '#1d6fa5' -stroke '#0f3c5c' "$png" 2>/dev/null || \
    magick -background white "$svg" -gravity center -extent "${w}x${h}" "$png"
  overlay_bbox_text "$png" "section2d ${axis}=${cut_pos} mm  |  bbox  ${bbox} mm"
  echo "$png"
}

render_montage() {
  local base="$1" outdir="$2" scad="$3" stl="$4" bbox="$5" views_csv="$6" out_name="$7" tile="$8"
  local sub rsrc is_wrap=0
  sub="$(make_subdir)"
  rsrc="$(prepare_render_src "$scad" "$stl")"
  if [ "$rsrc" != "$scad" ]; then is_wrap=1; fi

  local -a views=()
  IFS=',' read -r -a views <<<"$views_csv"
  local -a pids=()
  local v rot
  for v in "${views[@]}"; do
    rot="$(view_rot "$v")" || die "render: unknown view '$v' (iso|front|top|right|left|back|bottom)"
    (
      SCAD_RENDER_IS_WRAPPER="$is_wrap" render_png "$rsrc" "$sub/$v.png" "$rot"
    ) &
    pids+=("$!")
  done

  local pid rc=0
  for pid in "${pids[@]}"; do
    if ! wait "$pid"; then rc=1; fi
  done
  [ "$rc" = 0 ] || die "render: one or more views failed"

  local -a montage_args=(
    -font "$FONT" -pointsize 16 -background white
    -tile "$tile" -geometry +6+6 -border 1 -bordercolor '#888888'
  )
  local label
  for v in "${views[@]}"; do
    label="${v^^}"
    montage_args+=(-label "$label" "$sub/$v.png")
  done
  local grid="$outdir/${base}_${out_name}.png"
  montage "${montage_args[@]}" "$grid"
  overlay_bbox "$grid" "$bbox"
  echo "$grid"
}

cmd_new() {
  local name="${1:-}"
  [ -n "$name" ] || die "usage: scad new <name>"
  validate_name "$name"
  local dir="$ROOT/projects/$name"
  [ -e "$dir" ] && die "project '$name' already exists at $dir"
  local modname="${name//-/_}"
  mkdir -p "$dir/output"
  {
    cat <<'SCAD_HEAD'
include <BOSL2/std.scad>
include <cadastrophe/fdm.scad>
include <cadastrophe/hardware.scad>
$fa = 2; $fs = 0.5;   // curve resolution: Manifold makes fine curves cheap

// --- parameters (mm) ---
size   = 30;
wall   = 2;
fillet = 3;

assert_fits_bed([size, size, size]);

SCAD_HEAD
    printf 'module %s() {\n' "$modname"
    cat <<'SCAD_BODY'
    // A hollow rounded box sitting on z=0 — replace with your part.
    diff()
        cuboid([size, size, size], rounding = fillet, edges = "Z", anchor = BOTTOM) {
            position(TOP) up(CADA_EPS) tag("remove")
                cuboid([size - 2 * wall, size - 2 * wall, size - wall], anchor = TOP);
            tag("remove") foot_relief() rect([size, size], rounding = fillet);
        }
}

SCAD_BODY
    printf '%s();\n' "$modname"
  } > "$dir/$name.scad"
  {
    printf '# %s\n\n' "$name"
    printf 'One-line description of the part and what it is for.\n\n'
    printf '**Key params:** size=30, wall=2, fillet=3 (mm)\n\n'
    printf '**Print:** orientation / 0.2 mm layers / supports?\n'
  } > "$dir/README.md"
  {
    printf '# Metadata for the gallery site and release pipeline. All keys are\n'
    # shellcheck disable=SC2016  # backticks are literal markdown in the emitted file
    printf '# optional — delete what does not apply. `scad validate %s` checks it.\n\n' "$name"
    printf '[project]\ntitle = "%s"\ndescription = ""\nstatus = "wip"              # wip | released\nprinted = false             # set true ONLY after a real test print\ntags = []\n\n' "$name"
    cat <<'TOML_TAIL'
[print]
layer_height_mm = 0.2
supports = false
max_bed = [256, 256, 256]

[[checks]]
name = "default"
expect_bodies = 1
expect_z0 = true

# Multi-part projects: one [[parts]] block per body. Each adds
# <name>-<part>.stl/.3mf artifacts next to the full <name>.stl.
# [[parts]]
# name = "bracket"
# defines = ['part="bracket"']
# expect_bodies = 1
# expect_z0 = true

# render_only = true marks a view, not a printable body: the gallery renders
# its PNGs (e.g. an assembled view) but builds no STL/3MF and skips the gate.
# [[parts]]
# name = "assembly"
# defines = ['part="assembly"']
# render_only = true

# [[bom]]
# name = "M4x10 socket head"
# qty = 4
# spec = ""
# link = ""

# [[links]]
# label = ""
# url = ""
TOML_TAIL
  } > "$dir/project.toml"
  echo "Created projects/$name/"
  echo "Next: edit projects/$name/$name.scad and project.toml, then run: scad inspect $name --heatmap --bed-map"
}

cmd_render() {
  local name="" view="iso" views_csv="" do_all=0 do_all6=0
  local section="" section2d="" cutaway=0 heatmap=0 bed_map=0 overhang_deg="45"
  while [ $# -gt 0 ]; do
    case "$1" in
      --all)          do_all=1; shift ;;
      --all6)         do_all6=1; shift ;;
      --cutaway)      cutaway=1; shift ;;
      --heatmap)      heatmap=1; shift ;;
      --bed-map)      bed_map=1; shift ;;
      --from-scad)    SCAD_FROM_SCAD=1; shift ;;
      --allow-warnings) SCAD_ALLOW_WARNINGS=1; shift ;;
      --view)         [ $# -ge 2 ] || die "render: --view needs a value"; view="$2"; shift 2 ;;
      --view=*)       view="${1#*=}"; shift ;;
      --views)        [ $# -ge 2 ] || die "render: --views needs a comma list"; views_csv="$2"; shift 2 ;;
      --views=*)      views_csv="${1#*=}"; shift ;;
      --section)      [ $# -ge 2 ] || die "render: --section needs x|y|z[=offset]"; section="$2"; shift 2 ;;
      --section=*)    section="${1#*=}"; shift ;;
      --section-2d)   [ $# -ge 2 ] || die "render: --section-2d needs x|y|z[=offset]"; section2d="$2"; shift 2 ;;
      --section-2d=*) section2d="${1#*=}"; shift ;;
      --overhang-deg) [ $# -ge 2 ] || die "render: --overhang-deg needs degrees"; overhang_deg="$2"; shift 2 ;;
      --overhang-deg=*) overhang_deg="${1#*=}"; shift ;;
      --size)         [ $# -ge 2 ] || die "render: --size needs WxH"; IMGSIZE="$2"; shift 2 ;;
      --size=*)       IMGSIZE="${1#*=}"; shift ;;
      --camera)       [ $# -ge 2 ] || die "render: --camera needs a spec"; SCAD_CAMERA="$2"; shift 2 ;;
      --camera=*)     SCAD_CAMERA="${1#*=}"; shift ;;
      --focus)        [ $# -ge 2 ] || die "render: --focus needs x,y,z,dist"; SCAD_FOCUS="$2"; shift 2 ;;
      --focus=*)      SCAD_FOCUS="${1#*=}"; shift ;;
      -D)             [ $# -ge 2 ] || die "render: -D needs name=value"; SCAD_DEFINES+=("$2"); shift 2 ;;
      -D*)            SCAD_DEFINES+=("${1#-D}"); shift ;;
      --tag)          [ $# -ge 2 ] || die "render: --tag needs a value"; SCAD_TAG="$2"; shift 2 ;;
      --tag=*)        SCAD_TAG="${1#*=}"; shift ;;
      -*)             die "render: unknown option '$1'" ;;
      *)              [ -z "$name" ] || die "render: unexpected extra argument '$1'"; name="$1"; shift ;;
    esac
  done
  [ -n "$name" ] || die "usage: scad render <name> [options] (see scad help)"
  [ -z "$SCAD_TAG" ] || validate_tag "$SCAD_TAG"

  if [ "$cutaway" = 1 ] && { [ -n "$section" ] || [ -n "$section2d" ]; }; then
    die "render: --cutaway cannot be combined with --section or --section-2d"
  fi
  if [ -n "$section" ] && [ -n "$section2d" ]; then
    die "render: --section cannot be combined with --section-2d"
  fi

  IMGSIZE="${IMGSIZE//[xX]/,}"
  [[ "$IMGSIZE" =~ ^[0-9]+,[0-9]+$ ]] || die "render: --size must be WxH, e.g. 900x900"

  if [ -n "$section" ]; then parse_section_spec "$section" >/dev/null; fi
  if [ -n "$section2d" ]; then parse_section_spec "$section2d" >/dev/null; fi
  if [ "$cutaway" = 0 ] && [ -z "$section" ] && [ -z "$section2d" ] && [ "$heatmap" = 0 ] && [ "$bed_map" = 0 ] && [ "$do_all" = 0 ] && [ "$do_all6" = 0 ] && [ -z "$views_csv" ]; then
    view_rot "$view" >/dev/null || die "render: unknown view '$view' (iso|front|top|right|left|back|bottom)"
  fi

  local scad outdir base stl bbox
  scad="$(project_scad "$name")"
  outdir="$(project_outdir "$name")"
  base="${name}${SCAD_TAG:+_$SCAD_TAG}"
  stl="$outdir/$base.stl"
  build_stl "$scad" "$stl"
  bbox="$(bbox_line "$stl")"

  local emitted=0
  if [ "$heatmap" = 1 ]; then
    local hm="$outdir/${base}_heatmap.png"
    python3 "$DIAG_PY" "$stl" --heatmap "$hm" --overhang-deg "$overhang_deg" --size 700x700
    echo "$hm"
    emitted=1
  fi
  if [ "$bed_map" = 1 ]; then
    local bm="$outdir/${base}_bedmap.png"
    python3 "$DIAG_PY" "$stl" --bed-map "$bm" --size 700x700
    echo "$bm"
    emitted=1
  fi
  if [ -n "$section2d" ]; then
    render_section_2d "$base" "$outdir" "$stl" "$bbox" "$section2d"
    emitted=1
  fi
  if [ "$cutaway" = 1 ] || [ -n "$section" ]; then
    render_cut "$base" "$outdir" "$stl" "$bbox" "$section" "$cutaway"
    emitted=1
  fi
  if [ "$emitted" = 1 ] && [ "$do_all" = 0 ] && [ "$do_all6" = 0 ] && [ -z "$views_csv" ]; then
    return
  fi

  if [ "$do_all6" = 1 ]; then
    render_montage "$base" "$outdir" "$scad" "$stl" "$bbox" "iso,front,back,right,left,bottom" "views6" "3x2"
    return
  fi
  if [ "$do_all" = 1 ]; then
    render_montage "$base" "$outdir" "$scad" "$stl" "$bbox" "iso,front,top,right" "views" "2x2"
    return
  fi
  if [ -n "$views_csv" ]; then
    local count tile
    count="$(printf '%s' "$views_csv" | awk -F',' '{print NF}')"
    if [ "$count" -le 2 ]; then
      tile="${count}x1"
    elif [ "$count" -le 4 ]; then
      tile="2x2"
    else
      tile="3x2"
    fi
    render_montage "$base" "$outdir" "$scad" "$stl" "$bbox" "$views_csv" "views" "$tile"
    return
  fi

  local rot rsrc is_wrap=0 out
  rot="$(view_rot "$view")" || die "render: unknown view '$view'"
  rsrc="$(prepare_render_src "$scad" "$stl")"
  if [ "$rsrc" != "$scad" ]; then is_wrap=1; fi
  out="$outdir/${base}_${view}.png"
  SCAD_RENDER_IS_WRAPPER="$is_wrap" render_png "$rsrc" "$out" "$rot"
  SCAD_RENDER_IS_WRAPPER=0
  overlay_bbox "$out" "$bbox"
  echo "$out"
}

run_empty_check() {
  local scad="$1" stl="$2" emit_json="$3" errlog="$4"
  rm -f "$stl"
  local rc=0
  build_stl "$scad" "$stl" "" "$errlog" || rc=$?
  if [ ! -f "$stl" ] || [ ! -s "$stl" ]; then
    if grep -q "Current top level object is empty" "$errlog"; then
      if [ "$emit_json" = 1 ]; then
        python3 -c 'import json,sys; print(json.dumps({"ok": True, "empty": True, "scad": sys.argv[1], "failures": []}, indent=2))' "$scad"
      else
        echo "OK: empty geometry as expected ($scad)"
      fi
      return 0
    fi
    if [ "$emit_json" = 1 ]; then
      python3 -c 'import json,sys; err=open(sys.argv[2]).read().strip(); print(json.dumps({"ok": False, "empty": False, "scad": sys.argv[1], "error": err, "failures": [err or "openscad failed"]}, indent=2))' "$scad" "$errlog"
    else
      cat "$errlog" >&2
      echo "FAILED: expected empty object, but OpenSCAD failed (rc=$rc)" >&2
    fi
    return 1
  fi
  local rpt_json
  if [ "$emit_json" = 1 ]; then
    rpt_json="$(python3 "$REPORT_PY" "$stl" --json || true)"
    python3 -c 'import json,sys; d=json.loads(sys.argv[1]); d["ok"]=False; d["empty"]=False; d.setdefault("failures",[]).append("expected empty geometry, but mesh was produced"); print(json.dumps(d, indent=2))' "$rpt_json"
  else
    echo "FAILED: expected empty geometry, but mesh was produced (collision!):" >&2
    python3 "$REPORT_PY" "$stl" >&2 || true
  fi
  return 1
}

verify_single() {
  local name="$1" emit_json="$2" expect_empty="$3"
  shift 3
  local -a report_args=("$@")
  local scad outdir stl sub errlog
  scad="$(project_scad "$name")"
  outdir="$(project_outdir "$name")"
  stl="$outdir/${name}${SCAD_TAG:+_$SCAD_TAG}.stl"
  sub="$(make_subdir)"
  errlog="$sub/openscad.err"

  if [ "$expect_empty" = 1 ]; then
    run_empty_check "$scad" "$stl" "$emit_json" "$errlog"
    return $?
  fi

  local rc=0
  build_stl "$scad" "$stl" "" "$errlog" || rc=$?
  if [ "$rc" != 0 ]; then
    if [ "$emit_json" = 1 ]; then
      python3 -c 'import json,sys; err=open(sys.argv[2]).read().strip(); print(json.dumps({"ok": False, "path": sys.argv[1], "error": err, "failures": [err or "openscad failed"]}, indent=2))' "$scad" "$errlog"
    else
      cat "$errlog" >&2
    fi
    return 1
  fi

  if [ "$emit_json" != 1 ]; then
    grep -E '^(ECHO|WARNING|ERROR):' "$errlog" >&2 || true
  fi

  if [ "$emit_json" = 1 ]; then
    python3 "$REPORT_PY" "$stl" --json "${report_args[@]}"
  else
    python3 "$REPORT_PY" "$stl" "${report_args[@]}"
  fi
}

cmd_verify() {
  local name="" emit_json=0 expect_empty=0 strict=1 all_parts=0
  local -a report_args=()
  while [ $# -gt 0 ]; do
    case "$1" in
      -D)             [ $# -ge 2 ] || die "verify: -D needs name=value"; SCAD_DEFINES+=("$2"); shift 2 ;;
      -D*)            SCAD_DEFINES+=("${1#-D}"); shift ;;
      --tag)          [ $# -ge 2 ] || die "verify: --tag needs a value"; SCAD_TAG="$2"; shift 2 ;;
      --tag=*)        SCAD_TAG="${1#*=}"; shift ;;
      --json)         emit_json=1; shift ;;
      --expect-empty) expect_empty=1; shift ;;
      --all-parts)    all_parts=1; shift ;;
      --no-strict)    strict=0; shift ;;
      --strict)       strict=1; shift ;;
      --allow-warnings) SCAD_ALLOW_WARNINGS=1; shift ;;
      --expect-z0)    report_args+=(--expect-z0); shift ;;
      --expect-bodies) [ $# -ge 2 ] || die "verify: --expect-bodies needs N"; report_args+=(--expect-bodies "$2"); shift 2 ;;
      --expect-bodies=*) report_args+=(--expect-bodies "${1#*=}"); shift ;;
      --expect-euler) [ $# -ge 2 ] || die "verify: --expect-euler needs E"; report_args+=(--expect-euler "$2"); shift 2 ;;
      --expect-euler=*) report_args+=(--expect-euler "${1#*=}"); shift ;;
      --max-bed)      [ $# -ge 2 ] || die "verify: --max-bed needs WxDxH"; report_args+=(--max-bed "$2"); shift 2 ;;
      --max-bed=*)    report_args+=(--max-bed "${1#*=}"); shift ;;
      --overhang-deg) [ $# -ge 2 ] || die "verify: --overhang-deg needs DEG"; report_args+=(--overhang-deg "$2"); shift 2 ;;
      --overhang-deg=*) report_args+=(--overhang-deg "${1#*=}"); shift ;;
      --max-overhang-area) [ $# -ge 2 ] || die "verify: --max-overhang-area needs MM2"; report_args+=(--max-overhang-area "$2"); shift 2 ;;
      --max-overhang-area=*) report_args+=(--max-overhang-area "${1#*=}"); shift ;;
      -*)             die "verify: unknown option '$1'" ;;
      *)              [ -z "$name" ] || die "verify: unexpected extra argument '$1'"; name="$1"; shift ;;
    esac
  done
  [ -n "$name" ] || die "usage: scad verify <name> [options] (see scad help)"
  [ -z "$SCAD_TAG" ] || validate_tag "$SCAD_TAG"

  if [ "$all_parts" = 1 ]; then
    run_project_checks "$name" 0
    return $?
  fi

  if [ "$strict" = 1 ]; then
    report_args=(--strict "${report_args[@]}")
  fi

  verify_single "$name" "$emit_json" "$expect_empty" "${report_args[@]}"
}

# Single-shot agent command: one Manifold build + summary + stderr + geometry + visuals.
cmd_inspect() {
  local name="" emit_json=0 view="iso" views_csv="" do_all=0 do_all6=0
  local heatmap=0 bed_map=0 no_render=0 fallback_diag=1 strict=1 overhang_deg="45"
  local -a report_args=()
  while [ $# -gt 0 ]; do
    case "$1" in
      --json)          emit_json=1; shift ;;
      --no-render)     no_render=1; shift ;;
      --no-fallback)   fallback_diag=0; shift ;;
      --fallback-diag) fallback_diag=1; shift ;;
      --all)           do_all=1; shift ;;
      --all6)          do_all6=1; shift ;;
      --heatmap)       heatmap=1; shift ;;
      --bed-map)       bed_map=1; shift ;;
      --no-strict)     strict=0; shift ;;
      --strict)        strict=1; shift ;;
      --allow-warnings) SCAD_ALLOW_WARNINGS=1; shift ;;
      --from-scad)     SCAD_FROM_SCAD=1; shift ;;
      --view)          [ $# -ge 2 ] || die "inspect: --view needs a value"; view="$2"; shift 2 ;;
      --view=*)        view="${1#*=}"; shift ;;
      --views)         [ $# -ge 2 ] || die "inspect: --views needs a comma list"; views_csv="$2"; shift 2 ;;
      --views=*)       views_csv="${1#*=}"; shift ;;
      --overhang-deg)  [ $# -ge 2 ] || die "inspect: --overhang-deg needs DEG"; overhang_deg="$2"; report_args+=(--overhang-deg "$2"); shift 2 ;;
      --overhang-deg=*) overhang_deg="${1#*=}"; report_args+=(--overhang-deg "${1#*=}"); shift ;;
      --size)          [ $# -ge 2 ] || die "inspect: --size needs WxH"; IMGSIZE="$2"; shift 2 ;;
      --size=*)        IMGSIZE="${1#*=}"; shift ;;
      -D)              [ $# -ge 2 ] || die "inspect: -D needs name=value"; SCAD_DEFINES+=("$2"); shift 2 ;;
      -D*)             SCAD_DEFINES+=("${1#-D}"); shift ;;
      --tag)           [ $# -ge 2 ] || die "inspect: --tag needs a value"; SCAD_TAG="$2"; shift 2 ;;
      --tag=*)         SCAD_TAG="${1#*=}"; shift ;;
      --expect-z0)     report_args+=(--expect-z0); shift ;;
      --expect-bodies) [ $# -ge 2 ] || die "inspect: --expect-bodies needs N"; report_args+=(--expect-bodies "$2"); shift 2 ;;
      --expect-euler)  [ $# -ge 2 ] || die "inspect: --expect-euler needs E"; report_args+=(--expect-euler "$2"); shift 2 ;;
      --max-bed)       [ $# -ge 2 ] || die "inspect: --max-bed needs WxDxH"; report_args+=(--max-bed "$2"); shift 2 ;;
      --max-overhang-area) [ $# -ge 2 ] || die "inspect: --max-overhang-area needs MM2"; report_args+=(--max-overhang-area "$2"); shift 2 ;;
      -*)              die "inspect: unknown option '$1'" ;;
      *)               [ -z "$name" ] || die "inspect: unexpected extra argument '$1'"; name="$1"; shift ;;
    esac
  done
  [ -n "$name" ] || die "usage: scad inspect <name> [options] (see scad help)"
  [ -z "$SCAD_TAG" ] || validate_tag "$SCAD_TAG"
  IMGSIZE="${IMGSIZE//[xX]/,}"
  if [ "$strict" = 1 ]; then
    report_args=(--strict "${report_args[@]}")
  fi

  local scad outdir base stl sub summary errlog rpt_file
  scad="$(project_scad "$name")"
  outdir="$(project_outdir "$name")"
  base="${name}${SCAD_TAG:+_$SCAD_TAG}"
  stl="$outdir/$base.stl"
  sub="$(make_subdir)"
  summary="$sub/summary.json"
  errlog="$sub/openscad.err"
  rpt_file="$sub/report.json"

  local build_rc=0
  build_stl "$scad" "$stl" "$summary" "$errlog" || build_rc=$?

  local -a outputs=()
  local -a extra_warnings=()
  local geom_rc=0

  if [ "$build_rc" = 0 ] && [ -s "$stl" ]; then
    python3 "$REPORT_PY" "$stl" --json "${report_args[@]}" >"$rpt_file" || geom_rc=$?
    local bbox
    bbox="$(bbox_line "$stl")"

    if [ "$heatmap" = 1 ]; then
      local hm="$outdir/${base}_heatmap.png"
      python3 "$DIAG_PY" "$stl" --heatmap "$hm" --overhang-deg "$overhang_deg" --size 700x700 2>/dev/null
      outputs+=("$hm")
    fi
    if [ "$bed_map" = 1 ]; then
      local bm="$outdir/${base}_bedmap.png"
      python3 "$DIAG_PY" "$stl" --bed-map "$bm" --size 700x700 2>/dev/null
      outputs+=("$bm")
    fi

    if [ "$no_render" != 1 ]; then
      local render_rc=0 render_out="" gl_err="$sub/gl.err"
      if [ "$do_all6" = 1 ]; then
        render_out="$(render_montage "$base" "$outdir" "$scad" "$stl" "$bbox" "iso,front,back,right,left,bottom" "views6" "3x2" 2>"$gl_err")" || render_rc=$?
      elif [ "$do_all" = 1 ]; then
        render_out="$(render_montage "$base" "$outdir" "$scad" "$stl" "$bbox" "iso,front,top,right" "views" "2x2" 2>"$gl_err")" || render_rc=$?
      elif [ -n "$views_csv" ]; then
        render_out="$(render_montage "$base" "$outdir" "$scad" "$stl" "$bbox" "$views_csv" "views" "2x2" 2>"$gl_err")" || render_rc=$?
      else
        local rot rsrc is_wrap=0 out
        rot="$(view_rot "$view")" || die "inspect: unknown view '$view'"
        rsrc="$(prepare_render_src "$scad" "$stl")"
        if [ "$rsrc" != "$scad" ]; then is_wrap=1; fi
        out="$outdir/${base}_${view}.png"
        if SCAD_RENDER_IS_WRAPPER="$is_wrap" render_png "$rsrc" "$out" "$rot" 2>"$gl_err"; then
          SCAD_RENDER_IS_WRAPPER=0
          overlay_bbox "$out" "$bbox" 2>/dev/null
          render_out="$out"
        else
          SCAD_RENDER_IS_WRAPPER=0
          render_rc=1
        fi
      fi

      if [ "$render_rc" = 0 ] && [ -n "$render_out" ]; then
        outputs+=("$render_out")
      else
        extra_warnings+=("OpenSCAD GL render unavailable; fell back to zero-GL diagnostics")
        if [ "$fallback_diag" = 1 ]; then
          if [ "$heatmap" != 1 ]; then
            local hm_fb="$outdir/${base}_heatmap.png"
            python3 "$DIAG_PY" "$stl" --heatmap "$hm_fb" --overhang-deg "$overhang_deg" --size 700x700 2>/dev/null
            outputs+=("$hm_fb")
          fi
          if [ "$bed_map" != 1 ]; then
            local bm_fb="$outdir/${base}_bedmap.png"
            python3 "$DIAG_PY" "$stl" --bed-map "$bm_fb" --size 700x700 2>/dev/null
            outputs+=("$bm_fb")
          fi
        fi
      fi
    fi
  fi

  local out_joined="" warn_joined="" defs_joined=""
  if [ "${#outputs[@]}" -gt 0 ]; then
    out_joined="$(printf '%s\n' "${outputs[@]}")"
  fi
  if [ "${#extra_warnings[@]}" -gt 0 ]; then
    warn_joined="$(printf '%s\n' "${extra_warnings[@]}")"
  fi
  if [ "${#SCAD_DEFINES[@]}" -gt 0 ]; then
    defs_joined="$(printf '%s\n' "${SCAD_DEFINES[@]}")"
  fi

  python3 - "$name" "$SCAD_TAG" "$emit_json" "$build_rc" "$geom_rc" "$summary" "$errlog" "$rpt_file" "$out_joined" "$warn_joined" "$defs_joined" <<'PY'
import json
import os
import sys

project, tag, emit_json, build_rc, geom_rc, summary_path, errlog_path, rpt_path, out_str, warn_str, defs_str = sys.argv[1:12]
emit_json = emit_json == "1"
build_rc = int(build_rc)
geom_rc = int(geom_rc)

render_time_ms = None
if os.path.isfile(summary_path):
    try:
        with open(summary_path, encoding="utf-8") as f:
            sdata = json.load(f)
        render_time_ms = sdata.get("time", {}).get("total")
    except Exception:
        pass

echoes = []
warnings = []
failures = []
if os.path.isfile(errlog_path):
    with open(errlog_path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.strip()
            if line.startswith("ECHO:"):
                echoes.append(line[5:].strip())
            elif line.startswith("WARNING:"):
                warnings.append(line)
            elif line.startswith("ERROR:"):
                failures.append(line)

for w in warn_str.splitlines():
    if w:
        warnings.append(w)

geometry = None
if os.path.isfile(rpt_path) and os.path.getsize(rpt_path) > 0:
    try:
        with open(rpt_path, encoding="utf-8") as f:
            geometry = json.load(f)
        failures.extend(geometry.get("failures", []))
    except Exception as e:
        failures.append(f"failed to parse geometry report: {e}")

if build_rc != 0 and not failures:
    failures.append(f"openscad build failed (rc={build_rc})")

ok = (build_rc == 0) and (geom_rc == 0) and (len(failures) == 0)
outputs = [ln for ln in out_str.splitlines() if ln]
defines = [ln for ln in defs_str.splitlines() if ln]

payload = {
    "ok": ok,
    "project": project,
    "tag": tag,
    "defines": defines,
    "render_time_ms": render_time_ms,
    "echo": echoes,
    "warnings": warnings,
    "geometry": geometry,
    "outputs": outputs,
    "failures": failures,
}

if emit_json:
    print(json.dumps(payload, indent=2))
else:
    status = "PASS" if ok else "FAIL"
    t_str = f"{render_time_ms} ms" if render_time_ms is not None else "n/a"
    print(f"Inspect {project}{f' ({tag})' if tag else ''}: {status}  [{t_str}]")
    if geometry:
        b = geometry["bbox_mm"]
        bed = geometry["bed_contact"]
        oh = geometry["overhangs"]
        print(f"  bbox     : {b['x']:.2f} x {b['y']:.2f} x {b['z']:.2f} mm  (z_min={bed['z_min']:.2f})")
        print(f"  manifold : watertight={geometry['is_watertight']} winding={geometry['is_winding_consistent']} bodies={geometry['body_count']} euler={geometry['euler_number']}")
        print(f"  mass/vol : {geometry['volume_mm3']:.1f} mm^3 (~{geometry['est_mass_g']:.2f} g PETG)")
        print(f"  bed/oh   : bed={bed['contact_area_mm2']:.1f} mm^2  overhang={oh['area_mm2']:.1f} mm^2 (ceilings {oh['ceiling_area_mm2']:.1f} mm^2)")
    for ec in echoes:
        print(f"  ECHO     : {ec}")
    for w in warnings:
        print(f"  WARN     : {w}")
    for o in outputs:
        print(f"  output   : {o}")
    for fl in failures:
        print(f"  FAIL     : {fl}")

sys.exit(0 if ok else 1)
PY
}

build_one() {
  local name="$1" scad outdir base
  scad="$(project_scad "$name")" || return 1
  outdir="$(project_outdir "$name")" || return 1
  base="${name}${SCAD_TAG:+_$SCAD_TAG}"
  build_stl "$scad" "$outdir/$base.stl" || return 1
  build_3mf "$scad" "$outdir/$base.3mf" || return 1
  echo "built $outdir/$base.stl and $outdir/$base.3mf"

  # If no manual -D/--tag override was given, also export every non-render_only
  # [[parts]] entry using hyphenated names matching flake derivations.
  if [ "${#SCAD_DEFINES[@]}" -eq 0 ] && [ -z "$SCAD_TAG" ]; then
    local parts_out
    parts_out="$(project_parts "$name")" || return 1
    local line fields rc=0
    local -a saved=("${SCAD_DEFINES[@]}")
    while IFS= read -r line; do
      [ -n "$line" ] || continue
      IFS=$'\t' read -r -a fields <<<"$line"
      validate_tag "${fields[0]}"
      [ "${fields[1]}" = render ] && continue
      SCAD_DEFINES=("${fields[@]:2}")
      if build_stl "$scad" "$outdir/$name-${fields[0]}.stl" \
         && build_3mf "$scad" "$outdir/$name-${fields[0]}.3mf"; then
        echo "built $outdir/$name-${fields[0]}.stl and .3mf"
      else
        rc=1
        break
      fi
    done <<<"$parts_out"
    SCAD_DEFINES=("${saved[@]}")
    return "$rc"
  fi
}

cmd_build() {
  local target=""
  while [ $# -gt 0 ]; do
    case "$1" in
      -D)             [ $# -ge 2 ] || die "build: -D needs name=value"; SCAD_DEFINES+=("$2"); shift 2 ;;
      -D*)            SCAD_DEFINES+=("${1#-D}"); shift ;;
      --tag)          [ $# -ge 2 ] || die "build: --tag needs a value"; SCAD_TAG="$2"; shift 2 ;;
      --tag=*)        SCAD_TAG="${1#*=}"; shift ;;
      --allow-warnings) SCAD_ALLOW_WARNINGS=1; shift ;;
      --all)          target="--all"; shift ;;
      -*)             die "build: unknown option '$1'" ;;
      *)              [ -z "$target" ] || die "build: unexpected extra argument '$1'"; target="$1"; shift ;;
    esac
  done
  [ -n "$target" ] || die "usage: scad build <name|--all> [-D name=value]... [--tag t]"
  [ -z "$SCAD_TAG" ] || validate_tag "$SCAD_TAG"
  if [ "$target" = "--all" ]; then
    local d name rc=0
    for d in "$ROOT"/projects/*/; do
      [ -d "$d" ] || continue
      name="$(basename "$d")"
      [ -f "$d$name.scad" ] || continue
      if ! build_one "$name"; then
        echo "scad: FAILED to build '$name'" >&2
        rc=1
      fi
    done
    return "$rc"
  fi
  build_one "$target"
}

run_project_checks() {
  local name="$1" include_sweeps="${2:-1}"
  local pdir="$ROOT/projects/$name"
  local scad
  scad="$(project_scad "$name")" || return 1

  echo "=== Checking $name ==="
  if ! python3 "$META_PY" "$pdir" --check; then
    echo "FAIL  $name: project.toml validation failed" >&2
    return 1
  fi

  local meta_json sub
  meta_json="$(python3 "$META_PY" "$pdir" --json)"
  sub="$(make_subdir)"

  python3 - "$name" "$scad" "$meta_json" "$REPORT_PY" "$sub" "$include_sweeps" "$SCAD_ALLOW_WARNINGS" <<'PY'
import json
import os
import subprocess
import sys

name, scad, meta_json, report_py, sub, include_sweeps, allow_warn = sys.argv[1:8]
meta = json.loads(meta_json)
include_sweeps = include_sweeps == "1"
allow_warn = allow_warn == "1"

default_bed = meta.get("print", {}).get("max_bed")

def run_case(label, defines, spec):
    safe = label.replace("/", "_").replace(" ", "_").replace(":", "_")
    stl = os.path.join(sub, f"{safe}.stl")
    err = os.path.join(sub, f"{safe}.err")
    cmd = ["openscad", "--backend=Manifold", "--enable=predictible-output", "--export-format=binstl"]
    if not allow_warn:
        cmd.append("--hardwarnings")
    for d in defines:
        cmd.extend(["-D", d])
    cmd.extend(["-o", stl, scad])

    env = dict(os.environ)
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)
    env["QT_QPA_PLATFORM"] = "offscreen"

    with open(err, "w", encoding="utf-8") as ef:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=ef, env=env)
    with open(err, encoding="utf-8", errors="replace") as ef:
        err_txt = ef.read()

    if spec.get("expect_empty"):
        if (not os.path.exists(stl) or os.path.getsize(stl) == 0) and "Current top level object is empty" in err_txt:
            print(f"  PASS  {label} (empty as expected)")
            return True
        if os.path.exists(stl) and os.path.getsize(stl) > 0:
            print(f"  FAIL  {label}: expected empty geometry, but mesh was produced")
            return False
        print(f"  FAIL  {label}: openscad failed (rc={proc.returncode})")
        for ln in err_txt.splitlines():
            if "ERROR" in ln or "WARNING" in ln:
                print(f"        {ln}")
        return False

    if proc.returncode != 0 or not os.path.exists(stl):
        print(f"  FAIL  {label}: openscad failed (rc={proc.returncode})")
        for ln in err_txt.splitlines():
            if "ERROR" in ln or "WARNING" in ln:
                print(f"        {ln}")
        return False

    rcmd = ["python3", report_py, stl, "--strict", "--json"]
    if spec.get("expect_bodies") is not None:
        rcmd.extend(["--expect-bodies", str(spec["expect_bodies"])])
    if spec.get("expect_euler") is not None:
        rcmd.extend(["--expect-euler", str(spec["expect_euler"])])
    if spec.get("expect_z0"):
        rcmd.append("--expect-z0")
    bed = spec.get("max_bed") or default_bed
    if bed:
        rcmd.extend(["--max-bed", f"{bed[0]}x{bed[1]}x{bed[2]}"])
    if spec.get("overhang_deg") is not None:
        rcmd.extend(["--overhang-deg", str(spec["overhang_deg"])])
    if spec.get("max_overhang_area") is not None:
        rcmd.extend(["--max-overhang-area", str(spec["max_overhang_area"])])

    rproc = subprocess.run(rcmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        rdata = json.loads(rproc.stdout)
    except Exception:
        print(f"  FAIL  {label}: invalid report JSON")
        return False

    if rproc.returncode == 0 and rdata.get("ok"):
        b = rdata["bbox_mm"]
        print(
            f"  PASS  {label} ({b['x']:.1f}x{b['y']:.1f}x{b['z']:.1f} mm, "
            f"z_min={rdata['bed_contact']['z_min']:.2f}, bodies={rdata['body_count']})"
        )
        return True
    print(f"  FAIL  {label}: " + "; ".join(rdata.get("failures", ["check failed"])))
    return False

all_ok = True
checks = meta.get("checks", [])
has_default_check = any(not c.get("defines") for c in checks)
if not has_default_check:
    all_ok &= run_case("default", [], {"max_bed": default_bed})

for part in meta.get("parts", []):
    if part.get("render_only"):
        continue
    all_ok &= run_case(f"part:{part['name']}", part.get("defines", []), part)

for chk in checks:
    all_ok &= run_case(f"check:{chk['name']}", chk.get("defines", []), chk)

if include_sweeps:
    for sw in meta.get("sweeps", []):
        var = sw["var"]
        base_defs = sw.get("defines", [])
        for val in sw["values"]:
            dval = f'{var}="{val}"' if isinstance(val, str) else f"{var}={val}"
            all_ok &= run_case(f"sweep:{sw['name']}[{var}={val}]", [*base_defs, dval], sw)

sys.exit(0 if all_ok else 1)
PY
}

cmd_check() {
  local target=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --all) target="--all"; shift ;;
      --allow-warnings) SCAD_ALLOW_WARNINGS=1; shift ;;
      -*) die "check: unknown option '$1'" ;;
      *) [ -z "$target" ] || die "check: unexpected extra argument '$1'"; target="$1"; shift ;;
    esac
  done
  if [ -z "$target" ] || [ "$target" = "--all" ]; then
    local d name rc=0 found=0
    for d in "$ROOT"/projects/*/; do
      [ -d "$d" ] || continue
      name="$(basename "$d")"
      [ -f "$d$name.scad" ] || continue
      found=1
      if ! run_project_checks "$name" 1; then rc=1; fi
    done
    [ "$found" = 1 ] || echo "(no projects)"
    return "$rc"
  fi
  run_project_checks "$target" 1
}

cmd_sweep() {
  local name="" sweep_spec="" emit_json=0 expect_empty=0
  local -a report_args=()
  while [ $# -gt 0 ]; do
    case "$1" in
      --sweep)        [ $# -ge 2 ] || die "sweep: --sweep needs var=v1,v2,..."; sweep_spec="$2"; shift 2 ;;
      --sweep=*)      sweep_spec="${1#*=}"; shift ;;
      -D)             [ $# -ge 2 ] || die "sweep: -D needs name=value"; SCAD_DEFINES+=("$2"); shift 2 ;;
      -D*)            SCAD_DEFINES+=("${1#-D}"); shift ;;
      --json)         emit_json=1; shift ;;
      --expect-empty) expect_empty=1; shift ;;
      --expect-z0)    report_args+=(--expect-z0); shift ;;
      --expect-bodies) [ $# -ge 2 ] || die "sweep: --expect-bodies needs N"; report_args+=(--expect-bodies "$2"); shift 2 ;;
      --max-bed)      [ $# -ge 2 ] || die "sweep: --max-bed needs WxDxH"; report_args+=(--max-bed "$2"); shift 2 ;;
      --overhang-deg) [ $# -ge 2 ] || die "sweep: --overhang-deg needs DEG"; report_args+=(--overhang-deg "$2"); shift 2 ;;
      --max-overhang-area) [ $# -ge 2 ] || die "sweep: --max-overhang-area needs MM2"; report_args+=(--max-overhang-area "$2"); shift 2 ;;
      --allow-warnings) SCAD_ALLOW_WARNINGS=1; shift ;;
      -*)             die "sweep: unknown option '$1'" ;;
      *)              [ -z "$name" ] || die "sweep: unexpected extra argument '$1'"; name="$1"; shift ;;
    esac
  done
  [ -n "$name" ] && [ -n "$sweep_spec" ] || die "usage: scad sweep <name> --sweep var=v1,v2,... [options]"
  [[ "$sweep_spec" == *=* ]] || die "sweep: --sweep must be var=v1,v2,..."

  local scad var vals_csv sub defs_joined="" rargs_joined=""
  scad="$(project_scad "$name")"
  var="${sweep_spec%%=*}"
  vals_csv="${sweep_spec#*=}"
  sub="$(make_subdir)"

  if [ "${#SCAD_DEFINES[@]}" -gt 0 ]; then
    defs_joined="$(printf '%s\n' "${SCAD_DEFINES[@]}")"
  fi
  if [ "${#report_args[@]}" -gt 0 ]; then
    rargs_joined="$(printf '%s\n' "${report_args[@]}")"
  fi

  python3 - "$name" "$scad" "$var" "$vals_csv" "$REPORT_PY" "$sub" "$emit_json" "$expect_empty" "$SCAD_ALLOW_WARNINGS" "$defs_joined" "$rargs_joined" <<'PY'
import json
import os
import subprocess
import sys

name, scad, var, vals_csv, report_py, sub, emit_json, expect_empty, allow_warn, defs_s, rargs_s = sys.argv[1:12]
emit_json = emit_json == "1"
expect_empty = expect_empty == "1"
allow_warn = allow_warn == "1"
base_defs = [ln for ln in defs_s.splitlines() if ln]
report_args = [ln for ln in rargs_s.splitlines() if ln]
values = [v.strip() for v in vals_csv.split(",") if v.strip()]
if not values:
    print("error: no sweep values provided", file=sys.stderr)
    sys.exit(2)

env = dict(os.environ)
env.pop("DISPLAY", None)
env.pop("WAYLAND_DISPLAY", None)
env["QT_QPA_PLATFORM"] = "offscreen"

rows = []
all_ok = True
for idx, val in enumerate(values):
    stl = os.path.join(sub, f"sw_{idx}.stl")
    summary = os.path.join(sub, f"sw_{idx}.json")
    cmd = ["openscad", "--backend=Manifold", "--enable=predictible-output", "--export-format=binstl",
           "--summary=all", f"--summary-file={summary}"]
    if not allow_warn:
        cmd.append("--hardwarnings")
    for d in base_defs:
        cmd.extend(["-D", d])
    cmd.extend(["-D", f"{var}={val}", "-o", stl, scad])

    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    time_ms = None
    if os.path.isfile(summary):
        try:
            with open(summary, encoding="utf-8") as sf:
                time_ms = json.load(sf).get("time", {}).get("total")
        except Exception:
            pass

    if expect_empty:
        ok = (not os.path.exists(stl) or os.path.getsize(stl) == 0) and "Current top level object is empty" in proc.stderr
        rows.append({"value": val, "ok": ok, "empty": ok, "time_ms": time_ms,
                     "failures": [] if ok else ["expected empty geometry"]})
        all_ok &= ok
        continue

    if proc.returncode != 0 or not os.path.exists(stl):
        errs = [ln.strip() for ln in proc.stderr.splitlines() if "ERROR" in ln or "WARNING" in ln]
        rows.append({"value": val, "ok": False, "time_ms": time_ms,
                     "failures": errs or [f"openscad rc={proc.returncode}"]})
        all_ok = False
        continue

    rproc = subprocess.run(["python3", report_py, stl, "--strict", "--json", *report_args],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    rdata = json.loads(rproc.stdout)
    ok = rproc.returncode == 0 and bool(rdata.get("ok"))
    all_ok &= ok
    rows.append({
        "value": val,
        "ok": ok,
        "bbox_mm": rdata.get("bbox_mm"),
        "z_min": rdata.get("bed_contact", {}).get("z_min"),
        "bodies": rdata.get("body_count"),
        "overhang_mm2": rdata.get("overhangs", {}).get("area_mm2"),
        "time_ms": time_ms,
        "failures": rdata.get("failures", []),
    })

if emit_json:
    print(json.dumps({"ok": all_ok, "project": name, "var": var, "results": rows}, indent=2))
else:
    print(f"Sweep {name} ({var}):")
    print(f"  {'value':<12} {'status':<6} {'bbox (mm)':<20} {'z_min':>7} {'bodies':>6} {'oh_mm2':>9} {'time':>7}")
    for r in rows:
        st = "PASS" if r["ok"] else "FAIL"
        t_s = f"{r['time_ms']}ms" if r.get("time_ms") is not None else "-"
        if r.get("bbox_mm"):
            b = r["bbox_mm"]
            bb = f"{b['x']:.1f}x{b['y']:.1f}x{b['z']:.1f}"
            print(f"  {r['value']:<12} {st:<6} {bb:<20} {r['z_min']:>7.2f} {str(r['bodies']):>6} {r['overhang_mm2']:>9.1f} {t_s:>7}")
        else:
            extra = "empty" if r.get("empty") else "; ".join(r.get("failures", []))
            print(f"  {r['value']:<12} {st:<6} {extra} ({t_s})")
        if not r["ok"] and r.get("bbox_mm") and r.get("failures"):
            print(f"               -> {'; '.join(r['failures'])}")

sys.exit(0 if all_ok else 1)
PY
}

cmd_diff() {
  local name="" ref="HEAD" view="iso" heatmap=0
  while [ $# -gt 0 ]; do
    case "$1" in
      --heatmap)      heatmap=1; shift ;;
      --view)         [ $# -ge 2 ] || die "diff: --view needs a value"; view="$2"; shift 2 ;;
      --view=*)       view="${1#*=}"; shift ;;
      --allow-warnings) SCAD_ALLOW_WARNINGS=1; shift ;;
      -D)             [ $# -ge 2 ] || die "diff: -D needs name=value"; SCAD_DEFINES+=("$2"); shift 2 ;;
      -D*)            SCAD_DEFINES+=("${1#-D}"); shift ;;
      --tag)          [ $# -ge 2 ] || die "diff: --tag needs a value"; SCAD_TAG="$2"; shift 2 ;;
      --tag=*)        SCAD_TAG="${1#*=}"; shift ;;
      -*)             die "diff: unknown option '$1'" ;;
      *)
        if [ -z "$name" ]; then
          name="$1"
        else
          ref="$1"
        fi
        shift
        ;;
    esac
  done
  [ -n "$name" ] || die "usage: scad diff <name> [git-ref] [--view V] [--heatmap] [-D ...]"
  [ -z "$SCAD_TAG" ] || validate_tag "$SCAD_TAG"

  local scad outdir base sub before_dir before_scad before_stl after_stl
  scad="$(project_scad "$name")"
  outdir="$(project_outdir "$name")"
  base="${name}${SCAD_TAG:+_$SCAD_TAG}"
  sub="$(make_subdir)"
  before_dir="$sub/before"
  mkdir -p "$before_dir"

  git -C "$ROOT" archive "$ref" "projects/$name" | tar -x -C "$before_dir" || die "diff: could not extract projects/$name at '$ref'"
  before_scad="$before_dir/projects/$name/$name.scad"
  [ -f "$before_scad" ] || die "diff: projects/$name/$name.scad not found at '$ref'"

  before_stl="$sub/before.stl"
  after_stl="$sub/after.stl"
  build_stl "$before_scad" "$before_stl"
  build_stl "$scad" "$after_stl"

  local before_json after_json
  before_json="$sub/before.json"
  after_json="$sub/after.json"
  python3 "$REPORT_PY" "$before_stl" --json >"$before_json"
  python3 "$REPORT_PY" "$after_stl" --json >"$after_json"

  python3 - "$name" "$ref" "$before_json" "$after_json" <<'PY'
import json
import sys

name, ref, bj, aj = sys.argv[1:5]
with open(bj, encoding="utf-8") as fb, open(aj, encoding="utf-8") as fa:
    b = json.load(fb)
    a = json.load(fa)

def fmt_delta(label, bv, av, unit=""):
    d = av - bv
    pct = f" ({d / bv * 100.0:+.1f}%)" if abs(bv) > 1e-9 else ""
    print(f"  {label:<18}: {bv:.2f} -> {av:.2f} {unit}  [delta {d:+.2f}{pct}]")

print(f"Diff {name}: {ref} -> working tree")
bb, ab = b["bbox_mm"], a["bbox_mm"]
print(f"  {'bbox (mm)':<18}: {bb['x']:.2f}x{bb['y']:.2f}x{bb['z']:.2f} -> {ab['x']:.2f}x{ab['y']:.2f}x{ab['z']:.2f}")
fmt_delta("volume", b["volume_mm3"], a["volume_mm3"], "mm^3")
fmt_delta("est. mass (PETG)", b["est_mass_g"], a["est_mass_g"], "g")
fmt_delta("triangles", b["triangle_count"], a["triangle_count"], "")
fmt_delta("bed contact", b["bed_contact"]["contact_area_mm2"], a["bed_contact"]["contact_area_mm2"], "mm^2")
fmt_delta("overhang area", b["overhangs"]["area_mm2"], a["overhangs"]["area_mm2"], "mm^2")
PY

  local img_b="$sub/before.png" img_a="$sub/after.png" img_d="$sub/pdiff.png" out_png="$outdir/${base}_diff.png"
  local used_mode="gl"
  if [ "$heatmap" = 1 ]; then
    used_mode="heatmap"
  else
    local rot w_b w_a
    rot="$(view_rot "$view")" || die "diff: unknown view '$view'"
    w_b="$sub/wb.scad"
    w_a="$sub/wa.scad"
    printf 'import("%s");\n' "$before_stl" > "$w_b"
    printf 'import("%s");\n' "$after_stl" > "$w_a"
    if ! { SCAD_RENDER_IS_WRAPPER=1 render_png "$w_b" "$img_b" "$rot" 2>/dev/null && SCAD_RENDER_IS_WRAPPER=1 render_png "$w_a" "$img_a" "$rot" 2>/dev/null; }; then
      echo "scad: OpenSCAD GL render unavailable; using zero-GL heatmap diff" >&2
      used_mode="heatmap"
    fi
    SCAD_RENDER_IS_WRAPPER=0
  fi

  if [ "$used_mode" = "heatmap" ]; then
    python3 "$DIAG_PY" "$before_stl" --heatmap "$img_b" --size 500x500 2>/dev/null
    python3 "$DIAG_PY" "$after_stl" --heatmap "$img_a" --size 500x500 2>/dev/null
  fi

  magick compare -metric AE "$img_b" "$img_a" "$img_d" >/dev/null 2>&1 || true
  montage -font "$FONT" -pointsize 16 -background white \
    -tile 3x1 -geometry +6+6 -border 1 -bordercolor '#888888' \
    -label "BEFORE ($ref)" "$img_b" \
    -label "AFTER (worktree)" "$img_a" \
    -label "DIFF" "$img_d" \
    "$out_png"
  echo "$out_png"
}

cmd_docs() {
  [ $# -ge 1 ] || die "usage: scad docs <query> [--examples] [--list] [--file MOD] [--json] [--all]"
  python3 "$DOCS_PY" "$@"
}

cmd_validate() {
  local target="${1:-}"
  if [ -z "$target" ] || [ "$target" = "--all" ]; then
    local d name rc=0
    for d in "$ROOT"/projects/*/; do
      [ -d "$d" ] || continue
      name="$(basename "$d")"
      [ -f "$d$name.scad" ] || continue
      if ! python3 "$META_PY" "$d" --check; then rc=1; fi
    done
    return "$rc"
  fi
  validate_name "$target"
  [ -d "$ROOT/projects/$target" ] || die "no such project '$target'"
  python3 "$META_PY" "$ROOT/projects/$target" --check
}

cmd_slice() {
  local name=""
  while [ $# -gt 0 ]; do
    case "$1" in
      -D) [ $# -ge 2 ] || die "slice: -D needs name=value"; SCAD_DEFINES+=("$2"); shift 2 ;;
      -D*) SCAD_DEFINES+=("${1#-D}"); shift ;;
      --tag) [ $# -ge 2 ] || die "slice: --tag needs a value"; SCAD_TAG="$2"; shift 2 ;;
      --tag=*) SCAD_TAG="${1#*=}"; shift ;;
      -*) die "slice: unknown option '$1'" ;;
      *) [ -z "$name" ] || die "slice: unexpected extra argument '$1'"; name="$1"; shift ;;
    esac
  done
  [ -n "$name" ] || die "usage: scad slice <name> [-D ...] [--tag t]"

  local slicer=""
  if command -v prusa-slicer >/dev/null 2>&1; then
    slicer="prusa-slicer"
  elif command -v orca-slicer >/dev/null 2>&1; then
    slicer="orca-slicer"
  else
    die "no slicer found on PATH (enter 'nix develop .#slicer' for prusa-slicer)"
  fi

  local scad outdir base stl sub gcode
  scad="$(project_scad "$name")"
  outdir="$(project_outdir "$name")"
  base="${name}${SCAD_TAG:+_$SCAD_TAG}"
  stl="$outdir/$base.stl"
  sub="$(make_subdir)"
  gcode="$sub/$base.gcode"
  build_stl "$scad" "$stl"

  if [ "$slicer" = "prusa-slicer" ]; then
    prusa-slicer --export-gcode --output "$gcode" "$stl"
  else
    orca-slicer --slice 0 --outputdir "$sub" "$stl"
    gcode="$(find "$sub" -name '*.gcode' | head -n 1)"
  fi
  [ -n "$gcode" ] && [ -f "$gcode" ] || die "slicer produced no gcode"

  python3 - "$name" "$slicer" "$gcode" <<'PY'
import re
import sys

name, slicer, path = sys.argv[1:4]
with open(path, encoding="utf-8", errors="replace") as f:
    text = f.read()
est_time = re.search(r"estimated printing time.*=\s*(.+)", text, re.IGNORECASE)
est_grams = re.search(r"filament used \[g\]\s*=\s*([0-9.]+)", text, re.IGNORECASE)
est_mm = re.search(r"filament used \[mm\]\s*=\s*([0-9.]+)", text, re.IGNORECASE)

print(f"Slice summary ({slicer}): {name}")
print(f"  print time  : {est_time.group(1).strip() if est_time else 'unknown'}")
print(f"  filament (g): {est_grams.group(1) if est_grams else 'unknown'}")
if est_mm:
    print(f"  filament mm : {est_mm.group(1)}")
PY
}

cmd_index() {
  local mode="check"
  case "${1:-}" in
    --write) mode="write" ;;
    --check|"") mode="check" ;;
    *) die "usage: scad index [--write|--check]" ;;
  esac

  python3 - "$ROOT" "$META_PY" "$mode" <<'PY'
import json
import re
import subprocess
import sys
from pathlib import Path

root = Path(sys.argv[1])
meta_py = sys.argv[2]
mode = sys.argv[3]
readme = root / "README.md"
START = "<!-- projects:start -->"
END = "<!-- projects:end -->"

entries = []
projects_dir = root / "projects"
for p in sorted(projects_dir.iterdir()):
    if not p.is_dir():
        continue
    name = p.name
    if not re.match(r"^[a-z0-9-]+$", name):
        continue
    if not (p / f"{name}.scad").is_file():
        continue
    desc = ""
    res = subprocess.run(["python3", meta_py, str(p), "--json"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    if res.returncode == 0:
        data = json.loads(res.stdout)
        desc = (data.get("description") or "").strip()
    if not desc and (p / "README.md").is_file():
        for ln in (p / "README.md").read_text(encoding="utf-8").splitlines():
            s = ln.strip()
            if s and not s.startswith("#") and not s.startswith("!["):
                desc = s
                break
    entries.append(f"- **[{name}](projects/{name}/)** — {desc}" if desc else f"- **[{name}](projects/{name}/)**")

block = START + "\n" + "\n".join(entries) + "\n" + END
if not readme.is_file():
    print("error: README.md not found", file=sys.stderr)
    sys.exit(1)

content = readme.read_text(encoding="utf-8")
pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.DOTALL)
if not pattern.search(content):
    print(f"error: README.md missing {START} ... {END} markers", file=sys.stderr)
    sys.exit(1)

updated = pattern.sub(block, content)
if mode == "write":
    readme.write_text(updated, encoding="utf-8")
    print(f"Updated README.md with {len(entries)} project(s).")
    sys.exit(0)

if content != updated:
    print("error: README.md project index is out of date; run: scad index --write", file=sys.stderr)
    sys.exit(1)
print(f"README.md project index up to date ({len(entries)} projects).")
PY
}

# The four gallery views the site uses. A printable body ($4 = its STL) renders
# prettily with f3d (PBR + SSAO) and gets a bbox overlay; a render-only view
# (assembly) has no STL, so it falls back to a supersampled OpenSCAD render of
# the source with no overlay — its bbox spans ghost geometry, not meaningful.
site_views() {  # scad outdir base [stl]
  local scad="$1" outdir="$2" base="$3" stl="${4:-}" bbox v out
  [ -n "$stl" ] && bbox="$(bbox_line "$stl")"
  for v in iso front top right; do
    out="$outdir/${base}_${v}.png"
    if [ -n "$stl" ]; then
      f3d_png "$stl" "$out" "$v"
      overlay_bbox "$out" "$bbox"
    else
      render_png_ss "$scad" "$out" "$v"
    fi
    echo "$out"
  done
}

# Everything site_gen.py consumes for one project: STL/3MF artifacts (default
# body + each [[parts]] entry) and the four view PNGs per artifact.
site_assets() {  # name
  local name="$1" scad outdir
  scad="$(project_scad "$name")" || return 1
  outdir="$(project_outdir "$name")" || return 1
  build_one "$name" || return 1
  site_views "$scad" "$outdir" "$name" "$outdir/$name.stl" || return 1
  local parts_out
  parts_out="$(project_parts "$name")" || return 1
  local line fields rc=0
  local -a saved=("${SCAD_DEFINES[@]}")
  while IFS= read -r line; do
    [ -n "$line" ] || continue
    IFS=$'\t' read -r -a fields <<<"$line"
    validate_tag "${fields[0]}"
    SCAD_DEFINES=("${fields[@]:2}")
    if [ "${fields[1]}" = render ]; then
      site_views "$scad" "$outdir" "$name-${fields[0]}" || { rc=1; break; }
    else
      site_views "$scad" "$outdir" "$name-${fields[0]}" "$outdir/$name-${fields[0]}.stl" \
        || { rc=1; break; }
    fi
  done <<<"$parts_out"
  SCAD_DEFINES=("${saved[@]}")
  return "$rc"
}

cmd_site() {
  local serve=0 skip_render=0
  while [ $# -gt 0 ]; do
    case "$1" in
      --serve)       serve=1; shift ;;
      --skip-render) skip_render=1; shift ;;
      *)             die "site: unknown option '$1' (usage: scad site [--serve] [--skip-render])" ;;
    esac
  done
  local d name
  if [ "$skip_render" = 0 ]; then
    for d in "$ROOT"/projects/*/; do
      [ -d "$d" ] || continue
      name="$(basename "$d")"
      [ -f "$d$name.scad" ] || continue
      site_assets "$name" || die "site: failed to build assets for '$name'"
    done
  fi
  local repo="${SCAD_REPO:-}" url
  if [ -z "$repo" ] && command -v git >/dev/null; then
    url="$(git -C "$ROOT" remote get-url origin 2>/dev/null || true)"
    url="${url%.git}"
    case "$url" in
      git@github.com:*)     repo="${url#git@github.com:}" ;;
      https://github.com/*) repo="${url#https://github.com/}" ;;
    esac
  fi
  local gen_args=(--root "$ROOT" --out "$ROOT/_site")
  [ -z "$repo" ] || gen_args+=(--repo "$repo")
  python3 "$SCAD_LIB/site_gen.py" "${gen_args[@]}"
  if [ "$serve" = 1 ]; then
    echo "serving http://localhost:8000 (Ctrl-C to stop)"
    python3 -m http.server -d "$ROOT/_site" 8000
  fi
}

cmd_list() {
  local d name found=0
  for d in "$ROOT"/projects/*/; do
    [ -d "$d" ] || continue
    name="$(basename "$d")"
    [ -f "$d$name.scad" ] || continue
    printf '%s\n' "$name"
    found=1
  done
  [ "$found" = 1 ] || echo "(no projects yet — create one with: scad new <name>)"
}

cmd_help() {
  cat <<'EOF'
scad — OpenSCAD project tool for CADastrophe

Usage:
  scad new <name>                 scaffold projects/<name>/ (lib/cadastrophe + project.toml)
  scad inspect <name> [opts]      single-build geometry + echoes/warnings + renders (--json)
      --view V | --all | --all6 | --views v1,v2,...
      --heatmap | --bed-map | --no-render | --no-fallback
      --expect-bodies N | --expect-euler E | --expect-z0 | --max-bed WxDxH
      -D name=value | --tag t | --no-strict | --allow-warnings
  scad render <name> [opts]       render PNG/SVG view(s) -> output/
      --view iso|front|top|right|left|back|bottom   (default: iso)
      --views v1,v2,...           custom montage grid
      --all | --all6              2x2 or 3x2 parallel montage
      --section x|y|z[=offset]    3D cross-section cut (default: bbox center)
      --section-2d x|y|z[=offset] 2D SVG->PNG projection cut (zero GL)
      --cutaway                   remove +x+y+z octant
      --heatmap [--overhang-deg D] zero-GL overhang heatmap PNG
      --bed-map                   zero-GL XY bed-contact PNG
      --size WxH | --camera SPEC | --focus x,y,z,dist | --from-scad
      -D name=value | --tag t | --allow-warnings
  scad verify <name> [opts]       build STL and run strict geometry/printability checks
      --json | --expect-empty | --all-parts | --no-strict | --allow-warnings
      --expect-bodies N | --expect-euler E | --expect-z0 | --max-bed WxDxH
      --overhang-deg D | --max-overhang-area MM2 | -D name=value | --tag t
  scad check [<name>|--all]       validate project.toml + parts + checks + sweeps
  scad sweep <name> --sweep var=v1,v2,... [verify opts]
                                  verify parameter extremes across a design range
  scad diff <name> [ref] [--view V] [--heatmap] [-D ...]
                                  numeric + visual BEFORE|AFTER|DIFF against git ref
  scad build <name|--all> [-D ...] [--tag t]
                                  export STL + lazy-union 3MF (plus [[parts]] <name>-<part>.*)
  scad docs <query> [opts]        offline BOSL2 + cadastrophe lookup (--list, --examples, --json)
  scad validate [<name>|--all]    validate optional projects/<name>/project.toml
  scad index [--write|--check]    sync or verify project list in README.md
  scad site [--serve] [--skip-render]
                                  build the static gallery site into _site/
  scad slice <name> [-D ...]      optional prusa-slicer/orca-slicer dry run
  scad list                       list projects
  scad help                       this help
EOF
}

main() {
  local cmd="${1:-help}"
  shift || true
  case "$cmd" in
    new)            cmd_new "$@" ;;
    inspect)        cmd_inspect "$@" ;;
    render)         cmd_render "$@" ;;
    verify)         cmd_verify "$@" ;;
    check)          cmd_check "$@" ;;
    sweep)          cmd_sweep "$@" ;;
    diff)           cmd_diff "$@" ;;
    build)          cmd_build "$@" ;;
    docs|bosl2)     cmd_docs "$@" ;;
    validate)       cmd_validate "$@" ;;
    index)          cmd_index "$@" ;;
    site)           cmd_site "$@" ;;
    slice)          cmd_slice "$@" ;;
    list|ls)        cmd_list "$@" ;;
    help|-h|--help) cmd_help ;;
    *)              die "unknown command '$cmd' (try: scad help)" ;;
  esac
}

main "$@"
