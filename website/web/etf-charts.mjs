import { sampleSnapshot } from './sample-market.mjs';
import { isSessionDate, validateSnapshot } from './etf-snapshot.mjs';

const blue = '#2863a5';
const teal = '#007565';
const red = '#a03c41';
const grey = '#5c697a';
const svgNS = 'http://www.w3.org/2000/svg';
const number = new Intl.NumberFormat('en', { maximumFractionDigits: 4 });

function svgElement(tag, attributes, text) {
  const element = document.createElementNS(svgNS, tag);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  if (text != null) element.textContent = text;
  return element;
}

function drawChart(container, rows, { bars, lines = [], references = [], dual = false }) {
  const left = 78, right = dual ? 464 : 502, top = 30, bottom = 214;
  const svg = svgElement('svg', {
    viewBox: '0 0 540 252', role: 'img',
    'aria-label': container.closest('article').querySelector('h3').textContent
  });
  const legend = document.createElement('ul');
  legend.className = 'etf-legend';
  const series = [...(bars ? [bars] : []), ...lines, ...references];
  for (const item of series) {
    const label = document.createElement('li');
    const swatch = document.createElement('span');
    swatch.style.backgroundColor = item.color;
    label.append(swatch, item.name);
    legend.append(label);
  }

  const scale = (values, zero = false) => {
    const low = Math.min(...values, ...(zero ? [0] : []));
    const high = Math.max(...values, ...(zero ? [0] : []));
    const padding = low === high ? Math.abs(high) * .01 || 1 : 0;
    const min = low - (zero ? 0 : padding);
    const max = high + padding;
    return { min, max, y: value => bottom - (value - min) / (max - min) * (bottom - top) };
  };
  const values = secondary => series.filter(item => Boolean(item.secondary) === secondary)
    .flatMap(item => item.key ? rows.map(row => row[item.key]) : [item.value]);
  const primary = scale(values(false), true);
  const secondary = dual ? scale(values(true)) : primary;
  const step = (right - left) / rows.length;
  const x = i => left + (i + .5) * step;
  const line = (x1, y1, x2, y2, color, extra = {}) =>
    svgElement('line', { x1, y1, x2, y2, stroke: color, ...extra });
  const label = (x, y, text, anchor = 'middle') => svgElement('text', {
    x, y, 'text-anchor': anchor, fill: grey, 'font-size': 12
  }, text);

  svg.append(label(left, 16, 'CNY bn', 'start'));
  if (dual) svg.append(label(right, 16, 'Index points', 'end'));
  for (let i = 0; i <= 4; i++) {
    const y = bottom - i * (bottom - top) / 4;
    svg.append(line(left, y, right, y, '#d9e3ef'));
    svg.append(label(left - 7, y + 4, number.format(primary.min + i * (primary.max - primary.min) / 4), 'end'));
    if (dual) svg.append(label(right + 7, y + 4,
      number.format(secondary.min + i * (secondary.max - secondary.min) / 4), 'start'));
  }
  svg.append(line(left, primary.y(0), right, primary.y(0), '#8190a0'));
  for (const i of new Set([0, Math.floor((rows.length - 1) / 2), rows.length - 1])) {
    svg.append(label(x(i), 238, rows[i].label));
  }
  if (bars) {
    const zero = primary.y(0);
    rows.forEach((row, i) => {
      const value = row[bars.key];
      const y = primary.y(value);
      svg.append(svgElement('rect', {
        x: x(i) - step * .36, y: Math.min(y, zero), width: step * .72,
        height: Math.abs(zero - y), fill: value < 0 && bars.negative ? bars.negative : bars.color
      }));
    });
  }
  for (const item of lines) {
    const { y } = item.secondary ? secondary : primary;
    if (rows.length === 1) {
      svg.append(svgElement('circle', { cx: x(0), cy: y(rows[0][item.key]), r: 3, fill: item.color }));
    } else {
      svg.append(svgElement('polyline', {
        points: rows.map((row, i) => x(i) + ',' + y(row[item.key])).join(' '),
        fill: 'none', stroke: item.color, 'stroke-width': 2
      }));
    }
  }
  for (const reference of references) {
    const y = (reference.secondary ? secondary : primary).y(reference.value);
    svg.append(line(left, y, right, y, reference.color, { 'stroke-dasharray': '5 4', 'stroke-width': 2 }));
  }
  rows.forEach((row, i) => {
    const hit = svgElement('rect', { x: left + i * step, y: top, width: step, height: bottom - top, fill: 'transparent' });
    hit.append(svgElement('title', {}, [row.label, ...series.filter(item => item.key)
      .map(item => item.name + ': ' + number.format(row[item.key]))].join(' · ')));
    svg.append(hit);
  });
  container.classList.remove('chart-empty');
  container.replaceChildren(legend, svg);
}

export function createEtfMonitor(view, publishedSession) {
  const plots = [...view.querySelectorAll('[data-etf-plot]')];
  const source = view.querySelector('#etf-chart-source');
  const shareComparison = view.querySelector('#etf-comparison');
  const archiveComparison = view.querySelector('#etf-archive-comparison');
  const shareReport = shareComparison.closest('article');
  let firstVisit = true;
  let controller;
  let pendingQuery = false;

  async function read(session, signal) {
    if (signal.aborted || !isSessionDate(session)) return null;
    const data = sampleSnapshot(session);
    return validateSnapshot(data, session) ? data : null;
  }

  function render(session, data) {
    const { intraday = [], daily = [], previousClose, threshold } = data || {};
    for (const [i, plot] of plots.entries()) {
      const rows = i < 2 ? intraday : daily;
      plot.classList.add('chart-empty');
      plot.textContent = rows.length ? '' : 'No sample series for ' + session + '.';
    }
    source.textContent = data
      ? session + ' · Fictional sample · 20-fund basket · ' + intraday.length + ' minute observations · ' +
        daily.length + ' daily observations' + (daily.length ? ' (' + daily[0].label + ' to ' + daily.at(-1).label + ').' : '.')
      : 'No sample chart snapshot is published for ' + session + '.';
    if (intraday.length) {
      drawChart(plots[0], intraday, {
        bars: { key: 'turnover', name: 'Minute turnover (CNY bn)', color: blue },
        lines: [{ key: 'index', name: 'Sample Index (points)', color: teal, secondary: true }],
        references: previousClose == null ? [] : [
          { value: previousClose, name: 'Previous close: ' + number.format(previousClose) + ' points', color: grey, secondary: true }
        ], dual: true
      });
      drawChart(plots[1], intraday, { lines: [
        { key: 'cumulative', name: 'Cumulative turnover (CNY bn)', color: blue },
        { key: 'average', name: 'Simulated 20-session mean (CNY bn)', color: teal }
      ] });
    }
    if (daily.length) {
      drawChart(plots[2], daily, { bars: { key: 'turnover', name: 'Daily turnover (CNY bn)', color: blue } });
      drawChart(plots[3], daily, {
        bars: { key: 'flow', name: 'Daily net subscriptions (CNY bn)', color: teal, negative: red },
        references: [{ value: threshold, name: 'Signal threshold: 10 CNY bn', color: grey }]
      });
    }
  }

  async function load(query, isUserQuery = true) {
    controller?.abort();
    const pending = new AbortController();
    controller = pending;
    pendingQuery = isUserQuery;
    const { session, comparison } = query;
    const [data, comparisonData] = await Promise.all([
      read(session, pending.signal),
      comparison ? read(comparison, pending.signal) : null
    ]);
    if (pending.signal.aborted) return;
    pendingQuery = false;

    const hasShares = session === publishedSession;
    const hasShareComparison = hasShares && comparison === '2026-11-30';
    const archiveDay = comparisonData?.daily.at(-1);
    render(session, data);
    shareReport.hidden = !hasShares;
    shareComparison.hidden = !hasShareComparison;
    archiveComparison.hidden = !comparison || (hasShareComparison && !comparisonData);
    archiveComparison.textContent = comparisonData
      ? 'Sample comparison · ' + comparison + ' · ' + (archiveDay
        ? 'Daily turnover: ' + number.format(archiveDay.turnover) + ' CNY bn · Net subscriptions: ' +
          number.format(archiveDay.flow) + ' CNY bn.'
        : 'Daily turnover and net subscriptions are unavailable in this snapshot.')
      : 'No sample comparison snapshot is published for ' + comparison + '.';
  }

  function reset() {
    firstVisit = false;
    shareComparison.hidden = true;
    archiveComparison.hidden = true;
    render(publishedSession, null);
    return load({ session: publishedSession, comparison: '' }, false);
  }

  return {
    activate() {
      if (firstVisit) reset();
    },
    cancel() { controller?.abort(); },
    cancelQuery() { if (pendingQuery) controller?.abort(); },
    load
  };
}
