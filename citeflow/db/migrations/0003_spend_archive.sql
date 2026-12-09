-- Hosted spend of runs that a demo reset deleted, one row per UTC day, so that the spending
-- limits still count it (docs/DECISIONS.md D-047).

CREATE TABLE spend_archive (
    day TEXT PRIMARY KEY CHECK (day GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    cost_microusd INTEGER NOT NULL CHECK (cost_microusd >= 0)
) STRICT;
