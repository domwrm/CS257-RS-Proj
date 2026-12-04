"""Mixed workload: a background thread streams new interactions into each layout while the
main thread keeps running top-10 queries. Measures query latency under load and insert rate.
Uses the full-size experiment tables built by experiments.py."""
import csv, os, statistics, threading, time
import psycopg
from common import DB, top_sql, sample_user

DURATION = 20  # seconds per layout
with psycopg.connect(DB, autocommit=True) as conn:
    weeks = conn.execute("SELECT MAX(week) + 1 FROM interactions_row").fetchone()[0]
    p = f"exp{weeks}"
    user = sample_user(conn, f"{p}_row")
    pool = conn.execute(f"SELECT * FROM {p}_row ORDER BY seq DESC LIMIT 200000").fetchall()

targets = {"row": (f"{p}_row", f"{p}_row"),          # (insert into, query from)
           "columnar": (f"{p}_col", f"{p}_col"),
           "hybrid": (f"{p}_recent", f"{p}_hybrid")}
rows = []
for lay, (ins_t, q_t) in targets.items():
    stop = threading.Event()
    inserted = [0]

    def writer():
        with psycopg.connect(DB, autocommit=True) as w:
            i = 0
            while not stop.is_set():
                batch = pool[i:i + 100]
                i = (i + 100) % len(pool)
                with w.transaction():
                    w.cursor().executemany(f"INSERT INTO {ins_t} VALUES (%s,%s,%s,%s,%s,%s,%s)", batch)
                inserted[0] += len(batch)

    with psycopg.connect(DB, autocommit=True) as r:
        base = []
        for _ in range(3):
            s = time.perf_counter(); r.execute(top_sql(q_t), {"u": user}).fetchall()
            base.append((time.perf_counter() - s) * 1000)
        t = threading.Thread(target=writer); t.start()
        lat, end = [], time.time() + DURATION
        while time.time() < end:
            s = time.perf_counter(); r.execute(top_sql(q_t), {"u": user}).fetchall()
            lat.append((time.perf_counter() - s) * 1000)
        stop.set(); t.join()
    rate = inserted[0] / DURATION
    rows.append([lay, round(statistics.median(base), 1), round(statistics.median(lat), 1), len(lat), round(rate)])
    print(f"{lay:<9} top-10 idle {statistics.median(base):8.1f} ms | under load {statistics.median(lat):8.1f} ms "
          f"({len(lat)} queries) | inserts {rate:,.0f} events/s")

os.makedirs("results", exist_ok=True)
with open("results/mixed.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["layout", "top10_idle_ms", "top10_under_load_ms", "queries_run", "inserts_per_s"])
    w.writerows(rows)
print("Saved results/mixed.csv")
