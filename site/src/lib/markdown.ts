/**
 * Markdown rendering for project READMEs (GFM, links to sibling docs on GitHub) and OpenSCAD highlighting for the
 * source of a part. The design system draws the code, the tables and the links.
 */
import { unified } from "@astrojs/markdown-remark";
import { rehypeFireproof } from "@fireproofed/design/rehype";
import { fireproof, highlighter, listing } from "@fireproofed/design/shiki";
import { createHighlighter } from "shiki";

type HastNode = {
  type: string;
  tagName?: string;
  properties?: Record<string, unknown>;
  children?: HastNode[];
};

const shiki = await createHighlighter({ themes: [fireproof], langs: ["openscad", "sh"] });
const highlight = highlighter(shiki);

/** Links to the docs beside a README work on GitHub only, so they go there. */
function rehypeSiblingDocs(options: { name: string; repo: string | null }) {
  const walk = (node: HastNode) => {
    const href = node.properties?.href;
    if (node.tagName === "a" && node.properties && typeof href === "string" && options.repo) {
      const project = (kind: string) => `https://github.com/${options.repo}/${kind}/main/projects/${options.name}`;
      if (/^[A-Za-z0-9._/-]+\.md$/.test(href)) node.properties.href = `${project("blob")}/${href}`;
      else if (href === "docs/" || href === "docs") node.properties.href = `${project("tree")}/docs`;
    }
    for (const kid of node.children ?? []) walk(kid);
  };
  return (tree: HastNode) => walk(tree);
}

export async function renderReadme(raw: string, name: string, repo: string | null): Promise<string> {
  const lines = raw.split(/\r?\n/);
  if (lines[0]?.startsWith("# ")) lines.shift();
  const body = lines.join("\n").trim();
  if (!body) return "";
  const renderer = await unified({
    // READMEs stand under an `<h2>`, so theirs start a level lower.
    rehypePlugins: [
      [rehypeSiblingDocs, { name, repo }],
      [rehypeFireproof, { highlight, level: 3 }],
    ],
    smartypants: true,
  }).createRenderer({ syntaxHighlight: false });
  return (await renderer.render(body)).code;
}

/** The `<pre>` of a listing, for inside the code component of the design system. */
export function highlightScad(code: string, file: string): string {
  return shiki.codeToHtml(code.replace(/\n$/, ""), {
    lang: "openscad",
    theme: "fireproof",
    transformers: [listing(file)],
  });
}
