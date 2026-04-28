-- Progressive analysis: per-category status and metadata for polling UI.
-- Apply manually (no Django migration). PostgreSQL (see insights/settings.py).

ALTER TABLE report_ai_analysis
    ADD COLUMN IF NOT EXISTS analysis_progress JSONB NULL;

COMMENT ON COLUMN report_ai_analysis.analysis_progress IS
    'Progressive run state: overall status, per-category status/timestamps/errors, optional run_meta.';
