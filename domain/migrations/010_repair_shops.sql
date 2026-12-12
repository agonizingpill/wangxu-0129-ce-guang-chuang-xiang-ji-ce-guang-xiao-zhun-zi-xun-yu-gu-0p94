CREATE TABLE repair_shops_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    city TEXT NOT NULL CHECK(length(city) BETWEEN 1 AND 400),
slots INTEGER NOT NULL CHECK (slots BETWEEN 1 AND 100),
rank INTEGER NOT NULL,
score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES repair_shops_revisions (ref, revision)
);
CREATE INDEX repair_shops_unwithdrawn_reference ON repair_shops_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX repair_shops_by_timestamp ON repair_shops_revisions (recorded_at, ref, revision);
CREATE VIEW repair_shops_current AS
    SELECT r.* FROM repair_shops_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM repair_shops_revisions AS v WHERE v.ref=r.ref
    );
