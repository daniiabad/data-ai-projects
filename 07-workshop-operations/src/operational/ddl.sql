-- Operational model of the workshop app (system of record). Written for SQLite so it runs anywhere;
-- the same constraints port to any relational database.
-- Every rule that used to live only in the app's screens is enforced here, so a double click,
-- a script or a second app cannot break it: primary/foreign keys, CHECK lists, NOT NULL,
-- UNIQUE keys that make the critical writes idempotent, soft delete and an audit trail.
PRAGMA foreign_keys = ON;

CREATE TABLE customers (
  customer_id   TEXT PRIMARY KEY,
  customer_name TEXT NOT NULL,
  customer_type TEXT NOT NULL CHECK (customer_type IN ('FLEET', 'RENTAL', 'INSTITUTIONAL', 'PRIVATE')),
  active        INTEGER NOT NULL CHECK (active IN (0, 1))
);

CREATE TABLE parts (
  part_id       TEXT PRIMARY KEY,
  part_ref      TEXT NOT NULL UNIQUE,              -- a reference change cascades to every child row
  description   TEXT NOT NULL,
  stock_on_hand INTEGER NOT NULL CHECK (stock_on_hand >= 0),
  min_stock     INTEGER NOT NULL CHECK (min_stock >= 0),
  bin_location  TEXT,
  unit_price    NUMERIC NOT NULL CHECK (unit_price >= 0),
  unit          TEXT NOT NULL CHECK (unit IN ('ea', 'dL', 'cl')),
  active        INTEGER NOT NULL CHECK (active IN (0, 1))
);

CREATE TABLE operations (                           -- the operations a campaign is made of
  operation_id      TEXT PRIMARY KEY,
  campaign_code     TEXT NOT NULL,
  campaign_category TEXT NOT NULL,
  severity          TEXT NOT NULL CHECK (severity IN ('Low', 'Medium', 'High', 'Critical')),
  vehicle_model     TEXT NOT NULL,
  labour_code       TEXT NOT NULL,
  operation_type    TEXT NOT NULL,
  est_minutes       INTEGER NOT NULL CHECK (est_minutes > 0)
);

CREATE TABLE campaign_parts (                       -- theoretical parts per operation (the bill of materials)
  line_id      TEXT PRIMARY KEY,
  operation_id TEXT NOT NULL REFERENCES operations ON UPDATE CASCADE,
  part_ref     TEXT NOT NULL REFERENCES parts (part_ref) ON UPDATE CASCADE,
  quantity     INTEGER NOT NULL CHECK (quantity > 0)
);

CREATE TABLE appointments (
  appointment_id  TEXT PRIMARY KEY,
  vin             TEXT NOT NULL CHECK (length(vin) = 17),
  customer_id     TEXT NOT NULL REFERENCES customers,
  entry_ts        TEXT NOT NULL,                    -- UTC, ISO 8601
  closed_ts       TEXT,
  campaign_codes  TEXT NOT NULL,
  status          TEXT NOT NULL CHECK (status IN ('Not arrived', 'Pending repair', 'Pending invoicing', 'Invoiced', 'Cancelled')),
  repair_order_no TEXT UNIQUE,
  arrival_type    TEXT NOT NULL,
  deleted_at      TEXT,                             -- soft delete: concurrent users never lose a row
  CHECK (closed_ts IS NULL OR closed_ts >= entry_ts),
  CHECK ((status IN ('Pending invoicing', 'Invoiced')) = (closed_ts IS NOT NULL))
);

CREATE TABLE repairs (
  repair_id      TEXT PRIMARY KEY,
  appointment_id TEXT NOT NULL REFERENCES appointments ON UPDATE CASCADE,
  operation_id   TEXT NOT NULL REFERENCES operations ON UPDATE CASCADE,
  mechanic       TEXT NOT NULL,
  start_ts       TEXT NOT NULL,
  end_ts         TEXT,
  actual_minutes INTEGER CHECK (actual_minutes > 0),  -- minutes, never hundredths of an hour, never 0
  not_applicable INTEGER NOT NULL CHECK (not_applicable IN (0, 1)),
  deleted_at     TEXT,
  UNIQUE (appointment_id, operation_id),               -- a double click cannot create the same repair twice
  CHECK (end_ts IS NULL OR end_ts >= start_ts),
  CHECK ((end_ts IS NULL) = (actual_minutes IS NULL))
);

CREATE TABLE invoices (
  invoice_id     TEXT PRIMARY KEY,
  invoice_no     TEXT NOT NULL UNIQUE,
  invoice_date   TEXT NOT NULL,
  appointment_id TEXT NOT NULL REFERENCES appointments ON UPDATE CASCADE,
  campaign_code  TEXT NOT NULL,
  UNIQUE (appointment_id, campaign_code)              -- one invoice per vehicle and campaign
);

CREATE TABLE stock_movements (
  movement_id   TEXT PRIMARY KEY,
  movement_date TEXT NOT NULL,
  part_ref      TEXT NOT NULL REFERENCES parts (part_ref) ON UPDATE CASCADE,
  movement_type TEXT NOT NULL CHECK (movement_type IN ('IN', 'OUT', 'COUNTER_SALE')),
  quantity      INTEGER NOT NULL CHECK (quantity > 0),
  repair_id     TEXT REFERENCES repairs ON UPDATE CASCADE,
  CHECK ((movement_type = 'OUT') = (repair_id IS NOT NULL)),
  UNIQUE (repair_id, part_ref)                       -- a repair consumes each part once
);

CREATE TABLE warranty_lines (                        -- warranty work outside campaigns
  line_id         TEXT PRIMARY KEY,
  appointment_id  TEXT NOT NULL REFERENCES appointments ON UPDATE CASCADE,
  line_type       TEXT NOT NULL CHECK (line_type IN ('LABOUR', 'PART')),
  code            TEXT NOT NULL,
  hundredths_hour INTEGER,                           -- the manufacturer's labour unit, kept as such
  quantity        INTEGER,
  status          TEXT NOT NULL CHECK (status IN ('DRAFT', 'DONE', 'INVOICED')),
  CHECK ((line_type = 'LABOUR') = (hundredths_hour IS NOT NULL AND quantity IS NULL))
);

CREATE TABLE purchase_orders (
  po_line_id   TEXT PRIMARY KEY,
  po_number    TEXT NOT NULL,
  supplier     TEXT NOT NULL,
  part_ref     TEXT NOT NULL REFERENCES parts (part_ref) ON UPDATE CASCADE,
  qty_ordered  INTEGER NOT NULL CHECK (qty_ordered > 0),
  qty_received INTEGER NOT NULL DEFAULT 0,
  order_date   TEXT NOT NULL,
  CHECK (qty_received BETWEEN 0 AND qty_ordered)    -- partial receptions add up, never exceed the order
);

CREATE TABLE receipts (
  receipt_id   TEXT PRIMARY KEY,
  po_line_id   TEXT NOT NULL REFERENCES purchase_orders ON UPDATE CASCADE,
  qty_received INTEGER NOT NULL CHECK (qty_received > 0),
  receipt_date TEXT NOT NULL
);

CREATE TABLE audit_log (
  audit_id   INTEGER PRIMARY KEY AUTOINCREMENT,
  table_name TEXT NOT NULL,
  row_id     TEXT NOT NULL,
  action     TEXT NOT NULL CHECK (action IN ('INSERT', 'UPDATE', 'DELETE')),
  old_value  TEXT,
  new_value  TEXT,
  changed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

-- Audit trail on the tables where a silent change costs money: status, stock and repairs.
CREATE TRIGGER audit_appointment_status AFTER UPDATE OF status ON appointments
WHEN OLD.status IS NOT NEW.status BEGIN
  INSERT INTO audit_log (table_name, row_id, action, old_value, new_value)
  VALUES ('appointments', NEW.appointment_id, 'UPDATE', OLD.status, NEW.status);
END;
CREATE TRIGGER audit_stock AFTER UPDATE OF stock_on_hand ON parts
WHEN OLD.stock_on_hand IS NOT NEW.stock_on_hand BEGIN
  INSERT INTO audit_log (table_name, row_id, action, old_value, new_value)
  VALUES ('parts', NEW.part_ref, 'UPDATE', OLD.stock_on_hand, NEW.stock_on_hand);
END;
CREATE TRIGGER audit_repair_delete AFTER UPDATE OF deleted_at ON repairs
WHEN OLD.deleted_at IS NULL AND NEW.deleted_at IS NOT NULL BEGIN
  INSERT INTO audit_log (table_name, row_id, action, old_value, new_value)
  VALUES ('repairs', NEW.repair_id, 'DELETE', NULL, NEW.deleted_at);
END;
