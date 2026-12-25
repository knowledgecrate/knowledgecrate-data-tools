import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { Markdown, parseMarkdown } from "@/lib/markdown";
import guides from "@/content/guides.json";

const html = (s: string) => renderToStaticMarkup(<Markdown source={s} />);

describe("Markdown", () => {
  it("reads headings, numbered and bulleted lists, tables and code", () => {
    const src = "## Steps\n\n1. Open **it**.\n2. Press `Go`.\n\n- a\n- b\n\n| Need | Setting |\n|---|---|\n| KB limit | Target |\n\n```\nline 1\n\nline 3\n```\n\nEnd.";
    expect(parseMarkdown(src).map((b) => b.kind)).toEqual(["h2", "ol", "ul", "table", "code", "p"]);
    const out = html(src);
    expect(out).toContain("<ol><li>Open <strong>it</strong>.</li><li>Press <code");
    expect(out).toContain('<th scope="col">Need</th>');
    expect(out).toContain("<td>KB limit</td>");
    expect(out).toContain("line 1\n\nline 3</code></pre>"); // blank lines stay inside a code block
  });

  it("never renders raw HTML and keeps unsafe links out", () => {
    const out = html('<script>alert(1)</script>\n\n[x](javascript:alert(1)) and `<b>`\n\n```\n<img src=x onerror=alert(1)>\n```');
    expect(out).not.toContain("<script>");
    expect(out).not.toContain("<img");
    expect(out).not.toContain("<b>");
    expect(out).toContain('href="#"');
  });

  it("keeps markup inside code as text", () => {
    expect(html("Use `**not bold**` here")).toContain("<code");
    expect(html("Use `**not bold**` here")).not.toContain("<strong>");
  });

  it("renders every guide with real block structure", () => {
    for (const g of guides.guides) {
      const blocks = parseMarkdown(g.body_markdown);
      expect(blocks.some((b) => b.kind === "h2"), g.slug).toBe(true);
      expect(blocks.filter((b) => b.kind === "p").every((b) => !("text" in b) || !b.text.includes("```")), g.slug).toBe(true);
    }
  });
});
