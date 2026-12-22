# FundaAgent website

This sample edition uses the front end and Worker from version 43, commit `4f6fba99c80871434541abb43fdae5aa54f09958`. The Research page retains the published aggregate findings. The overview includes the Apple and Meta filing examples, with links to SEC EDGAR.

## Run locally

Use Node.js 24. No package installation, account or network connection is needed to build or browse the sample. From the `website/` directory run

```sh
node scripts/build.mjs
node scripts/preview.mjs 4173
```

Open [the local workbench](http://127.0.0.1:4173/). The preview serves the built Worker on loopback, accepts only GET and HEAD, and supplies no environment bindings. Stop it with Ctrl+C. Rebuild and restart after editing the source. Following a filing link opens the SEC website.

| View | Sample inputs |
| --- | --- |
| Overview and Financial Data | Enter AAPL or META. Leave the optional date blank. |
| Research Search | Search for Apple, sales or margin within the default dates. To see filing passages, choose SEC EDGAR under More Filters. |
| Market Brief and Trending Topics | Use December 2, 2026 and select a section or topic type. |
| Liquidity Screen and New Mentions | Keep the original filters for December 2, 2026. |
| Watchlist Scan | Enter SMP01 for December 1, 2026. |
| ETF Flow Monitor | Select December 1, 2026 and optionally compare November 30, 2026. |
| Research | Expand method notes and switch between earlier examples. |

## Sample boundaries

Research notes, issuer screens, market commentary and all ETF series are fictional. The ETF charts use a deterministic profile in `web/sample-market.mjs`. The earlier period, calculation and table-header examples use illustrative numbers. The summary statistics beside them are the original study results. The architecture diagrams describe the production workflow. This repository excludes private source material, administrative pages, authorizations and deployment settings.

## Optional Worker bindings

The local preview ignores all bindings. For a separate Worker deployment, the adapter expects the MCP tool names and response shapes in `worker/research.js` and `worker/dashboard.js`. Enable it only with a service authorized for the intended audience. Any caller who can reach the service routes can use the configured research access. Restrict access before connecting restricted material.

- `RESEARCH_MCP_URL` and `RESEARCH_MCP_KEY` select the HTTPS MCP endpoint and its server-side bearer credential. Both must be present for online requests. The bundled examples and ETF charts remain samples.
- A D1 binding named `DB` with the schema in `drizzle/0002_query_cache.sql` enables the optional query cache. It stores results, so apply the source's retention policy. Without that binding the Worker skips the cache.
- The optional translator requires `AZURE_TRANSLATOR_URL` (full HTTPS translation endpoint), `AZURE_TRANSLATOR_KEY` and `AZURE_TRANSLATOR_REGION`. Enable only approved fields. The Worker checks `AZURE_TRANSLATOR_SEARCH_SCOPE` for `public-search-excerpts` and `AZURE_TRANSLATOR_DASHBOARD_SCOPE` for `public-dashboard-fields` separately. Client-side translation may also be available in supported browsers in online mode.

Keep credentials in the server's secret store. The build reads an explicit list of front-end files and Worker modules. It does not read environment files.

