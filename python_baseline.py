"""External baseline: export the data out of PostgreSQL into Python and compute the
same recommendations there. Measures export time and bytes transferred, then checks
that the results match the in-database SQL results."""
import io, csv, os, time
import polars as pl
import psycopg
from common import DB, POS, pop_sql, top_sql, sim_sql, sample_user, timed

os.makedirs("results", exist_ok=True)
with psycopg.connect(DB) as conn:
    user = sample_user(conn, "interactions_row")

    # 1. Export: copy the needed columns out of the database
    buf = io.BytesIO()
    start = time.perf_counter()
    with conn.cursor().copy("COPY (SELECT user_id, video_id, watch_time, is_like FROM interactions_row) "
                            "TO STDOUT WITH (FORMAT csv)") as cp:
        for chunk in cp:
            buf.write(chunk)
    export_ms = (time.perf_counter() - start) * 1000
    mb = buf.tell() / 1024 / 1024
    buf.seek(0)
    df, parse_ms = timed(lambda: pl.read_csv(buf, has_header=False,
                         new_columns=["user_id", "video_id", "watch_time", "is_like"]))
    pos = df.filter((pl.col("watch_time") > 10) | (pl.col("is_like") == "t"))

    # 2. Compute the same three recommendations in Python
    pop, pop_ms = timed(lambda: pos.group_by("video_id").len().sort(["len", "video_id"], descending=[True, False]).head(10))

    def similarity():
        top = pos.group_by("video_id").len().sort(["len", "video_id"], descending=[True, False]).head(100)
        p = pos.join(top.select("video_id"), on="video_id").select("user_id", "video_id")
        pairs = p.join(p, on="user_id", suffix="_b").filter(pl.col("video_id") < pl.col("video_id_b"))
        return pairs.group_by("video_id", "video_id_b").len().sort(["len", "video_id", "video_id_b"],
                                                                    descending=[True, False, False]).head(10)
    sim, sim_ms = timed(similarity)

    def top10():
        mine = pos.filter(pl.col("user_id") == user).select("video_id").unique()
        peers = (pos.join(mine, on="video_id").filter(pl.col("user_id") != user)
                    .select("user_id").unique())
        cand = pos.join(peers, on="user_id").join(mine, on="video_id", how="anti")
        return cand.group_by("video_id").len().sort(["len", "video_id"], descending=[True, False]).head(10)
    top, top_ms = timed(top10)

    # 3. Same queries inside the database, for comparison and correctness
    sql_pop, sql_pop_ms = timed(lambda: conn.execute(pop_sql("interactions_row")).fetchall())
    sql_sim, sql_sim_ms = timed(lambda: conn.execute(sim_sql("interactions_row")).fetchall())
    sql_top, sql_top_ms = timed(lambda: conn.execute(top_sql("interactions_row"), {"u": user}).fetchall())

    same_pop = [r[0] for r in sql_pop] == pop["video_id"].to_list()
    same_sim = [(r[0], r[1]) for r in sql_sim] == list(zip(sim["video_id"], sim["video_id_b"]))
    same_top = [r[0] for r in sql_top] == top["video_id"].to_list()

extract_ms = export_ms + parse_ms
print(f"Rows exported: {df.height:,}   Data transferred: {mb:.1f} MB")
print(f"Export + parse time: {extract_ms:,.0f} ms\n")
print(f"{'Query':<14}{'In-DB SQL (ms)':>16}{'Python compute (ms)':>22}{'Python total incl. export (ms)':>32}{'Same result':>13}")
rows = [("Popularity", sql_pop_ms, pop_ms, same_pop),
        ("Similarity", sql_sim_ms, sim_ms, same_sim),
        ("Top-10 user", sql_top_ms, top_ms, same_top)]
for name, s, p, ok in rows:
    print(f"{name:<14}{s:>16,.1f}{p:>22,.1f}{p + extract_ms:>32,.1f}{str(ok):>13}")

with open("results/python_baseline.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["query", "sql_ms", "python_compute_ms", "python_total_ms", "export_ms", "mb_transferred", "same_result"])
    for name, s, p, ok in rows:
        w.writerow([name, round(s, 1), round(p, 1), round(p + extract_ms, 1), round(extract_ms, 1), round(mb, 1), ok])
print("\nSaved results/python_baseline.csv")
