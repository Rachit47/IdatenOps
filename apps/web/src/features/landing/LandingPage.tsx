import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { BrandMark, Icon, type IconName } from "@/components/icons/Icon";
import { VehicleSilhouette } from "@/components/icons/VehicleSilhouette";
import { SavitarReactorCore } from "@/components/savitar/SavitarReactorCore";
import {
  BlueprintAmbientField,
  type AmbientScene,
} from "@/components/ui/BlueprintAmbientField";
import {
  AnimatedCount,
  RevealOnScroll,
  SlidingPillTabs,
  SpotlightCard,
} from "@/components/ui/MotionPrimitives";
import { StatusBadge, type BadgeTone } from "@/components/ui/StatusBadge";
import { cancelSpeech, speakText } from "@/lib/voice/speechAdapter";
import { useAuthSessionStore } from "@/stores/authSessionStore";
import { useWorkspaceUiStore } from "@/stores/workspaceUiStore";
import type { SavitarCoreState } from "@/types/savitar";

interface HeroStep {
  state: SavitarCoreState;
  badge: string;
  tone: BadgeTone;
  title: string;
  copy: string;
  carTag: string;
  shortLabel: string;
  stepCode: string;
  stepClass: string;
}

const DEFAULT_HERO_STEP: HeroStep = {
  state: "thinking",
  badge: "Step 1 · Preparing",
  tone: "agent",
  title: "Savitar reads the request and checks stock",
  copy: "Reads Rachit's WhatsApp message, checks that the Creta passed inspection, and finds an open Tuesday 11:00 slot.",
  carTag: "Open slot · Tue 11:00",
  shortLabel: "Savitar prepares",
  stepCode: "01",
  stepClass: "",
};

const HERO_STEPS: readonly HeroStep[] = [
  DEFAULT_HERO_STEP,
  {
    state: "confirmation",
    badge: "Step 2 · Your review",
    tone: "warning",
    title: "Paused in Amber until your team approves",
    copy: "Savitar pauses in Amber with the exact proof. One click to approve, reject, or tweak.",
    carTag: "Waiting for approval",
    shortLabel: "You review",
    stepCode: "02",
    stepClass: "is-conf",
  },
  {
    state: "acting",
    badge: "Step 3 · Booked",
    tone: "success",
    title: "Rechecked live and booked as TD-0731",
    copy: "Rechecks slot and key availability live, creates booking TD-0731, and logs who approved it.",
    carTag: "Booked · TD-0731",
    shortLabel: "Cleanly booked",
    stepCode: "03",
    stepClass: "is-ok",
  },
];

interface BentoCard {
  wide: boolean;
  tealEdge?: boolean;
  icon: IconName;
  iconBoxClass: string;
  title: string;
  desc: string;
  points: readonly string[];
}

const BENTO_DATA: Record<"dealer" | "buyer", readonly BentoCard[]> = {
  dealer: [
    {
      wide: true,
      tealEdge: true,
      icon: "gauge",
      iconBoxClass: "",
      title: "Missed callback recovery",
      desc: "Oldest overdue buyers stay right at the top, with private staff notes and clear next steps drafted by Savitar.",
      points: [
        "See what your team did vs what Savitar suggested",
        "Checks live stock and slots before anything is booked",
        "Manual CRM tools still work even if AI is paused",
      ],
    },
    {
      wide: false,
      icon: "key",
      iconBoxClass: "is-ind",
      title: "Test-drive key schedule",
      desc: "Track each car slot by slot. Checked-out vehicles stay locked until someone logs their return.",
      points: [
        "Clear handoff: Scheduled to Returned to Completed",
        "Prevents two buyers taking one car out together",
      ],
    },
    {
      wide: false,
      icon: "channel",
      iconBoxClass: "is-ok",
      title: "Approved buyer messaging",
      desc: "Send WhatsApp Business or email templates with opt-out checks before every message goes out.",
      points: [
        "Stops messages instantly when a buyer opts out",
        "Shows delivery status and message history per buyer",
      ],
    },
    {
      wide: true,
      icon: "shield-check",
      iconBoxClass: "is-pend",
      title: "Owner numbers & flexible teams",
      desc: "Watch real showroom KPIs, ageing stock, and team workload without forcing fixed job titles.",
      points: [
        "Give each person only the permissions and branches they need",
        "Pause any AI workflow in one click whenever you want",
      ],
    },
  ],
  buyer: [
    {
      wide: true,
      icon: "portal",
      iconBoxClass: "is-ok",
      title: "Inspected cars only",
      desc: "Browse only vehicles that passed showroom inspection and were published by the team.",
      points: [
        "No unpublished drafts, dealer notes, or internal pricing clutter",
        "Compare published cars side by side before enquiring",
      ],
    },
    {
      wide: false,
      tealEdge: true,
      icon: "voice",
      iconBoxClass: "is-teal",
      title: "Plain-English showroom helper",
      desc: "Ask about published cars, automatics in your budget, or how test drives work.",
      points: [
        "Passes discount or loan requests straight to dealership staff",
        "Sticks to published rules and live stock",
      ],
    },
    {
      wide: false,
      icon: "lock",
      iconBoxClass: "",
      title: "Private buyer account",
      desc: "Your enquiries, messages, and contact preferences stay strictly tied to your own profile.",
      points: [
        "Zero overlap with other buyers or internal staff screens",
      ],
    },
    {
      wide: true,
      icon: "channel",
      iconBoxClass: "is-ok",
      title: "Full control over contact",
      desc: "Pick WhatsApp Business, email, SMS, or in-app only — or pause outreach anytime.",
      points: [
        "Your permission setting is checked before every dealership message",
      ],
    },
  ],
};

const FLEET_CHIPS: readonly { bodyType: string; title: string; subtitle: string }[] = [
  { bodyType: "suv", title: "Compact & Full SUVs", subtitle: "Inspection checks & slot tracking" },
  { bodyType: "sedan", title: "City Sedans", subtitle: "Verified kilometres & service notes" },
  { bodyType: "hatchback", title: "Daily Hatchbacks", subtitle: "Draft-first showroom publishing" },
  { bodyType: "muv", title: "Family 7-Seaters", subtitle: "One car, one key checkout lock" },
];

type SpotlightDemoId = "listening" | "speaking" | "confirmation" | "blocked";

const DEFAULT_SPOTLIGHT_DEMO = {
  id: "speaking" as SpotlightDemoId,
  label: "Read Squadron Supreme Motors summary",
  caption:
    "“Today at Squadron Supreme Motors: 9 overdue callbacks, 3 drafts waiting for review, and 1 car still out on a test drive.”",
};

const SPOTLIGHT_DEMOS: readonly {
  id: SpotlightDemoId;
  label: string;
  caption: string;
}[] = [
  {
    id: "listening",
    label: "SUV leads jo test drive book nahi kiye",
    caption: "Listening in Hinglish: “SUV leads jo test drive book nahi kiye”",
  },
  DEFAULT_SPOTLIGHT_DEMO,
  {
    id: "confirmation",
    label: "Check Rachit's approval gate",
    caption:
      "Amber approval lock: “Book 2021 Hyundai Creta SX for Rachit on Tuesday at 11:00?” Waiting for your click.",
  },
  {
    id: "blocked",
    label: "Test safety block",
    caption:
      "Safety stop: Blocked an unapproved request before it could touch dealership records. Nothing changed.",
  },
];

const AUDIENCE_OPTIONS = [
  { id: "dealer", label: "For Dealerships" },
  { id: "buyer", label: "For Car Buyers" },
] as const;

export function LandingPage(): ReactNode {
  const actor = useAuthSessionStore((s) => s.actor);
  const reducedMotion = useWorkspaceUiStore((s) => s.reducedMotion);

  const [scene, setScene] = useState<AmbientScene>("hero");
  const [heroStepIndex, setHeroStepIndex] = useState(0);
  const [audience, setAudience] = useState<"dealer" | "buyer">("dealer");
  const [spotlightState, setSpotlightState] = useState<SpotlightDemoId>("speaking");

  const activeHeroStep: HeroStep = HERO_STEPS[heroStepIndex] ?? DEFAULT_HERO_STEP;
  const activeSpotlight =
    SPOTLIGHT_DEMOS.find((item) => item.id === spotlightState) ?? DEFAULT_SPOTLIGHT_DEMO;

  const workspaceHref = actor
    ? actor.identity_type === "customer"
      ? "/portal"
      : "/workspace/leads"
    : "/auth/sign-in";
  const showroomHref = actor?.identity_type === "customer" ? "/portal" : "/auth/sign-in";

  // Scroll-driven ambient colour wash
  useEffect(() => {
    if (typeof IntersectionObserver === "undefined") return;
    const sections = document.querySelectorAll<HTMLElement>("[data-scene-trigger]");
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            const next = (entry.target as HTMLElement).dataset.sceneTrigger as AmbientScene | undefined;
            if (next) setScene(next);
          }
        }
      },
      { threshold: 0.25 },
    );
    sections.forEach((section) => observer.observe(section));
    return () => observer.disconnect();
  }, []);

  useEffect(() => () => cancelSpeech(), []);

  const handlePlayBriefing = (): void => {
    setSpotlightState("speaking");
    speakText({
      text: "Today at Squadron Supreme Motors: 9 overdue callbacks, 3 drafts waiting for review, and 1 car still out on a test drive.",
      language: "en-IN",
    });
  };

  return (
    <div
      className="lp-root"
      data-reduced-motion={reducedMotion ? "true" : undefined}
    >
      <BlueprintAmbientField scene={scene} reducedMotion={reducedMotion} />

      <header className="lp-nav-wrap">
        <div className="lp-nav-in">
          <a className="brand-lockup" href="#top" style={{ fontSize: "20px" }}>
            <BrandMark brand="idatenops" size={36} />
            <span>
              Idaten<span className="brand-lockup-accent">Ops</span>
            </span>
          </a>
          <nav className="lp-nav-links" aria-label="Primary navigation">
            <a href="#platform">Dealerships &amp; Buyers</a>
            <a href="#savitar">Agent Savitar</a>
            <a href="#safety">Safety</a>
            <a href="#faq">FAQ</a>
          </nav>
          <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
            <Link className="btn btn-sm" to={showroomHref}>
              Browse Showroom
            </Link>
            <Link className="btn btn-primary btn-sm" to={workspaceHref}>
              Sign In
            </Link>
          </div>
        </div>
      </header>

      <main id="top">
        {/* HERO */}
        <section className="lp-sec lp-hero" data-scene-trigger="hero">
          <div>
            <span className="lp-eyebrow">
              <Icon name="shield-check" size={15} />
              For pre-owned car dealerships &amp; verified buyers
            </span>
            <h1>
              Run your used-car showroom <span>without the chaos.</span>
            </h1>
            <p className="lp-lead">
              IdatenOps keeps track of missed buyer callbacks, stops double-booked test drives, and gives buyers a clean portal to view your inspected cars. Our voice assistant, Agent Savitar, does the homework and prepares the next step—nothing gets booked or sent until your team approves it.
            </p>
            <div className="lp-hero-acts">
              <Link className="btn btn-primary lp-btn-lg" to={workspaceHref}>
                Open Dealership Workspace
                <Icon name="arrow-right" size={17} />
              </Link>
              <Link className="btn lp-btn-lg" to={showroomHref}>
                Browse Verified Showroom
              </Link>
            </div>
            <div className="lp-hero-proof">
              <div>
                <strong>Human-first</strong>
                <span>Every booking &amp; customer message needs staff approval</span>
              </div>
              <div>
                <strong>1 Car, 1 Key</strong>
                <span>Checked-out cars stay locked until returned</span>
              </div>
              <div>
                <strong>Real Numbers</strong>
                <span>Reports come straight from your database, never AI guesses</span>
              </div>
            </div>
          </div>

          <SpotlightCard as="div" className="lp-stage-card" reducedMotion={reducedMotion}>
            <div className="lp-stage-bar">
              <span className="lp-dots" aria-hidden="true">
                <i style={{ background: "#D1431B" }} />
                <i style={{ background: "#D97706" }} />
                <i style={{ background: "#1E7B4E" }} />
              </span>
              <span style={{ fontWeight: 600, color: "var(--color-text-primary)" }}>
                Squadron Supreme Motors
              </span>
              <span className="mono" style={{ marginLeft: "auto" }}>
                Control Loop
              </span>
            </div>

            <div className="lp-stage-body">
              <div className="lp-mini-sim">
                <SavitarReactorCore
                  state={activeHeroStep.state}
                  size={116}
                  reducedMotion={reducedMotion}
                  label={`Agent Savitar demo: ${activeHeroStep.badge}`}
                />
                <div>
                  <StatusBadge label={activeHeroStep.badge} tone={activeHeroStep.tone} />
                  <h2>{activeHeroStep.title}</h2>
                  <p>{activeHeroStep.copy}</p>
                </div>
              </div>

              <div className="lp-loop-steps" role="group" aria-label="Try the 3-step approval loop">
                {HERO_STEPS.map((step, idx) => (
                  <button
                    key={step.stepCode}
                    type="button"
                    className={`lp-lstep ${step.stepClass}`}
                    aria-pressed={heroStepIndex === idx}
                    onClick={() => setHeroStepIndex(idx)}
                  >
                    <small>{step.stepCode}</small>
                    <strong>{step.shortLabel}</strong>
                  </button>
                ))}
              </div>

              <div className="lp-car-strip vehicle-glide-host">
                <div style={{ width: "136px", flex: "none" }}>
                  <VehicleSilhouette
                    bodyType="suv"
                    className="vehicle-glide"
                    label="2021 Hyundai Creta 1.5 SX"
                  />
                </div>
                <div style={{ flex: 1, minWidth: "160px" }}>
                  <div style={{ display: "flex", gap: "6px", flexWrap: "wrap", marginBottom: "4px" }}>
                    <StatusBadge label="Inspection passed" tone="success" />
                    <StatusBadge label={activeHeroStep.carTag} tone="info" />
                  </div>
                  <strong style={{ display: "block", font: "600 15px var(--font-family-display)" }}>
                    2021 Hyundai Creta 1.5 SX
                  </strong>
                  <span className="mono" style={{ fontSize: "12px", color: "var(--color-text-secondary)" }}>
                    IO-KNP-0412 · Rachit · 38,400 km · ₹12,45,000
                  </span>
                </div>
              </div>
            </div>
          </SpotlightCard>
        </section>

        {/* FLEET MARQUEE */}
        <div className="lp-fleet-ribbon" aria-label="Supported vehicle types">
          <div className="lp-marquee-track">
            {[...FLEET_CHIPS, ...FLEET_CHIPS].map((chip, idx) => (
              <div key={`${chip.bodyType}-${idx}`} className="lp-fleet-chip vehicle-glide-host">
                <div style={{ width: "86px", flex: "none" }}>
                  <VehicleSilhouette bodyType={chip.bodyType} className="vehicle-glide" />
                </div>
                <div>
                  <strong>{chip.title}</strong>
                  <span>{chip.subtitle}</span>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* DUAL AUDIENCE BENTO */}
        <section className="lp-sec" id="platform" data-scene-trigger="dealership">
          <RevealOnScroll reducedMotion={reducedMotion}>
            <div className="lp-sec-head">
              <div>
                <span className="lp-eyebrow">One database, two separate spaces</span>
                <h2>Built for the showroom floor—and the people buying from it.</h2>
                <p>
                  Switch views to see what your dealership team gets inside the workspace and what buyers see in the portal.
                </p>
              </div>
              <SlidingPillTabs
                options={AUDIENCE_OPTIONS}
                value={audience}
                onChange={setAudience}
                ariaLabel="Switch audience view"
              />
            </div>
          </RevealOnScroll>

          <div className="lp-bento" aria-live="polite">
            {BENTO_DATA[audience].map((card, idx) => (
              <RevealOnScroll
                key={`${audience}-${card.title}`}
                delayMs={idx * 55}
                reducedMotion={reducedMotion}
                className={card.wide ? "lp-bcard-span-wrap" : undefined}
              >
                <SpotlightCard
                  className={`lp-bcard ${card.wide ? "is-wide" : ""} ${card.tealEdge ? "is-teal-edge" : ""}`}
                  reducedMotion={reducedMotion}
                  style={{ height: "100%" }}
                >
                  <div className={`lp-ic-box ${card.iconBoxClass}`}>
                    <Icon name={card.icon} size={20} />
                  </div>
                  <h3>{card.title}</h3>
                  <p>{card.desc}</p>
                  <ul>
                    {card.points.map((point) => (
                      <li key={point}>{point}</li>
                    ))}
                  </ul>
                </SpotlightCard>
              </RevealOnScroll>
            ))}
          </div>
        </section>

        {/* AGENT SAVITAR SPOTLIGHT */}
        <section className="lp-sec" id="savitar" data-scene-trigger="savitar">
          <RevealOnScroll reducedMotion={reducedMotion}>
            <div className="lp-sav-spotlight">
              <div>
                <span className="lp-eyebrow is-teal">
                  <Icon name="voice" size={15} />
                  English &amp; Hinglish voice helper
                </span>
                <h2>Talk to your workspace in English or Hinglish.</h2>
                <p>
                  Ask Savitar to pull up overdue SUV buyers, check Rachit's test drive, or read out today's showroom summary while you're on the move. It checks live records and your dealership rules, answers out loud, and always pauses before making changes.
                </p>
                <div className="lp-sav-chips" role="group" aria-label="Try Agent Savitar states">
                  {SPOTLIGHT_DEMOS.map((demo) => (
                    <button
                      key={demo.id}
                      type="button"
                      className="lp-sav-chip"
                      aria-pressed={spotlightState === demo.id}
                      onClick={() => setSpotlightState(demo.id)}
                    >
                      {demo.label}
                    </button>
                  ))}
                </div>
                <div style={{ display: "flex", gap: "10px", flexWrap: "wrap" }}>
                  <Link className="btn btn-agent" to={workspaceHref}>
                    Try Savitar in Workspace
                    <Icon name="arrow-right" size={16} />
                  </Link>
                  <button
                    type="button"
                    className="btn"
                    style={{
                      background: "rgba(255,255,255,0.1)",
                      borderColor: "rgba(127,224,245,0.34)",
                      color: "#fff",
                    }}
                    onClick={handlePlayBriefing}
                  >
                    <Icon name="speak" size={16} />
                    Play Voice Demo
                  </button>
                </div>
              </div>

              <div className="lp-sav-stage">
                <SavitarReactorCore
                  state={spotlightState}
                  size={220}
                  reducedMotion={reducedMotion}
                  label={`Agent Savitar spotlight: ${spotlightState}`}
                />
                <div className="lp-sav-caption" aria-live="polite">
                  {activeSpotlight.caption}
                </div>
              </div>
            </div>
          </RevealOnScroll>
        </section>

        {/* SAFETY & GOVERNANCE */}
        <section className="lp-sec" id="safety" data-scene-trigger="safety">
          <RevealOnScroll reducedMotion={reducedMotion}>
            <div className="lp-sec-head">
              <div>
                <span className="lp-eyebrow">Built-in safety rules</span>
                <h2>Rules your showroom can count on</h2>
                <p>
                  Savitar helps prepare work. Hard database checks protect your stock, buyer consent, and approval authority.
                </p>
              </div>
            </div>
          </RevealOnScroll>

          <div className="lp-trust-grid">
            {[
              {
                stat: <AnimatedCount target={14} suffix=" KPIs" reducedMotion={reducedMotion} />,
                title: "Live database reports",
                desc: "Counts, conversion, ageing stock, and staff results come directly from live rows—never AI guesses.",
              },
              {
                stat: <AnimatedCount target={1} suffix=" Lock" reducedMotion={reducedMotion} />,
                title: "Physical key lock",
                desc: "Once a test-drive car goes out, a second checkout is blocked until staff log its return.",
              },
              {
                stat: <AnimatedCount target={1} suffix=" Click" reducedMotion={reducedMotion} />,
                title: "One-click AI pause switch",
                desc: "Pause any AI workflow immediately while manual dealership screens keep running.",
              },
              {
                stat: <AnimatedCount target={0} suffix=" Leaks" reducedMotion={reducedMotion} />,
                title: "Strict buyer/staff separation",
                desc: "Buyers only see published cars and public rules. Private notes and drafts stay inside staff screens.",
              },
            ].map((item, idx) => (
              <RevealOnScroll key={item.title} delayMs={idx * 55} reducedMotion={reducedMotion}>
                <SpotlightCard className="lp-tcard" reducedMotion={reducedMotion} style={{ height: "100%" }}>
                  <strong>{item.stat}</strong>
                  <h3>{item.title}</h3>
                  <p>{item.desc}</p>
                </SpotlightCard>
              </RevealOnScroll>
            ))}
          </div>
        </section>

        {/* FAQ */}
        <section className="lp-sec is-tight" id="faq" data-scene-trigger="buyer">
          <RevealOnScroll reducedMotion={reducedMotion}>
            <div className="lp-sec-head">
              <div>
                <span className="lp-eyebrow">Plain answers</span>
                <h2>Common questions</h2>
              </div>
            </div>
            <div className="lp-faq-list">
              <details className="lp-faq" open>
                <summary>Can Agent Savitar book a test drive or message a buyer on its own?</summary>
                <p>
                  No. Savitar checks the buyer's history, inspection status, and open slots, then prepares a clear draft. Nothing gets booked or sent until someone on your team approves it.
                </p>
              </details>
              <details className="lp-faq">
                <summary>Can buyers see unpublished drafts or private dealership notes?</summary>
                <p>
                  No. The buyer portal is separated from staff screens. Buyers only see cars that passed inspection and were published by your showroom.
                </p>
              </details>
              <details className="lp-faq">
                <summary>Does our team need fixed job titles to use IdatenOps?</summary>
                <p>
                  No. Give each person the exact permissions and branches they need, whether you run one showroom or several locations.
                </p>
              </details>
            </div>
          </RevealOnScroll>
        </section>

        {/* FINAL CTA */}
        <section className="lp-sec is-tight">
          <RevealOnScroll reducedMotion={reducedMotion}>
            <div className="lp-cta-band">
              <div>
                <h2>See how Squadron Supreme Motors runs on IdatenOps</h2>
                <p>
                  Open the Dealership Workspace to manage callbacks and test drives, or sign in to the verified buyer showroom.
                </p>
              </div>
              <div style={{ display: "flex", gap: "12px", flexWrap: "wrap" }}>
                <Link className="btn lp-btn-white" to={workspaceHref}>
                  Open Dealership Workspace
                </Link>
                <Link className="btn lp-btn-ghost" to={showroomHref}>
                  Browse Verified Showroom
                </Link>
              </div>
            </div>
          </RevealOnScroll>
        </section>
      </main>

      <footer className="lp-footer">
        <div className="lp-foot-in">
          <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
            <BrandMark brand="idatenops" size={28} />
            <span>
              <strong>IdatenOps</strong> · Pre-owned showroom operations with human approval.
            </span>
          </div>
          <nav className="lp-foot-links" aria-label="Footer links">
            <Link to={workspaceHref}>Dealership Workspace</Link>
            <Link to={showroomHref}>Buyer Portal</Link>
            <Link to="/auth/register">Register Dealership</Link>
            <Link to="/auth/sign-in">Sign In</Link>
          </nav>
        </div>
      </footer>
    </div>
  );
}
