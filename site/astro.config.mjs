// @ts-check
import { copyFileSync, createReadStream, existsSync, mkdirSync, readFileSync, statSync } from "node:fs";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig, fontProviders } from "astro/config";
import sitemap from "@astrojs/sitemap";

const repo = fileURLToPath(new URL("../", import.meta.url));
const manifestPath = fileURLToPath(new URL("./.generated/manifest.json", import.meta.url));
const rawBase = process.env.SITE_BASE ?? "/CADastrophe";
const base = rawBase === "/" ? "/" : `/${rawBase.replace(/^\/+|\/+$/g, "")}`;
const fonts = "./src/assets/fonts";
const serif = "./node_modules/@fontsource-variable/source-serif-4/files";

/** @type {Record<string, string>} */
const MIME = {
  ".png": "image/png",
  ".webp": "image/webp",
  ".stl": "model/stl",
  ".3mf": "model/3mf",
};

/**
 * Serves project output images and STL/3MF models from `../projects/<name>/output/`
 * during `astro dev`, and copies only the manifest-referenced assets into `_site/`
 * on `astro build`.
 * @returns {import('astro').AstroIntegration}
 */
function cadastropheAssets() {
  return {
    name: "cadastrophe:assets",
    hooks: {
      "astro:server:setup": ({ server }) => {
        server.middlewares.use((req, res, next) => {
          const rawUrl = decodeURIComponent((req.url ?? "").split("?")[0] ?? "");
          const stripped =
            base !== "/" && rawUrl.startsWith(`${base}/`) ? rawUrl.slice(base.length + 1) : rawUrl.replace(/^\/+/, "");
          const m = /^([a-z0-9-]+)\/(img|models)\/([^/]+)$/.exec(stripped);
          if (!m) return next();
          const [, name, , file] = m;
          if (!name || !file || file.includes("..")) return next();
          const target = normalize(join(repo, "projects", name, "output", file));
          if (!existsSync(target) || !statSync(target).isFile()) return next();
          const size = statSync(target).size;
          res.writeHead(200, {
            "Content-Type": MIME[extname(target).toLowerCase()] ?? "application/octet-stream",
            "Content-Length": size,
          });
          createReadStream(target).pipe(res);
        });
      },
      "astro:build:done": ({ dir }) => {
        if (!existsSync(manifestPath)) {
          console.warn(`cadastrophe:assets: manifest missing at ${manifestPath}`);
          return;
        }
        const manifest = JSON.parse(readFileSync(manifestPath, "utf-8"));
        const outRoot = fileURLToPath(dir);
        for (const proj of manifest.projects ?? []) {
          const outdir = join(repo, "projects", proj.name, "output");
          const imgDst = join(outRoot, proj.name, "img");
          const modelDst = join(outRoot, proj.name, "models");
          /** @param {string} file */
          const copyImg = (file) => {
            const src = join(outdir, file);
            if (!existsSync(src)) return;
            mkdirSync(imgDst, { recursive: true });
            copyFileSync(src, join(imgDst, file));
          };
          /** @param {string} file */
          const copyModel = (file) => {
            const src = join(outdir, file);
            if (!existsSync(src)) return;
            mkdirSync(modelDst, { recursive: true });
            copyFileSync(src, join(modelDst, file));
          };
          const bodies = [proj.primary, ...(proj.secondaryParts ?? [])].filter(Boolean);
          for (const b of bodies) {
            for (const img of b.images ?? []) {
              copyImg(img.localFile);
              if (img.thumbFile && img.thumbFile !== img.localFile) copyImg(img.thumbFile);
            }
            if (b.modelFile ?? b.stlFile) copyModel(b.modelFile ?? b.stlFile);
            if (!manifest.repo) {
              const allDl = [b.downloads?.primary, ...(b.downloads?.secondary ?? [])].filter(Boolean);
              for (const dl of allDl) copyModel(dl.localFile);
            }
          }
          for (const v of proj.assemblyViews ?? []) {
            if (v.modelFile) copyModel(v.modelFile);
            for (const img of v.images ?? []) {
              copyImg(img.localFile);
              if (img.thumbFile && img.thumbFile !== img.localFile) copyImg(img.thumbFile);
            }
          }
          if (proj.ogImageFile) copyImg(proj.ogImageFile);
        }
      },
    },
  };
}

export default defineConfig({
  site: "https://nickolaj-jepsen.github.io",
  base,
  outDir: "../_site",
  trailingSlash: "always",
  build: { format: "directory" },
  devToolbar: { enabled: false },
  integrations: [cadastropheAssets(), sitemap()],
  fonts: [
    {
      provider: fontProviders.local(),
      name: "Source Serif 4",
      cssVariable: "--serif",
      fallbacks: ["Georgia", "serif"],
      display: "optional",
      options: {
        variants: [
          {
            src: [`${serif}/source-serif-4-latin-opsz-normal.woff2`],
            weight: "200 900",
            style: "normal",
          },
          {
            src: [`${serif}/source-serif-4-latin-opsz-italic.woff2`],
            weight: "200 900",
            style: "italic",
          },
        ],
      },
    },
    {
      provider: fontProviders.local(),
      name: "Hack",
      cssVariable: "--mono",
      fallbacks: ["ui-monospace", "DejaVu Sans Mono", "Menlo", "monospace"],
      display: "optional",
      options: {
        variants: [
          { src: [`${fonts}/hack-regular.woff2`], weight: "400", style: "normal" },
          { src: [`${fonts}/hack-bold.woff2`], weight: "700", style: "normal" },
        ],
      },
    },
  ],
});
