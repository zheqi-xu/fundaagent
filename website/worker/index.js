const baseHeaders = {
  'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'no-referrer',
  'X-Frame-Options': 'DENY'
};

class RequestError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

function json(body, status = 200, headers = {}) {
  return Response.json(body, { status, headers: { ...baseHeaders, 'Cache-Control': 'no-store', ...headers } });
}

async function parse(request) {
  const origin = new URL(request.url).origin;
  if (request.headers.get('Origin') !== origin ||
      request.headers.get('Sec-Fetch-Site') === 'cross-site') {
    throw new RequestError(403, 'Submit from this site.');
  }
  if (request.headers.get('Content-Type')?.split(';')[0].trim() !== 'application/json') {
    throw new RequestError(415, 'Expected JSON.');
  }
  const limit = 8192;
  if (!request.body || Number(request.headers.get('Content-Length')) > limit) {
    throw new RequestError(413, 'Invalid request size.');
  }
  const reader = request.body.getReader();
  const decoder = new TextDecoder('utf-8', { fatal: true });
  let size = 0;
  let raw = '';
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > limit) {
        await reader.cancel();
        throw new RequestError(413, 'Request is too large.');
      }
      raw += decoder.decode(value, { stream: true });
    }
    const value = JSON.parse(raw + decoder.decode());
    if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error();
    return value;
  } catch (error) {
    if (error instanceof RequestError) throw error;
    throw new RequestError(400, 'Invalid JSON.');
  }
}

async function digest(value) {
  return new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(value)));
}

function validDate(value) {
  if (!/^20\d{2}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(value + 'T00:00:00Z');
  return Number.isFinite(date.valueOf()) && date.toISOString().slice(0, 10) === value;
}

function hasResearchService(env) {
  return Boolean(env.RESEARCH_MCP_URL?.trim() && env.RESEARCH_MCP_KEY?.trim());
}

function serviceUrl(value) {
  const url = new URL(value);
  if (url.protocol !== 'https:' || url.username || url.password || url.hash) {
    throw new RequestError(503, 'Service configuration unavailable.');
  }
  return url;
}

export default {
  async fetch(request, env, ctx) {
    const { pathname } = new URL(request.url);
    try {
      if (pathname.startsWith('/api/research/') && !hasResearchService(env)) {
        return json({ error: 'This sample uses local data only.' }, 503);
      }
      if (pathname === '/api/research/dashboard') {
        if (request.method !== 'POST') return json({ error: 'Method not allowed.' }, 405);
        return await dashboardSearch(request, env, ctx);
      }
      if (pathname === '/api/research/search') {
        if (request.method !== 'POST') return json({ error: 'Method not allowed.' }, 405);
        return await searchBridge(request, env, ctx);
      }
      const asset = Object.hasOwn(assets, pathname) ? assets[pathname] : null;
      if (!asset) return new Response('Not found', { status: 404, headers: baseHeaders });
      if (!['GET', 'HEAD'].includes(request.method)) return new Response(null, { status: 405 });
      let body = request.method === 'HEAD' ? null : Uint8Array.from(atob(asset.body), c => c.charCodeAt(0));
      if (body && pathname === '/' && hasResearchService(env)) {
        body = new TextDecoder().decode(body).replace('data-source-mode="sample"', 'data-source-mode="online"');
      }
      return new Response(body, {
        headers: {
          ...baseHeaders,
          'Content-Type': asset.type,
          'Cache-Control': 'no-cache'
        }
      });
    } catch (error) {
      if (error instanceof RequestError) return json({ error: error.message }, error.status);
      return json({ error: 'Temporarily unavailable. Please try again.' }, 503);
    }
  }
};
