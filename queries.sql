-- Run these in VS Code (PostgreSQL extension) and screenshot the results.
-- Change interactions_row to interactions_col to run on the columnar table.

-- 1. Row counts and table sizes
SELECT 'interactions_row' AS table_name, COUNT(*) AS row_count,
       pg_size_pretty(pg_total_relation_size('interactions_row')) AS size
FROM interactions_row
UNION ALL
SELECT 'interactions_col', COUNT(*),
       pg_size_pretty(pg_total_relation_size('interactions_col'))
FROM interactions_col;

-- 2. Popularity: top 10 most-watched videos
SELECT video_id, COUNT(*) AS positive_views
FROM interactions_row
WHERE watch_time > 10 OR is_like
GROUP BY video_id
ORDER BY positive_views DESC
LIMIT 10;

-- 3. Pick a sample user with a typical amount of activity
SELECT user_id, COUNT(*) AS interactions
FROM interactions_row
GROUP BY user_id
HAVING COUNT(*) BETWEEN 30 AND 60
LIMIT 1;

-- 4. Top-10 recommendations for that user (replace 12345 with the user_id from query 3)
WITH pos AS (SELECT user_id, video_id FROM interactions_row WHERE watch_time > 10 OR is_like),
mine AS (SELECT DISTINCT video_id FROM pos WHERE user_id = 12345),
peers AS (SELECT DISTINCT p.user_id FROM pos p JOIN mine m USING (video_id) WHERE p.user_id <> 12345)
SELECT p.video_id, COUNT(*) AS score
FROM pos p JOIN peers USING (user_id)
WHERE p.video_id NOT IN (SELECT video_id FROM mine)
GROUP BY p.video_id
ORDER BY score DESC
LIMIT 10;

-- 5. Table size and index size reported separately (run after hybrid_setup.py)
SELECT relname AS table_name,
       pg_size_pretty(pg_table_size(oid))   AS table_size,
       pg_size_pretty(pg_indexes_size(oid)) AS index_size
FROM pg_class
WHERE relname IN ('interactions_row', 'interactions_col', 'interactions_recent', 'interactions_hist');

-- 6. Hybrid layout: rows in each part and in the combined view
SELECT (SELECT COUNT(*) FROM interactions_recent) AS recent_row_part,
       (SELECT COUNT(*) FROM interactions_hist)   AS history_columnar_part,
       (SELECT COUNT(*) FROM interactions_hybrid) AS hybrid_view_total;

-- 7. Top-10 recommendations from the hybrid layout (same result as query 4)
WITH pos AS (SELECT user_id, video_id FROM interactions_hybrid WHERE watch_time > 10 OR is_like),
mine AS (SELECT DISTINCT video_id FROM pos WHERE user_id = 538),
peers AS (SELECT DISTINCT p.user_id FROM pos p JOIN mine m USING (video_id) WHERE p.user_id <> 538)
SELECT p.video_id, COUNT(*) AS score
FROM pos p JOIN peers USING (user_id)
WHERE p.video_id NOT IN (SELECT video_id FROM mine)
GROUP BY p.video_id
ORDER BY score DESC
LIMIT 10;
