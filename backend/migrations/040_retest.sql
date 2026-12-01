-- One booked re-measurement per tablet, probe calibration epochs, recalculation
-- generations and the evidence frozen on a handoff.

ALTER TABLE persistence_tests ADD COLUMN created_at timestamptz NOT NULL DEFAULT now();

-- Every appended reference pair advances its probe's calibration epoch. An
-- estimate stays usable only while the epoch it was calculated from is current.
ALTER TABLE probes ADD COLUMN calibration_epoch int NOT NULL DEFAULT 1 CHECK (calibration_epoch >= 1);

ALTER TABLE calibration_estimates
    ADD COLUMN probe text REFERENCES probes(code),
    ADD COLUMN calibration_epoch int,
    ADD COLUMN status text NOT NULL DEFAULT 'valid' CHECK (status IN ('valid', 'stale'));
UPDATE calibration_estimates ce SET probe = t.probe FROM persistence_tests t WHERE t.code = ce.test;
UPDATE calibration_estimates SET calibration_epoch = 1 WHERE calibration_epoch IS NULL;
ALTER TABLE calibration_estimates ALTER COLUMN probe SET NOT NULL;
ALTER TABLE calibration_estimates ALTER COLUMN calibration_epoch SET NOT NULL;
CREATE INDEX calibration_estimates_test ON calibration_estimates(test, id DESC);

-- A re-measurement is agreed before measuring: another probe and another tester
-- are fixed up front, and a tablet carries at most one such booking. `test` is
-- filled in when the booked sheet is opened. `generation` advances on every
-- recalculation request; `pending_generation` marks one still running.
CREATE TABLE retest_bookings (
    tablet text PRIMARY KEY REFERENCES tablets(code),
    initial_test text NOT NULL REFERENCES persistence_tests(code),
    initial_estimate bigint NOT NULL REFERENCES calibration_estimates(id),
    probe text NOT NULL REFERENCES probes(code),
    tester text NOT NULL REFERENCES users(username),
    test text UNIQUE REFERENCES persistence_tests(code),
    request_ref text NOT NULL UNIQUE,
    booked_by text NOT NULL REFERENCES users(username),
    booked_at timestamptz NOT NULL DEFAULT now(),
    generation int NOT NULL DEFAULT 1 CHECK (generation >= 1),
    pending_generation int
);

CREATE TABLE retest_recalculations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tablet text NOT NULL REFERENCES retest_bookings(tablet),
    generation int NOT NULL CHECK (generation >= 1),
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'passed', 'failed', 'stale')),
    detail text NOT NULL DEFAULT '',
    report jsonb,
    requested_by text NOT NULL REFERENCES users(username),
    created_at timestamptz NOT NULL DEFAULT now(),
    settled_at timestamptz,
    UNIQUE (tablet, generation)
);

-- The tests and calibrated intervals exactly as accepted when signing.
ALTER TABLE asset_handoffs ADD COLUMN evidence jsonb NOT NULL DEFAULT '{}'::jsonb;
