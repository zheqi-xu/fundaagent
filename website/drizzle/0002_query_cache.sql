CREATE TABLE query_cache (
  cache_key TEXT PRIMARY KEY NOT NULL,
  payload TEXT NOT NULL,
  cached_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL
);
--> statement-breakpoint
CREATE INDEX query_cache_expiry ON query_cache(expires_at);
--> statement-breakpoint
CREATE INDEX query_cache_age ON query_cache(cached_at, cache_key);
