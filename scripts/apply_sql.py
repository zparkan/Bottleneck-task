"""Applies a SQL file against DATABASE_URL (no psql CLI required)."""

import os
import sys
import time

from sqlalchemy import text

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from app.core.database import engine


def main():
    sql_path = sys.argv[1]
    with open(sql_path, encoding="utf-8") as f:
        sql = f.read()

    t0 = time.perf_counter()
    with engine.connect() as conn:
        for stmt in [s.strip() for s in sql.split(";") if s.strip()]:
            # skip comment-only chunks
            lines = [ln for ln in stmt.splitlines() if ln.strip() and not ln.strip().startswith("--")]
            if not lines:
                continue
            ts = time.perf_counter()
            print(f"Running: {lines[0][:90]} ...")
            conn.execute(text(stmt))
            conn.commit()
            print(f"  done in {time.perf_counter()-ts:.2f}s")

        db_size = conn.execute(text("SELECT pg_size_pretty(pg_database_size(current_database()))")).scalar()
        idx_count = conn.execute(text("SELECT count(*) FROM pg_indexes WHERE schemaname='public'")).scalar()
        print(f"\nALL DONE in {time.perf_counter()-t0:.2f}s | DB size: {db_size} | Total indexes: {idx_count}")


if __name__ == "__main__":
    main()
