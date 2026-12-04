"""Full experiments: three data sizes x three layouts (row, columnar, hybrid).
Records table/index sizes, build time, query latency (median of 5), and insert throughput.
Writes results/sizes.csv, results/queries.csv, results/inserts.csv."""
import csv, os, time
import psycopg
from common import DB, AM, COLS, pop_sql, sim_sql, top_sql, median_ms, build_layouts, layout_sizes, sample_user

N_INSERT = 5000
os.makedirs("results", exist_ok=True)
with psycopg.connect(DB, autocommit=True) as conn:
    total_weeks = conn.execute("SELECT MAX(week) + 1 FROM interactions_row").fetchone()[0]
    week_sizes = sorted({max(2, total_weeks // 3), max(3, 2 * total_weeks // 3), total_weeks})
    size_rows, query_rows, insert_rows = [], [], []

    for weeks in week_sizes:
        p = f"exp{weeks}"
        n = conn.execute("SELECT COUNT(*) FROM interactions_row WHERE week < %s", (weeks,)).fetchone()[0]
        print(f"\n=== {weeks} weeks ({n:,} interactions) ===")
        build = build_layouts(conn, p, weeks)
        sz = layout_sizes(conn, p)
        for lay in ("row", "columnar", "hybrid"):
            size_rows.append([weeks, n, lay, *sz[lay], round(sum(sz[lay]), 1), round(build[lay], 2)])
            print(f"{lay:<9} table {sz[lay][0]:>8} MB  index {sz[lay][1]:>7} MB  build {build[lay]:.1f} s")

        user = sample_user(conn, f"{p}_row")
        tables = {"row": f"{p}_row", "columnar": f"{p}_col", "hybrid": f"{p}_hybrid"}
        for qname, fn, params in [("popularity", pop_sql, None), ("similarity", sim_sql, None),
                                  ("top10", top_sql, {"u": user})]:
            res = {lay: median_ms(conn, fn(t), params) for lay, t in tables.items()}
            for lay, ms in res.items():
                query_rows.append([weeks, n, qname, lay, round(ms, 1)])
            print(f"{qname:<11} " + "  ".join(f"{lay} {ms:8.1f} ms" for lay, ms in res.items()))

        # insert throughput: 5,000 single-row inserts; hybrid inserts go to its row part
        new = conn.execute(f"SELECT * FROM {p}_row ORDER BY seq DESC LIMIT {N_INSERT}").fetchall()
        for lay, ddl in [("row", f"CREATE TABLE ins_t ({COLS})"),
                         ("columnar", f"CREATE TABLE ins_t ({COLS}) USING {AM}"),
                         ("hybrid", f"CREATE TABLE ins_t ({COLS})")]:
            conn.execute("DROP TABLE IF EXISTS ins_t")
            conn.execute(ddl)
            if lay != "columnar":
                conn.execute("CREATE INDEX ON ins_t (user_id)")
                conn.execute("CREATE INDEX ON ins_t (video_id)")
            s = time.perf_counter()
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.executemany("INSERT INTO ins_t VALUES (%s,%s,%s,%s,%s,%s,%s)", new)
            rate = N_INSERT / (time.perf_counter() - s)
            insert_rows.append([weeks, n, lay, round(rate)])
            print(f"insert     {lay:<9} {rate:>10,.0f} events/s")
        conn.execute("DROP TABLE IF EXISTS ins_t")

    for name, header, rows in [
        ("sizes.csv", ["weeks", "interactions", "layout", "table_mb", "index_mb", "total_mb", "build_s"], size_rows),
        ("queries.csv", ["weeks", "interactions", "query", "layout", "median_ms"], query_rows),
        ("inserts.csv", ["weeks", "interactions", "layout", "events_per_s"], insert_rows)]:
        with open(f"results/{name}", "w", newline="") as f:
            w = csv.writer(f); w.writerow(header); w.writerows(rows)
print("\nSaved results/sizes.csv, results/queries.csv, results/inserts.csv")
