"""Download the VK-LSVD ur0.01_ir0.01 subset and load it into PostgreSQL
as a row-based table and a columnar table."""
import time
import polars as pl
import psycopg
from huggingface_hub import hf_hub_download

SUBSET = "ur0.01_ir0.01"   # ~4 million interactions, small enough for a laptop
WEEKS = range(25)          # all 25 training weeks
DB = "host=localhost port=5432 dbname=postgres user=postgres password=mypass"

# 1. Download the weekly Parquet files
frames = []
for w in WEEKS:
    path = hf_hub_download("deepvk/VK-LSVD", f"subsamples/{SUBSET}/train/week_{w:02}.parquet",
                           repo_type="dataset", local_dir="VK-LSVD")
    frames.append(pl.read_parquet(path).with_columns(pl.lit(w).alias("week")))
    print(f"downloaded week {w:02}")

# 2. Keep the columns we need, in time order (seq = global event order)
df = (pl.concat(frames)
        .with_row_index("seq")
        .select(pl.col("seq").cast(pl.Int64),
                pl.col("user_id").cast(pl.Int64),
                pl.col("item_id").cast(pl.Int64).alias("video_id"),
                pl.col("week").cast(pl.Int16),
                pl.col("timespent").cast(pl.Int16).alias("watch_time"),
                pl.col("like").alias("is_like"),
                pl.col("share").alias("is_share")))
df.write_csv("interactions.csv")
print(f"total interactions: {df.height:,}")

# 3. Create tables and load the same data into both layouts
COLS = "seq BIGINT, user_id BIGINT, video_id BIGINT, week SMALLINT, watch_time SMALLINT, is_like BOOLEAN, is_share BOOLEAN"
with psycopg.connect(DB, autocommit=True) as conn:
    conn.execute("DROP TABLE IF EXISTS interactions_row, interactions_col")
    conn.execute(f"CREATE TABLE interactions_row ({COLS})")
    conn.execute(f"CREATE TABLE interactions_col ({COLS}) USING columnar")

    for table in ["interactions_row", "interactions_col"]:
        start = time.time()
        with conn.cursor().copy(f"COPY {table} FROM STDIN WITH (FORMAT csv, HEADER true)") as cp:
            with open("interactions.csv", "rb") as f:
                while chunk := f.read(1 << 20):
                    cp.write(chunk)
        print(f"{table}: load time {time.time() - start:.1f} s")

    conn.execute("CREATE INDEX ON interactions_row (user_id)")
    conn.execute("CREATE INDEX ON interactions_row (video_id)")
    conn.execute("ANALYZE interactions_row")
    conn.execute("ANALYZE interactions_col")

    for table in ["interactions_row", "interactions_col"]:
        size = conn.execute(f"SELECT pg_size_pretty(pg_total_relation_size('{table}'))").fetchone()[0]
        print(f"{table}: storage size {size}")
