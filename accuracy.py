"""Recommendation accuracy on a temporal split (train = all weeks but the last, test = last week).
Computes Recall@20 and NDCG@20 for popularity and user-based collaborative filtering,
and checks that row, columnar, and hybrid layouts return identical recommendations."""
import csv, math, os, random
import psycopg
from common import DB, POS, pop_sql, top_sql, build_layouts

K, N_USERS, N_CHECK = 20, 100, 20
random.seed(42)

def recall_ndcg(recs, truth):
    hits = [1 if v in truth else 0 for v in recs[:K]]
    recall = sum(hits) / min(len(truth), K)
    dcg = sum(h / math.log2(i + 2) for i, h in enumerate(hits))
    idcg = sum(1 / math.log2(i + 2) for i in range(min(len(truth), K)))
    return recall, dcg / idcg

with psycopg.connect(DB, autocommit=True) as conn:
    last = conn.execute("SELECT MAX(week) FROM interactions_row").fetchone()[0]
    print(f"Train: weeks 0-{last - 1}   Test: week {last}")
    build_layouts(conn, "acc", last)          # train-only copies of all three layouts
    tables = {"row": "acc_row", "columnar": "acc_col", "hybrid": "acc_hybrid"}

    test = {}
    for u, v in conn.execute(f"SELECT user_id, video_id FROM interactions_row WHERE week = %s AND {POS}", (last,)):
        test.setdefault(u, set()).add(v)
    train_users = {r[0] for r in conn.execute(f"SELECT DISTINCT user_id FROM acc_row WHERE {POS}")}
    users = sorted(u for u in test if u in train_users)
    users = random.sample(users, min(N_USERS, len(users)))
    print(f"Evaluating {len(users)} users who are active in both train and test")

    scores = {"popularity": [], "user_cf": []}
    match = checked = 0
    for i, u in enumerate(users):
        seen = {r[0] for r in conn.execute("SELECT DISTINCT video_id FROM acc_row WHERE user_id = %s", (u,))}
        truth = test[u] - seen                       # only new videos count
        if not truth:
            continue
        pop_recs = [r[0] for r in conn.execute(pop_sql("acc_row", K + len(seen))) if r[0] not in seen][:K]
        cf = {lay: [r[0] for r in conn.execute(top_sql(t, K), {"u": u})] for lay, t in tables.items()} \
            if i < N_CHECK else {"row": [r[0] for r in conn.execute(top_sql("acc_row", K), {"u": u})]}
        if i < N_CHECK:
            checked += 1
            match += cf["row"] == cf["columnar"] == cf["hybrid"]
        scores["popularity"].append(recall_ndcg(pop_recs, truth))
        scores["user_cf"].append(recall_ndcg(cf["row"], truth))

rows = []
print(f"\n{'Method':<14}{'Recall@20':>12}{'NDCG@20':>12}{'Users':>8}")
for m, s in scores.items():
    r = sum(x[0] for x in s) / len(s); n = sum(x[1] for x in s) / len(s)
    rows.append([m, round(r, 4), round(n, 4), len(s)])
    print(f"{m:<14}{r:>12.4f}{n:>12.4f}{len(s):>8}")
print(f"\nLayouts returned identical top-{K} lists for {match} of {checked} checked users")

os.makedirs("results", exist_ok=True)
with open("results/accuracy.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["method", "recall_at_20", "ndcg_at_20", "users"]); w.writerows(rows)
    w.writerow([]); w.writerow(["identical_across_layouts", f"{match}/{checked}"])
print("Saved results/accuracy.csv")
