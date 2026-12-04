"""Report table size and index size separately for every table (professor's feedback)."""
import psycopg
from common import DB

with psycopg.connect(DB) as conn:
    rows = conn.execute("""
        SELECT c.relname,
               COALESCE(c.reltuples, 0)::bigint AS approx_rows,
               pg_size_pretty(pg_table_size(c.oid))   AS table_size,
               pg_size_pretty(pg_indexes_size(c.oid)) AS index_size,
               pg_size_pretty(pg_total_relation_size(c.oid)) AS total_size
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r'
        ORDER BY c.relname""").fetchall()
print(f"{'Table':<22}{'Rows':>12}{'Table size':>14}{'Index size':>14}{'Total':>12}")
for r in rows:
    print(f"{r[0]:<22}{r[1]:>12,}{r[2]:>14}{r[3]:>14}{r[4]:>12}")
