// Bump when the shape or wording of cached results changes, so earlier entries are not served.
const queryCacheVersion = 3;
const queryCacheMaxBytes = 256 * 1024;
const queryCacheMaxEntries = 2048;
const minute = 60_000;
const day = 1440 * minute;

function queryCacheLifetime(payload, through, now) {
  if (!(payload.results ?? payload.rows ?? payload.articles)?.length) return 5 * minute;
  // A partial translation is kept briefly: long enough to spare the translation quota, short enough to recover.
  if (payload.translationIncomplete) return 30 * minute;
  return through < new Date(now - 7 * day).toISOString().slice(0, 10) ? 30 * day : 15 * minute;
}

function queryCacheScope(env) {
  if (!env.DB || !hasResearchService(env)) return null;
  return [env.RESEARCH_MCP_URL, env.RESEARCH_MCP_KEY.trim(), env.AZURE_TRANSLATOR_URL];
}

async function cachedBridgeQuery(env, requestKey, through, load) {
  let key;
  try {
    const scope = queryCacheScope(env);
    if (scope) {
      const translateScope = [env.AZURE_TRANSLATOR_SEARCH_SCOPE, env.AZURE_TRANSLATOR_DASHBOARD_SCOPE,
        Boolean(env.AZURE_TRANSLATOR_KEY?.trim() && env.AZURE_TRANSLATOR_REGION?.trim())];
      key = bridgeBase64(await digest(JSON.stringify([queryCacheVersion, scope, translateScope, requestKey])));
      const row = await env.DB.prepare(
        'SELECT payload FROM query_cache WHERE cache_key = ? AND expires_at > ?'
      ).bind(key, Date.now()).first();
      if (row) return json(JSON.parse(row.payload), 200, { 'X-Query-Cache': 'HIT' });
    }
  } catch {
    key = undefined;
    console.warn('Query cache read unavailable');
  }

  const result = await load();
  const payload = JSON.stringify(result);
  if (!key || new TextEncoder().encode(payload).length > queryCacheMaxBytes) {
    return json(result, 200, { 'X-Query-Cache': 'BYPASS' });
  }

  const now = Date.now();
  try {
    await env.DB.batch([
      env.DB.prepare('DELETE FROM query_cache WHERE expires_at <= ?').bind(now),
      env.DB.prepare(
        'INSERT INTO query_cache (cache_key, payload, cached_at, expires_at) VALUES (?, ?, ?, ?) ' +
        'ON CONFLICT(cache_key) DO UPDATE SET payload = excluded.payload, cached_at = excluded.cached_at, expires_at = excluded.expires_at'
      ).bind(key, payload, now, now + queryCacheLifetime(result, through, now)),
      env.DB.prepare('DELETE FROM query_cache WHERE cache_key IN (' +
        'SELECT cache_key FROM query_cache ORDER BY cached_at DESC, cache_key DESC LIMIT -1 OFFSET ?)'
      ).bind(queryCacheMaxEntries)
    ]);
    return json(result, 200, { 'X-Query-Cache': 'MISS' });
  } catch {
    console.warn('Query cache write unavailable');
    return json(result, 200, { 'X-Query-Cache': 'BYPASS' });
  }
}
