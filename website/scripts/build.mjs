import { mkdir, readFile, writeFile } from 'node:fs/promises';

const files = [
  ['/', 'index.html', 'text/html; charset=utf-8'],
  ['/sample-market.mjs', 'sample-market.mjs', 'text/javascript; charset=utf-8'],
  ['/etf-charts.mjs', 'etf-charts.mjs', 'text/javascript; charset=utf-8'],
  ['/etf-snapshot.mjs', 'etf-snapshot.mjs', 'text/javascript; charset=utf-8'],
  ['/research-translation.mjs', 'research-translation.mjs', 'text/javascript; charset=utf-8'],
  ['/site.js', 'site.js', 'text/javascript; charset=utf-8'],
  ['/site.css', 'site.css', 'text/css; charset=utf-8'],
  ['/workbench.css', 'workbench.css', 'text/css; charset=utf-8'],
  ['/fundaagent-mark.png', 'fundaagent-mark.png', 'image/png']
];
const assets = Object.fromEntries(await Promise.all(files.map(async ([url, file, type]) => [
  url, { type, body: (await readFile('web/' + file)).toString('base64') }
])));
const outputDir = process.argv[2] || 'dist/server';
await mkdir(outputDir, { recursive: true });
const translationSupport = (await readFile('web/research-translation.mjs', 'utf8')).replace(/^export /gm, '');
const worker = await Promise.all(['azure-translation.js', 'query-cache.js', 'research.js', 'dashboard.js', 'index.js']
  .map(file => readFile('worker/' + file, 'utf8')));
await writeFile(outputDir + '/index.js',
  'const assets = ' + JSON.stringify(assets) + ';\n' + [translationSupport, ...worker].join('\n'));
