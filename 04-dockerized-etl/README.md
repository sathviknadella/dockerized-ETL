# Dockerized ETL: Sales Aggregation Pipeline

A two-container ETL pipeline orchestrated with `docker-compose`: an `app`
service reads a sales CSV, computes revenue aggregates, and loads both the
transaction-level and aggregate tables into a `db` (Postgres) service —
all spun up with one command.

## Why I built this

Containerizing a single script is a good first step, but real pipelines
usually need to talk to a database, and getting that networking right
(waiting for Postgres to be ready, service discovery between containers,
persisting data across restarts) is its own skill. This project is built
specifically to demonstrate that: two services, a real dependency between
them, and a script that handles the database not being instantly available.

## Architecture

```
docker-compose.yml
├── db service   (postgres:16-alpine, persisted volume, healthcheck)
└── app service  (built from Dockerfile, depends_on: db healthy)
        │
        ▼
   src/etl.py
   ├── extract()    - reads data/input/sales.csv
   ├── transform()  - computes line totals, aggregates by store & category
   └── load()       - writes 3 tables to Postgres + 2 CSVs to data/output/
```

## Project structure

```
.
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── src/
│   └── etl.py
├── data/
│   ├── input/sales.csv
│   └── output/          # aggregate CSVs land here (mounted volume)
└── README.md
```

## Setup & run

Requires Docker and Docker Compose.

```bash
git clone <this-repo>
cd dockerized-etl
docker compose up --build
```

This will:
1. Start Postgres and wait until it reports healthy
2. Build and run the `app` container, which waits for the DB, then runs the ETL
3. Load `sales_transactions`, `revenue_by_store`, and `revenue_by_category`
   tables into Postgres
4. Write `revenue_by_store.csv` and `revenue_by_category.csv` to
   `./data/output` on the host (via the mounted volume)

To inspect the loaded tables directly:

```bash
docker compose exec db psql -U etl_user -d salesdb -c "SELECT * FROM revenue_by_store;"
```

Tear down (and remove the persisted volume):

```bash
docker compose down -v
```

## Sample output

```
Revenue by store:
   store  total_revenue  transaction_count
 Prosper         308.95                  4
McKinney         210.94                  3
  Frisco         188.49                  3

Revenue by category:
   category  total_revenue  units_sold
Electronics         459.88          12
     Office         248.50          17
```

## Design decisions / trade-offs

- **`depends_on: condition: service_healthy`** rather than a plain
  `depends_on` — Compose considers a container "started" the moment its
  process launches, not when Postgres is actually ready to accept
  connections, so the healthcheck plus a retry loop in `etl.py` closes that
  gap on both sides.
- **`if_exists="replace"` on load** keeps this idempotent for a portfolio
  demo (safe to re-run). A production version would use an explicit
  upsert/merge strategy instead of replacing tables wholesale.
- **Output CSVs mounted to the host** in addition to loading Postgres, so
  results are inspectable without needing to exec into the container.

## Possible extensions

- Add a third service for pgAdmin to browse the loaded tables visually
- Replace the CSV source with the API-to-S3 project's output for a fuller
  pipeline
- Add an Airflow service to schedule and orchestrate the ETL instead of
  running it once at container start
