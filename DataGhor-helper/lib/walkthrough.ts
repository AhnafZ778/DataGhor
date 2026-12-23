import { database, type Delivery } from "./db";
import { dashboard, deliveryNotice, isConnected, manual, middlewareReadiness, observeCustomer, staffState, type Observation, type StaffState, type TraceEvent } from "./dataghor";

function courierEvent(delivery: Delivery): TraceEvent[] {
  return delivery.confirmed_at ? [{
    system: "Demo courier", action: "Courier received fields", status: "Confirmed",
    at: delivery.confirmed_at, reference: delivery.id,
  }] : [];
}

type SourceCustomer = {
  id: number; name: string; city: string; address: string | null;
  subject_id: string | null; erased: boolean; orders: number; courier_copies: number;
};

export type Walkthrough = {
  customer: SourceCustomer;
  dashboard: string;
  notice: Awaited<ReturnType<typeof deliveryNotice>> | null;
  last_delivery: Delivery | null;
  courier_events: TraceEvent[];
  middleware: Observation | null;
  staff_state?: StaffState | null;
  managedSync?: boolean;
  online: boolean;
  error: string | null;
};

export async function freshCustomer(except: number | null = null) {
  const db = await database();
  return (await db.query<{ id: number }>(`
    SELECT id FROM customers WHERE erased_at IS NULL AND id IS DISTINCT FROM $1
    ORDER BY CASE
      WHEN $2::boolean AND record_id IS NOT NULL AND sync_status='synced' THEN 0
      WHEN $2 AND record_id IS NOT NULL THEN 1
      WHEN subject_id IS NULL THEN 2
      ELSE 3 END, id DESC LIMIT 1
  `, [except, manual])).rows[0]?.id ?? null;
}

export async function walkthroughReadiness() {
  const [stores, integration, helperWorker] = await Promise.all([
    isConnected(),
    middlewareReadiness().catch(() => null),
    database().then(async (db) => {
      const result = await db.query<{ ready: boolean }>(`SELECT EXISTS(SELECT 1 FROM helper_worker_health
        WHERE checked_at > now() - interval '30 seconds') AS ready`);
      return process.env.HELPER_SYNC_ENABLED === "true" && result.rows[0].ready;
    }).catch(() => false),
  ]);
  return {
    middleware_stores: stores,
    company_key: integration !== null,
    source_scan: integration?.source_scan ?? false,
    middleware_worker: integration?.worker ?? false,
    storefront_worker: helperWorker,
  };
}

export async function walkthrough(id: number): Promise<Walkthrough | null> {
  const db = await database();
  const profile = (await db.query<SourceCustomer & { record_id: string | null }>(`
    SELECT c.id,c.name,c.city,c.address,c.subject_id,c.record_id,c.erased_at IS NOT NULL AS erased,
      (SELECT count(*)::int FROM orders WHERE customer_id=c.id) AS orders,
      (SELECT count(*)::int FROM courier_records WHERE subject_id=c.subject_id) AS courier_copies
    FROM customers c WHERE c.id=$1
  `, [id])).rows[0];
  if (!profile) return null;
  const { record_id, ...customer } = profile;

  const deliveries = (await db.query<Delivery>(`
    SELECT * FROM deliveries WHERE customer_id=$1 ORDER BY created_at DESC,id DESC LIMIT 12
  `, [id])).rows;
  const notice = await deliveryNotice().catch(() => null);
  const last_delivery = deliveries[0] ?? null;
  const courier_events = deliveries.flatMap(courierEvent);
  if (!customer.subject_id) {
    const staff_state = manual ? await staffState().catch(() => null) : null;
    return { managedSync: manual, customer, dashboard, notice, last_delivery, courier_events, middleware: null, staff_state,
      online: manual ? !!staff_state?.store_generation : await isConnected(), error: null };
  }
  try {
    const middleware = await observeCustomer(customer.subject_id, record_id);
    const allowed = middleware.delivery_decisions?.find((decision) => decision.allowed);
    if (allowed?.disclosure_id && !courier_events.some((event) => event.reference === allowed.request_id)) {
      const confirmed = (await db.query<Delivery>(`
        SELECT * FROM deliveries WHERE customer_id=$1 AND id=$2 AND disclosure_id=$3 AND confirmed_at IS NOT NULL
      `, [id, allowed.request_id, allowed.disclosure_id])).rows[0];
      if (confirmed) courier_events.push(...courierEvent(confirmed));
    }
    return { managedSync: manual, customer, dashboard, notice, last_delivery, courier_events, middleware, online: true, error: null };
  } catch (error) {
    return {
      customer, dashboard, notice, last_delivery, courier_events, middleware: null, online: false,
      error: error instanceof Error ? error.message : "DataGhor did not return a customer trace.",
    };
  }
}
