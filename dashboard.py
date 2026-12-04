"""Streamlit dashboard: live recommendations from each storage layout plus experiment results.
Run with:  streamlit run dashboard.py"""
import os, time
import polars as pl
import psycopg
import streamlit as st
from common import DB, pop_sql, top_sql, sizes

st.set_page_config(page_title="In-DB Video Recommender", layout="wide")
st.title("In-database video recommendation: row vs. columnar vs. hybrid")
st.caption("VK-LSVD short-video data in PostgreSQL + Citus columnar")

LAYOUTS = {"Row": "interactions_row", "Columnar": "interactions_col", "Hybrid": "interactions_hybrid"}

@st.cache_resource
def conn():
    return psycopg.connect(DB, autocommit=True)

c = conn()

@st.cache_data
def active_users():
    """Real user IDs from the dataset with a typical amount of positive activity."""
    return [r[0] for r in c.execute("""SELECT user_id FROM interactions_row
        WHERE watch_time > 10 OR is_like GROUP BY user_id
        HAVING COUNT(*) BETWEEN 15 AND 60 ORDER BY user_id LIMIT 200""")]

left, right = st.columns([1, 2])
with left:
    st.subheader("Live recommendations")
    users = active_users()
    user = st.selectbox("User ID (users in the dataset)", users,
                        index=users.index(538) if 538 in users else 0)
    layout = st.radio("Storage layout", list(LAYOUTS), horizontal=True)
    run = st.button("Recommend", type="primary")
with right:
    if run:
        t = LAYOUTS[layout]
        s = time.perf_counter()
        recs = c.execute(top_sql(t), {"u": int(user)}).fetchall()
        ms = (time.perf_counter() - s) * 1000
        st.metric(f"Top-10 query time ({layout})", f"{ms:,.0f} ms")
        if recs:
            st.dataframe(pl.DataFrame(recs, schema=["video_id", "score"], orient="row"), width="stretch")
        else:
            st.info("No recommendations for this user.")
        s = time.perf_counter(); pop = c.execute(pop_sql(t)).fetchall(); pms = (time.perf_counter() - s) * 1000
        st.write(f"Most popular videos ({layout}, {pms:,.0f} ms)")
        st.dataframe(pl.DataFrame(pop, schema=["video_id", "positive_views"], orient="row"), width="stretch")

st.divider()
st.subheader("Storage: table vs. index size")
srows = []
for name, t in [("Row", "interactions_row"), ("Columnar", "interactions_col"),
                ("Hybrid: recent (row)", "interactions_recent"), ("Hybrid: history (columnar)", "interactions_hist")]:
    try:
        tb, ix = sizes(c, t)
        srows.append([name, round(tb / 2**20, 1), round(ix / 2**20, 1)])
    except Exception:
        pass
st.dataframe(pl.DataFrame(srows, schema=["layout", "table_mb", "index_mb"], orient="row"), width="stretch")

st.subheader("Experiment results")
if os.path.isdir("charts"):
    cols = st.columns(2)
    for i, f in enumerate(sorted(os.listdir("charts"))):
        cols[i % 2].image(f"charts/{f}", caption=f)
else:
    st.info("Run make_charts.py to see result charts here.")