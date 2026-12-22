function dashboardDate(value) {
  if (typeof value !== 'string' || !validDate(value)) throw new RequestError(400, 'Enter a valid date.');
  return value;
}

function dashboardChoice(value, allowed) {
  if (!allowed.includes(value)) throw new RequestError(400, 'Choose a valid query option.');
  return value;
}

function dashboardTicker(value) {
  if (typeof value !== 'string' || !/^[A-Za-z0-9.^:/_-]{1,24}$/.test(value)) {
    throw new RequestError(400, 'Enter a valid ticker.');
  }
  return value.toUpperCase() === 'APPLE' ? 'AAPL' : value.toUpperCase();
}

function briefIssue(date, period) {
  if (period === 'daily') return date.replaceAll('-', '');
  if (period === 'monthly') return date.slice(0, 7);
  const thursday = new Date(date + 'T00:00:00Z');
  thursday.setUTCDate(thursday.getUTCDate() + 3 - ((thursday.getUTCDay() + 6) % 7));
  const year = thursday.getUTCFullYear();
  const week = 1 + Math.floor((thursday - Date.UTC(year, 0, 1)) / 604800000);
  return year + '-W' + String(week).padStart(2, '0');
}

function dashboardQuery(feature, q) {
  switch (feature) {
    case 'market-brief': {
      const date = dashboardDate(q.date);
      const period = dashboardChoice(q.frequency, ['daily', 'weekly', 'monthly']);
      const section = dashboardChoice(q.section, ['', 'macro', 'market', 'industry']);
      return ['market_digest', { period, key: briefIssue(date, period), variant: 'full', ...(section && { section }) }];
    }
    case 'trending-topics': {
      const window = dashboardChoice(q.window, ['24h', 'week', 'halfmonth', 'month']);
      const category = dashboardChoice(q.category, ['', 'company', 'sector', 'macro_factor']);
      return ['hotword_cloud', { view: 'cloud', day: dashboardDate(q.date), window, ...(category && { category }) }];
    }
    case 'liquidity-screen':
      return ['liquidity_core', { as_of_date: dashboardDate(q.date), strategy: dashboardChoice(q.strategy, ['inflow', 'outflow']), view: dashboardChoice(q.view, ['current', 'new']), limit: 30 }];
    case 'watchlist-scan': {
      const date = dashboardDate(q.date);
      const value = q.ticker;
      if (typeof value !== 'string' || !/^[\p{L}\p{N} .^:/_-]{1,40}$/u.test(value) || !value.trim()) {
        throw new RequestError(400, 'Enter a company name or ticker.');
      }
      const ticker = value.trim().toUpperCase();
      const company = { AAPL: 'Apple', MSFT: 'Microsoft', NVDA: 'NVIDIA', AMZN: 'Amazon', GOOG: 'Google', GOOGL: 'Google' };
      return ['watchlist_scan', { start_date: date, end_date: date, watchlist: { company: [Object.hasOwn(company, ticker) ? company[ticker] : value.trim()] }, limit: 20 }];
    }
    case 'new-mentions':
      return ['new_stock_radar', { as_of_date: dashboardDate(q.date), window: Number(dashboardChoice(q.window, ['7', '15', '30'])), limit: 30 }];
    case 'financial-data': {
      const ticker = dashboardTicker(q.ticker);
      const end = q.period || q.through ? dashboardDate(q.period || q.through) : '2026-12-01';
      const prior = new Date(end + 'T00:00:00Z');
      prior.setUTCDate(prior.getUTCDate() - 365);
      return ['market_data', { dataset: 'fundamentals', symbols: [ticker], statement: ['income'], start: q.period ? end : prior.toISOString().slice(0, 10), end, limit: 60 }];
    }
    default: throw new RequestError(400, 'Unknown research feature.');
  }
}

const boardLabels = { '主板': 'Main Board', '创业板': 'ChiNext', '科创板': 'STAR Market', '北交所': 'Beijing Stock Exchange' };
const topicLabels = { company: 'Company', sector: 'Sector', macro_factor: 'Macro factor' };

// "双创" groups ChiNext and STAR Market. The ticker prefix tells them apart.
function boardName(board, code) {
  if (board === '双创') {
    const ticker = String(code ?? '');
    return /^68/.test(ticker) ? 'STAR Market' : /^30/.test(ticker) ? 'ChiNext' : 'ChiNext / STAR Market';
  }
  return boardLabels[board] || board;
}

function dashboardOutput(feature, data) {
  // Company names are shown as written (or from the reviewed name table), never machine-translated.
  const names = new Set();
  const named = value => {
    if (typeof value === 'string' && containsChinese(value)) names.add(value);
    return value;
  };
  function table(columns, items, cells, date = '') {
    return { columns, rows: (Array.isArray(items) ? items : []).slice(0, 60).map(cells), date, names };
  }

  switch (feature) {
    case 'market-brief': {
      const brief = data.data ?? data;
      return { date: brief.key, articles: typeof brief.content === 'string' && brief.content.trim()
        ? [{ title: typeof brief.title === 'string' ? brief.title : 'Market brief', excerpt: brief.content, date: brief.key || '', similarity: null }] : [] };
    }
    case 'trending-topics': {
      const groups = Array.isArray(data.cloud) ? data.cloud : [];
      const topics = groups.flatMap(group => (Array.isArray(group.topics) ? group.topics : [])
        .map(topic => ({ ...topic, prominence: group.prominence })));
      return table(['Topic', 'Type', 'Prominence'], topics, x => [x.category === 'company' ? named(x.name) : x.name, topicLabels[x.category] || x.category, x.prominence], data.day);
    }
    case 'liquidity-screen':
      return table(['Ticker', 'Company', 'Board', 'Close (CNY)', 'Reported change (%)', '5-day average turnover (CNY 100m)', 'Research coverage (15 days)'],
        data.rows, x => [x.code, named(x.name), boardName(x.board, x.code), x.close, x.chg_pct, x.vol_ma5, x.coverage_15d], data.as_of);
    case 'watchlist-scan':
      return table(['Research source', 'Publication date'], data.chunks, x => [x.doc_name, x.chunk_date]);
    case 'new-mentions':
      return table(['Ticker', 'Company', 'Board', 'Mentions'], data.new_stocks,
        x => [x.code, named(x.name), boardName(x.board, x.code), x.mention_chunks], data.as_of_date);
    case 'financial-data':
      return table(['Ticker', 'Period end', 'Financial item', 'Reported value', 'Currency', 'Source'], data.rows,
        x => [x.symbol, x.period_end, x.concept_name || x.concept_code, x.value, x.currency, x.source]);
  }
}

async function dashboardSearch(request, env, ctx) {
  const q = await parse(request);
  const [name, args] = dashboardQuery(q.feature, q);
  let through = args.end ?? args.as_of_date ?? args.end_date ?? args.day ?? q.date;
  if (name === 'market_digest' && args.period !== 'daily') {
    const date = new Date(q.date + 'T00:00:00Z');
    if (args.period === 'weekly') {
      date.setUTCDate(date.getUTCDate() + (7 - date.getUTCDay()) % 7);
    } else {
      date.setUTCMonth(date.getUTCMonth() + 1, 0);
    }
    through = date.toISOString().slice(0, 10);
  }
  return cachedBridgeQuery(env, [q.feature, name, args], through, () => loadDashboard(q.feature, name, args, env, ctx));
}

async function loadDashboard(feature, name, args, env, ctx) {
  const connection = await bridgeSession(env);
  try {
    const { result } = await bridgeRpc(connection, 'tools/call', { name, arguments: args }, 2);
    if (result.isError) throw new RequestError(502, 'The private research knowledge base could not complete this query.');
    const encoded = result.content?.find(entry => entry.type === 'text')?.text;
    const payload = result.structuredContent ?? (encoded ? JSON.parse(encoded) : {});
    const output = dashboardOutput(feature, payload.result ?? payload.data ?? payload);
    const labels = new Map();
    const names = output.names ?? new Set();
    delete output.names;
    const fixed = {};
    for (const row of output.rows ?? []) {
      for (const cell of row) {
        if (typeof cell !== 'string' || !containsChinese(cell)) continue;
        if (Object.hasOwn(fixedLabels, cell)) fixed[cell] = fixedLabels[cell];
        else if (!names.has(cell) && !labels.has(cell)) labels.set(cell, { title: cell, excerpt: '' });
      }
    }
    if (!await translateSearchResults(output.articles ?? [...labels.values()], env, 'public-dashboard-fields')) {
      output.translationIncomplete = true;
    }
    output.translations = { ...Object.fromEntries([...labels].flatMap(([source, item]) =>
      item.englishTitle ? [[source, item.englishTitle]] : [])), ...fixed };
    // Names without a reviewed English form are displayed in the original script.
    output.verbatim = [...names].filter(name => !Object.hasOwn(fixed, name));
    return output;
  } finally {
    ctx.waitUntil(closeBridgeSession(connection));
  }
}
