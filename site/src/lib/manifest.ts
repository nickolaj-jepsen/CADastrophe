/**
 * Typed access to `site/.generated/manifest.json` (produced by `scripts/site_assets.py`)
 * plus repo-relative URL helpers respecting `base` (e.g. `/CADastrophe/`).
 */
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

export interface BuiltFrom {
  sha: string;
  short: string;
  date: string;
}

export interface Download {
  label: string;
  url: string;
  file: string;
  localFile: string;
  size: string;
}

export interface SplitDownloads {
  primary: Download | null;
  secondary: Download[];
}

export interface ViewImage {
  view: string;
  src: string;
  localFile: string;
  thumb?: string;
  thumbFile?: string;
}

export interface MeshStats {
  bbox: string;
  volume: string;
  triangles: string;
  watertight: boolean;
  estMass?: string;
  estMassMaterial?: string;
}

export interface Artifact {
  label: string;
  stl: string;
  stlFile: string;
  model?: string;
  modelFile?: string;
  maxBed?: number[] | null;
  downloads: SplitDownloads;
  images: ViewImage[];
  stats: MeshStats | null;
  /** Separate solids in the file: more than one means a combined file. */
  bodies: number;
}

export interface AssemblyView {
  label: string;
  images: ViewImage[];
  /** Coloured 3MF for the 3D viewer; not a download. */
  modelFile: string | null;
}

export interface Stage {
  id: string;
  label: string;
  kind: "assembly" | "plate" | "part";
  images: ViewImage[];
  stl: string | null;
  model?: string | null;
  maxBed?: number[] | null;
  stats?: MeshStats | null;
  downloads?: SplitDownloads;
}

export interface Param {
  group: string | null;
  name: string;
  value: string;
  comment: string;
}

export interface TocItem {
  id: string;
  label: string;
}

export interface BomItem {
  name: string;
  qty?: number;
  spec?: string;
  link?: string;
}

export interface ProjectLink {
  label: string;
  url: string;
}

export interface PrintSettings {
  material?: string;
  layer_height_mm?: number;
  infill?: string | number;
  infill_pattern?: string;
  walls?: number;
  supports?: boolean;
  brim?: "none" | "outer" | "inner" | "both";
  brim_mm?: number;
  orientation?: string;
  notes?: string;
  max_bed?: number[];
}

export interface Facts {
  dimensions: string | null;
  volume: string | null;
  est_mass?: string | null;
  est_mass_material?: string | null;
  triangles: string | null;
  material: string | null;
  supports: boolean | null;
  layer_height_mm: number | null;
  walls: number | null;
  infill: string | number | null;
  watertight: "yes" | "no" | "unknown";
  printed: boolean;
}

export interface Project {
  name: string;
  title: string;
  description: string;
  status: "wip" | "released";
  printed: boolean;
  tags: string[];
  print: PrintSettings;
  bom: BomItem[];
  links: ProjectLink[];
  hero: { src: string; alt: string };
  ogImage?: string;
  ogImageFile?: string;
  facts: Facts;
  specSummary: string[];
  searchText: string;
  primary: Artifact;
  secondaryParts: Artifact[];
  assemblyViews: AssemblyView[];
  stages: Stage[];
  params: Param[];
  toc: TocItem[];
  hasReadme: boolean;
  scadLines: number;
}

export interface Manifest {
  siteTitle: string;
  repo: string | null;
  builtFrom: BuiltFrom | null;
  projects: Project[];
}

const SITE_ROOT = existsSync(join(process.cwd(), ".generated", "manifest.json"))
  ? process.cwd()
  : existsSync(join(process.cwd(), "site", ".generated", "manifest.json"))
    ? join(process.cwd(), "site")
    : fileURLToPath(new URL("../../", import.meta.url));
const REPO_ROOT = join(SITE_ROOT, "..");
const MANIFEST_PATH = join(SITE_ROOT, ".generated", "manifest.json");

export const BASE = import.meta.env.BASE_URL.replace(/\/$/, "");

/** Build a site-root-aware URL (e.g. `href("ebrake-bracket/")` -> `/CADastrophe/ebrake-bracket/`). */
export function href(path = ""): string {
  const clean = path.replace(/^\/+/, "");
  return `${BASE}/${clean}`;
}

export function projectHref(name: string): string {
  return href(`${name}/`);
}

export function projectAsset(name: string, relPath: string): string {
  return href(`${name}/${relPath.replace(/^\/+/, "")}`);
}

export function downloadUrl(name: string, dl: Download): string {
  return /^[a-z][a-z+.-]*:/i.test(dl.url) ? dl.url : projectAsset(name, dl.url);
}

let cached: Manifest | null = null;

export function loadManifest(): Manifest {
  if (cached) return cached;
  if (!existsSync(MANIFEST_PATH)) {
    throw new Error(`Missing manifest at ${MANIFEST_PATH}. Run \`scad site\` or \`python3 scripts/site_assets.py\`.`);
  }
  cached = JSON.parse(readFileSync(MANIFEST_PATH, "utf-8")) as Manifest;
  return cached;
}

export function readProjectReadme(name: string): string {
  const p = join(REPO_ROOT, "projects", name, "README.md");
  return existsSync(p) ? readFileSync(p, "utf-8") : "";
}

export function readProjectScad(name: string): string {
  const p = join(REPO_ROOT, "projects", name, `${name}.scad`);
  return existsSync(p) ? readFileSync(p, "utf-8") : "";
}
