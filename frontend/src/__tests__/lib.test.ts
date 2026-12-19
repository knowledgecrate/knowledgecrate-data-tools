import { describe, expect, it } from "vitest";
import { jsonDiff, parseJson, sortKeys, escapeJsonString, unescapeJsonString } from "../lib/json";
import { csvToJson, jsonToCsv, parseCsv } from "../lib/csv";
import { lineDiff } from "../lib/diff";
import { b64decode, b64encode, cases, dedupeLines, sortLines, stats, htmlEscape } from "../lib/text";
import { escapeXml, formatXml, jsonToXml, parseXml, unescapeXml, xmlToJson } from "../lib/xml";
import catalogue from "../catalogue.json";
import { CLIENT_TOOLS } from "../tools/client";

describe("json", () => {
  it("reports error position", () => {
    const r = parseJson('{"a":1,}');
    expect(r.ok).toBe(false);
  });
  it("sorts keys recursively", () => {
    expect(JSON.stringify(sortKeys({ b: 1, a: { d: 1, c: 2 } }))).toBe('{"a":{"c":2,"d":1},"b":1}');
  });
  it("diffs", () => {
    const d = jsonDiff({ a: 1, b: [1] }, { a: 2, b: [1, 2], c: 1 });
    expect(d.map((x) => x.kind).sort()).toEqual(["added", "added", "changed"]);
  });
  it("escapes round-trip", () => {
    const s = 'a "b"\n\tc';
    expect(unescapeJsonString(escapeJsonString(s))).toBe(s);
  });
});

describe("csv", () => {
  it("parses quotes and newlines", () => {
    expect(parseCsv('a,b\n"x, y","he said ""hi"""\n')).toEqual([["a", "b"], ["x, y", 'he said "hi"']]);
  });
  it("neutralises formula injection", () => {
    expect(jsonToCsv([{ f: "=1+1" }])).toBe("f\n'=1+1");
  });
  it("infers types", () => {
    expect(csvToJson("n,b\n1,true")).toEqual([{ n: 1, b: true }]);
  });
});

describe("diff & text", () => {
  it("line diff", () => {
    const d = lineDiff("a\nb\nc", "a\nx\nc");
    expect(d.filter((l) => l.kind !== "same").map((l) => l.kind)).toEqual(["del", "add"]);
  });
  it("base64 unicode round-trip", () => {
    expect(b64decode(b64encode("नमस्ते 👋"))).toBe("नमस्ते 👋");
  });
  it("cases", () => {
    expect(cases.snake("Hello World fooBar")).toBe("hello_world_foo_bar");
    expect(cases.camel("hello world")).toBe("helloWorld");
  });
  it("dedupe & sort", () => {
    expect(dedupeLines("a\nb\na").text).toBe("a\nb");
    expect(sortLines("b\na\nC", "az")).toBe("a\nb\nC");
  });
  it("stats", () => expect(stats("one two\nthree").words).toBe(3));
  it("html escape", () => expect(htmlEscape("<a href='x'>")).toBe("&lt;a href=&#39;x&#39;&gt;"));
});

describe("xml", () => {
  it("rejects DOCTYPE (XXE)", () => {
    expect(parseXml('<!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><x>&e;</x>').ok).toBe(false);
  });
  it("formats and converts", () => {
    const r = parseXml('<a x="1"><b>t</b><b>u</b></a>');
    expect(r.ok).toBe(true);
    if (r.ok) {
      expect(formatXml(r.doc)).toBe('<a x="1">\n  <b>t</b>\n  <b>u</b>\n</a>');
      expect(xmlToJson(r.doc.documentElement)).toEqual({ "@x": "1", b: ["t", "u"] });
    }
  });
  it("json to xml escapes", () => {
    expect(jsonToXml({ a: "<&>" })).toContain("<a>&lt;&amp;&gt;</a>");
  });
  it("escape round-trip", () => expect(unescapeXml(escapeXml(`<"'&>`))).toBe(`<"'&>`));
});

describe("catalogue", () => {
  it("every client/api tool has a component", () => {
    const missing = catalogue.tools.filter((t) => t.mode !== "job" && !(t.slug in CLIENT_TOOLS)).map((t) => t.slug);
    expect(missing).toEqual([]);
  });
});
