import Link from "next/link";
import { Logo, LogoMark } from "../components/ui/Logo";

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-gradient-to-b from-cream-50 via-cream-100 to-taupe-100/60 text-cocoa-900">
      <SiteHeader />
      <Hero />
      <WhyRoutine />
      <Features />
      <FinalCTA />
      <SiteFooter />
    </div>
  );
}

/* ------------------------------------------------------------------ Header */

function SiteHeader() {
  return (
    <header className="sticky top-0 z-30 border-b border-cream-300/60 bg-cream-50/80 backdrop-blur">
      <div className="mx-auto flex max-w-6xl items-center justify-between px-5 py-3 sm:px-8">
        <Link href="/" className="text-brand-700 hover:opacity-80">
          <Logo size={26} />
        </Link>
        <nav className="flex items-center gap-1 sm:gap-2">
          <a
            href="#why"
            className="hidden rounded-full px-3 py-1.5 text-sm text-cocoa-700 hover:text-cocoa-900 sm:inline-block"
          >
            Why ARO
          </a>
          <a
            href="#features"
            className="hidden rounded-full px-3 py-1.5 text-sm text-cocoa-700 hover:text-cocoa-900 sm:inline-block"
          >
            Features
          </a>
          <Link
            href="/login"
            className="rounded-full px-3 py-1.5 text-sm font-medium text-cocoa-700 hover:text-cocoa-900"
          >
            Sign in
          </Link>
          <Link
            href="/signup"
            className="rounded-full bg-brand-700 px-4 py-1.5 text-sm font-medium text-cream-50 shadow-sm transition hover:bg-brand-800"
          >
            Get started
          </Link>
        </nav>
      </div>
    </header>
  );
}

/* -------------------------------------------------------------------- Hero */

function Hero() {
  return (
    <section className="relative overflow-hidden">
      <DecorBlobs />
      <div className="relative mx-auto grid max-w-6xl grid-cols-1 items-center gap-12 px-5 pb-16 pt-12 sm:px-8 sm:pt-20 md:grid-cols-2 md:pb-24">
        <div className="space-y-7">
          <span className="inline-flex items-center gap-2 rounded-full border border-brand-200 bg-cream-50/80 px-3 py-1 text-xs font-medium text-brand-700 shadow-sm">
            <span className="h-1.5 w-1.5 rounded-full bg-brand-500" />
            Adaptive Routine Orchestrator
          </span>
          <h1 className="text-4xl font-semibold leading-[1.05] tracking-tight text-cocoa-900 sm:text-5xl md:text-6xl">
            The routine that{" "}
            <span className="relative inline-block">
              <span className="relative z-10">adapts</span>
              <span className="absolute inset-x-0 bottom-1 -z-0 h-3 rounded-full bg-brand-100 sm:h-4" />
            </span>{" "}
            to your life.
          </h1>
          <p className="max-w-lg text-lg leading-relaxed text-cocoa-700">
            ARO learns your rhythms, designs your day, and adjusts when life
            happens. Calm, kind, and quietly persistent — the routine that
            actually sticks.
          </p>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
            <Link
              href="/signup"
              className="inline-flex items-center justify-center gap-2 rounded-full bg-brand-700 px-6 py-3 text-sm font-semibold text-cream-50 shadow-lg shadow-brand-900/15 transition hover:bg-brand-800"
            >
              Get started — it&apos;s free
              <span aria-hidden>→</span>
            </Link>
            <Link
              href="/login"
              className="inline-flex items-center justify-center rounded-full border border-taupe-300 bg-cream-50/70 px-6 py-3 text-sm font-medium text-cocoa-700 transition hover:bg-cream-50"
            >
              I already have an account
            </Link>
          </div>
          <p className="text-xs text-cocoa-500">
            No credit card. Your data stays yours. Cancel anytime.
          </p>
        </div>
        <div className="relative">
          <PhonePreview />
        </div>
      </div>
    </section>
  );
}

function DecorBlobs() {
  return (
    <>
      <div
        aria-hidden
        className="pointer-events-none absolute -top-32 -left-24 h-80 w-80 rounded-full bg-brand-100/70 blur-3xl"
      />
      <div
        aria-hidden
        className="pointer-events-none absolute top-40 -right-24 h-96 w-96 rounded-full bg-taupe-200/50 blur-3xl"
      />
      <div
        aria-hidden
        className="pointer-events-none absolute bottom-0 left-1/3 h-64 w-64 rounded-full bg-sage-200/40 blur-3xl"
      />
    </>
  );
}

function PhonePreview() {
  return (
    <div className="relative mx-auto w-full max-w-[300px] rotate-[-3deg]">
      <div
        aria-hidden
        className="absolute -inset-6 -z-10 rounded-[3rem] bg-gradient-to-br from-brand-200/50 to-taupe-200/50 blur-2xl"
      />
      <div className="rounded-[2.5rem] border border-cocoa-900/10 bg-cocoa-900 p-2 shadow-2xl shadow-brand-900/20">
        <div className="space-y-4 rounded-[2rem] bg-gradient-to-b from-cream-50 to-cream-200 p-5">
          <div className="flex items-center justify-between text-[10px] text-cocoa-500">
            <span>Wed · 8:32 AM</span>
            <span className="text-brand-700">
              <LogoMark size={14} />
            </span>
          </div>
          <div>
            <h3 className="text-xl font-semibold text-cocoa-900">Today</h3>
            <p className="text-[11px] text-cocoa-500">
              Three things to make this day yours.
            </p>
          </div>
          <PreviewTask
            time="9:00"
            title="Deep work · paper draft"
            tag="Focus"
            tagBg="bg-brand-100"
            tagText="text-brand-700"
            done={false}
          />
          <PreviewTask
            time="12:30"
            title="Walk + sandwich"
            tag="Reset"
            tagBg="bg-sage-100"
            tagText="text-sage-700"
            done
          />
          <PreviewTask
            time="6:00"
            title="Call mom"
            tag="Connect"
            tagBg="bg-taupe-100"
            tagText="text-taupe-700"
            done={false}
          />
          <div className="mt-1 rounded-2xl border border-brand-200/70 bg-cream-50/80 p-3">
            <p className="text-[11px] font-medium text-brand-700">
              ARO noticed
            </p>
            <p className="mt-0.5 text-[11px] text-cocoa-700">
              You finish best between 9–11. Shall I protect that window
              tomorrow?
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}

function PreviewTask({
  time,
  title,
  tag,
  tagBg,
  tagText,
  done,
}: {
  time: string;
  title: string;
  tag: string;
  tagBg: string;
  tagText: string;
  done: boolean;
}) {
  return (
    <div className="flex items-center gap-3 rounded-2xl bg-cream-50 p-3 shadow-sm">
      <div
        className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full border ${
          done
            ? "border-sage-300 bg-sage-100 text-sage-700"
            : "border-taupe-300 bg-cream-50 text-cream-300"
        }`}
        aria-hidden
      >
        {done ? "✓" : ""}
      </div>
      <div className="min-w-0 flex-1">
        <div className="truncate text-[12px] font-medium text-cocoa-900">
          {title}
        </div>
        <div className="mt-0.5 flex items-center gap-2 text-[10px] text-cocoa-500">
          <span className="tabular">{time}</span>
          <span className={`rounded-full px-1.5 py-0.5 ${tagBg} ${tagText}`}>
            {tag}
          </span>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------- Why Routine */

function WhyRoutine() {
  return (
    <section id="why" className="relative px-5 py-20 sm:px-8 sm:py-28">
      <div className="mx-auto max-w-6xl">
        <div className="mx-auto max-w-2xl text-center">
          <p className="text-sm font-semibold uppercase tracking-wider text-brand-600">
            Why routine
          </p>
          <h2 className="mt-3 text-3xl font-semibold tracking-tight text-cocoa-900 sm:text-4xl">
            Small rhythms. Outsized lives.
          </h2>
          <p className="mt-4 text-lg leading-relaxed text-cocoa-700">
            The research is clear: it isn&apos;t willpower that changes a life
            — it&apos;s the quiet, repeatable design of your days.
          </p>
        </div>
        <div className="mt-14 grid grid-cols-1 gap-5 md:grid-cols-3">
          <StatCard
            stat="~66 days"
            label="for a new behavior to become automatic, on average."
            source="Lally et al., 2010"
            accent="brand"
          />
          <StatCard
            stat="31% lower"
            label="reported stress in adults with consistent daily routines."
            source="behavioral health surveys"
            accent="sage"
          />
          <StatCard
            stat="2× more"
            label="goals completed when paired with weekly reflection."
            source="self-regulation research"
            accent="taupe"
          />
        </div>
        <div className="mx-auto mt-14 max-w-3xl rounded-3xl border border-cream-300 bg-cream-50/70 p-8 text-center backdrop-blur sm:p-10">
          <p className="text-xl font-medium leading-relaxed text-cocoa-800 sm:text-2xl">
            &ldquo;We are what we repeatedly do. Excellence, then, is not an
            act, but a habit.&rdquo;
          </p>
          <p className="mt-3 text-sm text-cocoa-500">— Will Durant</p>
        </div>
      </div>
    </section>
  );
}

function StatCard({
  stat,
  label,
  source,
  accent,
}: {
  stat: string;
  label: string;
  source: string;
  accent: "brand" | "sage" | "taupe";
}) {
  const accents = {
    brand: { bg: "bg-brand-100", text: "text-brand-700", ring: "ring-brand-200" },
    sage: { bg: "bg-sage-100", text: "text-sage-700", ring: "ring-sage-200" },
    taupe: { bg: "bg-taupe-100", text: "text-taupe-700", ring: "ring-taupe-200" },
  }[accent];
  return (
    <div className="group rounded-3xl border border-cream-300 bg-cream-50/80 p-7 shadow-sm shadow-brand-900/5 backdrop-blur transition hover:-translate-y-0.5 hover:shadow-md">
      <div
        className={`inline-flex items-baseline rounded-2xl ${accents.bg} ${accents.text} px-4 py-2 text-2xl font-semibold tracking-tight ring-1 ${accents.ring}`}
      >
        <span className="tabular">{stat}</span>
      </div>
      <p className="mt-5 text-base leading-relaxed text-cocoa-700">{label}</p>
      <p className="mt-3 text-xs text-cocoa-500">{source}</p>
    </div>
  );
}

/* ---------------------------------------------------------------- Features */

function Features() {
  return (
    <section
      id="features"
      className="relative bg-gradient-to-b from-transparent to-cream-50/60 px-5 py-20 sm:px-8 sm:py-28"
    >
      <div className="mx-auto max-w-6xl">
        <div className="mx-auto max-w-2xl text-center">
          <p className="text-sm font-semibold uppercase tracking-wider text-brand-600">
            How ARO helps
          </p>
          <h2 className="mt-3 text-3xl font-semibold tracking-tight text-cocoa-900 sm:text-4xl">
            Routine that learns. Days that flow.
          </h2>
          <p className="mt-4 text-lg leading-relaxed text-cocoa-700">
            Four quiet superpowers that turn good intentions into a life you
            actually live.
          </p>
        </div>
        <div className="mt-14 grid grid-cols-1 gap-5 md:grid-cols-2">
          <FeatureCard
            icon="●"
            title="Today, designed for you"
            body="Wake up to a calm, personalized plan — built from your goals, your energy, and what actually fits the day ahead."
            iconBg="bg-brand-100"
            iconText="text-brand-700"
          />
          <FeatureCard
            icon="✦"
            title="Insights, in plain English"
            body="Weekly patterns explained like a friend would: when you thrive, where you slip, and one small thing to try next."
            iconBg="bg-taupe-100"
            iconText="text-taupe-700"
          />
          <FeatureCard
            icon="✎"
            title="Honest debates"
            body="When you skip something, ARO gently asks why — and adapts. No streak shaming. No guilt. Just curiosity."
            iconBg="bg-sage-100"
            iconText="text-sage-700"
          />
          <FeatureCard
            icon="◌"
            title="Schedules that breathe"
            body="Life happens. ARO reshuffles your week around what changed — protecting what matters, releasing what doesn't."
            iconBg="bg-cream-300"
            iconText="text-cocoa-700"
          />
        </div>
      </div>
    </section>
  );
}

function FeatureCard({
  icon,
  title,
  body,
  iconBg,
  iconText,
}: {
  icon: string;
  title: string;
  body: string;
  iconBg: string;
  iconText: string;
}) {
  return (
    <div className="group rounded-3xl border border-cream-300 bg-cream-50 p-7 shadow-sm shadow-brand-900/5 transition hover:-translate-y-0.5 hover:shadow-md">
      <div
        className={`flex h-12 w-12 items-center justify-center rounded-2xl text-xl ${iconBg} ${iconText}`}
        aria-hidden
      >
        {icon}
      </div>
      <h3 className="mt-5 text-xl font-semibold tracking-tight text-cocoa-900">
        {title}
      </h3>
      <p className="mt-2 text-base leading-relaxed text-cocoa-700">{body}</p>
    </div>
  );
}

/* --------------------------------------------------------------- Final CTA */

function FinalCTA() {
  return (
    <section className="relative px-5 py-20 sm:px-8 sm:py-28">
      <div className="mx-auto max-w-4xl">
        <div className="relative overflow-hidden rounded-[2rem] border border-brand-200 bg-gradient-to-br from-cream-100 via-brand-100 to-taupe-200 px-8 py-14 text-center shadow-xl shadow-brand-900/10 sm:px-12 sm:py-20">
          <div
            aria-hidden
            className="absolute -top-16 -right-16 h-56 w-56 rounded-full bg-cream-50/60 blur-3xl"
          />
          <div
            aria-hidden
            className="absolute -bottom-16 -left-16 h-56 w-56 rounded-full bg-sage-200/40 blur-3xl"
          />
          <div className="relative">
            <h2 className="text-3xl font-semibold tracking-tight text-cocoa-900 sm:text-4xl">
              Start your first plan in 60 seconds.
            </h2>
            <p className="mx-auto mt-4 max-w-xl text-lg leading-relaxed text-cocoa-700">
              Answer a few honest questions. ARO does the rest — and tomorrow
              morning, you wake up to a day designed around you.
            </p>
            <div className="mt-8 flex flex-col items-center justify-center gap-3 sm:flex-row">
              <Link
                href="/signup"
                className="inline-flex items-center justify-center gap-2 rounded-full bg-brand-700 px-7 py-3.5 text-sm font-semibold text-cream-50 shadow-lg shadow-brand-900/25 transition hover:bg-brand-800"
              >
                Create your account
                <span aria-hidden>→</span>
              </Link>
              <Link
                href="/login"
                className="text-sm font-medium text-cocoa-700 underline-offset-4 hover:text-cocoa-900 hover:underline"
              >
                or sign in
              </Link>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ Footer */

function SiteFooter() {
  return (
    <footer className="border-t border-cream-300 bg-cream-50/60 px-5 py-10 sm:px-8">
      <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-4 text-sm text-cocoa-500 sm:flex-row">
        <div className="flex items-center gap-2 text-brand-700">
          <Logo size={22} />
        </div>
        <p>Made with care · © {new Date().getFullYear()} ARO</p>
        <div className="flex items-center gap-4">
          <Link href="/login" className="hover:text-cocoa-900">
            Sign in
          </Link>
          <Link href="/signup" className="hover:text-cocoa-900">
            Sign up
          </Link>
        </div>
      </div>
    </footer>
  );
}
