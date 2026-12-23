// Email automation helpers: mail server settings for common providers (pure, tested).

export type Provider = { host: string; name: string; help: string } | { unsupported: string; name: string };

const GOOGLE = {
  host: "imap.gmail.com", name: "Gmail",
  help: "Turn on 2-Step Verification for your Google account, then create an app password at myaccount.google.com/apppasswords and paste it here. IMAP is on by default.",
};
const ZOHO_HELP = "In Zoho Mail settings, make sure IMAP access is on. If you use two-factor sign-in, create an application-specific password and paste it here.";
const MICROSOFT = {
  name: "Outlook / Hotmail",
  unsupported: "Microsoft doesn't allow app passwords for mailboxes like Outlook.com, Hotmail and Live, so they can't be connected. You can forward the emails you want processed to a mailbox from another provider and connect that one.",
};

const BY_DOMAIN: Record<string, Provider> = {
  "gmail.com": GOOGLE, "googlemail.com": GOOGLE,
  "yahoo.com": { host: "imap.mail.yahoo.com", name: "Yahoo Mail", help: "In your Yahoo account security settings, generate an app password and paste it here." },
  "yahoo.co.in": { host: "imap.mail.yahoo.com", name: "Yahoo Mail", help: "In your Yahoo account security settings, generate an app password and paste it here." },
  "ymail.com": { host: "imap.mail.yahoo.com", name: "Yahoo Mail", help: "In your Yahoo account security settings, generate an app password and paste it here." },
  "zoho.com": { host: "imap.zoho.com", name: "Zoho Mail", help: ZOHO_HELP },
  "zohomail.com": { host: "imap.zoho.com", name: "Zoho Mail", help: ZOHO_HELP },
  "zoho.in": { host: "imap.zoho.in", name: "Zoho Mail (India)", help: ZOHO_HELP },
  "zohomail.in": { host: "imap.zoho.in", name: "Zoho Mail (India)", help: ZOHO_HELP },
  "icloud.com": { host: "imap.mail.me.com", name: "iCloud Mail", help: "At account.apple.com, create an app-specific password and paste it here. The user name is your iCloud address." },
  "me.com": { host: "imap.mail.me.com", name: "iCloud Mail", help: "At account.apple.com, create an app-specific password and paste it here. The user name is your iCloud address." },
  "fastmail.com": { host: "imap.fastmail.com", name: "Fastmail", help: "In Fastmail settings → Privacy & Security, create an app password with IMAP access and paste it here." },
  "aol.com": { host: "imap.aol.com", name: "AOL Mail", help: "In your AOL account security settings, generate an app password and paste it here." },
  "outlook.com": MICROSOFT, "hotmail.com": MICROSOFT, "live.com": MICROSOFT, "msn.com": MICROSOFT, "outlook.in": MICROSOFT,
};

/** The provider for an email address, or null for other domains (the user types the server). */
export function providerFor(address: string): Provider | null {
  const domain = address.trim().toLowerCase().split("@")[1] ?? "";
  return BY_DOMAIN[domain] ?? null;
}

/** "a, b ,,c" → ["a", "b", "c"]: the words a rule looks for. */
export function ruleTerms(s: string): string[] {
  return s.split(",").map((t) => t.trim().replace(/\s+/g, " ")).filter(Boolean);
}

/** Plain words for what a rule matches. */
export function describeRule(r: { from_contains: string; subject_contains: string }): string {
  const f = ruleTerms(r.from_contains), s = ruleTerms(r.subject_contains);
  const parts = [f.length ? `from ${f.map((t) => `"${t}"`).join(" or ")}` : "", s.length ? `subject has ${s.map((t) => `"${t}"`).join(" or ")}` : ""].filter(Boolean);
  return parts.length ? `Emails ${parts.join(" and ")}` : "Every new email";
}
