-- LIVESTACK-90: discard after processing, and withdrawing the clip from the studio.
--
-- A video may now be discarded after its clip was delivered. The clip must
-- then leave the studio PC too (its line in latest.m3u and its file), which
-- only the studio can do, on a later heartbeat. Two times on the job say
-- how far that got:
--
--   clip_withdrawal_requested_at  set at the discard when the job has a clip
--                                 version (so a clip is, or may be, in the
--                                 studio); the studio's heartbeat answer
--                                 lists the job from then on.
--   clip_withdrawn_at             set when the studio confirmed that nothing
--                                 of the clip is left in its folder; the
--                                 job is no longer listed.
--
-- Both NULL = nothing to withdraw: every job from before this change, a job
-- that is not discarded, and a discard with no clip. "Restaurar" clears both.
ALTER TABLE jobs ADD COLUMN clip_withdrawal_requested_at TEXT;
ALTER TABLE jobs ADD COLUMN clip_withdrawn_at TEXT;
