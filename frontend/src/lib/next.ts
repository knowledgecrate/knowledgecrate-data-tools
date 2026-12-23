/** Where to go after signing in: the ?next= value, only if it is a page on this site ("/x"; never
 *  "//host", "/\host" or a full address, which would send people to another site). */
export function safeNext(n: string | null | undefined): string {
  return n && /^\/(?![/\\])/.test(n) && !/[\u0000-\u001f]/.test(n) ? n : "/account";
}
