import { useState } from "react";
import { Link, NavLink } from "react-router-dom";
import { Menu, X, UserRound } from "lucide-react";
import { Logo } from "./Logo";
import { SearchBox } from "./SearchBox";
import { useApp } from "@/lib/app-context";
import { buttonVariants } from "./ui/button";
import { cn } from "@/lib/cn";

export function Header() {
  const { catalogue, me, site } = useApp();
  const pricing = !!site?.plans?.pricing_page_enabled;
  const [open, setOpen] = useState(false);
  const isAdmin = !!me && me.permissions.length > 0;
  return (
    <header className="sticky top-0 z-50 border-b border-white/5 bg-ink-950/70 backdrop-blur-xl">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-2 focus:rounded-lg focus:bg-white focus:px-3 focus:py-1 focus:text-ink-950">Skip to content</a>
      <div className="mx-auto flex h-16 max-w-7xl items-center gap-4 px-4">
        <Logo />
        <nav className="ml-2 hidden items-center gap-0.5 lg:flex" aria-label="Tool categories">
          {/* Nine categories don't fit beside the search box on laptop screens: show more as the width allows,
              with "All tools" covering the rest. */}
          <NavLink to="/workflows"
            className={({ isActive }) => cn("whitespace-nowrap rounded-lg px-2 py-1.5 text-sm font-medium text-neon-cyan hover:bg-white/5", isActive && "bg-white/10")}>
            Workflows
          </NavLink>
          {catalogue.categories.map((c, i) => (
            <NavLink key={c.slug} to={`/${c.slug}`}
              className={({ isActive }) => cn("whitespace-nowrap rounded-lg px-2 py-1.5 text-sm text-zinc-300 hover:bg-white/5 hover:text-white",
                i >= 6 ? "hidden 2xl:block" : i >= 5 ? "hidden xl:block" : "", isActive && "bg-white/10 text-white")}>
              {c.name.replace(" tools", "").replace(" & text", "")}
            </NavLink>
          ))}
          {catalogue.categories.length > 5 && (
            <NavLink to="/tools" end className={({ isActive }) => cn("whitespace-nowrap rounded-lg px-2 py-1.5 text-sm text-zinc-300 hover:bg-white/5 hover:text-white 2xl:hidden", isActive && "bg-white/10 text-white")}>
              All tools
            </NavLink>
          )}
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
          <nav className="grid grid-cols-2 gap-1" aria-label="Mobile">
            {catalogue.categories.map((c) => (
              <Link key={c.slug} to={`/${c.slug}`} onClick={() => setOpen(false)} className="rounded-lg px-3 py-2 text-sm hover:bg-white/5">{c.name}</Link>
            ))}
            <Link to="/workflows" onClick={() => setOpen(false)} className="rounded-lg px-3 py-2 text-sm font-medium text-neon-cyan hover:bg-white/5">Workflows</Link>
            {pricing && <Link to="/pricing" onClick={() => setOpen(false)} className="rounded-lg px-3 py-2 text-sm hover:bg-white/5">Pricing</Link>}
            <Link to={me ? "/account" : "/login"} onClick={() => setOpen(false)} className="rounded-lg px-3 py-2 text-sm font-semibold text-neon-cyan hover:bg-white/5">{me ? "Account" : "Log in / Sign up"}</Link>
          </nav>
        </div>
      )}
    </header>
  );
}
