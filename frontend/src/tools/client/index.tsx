import type { ComponentType } from "react";
import * as J from "./json";
import * as X from "./xml";
import * as D from "./dev";
import * as T from "./text";
import * as C from "./codes";
import * as K from "./calc";

// Every client/api tool in the registry must have a component here; tools without
// one are hidden by ToolPage (never shown as an empty page).
export const CLIENT_TOOLS: Record<string, ComponentType> = {
  "json-formatter": () => <J.JsonFormatter />,
  "json-minifier": () => <J.JsonFormatter minify />,
  "json-validator": J.JsonValidator,
  "json-compare": J.JsonCompare,
  "json-sort-keys": J.JsonSortKeys,
  "json-escape": J.JsonEscape,
  "json-to-csv": J.JsonToCsv,
  "csv-to-json": J.CsvToJson,
  "json-to-xml": J.JsonToXml,
  "json-viewer": J.JsonViewer,
  "xml-formatter": () => <X.XmlFormatter />,
  "xml-minifier": () => <X.XmlFormatter minify />,
  "xml-validator": X.XmlValidator,
  "xml-to-json": X.XmlToJson,
  "xml-compare": X.XmlCompare,
  "xml-escape": X.XmlEscape,
  "xpath-query": X.XPathQuery,
  "xsd-validator": X.XsdValidator,
  "base64-encoder": D.Base64Tool,
  "url-encoder": D.UrlTool,
  "html-escape": D.HtmlEscapeTool,
  "uuid-generator": D.UuidTool,
  "hash-generator": D.HashTool,
  "timestamp-converter": D.TimestampTool,
  "image-dimensions": D.ImageDimensions,
  "text-compare": T.TextCompare,
  "word-counter": T.WordCounter,
  "line-sorter": T.LineSorter,
  "remove-duplicate-lines": T.DuplicateLines,
  "case-converter": T.CaseConverter,
  "xml-viewer": X.XmlViewer,
  "qr-code-generator": C.QrGenerator,
  "secure-qr-code": C.SecureQr,
  "barcode-generator": C.BarcodeGenerator,
  "unit-converter": K.UnitConverter,
  "cbm-calculator": K.CbmCalculator,
  "currency-converter": K.CurrencyConverter,
};
