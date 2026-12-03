-- LIVESTACK-75: the result line from a marked moment of the clip.
--
-- For a prova without a clock whose result block says `"from_mark": true`
-- (Suspensão, for one), the reviewer marks the frame where the car crossed
-- the line or got stuck ("Resultado" on the job page, the r key), in
-- raw-video seconds like the cuts and the other marks. The result pill is
-- then on from that frame to the end of the clip. NULL = not marked, so the
-- result is on the whole clip, which is every job from before this change.
ALTER TABLE jobs ADD COLUMN result_mark_s REAL;
