-- LIVESTACK-92: hold a version for review before publishing, and roll back
-- to the previous version (design §55).
--
-- On the job:
--   hold_for_review         "Marcar para revisão antes de publicar", as last
--                           saved with "Pronto" or "Salvar e reprocessar".
--   claimed_review_json     the review data (the job page's fields) as they
--                           were when a worker claimed the render; it becomes
--                           the new clip version's review_json.
--   kept_copy_requested_at  the current version must come back to the VPS
--                           outbox from where it is kept (the master's
--                           archive, a worker) before the studio can take it:
--                           set by a roll back, cleared when it arrived.
ALTER TABLE jobs ADD COLUMN hold_for_review INTEGER NOT NULL DEFAULT 0;
ALTER TABLE jobs ADD COLUMN claimed_review_json TEXT;
ALTER TABLE jobs ADD COLUMN kept_copy_requested_at TEXT;

-- On each clip version:
--   review_json              the review data that produced it (NULL for
--                            versions from before this change: a roll back
--                            to one of those cannot restore the review).
--   requested_by             the reviewer whose "Pronto" / "Salvar e
--                            reprocessar" asked for it.
--   held_at                  set when it arrived held for review.
--   published_at, _by        a held version's "Publicar".
--   delivered_at             the studio's last ACK of this very version.
--   studio_relative_path     the name the studio stored it under then,
--   route                    and how it got there ('direct' or 'outbox').
--   removed_at, _by, removal "Descartar esta versão" ('dropped') or "Voltar
--                            para a versão anterior" ('rolled_back').
--   withdrawal_requested_at  a removed version the studio may have: it is
--                            asked to delete it (by hash, design §51).
--   withdrawal_listed_at     the last heartbeat answer that listed it: the
--                            studio's confirmation is about what it was told.
--   withdrawn_at             the studio confirmed.
ALTER TABLE clip_versions ADD COLUMN review_json TEXT;
ALTER TABLE clip_versions ADD COLUMN requested_by TEXT;
ALTER TABLE clip_versions ADD COLUMN held_at TEXT;
ALTER TABLE clip_versions ADD COLUMN published_at TEXT;
ALTER TABLE clip_versions ADD COLUMN published_by TEXT;
ALTER TABLE clip_versions ADD COLUMN delivered_at TEXT;
ALTER TABLE clip_versions ADD COLUMN studio_relative_path TEXT;
ALTER TABLE clip_versions ADD COLUMN route TEXT;
ALTER TABLE clip_versions ADD COLUMN removed_at TEXT;
ALTER TABLE clip_versions ADD COLUMN removed_by TEXT;
ALTER TABLE clip_versions ADD COLUMN removal TEXT;
ALTER TABLE clip_versions ADD COLUMN withdrawal_requested_at TEXT;
ALTER TABLE clip_versions ADD COLUMN withdrawal_listed_at TEXT;
ALTER TABLE clip_versions ADD COLUMN withdrawn_at TEXT;

-- The current clip of every delivered job: its delivery, per version now.
UPDATE clip_versions
   SET delivered_at = (SELECT jobs.clip_delivered_at FROM jobs
                        WHERE jobs.id = clip_versions.job_id
                          AND jobs.clip_sha256 = clip_versions.sha256),
       studio_relative_path = (SELECT jobs.clip_relative_path FROM jobs
                                WHERE jobs.id = clip_versions.job_id
                                  AND jobs.clip_sha256 = clip_versions.sha256
                                  AND jobs.clip_delivered_at IS NOT NULL),
       route = (SELECT jobs.clip_route FROM jobs
                 WHERE jobs.id = clip_versions.job_id
                   AND jobs.clip_sha256 = clip_versions.sha256
                   AND jobs.clip_delivered_at IS NOT NULL);
