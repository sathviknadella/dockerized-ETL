"""
etl.py
------
Extract: reads a sales CSV
Transform: computes line totals, aggregates revenue by store and by category
Load: writes both the cleaned transaction-level table and the aggregates
      into Postgres, and also writes a CSV copy of the aggregates locally.

Designed to run inside the `app` service defined in docker-compose.yml,
talking to the `db` (Postgres) service over the Docker network.
"""

import logging
import os
import time

import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger(__name__)

INPUT_PATH = os.getenv("INPUT_PATH", "data/input/sales.csv")
OUTPUT_DIR = os.getenv("OUTPUT_DIR", "data/output")

DB_HOST = os.getenv("DB_HOST", "db")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "salesdb")
DB_USER = os.getenv("DB_USER", "etl_user")
DB_PASSWORD = os.getenv("DB_PASSWORD", "etl_password")

DB_URL = f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"


def wait_for_db(engine, retries=10, delay=3):
    """Postgres in the container takes a moment to accept connections on
    first boot - retry instead of failing immediately."""
    for attempt in range(1, retries + 1):
        try:
            with engine.connect():
                logger.info("Database is ready.")
                return
        except OperationalError:
            logger.info("Database not ready yet (attempt %d/%d), retrying...", attempt, retries)
            time.sleep(delay)
    raise RuntimeError("Database never became ready.")


def extract() -> pd.DataFrame:
    logger.info("Reading %s", INPUT_PATH)
    return pd.read_csv(INPUT_PATH, parse_dates=["sale_date"])


def transform(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    df = df.copy()
    df["line_total"] = (df["quantity"] * df["unit_price"]).round(2)

    by_store = (
        df.groupby("store", as_index=False)
        .agg(total_revenue=("line_total", "sum"), transaction_count=("transaction_id", "count"))
        .sort_values("total_revenue", ascending=False)
    )
    by_store["total_revenue"] = by_store["total_revenue"].round(2)

    by_category = (
        df.groupby("category", as_index=False)
        .agg(total_revenue=("line_total", "sum"), units_sold=("quantity", "sum"))
        .sort_values("total_revenue", ascending=False)
    )
    by_category["total_revenue"] = by_category["total_revenue"].round(2)

    return df, by_store, by_category


def load(engine, transactions: pd.DataFrame, by_store: pd.DataFrame, by_category: pd.DataFrame) -> None:
    transactions.to_sql("sales_transactions", engine, if_exists="replace", index=False)
    by_store.to_sql("revenue_by_store", engine, if_exists="replace", index=False)
    by_category.to_sql("revenue_by_category", engine, if_exists="replace", index=False)
    logger.info(
        "Loaded %d transactions, %d store rows, %d category rows into Postgres",
        len(transactions), len(by_store), len(by_category),
    )

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    by_store.to_csv(os.path.join(OUTPUT_DIR, "revenue_by_store.csv"), index=False)
    by_category.to_csv(os.path.join(OUTPUT_DIR, "revenue_by_category.csv"), index=False)
    logger.info("Wrote aggregate CSVs to %s", OUTPUT_DIR)


def main() -> int:
    engine = create_engine(DB_URL)
    wait_for_db(engine)

    raw = extract()
    transactions, by_store, by_category = transform(raw)
    load(engine, transactions, by_store, by_category)

    logger.info("Revenue by store:\n%s", by_store.to_string(index=False))
    logger.info("Revenue by category:\n%s", by_category.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
