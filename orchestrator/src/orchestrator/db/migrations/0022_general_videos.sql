-- LIVESTACK-74: general videos, about no one car (interviews with staff,
-- several cars on the track).
--
-- "Vídeo geral" on the job page: car and passagem stay NULL, the prova is
-- optional, results and the clock never apply. The clip's lower third is
-- the title (no car chip) over a second line (else the prova's name), or
-- nothing at all with "Sem tarja". 0 / NULL for every job from before
-- this change: a car's video, as they all were.
ALTER TABLE jobs ADD COLUMN general_video INTEGER NOT NULL DEFAULT 0;
ALTER TABLE jobs ADD COLUMN general_title TEXT;
ALTER TABLE jobs ADD COLUMN general_second_line TEXT;
ALTER TABLE jobs ADD COLUMN no_lower_third INTEGER NOT NULL DEFAULT 0;

-- The studio file name handed out with the job's latest process claim,
-- "geral/20261201-1405-entrevista.mp4" (shared.layout): kept so a second
-- general video filmed in the same minute with the same title, claimed
-- before this one is delivered, is given "-v2" instead of the same name,
-- and so an outbox upload is filed under the name the worker was given.
-- NULL until a general video's first claim.
ALTER TABLE jobs ADD COLUMN general_clip_path TEXT;
