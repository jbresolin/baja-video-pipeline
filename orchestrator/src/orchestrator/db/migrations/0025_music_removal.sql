-- LIVESTACK-87: remove or reduce background music, per video.
--
-- "Música: manter / reduzir / remover" on the job page, saved with the
-- review like "Sem áudio". 'keep' is every job from before this change.
ALTER TABLE jobs ADD COLUMN music TEXT NOT NULL DEFAULT 'keep';

-- The optional music pack of a worker PC (design §53).
--   music_pack_json:          the worker's last report (MusicPackReport), from
--                             its heartbeat; NULL = never reported (a worker
--                             before 0.13.0).
--   music_pack_command_json:  what an admin asked on Frota and the worker has
--                             not taken on yet: {"id": "...", "action":
--                             "install" | "remove"}; NULL = nothing waiting.
ALTER TABLE workers ADD COLUMN music_pack_json TEXT;
ALTER TABLE workers ADD COLUMN music_pack_command_json TEXT;
