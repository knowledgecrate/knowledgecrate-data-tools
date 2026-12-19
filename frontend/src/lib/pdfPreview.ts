// In-browser PDF page previews with pdf.js. The file is read locally; nothing is uploaded
// until the user starts the job. pdf.js is loaded lazily so other pages stay small.
import type { PDFDocumentProxy } from "pdfjs-dist";

export type PdfDoc = { numPages: number; doc: PDFDocumentProxy };

let lib: Promise<typeof import("pdfjs-dist")> | null = null;

function loadLib() {
  if (!lib) {
    lib = Promise.all([
      import("pdfjs-dist"),
      import("pdfjs-dist/build/pdf.worker.min.mjs?worker"),
    ]).then(([pdfjs, W]) => {
      // Bundled as a same-origin worker (CSP worker-src 'self').
      pdfjs.GlobalWorkerOptions.workerPort = new W.default();
      return pdfjs;
    });
  }
  return lib;
}

export class PdfPreviewError extends Error {
  constructor(public reason: "password" | "invalid") {
    super(reason === "password" ? "This PDF is password-protected, so pages can't be previewed." : "This PDF can't be previewed.");
  }
}

export async function openPdf(file: File): Promise<PdfDoc> {
  const pdfjs = await loadLib();
  const data = new Uint8Array(await file.arrayBuffer());
  try {
    const doc = await pdfjs.getDocument({ data, isEvalSupported: false, enableXfa: false, disableAutoFetch: true }).promise;
    return { numPages: doc.numPages, doc };
  } catch (e) {
    throw new PdfPreviewError((e as { name?: string })?.name === "PasswordException" ? "password" : "invalid");
  }
}

/** Render one page (1-based) into the canvas at roughly `width` CSS pixels. */
export async function renderPage(pdf: PdfDoc, pageNo: number, canvas: HTMLCanvasElement, width: number) {
  const page = await pdf.doc.getPage(pageNo);
  try {
    const base = page.getViewport({ scale: 1 });
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const viewport = page.getViewport({ scale: (width / base.width) * ratio });
    canvas.width = Math.floor(viewport.width);
    canvas.height = Math.floor(viewport.height);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    await page.render({ canvasContext: ctx, viewport }).promise;
  } finally {
    page.cleanup();
  }
}
