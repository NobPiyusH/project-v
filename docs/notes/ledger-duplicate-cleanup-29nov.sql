-- One-off ledger cleanup, written 29 Nov 2026. NOT RUN. Run it only after the owner says yes.
--
-- Why: until today the GPU watchdog booked a cost entry when it ended a pod for the video budget deadline, and the broker then
-- booked the same rental again when it let go of the pod. Fixed in code the same day (the broker books broker rentals; the watchdog
-- writes evidence only, and the broker skips a pod that already has a cost entry).
--
-- Today's duplicate (pod m86sfb4ag9edvq, RTX A6000, $0.69/h):
--   09:46:31  Rs 46.8794  "GPU watchdog terminated pod m86sfb4ag9edvq ..."   no video id  <- the duplicate, remove
--   09:47:17  Rs 46.4470  "GPU rental m86sfb4ag9edvq ... ended: clip batch saved" video 2432a191  <- keep (booked on the video)
--
-- How to run (owner's yes first):
--   docker cp docs/notes/ledger-duplicate-cleanup-29nov.sql projectv-postgres-1:/tmp/c.sql
--   docker exec projectv-postgres-1 sh -c 'psql -U $POSTGRES_USER -d $POSTGRES_DB -f /tmp/c.sql'

BEGIN;

-- 1. Show the two rows first.
SELECT id, ts, video_id, amount_inr, left(note, 100) AS note
FROM cost_entry WHERE note LIKE '%m86sfb4ag9edvq%' ORDER BY ts;

-- 2. Remove the watchdog row only (exactly one row; anything else rolls back).
DO $$
DECLARE n int;
BEGIN
  DELETE FROM cost_entry
  WHERE note LIKE 'GPU watchdog terminated pod m86sfb4ag9edvq%' AND video_id IS NULL AND amount_inr = 46.8794;
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n <> 1 THEN RAISE EXCEPTION 'expected 1 row, found %', n; END IF;
END $$;

COMMIT;

-- 3. 21 Nov 2026 suspects, for the owner to confirm against the RunPod billing page (read-only; delete nothing from here without a yes).
-- No pod that day has both a watchdog kill row and a broker rental row (the pattern above). What is left to check are the dry-run
-- watchdog rows for the hand-run test pods without a lease (projectv-picab5, projectv-sail-svi). Pods h8tj759y58ikiq, gum34uae1zkqcr and
-- kxf64ngwwkzcl8 have two rows each: by design each row books only the time since the previous one, so they are probably NOT duplicates,
-- but the 21 Nov total (about Rs 160 of dry-run rows) should match what RunPod billed for those pods that day.
SELECT to_char(ts, 'MM-DD HH24:MI') AS t, amount_inr, units AS hours,
       substring(note FROM 'pod ([A-Za-z0-9]+)') AS pod, left(note, 90) AS note
FROM cost_entry
WHERE date(ts) = '2026-11-21' AND provider_id = 'runpod' AND note LIKE 'GPU watchdog (dry-run)%'
ORDER BY pod, ts;

-- Any pod (any day) booked by both the watchdog and the broker: should list only m86sfb4ag9edvq before step 2, nothing after.
SELECT substring(note FROM '(?:pod|rental) ([A-Za-z0-9]{6,20})') AS pod, count(*) AS rows, sum(amount_inr) AS inr
FROM cost_entry
WHERE note LIKE 'GPU watchdog terminated pod%' OR note LIKE 'GPU rental%'
GROUP BY 1
HAVING count(*) FILTER (WHERE note LIKE 'GPU watchdog terminated%') > 0 AND count(*) FILTER (WHERE note LIKE 'GPU rental%') > 0;
