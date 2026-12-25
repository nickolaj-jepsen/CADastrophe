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

  outputs =
    {
      self,
      nixpkgs,
      flake-utils,
      bosl2,
    }:
    flake-utils.lib.eachDefaultSystem (
      system:
      let
        pkgs = nixpkgs.legacyPackages.${system};
        lib = pkgs.lib;

        # Python with the geometry-report deps (scipy/networkx are REQUIRED for
        # the disconnected-body count and ConvexHull bed stability; trimesh alone
        # cannot split meshes). HTML/site generation lives in `site/` (Astro).
        pythonEnv = pkgs.python3.withPackages (p: [
          p.trimesh
          p.scipy
          p.networkx
        ]);

        # Copy the whole scripts/ directory as one store path so sibling Python
        # imports (project_meta, geometry_report, mesh_diag, ...) always resolve.
        scriptsDir = ./scripts;

        # Symlink farm so `include <BOSL2/std.scad>` and
        # `include <cadastrophe/fdm.scad>` both resolve via OPENSCADPATH.
        openscadLibs = pkgs.runCommand "openscad-libs" { } ''
          mkdir -p "$out"
          ln -s ${bosl2} "$out/BOSL2"
          ln -s ${./lib/cadastrophe} "$out/cadastrophe"
        '';

        # The `scad` CLI: a thin shellcheck-checked wrapper delegating to
        # scripts/scad_cli.py, preferring live $ROOT/scripts during local dev.
        scad = pkgs.writeShellApplication {
          name = "scad";
          derivationArgs.LC_ALL = "C.UTF-8";
          runtimeInputs = [
            pkgs.openscad-unstable
            pythonEnv
            pkgs.imagemagick
            pkgs.coreutils
            pkgs.git
            pkgs.gawk
            pkgs.f3d # gallery thumbnails (PBR + SSAO) from the built STLs
            pkgs.mesa # libEGL_mesa.so + llvmpipe: GPU-free EGL render in CI
            pkgs.xvfb-run # GLX-under-Xvfb fallback when EGL is unavailable
            pkgs.nodejs_24 # Astro gallery frontend in site/
            pkgs.pnpm
          ];
          text = ''
            export OPENSCADPATH="${openscadLibs}"
            # Pin glvnd to Mesa's software EGL vendor (absolute store path) so a
            # GPU-less CI runner renders via llvmpipe instead of a missing driver.
            export F3D_EGL_VENDOR="${pkgs.mesa}/share/glvnd/egl_vendor.d/50_mesa.json"

            # Locate repo root so local edits to lib/ and scripts/ take effect
            # without rebuilding the dev shell.
            root="$PWD"
            while [ "$root" != "/" ]; do
              if [ -e "$root/flake.nix" ] && [ -d "$root/projects" ]; then
                break
              fi
              root="$(dirname "$root")"
            done
            if [ -f "$root/scripts/scad_cli.py" ]; then
              export SCAD_LIB="$root/scripts"
            else
              export SCAD_LIB="${scriptsDir}"
            fi
            if [ -d "$root/lib" ]; then
              export OPENSCADPATH="$root/lib:$OPENSCADPATH"
            fi

            exec python3 "$SCAD_LIB/scad_cli.py" "$@"
          '';
        };

        # Each project's source is scoped to its own subtree, so a project's STL
        # only rebuilds when ITS files change (not when any repo file changes).
        projectSrc = name: ./projects + "/${name}";

        # Optional per-project metadata. [[parts]] entries add per-part
        # artifacts; [[checks]] and [[sweeps]] drive `nix flake check`.
        projectMeta =
          name:
          let
            f = ./projects + "/${name}/project.toml";
          in
          if builtins.pathExists f then builtins.fromTOML (builtins.readFile f) else { };

        formatDefines = defines: lib.concatMapStringsSep " " (d: "-D ${lib.escapeShellArg d}") defines;

        # Per-project STL+3MF derivation (both exports are headless-safe — no
        # GL/display/xvfb; only PNG rendering needs a GL context, which the
        # build sandbox lacks, so the gallery SITE is built outside Nix by
        # `scad site`). Each non-render_only [[parts]] entry additionally
        # yields <name>-<part>.stl/.3mf built with that part's -D defines.
        mkProject =
          name:
          let
            parts = builtins.filter (p: !(p.render_only or false)) ((projectMeta name).parts or [ ]);
            partName =
              p:
              if builtins.match "[a-z0-9-]+" (p.name or "") != null then
                p.name
              else
                throw "project ${name}: invalid [[parts]] name '${p.name or "<missing>"}'";
            partDefines = p: formatDefines (p.defines or [ "part=\"${partName p}\"" ]);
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
            }
            ''
              export HOME="$TMPDIR"
              mkdir -p "$out"
              ${exportCmds name ""}
              ${lib.concatMapStringsSep "\n" (p: exportCmds "${name}-${partName p}" (partDefines p)) parts}
            '';

        # Auto-discover projects/<name>/ that contain <name>/<name>.scad.
        projectNames =
          if builtins.pathExists ./projects then
            builtins.attrNames (
              lib.filterAttrs (
                n: t:
                t == "directory"
                && builtins.match "[a-z0-9-]+" n != null
                && builtins.pathExists (./projects + "/${n}/${n}.scad")
              ) (builtins.readDir ./projects)
            )
          else
            [ ];

        projectPackages = lib.genAttrs projectNames mkProject;

        # All artifacts in one directory — `nix build` output, and the staging
        # area CI uploads to the rolling "latest" GitHub release.
        gallery = pkgs.runCommand "cadastrophe-gallery" { } ''
          mkdir -p "$out"
          ${lib.concatMapStringsSep "\n" (
            n: ''cp ${projectPackages.${n}}/*.stl ${projectPackages.${n}}/*.3mf "$out/"''
          ) projectNames}
        '';

        # Reuse the shared Python check runner so `nix flake check` and
        # `scad check` execute identical logic, reusing pre-built STLs from drv.
        geometryChecks = lib.mapAttrs' (
          name: drv:
          lib.nameValuePair "geometry-${name}" (
            pkgs.runCommand "check-${name}"
              {
                nativeBuildInputs = [
                  pkgs.openscad-unstable
                  pythonEnv
                ];
                OPENSCADPATH = openscadLibs;
              }
              ''
                export HOME="$TMPDIR"
                python3 ${scriptsDir}/scad_check.py ${projectSrc name} --name ${name} --prebuilt-dir ${drv}
                touch "$out"
              ''
          )
        ) projectPackages;
      in
      {
        packages = projectPackages // {
          default = gallery;
          inherit gallery scad;
        };

        checks = geometryChecks // {
          python-tests =
            pkgs.runCommand "cadastrophe-python-tests"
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
              }
              ''
                export HOME="$TMPDIR"
                cp -r ${self} "$TMPDIR/repo"
                chmod -R u+w "$TMPDIR/repo"
                cd "$TMPDIR/repo"
                python3 -m unittest discover -s tests -v
                touch "$out"
              '';

          python-lint =
            pkgs.runCommand "cadastrophe-python-lint"
              {
                nativeBuildInputs = [ pkgs.ruff ];
              }
              ''
                export RUFF_CACHE_DIR="$TMPDIR/ruff-cache"
                ruff check ${self}/scripts ${self}/tests
                touch "$out"
              '';

          nix-format =
            pkgs.runCommand "cadastrophe-nix-format"
              {
                nativeBuildInputs = [ pkgs.nixfmt ];
              }
              ''
                nixfmt --check ${./flake.nix}
                touch "$out"
              '';

          readme-index =
            pkgs.runCommand "cadastrophe-readme-index"
              {
                nativeBuildInputs = [ scad ];
              }
              ''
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
            packages = [
              scad
              pkgs.openscad-unstable
              pythonEnv
              pkgs.imagemagick
              pkgs.ruff
              pkgs.nixfmt
              pkgs.nodejs_24
              pkgs.pnpm
            ];
            OPENSCADPATH = openscadLibs;
            shellHook = ''
              echo "CADastrophe dev shell — OpenSCAD $(openscad --version 2>&1 | head -1)"
              echo "Tools: scad {inspect,render,verify,check,sweep,diff,build,docs,validate,index,site,slice,clean,list}  ·  openscad  ·  BOSL2 + cadastrophe on OPENSCADPATH"
            '';
          };

          slicer = pkgs.mkShell {
            inputsFrom = [ default ];
            packages = [ pkgs.prusa-slicer ];
          };
        };
      }
    );
}
