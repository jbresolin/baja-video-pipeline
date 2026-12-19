-- LIVESTACK-91: a run that was not completed ("Não concluiu").
--
-- The reviewer ticks "Não concluiu" on the job page and marks the moment the
-- run was abandoned, in raw-video seconds like the cuts and the other marks.
-- The clip then shows the prova's abort text from that moment on, in the
-- clock's place (or the result line's, without a clock), and never a result.
--   run_aborted:   0 = a run like any other, which is every job before this.
--   abort_mark_s:  NULL = not marked.
ALTER TABLE jobs ADD COLUMN run_aborted INTEGER NOT NULL DEFAULT 0;
ALTER TABLE jobs ADD COLUMN abort_mark_s REAL;
