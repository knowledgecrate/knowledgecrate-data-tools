import { Link } from "react-router-dom";
export function Logo() {
  return (
    <Link to="/" className="group flex items-center gap-2" aria-label="KnowledgeCrate home">
      <svg viewBox="0 0 64 64" className="h-8 w-8 transition-transform group-hover:rotate-12" aria-hidden="true">
        <defs><linearGradient id="kcg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#f472b6" /><stop offset=".5" stopColor="#a78bfa" /><stop offset="1" stopColor="#22d3ee" /></linearGradient></defs>
        <path d="M14 22 32 12l18 10v20L32 52 14 42z" fill="none" stroke="url(#kcg)" strokeWidth="4" strokeLinejoin="round" />
        <path d="M14 22l18 10 18-10M32 32v20" fill="none" stroke="url(#kcg)" strokeWidth="4" strokeLinejoin="round" />
      </svg>
      <span className="font-display text-lg font-bold tracking-tight">Knowledge<span className="bg-kc-gradient bg-clip-text text-transparent">Crate</span></span>
    </Link>
  );
}
