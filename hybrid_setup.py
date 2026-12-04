"""Build the hybrid layout on the full dataset and demonstrate the migration job.
Result: interactions_recent (row, newest weeks) + interactions_hist (columnar, older weeks)
combined by the view interactions_hybrid."""
import psycopg
from common import DB, AM, COLS

with psycopg.connect(DB, autocommit=True) as conn:
    max_week = conn.execute("SELECT MAX(week) + 1 FROM interactions_row").fetchone()[0]
    conn.execute("DROP VIEW IF EXISTS interactions_hybrid")
    conn.execute("DROP TABLE IF EXISTS interactions_recent, interactions_hist")
    conn.execute(f"CREATE TABLE interactions_recent ({COLS})")
    conn.execute(f"CREATE TABLE interactions_hist ({COLS}) USING {AM}")
    # start with the last 2 weeks in the row part
    conn.execute("INSERT INTO interactions_recent SELECT * FROM interactions_row WHERE week >= %s", (max_week - 2,))
    conn.execute("INSERT INTO interactions_hist SELECT * FROM interactions_row WHERE week < %s", (max_week - 2,))
    conn.execute("CREATE INDEX ON interactions_recent (user_id)")
    conn.execute("CREATE INDEX ON interactions_recent (video_id)")
    conn.execute("""CREATE VIEW interactions_hybrid AS
                    SELECT * FROM interactions_recent UNION ALL SELECT * FROM interactions_hist""")

    def show(label):
        r = conn.execute("""SELECT (SELECT COUNT(*) FROM interactions_recent),
                                   (SELECT COUNT(*) FROM interactions_hist),
                                   (SELECT COUNT(*) FROM interactions_hybrid),
                                   (SELECT MIN(week) FROM interactions_recent)""").fetchone()
        print(f"{label}: recent (row) = {r[0]:,} rows from week {r[3]} on | "
              f"hist (columnar) = {r[1]:,} rows | hybrid view = {r[2]:,} rows")

    show("Before migration")
    # migration job: move the older of the two recent weeks into columnar storage
    s = __import__("time").time()
    with conn.transaction():
        moved = conn.execute("INSERT INTO interactions_hist SELECT * FROM interactions_recent WHERE week < %s",
                             (max_week - 1,)).rowcount
        conn.execute("DELETE FROM interactions_recent WHERE week < %s", (max_week - 1,))
    print(f"Migration job moved {moved:,} rows to columnar storage in {__import__('time').time() - s:.2f} s")
    show("After migration ")
    conn.execute("ANALYZE interactions_recent")
    conn.execute("ANALYZE interactions_hist")
