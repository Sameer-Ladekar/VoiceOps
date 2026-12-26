-- Money is stored in paise (1 rupee = 100 paise), so there are no rounding errors.

CREATE TABLE IF NOT EXISTS customers (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id     TEXT NOT NULL UNIQUE,
    username       TEXT NOT NULL UNIQUE,
    email          TEXT NOT NULL UNIQUE,
    full_name      TEXT NOT NULL,
    password_hash  TEXT NOT NULL,                       -- never the password itself
    is_staff       BOOLEAN NOT NULL DEFAULT FALSE       -- staff can see and close cases
);

CREATE TABLE IF NOT EXISTS orders (
    id            TEXT PRIMARY KEY,
    customer_id   BIGINT NOT NULL REFERENCES customers(id),
    item          TEXT NOT NULL,
    amount_paise  INTEGER NOT NULL CHECK (amount_paise > 0),
    status        TEXT NOT NULL CHECK (status IN ('placed', 'shipped', 'delivered', 'returned')),
    delivered_at  TIMESTAMPTZ,
    CHECK (status NOT IN ('delivered', 'returned') OR delivered_at IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS orders_customer_id ON orders (customer_id);

CREATE TABLE IF NOT EXISTS refunds (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id      TEXT NOT NULL UNIQUE REFERENCES orders(id),   -- UNIQUE: one order can never have two refunds
    amount_paise  INTEGER NOT NULL CHECK (amount_paise > 0),
    status        TEXT NOT NULL DEFAULT 'requested' CHECK (status IN ('requested', 'paid')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Work for the background worker: paying the refunds
CREATE TABLE IF NOT EXISTS jobs (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    refund_id  BIGINT NOT NULL UNIQUE REFERENCES refunds(id),   -- one job for each refund
    status     TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'done', 'failed')),
    tries      INTEGER NOT NULL DEFAULT 0,
    run_at     TIMESTAMPTZ NOT NULL DEFAULT now()               -- not before this time
);
CREATE INDEX IF NOT EXISTS jobs_waiting ON jobs (run_at) WHERE status = 'waiting';

-- Some orders are subscriptions with a bill
CREATE TABLE IF NOT EXISTS subscriptions (
    order_id          TEXT PRIMARY KEY REFERENCES orders(id),
    amount_due_paise  INTEGER NOT NULL CHECK (amount_due_paise >= 0),   -- 0 = the bill is paid
    due_date          DATE NOT NULL,
    extended          BOOLEAN NOT NULL DEFAULT FALSE
);

-- Problems that a person in the store has to look at
CREATE TABLE IF NOT EXISTS cases (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id    TEXT NOT NULL REFERENCES orders(id),
    kind        TEXT NOT NULL CHECK (kind IN ('missing_package', 'disputed_charge', 'price_match', 'failed_refund')),
    status      TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (order_id, kind)
);

-- One row for each chat request. It has no customer text, only what happened and how long it took.
CREATE TABLE IF NOT EXISTS chat_log (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id  BIGINT NOT NULL REFERENCES customers(id),
    outcome      TEXT NOT NULL,
    tool         TEXT,
    model_ms     INTEGER,               -- waiting in line + the model's reply. Empty if the model gave no reply
    total_ms     INTEGER NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS chat_log_created_at ON chat_log (created_at);
