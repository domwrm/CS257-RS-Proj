"""Time each recommendation query on the row and columnar tables (median of 5 runs)
and measure single-row insert throughput."""
import time, statistics
import psycopg

DB = "host=localhost port=5432 dbname=postgres user=postgres password=mypass"
RUNS = 5
TABLES = ["interactions_row", "interactions_col"]

POP = """SELECT video_id, COUNT(*) AS c FROM {t} WHERE watch_time > 10 OR is_like
         GROUP BY video_id ORDER BY c DESC LIMIT 10"""
SIM = """WITH pos AS (SELECT user_id, video_id FROM {t} WHERE watch_time > 10 OR is_like),
         top AS (SELECT video_id FROM pos GROUP BY video_id ORDER BY COUNT(*) DESC LIMIT 100),
         p AS (SELECT pos.* FROM pos JOIN top USING (video_id))
         SELECT a.video_id, b.video_id, COUNT(*) AS c FROM p a JOIN p b
           ON a.user_id = b.user_id AND a.video_id < b.video_id
         GROUP BY 1, 2 ORDER BY c DESC LIMIT 10"""
TOP10 = """WITH pos AS (SELECT user_id, video_id FROM {t} WHERE watch_time > 10 OR is_like),
           mine AS (SELECT DISTINCT video_id FROM pos WHERE user_id = %(u)s),
           peers AS (SELECT DISTINCT p.user_id FROM pos p JOIN mine m USING (video_id) WHERE p.user_id <> %(u)s)
           SELECT p.video_id, COUNT(*) AS score FROM pos p JOIN peers USING (user_id)
           WHERE p.video_id NOT IN (SELECT video_id FROM mine)
           GROUP BY p.video_id ORDER BY score DESC LIMIT 10"""

def median_ms(conn, sql, params=None):
    times = []
    for _ in range(RUNS):
        start = time.perf_counter()
        conn.execute(sql, params).fetchall()
        times.append((time.perf_counter() - start) * 1000)
    return statistics.median(times)

with psycopg.connect(DB, autocommit=True) as conn:
    user = conn.execute("""SELECT user_id FROM interactions_row GROUP BY user_id
                           HAVING COUNT(*) BETWEEN 30 AND 60 LIMIT 1""").fetchone()[0]
    print(f"Sample user: {user}\n")
    print(f"{'Metric':<28}{'Row layout':>14}{'Columnar layout':>18}")

    for name, sql, params in [("Popularity query (ms)", POP, None),
                              ("Similarity query (ms)", SIM, None),
                              ("Top-10 user query (ms)", TOP10, {"u": user})]:
        r = [median_ms(conn, sql.format(t=t), params) for t in TABLES]
        print(f"{name:<28}{r[0]:>14.1f}{r[1]:>18.1f}")

    # Insert throughput: 5,000 single-row inserts into fresh copies of each layout
    rows = conn.execute("SELECT * FROM interactions_row ORDER BY seq DESC LIMIT 5000").fetchall()
    conn.execute("DROP TABLE IF EXISTS ins_row, ins_col")
    conn.execute("CREATE TABLE ins_row (LIKE interactions_row)")
    conn.execute("CREATE TABLE ins_col (LIKE interactions_row) USING columnar")
    rates = []
    for t in ["ins_row", "ins_col"]:
        start = time.perf_counter()
        with conn.transaction():
            with conn.cursor() as cur:
                cur.executemany(f"INSERT INTO {t} VALUES (%s, %s, %s, %s, %s, %s, %s)", rows)
        rates.append(len(rows) / (time.perf_counter() - start))
    print(f"{'Insert throughput (ev/s)':<28}{rates[0]:>14,.0f}{rates[1]:>18,.0f}")
    conn.execute("DROP TABLE ins_row, ins_col")
