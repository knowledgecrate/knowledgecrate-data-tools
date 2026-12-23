import { useEffect, useMemo, useRef, useState } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { ChevronDown, Menu, X, UserRound } from "lucide-react";
import { buildMenu, type MenuGroup } from "@/lib/menu";
import { Logo } from "./Logo";
import { SearchBox } from "./SearchBox";
import { useApp } from "@/lib/app-context";
import { buttonVariants } from "./ui/button";
import { cn } from "@/lib/cn";

export function Header() {
  const { catalogue, me, site } = useApp();
  const pricing = !!site?.plans?.pricing_page_enabled;
  const [open, setOpen] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const menu = useMemo(() => buildMenu(catalogue), [catalogue]);
  const loc = useLocation();
  useEffect(() => { setOpenId(null); setOpen(false); }, [loc.pathname]);
  const isAdmin = !!me && me.permissions.length > 0;
  return (
    <header className="sticky top-0 z-50 border-b border-white/5 bg-ink-950/70 backdrop-blur-xl">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-2 focus:rounded-lg focus:bg-white focus:px-3 focus:py-1 focus:text-ink-950">Skip to content</a>
      <div className="mx-auto flex h-16 max-w-7xl items-center gap-4 px-4">
        <Logo />
        <nav className="ml-2 hidden items-center gap-0.5 lg:flex" aria-label="Main">
          {menu.map((g) => <MenuButton key={g.id} group={g} open={openId === g.id} setOpen={(v) => setOpenId((cur) => (v ? g.id : cur === g.id ? null : cur))} />)}
          <NavLink to="/workflows"
            className={({ isActive }) => cn("whitespace-nowrap rounded-lg px-2.5 py-1.5 text-sm font-medium text-neon-cyan hover:bg-white/5", isActive && "bg-white/10")}>
            Workflows
          </NavLink>
        </nav>
        <div className="ml-auto hidden w-64 min-w-[10rem] shrink md:block lg:hidden xl:block"><SearchBox /></div>
        <div className="hidden items-center gap-2 md:flex lg:ml-auto xl:ml-0">
          {pricing && <Link to="/pricing" className={buttonVariants({ variant: "ghost", size: "sm" })}>Pricing</Link>}
          {me ? (
            <>
              {isAdmin && <Link to="/admin" className={buttonVariants({ variant: "ghost", size: "sm" })}>Admin</Link>}
              <Link to="/account" className={buttonVariants({ variant: "secondary", size: "sm" })}><UserRound className="h-4 w-4" />Account</Link>
            </>
          ) : (
            <>
              <Link to="/login" className={buttonVariants({ variant: "ghost", size: "sm" })}>Log in</Link>
              <Link to="/register" className={buttonVariants({ size: "sm" })}>Sign up free</Link>
            </>
          )}
        </div>
        <button className="ml-auto rounded-lg p-2 hover:bg-white/10 md:hidden" aria-label={open ? "Close menu" : "Open menu"} aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </div>
      {open && (
        <div className="border-t border-white/5 px-4 pb-4 md:hidden">
          <div className="py-3"><SearchBox /></div>
          <nav className="space-y-1" aria-label="Mobile">
            {menu.map((g) => (
              <details key={g.id} className="group rounded-lg">
                <summary className="flex cursor-pointer list-none items-center justify-between rounded-lg px-3 py-2 text-sm font-medium hover:bg-white/5">
                  {g.label}<ChevronDown className="h-4 w-4 transition group-open:rotate-180" aria-hidden="true" />
                </summary>
                <div className="space-y-3 px-3 pb-2 pt-1">
                  {g.lists.map((l) => (
                    <div key={l.label}>
                      {g.lists.length > 1 && <Link to={l.to} onClick={() => setOpen(false)} className="block py-1 text-xs font-semibold uppercase tracking-wide text-mute hover:text-white">{l.label}</Link>}
                      <ul className="grid grid-cols-1 gap-0.5 sm:grid-cols-2">
                        {l.tools.map((t) => <li key={t.slug}><Link to={t.path} onClick={() => setOpen(false)} className="block rounded-md px-2 py-1.5 text-sm text-zinc-300 hover:bg-white/5 hover:text-white">{t.name}</Link></li>)}
                      </ul>
                    </div>
                  ))}
                </div>
              </details>
            ))}
            <div className="grid grid-cols-2 gap-1 border-t border-white/5 pt-2">
              <Link to="/workflows" onClick={() => setOpen(false)} className="rounded-lg px-3 py-2 text-sm font-medium text-neon-cyan hover:bg-white/5">Workflows</Link>
              <Link to="/tools" onClick={() => setOpen(false)} className="rounded-lg px-3 py-2 text-sm hover:bg-white/5">All tools</Link>
              {pricing && <Link to="/pricing" onClick={() => setOpen(false)} className="rounded-lg px-3 py-2 text-sm hover:bg-white/5">Pricing</Link>}
              <Link to={me ? "/account" : "/login"} onClick={() => setOpen(false)} className="rounded-lg px-3 py-2 text-sm font-semibold text-neon-cyan hover:bg-white/5">{me ? "Account" : "Log in / Sign up"}</Link>
            </div>
          </nav>
        </div>
      )}
    </header>
  );
}

const COLS = ["", "grid-cols-1", "grid-cols-2", "grid-cols-3", "grid-cols-4", "grid-cols-5"];

/** A top-menu group: a button that opens a panel of tool links (click, Enter/Space or hover; Escape, a click
 *  elsewhere or moving focus away closes it). */
function MenuButton({ group, open, setOpen }: { group: MenuGroup; open: boolean; setOpen: (v: boolean) => void }) {
  const wrap = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const timer = useRef<number>();
  const later = (v: boolean, ms: number) => { window.clearTimeout(timer.current); timer.current = window.setTimeout(() => setOpen(v), ms); };
  useEffect(() => () => window.clearTimeout(timer.current), []);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!wrap.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open, setOpen]);
  const id = `menu-${group.id}`;
  const single = group.lists.length === 1;
  const total = group.lists.reduce((n, l) => n + l.tools.length, 0);
  return (
    <div ref={wrap} onMouseEnter={() => later(true, 80)} onMouseLeave={() => later(false, 200)}
      onKeyDown={(e) => { if (e.key === "Escape" && open) { e.stopPropagation(); setOpen(false); btn.current?.focus(); } }}
      onBlur={(e) => { if (!wrap.current?.contains(e.relatedTarget as Node)) setOpen(false); }}>
      <button ref={btn} type="button" aria-expanded={open} aria-controls={id} onClick={() => { window.clearTimeout(timer.current); setOpen(!open); }}
        className={cn("flex items-center gap-1 whitespace-nowrap rounded-lg px-2.5 py-1.5 text-sm text-zinc-300 hover:bg-white/5 hover:text-white", open && "bg-white/10 text-white")}>
        {group.label}<ChevronDown className={cn("h-3.5 w-3.5 transition", open && "rotate-180")} aria-hidden="true" />
      </button>
      {open && (
        <div id={id} className="absolute inset-x-0 top-full border-b border-white/10 bg-ink-950 shadow-2xl">
          <div className={cn("mx-auto grid max-w-7xl gap-x-8 gap-y-6 px-4 py-6",
            COLS[Math.min(group.lists.length, 5)])}>
            {group.lists.map((l) => (
              <div key={l.label} className="min-w-0">
                <Link to={l.to} className="mb-2 block text-xs font-semibold uppercase tracking-wide text-mute hover:text-white">{single ? `All ${l.label}` : l.label}</Link>
                <ul className={cn("grid gap-0.5", single && (total > 12 ? "grid-cols-4" : "grid-cols-3"))}>
                  {l.tools.map((t) => (
                    <li key={t.slug}><Link to={t.path} className="block truncate rounded-md px-2 py-1.5 text-sm text-zinc-300 hover:bg-white/5 hover:text-white">{t.name}</Link></li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
          <div className="mx-auto max-w-7xl px-4 pb-4"><Link to="/tools" className="text-sm text-neon-cyan hover:underline">Browse all tools</Link></div>
        </div>
      )}
    </div>
  );
}
