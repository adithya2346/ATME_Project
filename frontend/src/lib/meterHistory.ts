export interface Minute {
  time: number;
  wattSeconds: number;
  samples: number;
  peak: number;
}
export function summarize(minutes: Minute[], time: number, watts: number) {
  const start = Math.floor(time / 60000) * 60000;
  const last = minutes.at(-1);
  const next =
    last?.time === start
      ? {
          time: start,
          wattSeconds: last.wattSeconds + watts,
          samples: last.samples + 1,
          peak: Math.max(last.peak, watts),
        }
      : { time: start, wattSeconds: watts, samples: 1, peak: watts };
  return [
    ...(last?.time === start ? minutes.slice(0, -1) : minutes.slice(-10079)),
    next,
  ];
}
export function historyWindow(minutes: Minute[], hours: number, now: number) {
  const step = (hours === 1 ? 1 : hours === 24 ? 10 : 60) * 60000;
  const bins: Minute[] = [];
  for (const m of minutes) {
    if (m.time < Math.floor(now / 60000) * 60000 - (hours * 60 - 1) * 60000)
      continue;
    const time = Math.floor(m.time / step) * step;
    const last = bins.at(-1);
    if (last?.time === time) {
      last.wattSeconds += m.wattSeconds;
      last.samples += m.samples;
      last.peak = Math.max(last.peak, m.peak);
    } else bins.push({ ...m, time });
  }
  return bins.map((b) => ({
    time: b.time,
    watts: Math.round(b.wattSeconds / b.samples),
    kwh: b.wattSeconds / 3600000,
    peak: b.peak,
  }));
}
