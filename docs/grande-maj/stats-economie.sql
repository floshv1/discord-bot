-- Stats pour caler l'XP, les gains et les prix (sous-projet 2). Lecture seule, résultats agrégés :
-- aucun identifiant ni pseudo ne sort. À lancer sur le homeserver :
--   ssh homeserver "docker exec -i \$(docker ps -qf name=discord-bot-db) psql -U botuser -d discord_bot" < docs/grande-maj/stats-economie.sql
-- (adapter le filtre « name= » si le conteneur de la base s'appelle autrement : docker ps)
\pset footer off
BEGIN READ ONLY;

\echo '== 1. Membres actifs (au moins 1 message) par mois'
SELECT to_char(date_trunc('month', created_at), 'YYYY-MM') AS mois, count(DISTINCT actor_id) AS actifs,
       count(*) AS messages
FROM audit_logs WHERE event_type = 'message_sent' AND created_at >= now() - interval '8 months'
GROUP BY 1 ORDER BY 1;

\echo '== 2. Minutes « payantes » par membre et par jour actif (XP au plus 1 fois/minute), 90 derniers jours'
WITH m AS (
  SELECT actor_id, created_at::date AS d, count(DISTINCT date_trunc('minute', created_at)) AS minutes,
         count(*) AS msgs,
         count(*) FILTER (WHERE length(coalesce(details->>'content', '')) < 5
                          AND jsonb_array_length(coalesce(details->'attachments', '[]')) = 0) AS courts
  FROM audit_logs WHERE event_type = 'message_sent' AND created_at >= now() - interval '90 days'
  GROUP BY 1, 2
)
SELECT round(avg(minutes), 1) AS moy_minutes, percentile_cont(ARRAY[0.5, 0.75, 0.9, 0.99]) WITHIN GROUP (ORDER BY minutes) AS p50_p75_p90_p99,
       round(100.0 * sum(courts) / nullif(sum(msgs), 0), 1) AS pct_messages_courts
FROM m;

\echo '== 3. Jours actifs par membre sur 30 jours (répartition)'
WITH a AS (
  SELECT actor_id, count(DISTINCT created_at::date) AS jours
  FROM audit_logs WHERE event_type = 'message_sent' AND created_at >= now() - interval '30 days' GROUP BY 1
)
SELECT count(*) AS membres, percentile_cont(ARRAY[0.25, 0.5, 0.75, 0.9]) WITHIN GROUP (ORDER BY jours) AS p25_p50_p75_p90 FROM a;

\echo '== 4. Vocal : heures par membre et par semaine (90 derniers jours, sessions de plus de 12 h ignorées)'
WITH s AS (
  SELECT user_id, date_trunc('week', started_at) AS w,
         sum(extract(epoch FROM (coalesce(ended_at, now()) - started_at))) / 3600 AS h
  FROM voice_sessions
  WHERE started_at >= now() - interval '90 days' AND coalesce(ended_at, now()) - started_at < interval '12 hours'
  GROUP BY 1, 2
)
SELECT count(DISTINCT user_id) AS membres, round(avg(h)::numeric, 1) AS moy_h,
       percentile_cont(ARRAY[0.5, 0.75, 0.9, 0.99]) WITHIN GROUP (ORDER BY h) AS p50_p75_p90_p99 FROM s;

\echo '== 5. Vocal : part du temps passé seul dans un salon (anti-farm)'
WITH s AS (
  SELECT id, channel_id, started_at, coalesce(ended_at, now()) AS ended_at FROM voice_sessions
  WHERE started_at >= now() - interval '90 days' AND coalesce(ended_at, now()) - started_at < interval '12 hours'
), shared AS (
  SELECT a.id, sum(extract(epoch FROM (least(a.ended_at, b.ended_at) - greatest(a.started_at, b.started_at)))) AS sec
  FROM s a JOIN s b ON a.channel_id = b.channel_id AND a.id <> b.id
   AND a.started_at < b.ended_at AND b.started_at < a.ended_at
  GROUP BY a.id
)
SELECT round(100 - 100.0 * sum(least(coalesce(sh.sec, 0), extract(epoch FROM (s.ended_at - s.started_at))))
             / nullif(sum(extract(epoch FROM (s.ended_at - s.started_at))), 0), 1) AS pct_temps_seul_approx
FROM s LEFT JOIN shared sh ON sh.id = s.id;

\echo '== 6. LoLdle : joueurs par jour, essais, indices (60 derniers jours)'
SELECT round(avg(n), 1) AS joueurs_par_jour, max(n) AS max_jour FROM (
  SELECT day, count(*) AS n FROM loldle_results WHERE day >= current_date - 60 GROUP BY day) t;
SELECT round(avg(tries), 1) AS essais_moy, percentile_cont(ARRAY[0.25, 0.5, 0.75]) WITHIN GROUP (ORDER BY tries) AS p25_p50_p75,
       round(100.0 * count(*) FILTER (WHERE tries <= 3) / count(*), 1) AS pct_en_3_ou_moins,
       round(100.0 * count(*) FILTER (WHERE hints > 0) / count(*), 1) AS pct_avec_indice
FROM loldle_results WHERE day >= current_date - 60;

\echo '== 7. LoLdle : plus longues séries en cours ou passées (répartition)'
WITH r AS (
  SELECT user_id, day, day - (row_number() OVER (PARTITION BY user_id ORDER BY day))::int AS grp FROM loldle_results
), streaks AS (SELECT user_id, max(cnt) AS best FROM (SELECT user_id, grp, count(*) AS cnt FROM r GROUP BY 1, 2) x GROUP BY 1)
SELECT count(*) AS joueurs, percentile_cont(ARRAY[0.5, 0.75, 0.9]) WITHIN GROUP (ORDER BY best) AS p50_p75_p90, max(best) AS record
FROM streaks;

\echo '== 8. Floshcoins : répartition des soldes et masse totale'
SELECT count(*) AS portefeuilles, sum(balance) AS masse_totale,
       percentile_cont(ARRAY[0.25, 0.5, 0.75, 0.9]) WITHIN GROUP (ORDER BY balance) AS p25_p50_p75_p90, max(balance) AS max
FROM currency_wallets WHERE user_id <> 0;

\echo '== 9. Paris : parieurs et mises par mois'
SELECT to_char(date_trunc('month', b.created_at), 'YYYY-MM') AS mois, count(DISTINCT b.user_id) AS parieurs,
       count(*) AS paris, sum(b.amount) AS mises, round(avg(b.amount)) AS mise_moy
FROM betting_bets b WHERE b.created_at >= now() - interval '6 months' GROUP BY 1 ORDER BY 1;

\echo '== 10. Musique, customs, anniversaires, suggestions'
SELECT (SELECT count(*) FROM music_history WHERE played_at >= now() - interval '90 days') AS morceaux_90j,
       (SELECT count(DISTINCT requester_id) FROM music_history WHERE played_at >= now() - interval '90 days') AS demandeurs_90j,
       (SELECT count(*) FROM customs WHERE created_at >= now() - interval '90 days') AS customs_90j,
       (SELECT count(DISTINCT s.user_id) FROM custom_signups s JOIN customs c ON c.id = s.custom_id
         WHERE c.created_at >= now() - interval '90 days') AS joueurs_customs_90j,
       (SELECT count(*) FROM birthdays) AS anniversaires_enregistres,
       (SELECT count(*) FROM suggestions) AS suggestions_total;

ROLLBACK;
