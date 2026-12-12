CREATE TABLE touchpoints_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    calibration_key TEXT NOT NULL CHECK(length(calibration_key) BETWEEN 1 AND 400),
channel TEXT NOT NULL CHECK(length(channel) BETWEEN 1 AND 400),
enabled INTEGER NOT NULL CHECK (enabled IN (0,1)),
rank INTEGER NOT NULL,
score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
calibrations_ref TEXT NOT NULL,
calibrations_revision INTEGER NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES touchpoints_revisions (ref, revision),
FOREIGN KEY (calibrations_ref,calibrations_revision) REFERENCES calibrations_revisions (ref, revision)
);
CREATE INDEX touchpoints_unwithdrawn_reference ON touchpoints_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX touchpoints_by_timestamp ON touchpoints_revisions (recorded_at, ref, revision);
CREATE VIEW touchpoints_current AS
    SELECT r.* FROM touchpoints_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM touchpoints_revisions AS v WHERE v.ref=r.ref
    );
