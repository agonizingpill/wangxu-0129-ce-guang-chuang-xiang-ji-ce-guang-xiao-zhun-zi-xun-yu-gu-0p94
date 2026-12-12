CREATE TABLE forecasts_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    touchpoint_key TEXT NOT NULL CHECK(length(touchpoint_key) BETWEEN 1 AND 400),
observations INTEGER NOT NULL CHECK (observations BETWEEN 0 AND 10000),
conversions INTEGER NOT NULL CHECK (conversions BETWEEN 0 AND 10000),
rank INTEGER NOT NULL,
score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
touchpoints_ref TEXT NOT NULL,
touchpoints_revision INTEGER NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES forecasts_revisions (ref, revision),
FOREIGN KEY (touchpoints_ref,touchpoints_revision) REFERENCES touchpoints_revisions (ref, revision)
);
CREATE INDEX forecasts_unwithdrawn_reference ON forecasts_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX forecasts_by_timestamp ON forecasts_revisions (recorded_at, ref, revision);
CREATE VIEW forecasts_current AS
    SELECT r.* FROM forecasts_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM forecasts_revisions AS v WHERE v.ref=r.ref
    );


CREATE TABLE consultation_events (
    event TEXT PRIMARY KEY,
    trace TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('impression','click','reservation')),
    at INTEGER NOT NULL,
    entry TEXT NOT NULL,
    entry_rev INTEGER NOT NULL,
    FOREIGN KEY(entry,entry_rev) REFERENCES touchpoints_revisions(ref,revision)
);
CREATE INDEX consultation_event_attr ON consultation_events(entry,entry_rev,trace,at);
