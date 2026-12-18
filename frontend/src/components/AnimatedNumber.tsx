import { useEffect, useRef, useState } from "react";

export function AnimatedNumber({
  value,
  decimals = 1,
}: {
  value: number | null | undefined;
  decimals?: number;
}) {
  const fromRef = useRef<number | null>(value ?? null);
  const [shown, setShown] = useState<number | null>(value ?? null);

  useEffect(() => {
    if (value == null || !Number.isFinite(value)) {
      fromRef.current = null;
      setShown(null);
      return;
    }
    const reduced =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const start = fromRef.current ?? 0;
    if (reduced || start === value) {
      fromRef.current = value;
      setShown(value);
      return;
    }

    let rafId = 0;
    const duration = 700;
    const t0 = performance.now();
    const step = (now: number) => {
      const p = Math.min(1, (now - t0) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      const next = start + (value - start) * eased;
      fromRef.current = next;
      setShown(next);
      if (p < 1) {
        rafId = requestAnimationFrame(step);
      } else {
        fromRef.current = value;
        setShown(value);
      }
    };
    rafId = requestAnimationFrame(step);
    return () => cancelAnimationFrame(rafId);
  }, [value]);

  if (shown == null || !Number.isFinite(shown)) {
    return <>—</>;
  }
  return <>{shown.toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals })}</>;
}
