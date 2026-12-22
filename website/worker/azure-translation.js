// Sample dictionary. Configure the service only for approved display fields.
const companyNames = { '蕨港货运': 'Fern Bay Freight', '榆门配件': 'Elm Gate Parts' };
const marketTerms = { '家电维修': 'Appliance repair', '家庭支出': 'Household spending' };
const fixedLabels = { ...marketTerms, ...companyNames };
const companyPattern = new RegExp(Object.keys(companyNames).sort((a, b) => b.length - a.length).join('|'), 'gu');
const azureBatchLimit = 9_000;
// The free tier admits about 33,300 characters a minute (2 million an hour, sliding window).
// One request stays below that so its batches are not rejected with HTTP 429.
const azureRequestLimit = 30_000;
const azureMarker = /ZXQ\s*(\d+)\s*QXZ/gi;

function azureHtml(text) {
  return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
    .replace(azureMarker, '<span class="notranslate">$&</span>')
    .replace(companyPattern, name =>
      '<mstrans:dictionary translation="' + companyNames[name].replaceAll('&', '&amp;') + '">' + name + '</mstrans:dictionary>');
}

function azurePlainText(html) {
  const entities = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ' };
  return html.replace(/<\/?(?:span|div|mstrans:dictionary)\b[^>]*>/gi, '').replace(
    /&(#x[0-9a-f]+|#\d+|amp|lt|gt|quot|apos|nbsp);/gi, (entity, name) => {
      const value = name.toLowerCase();
      if (!value.startsWith('#')) return entities[value] ?? entity;
      const decimal = !value.startsWith('#x');
      const point = parseInt(value.slice(decimal ? 1 : 2), decimal ? 10 : 16);
      return point <= 0x10FFFF ? String.fromCodePoint(point) : entity;
    }
  );
}

async function azureBatch(passages, env) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 9000);
  try {
    const endpoint = serviceUrl(env.AZURE_TRANSLATOR_URL);
    endpoint.search = new URLSearchParams({ 'api-version': '3.0', from: 'zh-Hans', to: 'en', textType: 'html' });
    const response = await fetch(endpoint, {
      method: 'POST',
      redirect: 'manual',
      signal: controller.signal,
      headers: {
        'Ocp-Apim-Subscription-Key': env.AZURE_TRANSLATOR_KEY.trim(),
        'Ocp-Apim-Subscription-Region': env.AZURE_TRANSLATOR_REGION.trim(),
        'Content-Type': 'application/json'
      },
      body: JSON.stringify(passages.map(({ html }) => ({ Text: html })))
    });
    if (!response.ok) {
      console.warn('Azure Translator search batch rejected', response.status);
      return;
    }
    const translated = await response.json();
    if (!Array.isArray(translated) || translated.length !== passages.length) return;
    for (const [index, part] of passages.entries()) {
      const output = translated[index]?.translations?.find(item => item.to === 'en')?.text;
      if (typeof output === 'string') {
        part.english = restoreFinancialPassage(part.masked, part.values, azurePlainText(output), azureMarker);
      }
    }
  } catch (error) {
    console.warn('Azure Translator search batch failed', error?.name || 'Error');
  } finally {
    clearTimeout(timer);
  }
}

async function translateSearchResults(results, env, scope = 'public-search-excerpts') {
  const approved = scope === 'public-dashboard-fields'
    ? env.AZURE_TRANSLATOR_DASHBOARD_SCOPE === scope
    : env.AZURE_TRANSLATOR_SEARCH_SCOPE === scope;
  if (!approved || !env.AZURE_TRANSLATOR_URL?.trim() ||
      !env.AZURE_TRANSLATOR_KEY?.trim() || !env.AZURE_TRANSLATOR_REGION?.trim()) return true;

  const fields = [];
  for (const result of results) {
    for (const field of ['title', 'excerpt']) {
      const source = result[field];
      if (!containsChinese(source)) continue;
      const lines = source.split('\n').map(line => {
        const parts = line.match(/[^。！？；]+[。！？；]*|[。！？；]+/g) ?? [line];
        return parts.map(text => {
          if (!containsChinese(text)) return { english: text };
          const protectedText = financialTokens(text);
          const html = azureHtml(protectedText.masked);
          return { ...protectedText, html, requiresTranslation: true };
        });
      });
      fields.push({ result, field, lines });
    }
  }
  // Interleave passages so a long first result cannot use the entire request budget.
  const queues = fields.map(({ lines }) => lines.flat().filter(part => part.requiresTranslation));
  const maxPassages = Math.max(0, ...queues.map(queue => queue.length));
  const batches = [];
  let batch;
  let total = 0;
  for (let index = 0; index < maxPassages; index++) {
    for (const queue of queues) {
      const part = queue[index];
      if (!part || part.html.length > azureBatchLimit || total + part.html.length > azureRequestLimit) continue;
      if (!batch || batch.length + part.html.length > azureBatchLimit || batch.passages.length >= 100) {
        batch = { length: 0, passages: [] };
        batches.push(batch);
      }
      batch.length += part.html.length;
      total += part.html.length;
      batch.passages.push(part);
    }
  }
  await Promise.all(batches.map(({ passages }) => azureBatch(passages, env)));

  // Reports whether every passage came back, so callers can avoid caching a partial translation for long.
  let complete = true;
  for (const { result, field, lines } of fields) {
    const parts = lines.flat();
    if (parts.some(part => part.requiresTranslation && part.english == null)) complete = false;
    if (!parts.some(part => part.requiresTranslation && part.english)) continue;
    if (field === 'title' && parts.some(part => part.english == null)) continue;
    result[field === 'title' ? 'englishTitle' : 'englishExcerpt'] = lines
      .map(line => line.map(part => part.english).filter(Boolean).join(' '))
      .join('\n').replace(/\n{3,}/g, '\n\n').trim();
    if (field === 'excerpt' && parts.some(part => part.requiresTranslation && part.english == null)) {
      result.englishExcerptPartial = true;
    }
  }
  return complete;
}
