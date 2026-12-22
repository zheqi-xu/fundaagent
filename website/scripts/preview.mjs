// Loopback preview of the built Worker. No credentials, service bindings or live requests.
import { createServer } from 'node:http';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const port = Number(process.argv[2] || 4173);
const bundle = resolve(process.argv[3] || 'dist/server/index.js');
const { default: worker } = await import(pathToFileURL(bundle));
const host = '127.0.0.1';
const origin = 'http://' + host + ':' + port;

createServer(async (req, res) => {
  if (!['GET', 'HEAD'].includes(req.method)) {
    res.writeHead(405, { Allow: 'GET, HEAD' }).end();
    return;
  }
  try {
    const response = await worker.fetch(new Request(new URL(req.url, origin), { method: req.method }), {}, {});
    res.writeHead(response.status, Object.fromEntries(response.headers));
    res.end(Buffer.from(await response.arrayBuffer()));
  } catch {
    res.writeHead(500).end('Preview unavailable.');
  }
}).listen(port, host, () => console.log('Local sample at ' + origin + '/'));
