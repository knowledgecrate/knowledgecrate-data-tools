import { useEffect } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Clock3, EyeOff, Lock, Server, Sparkles, Trash2, Upload, Wand2, Zap } from "lucide-react";
import { useApp } from "@/lib/app-context";
import { SearchBox } from "@/components/SearchBox";
import { ToolCard } from "@/components/ToolCard";
import { CATEGORY_ICON, CATEGORY_TINT } from "@/components/icons";
import { Faq } from "@/components/Faq";
import { setPageSeo } from "@/lib/seo";
import { cn } from "@/lib/cn";
import guideList from "@/content/guides-list.json";
import { keptFor } from "@/lib/plans";

// Built-in questions, shown while no homepage questions are published in Admin
const defaultFaqs = (free: number, pro: number | null | undefined) => [
  { q: "Is KnowledgeCrate free?", a: "Yes. Guests can run a couple of file jobs per day; a free account raises the daily limit. Browser-based tools (JSON, XML, text and developer tools) are unlimited." },
  { q: "What happens to my files?", a: `Files are processed on KnowledgeCrate's own server in an isolated worker, never sent to third parties, and deleted automatically ${keptFor(free)} after processing${pro && pro !== free ? `, or ${keptFor(pro)} after processing on Pro` : ""}. You can delete them sooner with one click. Their names are erased at the same time: all that stays is a record of which tool ran, the file sizes and the time.` },
  { q: "Do you look at my documents?", a: "No. Processing is automated. We don't read, index, sell or train anything on your files, and analytics never include file names or contents." },
  { q: "Which tools work without uploading?", a: "Anything marked “runs in your browser”: JSON, XML (except XSD validation), text, Base64, URL, hashing, UUID, timestamps and image dimensions. Your data never leaves your device." },
  { q: "Can I upload medical, financial or other sensitive records?", a: "Please don't upload protected health information or other regulated data. KnowledgeCrate is a general-purpose utility, not a HIPAA business associate." },
];

export default function Home() {
  const { catalogue, site } = useApp();
  useEffect(() => setPageSeo("/"), []);
  const popular = catalogue.tools.filter((t) => t.popular).slice(0, 8);
  const recent = [...catalogue.tools].filter((t) => t.added_at).sort((a, b) => (b.added_at! > a.added_at! ? 1 : -1)).slice(0, 4);
  const recentList = recent.length ? recent : catalogue.tools.slice(-4);
  const count = (slug: string) => catalogue.tools.filter((t) => t.category === slug).length;
  const retention = site?.limits.retention_minutes ?? 60;

  return (
    <div>
      {/* Hero */}
      <section className="relative overflow-hidden">
        <div aria-hidden="true" className="pointer-events-none absolute inset-0">
          <div className="absolute -top-40 left-1/2 h-[520px] w-[820px] -translate-x-1/2 rounded-full bg-gradient-to-tr from-fuchsia-600/30 via-violet-600/25 to-cyan-500/25 blur-3xl" />
          <div className="absolute inset-0 bg-[linear-gradient(rgba(255,255,255,.03)_1px,transparent_1px),linear-gradient(90deg,rgba(255,255,255,.03)_1px,transparent_1px)] bg-[size:48px_48px] [mask-image:radial-gradient(ellipse_at_center,black_30%,transparent_75%)]" />
        </div>
        <div className="relative mx-auto max-w-4xl px-4 pb-16 pt-20 text-center sm:pt-28">
          <span className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-3 py-1 text-xs font-medium text-zinc-300">
            <Sparkles className="h-3.5 w-3.5 text-neon-lime" /> {catalogue.tools.length} tools · no sign-up needed
          </span>
          <h1 className="mt-6 font-display text-4xl font-bold leading-[1.05] tracking-tight sm:text-6xl lg:text-7xl">
            Every file tool.<br /><span className="animate-shimmer bg-kc-gradient bg-[length:200%_auto] bg-clip-text text-transparent">Zero chaos.</span>
          </h1>
          <p className="mx-auto mt-6 max-w-2xl text-lg text-zinc-400">
            Merge PDFs, squash images, convert Office docs, prettify JSON and XML, all in one crate. Fast, free, and your files self-destruct after {retention} minutes.
          </p>
          <div className="mx-auto mt-8 max-w-xl"><SearchBox large /></div>
          <div className="mt-6 flex flex-wrap justify-center gap-2 text-sm">
            {["merge-pdf", "compress-pdf", "word-to-pdf", "json-formatter", "compress-image"].map((s) => {
              const t = catalogue.tools.find((x) => x.slug === s);
              return t ? <Link key={s} to={t.path} className="rounded-full border border-white/10 bg-white/5 px-3 py-1 text-zinc-300 hover:border-white/25 hover:text-white">{t.name}</Link> : null;
            })}
          </div>
        </div>
      </section>

      {site?.announcements.map((a) => (
        <div key={a.id} className="mx-auto mb-6 max-w-7xl px-4"><div className="rounded-xl border border-cyan-400/30 bg-cyan-400/10 px-4 py-2 text-center text-sm text-cyan-100">{a.message}</div></div>
      ))}

      {/* Popular */}
      <section className="mx-auto max-w-7xl px-4" aria-labelledby="popular">
        <div className="mb-6 flex items-end justify-between">
          <h2 id="popular" className="font-display text-2xl font-bold sm:text-3xl">🔥 Most popular</h2>
          <Link to="/tools" className="flex items-center gap-1 text-sm text-neon-cyan hover:underline">All tools <ArrowRight className="h-4 w-4" /></Link>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{popular.map((t) => <ToolCard key={t.slug} tool={t} />)}</div>
        <Link to="/workflows" className="mt-6 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-neon-cyan/25 bg-neon-cyan/5 px-5 py-4 hover:bg-neon-cyan/10">
          <span><span className="font-semibold text-white">New: Workflows.</span>{" "}
            <span className="text-zinc-300">Chain tools into one run, like watermark → page numbers → password, or resize → WebP for a batch of photos.</span></span>
          <span className="flex items-center gap-1 text-sm font-medium text-neon-cyan">Build a workflow <ArrowRight className="h-4 w-4" /></span>
        </Link>
      </section>

      {/* Categories */}
      <section className="mx-auto mt-20 max-w-7xl px-4" aria-labelledby="cats">
        <h2 id="cats" className="mb-6 font-display text-2xl font-bold sm:text-3xl">Pick your crate</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {catalogue.categories.map((c) => {
            const Icon = CATEGORY_ICON[c.slug];
            return (
              <Link key={c.slug} to={`/${c.slug}`} className="group relative overflow-hidden rounded-2xl border border-white/10 bg-white/[0.03] p-6 transition-all hover:-translate-y-1 hover:border-white/25">
                <div className={cn("absolute -right-6 -top-6 h-28 w-28 rounded-full bg-gradient-to-br opacity-60 blur-2xl transition-opacity group-hover:opacity-100", CATEGORY_TINT[c.slug])} />
                {Icon && <Icon className={cn("relative h-8 w-8", CATEGORY_TINT[c.slug]?.split(" ").pop())} aria-hidden="true" />}
                <h3 className="relative mt-4 font-display text-lg font-semibold">{c.name}</h3>
                <p className="relative mt-1 text-sm text-zinc-400">{c.description}</p>
                <p className="relative mt-3 text-xs font-medium text-mute">{count(c.slug)} tools →</p>
              </Link>
            );
          })}
        </div>
      </section>

      {/* Recently added */}
      <section className="mx-auto mt-20 max-w-7xl px-4" aria-labelledby="recent">
        <h2 id="recent" className="mb-6 font-display text-2xl font-bold sm:text-3xl">✨ Fresh drops</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{recentList.map((t) => <ToolCard key={t.slug} tool={t} />)}</div>
      </section>

      {/* Guides */}
      <section className="mx-auto mt-20 max-w-7xl px-4" aria-labelledby="guides">
        <div className="mb-6 flex items-end justify-between">
          <h2 id="guides" className="font-display text-2xl font-bold sm:text-3xl">📘 Guides</h2>
          <Link to="/guides" className="flex items-center gap-1 text-sm text-neon-cyan hover:underline">All guides <ArrowRight className="h-4 w-4" /></Link>
        </div>
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {guideList.slice(0, 6).map((g) => (
            <li key={g.path}><Link to={g.path} className="block h-full rounded-2xl border border-white/10 bg-white/[0.03] px-4 py-3 text-zinc-200 hover:border-neon-cyan/50 hover:text-white">{g.title}</Link></li>
          ))}
        </ul>
      </section>

      {/* How it works */}
      <section className="mx-auto mt-24 max-w-7xl px-4" aria-labelledby="how">
        <h2 id="how" className="text-center font-display text-3xl font-bold sm:text-4xl">Three taps. Done.</h2>
        <div className="mt-10 grid gap-6 md:grid-cols-3">
          {[
            { icon: Upload, t: "Drop it", d: "Drag files in or paste text. Browser tools never upload anything." },
            { icon: Wand2, t: "Tweak it", d: "Pick pages, quality, format, or password. Sensible defaults included." },
            { icon: Zap, t: "Grab it", d: "Download the result. Refresh-proof: your job keeps running if you reload." },
          ].map((s, i) => (
            <div key={s.t} className="relative rounded-2xl border border-white/10 bg-white/[0.03] p-6">
              <span aria-hidden="true" data-n={`0${i + 1}`} className="absolute right-5 top-4 font-display text-5xl font-bold text-white/5 before:content-[attr(data-n)]" />
              <s.icon className="h-7 w-7 text-neon-cyan" aria-hidden="true" />
              <h3 className="mt-4 font-display text-xl font-semibold">{s.t}</h3>
              <p className="mt-2 text-sm text-zinc-400">{s.d}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Security */}
      <section className="mx-auto mt-24 max-w-7xl px-4" aria-labelledby="sec">
        <div className="overflow-hidden rounded-3xl border border-white/10 bg-gradient-to-br from-violet-600/15 via-ink-900 to-cyan-600/10 p-8 sm:p-12">
          <h2 id="sec" className="font-display text-3xl font-bold sm:text-4xl">Private by default. <span className="text-zinc-400">Not as an upsell.</span></h2>
          <div className="mt-8 grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
            {[
              { icon: Server, t: "Self-hosted", d: "Processed on our own server. No third-party processing APIs." },
              { icon: Trash2, t: `Auto-delete in ${retention} min`, d: "Inputs are wiped after processing; results after the retention window." },
              { icon: Lock, t: "Locked-down workers", d: "Isolated, non-root, no internet, with strict CPU, memory and time limits." },
              { icon: EyeOff, t: "No creepy tracking", d: "Analytics are opt-in and never include file names, contents or emails." },
            ].map((f) => (
              <div key={f.t}><f.icon className="h-6 w-6 text-neon-lime" aria-hidden="true" /><h3 className="mt-3 font-semibold">{f.t}</h3><p className="mt-1 text-sm text-zinc-400">{f.d}</p></div>
            ))}
          </div>
          <Link to="/security" className="mt-8 inline-flex items-center gap-1 text-sm font-medium text-neon-cyan hover:underline"><Clock3 className="h-4 w-4" />How we protect your files</Link>
        </div>
      </section>

      {/* FAQ */}
      <section className="mx-auto mt-24 max-w-3xl px-4" aria-labelledby="faq">
        <h2 id="faq" className="mb-6 text-center font-display text-3xl font-bold">FAQ</h2>
        <Faq items={site?.faqs.length ? site.faqs : defaultFaqs(retention, site?.limits.pro_retention_minutes)} />
      </section>
    </div>
  );
}
