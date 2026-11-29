CREATE TABLE IF NOT EXISTS designs (
    id UUID PRIMARY KEY,
    owner_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    requirements TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('multi', 'single')),
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'ok', 'error', 'cancelled')),
    cancel_requested BOOLEAN NOT NULL DEFAULT false,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    seconds DOUBLE PRECISION,
    error TEXT,
    error_code TEXT,
    run_options JSONB NOT NULL DEFAULT '{}'::jsonb,
    trace JSONB NOT NULL DEFAULT '[]'::jsonb
);
CREATE INDEX IF NOT EXISTS designs_created_at_idx ON designs (created_at DESC, id);
CREATE INDEX IF NOT EXISTS designs_pending_idx ON designs (owner_id) WHERE status IN ('queued', 'running');

CREATE TABLE IF NOT EXISTS design_versions (
    id UUID PRIMARY KEY,
    design_id UUID NOT NULL REFERENCES designs(id) ON DELETE CASCADE,
    version INTEGER NOT NULL CHECK (version > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    source TEXT NOT NULL CHECK (source IN ('llm', 'manual_edit')),
    artifact JSONB NOT NULL,
    postgres_validation JSONB,
    UNIQUE (design_id, version)
);
