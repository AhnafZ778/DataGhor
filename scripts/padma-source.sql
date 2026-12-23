-- Installed once, inside the migration transaction. No browser role or public schema.
-- Refuse collisions instead of reusing existing tables or logins.
CREATE SCHEMA padma_source;
SET LOCAL search_path = padma_source, pg_catalog;

CREATE TABLE customers (
  id integer PRIMARY KEY CHECK (id BETWEEN 1 AND 9999),
  name text NOT NULL, city text NOT NULL, email text NOT NULL UNIQUE, address text,
  disputed boolean NOT NULL DEFAULT false, erased_at timestamptz,
  subject_id uuid UNIQUE, upstream_session text, session_at timestamptz,
  record_id uuid UNIQUE, sync_stage text NOT NULL DEFAULT 'unlinked',
  record_version integer, token_hint text, sync_status text,
  source_linked_at timestamptz, sync_run uuid, sync_checked_at timestamptz,
  protection_revision integer NOT NULL DEFAULT 0, protection_synced integer NOT NULL DEFAULT 0
);
CREATE TABLE orders (
  id integer PRIMARY KEY, customer_id integer NOT NULL REFERENCES customers(id),
  amount integer NOT NULL, ordered_on date NOT NULL
);
CREATE TABLE padma_connection (
  singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
  sealed_keys text NOT NULL, customer_id integer NOT NULL REFERENCES customers(id)
);
CREATE TABLE helper_worker_health (
  id boolean PRIMARY KEY DEFAULT true CHECK (id), checked_at timestamptz NOT NULL
);
CREATE TABLE source_applied (job_id uuid PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE courier_records (
  disclosure_id uuid PRIMARY KEY, subject_id uuid NOT NULL,
  name text, address text, updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE courier_applied (action_id uuid PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE deliveries (
  id uuid PRIMARY KEY, customer_id integer NOT NULL REFERENCES customers(id),
  created_at timestamptz NOT NULL DEFAULT now(), state text NOT NULL DEFAULT 'pending',
  reason text, disclosure_id uuid UNIQUE, confirmed_at timestamptz, retries integer NOT NULL DEFAULT 0
);
CREATE TABLE promotional_inbox (
  disclosure_id uuid PRIMARY KEY, customer_id integer NOT NULL REFERENCES customers(id),
  received_at timestamptz NOT NULL DEFAULT now(), message text NOT NULL
);
CREATE INDEX helper_courier_subject ON courier_records(subject_id);
CREATE INDEX helper_delivery_history ON deliveries (created_at DESC, id);
CREATE INDEX helper_orders_customer ON orders (customer_id, ordered_on DESC);
CREATE FUNCTION enqueue_customer_protection() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.erased_at IS NULL AND
     (OLD.name,OLD.city,OLD.email,OLD.address) IS DISTINCT FROM (NEW.name,NEW.city,NEW.email,NEW.address) THEN
    NEW.protection_revision := OLD.protection_revision + 1;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER customer_protection_write BEFORE UPDATE ON customers
  FOR EACH ROW EXECUTE FUNCTION enqueue_customer_protection();

-- The only object DataGhor queries. It never exposes orders or session data.
CREATE VIEW scan_customer_profiles WITH (security_barrier=true) AS
  SELECT id AS customer_id, protection_revision, name AS full_name, city, email, address,
         (9000000000::bigint + id)::text AS national_id
  FROM customers WHERE erased_at IS NULL;

CREATE TABLE installation (fingerprint text PRIMARY KEY);
