import { useEffect } from "react";
import { Link } from "react-router-dom";
import { setPageSeo } from "@/lib/seo";
export default function NotFound() {
  useEffect(() => setPageSeo("/404"), []);
  return (
    <div className="mx-auto max-w-xl px-4 py-32 text-center">
      <p className="font-display text-7xl font-bold bg-kc-gradient bg-clip-text text-transparent">404</p>
      <h1 className="mt-4 font-display text-2xl font-semibold">This crate is empty.</h1>
      <p className="mt-2 text-zinc-400">The page you're looking for doesn't exist or the tool isn't available.</p>
      <Link to="/" className="mt-6 inline-block text-neon-cyan hover:underline">Back home</Link>
    </div>
  );
}
