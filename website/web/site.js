import { createEtfMonitor } from './etf-charts.mjs';
import { isSessionDate } from './etf-snapshot.mjs';
import { containsChinese, createResearchTranslator, translateResearchText } from './research-translation.mjs';

const sampleMode = document.documentElement.dataset.sourceMode === 'sample';
const publishedSession = '2026-12-01';
const researchSourceLabel = 'Private Research Knowledge Base';
const etfView = document.querySelector('#etf-flow-monitor');
const etfMonitor = createEtfMonitor(etfView, publishedSession);

const views = Array.from(document.querySelectorAll("[data-view]"));
const navigation = Array.from(document.querySelectorAll("nav a"));
const evidence = Array.from(document.querySelectorAll(".case-evidence details"));

function showView(focus) {
  const target = location.hash.slice(1);
  if (target === "content" || target === "workbench-nav") return;
  const citation = evidence.find((section) => section.id === target);
  const view = views.find((section) => section.id === target) || views[0];
  for (const section of views) section.hidden = section !== view;
  for (const item of navigation) {
    if (item.hash === "#" + view.id) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  }
  if (view === etfView) etfMonitor.activate();
  document.title = view.querySelector("h1").textContent + " | FundaAgent";
  if (citation) {
    if (citation.closest('[data-apple-case]').hidden) overviewForm.reset();
    for (const section of evidence) section.open = section === citation;
    citation.querySelector("summary").focus({ preventScroll: true });
    citation.scrollIntoView({ block: "nearest" });
  } else if (focus) {
    view.querySelector("h1").focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
}

window.addEventListener("hashchange", () => showView(true));
document.querySelectorAll("[data-citation]").forEach((citation) => {
  citation.addEventListener("click", () => {
    if (location.hash === citation.hash) showView(true);
  });
});

const firstSearchDate = '2026-11-02';
const lastSearchDate = '2026-12-01';
const applePeriod = '2026-09-26';
const appleFiled = '2026-11-03';
const metaFiled = '2026-10-22';
const searchResults = [...document.querySelectorAll('#search-results article')].map(element => ({
  element,
  text: (element.dataset.terms + ' ' + element.textContent).toLowerCase()
}));
const financialView = document.querySelector('#financial-data');
const searchForm = document.querySelector('#research-search form');
const filingSection = searchForm.elements.category;
const searchSource = searchForm.elements.source;
const searchButton = searchForm.querySelector('[type="submit"]');
const defaultResearchQuery = {
  source: searchSource.options[0].value,
  keywords: searchForm.elements.keywords.defaultValue,
  start: searchForm.elements.start.defaultValue,
  end: searchForm.elements.end.defaultValue
};
const liveResults = document.querySelector('#live-search-results');
const cachedResults = document.querySelector('#search-results');
let liveRequest;
let translatorSetup;

function isDefaultResearchQuery(query) {
  return query.keywords.toLowerCase() === defaultResearchQuery.keywords.toLowerCase() &&
    query.start === defaultResearchQuery.start && query.end === defaultResearchQuery.end;
}

function clearLiveSearch() {
  liveRequest?.abort();
  liveRequest = undefined;
  searchButton.disabled = false;
  liveResults.hidden = true;
  liveResults.replaceChildren();
  cachedResults.hidden = false;
}

function researchTranslator() {
  if (sampleMode) return Promise.resolve(null);
  translatorSetup ??= createResearchTranslator().then(translator => {
    if (!translator) translatorSetup = undefined;
    return translator;
  });
  return translatorSetup;
}

function renderLiveExcerpt({ title, date, similarity, excerpt, englishTitle, englishExcerpt, englishExcerptPartial }, container) {
  const card = document.createElement('article');
  const heading = document.createElement('h3');
  const meta = document.createElement('p');
  const body = document.createElement('p');
  const hasChinese = containsChinese(title + excerpt);
  heading.textContent = englishTitle || (containsChinese(title) ? 'Research excerpt' : title || 'Research excerpt');
  meta.className = 'search-result-meta';
  meta.textContent = [researchSourceLabel, date, similarity === null ? '' : 'Similarity ' + similarity.toFixed(2)]
    .filter(Boolean).join(' · ');
  body.className = 'live-excerpt';
  body.textContent = englishExcerpt || (containsChinese(excerpt) ? 'Preparing English translation…' : excerpt);
  card.append(heading, meta, body);

  if (hasChinese) {
    const details = document.createElement('details');
    const label = document.createElement('summary');
    const original = document.createElement('p');
    label.textContent = 'Read original';
    original.className = 'live-excerpt';
    original.lang = 'zh';
    original.textContent = [title, excerpt].filter(Boolean).join('\n\n');
    details.append(label, original);
    card.append(details);
  }
  if (englishTitle || englishExcerpt) {
    const note = document.createElement('p');
    note.className = 'search-result-meta';
    note.textContent = englishExcerptPartial
      ? 'Partial English translation by Azure Translator. Read the original for the full excerpt.'
      : 'English translation by Azure Translator.';
    body.after(note);
  }

  container.append(card);
  return {
    title: englishTitle || title, excerpt: englishExcerpt || excerpt, heading, body,
    hasChinese: containsChinese((englishTitle || title) + (englishExcerpt || excerpt))
  };
}

async function translateLiveExcerpts(cards, setup, signal) {
  const translator = await setup;
  for (const { title, excerpt, heading, body, hasChinese } of cards) {
    if (signal.aborted) return;
    if (!hasChinese) continue;
    if (!translator) {
      if (containsChinese(excerpt)) body.textContent = 'English translation is unavailable in this browser. Read the original below.';
      continue;
    }
    try {
      let partialTranslation = false;
      if (containsChinese(title)) {
        const english = await translateResearchText(translator, title, signal);
        if (!english.omitted && english.text) heading.textContent = english.text;
      }
      if (containsChinese(excerpt)) {
        const english = await translateResearchText(translator, excerpt, signal);
        if (!english.text) {
          body.textContent = 'English translation is unavailable. Read the original below.';
          continue;
        }
        body.textContent = english.text;
        partialTranslation = english.omitted;
      }
      const note = document.createElement('p');
      note.className = 'search-result-meta';
      note.textContent = partialTranslation
        ? 'Partial English translation on this device. Read the original for the full excerpt.'
        : 'Machine-translated on this device.';
      body.after(note);
    } catch {
      if (!signal.aborted && containsChinese(excerpt)) {
        body.textContent = 'English translation failed. Read the original below.';
      }
    }
  }
}

async function fetchResearch(query, signal) {
  const response = await fetch('/api/research/search', {
    method: 'POST', signal: signal,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ keywords: query.keywords, start: query.start, end: query.end })
  });
  const data = await response.json();
  if (!response.ok || !Array.isArray(data.results)) {
    const message = response.status === 503
      ? 'Live research search is currently unavailable.'
      : data.error || 'Research search is unavailable.';
    throw new Error(message);
  }
  return { results: data.results, cached: response.headers.get('X-Query-Cache') === 'HIT' };
}

function researchResultCount(results, cached) {
  if (!results.length) return 'No matching research excerpts.';
  const label = cached ? 'cached' : 'live';
  return results.length + ' ' + label + (results.length === 1 ? ' research excerpt' : ' research excerpts');
}

async function runLiveSearch(query, status) {
  const active = new AbortController();
  liveRequest = active;
  searchButton.disabled = true;
  status.textContent = 'Searching the private research knowledge base…';
  const setup = researchTranslator();
  try {
    const { results, cached } = await fetchResearch(query, active.signal);
    if (liveRequest !== active) return;
    const cards = results.map(result => renderLiveExcerpt(result, liveResults));
    cachedResults.hidden = true;
    liveResults.hidden = false;
    document.querySelector('#search-count').textContent = researchResultCount(results, cached);
    status.textContent = '';
    void translateLiveExcerpts(cards, setup, active.signal);
  } catch (error) {
    if (liveRequest === active) {
      const count = filterResearch(query);
      const message = error.message || 'Research search is unavailable.';
      status.textContent = count ? message + ' Showing matching saved excerpts.' : message;
      cachedResults.hidden = !count;
      if (!count) document.querySelector('#search-count').textContent = 'Live results unavailable.';
    }
  } finally {
    if (liveRequest === active) {
      searchButton.disabled = false;
    }
  }
}

searchSource.addEventListener('change', () => {
  filingSection.disabled = searchSource.value !== 'SEC EDGAR';
});

document.querySelector('#overview-financial-results').append(
  ...[...financialView.querySelector('article.content-panel').children]
    .slice(1).map(element => element.cloneNode(true))
);
function copyResearchResults(source, destination) {
  destination.replaceChildren(...searchResults.filter(({ element }) => element.dataset.source === source)
    .map(({ element }) => {
      const copy = element.cloneNode(true);
      copy.hidden = false;
      return copy;
    }));
}

copyResearchResults('SEC EDGAR', document.querySelector('#overview-search-results'));

const overviewForm = document.querySelector('#research-overview form');
const overviewResults = document.querySelector('.case-results');
const overviewResultsTitle = document.querySelector('#case-results-title');
const overviewTools = document.querySelector('.case-tools');
const overviewBridgeStatus = document.querySelector('#overview-bridge-status');
const overviewBridgeScope = document.querySelector('#overview-bridge-scope');
const overviewBridgeResults = document.querySelector('#overview-bridge-results');
const overviewRun = overviewForm.querySelector('[type="submit"]');
const appleCaseSections = document.querySelectorAll('[data-apple-case]');
const overviewFiling = document.querySelector('#overview-filing');
const overviewFilingStatus = document.querySelector('#overview-filing-status');
const overviewFilingResults = document.querySelector('#overview-filing-results');
const companyKeywords = {
  AAPL: 'Apple', MSFT: 'Microsoft', NVDA: 'NVIDIA',
  GOOG: 'Alphabet Google', GOOGL: 'Alphabet Google', AMZN: 'Amazon', META: 'Meta', TSLA: 'Tesla'
};
let overviewRequest;
let overviewQuery;

function overviewResearchQuery(ticker, endDate) {
  const symbol = ticker.toUpperCase() === 'APPLE' ? 'AAPL' : ticker.toUpperCase();
  const keywords = Object.hasOwn(companyKeywords, symbol) ? companyKeywords[symbol] : symbol;
  const end = endDate || lastSearchDate;
  const first = new Date(end + 'T00:00:00Z');
  first.setUTCDate(first.getUTCDate() - 29);
  return { source: 'Research', symbol, keywords, start: first.toISOString().slice(0, 10), end };
}

function showOverviewResults(query) {
  const showAppleFiling = query.symbol === 'AAPL' && query.end >= appleFiled;
  for (const section of appleCaseSections) section.hidden = !showAppleFiling;
  document.querySelector('#overview-search-title').closest('article').hidden = !isDefaultResearchQuery(query);
  overviewFiling.hidden = showAppleFiling;
  overviewResultsTitle.textContent = showAppleFiling ? 'Supporting Query Results' : query.keywords + ' Research';
  if (showAppleFiling) overviewTools.after(overviewResults);
  else overviewTools.before(overviewResults);
}

function setOverviewScope(query) {
  overviewQuery = query;
  overviewBridgeScope.textContent = query.keywords + ' · ' + query.start + ' to ' + query.end;
}

function resetOverviewResearch() {
  overviewRequest?.abort();
  overviewRequest = undefined;
  overviewRun.disabled = false;
  overviewBridgeStatus.textContent = '';
  const query = overviewResearchQuery('AAPL', '');
  showOverviewResults(query);
  setOverviewScope(query);
  copyResearchResults('Research', overviewBridgeResults);
}

async function loadOverviewFiling(query, translator, signal) {
  if (overviewFiling.hidden) return;
  overviewFilingResults.replaceChildren();
  overviewFilingStatus.textContent = '';
  if (query.symbol === 'META' && query.end >= metaFiled) {
    overviewFilingResults.append(document.querySelector('#meta-filing-snapshot').content.cloneNode(true));
    return;
  }

  if (sampleMode) {
    overviewFilingStatus.textContent = 'No filing for this selection. This edition includes AAPL and META.';
    return;
  }
  overviewFilingStatus.textContent = 'Loading financial statements…';
  try {
    const result = await fetchDashboard('financial-data', { ticker: query.symbol, through: query.end }, signal);
    if (signal.aborted) return;
    if (!result.rows?.length) {
      overviewFilingStatus.textContent = 'No matching financial statements were returned.';
      return;
    }
    const latestPeriod = result.rows.reduce((latest, row) => typeof row[1] === 'string' && row[1] > latest ? row[1] : latest, '');
    const currentRows = result.rows.filter(row => row[1] === latestPeriod);
    overviewFilingStatus.textContent = researchSourceLabel + ' · Income statement · Period ended ' + latestPeriod
      + (result.cached ? ' · Cached' : '');
    renderDashboardTable({ ...result, rows: currentRows }, overviewFilingResults, translator, signal);
  } catch {
    if (!signal.aborted) overviewFilingStatus.textContent = 'Financial statements are temporarily unavailable.';
  }
}

async function runOverviewResearch(query) {
  if (isDefaultResearchQuery(query)) {
    resetOverviewResearch();
    return;
  }
  overviewRequest?.abort();
  const active = new AbortController();
  overviewRequest = active;
  showOverviewResults(query);
  setOverviewScope(query);
  overviewBridgeResults.replaceChildren();
  if (sampleMode) {
    overviewRun.disabled = false;
    void loadOverviewFiling(query, Promise.resolve(null), active.signal);
    const cards = matchingExcerpts(query);
    overviewBridgeResults.replaceChildren(...cards.map(({ element }) => {
      const copy = element.cloneNode(true);
      copy.hidden = false;
      return copy;
    }));
    overviewBridgeStatus.textContent = cards.length ? '' : 'No matching sample notes. Try AAPL with the date left blank.';
    return;
  }
  overviewBridgeStatus.textContent = 'Searching the private research knowledge base…';
  overviewRun.disabled = true;
  const setup = researchTranslator();
  void loadOverviewFiling(query, setup, active.signal);
  try {
    const { results, cached } = await fetchResearch(query, active.signal);
    if (overviewRequest !== active) return;
    const cards = results.map(result => renderLiveExcerpt(result, overviewBridgeResults));
    overviewBridgeStatus.textContent = researchResultCount(results, cached);
    void translateLiveExcerpts(cards, setup, active.signal);
  } catch (error) {
    if (overviewRequest !== active) return;
    const message = error.message || 'Research search is unavailable.';
    overviewBridgeStatus.textContent = message;
  } finally {
    if (overviewRequest === active) overviewRun.disabled = false;
  }
}

resetOverviewResearch();

for (const link of document.querySelectorAll('[data-overview-tool]')) {
  link.addEventListener('click', () => {
    if (link.dataset.overviewTool === 'financial-data') {
      const form = financialView.querySelector('form');
      dashboardRequests.get(form)?.abort();
      form.reset();
      const symbol = overviewQuery.symbol;
      form.elements.ticker.value = symbol;
      form.elements.period.value = symbol === 'AAPL' && overviewQuery.end >= appleFiled ? applePeriod : '';
      financialView.querySelector('[data-dashboard-snapshot]').hidden = !form.elements.period.value;
      financialView.querySelector('[data-dashboard-result]').hidden = true;
      form.querySelector('[type="submit"]').disabled = false;
      if (sampleMode) sampleDashboard(form, 'financial-data', { ticker: symbol, period: form.elements.period.value }, form.querySelector('.query-status'));
      return;
    }
    const query = overviewQuery;
    searchForm.reset();
    searchForm.elements.keywords.value = query.keywords;
    searchForm.elements.start.value = query.start;
    searchForm.elements.end.value = query.end;
    clearLiveSearch();
    filterResearch(query);
  });
}

function matchingExcerpts(query) {
  const words = query.keywords.toLowerCase().split(/\s+/);
  const isFilingSearch = query.source === 'SEC EDGAR';
  return searchResults.filter(({ element, text }) => {
    const { source, date, category } = element.dataset;
    const matchesSection = !isFilingSearch || query.category === 'All sections' || query.category === category;
    return source === query.source && query.start <= date && date <= query.end &&
      matchesSection && words.every(word => text.includes(word));
  });
}

function filterResearch(query) {
  const isFilingSearch = query.source === 'SEC EDGAR';
  const matches = new Set(matchingExcerpts(query));
  for (const item of searchResults) item.element.hidden = !matches.has(item);
  const count = matches.size;

  const label = isFilingSearch ? 'SEC filing section' : 'research excerpt';
  document.querySelector('#search-count').textContent = count
    ? count + ' ' + label + (count === 1 ? '' : 's')
    : 'No matching ' + label + 's.';
  return count;
}

const dashboardRequests = new WeakMap();
const displayNumber = new Intl.NumberFormat('en-US', { maximumFractionDigits: 8 });

function dashboardNode(tag, text) {
  const element = document.createElement(tag);
  if (text !== undefined && text !== null) element.textContent = text;
  return element;
}

function renderDashboardTable(result, container, translator, signal) {
  const table = dashboardNode('table');
  const head = dashboardNode('thead');
  const labels = dashboardNode('tr');
  for (const column of result.columns) {
    const heading = dashboardNode('th', column);
    heading.scope = 'col';
    labels.append(heading);
  }
  head.append(labels);
  table.append(head);
  const body = dashboardNode('tbody');
  const viewport = dashboardNode('div');
  viewport.className = 'case-table';
  for (const values of result.rows) {
    const row = dashboardNode('tr');
    for (const value of values) {
      const cell = dashboardNode('td');
      const english = result.translations && Object.hasOwn(result.translations, value) ? result.translations[value] : '';
      const chinese = typeof value === 'string' && containsChinese(value);
      cell.textContent = typeof value === 'number' ? displayNumber.format(value) : value ?? '—';
      if (chinese && !english && result.verbatim?.includes(value)) {
        cell.lang = 'zh';
      } else if (chinese) {
        const original = dashboardNode('details');
        original.append(dashboardNode('summary', 'Read original'), dashboardNode('span', value));
        cell.replaceChildren(dashboardNode('span', english || 'Original available'), original);
        if (!english) {
          void translator.then(async ready => {
            if (!ready || signal.aborted) return;
            try {
              const translated = await translateResearchText(ready, value, signal);
              if (!signal.aborted && translated.text && !translated.omitted) {
                cell.firstElementChild.textContent = translated.text;
              }
            } catch {
              // The original remains available.
            }
          });
        }
      }
      row.append(cell);
    }
    body.append(row);
  }
  table.append(body);
  viewport.append(table);
  container.append(viewport);
}

async function fetchDashboard(feature, query, signal) {
  const response = await fetch('/api/research/dashboard', {
    method: 'POST', signal, headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...query, feature })
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'The private research knowledge base is unavailable.');
  return { ...result, cached: response.headers.get('X-Query-Cache') === 'HIT' };
}

// Sample mode works on a plain static server. Never submit a query to an API.
function sampleDashboard(form, feature, query, status) {
  const view = form.closest('[data-view]');
  const snapshot = view.querySelector('[data-dashboard-snapshot]');
  const results = view.querySelector('[data-dashboard-result]');
  results.replaceChildren();
  results.hidden = true;
  status.textContent = '';
  if (feature === 'etf-flow-monitor') return;
  let supported = query.date === '2026-12-02';
  if (feature === 'financial-data') {
    const ticker = query.ticker.toUpperCase();
    if (['META', 'META PLATFORMS'].includes(ticker) && (!query.period || query.period === '2026-09-30')) {
      snapshot.hidden = true;
      results.append(document.querySelector('#meta-filing-snapshot').content.cloneNode(true));
      results.hidden = false;
      return;
    }
    supported = ['APPLE', 'AAPL'].includes(ticker) && (!query.period || query.period === applePeriod);
  } else if (feature === 'market-brief') {
    supported &&= query.frequency === 'daily';
    for (const section of snapshot.querySelectorAll('[data-sample-section]')) {
      section.hidden = Boolean(query.section) && section.dataset.sampleSection !== query.section;
    }
  } else if (feature === 'trending-topics') {
    supported &&= query.window === 'week';
    for (const row of snapshot.querySelectorAll('tbody tr')) {
      row.hidden = Boolean(query.category) && row.cells[1].textContent.toLowerCase().replace(' ', '_') !== query.category;
    }
  } else if (feature === 'liquidity-screen') {
    supported &&= query.strategy === 'inflow' && query.view === 'current';
  } else if (feature === 'new-mentions') {
    supported &&= query.window === '30';
  } else if (feature === 'watchlist-scan') {
    supported = query.date === '2026-12-01' && ['smp01', 'fern bay freight'].includes(query.ticker.toLowerCase());
  }
  snapshot.hidden = !supported;
  if (!supported) {
    status.textContent = feature === 'financial-data' ? 'Try AAPL or META with no optional period.' :
      'No sample matches. Reload this page to restore the sample filters.';
  }
}

async function runDashboard(form, feature, query, status) {
  if (sampleMode) return sampleDashboard(form, feature, query, status);
  dashboardRequests.get(form)?.abort();
  const controller = new AbortController();
  dashboardRequests.set(form, controller);
  const view = form.closest('[data-view]');
  const results = view.querySelector('[data-dashboard-result]');
  const snapshot = view.querySelector('[data-dashboard-snapshot]');
  const button = form.querySelector('[type="submit"]');
  const appleFiling = feature === 'financial-data' && ['AAPL', 'APPLE'].includes(query.ticker.toUpperCase())
    && (!query.period || query.period === '2026-09-26');
  const useReviewedNames = feature === 'new-mentions' || feature === 'liquidity-screen';
  const setup = useReviewedNames ? Promise.resolve(null) : researchTranslator();
  button.disabled = true;
  results.hidden = true;
  results.replaceChildren();
  status.textContent = 'Loading from the private research knowledge base…';
  try {
    const result = await fetchDashboard(feature, query, controller.signal);
    if (controller.signal.aborted) return;
    if (snapshot) snapshot.hidden = !appleFiling || Boolean(result.rows?.length);
    results.append(dashboardNode('h2', feature === 'etf-flow-monitor' ? 'ETF Daily Quotes' : 'Results'));
    results.append(dashboardNode('p', [
      researchSourceLabel, result.date || query.date || query.session || query.period, result.cached ? 'Cached' : ''
    ].filter(Boolean).join(' · ')));
    if (result.articles?.length) {
      const cards = result.articles.map(article => renderLiveExcerpt(article, results));
      void translateLiveExcerpts(cards, setup, controller.signal);
    } else if (result.rows?.length) {
      if (useReviewedNames) {
        const reviewedNames = new Map(
          [...snapshot.querySelectorAll('tbody tr')].map(row =>
            [row.cells[0].textContent.trim(), row.cells[1].textContent.trim()])
        );
        const rows = result.rows.map(row => row.map((value, column) => {
          const translated = column === 1 && reviewedNames.has(row[0])
            ? reviewedNames.get(row[0])
            : result.translations && Object.hasOwn(result.translations, value) ? result.translations[value] : value;
          return typeof translated === 'string' && containsChinese(translated) ? '—' : translated;
        }));
        renderDashboardTable({ ...result, rows, translations: {} }, results, setup, controller.signal);
        if (rows.some(([, name]) => name === '—' || name == null || name === '')) {
          results.append(dashboardNode('p', 'A dash in the Company column indicates that an English name is unavailable.'));
        }
      } else {
        renderDashboardTable(result, results, setup, controller.signal);
      }
      if (!useReviewedNames && Object.keys(result.translations ?? {}).length) {
        results.append(dashboardNode('p', 'English labels translated by Azure Translator.'));
      }
    } else {
      results.append(dashboardNode('p', appleFiling
        ? 'The private research knowledge base returned no matching figures. The Apple SEC filing is shown below.'
        : 'No matching results. Try a different date or filter.'));
    }
    results.hidden = false;
    status.textContent = '';
  } catch (error) {
    if (!controller.signal.aborted) {
      if (snapshot && appleFiling) snapshot.hidden = false;
      status.textContent = 'The query could not load. Try again shortly.';
    }
  } finally {
    if (dashboardRequests.get(form) === controller) button.disabled = false;
  }
}

for (const form of document.querySelectorAll('.query-form')) {
  const feature = form.closest('[data-view]').id;
  const status = form.querySelector('.query-status');
  form.addEventListener('submit', event => {
    event.preventDefault();
    const query = Object.fromEntries([...new FormData(form)].map(([key, value]) => [key, value.trim()]));
    for (const input of form.querySelectorAll('[data-iso-date]')) {
      if (!query[input.name] && input.getAttribute('aria-required') !== 'true') continue;
      if (!isSessionDate(query[input.name])) {
        const label = input.labels[0].querySelector('.query-field-label').textContent;
        status.textContent = label + ' must be a valid date in YYYY-MM-DD format.';
        input.focus();
        return;
      }
    }
    if (feature === 'research-search') {
      if (!query.keywords) {
        status.textContent = 'Enter search keywords.';
        return;
      }
      if (query.start > query.end) {
        status.textContent = 'Start date must be on or before end date.';
        return;
      }
      clearLiveSearch();
      if (sampleMode) {
        filterResearch(query);
        status.textContent = '';
        return;
      }
      if (query.source === 'Research') {
        if (isDefaultResearchQuery(query)) {
          filterResearch(query);
          status.textContent = '';
        } else {
          cachedResults.hidden = true;
          document.querySelector('#search-count').textContent = '';
          runLiveSearch(query, status);
        }
        return;
      }
      filterResearch(query);
      status.textContent = query.start < firstSearchDate || query.end > lastSearchDate
        ? 'Showing matches from the available SEC filing collection only.' : '';
      return;
    }
    if (feature === 'etf-flow-monitor') {
      etfMonitor.cancel();
      if (query.comparison && query.comparison >= query.session) {
        status.textContent = 'Comparison session must be earlier than the selected session.';
        return;
      }
      etfMonitor.load(query);
      status.textContent = '';
      return;
    }
    if (feature === 'research-overview') {
      status.textContent = '';
      runOverviewResearch(overviewResearchQuery(query.ticker, query.end));
      return;
    }
    runDashboard(form, feature, query, status);
  });

  if (feature === 'etf-flow-monitor') {
    form.addEventListener('input', () => etfMonitor.cancelQuery());
  }

  form.addEventListener('reset', () => {
    status.textContent = '';
    if (feature === 'research-overview') resetOverviewResearch();
    if (feature === 'research-search') {
      clearLiveSearch();
      filingSection.disabled = true;
      filterResearch(defaultResearchQuery);
      for (const excerpt of form.closest('[data-view]').querySelectorAll('#search-results article details')) {
        excerpt.open = false;
      }
    }
    const more = form.querySelector('.query-more');
    if (more) more.open = false;
  });
}

showView(false);

// 研究页只在本地切换已核对的历史结果。
for (const group of document.querySelectorAll('[data-study-switch]')) {
  const choices = group.querySelectorAll('.study-choices button');
  for (const choice of choices) {
    choice.addEventListener('click', () => {
      for (const item of choices) {
        const active = item === choice;
        item.setAttribute('aria-pressed', String(active));
        document.getElementById(item.getAttribute('aria-controls')).hidden = !active;
      }
    });
  }
}

// Hero "Explore the demo": move focus to the ticker field of the overview form.
document.querySelector('[data-demo-focus]')?.addEventListener('click', () => {
  const ticker = overviewForm.elements.ticker;
  ticker.scrollIntoView({ block: 'center' });
  ticker.focus({ preventScroll: true });
  ticker.select();
});

// Top navigation: close the Workbench menu after a choice, an outside click, or Escape.
const navMenu = document.querySelector('.nav-menu');
if (navMenu) {
  const closeNavMenu = () => { navMenu.open = false; };
  window.addEventListener('hashchange', closeNavMenu);
  navMenu.addEventListener('click', event => { if (event.target.closest('a')) closeNavMenu(); });
  document.addEventListener('click', event => { if (!navMenu.contains(event.target)) closeNavMenu(); });
  navMenu.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || !navMenu.open) return;
    closeNavMenu();
    navMenu.querySelector('summary').focus();
  });
}
