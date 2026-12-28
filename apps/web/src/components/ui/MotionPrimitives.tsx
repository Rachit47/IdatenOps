import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type HTMLAttributes,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from "react";

function usePrefersReducedMotion(override?: boolean): boolean {
  const [sysReduced, setSysReduced] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return;
    }
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    setSysReduced(mq.matches);
    const handler = (event: MediaQueryListEvent): void => setSysReduced(event.matches);
    mq.addEventListener?.("change", handler);
    return () => mq.removeEventListener?.("change", handler);
  }, []);

  return Boolean(override || sysReduced);
}

interface SpotlightCardProps extends HTMLAttributes<HTMLElement> {
  as?: "div" | "article" | "section";
  children: ReactNode;
  reducedMotion?: boolean;
}

/**
 * Tactile card with a subtle cursor-reactive 1px blue/teal border sheen
 * and smooth desktop lift. Degrades cleanly on touch / reduced-motion.
 */
export function SpotlightCard({
  as = "article",
  className = "",
  onPointerMove,
  children,
  reducedMotion = false,
  ...rest
}: SpotlightCardProps): ReactNode {
  const isStatic = usePrefersReducedMotion(reducedMotion);

  const handleMove = (event: ReactPointerEvent<HTMLElement>): void => {
    if (!isStatic && event.pointerType === "mouse") {
      const rect = event.currentTarget.getBoundingClientRect();
      event.currentTarget.style.setProperty("--mx", `${event.clientX - rect.left}px`);
      event.currentTarget.style.setProperty("--my", `${event.clientY - rect.top}px`);
    }
    onPointerMove?.(event);
  };

  const classes = `card-spotlight ${className}`.trim();
  if (as === "div") {
    return (
      <div className={classes} onPointerMove={handleMove} {...rest}>
        {children}
      </div>
    );
  }
  if (as === "section") {
    return (
      <section className={classes} onPointerMove={handleMove} {...rest}>
        {children}
      </section>
    );
  }
  return (
    <article className={classes} onPointerMove={handleMove} {...rest}>
      {children}
    </article>
  );
}

interface RevealOnScrollProps {
  children: ReactNode;
  className?: string;
  delayMs?: number;
  reducedMotion?: boolean;
}

/**
 * Runs once when an element enters the viewport via IntersectionObserver.
 */
export function RevealOnScroll({
  children,
  className = "",
  delayMs = 0,
  reducedMotion = false,
}: RevealOnScrollProps): ReactNode {
  const ref = useRef<HTMLDivElement | null>(null);
  const isStatic = usePrefersReducedMotion(reducedMotion);
  const [visible, setVisible] = useState(
    () => isStatic || typeof IntersectionObserver === "undefined",
  );

  useEffect(() => {
    if (isStatic || visible) {
      setVisible(true);
      return;
    }
    const el = ref.current;
    if (!el || typeof IntersectionObserver === "undefined") {
      setVisible(true);
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setVisible(true);
          observer.disconnect();
        }
      },
      { threshold: 0.14 },
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [isStatic, visible]);

  return (
    <div
      ref={ref}
      className={`reveal-item ${visible || isStatic ? "is-revealed" : ""} ${className}`.trim()}
      style={delayMs > 0 && !isStatic ? { transitionDelay: `${delayMs}ms` } : undefined}
    >
      {children}
    </div>
  );
}

interface AnimatedCountProps {
  target: number;
  suffix?: string;
  prefix?: string;
  durationMs?: number;
  reducedMotion?: boolean;
}

/**
 * Smooth 600ms eased metric count-up with tabular numerals.
 */
export function AnimatedCount({
  target,
  suffix = "",
  prefix = "",
  durationMs = 600,
  reducedMotion = false,
}: AnimatedCountProps): ReactNode {
  const ref = useRef<HTMLSpanElement | null>(null);
  const isStatic = usePrefersReducedMotion(reducedMotion);
  const [displayValue, setDisplayValue] = useState(
    () => (isStatic || typeof IntersectionObserver === "undefined" ? target : 0),
  );
  const startedRef = useRef(false);

  useEffect(() => {
    if (isStatic || typeof IntersectionObserver === "undefined") {
      setDisplayValue(target);
      return;
    }
    const el = ref.current;
    if (!el) return;
    let rafId = 0;

    const run = (): void => {
      if (startedRef.current) return;
      startedRef.current = true;
      const startTime = performance.now();
      const step = (now: number): void => {
        const progress = Math.min(1, (now - startTime) / durationMs);
        const eased = 1 - Math.pow(1 - progress, 3);
        setDisplayValue(Math.round(target * eased));
        if (progress < 1) {
          rafId = window.requestAnimationFrame(step);
        } else {
          setDisplayValue(target);
        }
      };
      rafId = window.requestAnimationFrame(step);
    };

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          run();
          observer.disconnect();
        }
      },
      { threshold: 0.25 },
    );
    observer.observe(el);
    return () => {
      observer.disconnect();
      window.cancelAnimationFrame(rafId);
    };
  }, [target, durationMs, isStatic]);

  return (
    <span ref={ref} style={{ fontVariantNumeric: "tabular-nums" }}>
      {prefix}
      {displayValue.toLocaleString("en-IN")}
      {suffix}
    </span>
  );
}

export interface SlidingTabOption<T extends string> {
  id: T;
  label: string;
}

interface SlidingPillTabsProps<T extends string> {
  options: readonly SlidingTabOption<T>[];
  value: T;
  onChange: (value: T) => void;
  ariaLabel: string;
}

/**
 * Shared-element sliding active pill indicator for segmented switchers and tabs.
 */
export function SlidingPillTabs<T extends string>({
  options,
  value,
  onChange,
  ariaLabel,
}: SlidingPillTabsProps<T>): ReactNode {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const buttonRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const [pillStyle, setPillStyle] = useState<{ left: number; width: number } | null>(null);

  useLayoutEffect(() => {
    const update = (): void => {
      const btn = buttonRefs.current[value];
      const container = containerRef.current;
      if (!btn || !container) return;
      const bRect = btn.getBoundingClientRect();
      const cRect = container.getBoundingClientRect();
      if (bRect.width === 0) {
        setPillStyle(null);
        return;
      }
      setPillStyle({ left: bRect.left - cRect.left, width: bRect.width });
    };
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, [value, options]);

  return (
    <div ref={containerRef} className="sliding-tabs" role="group" aria-label={ariaLabel}>
      {pillStyle ? (
        <span
          className="sliding-tab-indicator"
          style={{
            transform: `translateX(${pillStyle.left}px)`,
            width: `${pillStyle.width}px`,
          }}
          aria-hidden="true"
        />
      ) : null}
      {options.map((option) => (
        <button
          key={option.id}
          ref={(el) => {
            buttonRefs.current[option.id] = el;
          }}
          type="button"
          className="sliding-tab-btn"
          aria-pressed={value === option.id}
          onClick={() => onChange(option.id)}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
