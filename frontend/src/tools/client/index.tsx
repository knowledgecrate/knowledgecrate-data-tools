import { createElement, lazy, type ComponentType } from "react";

// Each group is its own download, so a tool page doesn't load the other tools. scripts/prerender.mjs reads
// the group names below to preload the right one.
const group = <M extends Record<string, unknown>>(load: () => Promise<M>) =>
  (name: Extract<keyof M, string>, props: Record<string, unknown> = {}): ComponentType => lazy(async () => {
    const Tool = (await load())[name] as ComponentType<Record<string, unknown>>;
    return { default: () => createElement(Tool, props) };
  });
const json = group(() => import("./json"));
const xml = group(() => import("./xml"));
const dev = group(() => import("./dev"));
const text = group(() => import("./text"));
const codes = group(() => import("./codes"));
const calc = group(() => import("./calc"));
const draw = group(() => import("./draw"));

// Every client/api tool in the registry must have a component here; tools without
// one are hidden by ToolPage (never shown as an empty page).
export const CLIENT_TOOLS: Record<string, ComponentType> = {
  "json-formatter": json("JsonFormatter"),
  "json-minifier": json("JsonFormatter", { minify: true }),
  "json-validator": json("JsonValidator"),
  "json-compare": json("JsonCompare"),
  "json-sort-keys": json("JsonSortKeys"),
  "json-escape": json("JsonEscape"),
  "json-to-csv": json("JsonToCsv"),
  "csv-to-json": json("CsvToJson"),
  "json-to-xml": json("JsonToXml"),
  "json-viewer": json("JsonViewer"),
  "xml-formatter": xml("XmlFormatter"),
  "xml-minifier": xml("XmlFormatter", { minify: true }),
  "xml-validator": xml("XmlValidator"),
  "xml-to-json": xml("XmlToJson"),
  "xml-compare": xml("XmlCompare"),
  "xml-escape": xml("XmlEscape"),
  "xpath-query": xml("XPathQuery"),
  "xsd-validator": xml("XsdValidator"),
  "base64-encoder": dev("Base64Tool"),
  "url-encoder": dev("UrlTool"),
  "html-escape": dev("HtmlEscapeTool"),
  "uuid-generator": dev("UuidTool"),
  "hash-generator": dev("HashTool"),
  "timestamp-converter": dev("TimestampTool"),
  "image-dimensions": dev("ImageDimensions"),
  "text-compare": text("TextCompare"),
  "word-counter": text("WordCounter"),
  "line-sorter": text("LineSorter"),
  "remove-duplicate-lines": text("DuplicateLines"),
  "case-converter": text("CaseConverter"),
  "xml-viewer": xml("XmlViewer"),
  "qr-code-generator": codes("QrGenerator"),
  "secure-qr-code": codes("SecureQr"),
  "barcode-generator": codes("BarcodeGenerator"),
  "unit-converter": calc("UnitConverter"),
  "cbm-calculator": calc("CbmCalculator"),
  "currency-converter": calc("CurrencyConverter"),
  "sign-pdf": draw("SignPdf"),
  "add-text-to-image": draw("AddTextToImage"),
};
