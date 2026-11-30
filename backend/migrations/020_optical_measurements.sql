CREATE TABLE probes (
    code text PRIMARY KEY, label text NOT NULL, variance_ratio real NOT NULL CHECK(variance_ratio>0)
);
CREATE TABLE calibration_pairs (
    code text PRIMARY KEY, probe text NOT NULL REFERENCES probes(code), test_ratio real NOT NULL,
    standard_ratio real NOT NULL, CHECK(test_ratio BETWEEN 0 AND 1 AND standard_ratio BETWEEN 0 AND 1)
);
CREATE TABLE persistence_tests (
    code text PRIMARY KEY, tablet text NOT NULL REFERENCES tablets(code), probe text NOT NULL REFERENCES probes(code),
    panel_sheet text NOT NULL UNIQUE, created_by text NOT NULL
);
CREATE TABLE persistence_readings (
    test text NOT NULL REFERENCES persistence_tests(code), elapsed_seconds int NOT NULL CHECK(elapsed_seconds IN(15,60)),
    residual real NOT NULL CHECK(residual BETWEEN 0 AND 1), PRIMARY KEY(test,elapsed_seconds)
);
CREATE TABLE calibration_estimates (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, test text NOT NULL REFERENCES persistence_tests(code),
    result jsonb NOT NULL, corpus_hash char(64) NOT NULL
);
