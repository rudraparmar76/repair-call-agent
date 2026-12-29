-- PostgreSQL schema. Safe to run more than once.

CREATE TABLE IF NOT EXISTS customers (
    id           SERIAL PRIMARY KEY,
    name         TEXT NOT NULL,
    phone        TEXT NOT NULL UNIQUE,
    address      TEXT NOT NULL,
    do_not_call  BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS technicians (
    id     SERIAL PRIMARY KEY,
    name   TEXT NOT NULL,
    phone  TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS time_slots (
    code        TEXT PRIMARY KEY,
    label       TEXT NOT NULL,
    start_time  TIME NOT NULL UNIQUE
);

-- The original booking and its current status.
CREATE TABLE IF NOT EXISTS visits (
    id                   SERIAL PRIMARY KEY,
    customer_id          INT NOT NULL REFERENCES customers(id),
    technician_id        INT NOT NULL REFERENCES technicians(id),
    visit_date           DATE NOT NULL,
    slot                 TEXT NOT NULL REFERENCES time_slots(code),
    appliance            TEXT NOT NULL,
    status               TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'confirmed', 'rescheduled', 'cancelled', 'unconfirmed', 'on_hold')),
    appliance_problem    TEXT,
    landmark             TEXT,
    UNIQUE (technician_id, visit_date, slot)
);

CREATE TABLE IF NOT EXISTS waitlist (
    id                 SERIAL PRIMARY KEY,
    customer_id        INT NOT NULL REFERENCES customers(id),
    appliance          TEXT NOT NULL,
    appliance_problem  TEXT NOT NULL,
    preferred_slot     TEXT REFERENCES time_slots(code),  -- NULL means any slot
    added_at           TIMESTAMPTZ NOT NULL,
    status             TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'assigned'))
);

-- Every answer the customer gave: key presses, silence, and spoken follow-ups.
CREATE TABLE IF NOT EXISTS call_responses (
    id           SERIAL PRIMARY KEY,
    visit_id     INT NOT NULL REFERENCES visits(id),
    call_id      TEXT NOT NULL,
    attempt      INT NOT NULL,
    stage        TEXT NOT NULL CHECK (stage IN ('menu', 'details')),
    raw_input    TEXT,
    response     TEXT NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Who actually goes where. One row = one occupied technician slot.
CREATE TABLE IF NOT EXISTS final_schedule (
    id             SERIAL PRIMARY KEY,
    technician_id  INT NOT NULL REFERENCES technicians(id),
    visit_date     DATE NOT NULL,
    slot           TEXT NOT NULL REFERENCES time_slots(code),
    customer_id    INT NOT NULL REFERENCES customers(id),
    visit_id       INT UNIQUE REFERENCES visits(id),
    waitlist_id    INT UNIQUE REFERENCES waitlist(id),
    appliance      TEXT NOT NULL,
    status         TEXT NOT NULL
        CHECK (status IN ('pending', 'confirmed', 'rescheduled', 'unconfirmed', 'on_hold', 'from_waitlist')),
    reason         TEXT NOT NULL,
    -- The database itself refuses to book one technician twice in the same slot.
    CONSTRAINT one_visit_per_technician_slot UNIQUE (technician_id, visit_date, slot),
    CHECK ((visit_id IS NULL) <> (waitlist_id IS NULL))
);
