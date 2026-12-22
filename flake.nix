{
  description = "CADastrophe — a gallery of parametric OpenSCAD projects";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    flake-utils.url = "github:numtide/flake-utils";
    bosl2 = {
      url = "github:BelfrySCAD/BOSL2";
      flake = false;
    };
  };

  outputs = { self, nixpkgs, flake-utils, bosl2 }:
    flake-utils.lib.eachDefaultSystem (system:
      let
        pkgs = nixpkgs.legacyPackages.${system};
        lib = pkgs.lib;

        # Python with the geometry-report deps (scipy/networkx are REQUIRED for
        # the disconnected-body count; trimesh alone cannot split meshes).
        # HTML/site generation lives in `site/` (Astro).
        pythonEnv = pkgs.python3.withPackages (p: [ p.trimesh p.scipy p.networkx ]);

        # Symlink farm so `include <BOSL2/std.scad>` and
        # `include <cadastrophe/fdm.scad>` both resolve via OPENSCADPATH.
        openscadLibs = pkgs.runCommand "openscad-libs" { } ''
          mkdir -p "$out"
          ln -s ${bosl2} "$out/BOSL2"
          ln -s ${./lib/cadastrophe} "$out/cadastrophe"
        '';

        # The `scad` CLI: a writeShellApplication (shellcheck-checked at build
        # time) wrapping scripts/scad.sh, with all runtime tools on PATH.
        scad = pkgs.writeShellApplication {
          name = "scad";
          # The script contains non-ASCII (em-dashes) in help text. shellcheck
          # (GHC) derives its stdout encoding from the locale, and the Nix build
          # sandbox runs under C/POSIX, so emitting a warning that echoes such a
          # line aborts with "commitBuffer: invalid argument". Force UTF-8.
          derivationArgs.LC_ALL = "C.UTF-8";
          runtimeInputs = [
            pkgs.openscad-unstable
            pythonEnv
            pkgs.imagemagick
            pkgs.coreutils
            pkgs.git
            pkgs.gawk
            pkgs.f3d        # gallery thumbnails (PBR + SSAO) from the built STLs
            pkgs.mesa       # libEGL_mesa.so + llvmpipe: GPU-free EGL render in CI
            pkgs.xvfb-run   # GLX-under-Xvfb fallback when EGL is unavailable
            pkgs.nodejs_24  # Astro gallery frontend in site/
            pkgs.pnpm
          ];
          text = ''
            export OPENSCADPATH="${openscadLibs}"
            export SCAD_LIB="${./scripts}"
            # Pin glvnd to Mesa's software EGL vendor (absolute store path) so a
            # GPU-less CI runner renders via llvmpipe instead of a missing driver.
            export F3D_EGL_VENDOR="${pkgs.mesa}/share/glvnd/egl_vendor.d/50_mesa.json"
          '' + builtins.readFile ./scripts/scad.sh;
        };

        # Each project's source is scoped to its own subtree, so a project's STL
        # only rebuilds when ITS files change (not when any repo file changes).
        projectSrc = name: ./projects + "/${name}";

        # Optional per-project metadata. [[parts]] entries add per-part
        # artifacts; [[checks]] and [[sweeps]] drive `nix flake check`.
        projectMeta = name:
          let f = ./projects + "/${name}/project.toml";
          in if builtins.pathExists f then builtins.fromTOML (builtins.readFile f) else { };

        formatDefines = defines:
          lib.concatMapStringsSep " " (d: "-D ${lib.escapeShellArg d}") defines;

        # Per-project STL+3MF derivation (both exports are headless-safe — no
        # GL/display/xvfb; only PNG rendering needs a GL context, which the
        # build sandbox lacks, so the gallery SITE is built outside Nix by
        # `scad site`). Each non-render_only [[parts]] entry additionally
        # yields <name>-<part>.stl/.3mf built with that part's -D defines.
        mkProject = name:
          let
            parts = builtins.filter (p: !(p.render_only or false))
              ((projectMeta name).parts or [ ]);
            partName = p:
              if builtins.match "[a-z0-9-]+" (p.name or "") != null then p.name
              else throw "project ${name}: invalid [[parts]] name '${p.name or "<missing>"}'";
            partDefines = p:
              formatDefines (p.defines or [ "part=\"${partName p}\"" ]);
            exportCmds = file: defines: ''
              openscad --backend=Manifold --hardwarnings --enable=predictible-output \
                --export-format=binstl ${defines} \
                -o "$out/${file}.stl" ${projectSrc name}/${name}.scad
              openscad --backend=Manifold --hardwarnings --enable=lazy-union \
                --enable=predictible-output ${defines} \
                -o "$out/${file}.3mf" ${projectSrc name}/${name}.scad
            '';
          in
          pkgs.runCommand "scad-${name}"
            {
              nativeBuildInputs = [ pkgs.openscad-unstable ];
              OPENSCADPATH = openscadLibs;
            } ''
            export HOME="$TMPDIR"
            mkdir -p "$out"
            ${exportCmds name ""}
            ${lib.concatMapStringsSep "\n"
              (p: exportCmds "${name}-${partName p}" (partDefines p))
              parts}
          '';

        # Auto-discover projects/<name>/ that contain <name>/<name>.scad.
        projectNames =
          if builtins.pathExists ./projects then
            builtins.attrNames (lib.filterAttrs
              (n: t: t == "directory"
                && builtins.match "[a-z0-9-]+" n != null
                && builtins.pathExists (./projects + "/${n}/${n}.scad"))
              (builtins.readDir ./projects))
          else [ ];

        projectPackages = lib.genAttrs projectNames mkProject;

        # All artifacts in one directory — `nix build` output, and the staging
        # area CI uploads to the rolling "latest" GitHub release.
        gallery = pkgs.runCommand "cadastrophe-gallery" { } ''
          mkdir -p "$out"
          ${lib.concatMapStringsSep "\n"
            (n: ''cp ${projectPackages.${n}}/*.stl ${projectPackages.${n}}/*.3mf "$out/"'')
            projectNames}
        '';

        geometryChecks = lib.mapAttrs'
          (name: drv:
            let
              meta = projectMeta name;
              defaultBed = meta.print.max_bed or null;
              bedFlag = spec:
                let b = spec.max_bed or defaultBed;
                in if b == null then ""
                   else "--max-bed ${toString (builtins.elemAt b 0)}x${toString (builtins.elemAt b 1)}x${toString (builtins.elemAt b 2)}";
              checkFlags = spec:
                lib.concatStringsSep " " (lib.filter (s: s != "") [
                  "--strict"
                  (if spec ? expect_bodies then "--expect-bodies ${toString spec.expect_bodies}" else "")
                  (if spec ? expect_euler then "--expect-euler ${toString spec.expect_euler}" else "")
                  (if (spec.expect_z0 or false) then "--expect-z0" else "")
                  (if spec ? overhang_deg then "--overhang-deg ${toString spec.overhang_deg}" else "")
                  (if spec ? max_overhang_area then "--max-overhang-area ${toString spec.max_overhang_area}" else "")
                  (bedFlag spec)
                ]);
              parts = builtins.filter (p: !(p.render_only or false)) (meta.parts or [ ]);
              checks = meta.checks or [ ];
              sweeps = meta.sweeps or [ ];
              runSingleCheck = label: defines: spec:
                let
                  safeLabel = lib.replaceStrings [ "/" " " "[" "]" "=" ] [ "_" "_" "_" "_" "_" ] label;
                  defStr = formatDefines defines;
                in
                if (spec.expect_empty or false) then ''
                  err="$TMPDIR/${safeLabel}.err"
                  stl="$TMPDIR/${safeLabel}.stl"
                  rm -f "$stl"
                  openscad --backend=Manifold --hardwarnings --enable=predictible-output \
                    --export-format=binstl ${defStr} \
                    -o "$stl" ${projectSrc name}/${name}.scad 2>"$err" || true
                  if [ -s "$stl" ]; then
                    echo "FAIL ${label}: expected empty geometry, but mesh was produced" >&2
                    exit 1
                  fi
                  grep -q "Current top level object is empty" "$err" || {
                    cat "$err" >&2
                    exit 1
                  }
                '' else ''
                  stl="$TMPDIR/${safeLabel}.stl"
                  openscad --backend=Manifold --hardwarnings --enable=predictible-output \
                    --export-format=binstl ${defStr} \
                    -o "$stl" ${projectSrc name}/${name}.scad
                  python3 ${./scripts/geometry_report.py} "$stl" ${checkFlags spec}
                '';
              sweepValToDefine = var: val:
                if builtins.isString val then "${var}=\"${val}\"" else "${var}=${toString val}";
            in
            lib.nameValuePair "geometry-${name}"
              (pkgs.runCommand "check-${name}"
                {
                  nativeBuildInputs = [ pkgs.openscad-unstable pythonEnv ];
                  OPENSCADPATH = openscadLibs;
                } ''
                export HOME="$TMPDIR"
                python3 ${./scripts/project_meta.py} ${projectSrc name} --check
                for f in ${drv}/*.stl; do
                  python3 ${./scripts/geometry_report.py} "$f" --strict
                done
                ${lib.concatMapStringsSep "\n"
                  (p: runSingleCheck "part-${p.name}" (p.defines or [ "part=\"${p.name}\"" ]) p)
                  parts}
                ${lib.concatMapStringsSep "\n"
                  (c: runSingleCheck "check-${c.name}" (c.defines or [ ]) c)
                  checks}
                ${lib.concatMapStringsSep "\n"
                  (sw: lib.concatMapStringsSep "\n"
                    (val: runSingleCheck "sweep-${sw.name}-${toString val}"
                      ((sw.defines or [ ]) ++ [ (sweepValToDefine sw.var val) ]) sw)
                    sw.values)
                  sweeps}
                touch "$out"
              ''))
          projectPackages;
      in
      {
        packages = projectPackages // {
          default = gallery;
          inherit gallery scad;
        };

        checks = geometryChecks // {
          python-tests = pkgs.runCommand "cadastrophe-python-tests"
            {
              nativeBuildInputs = [
                pythonEnv
                pkgs.openscad-unstable
                pkgs.imagemagick
                pkgs.git
                pkgs.coreutils
                pkgs.gawk
              ];
              OPENSCADPATH = openscadLibs;
            } ''
            export HOME="$TMPDIR"
            cp -r ${self} "$TMPDIR/repo"
            chmod -R u+w "$TMPDIR/repo"
            cd "$TMPDIR/repo"
            python3 -m unittest discover -s tests -v
            touch "$out"
          '';

          readme-index = pkgs.runCommand "cadastrophe-readme-index"
            {
              nativeBuildInputs = [ scad ];
            } ''
            cd ${self}
            scad index --check
            touch "$out"
          '';
        };

        apps.default = {
          type = "app";
          program = "${scad}/bin/scad";
          meta.description = "scad CLI for CADastrophe";
        };

        formatter = pkgs.nixfmt;

        devShells = rec {
          default = pkgs.mkShell {
            packages = [ scad pkgs.openscad-unstable pythonEnv pkgs.imagemagick pkgs.ruff pkgs.nodejs_24 pkgs.pnpm ];
            OPENSCADPATH = openscadLibs;
            shellHook = ''
              echo "CADastrophe dev shell — OpenSCAD $(openscad --version 2>&1 | head -1)"
              echo "Tools: scad {inspect,render,verify,check,sweep,diff,build,docs,validate,index,site,slice,list}  ·  openscad  ·  BOSL2 + cadastrophe on OPENSCADPATH"
            '';
          };

          slicer = pkgs.mkShell {
            inputsFrom = [ default ];
            packages = [ pkgs.prusa-slicer ];
          };
        };
      });
}
