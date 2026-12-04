"""Shared settings, SQL queries, and helpers used by all project scripts."""
import os
import time
import statistics

DB = "host=localhost port=5432 dbname=postgres user=postgres password=mypass"
AM = os.environ.get("TABLE_AM", "columnar")   # columnar access method from Citus
COLS = ("seq BIGINT, user_id BIGINT, video_id BIGINT, week SMALLINT, "
        "watch_time SMALLINT, is_like BOOLEAN, is_share BOOLEAN")
POS = "(watch_time > 10 OR is_like)"           # positive interaction (VK-LSVD baseline)
RUNS = 5


def pop_sql(t, k=10):
    """Most popular videos (count of positive interactions)."""
    return (f"SELECT video_id, COUNT(*) AS c FROM {t} WHERE {POS} "
            f"GROUP BY video_id ORDER BY c DESC, video_id LIMIT {k}")


def sim_sql(t):
    """Item-to-item similarity: videos most often liked by the same users (top 100 videos)."""
    return f"""WITH pos AS (SELECT user_id, video_id FROM {t} WHERE {POS}),
      top AS (SELECT video_id FROM pos GROUP BY video_id ORDER BY COUNT(*) DESC, video_id LIMIT 100),
      p AS (SELECT pos.user_id, pos.video_id FROM pos JOIN top USING (video_id))
    SELECT a.video_id AS video_a, b.video_id AS video_b, COUNT(*) AS c
    FROM p a JOIN p b ON a.user_id = b.user_id AND a.video_id < b.video_id
    GROUP BY 1, 2 ORDER BY c DESC, 1, 2 LIMIT 10"""


def top_sql(t, k=10):
    """Top-k recommendations for one user: videos liked by users with similar taste."""
    return f"""WITH pos AS (SELECT user_id, video_id FROM {t} WHERE {POS}),
      mine AS (SELECT DISTINCT video_id FROM pos WHERE user_id = %(u)s),
      peers AS (SELECT DISTINCT p.user_id FROM pos p JOIN mine m USING (video_id)
                WHERE p.user_id <> %(u)s)
    SELECT p.video_id, COUNT(*) AS score FROM pos p JOIN peers USING (user_id)
    WHERE p.video_id NOT IN (SELECT video_id FROM mine)
    GROUP BY p.video_id ORDER BY score DESC, p.video_id LIMIT {k}"""


def timed(fn):
    start = time.perf_counter()
    out = fn()
    return out, (time.perf_counter() - start) * 1000


def median_ms(conn, sql, params=None, runs=RUNS):
    times = [timed(lambda: conn.execute(sql, params).fetchall())[1] for _ in range(runs)]
    return statistics.median(times)


def build_layouts(conn, p, max_week, recent_weeks=1):
    """Create {p}_row, {p}_col and the hybrid ({p}_recent row + {p}_hist columnar + view {p}_hybrid)
    from the first max_week weeks of interactions_row. Returns build times in seconds."""
    cut = max_week - recent_weeks
    conn.execute(f"DROP VIEW IF EXISTS {p}_hybrid")
    conn.execute(f"DROP TABLE IF EXISTS {p}_row, {p}_col, {p}_recent, {p}_hist")
    t = {}
    s = time.time()
    conn.execute(f"CREATE TABLE {p}_row ({COLS})")
    conn.execute(f"INSERT INTO {p}_row SELECT * FROM interactions_row WHERE week < {max_week}")
    conn.execute(f"CREATE INDEX ON {p}_row (user_id)")
    conn.execute(f"CREATE INDEX ON {p}_row (video_id)")
    t["row"] = time.time() - s
    s = time.time()
    conn.execute(f"CREATE TABLE {p}_col ({COLS}) USING {AM}")
    conn.execute(f"INSERT INTO {p}_col SELECT * FROM interactions_row WHERE week < {max_week}")
    t["columnar"] = time.time() - s
    s = time.time()
    conn.execute(f"CREATE TABLE {p}_recent ({COLS})")
    conn.execute(f"INSERT INTO {p}_recent SELECT * FROM interactions_row WHERE week >= {cut} AND week < {max_week}")
    conn.execute(f"CREATE INDEX ON {p}_recent (user_id)")
    conn.execute(f"CREATE INDEX ON {p}_recent (video_id)")
    conn.execute(f"CREATE TABLE {p}_hist ({COLS}) USING {AM}")
    conn.execute(f"INSERT INTO {p}_hist SELECT * FROM interactions_row WHERE week < {cut}")
    conn.execute(f"CREATE VIEW {p}_hybrid AS SELECT * FROM {p}_recent UNION ALL SELECT * FROM {p}_hist")
    t["hybrid"] = time.time() - s
    for tbl in (f"{p}_row", f"{p}_col", f"{p}_recent", f"{p}_hist"):
        conn.execute(f"ANALYZE {tbl}")
    return t


def migrate(conn, p, cutoff_week):
    """Hybrid migration job: move rows older than cutoff_week from the row part to the columnar part."""
    s = time.time()
    with conn.transaction():
        moved = conn.execute(f"INSERT INTO {p}_hist SELECT * FROM {p}_recent WHERE week < %s",
                             (cutoff_week,)).rowcount
        conn.execute(f"DELETE FROM {p}_recent WHERE week < %s", (cutoff_week,))
    return moved, time.time() - s


def sizes(conn, table):
    """(table bytes, index bytes) for one table."""
    return conn.execute("SELECT pg_table_size(%s), pg_indexes_size(%s)", (table, table)).fetchone()


def layout_sizes(conn, p):
    """Table and index size in MB for each layout; hybrid = recent + hist."""
    mb = lambda b: round(b / 1024 / 1024, 1)
    r, c = sizes(conn, f"{p}_row"), sizes(conn, f"{p}_col")
    hr, hh = sizes(conn, f"{p}_recent"), sizes(conn, f"{p}_hist")
    return {"row": (mb(r[0]), mb(r[1])), "columnar": (mb(c[0]), mb(c[1])),
            "hybrid": (mb(hr[0] + hh[0]), mb(hr[1] + hh[1]))}


def sample_user(conn, t):
    """A user with about 30 positive interactions (typical activity), chosen deterministically."""
    return conn.execute(f"""SELECT user_id FROM {t} WHERE {POS} GROUP BY user_id
                            ORDER BY ABS(COUNT(*) - 30), user_id LIMIT 1""").fetchone()[0]
