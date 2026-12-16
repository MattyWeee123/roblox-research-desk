-- DataSocial • ClickHouse • https://datasocial.ai/docs
-- Paste ONE statement per call. A free sign-in was required on Dec 15, 2026.
-- Read only. No paging or data harvesting. Use only summary results.
-- The US region is a test market. Repeat with another country before generalizing.
-- The 90 s cutoff is a choice. Unmarked ads can remain. Missing posts are unknown.
-- Run 0 first, then 1. Stop on HOLD, a missing date or a collapse in daily volume.
-- A successful SQL response does not establish that the data is current.
-- Mentions count once per video. A lead can be an editing template, song, spam
-- or one creator repeating a phrase. Check real posts with creator data separately.
-- The popularity unit is mentions per 10,000 eligible indexed posts, never people.
-- Read query 5 before using a lead. Verify creator and community independently.

-- 0. Worldwide freshness. All subsequent comparisons require complete days.
-- The 90-day lookback bounds cost. Ignore max dates on empty input.
WITH toDate(now('UTC')) AS day0
SELECT day0 AS utc_today, max(posted_at) AS latest_post, max(stats_updated_at) AS latest_stats,
       toString(countIf(posted_at >= day0 - INTERVAL 14 DAY AND posted_at < day0)) AS posts_in_window,
       uniqExactIf(toDate(posted_at,'UTC'),
                   posted_at >= day0 - INTERVAL 14 DAY AND posted_at < day0) AS days_covered,
       if(days_covered = 14, 'CHECK_DAILY_VOLUMES', 'HOLD') AS status
FROM tiktok.videos
WHERE posted_at >= day0 - INTERVAL 90 DAY;

-- 1. Is the data fresh enough? Expect 14 dates with plausible counts.
WITH toStartOfDay(now('UTC')) AS day0
SELECT toDate(posted_at, 'UTC') AS posted_day, count() AS videos,
       countIf(notEmpty(hashtags)) AS with_tags,
       countIf(sound_id != 0) AS with_sound,
       max(stats_updated_at) AS latest_stats
FROM tiktok.videos
WHERE country = 'US'
  AND posted_at >= day0 - INTERVAL 14 DAY AND posted_at < day0
  AND type = 'video' AND duration_ms BETWEEN 1 AND 90000
  AND is_ad = 0 AND is_shop_video = 0 AND branded_content = ''
GROUP BY posted_day
ORDER BY posted_day;

-- 2. Rising hashtags without a seed list.
-- Recent = last 7 complete UTC days, prior = the preceding 7.
-- A 3-day minimum limits single-day bursts. Change or remove it for early signals.
WITH toStartOfDay(now('UTC')) AS day0,
     day0 - INTERVAL 7 DAY AS cutoff,
     totals AS (
       SELECT countIf(posted_at >= cutoff) AS n_new,
              countIf(posted_at < cutoff) AS n_old,
              uniqExact(toDate(posted_at, 'UTC')) AS covered
       FROM tiktok.videos
       WHERE country = 'US'
         AND posted_at >= day0 - INTERVAL 14 DAY AND posted_at < day0
         AND type = 'video' AND duration_ms BETWEEN 1 AND 90000
         AND is_ad = 0 AND is_shop_video = 0 AND branded_content = ''
     ),
     hits AS (
       SELECT signal, countIf(posted_at >= cutoff) AS recent,
              countIf(posted_at < cutoff) AS prior,
              uniqExactIf(toDate(posted_at, 'UTC'), posted_at >= cutoff) AS days_seen
       FROM (
         SELECT posted_at, arrayJoin(arrayDistinct(hashtags)) AS signal
         FROM tiktok.videos
         WHERE country = 'US'
           AND posted_at >= day0 - INTERVAL 14 DAY AND posted_at < day0
           AND type = 'video' AND duration_ms BETWEEN 1 AND 90000
           AND is_ad = 0 AND is_shop_video = 0 AND branded_content = ''
       )
       WHERE signal != ''
       GROUP BY signal
       HAVING days_seen >= 3
     )
SELECT signal, recent, prior, days_seen,
       round(10000.0 * recent / n_new, 3) AS per_10k_now,
       round(10000.0 * prior / n_old, 3) AS per_10k_before,
       round(10000.0 * (recent / n_new - prior / n_old), 3) AS gain_per_10k
FROM hits CROSS JOIN totals
WHERE covered = 14 AND n_new > 0 AND n_old > 0 AND recent / n_new > prior / n_old
ORDER BY gain_per_10k DESC, recent DESC, signal
LIMIT 50;

-- 3. Rising sounds by share of posts using them. A sound can carry several subjects.
-- Recent = last 7 complete UTC days, prior = the preceding 7.
-- A 3-day minimum limits single-day bursts. Change or remove it for early signals.
WITH toStartOfDay(now('UTC')) AS day0,
     day0 - INTERVAL 7 DAY AS cutoff,
     totals AS (
       SELECT countIf(posted_at >= cutoff) AS n_new,
              countIf(posted_at < cutoff) AS n_old,
              uniqExact(toDate(posted_at, 'UTC')) AS covered
       FROM tiktok.videos
       WHERE country = 'US'
         AND posted_at >= day0 - INTERVAL 14 DAY AND posted_at < day0
         AND type = 'video' AND duration_ms BETWEEN 1 AND 90000
         AND is_ad = 0 AND is_shop_video = 0 AND branded_content = ''
     ),
     hits AS (
       SELECT signal, countIf(posted_at >= cutoff) AS recent,
              countIf(posted_at < cutoff) AS prior,
              uniqExactIf(toDate(posted_at, 'UTC'), posted_at >= cutoff) AS days_seen
       FROM (
         SELECT posted_at, arrayJoin(if(sound_id = 0, [], [toString(sound_id)])) AS signal
         FROM tiktok.videos
         WHERE country = 'US'
           AND posted_at >= day0 - INTERVAL 14 DAY AND posted_at < day0
           AND type = 'video' AND duration_ms BETWEEN 1 AND 90000
           AND is_ad = 0 AND is_shop_video = 0 AND branded_content = ''
       )
       WHERE signal != ''
       GROUP BY signal
       HAVING days_seen >= 3
     )
SELECT signal, recent, prior, days_seen,
       round(10000.0 * recent / n_new, 3) AS per_10k_now,
       round(10000.0 * prior / n_old, 3) AS per_10k_before,
       round(10000.0 * (recent / n_new - prior / n_old), 3) AS gain_per_10k
FROM hits CROSS JOIN totals
WHERE covered = 14 AND n_new > 0 AND n_old > 0 AND recent / n_new > prior / n_old
ORDER BY gain_per_10k DESC, recent DESC, signal
LIMIT 50;

-- 4. Recurring two-word phrases, including captions without hashtags.
-- Uses up to 24 tokens per caption. If the time limit hits, skip and report the gap.
-- Recent = last 7 complete UTC days, prior = the preceding 7.
-- A 3-day minimum limits single-day bursts. Change or remove it for early signals.
WITH toStartOfDay(now('UTC')) AS day0,
     day0 - INTERVAL 7 DAY AS cutoff,
     totals AS (
       SELECT countIf(posted_at >= cutoff) AS n_new,
              countIf(posted_at < cutoff) AS n_old,
              uniqExact(toDate(posted_at, 'UTC')) AS covered
       FROM tiktok.videos
       WHERE country = 'US'
         AND posted_at >= day0 - INTERVAL 14 DAY AND posted_at < day0
         AND type = 'video' AND duration_ms BETWEEN 1 AND 90000
         AND is_ad = 0 AND is_shop_video = 0 AND branded_content = ''
     ),
     hits AS (
       SELECT signal, countIf(posted_at >= cutoff) AS recent,
              countIf(posted_at < cutoff) AS prior,
              uniqExactIf(toDate(posted_at, 'UTC'), posted_at >= cutoff) AS days_seen
       FROM (
         SELECT posted_at, arrayJoin(arrayDistinct(arrayMap(
           (a,b) -> concat(a, ' ', b),
           arrayPopBack(arraySlice(tokens(lower(caption)), 1, 24)),
           arrayPopFront(arraySlice(tokens(lower(caption)), 1, 24))
         ))) AS signal
         FROM tiktok.videos
         WHERE country = 'US'
           AND posted_at >= day0 - INTERVAL 14 DAY AND posted_at < day0
           AND type = 'video' AND duration_ms BETWEEN 1 AND 90000
           AND is_ad = 0 AND is_shop_video = 0 AND branded_content = ''
       )
       WHERE signal != ''
       GROUP BY signal
       HAVING days_seen >= 3
     )
SELECT signal, recent, prior, days_seen,
       round(10000.0 * recent / n_new, 3) AS per_10k_now,
       round(10000.0 * prior / n_old, 3) AS per_10k_before,
       round(10000.0 * (recent / n_new - prior / n_old), 3) AS gain_per_10k
FROM hits CROSS JOIN totals
WHERE covered = 14 AND n_new > 0 AND n_old > 0 AND recent / n_new > prior / n_old
ORDER BY gain_per_10k DESC, recent DESC, signal
LIMIT 50;

-- 5. Spot check one hashtag. Replace 'squishy' with a lead from query 2.
-- For a sound use AND sound_id = toUInt64('...') instead of has(...).
-- For a phrase, match the same two tokens among the first 24 in query 4.
-- The top posts can contain irrelevant tags. Check context before counting them.
-- This returns post IDs to verify separately. It cannot measure independent creators.
WITH toStartOfDay(now('UTC')) AS day0
SELECT toString(video_id) AS id, posted_at, views, shares, stats_updated_at,
       toString(sound_id) AS sound, substringUTF8(caption, 1, 120) AS context
FROM tiktok.videos
WHERE country = 'US'
  AND posted_at >= day0 - INTERVAL 14 DAY AND posted_at < day0
  AND type = 'video' AND duration_ms BETWEEN 1 AND 90000
  AND is_ad = 0 AND is_shop_video = 0 AND branded_content = ''
  AND posted_at >= day0 - INTERVAL 7 DAY
  AND has(hashtags, 'squishy')
ORDER BY views DESC, video_id
LIMIT 12;
