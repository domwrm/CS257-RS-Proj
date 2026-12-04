# In-Database Video Recommendation: Row vs. Columnar vs. Hybrid Storage

CS 257 Database System Principles \- Final Project

This project measures which physical storage layout works best for running a video recommender directly inside PostgreSQL. The same VK-LSVD short-video interaction data is stored three ways and the same SQL recommendation workload runs on each:

| Layout | How it is stored |
| :---- | :---- |
| Row | PostgreSQL heap table with B-tree indexes on `user_id` and `video_id` |
| Columnar | Citus `columnar` table (compressed, no indexes) |
| Hybrid | Newest week in an indexed row table \+ older weeks in a columnar table, combined by a `UNION ALL` view; a migration job moves aged rows from row to columnar |

An external **Python baseline** exports the data and computes the same recommendations outside the database, to measure the cost of moving data.

## Requirements

- Docker Desktop  
- Python 3.10+  
- VS Code with the Microsoft **PostgreSQL** extension (optional, for running SQL by hand)

## Setup

```sh
# 1. Start PostgreSQL with Citus (provides columnar storage)
docker run -d --name pg -p 5432:5432 -e POSTGRES_PASSWORD=mypass citusdata/citus
docker exec -it pg psql -U postgres -c "CREATE EXTENSION IF NOT EXISTS citus_columnar;"

# 2. Install Python libraries
pip install -r requirements.txt
```

## Dataset

VK-LSVD (Poslavsky et al., ACM WWW 2026), subset `ur0.01_ir0.01`: 1% of users and 1% of videos, 3,720,328 interactions over 25 weekly files. `load_data.py` downloads it from Hugging Face (`deepvk/VK-LSVD`, Apache 2.0). A positive interaction is `watch_time > 10 OR is_like`, following the dataset authors' baseline.

The 25 weekly Parquet files of the subset are included in `VK-LSVD/subsamples/ur0.01_ir0.01/train/` (about 23 MB), so the exact data used in the report ships with the code. `load_data.py` writes to this same folder and skips files that are already there.

## How to run

```sh
python load_data.py        # download data, create interactions_row and interactions_col
python storage_sizes.py    # table size and index size reported separately
python hybrid_setup.py     # build the hybrid layout and run the migration job
python python_baseline.py  # export to Python, compute recommendations, compare with SQL
python experiments.py      # 3 data sizes x 3 layouts: sizes, query latency, insert throughput
python accuracy.py         # Recall@20 / NDCG@20 on a temporal split + identical-result check
python mixed_workload.py   # top-10 latency while new events stream in
python make_charts.py      # charts/*.png from results/*.csv
streamlit run dashboard.py # interactive demo
```

On Windows, `run_all.ps1` runs every step after `load_data.py` in order.

## Files

| File | Purpose |
| :---- | :---- |
| `common.py` | Connection settings, the three recommendation SQL queries, layout builder, migration job, size helpers |
| `load_data.py` | Downloads VK-LSVD and loads it into row and columnar tables |
| `queries.sql` | The recommendation queries for running by hand in VS Code |
| `storage_sizes.py` | Table vs. index size for every table |
| `hybrid_setup.py` | Creates `interactions_recent`, `interactions_hist`, view `interactions_hybrid`; demonstrates migration |
| `benchmark.py` | Milestone 1 benchmark (row vs. columnar) |
| `python_baseline.py` | External Python baseline and correctness check |
| `experiments.py` | Main experiment across data sizes and layouts |
| `accuracy.py` | Recommendation accuracy and cross-layout equivalence |
| `mixed_workload.py` | Concurrent insert \+ query workload |
| `make_charts.py` | Result charts |
| `dashboard.py` | Streamlit demo |
| `results/` | CSV outputs of every experiment |
| `charts/` | PNG charts used in the report |
| `VK-LSVD/` | The dataset subset used in all experiments |
| `docs/` | Final report (PDF) |

## Recommendation queries

- **Popularity:** videos with the most positive interactions.  
- **Item-to-item similarity:** pairs of videos (among the 100 most popular) liked by the most common users (self-join on `user_id`).  
- **Top-10 for a user:** find users who liked the same videos, then rank the videos they liked that the target user has not seen.

## Team contributions

- **Sravani Gurram:** Docker/Citus setup, data loading pipeline, storage-size analysis, hybrid layout and migration job, Python baseline, experiment and benchmark scripts, accuracy evaluation, mixed-workload test, charts, Streamlit dashboard, and the report.  
- **Domonick Marshall:** Docker/Citus setup, data extraction, database schema design, first SQL queries (Milestone 1), presentation, and report.