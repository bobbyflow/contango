import Link from "next/link";
import { SiteNav, PageHeader } from "@/components/pdf-analyst/Brand";

export default function Home() {
  return (
    <>
      <SiteNav active="home" />
      <PageHeader
        eyebrow="LIVE-GROUNDED COMMODITY RESEARCH"
        meta={
          <span className="pill">
            <span className="dot" /> A2UI · Linkup · Gemini
          </span>
        }
        title={
          <>
            Your research note,{" "}
            <br className="hidden md:inline" />
            <span
              className="bg-clip-text text-transparent"
              style={{ backgroundImage: "var(--brand-gradient)" }}
            >
              pressure-tested against the live market.
            </span>
          </>
        }
        subtitle="Drop a research note. The desk pulls the live spot price and headlines, then paints an A2UI dashboard putting the report's target next to reality."
      />

      <main className="flex-1 max-w-[1320px] mx-auto px-6 py-12 w-full">
        <div className="grid md:grid-cols-2 gap-5">
          <ModeCard
            href="/fixed"
            badge="01 · LIVE DESK"
            title="The note, vs the live tape"
            bullets={[
              "Report target vs live spot, with the gap computed",
              "Live price + headlines via Linkup",
              "Forecast path, supply/demand, catalysts table",
            ]}
            cta="Open the live desk"
          />
          <ModeCard
            href="/dynamic"
            badge="02 · ASK THE DESK"
            title="Ask any follow-up"
            blurb="No pre-written layout — a second model invents the answer UI from the catalog."
            bullets={[
              "Pick any of the 21 catalog components, in any combination",
              "Stat · LineChart · DataTable, chosen on the fly",
            ]}
            cta="Open the dynamic desk"
          />
        </div>
      </main>

      <footer className="border-t border-[var(--line)] py-6 mt-10">
        <div className="max-w-[1320px] mx-auto px-6 text-xs text-[var(--muted)] text-center">
          Live data: <span className="text-[var(--ink-2)]">Linkup</span> ·
          Generative UI:{" "}
          <span className="text-[var(--ink-2)]">CopilotKit A2UI</span> ·
          Reasoning: <span className="text-[var(--ink-2)]">Gemini</span>
        </div>
      </footer>
    </>
  );
}

function ModeCard({
  href,
  badge,
  title,
  blurb,
  bullets,
  cta,
}: {
  href: string;
  badge: string;
  title: string;
  blurb?: string;
  bullets: string[];
  cta: string;
}) {
  return (
    <Link
      href={href}
      className="group surface p-7 hover:border-[var(--lilac)] transition relative overflow-hidden"
    >
      <div className="absolute -top-20 -right-20 w-[260px] h-[260px] rounded-full brand-gradient-soft opacity-0 group-hover:opacity-100 transition-opacity" />
      <div className="relative">
        <span className="mono text-[11px] uppercase tracking-[0.14em] text-[var(--muted-2)]">
          {badge}
        </span>
        <h3 className="text-[24px] font-semibold tracking-tight mt-2">
          {title}
        </h3>
        {blurb && (
          <p className="mt-3 text-[var(--muted)] leading-relaxed text-[15px]">
            {blurb}
          </p>
        )}
        <ul className="mt-5 space-y-2">
          {bullets.map((b) => (
            <li
              key={b}
              className="flex items-start gap-2.5 text-[13.5px] text-[var(--ink-2)]"
            >
              <span className="mt-2 w-1.5 h-1.5 rounded-full bg-[var(--lilac)] flex-none" />
              <span>{b}</span>
            </li>
          ))}
        </ul>
        <span className="mt-6 inline-flex items-center gap-2 text-sm font-medium text-[var(--ink)] group-hover:text-[var(--ink)] transition mono">
          {cta} <span aria-hidden>→</span>
        </span>
      </div>
    </Link>
  );
}
