// Fictional sample. Every point comes from a synthetic profile.
import { isSessionDate } from './etf-snapshot.mjs';

const exampleSessions = ['2026-11-30', '2026-12-01'];
const pad = value => String(value).padStart(2, '0');
const round = value => Number(value.toFixed(3));

function profile(phase, previousClose) {
  let cumulative = 0;
  return Array.from({ length: 240 }, (_, i) => {
    const minutes = 571 + i + (i >= 120 ? 90 : 0);
    const label = pad(Math.floor(minutes / 60)) + ':' + pad(minutes % 60);
    const turnover = round(.15 + .07 * Math.cos(i / 38) + .035 * Math.sin(i * .8 + phase) +
      .16 * Math.exp(-i / 14) + .12 * Math.exp((i - 239) / 10) + phase * .02);
    cumulative = round(cumulative + turnover);
    const average = round(.19 * (i + 1) + 2.4 * Math.sin(i / 38));
    const index = round(previousClose + 10 * Math.sin(i / 29) + 3 * Math.sin(i / 5) + i * .03);
    return { label, turnover, index, cumulative, average };
  });
}

export function sampleSnapshot(session) {
  const phase = exampleSessions.indexOf(session);
  if (!isSessionDate(session) || phase < 0) return null;
  const prior = profile(0, 2000);
  const previousClose = phase ? prior.at(-1).index : 2000;
  const intraday = phase ? profile(phase, previousClose) : prior;
  const daily = [];
  const date = new Date(session + 'T00:00:00Z');
  while (daily.length < 21) {
    const day = date.getUTCDay();
    if (day !== 0 && day !== 6) {
      const label = date.toISOString().slice(0, 10);
      const position = daily.length - phase;
      let turnover = round(42 + 8 * Math.cos(position) + 3 * Math.sin(position * 3));
      if (label === exampleSessions[0]) turnover = prior.at(-1).cumulative;
      if (label === session) turnover = intraday.at(-1).cumulative;
      daily.unshift({ label, turnover, flow: round(2 + 11 * Math.cos(position)) });
    }
    date.setUTCDate(date.getUTCDate() - 1);
  }
  return { session, provider: 'Fictional sample', basketSize: 20, threshold: 10, previousClose, intraday, daily };
}
