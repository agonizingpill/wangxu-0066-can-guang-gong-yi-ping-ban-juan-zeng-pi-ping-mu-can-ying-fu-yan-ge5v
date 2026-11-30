CREATE TABLE donor_lots (
    code text PRIMARY KEY, donor_code text NOT NULL, transfer_stub text NOT NULL UNIQUE,
    scope text NOT NULL CHECK(scope IN('classroom_and_audio','audio_only'))
);
CREATE TABLE tablets (
    code text PRIMARY KEY, lot text NOT NULL REFERENCES donor_lots(code),
    serial text NOT NULL UNIQUE, category text NOT NULL CHECK(category IN('small','large')),
    state text NOT NULL DEFAULT 'awaiting_test' CHECK(state IN('awaiting_test','routed'))
);
