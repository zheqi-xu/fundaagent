function bridgeBase64(bytes) {
  return btoa(String.fromCharCode(...bytes)).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '');
}

async function bridgeFetch(endpoint, init) {
  // 手动拒绝跳转，兼容较早的 Worker 配置，并防止凭据跟随跳转。
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 15_000);
  try {
    return await fetch(endpoint, { ...init, redirect: 'manual', signal: controller.signal });
  } catch (error) {
    const reason = String(error?.message || '').toLowerCase();
    const category = /allowlist|not allowed|blocked|denied|policy/.test(reason) ? 'network policy'
      : /timeout|abort/.test(reason) ? 'timeout'
      : /dns|resolve/.test(reason) ? 'DNS'
      : /tls|certificate/.test(reason) ? 'TLS'
      : /fetch|network|connect/.test(reason) ? 'network request'
      : 'runtime error';
    console.warn('Research upstream request failed', category);
    throw new RequestError(502, 'FundaAgent could not reach the private research knowledge base.');
  } finally {
    clearTimeout(timeout);
  }
}

async function bridgeRpc({ endpoint, headers }, method, params, id) {
  const response = await bridgeFetch(endpoint, {
    method: 'POST', headers,
    body: JSON.stringify({ jsonrpc: '2.0', id, method, params })
  });
  if (response.status === 401 || response.status === 403) throw new RequestError(503, 'Live search needs owner authorization.');
  if (response.status === 429) throw new RequestError(429, 'The private research knowledge base has reached its query limit.');
  if (!response.ok) throw new RequestError(502, 'The private research knowledge base could not complete the query.');
  if (id === undefined) return {};
  let reply;
  if (response.headers.get('Content-Type')?.startsWith('text/event-stream')) {
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    try {
      while (!reply) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        if (buffer.length > 1_000_000) throw new Error('Invalid response length');
        const events = buffer.split(/\r?\n\r?\n/);
        buffer = events.pop();
        for (const event of events) {
          const payload = event.split(/\r?\n/).filter(line => line.startsWith('data:'))
            .map(line => line.slice(5).trimStart()).join('\n');
          if (!payload) continue;
          const message = JSON.parse(payload);
          if (message.id === id) { reply = message; break; }
        }
      }
    } finally {
      await reader.cancel().catch(() => {});
    }
  } else {
    reply = await response.json();
  }
  if (reply?.id !== id || reply.error || !reply.result) {
    throw new RequestError(502, 'The private research knowledge base returned an unsuccessful response.');
  }
  return { result: reply.result, session: response.headers.get('Mcp-Session-Id') };
}

async function bridgeSession(env) {
  const endpoint = serviceUrl(env.RESEARCH_MCP_URL);
  const access = env.RESEARCH_MCP_KEY.trim();
  const headers = new Headers({
    Authorization: 'Bearer ' + access,
    'Content-Type': 'application/json', Accept: 'application/json, text/event-stream'
  });
  const { result, session } = await bridgeRpc({ endpoint, headers }, 'initialize', {
    protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'FundaAgent', version: '1.0.0' }
  }, 1);
  if (!['2025-03-26', '2025-06-18', '2025-11-25', '2026-07-28'].includes(result.protocolVersion)) {
    throw new RequestError(502, 'The private research knowledge base returned an unsupported protocol version.');
  }
  headers.set('MCP-Protocol-Version', result.protocolVersion);
  if (session) headers.set('Mcp-Session-Id', session);
  await bridgeRpc({ endpoint, headers }, 'notifications/initialized', undefined);
  return { endpoint, headers };
}

async function closeBridgeSession({ endpoint, headers }) {
  if (headers.has('Mcp-Session-Id')) {
    await bridgeFetch(endpoint, { method: 'DELETE', headers }).catch(() => {});
  }
}

async function searchBridge(request, env, ctx) {
  const data = await parse(request);
  const { start, end } = data;
  const keywords = typeof data.keywords === 'string' ? data.keywords.trim() : '';
  if (!keywords || keywords.length > 160 || typeof start !== 'string' || typeof end !== 'string' ||
      !validDate(start) || !validDate(end) || start > end) {
    throw new RequestError(400, 'Enter keywords and a valid date range.');
  }
  return cachedBridgeQuery(env, ['search', keywords, start, end], end, () => loadBridgeSearch(keywords, start, end, env, ctx));
}

async function loadBridgeSearch(keywords, start, end, env, ctx) {
  const connection = await bridgeSession(env);
  try {
    const { result } = await bridgeRpc(connection, 'tools/call', {
      name: 'rag_search', arguments: {
        question: keywords, top_n: 10,
        metadata_filter: { logic: 'and', conditions: [
          { name: 'date', comparison_operator: '>=', value: start },
          { name: 'date', comparison_operator: '<=', value: end }
        ] }
      }
    }, 2);
    if (result.isError) throw new RequestError(502, 'The private research knowledge base could not complete the search.');
    const encoded = result.content?.find(entry => entry.type === 'text')?.text;
    const payload = result.structuredContent ?? (encoded ? JSON.parse(encoded) : {});
    const chunks = (payload.result ?? payload.data ?? payload).chunks;
    if (!Array.isArray(chunks)) throw new RequestError(502, 'The private research knowledge base returned an unexpected search response.');
    const results = chunks.map(chunk => ({
      title: typeof chunk.doc_name === 'string' ? chunk.doc_name : '',
      date: typeof chunk.date === 'string' ? chunk.date : '',
      similarity: typeof chunk.similarity === 'number' ? chunk.similarity : null,
      excerpt: typeof chunk.content_with_weight === 'string' ? chunk.content_with_weight : ''
    }));
    const complete = await translateSearchResults(results, env);
    return complete ? { results } : { results, translationIncomplete: true };
  } finally {
    ctx.waitUntil(closeBridgeSession(connection));
  }
}
