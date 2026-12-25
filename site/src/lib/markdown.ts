/**
 * Markdown rendering for project READMEs (GFM, Shiki, scrollable tables, GitHub link
 * rewriting for sibling docs) and OpenSCAD highlighting for the source of a part.
 */
import { unified } from "@astrojs/markdown-remark";
import { createHighlighter } from "shiki";
import { fireproof, listing } from "@fireproofed/design/shiki";

type HastNode = {
  type: string;
  tagName?: string;
  properties?: Record<string, unknown>;
  children?: HastNode[];
  value?: string;
};

function rehypeProjectReadme(options: { name: string; repo: string | null }) {
  const walk = (node: HastNode) => {
    if (node.type === "element") {
      const props = (node.properties ??= {});
      // READMEs render under `<h2>Notes</h2>`, so shift nested headings down one level.
      if (node.tagName === "h2") node.tagName = "h3";
      else if (node.tagName === "h3") node.tagName = "h4";
      else if (node.tagName === "h4") node.tagName = "h5";
      else if (node.tagName === "h5") node.tagName = "h6";
      if (node.tagName === "a" && typeof props.href === "string" && options.repo) {
        const target = props.href;
        if (/^[A-Za-z0-9._/-]+\.md$/.test(target)) {
          props.href = `https://github.com/${options.repo}/blob/main/projects/${options.name}/${target}`;
        } else if (target === "docs/" || target === "docs") {
          props.href = `https://github.com/${options.repo}/tree/main/projects/${options.name}/docs`;
        }
      }
      if (node.tagName === "pre") {
        props.tabIndex = 0;
        props.role = "group";
        props.ariaLabel = "Code";
      }
      if (node.tagName === "table") {
        const table = { ...node };
        node.tagName = "div";
        node.properties = { className: ["fp-table"], tabIndex: 0, role: "group", ariaLabel: "Table" };
        node.children = [table];
        for (const kid of table.children ?? []) walk(kid);
        return;
      }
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
    rehypePlugins: [[rehypeProjectReadme, { name, repo }]],
    smartypants: true,
  }).createRenderer({
    syntaxHighlight: "shiki",
    shikiConfig: { theme: fireproof },
  });
  return (await renderer.render(body)).code;
}

let scadHighlighter: ReturnType<typeof createHighlighter> | undefined;

/** The `<pre>` of a listing, for inside the code component of the design system. */
export async function highlightScad(code: string, file: string): Promise<string> {
  scadHighlighter ??= createHighlighter({ themes: [fireproof], langs: ["openscad"] });
  const highlighter = await scadHighlighter;
  return highlighter.codeToHtml(code.replace(/\n$/, ""), {
    lang: "openscad",
    theme: "fireproof",
    transformers: [listing(file)],
  });
}
