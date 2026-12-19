// Password-protected QR codes. The message is encrypted in the browser (PBKDF2-SHA256, 600,000
// rounds -> AES-256-GCM) and the QR holds a link whose #fragment carries salt, IV and ciphertext.
// Browsers never send the #fragment to a server, and nothing is stored: without the password the
// QR is unreadable, and a forgotten password cannot be recovered by anyone.
export const ITERATIONS = 600_000;
export const PREFIX = "v1";
export const OPEN_URL = "https://knowledgecrate.in/q";
export const MAX_SECRET_CHARS = 1000;

const b64u = (b: Uint8Array) => btoa(String.fromCharCode(...b)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
function unb64u(s: string): Uint8Array {
  if (!/^[A-Za-z0-9_-]*$/.test(s)) throw new Error("bad encoding");
  const bin = atob(s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4));
  return Uint8Array.from(bin, (c) => c.charCodeAt(0));
}

async function key(subtle: SubtleCrypto, password: string, salt: Uint8Array, iterations: number) {
  const base = await subtle.importKey("raw", new TextEncoder().encode(password), "PBKDF2", false, ["deriveKey"]);
  return subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt, iterations }, base, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
}

type Crypto = { subtle: SubtleCrypto; getRandomValues: <T extends Uint8Array>(a: T) => T };

/** Returns the fragment ("v1.salt.iv.ct"); the QR encodes OPEN_URL + "#" + fragment. */
export async function seal(message: string, password: string, c: Crypto = globalThis.crypto, iterations = ITERATIONS): Promise<string> {
  if (!password) throw new Error("Enter a password.");
  const salt = c.getRandomValues(new Uint8Array(16));
  const iv = c.getRandomValues(new Uint8Array(12));
  const k = await key(c.subtle, password, salt, iterations);
  const ct = new Uint8Array(await c.subtle.encrypt({ name: "AES-GCM", iv }, k, new TextEncoder().encode(message)));
  return [PREFIX, b64u(salt), b64u(iv), b64u(ct)].join(".");
}

export class WrongPassword extends Error {}

export async function open(fragment: string, password: string, c: Pick<Crypto, "subtle"> = globalThis.crypto, iterations = ITERATIONS): Promise<string> {
  const parts = fragment.replace(/^#/, "").split(".");
  if (parts.length !== 4 || parts[0] !== PREFIX) throw new Error("This is not a KnowledgeCrate secure QR link, or it is incomplete.");
  let salt: Uint8Array, iv: Uint8Array, ct: Uint8Array;
  try { [salt, iv, ct] = parts.slice(1).map(unb64u); } catch { throw new Error("This link is damaged."); }
  if (salt.length !== 16 || iv.length !== 12 || ct.length < 17) throw new Error("This link is damaged.");
  const k = await key(c.subtle, password, salt, iterations);
  try {
    return new TextDecoder().decode(await c.subtle.decrypt({ name: "AES-GCM", iv }, k, ct));
  } catch {
    throw new WrongPassword("Wrong password, or the code was changed.");
  }
}
