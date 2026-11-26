CREATE TABLE IF NOT EXISTS batches (
    digest TEXT PRIMARY KEY, loaded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    rows_seen INTEGER NOT NULL, rejected INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS incidents (
    ticket TEXT PRIMARY KEY, site TEXT NOT NULL, service TEXT NOT NULL,
    opened TEXT NOT NULL, resolved TEXT, updated TEXT NOT NULL,
    CHECK (resolved IS NULL OR resolved >= opened), CHECK (updated >= opened)
);
CREATE TABLE IF NOT EXISTS quarantine (
    digest TEXT NOT NULL, line INTEGER NOT NULL, reason TEXT NOT NULL,
    raw TEXT NOT NULL, PRIMARY KEY (digest, line)
);
CREATE VIEW IF NOT EXISTS daily_service AS
SELECT substr(opened, 1, 10) AS opened_day_utc, site, service,
       count(*) AS incidents, count(resolved) AS resolved,
       round(avg((unixepoch(resolved) - unixepoch(opened)) / 60.0), 2) AS mean_resolution_minutes
FROM incidents GROUP BY opened_day_utc, site, service;
