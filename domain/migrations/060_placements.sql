CREATE TABLE placements_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    shift TEXT NOT NULL CHECK(length(shift) BETWEEN 1 AND 80),
    digest TEXT NOT NULL,
    as_of INTEGER NOT NULL,
    window_hours INTEGER NOT NULL CHECK (window_hours BETWEEN 1 AND 168),
    shop_ref TEXT,
    shop_revision INTEGER,
    shop_name TEXT,
    action TEXT,
    basis TEXT NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES placements_revisions (ref, revision),
    FOREIGN KEY (shop_ref, shop_revision) REFERENCES repair_shops_revisions (ref, revision)
);
CREATE INDEX placements_by_shop ON placements_revisions (shop_ref, recorded_at DESC, ref, revision);
CREATE INDEX placements_by_shift ON placements_revisions (shift);
CREATE VIEW placements_current AS
    SELECT r.* FROM placements_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM placements_revisions AS v WHERE v.ref=r.ref
    );
