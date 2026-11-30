CREATE TABLE audio_checks (
    test text PRIMARY KEY REFERENCES persistence_tests(code), witness_note text NOT NULL UNIQUE,
    speaker_confirmed boolean NOT NULL, checked_by text NOT NULL
);
CREATE TABLE asset_handoffs (
    tablet text PRIMARY KEY REFERENCES tablets(code), test text UNIQUE NOT NULL REFERENCES persistence_tests(code),
    estimate bigint NOT NULL REFERENCES calibration_estimates(id),
    use_kind text NOT NULL CHECK(use_kind IN('classroom','audio_station')),
    outlet text NOT NULL, form_code text NOT NULL UNIQUE, signed_by text NOT NULL,
    signed_at timestamptz NOT NULL DEFAULT now()
);
