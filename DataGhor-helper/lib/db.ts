import { Pool } from "pg";

import { DEMO_CUSTOMER_COUNT } from "./fixtures";

export const sourceKind = process.env.PADMA_SOURCE_KIND || "";
function sourcePool() {
  if (!sourceKind) return new Pool({ connectionString: process.env.DATABASE_URL, max: 8 });
  const host = process.env.PADMA_SOURCE_HOST || "";
  const user = process.env.PADMA_SOURCE_USER || "";
  const password = process.env.PADMA_SOURCE_PASSWORD;
  const hosted = sourceKind === "prisma";
  // Use the direct host. The pooled one can lose the search_path set below.
  const valid = hosted ? host === "db.prisma.io" && /^[A-Za-z0-9_.-]+$/.test(user) :
    sourceKind === "rehearsal" && host === "db" && user === "padma_app";
  if (!valid || !password) throw new Error("Padma source is not configured. No fallback database was used.");
  return new Pool({
    host, port:5432, user, password, database:hosted ? "postgres" : "helper",
    ssl: hosted ? { rejectUnauthorized: true } : false,
    max: 6, connectionTimeoutMillis: 8000, query_timeout: 10000,
    onConnect: async client => { await client.query("SET search_path TO padma_source, pg_catalog"); },
  });
}
const pool = sourcePool();
let setup: Promise<void> | undefined;

function initialize() {
  setup ??= pool.connect().then(async (client) => {
    try {
      await client.query("BEGIN");
      await client.query("SELECT pg_advisory_xact_lock(4713001)");
      await client.query(`
        CREATE TABLE IF NOT EXISTS customers (
          id integer PRIMARY KEY,
          name text NOT NULL, city text NOT NULL, email text NOT NULL UNIQUE,
          subject_id uuid UNIQUE, upstream_session text, session_at timestamptz,
          record_id uuid UNIQUE, sync_stage text NOT NULL DEFAULT 'unlinked',
          record_version integer, token_hint text, sync_status text
        );
        ALTER TABLE customers ADD COLUMN IF NOT EXISTS address text;
        ALTER TABLE customers ADD COLUMN IF NOT EXISTS disputed boolean NOT NULL DEFAULT false;
        ALTER TABLE customers ADD COLUMN IF NOT EXISTS erased_at timestamptz;
        ALTER TABLE customers ADD COLUMN IF NOT EXISTS source_linked_at timestamptz;
        ALTER TABLE customers ADD COLUMN IF NOT EXISTS sync_run uuid;
        ALTER TABLE customers ADD COLUMN IF NOT EXISTS sync_checked_at timestamptz;
        CREATE TABLE IF NOT EXISTS padma_connection (
          singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
          sealed_keys text NOT NULL, customer_id integer NOT NULL REFERENCES customers(id)
        );
        CREATE TABLE IF NOT EXISTS helper_worker_health (
          id boolean PRIMARY KEY DEFAULT true CHECK (id), checked_at timestamptz NOT NULL
        );
        CREATE TABLE IF NOT EXISTS source_applied (
          job_id uuid PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS courier_records (
          disclosure_id uuid PRIMARY KEY, subject_id uuid NOT NULL,
          name text, address text, updated_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS helper_courier_subject ON courier_records(subject_id);
        CREATE TABLE IF NOT EXISTS courier_applied (
          action_id uuid PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS orders (
          id integer PRIMARY KEY, customer_id integer NOT NULL REFERENCES customers(id),
          amount integer NOT NULL, ordered_on date NOT NULL
        );
        CREATE TABLE IF NOT EXISTS deliveries (
          id uuid PRIMARY KEY, customer_id integer NOT NULL REFERENCES customers(id),
          created_at timestamptz NOT NULL DEFAULT now(), state text NOT NULL DEFAULT 'pending',
          reason text, disclosure_id uuid UNIQUE, confirmed_at timestamptz, retries integer NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS promotional_inbox (
          disclosure_id uuid PRIMARY KEY, customer_id integer NOT NULL REFERENCES customers(id),
          received_at timestamptz NOT NULL DEFAULT now(), message text NOT NULL
        );
        ALTER TABLE customers ADD COLUMN IF NOT EXISTS protection_revision integer NOT NULL DEFAULT 0;
        ALTER TABLE customers ADD COLUMN IF NOT EXISTS protection_synced integer NOT NULL DEFAULT 0;
        CREATE OR REPLACE FUNCTION enqueue_customer_protection() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.erased_at IS NULL AND
             (OLD.name,OLD.city,OLD.email,OLD.address) IS DISTINCT FROM (NEW.name,NEW.city,NEW.email,NEW.address) THEN
            NEW.protection_revision := OLD.protection_revision + 1;
          END IF;
          RETURN NEW;
        END $$;
        CREATE OR REPLACE TRIGGER customer_protection_write BEFORE UPDATE ON customers
        FOR EACH ROW EXECUTE FUNCTION enqueue_customer_protection();
        CREATE INDEX IF NOT EXISTS helper_delivery_history ON deliveries (created_at DESC, id);
        CREATE INDEX IF NOT EXISTS helper_orders_customer ON orders (customer_id, ordered_on DESC);
      `);
      await client.query(`
        INSERT INTO customers (id, name, city, email)
        SELECT n,
          (ARRAY['Afsana','Samiul','Nabila','Farhan','Tanjina','Imran','Ishrat','Nafis','Samira','Mahir','Nusrat','Sajid'])[1+(n-1)%12]
            || ' ' ||
          (ARRAY['Rahman','Sultana','Ahmed','Khan','Karim','Hossain','Hasan','Chowdhury','Islam','Sarker','Mahmud','Begum','Zaman'])[1+((n-1)/12)%13],
          (ARRAY['Dhaka','Chattogram','Rajshahi','Sylhet','Khulna','Barishal','Rangpur','Mymensingh'])[1+((n-1)/5)%8],
          'customer-' || lpad(n::text,4,'0') || '@padma.example'
        FROM generate_series(1,${DEMO_CUSTOMER_COUNT}) AS n ON CONFLICT (id) DO NOTHING;
        UPDATE customers SET address='Demo block ' || id || ', ' || city
        WHERE address IS NULL AND subject_id IS NULL AND erased_at IS NULL;
        DELETE FROM orders USING customers WHERE customer_id=customers.id AND customers.erased_at IS NOT NULL;
        INSERT INTO orders (id, customer_id, amount, ordered_on)
        SELECT n*10+order_no, n, 650+((n*125+order_no*415)%9250),
           DATE '2026-11-01'+((n+order_no)%38)
        FROM (SELECT id AS n FROM customers WHERE erased_at IS NULL) AS active
        CROSS JOIN LATERAL generate_series(1,1+n%4) AS order_no
        ON CONFLICT (id) DO NOTHING;
      `);
      if (process.env.HELPER_SCANNER_PASSWORD) {
        await client.query(`
          CREATE OR REPLACE VIEW scan_customer_profiles AS
            SELECT id AS customer_id, name AS full_name, city, email, address,
              token_hint AS national_id_token, token_hint AS national_id FROM customers WHERE erased_at IS NULL
        `);
        const role = (await client.query<{ sql: string }>(
          "SELECT format((CASE WHEN EXISTS(SELECT FROM pg_roles WHERE rolname='helper_scanner') " +
          "THEN 'ALTER ROLE helper_scanner LOGIN PASSWORD %L' ELSE 'CREATE ROLE helper_scanner LOGIN PASSWORD %L' END), $1::text) AS sql",
          [process.env.HELPER_SCANNER_PASSWORD],
        )).rows[0].sql;
        await client.query(role);
        await client.query("GRANT USAGE ON SCHEMA public TO helper_scanner");
        await client.query("GRANT SELECT ON scan_customer_profiles TO helper_scanner");
      }
      await client.query("COMMIT");
    } catch (error) {
      await client.query("ROLLBACK");
      throw error;
    } finally {
      client.release();
    }
  }).catch((error) => {
    setup = undefined;
    throw error;
  });
  return setup;
}

export async function database() {
  // The private schema is provisioned once, outside the app. Never re-seed an imported store.
  if (!sourceKind) await initialize();
  return pool;
}

export type Customer = {
  id: number; name: string; city: string; email: string; address: string | null; disputed: boolean;
  subject_id: string | null; record_id: string | null;
  sync_stage: string; record_version: number | null; token_hint: string | null; sync_status: string | null;
};
export type Delivery = {
  id: string; customer_id: number; created_at: string; state: string; reason: string | null;
  disclosure_id: string | null; confirmed_at: string | null; retries: number; name?: string;
};

export async function customerById(id: number) {
  const db = await database();
  return (await db.query<Customer>(
    "SELECT id,name,city,email,address,disputed,subject_id,record_id,sync_stage,record_version,token_hint,sync_status FROM customers WHERE id=$1 AND erased_at IS NULL",
    [id],
  )).rows[0];
}

export async function directory(search: string, page: number, linkedOnly = false) {
  const db = await database();
  const term = "%" + search.replace(/[\\%_]/g, "\\$&") + "%";
  const filter = (linkedOnly ? "subject_id IS NOT NULL AND " : "") + "erased_at IS NULL AND (name ILIKE $1 OR city ILIKE $1 OR email ILIKE $1 OR ('PM-' || lpad(id::text,4,'0')) ILIKE $1)";
  const total = (await db.query<{ count: number }>("SELECT COUNT(*)::int FROM customers WHERE " + filter, [term])).rows[0].count;
  const pageSize = 12;
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const current = Math.min(page, pages);
  const [customers, stats] = await Promise.all([
    db.query<Customer & { orders: number }>(
      "SELECT id,name,city,email,subject_id,sync_status, " +
      "(SELECT COUNT(*)::int FROM orders WHERE customer_id=customers.id) AS orders " +
      "FROM customers WHERE " + filter + " ORDER BY id LIMIT $2 OFFSET $3",
      [term, pageSize, (current - 1) * pageSize],
    ),
    db.query<{ customers: number; linked: number; deliveries: number }>(`
      SELECT COUNT(*)::int AS customers,COUNT(subject_id)::int AS linked,
        (SELECT COUNT(*)::int FROM deliveries WHERE confirmed_at IS NOT NULL) AS deliveries
      FROM customers WHERE erased_at IS NULL
    `),
  ]);
  return { customers: customers.rows, stats: stats.rows[0], page: current, pages, total, pageSize };
}

export async function ordersFor(id: number) {
  const db = await database();
  return (await db.query<{ id: number; amount: number; ordered_on: string }>(
    "SELECT id,amount,ordered_on::text FROM orders WHERE customer_id=$1 ORDER BY ordered_on DESC", [id],
  )).rows;
}

export async function deliveriesFor(id?: number) {
  const db = await database();
  return (await db.query<Delivery>(
    `SELECT d.*,c.name FROM deliveries d JOIN customers c ON c.id=d.customer_id
      WHERE ($1::int IS NULL OR d.customer_id=$1)
      ORDER BY created_at DESC,id DESC LIMIT 50`,
    [id ?? null],
  )).rows;
}
