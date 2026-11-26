# Incident Analytics ETL
![CI](https://github.com/meeraj097/incident-analytics-etl/actions/workflows/ci.yml/badge.svg)

**How long did DNS incidents take to resolve at each site?** Ticket exports can include open incidents, corrections, duplicate records and late updates. This Python and SQL pipeline turns a synthetic CSV export into a repeatable daily service report with an audit trail.

## Architecture

```mermaid
flowchart TD
  A[CSV export] --> B[SHA-256 batch identity]
  B -->|New snapshot| C[Validate and normalize to UTC]
  B -->|Already committed| S[Skip replay]
  C -->|Invalid row| D[Quarantine with reason]
  C -->|Valid row| E[Versioned incident upsert]
  E --> F[Daily SQL view]
  D --> G[Batch audit]
  E --> G
```

The fact table holds one latest record per ticket. The reporting grain is UTC opening date × site × service. Open tickets contribute to volume. Only resolved tickets contribute to mean resolution time. An open ticket can later resolve and revise the original day's metric.

## Run the demo

Python 3.12 with its standard SQLite module is sufficient. From the repository root:

```bash
python -m unittest discover -s tests -v
python -m src.pipeline data/incidents.csv --db incidents.db
python -m src.pipeline data/incidents.csv --db incidents.db
```

The second run logs `already_loaded`. The six fixture rows produce three incidents and one quarantined row. Two rows are earlier versions of the same DNS incident.

| Site | Service | Incidents | Resolved | Mean minutes |
| --- | --- | ---: | ---: | ---: |
| BLR | wan | 1 | 1 | 60 |
| HYD | dns | 2 | 1 | 30 |

## Docker

```bash
docker compose up --build --exit-code-from pipeline
```

The batch exits after printing JSON. A named volume retains the warehouse across runs. Place your own synthetic export under `data/` and select it in a local `.env` file.

| Setting | Default | Purpose |
| --- | --- | --- |
| INPUT_CSV | data/incidents.csv | Input path inside the Compose service |
| --db | incidents.db locally | CLI option for the warehouse path. Compose uses /warehouse/incidents.db |

## Data contract and recovery

Use the sample header in the same order. Supply ticket, site, service, opened, resolved, and updated. Use timezone-aware ISO timestamps at whole-second precision. Leave resolved empty for open tickets. Site and service names are normalized before loading. The complete schema is in [sql/schema.sql](sql/schema.sql).

- Each batch hashes the input bytes and processes the same snapshot. A SQLite write transaction serializes loads and commits facts, rejected rows and the batch marker together.
- A newer source timestamp replaces a ticket. Stale events are ignored. Conflicting payloads at an identical stored version go to quarantine for review.
- A malformed CSV structure aborts the batch. Row-level contract errors preserve the raw fields and reason in quarantine. Correct a rejected row and submit a new export.
- Inspect the result using SQLite: `SELECT * FROM daily_service ORDER BY opened_day_utc, site, service;` and `SELECT line, reason FROM quarantine;`.

## Deployment and next milestone

For a scheduled AWS demo, provision a Linux EC2 instance with Docker Compose and persistent EBS storage. Clone the repo, build with `docker compose build`, and execute the one-shot job above once. Schedule `cd /absolute/path/to/incident-analytics-etl && docker compose run --rm pipeline` with cron. Keep the Compose project path stable to reuse the volume. Capture standard output and errors in the scheduler log. The fixture is synthetic and requires no credentials.

This implementation reads one export into memory and serializes warehouse writes. For larger exports, stage immutable objects in S3, stream rows into a staging table, and move the analytical layer to PostgreSQL or an Athena-backed Parquet dataset. Test replay and late corrections against the same fixture before changing storage.
