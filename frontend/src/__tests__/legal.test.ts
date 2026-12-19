import { describe, expect, it } from "vitest";
import { htmlToMarkdown } from "@/lib/htmlToMarkdown";

describe("built-in legal text to Markdown", () => {
  it("keeps headings, paragraphs, lists, bold and links in the site's Markdown", () => {
    const el = document.createElement("div");
    el.innerHTML = `<h2>1. The   service</h2><p>Files are <strong>deleted</strong> after <em>60</em> minutes. See <a href="/privacy">the policy</a>.</p>
      <ul><li>No <strong>unlawful</strong> content.</li><li>Email <a href="mailto:a@b.in">a@b.in</a></li></ul><ol><li>one</li></ol><p> </p>`;
    expect(htmlToMarkdown(el)).toBe(
      "## 1. The service\n\nFiles are **deleted** after 60 minutes. See [the policy](/privacy).\n\n- No **unlawful** content.\n- Email [a@b.in](mailto:a@b.in)\n\n- one\n");
  });
});
