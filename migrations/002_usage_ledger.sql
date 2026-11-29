-- Cuota global diaria en UTC; una reserva se confirma antes de cada intento HTTP.
CREATE TABLE IF NOT EXISTS quota (
    day DATE NOT NULL,
    kind TEXT NOT NULL,
    count INTEGER NOT NULL CHECK (count >= 0),
    PRIMARY KEY (day, kind)
);
CREATE TABLE IF NOT EXISTS usage_ledger (
    ts TIMESTAMPTZ NOT NULL,
    model TEXT NOT NULL,
    input_tokens INTEGER,
    output_tokens INTEGER
);
