-- Una misma generación puede aparecer en más de una respuesta HTTP.
ALTER TABLE usage_ledger
    ADD COLUMN IF NOT EXISTS generation_id TEXT,
    ADD COLUMN IF NOT EXISTS total_tokens INTEGER,
    ADD COLUMN IF NOT EXISTS reasoning_tokens INTEGER;

CREATE UNIQUE INDEX IF NOT EXISTS usage_ledger_generation_id_idx ON usage_ledger (generation_id);
