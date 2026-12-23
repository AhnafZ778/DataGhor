import { createHash } from "node:crypto";

import { customerById, database, sourceKind, type Customer, type Delivery } from "./db";
import { syncSelection } from "./selection";
import { digest, openSession, sealSession } from "./security";

const origin = process.env.DATAGHOR_API_ORIGIN || "http://api:8000";
const tenant = process.env.DATAGHOR_TENANT_ID;
const partner = process.env.DATAGHOR_PARTNER_ID;
const sessionCookie = (process.env.DATAGHOR_SESSION_NAMESPACE || "dataghor") + "_session=";
const source = process.env.DATAGHOR_SOURCE || "padma-market";
const sourcePath = "/integration/sources/" + source;
// Hosted discovery reads the view metadata and active IDs over separate TLS connections.
const hostedSource = sourceKind === "prisma";
export const dashboard = process.env.DATAGHOR_DASHBOARD_ORIGIN || "http://localhost:13000";
export const entitlement = process.env.HELPER_ENTITLEMENT_LABEL || "Sandbox account";

export class IntegrationError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export const manual = !!process.env.DATAGHOR_PAIRING_SECRET;
const configured = {
  company: process.env.DATAGHOR_COMPANY_KEY, courier: process.env.DATAGHOR_COURIER_KEY,
  sms: process.env.DATAGHOR_SMS_KEY, staff: process.env.DATAGHOR_EXPORT_KEY,
};

type Credentials = Record<keyof typeof configured, string>;
type Installation = { sealed_keys: string; customer_id: number };

async function installation() {
  const db = await database();
  const row = (await db.query<Installation>("SELECT * FROM padma_connection WHERE singleton")).rows[0];
  if (!row) return null;
  // Zero is reserved for the server installation and cannot be a customer identity.
  return { ...row, keys: JSON.parse(openSession(0, row.sealed_keys)) as Credentials };
}

export async function connectStore(key: string, id: number) {
  if (!manual) throw new IntegrationError(404, "Presentation mode is off.");
  const customer = await customerById(id);
  if (!customer) throw new IntegrationError(404, "Select an active demo customer.");
  if (!/^dg_connect_[A-Za-z0-9_-]{43}$/.test(key)) {
    throw new IntegrationError(422, "Paste a one-time connection key from DataGhor Overview.");
  }
  const result = await fetch(origin + "/api/v1/integration/padma/exchange", {
    method: "POST", cache: "no-store", redirect: "error", signal: AbortSignal.timeout(hostedSource ? 60000 : 15000),
    headers: { "Content-Type":"application/json", "X-Padma-Installation": process.env.DATAGHOR_PAIRING_SECRET! },
    body: JSON.stringify({ key, reference: "PM-" + String(id).padStart(4, "0") }),
  }).catch(() => { throw new IntegrationError(503, "Connection interrupted. Check DataGhor Overview before trying again."); });
  const body = await result.json().catch(() => ({}));
  if (!result.ok || !body.credentials) throw new IntegrationError(result.ok ? 502 : result.status,
    typeof body.detail === "string" ? body.detail : "Check the latest connection status in DataGhor.");
  const db = await database();
  await db.query(`INSERT INTO padma_connection (sealed_keys, customer_id) VALUES ($1, $2)
    ON CONFLICT (singleton) DO UPDATE SET sealed_keys=excluded.sealed_keys,customer_id=excluded.customer_id`, [sealSession(0, JSON.stringify(body.credentials)), id]);
  return { findings: body.findings };
}

export async function disconnectStore(connectionId: unknown, cookies: string) {
  const session = cookies.split(";").map(item => item.trim()).find(item => item.startsWith(sessionCookie));
  if (!session) throw new IntegrationError(401, "Sign in to DataGhor as company admin in this browser, then try again.");
  // Bind the admin's action to the installation shown when they clicked.
  const { store_generation: generation } = await staffState();
  const row = await installation();
  if (!generation || !row || connectionId !== digest("connection", row.sealed_keys)) {
    throw new IntegrationError(409, "The connection changed. Refresh before disconnecting.");
  }
  await upstream("/integration/padma/" + generation, { method: "DELETE", cookie: session });
  const db = await database();
  await db.query("DELETE FROM padma_connection WHERE singleton AND sealed_keys=$1", [row.sealed_keys]);
  return { state: "disconnected" };
}

export async function pairingStatus() {
  const row = await installation();
  if (!row) return { state:"disconnected" };
  const connectionId = digest("connection", row.sealed_keys);
  try {
    const focus = await read<{run:string|null;reference:string|null;scope:string;paused:boolean}>(
      "/integration/padma/sync/focus",{company:true});
    if (!focus.run || !focus.reference) return {state:"connected",connectionId,scope:focus.scope,paused:focus.paused};
    const id = Number(focus.reference.slice(3));
    const customer = await customerById(id);
    const db = await database();
    const linked = await db.query("SELECT 1 FROM customers WHERE id=$1 AND sync_run=$2",[id,focus.run]);
    const record = customer && linked.rowCount ? await syncState(customer) : null;
    return { state:"connected", connectionId, id, scope:focus.scope, paused:focus.paused, erased:!customer, record };
  } catch (error) {
    if (error instanceof IntegrationError && error.status === 423) return {state:"frozen"};
    return { state:error instanceof IntegrationError && [401,403].includes(error.status) ? "revoked" : "unavailable" };
  }
}

type Options = { method?: string; data?: object | FormData; cookie?: string; company?: boolean; staff?: boolean; courier?: boolean; sms?: boolean };

async function upstream(path: string, options: Options = {}) {
  const headers = new Headers();
  if (manual && path.startsWith("/integration/padma/sync/preview/")) {
    headers.set("X-Padma-Installation",process.env.DATAGHOR_PAIRING_SECRET!);
  }
  if (options.cookie) headers.set("Cookie", options.cookie);
  const mode = options.sms ? "sms" : options.courier ? "courier" : options.staff ? "staff" : options.company ? "company" : null;
  if (mode) {
    const key = manual ? (await installation())?.keys[mode] : configured[mode];
    if (!key) throw new IntegrationError(403, "Connect Padma Market from the Customers page first.");
    headers.set("Authorization", "Bearer " + key);
  } else if (manual && path !== "/health") {
    // Customer and partner sessions may outlive the application. Check the installation too.
    await middlewareReadiness();
  }
  const form = options.data instanceof FormData;
  if (options.data && !form) headers.set("Content-Type", "application/json");
  const readsSource = hostedSource && (path === "/integration/padma/sync/work" || path === "/integration/padma/sync/batch");
  let response: Response;
  try {
    response = await fetch(origin + "/api/v1" + path, {
      method: options.method ?? "GET", headers,
      body: form ? options.data as FormData : options.data ? JSON.stringify(options.data) : undefined,
      signal: AbortSignal.timeout(readsSource ? 30000 : 7500), cache: "no-store", redirect: "error",
    });
  } catch {
    throw new IntegrationError(503, "DataGhor is temporarily unreachable.");
  }
  if (!response.ok) {
    const error = await response.clone().json().catch(() => ({}));
    // The gateway can reject a scoped request before it creates a partner copy.
    // Keep an authenticated, matching policy decision distinct from a transport failure.
    if ((options.courier || options.sms || options.staff) && [403, 404, 409].includes(response.status)
      && options.data && "request_id" in options.data && typeof options.data.request_id === "string"
      && error?.request_id === options.data.request_id && error.allowed === false && error.released === "no"
      && error.policy && !error.disclosure_id) return response;
    throw new IntegrationError(response.status,
      typeof error.detail === "string" ? error.detail : "DataGhor could not complete this request.");
  }
  return response;
}

async function read<T>(path: string, options: Options = {}): Promise<T> {
  return (await upstream(path, options)).json();
}

type Actor = { role: string; subject_id: string; company_id: string; partner_id: string };

function upstreamCookie(response: Response) {
  const entry = response.headers.getSetCookie().find((part) => part.startsWith(sessionCookie));
  if (!entry) throw new IntegrationError(502, "DataGhor did not return a scoped session.");
  return entry.split(";", 1)[0];
}

async function assertDemo() {
  if (!(await read<{demo: boolean}>("/session/mode")).demo) {
    throw new IntegrationError(403, "The synthetic customer link requires a local DataGhor demo instance.");
  }
}

export async function linkCustomer(id: number) {
  if (manual) {
    const customer = await customerById(id);
    if (!customer?.subject_id) throw new IntegrationError(409, "Select this customer in DataGhor and start synchronization first.");
    const verified = await upstream("/integration/padma/sync/preview/"+id, {company:true,method:"POST"});
    const actor = await verified.json();
    if (actor.subject_id !== customer.subject_id) throw new IntegrationError(409,"The store reference changed. Refresh this customer.");
    return {subject:customer.subject_id,cookie:upstreamCookie(verified)};
  }
  const db = await database();
  const cx = await db.connect();
  try {
    await cx.query("BEGIN");
    const customer = (await cx.query<Customer & { upstream_session: string | null; session_at: Date | null; erased_at: Date | null; source_linked_at: Date | null }>(
      "SELECT * FROM customers WHERE id=$1 FOR UPDATE", [id],
    )).rows[0];
    if (!customer || customer.erased_at) throw new IntegrationError(404, "Customer could not be found.");
    const cookie = customer.upstream_session && customer.session_at &&
      Date.now() - customer.session_at.getTime() < 40 * 60 * 1000 ? openSession(id, customer.upstream_session) : null;
    if (customer.subject_id && cookie?.startsWith(sessionCookie)) {
      if (!customer.source_linked_at) {
        await registerSource(id, customer.subject_id, customer.address);
        await cx.query("UPDATE customers SET source_linked_at=now() WHERE id=$1", [id]);
      }
      await cx.query("COMMIT");
      return { subject: customer.subject_id, cookie };
    }
    await assertDemo();
    const email = "helper-" + digest("customer-alias", "scope").slice(0, 12).toLowerCase() + "-" + id + "@example.test";
    const username = email.split("@")[0];
    const password = digest("customer-password", String(id));
    if (!customer.subject_id) {
      try {
        await upstream("/session/register", {
          method: "POST", data: {
            kind: "customer", name: customer.name, username, email, password,
            phone: "+8801700" + String(id).padStart(6, "0"), nid: String(9000000000 + id),
          },
        });
      } catch (error) {
        if (!(error instanceof IntegrationError) || error.status !== 409) throw error;
      }
    }
    const challenge = await read<{ challenge: string; delivery: string; demo_code?: string }>("/session/login", {
      method: "POST", data: { username, password },
    });
    if (challenge.delivery !== "demo" || !challenge.demo_code) throw new IntegrationError(502, "A local demo verification code was expected.");
    const verification = await upstream("/session/verify", {
      method: "POST", data: { challenge: challenge.challenge, code: challenge.demo_code },
    });
    const actor: Actor = await verification.json();
    if (actor.role !== "customer" || !tenant || actor.company_id !== tenant ||
        !actor.subject_id || (customer.subject_id && actor.subject_id !== customer.subject_id)) {
      throw new IntegrationError(409, "The customer identity in DataGhor is no longer linked to this storefront record.");
    }
    const nextCookie = upstreamCookie(verification);
    if (!customer.source_linked_at) await registerSource(id, actor.subject_id, customer.address);
    await cx.query(
      "UPDATE customers SET subject_id=$2,upstream_session=$3,session_at=now(), source_linked_at=now(), " +
      "sync_stage=CASE WHEN sync_stage='unlinked' THEN 'linked' ELSE sync_stage END WHERE id=$1",
      [id, actor.subject_id, sealSession(id, nextCookie)],
    );
    await cx.query("COMMIT");
    return { subject: actor.subject_id, cookie: nextCookie };
  } catch (error) {
    await cx.query("ROLLBACK");
    throw error;
  } finally {
    cx.release();
  }
}

async function registerSource(id: number, subject: string, initialAddress: string | null) {
  await upstream(sourcePath + "/customers/" + subject, {
    company: true, method: "PUT", data: { reference: "PM-" + String(id).padStart(4, "0"), initial_address: initialAddress },
  });
}

export type Permission = { purpose: string; granted: boolean; notice_version: string; notice?: Record<"en" | "bn", string>; updated_at: string | null };

export function deliveryNotice() {
  return read<{ version: string; text: Record<"en" | "bn", string> }>("/catalog-consent/notices/home_delivery");
}

export async function permissions(id: number) {
  const { cookie } = await linkCustomer(id);
  return read<Permission[]>("/catalog-consent/permissions", { cookie });
}

export async function consent(id: number, purpose: string, granted: boolean, language?: "en" | "bn", noticeVersion?: string) {
  const { cookie } = await linkCustomer(id);
  await read("/catalog-consent/permissions/" + purpose, { method: "PUT", cookie, data: { granted, language, notice_version: noticeVersion } });
  return permissions(id);
}

export type RecordStatus = { id: string; subject_id: string; version: number; status: string; field_names: string[] };

export async function syncState(customer: Customer) {
  if (!customer.record_id) return null;
  const record = await read<RecordStatus>("/storage-retention/records/" + customer.record_id, { company: true });
  if (record.subject_id !== customer.subject_id) throw new IntegrationError(409, "The backup record belongs to a different subject.");
  const db = await database();
  await db.query(`
    UPDATE customers SET record_version=$2,sync_status=$3
    WHERE id=$1 AND record_id=$5 AND (record_version IS NULL OR record_version <= $2)
      AND (sync_stage <> 'protected' OR $4)
  `, [customer.id, record.version, record.status, record.field_names.includes("national_id"), record.id]);
  return record;
}

export async function protect(customer: Customer) {
  if (manual) {
    const record = await syncState(customer);
    if (!record) throw new IntegrationError(409,"No linked record yet. Check the selection in DataGhor. If this customer is selected, wait for sync to finish.");
    return record;
  }
  const { subject } = await linkCustomer(customer.id);
  const db = await database();
  const current = (await db.query<Customer & { protection_revision: number }>(
    "SELECT * FROM customers WHERE id=$1 AND erased_at IS NULL", [customer.id],
  )).rows[0];
  if (!current) throw new IntegrationError(404, "Customer could not be found.");
  const record = await read<RecordStatus>(sourcePath + "/customers/" + subject + "/protected-record", {
    company: true, method: "PUT", data: {
      label: "Padma Market / PM-" + String(customer.id).padStart(4, "0"),
      table: "public.scan_customer_profiles",
      legacy_record_id: current.record_id,
      write_revision: current.protection_revision,
      values: {
        address: current.address, national_id: String(9000000000 + customer.id),
        full_name: current.name, city: current.city, email: current.email,
      },
    },
  });
  await db.query(`UPDATE customers SET record_id=$2,record_version=$3,sync_status=$4,sync_stage='policy_protected',
    protection_synced=GREATEST(protection_synced,$5) WHERE id=$1 AND erased_at IS NULL AND (record_version IS NULL OR record_version <= $3)`,
  [customer.id, record.id, record.version, record.status, current.protection_revision]);
  return record;
}

type CourierShare = {
  id: string; customer_reference: string; shared_fields?: { name?: string; address?: string };
};
type CourierNotice = {
  action_id: string; action_type: string; customer_reference: string;
  acknowledged_at: string | null; field: string | null; corrected_value: string | null;
};

async function courierSession() {
  await assertDemo();
  const response = await upstream("/session/demo/partner_vendor", { method: "POST" });
  const actor: Actor = await response.json();
  if (actor.company_id !== tenant || actor.partner_id !== partner) {
    throw new IntegrationError(403, "The courier session does not match the configured source.");
  }
  return upstreamCookie(response);
}

async function confirmInInbox(disclosure: string, subject: string) {
  const cookie = await courierSession();
  const db = await database();
  const connection = await db.connect();
  try {
    await connection.query("BEGIN");
    const live = await connection.query(
      "SELECT 1 FROM customers WHERE subject_id=$1 AND erased_at IS NULL FOR UPDATE", [subject],
    );
    if (!live.rowCount) return false;
    // Serialize the inbox read and copy creation with correction and erasure acknowledgments.
    const inbox = await read<CourierShare[]>("/partner-corrections/disclosures?disclosure_id=" + disclosure, { cookie });
    const found = inbox.find((item) => item.id === disclosure && item.customer_reference === subject);
    if (!found) return false;
    await connection.query(
      `INSERT INTO courier_records (disclosure_id,subject_id,name,address)
        VALUES ($1,$2,$3,$4) ON CONFLICT (disclosure_id) DO NOTHING`,
      [found.id, subject, found.shared_fields?.name ?? null, found.shared_fields?.address ?? null],
    );
    await connection.query("COMMIT");
    return true;
  } finally {
    try { await connection.query("ROLLBACK"); } finally { connection.release(); }
  }
}

export async function send(customerId: number, requestId: string) {
  if (!partner) throw new IntegrationError(503, "A DataGhor courier partner must be configured.");
  const { subject } = await linkCustomer(customerId);
  const db = await database();
  const attempt = (await db.query<Delivery>(`
    WITH live AS (SELECT id FROM customers WHERE id=$2 AND erased_at IS NULL FOR UPDATE)
    INSERT INTO deliveries (id,customer_id) SELECT $1,id FROM live
    ON CONFLICT (id) DO UPDATE SET retries=deliveries.retries+1
      WHERE deliveries.customer_id=EXCLUDED.customer_id RETURNING *
  `, [requestId, customerId])).rows[0];
  if (!attempt) throw new IntegrationError(409, "The request ID belongs to another customer.");
  try {
    const result = await read<{ allowed: boolean; reason: string | null; disclosure_id: string | null }>(
      "/partner-corrections/partners/" + partner + "/disclosures",
      { courier: true, method: "POST", data: { request_id: requestId, subject_id: subject, purpose: "home_delivery" } },
    );
    const confirmed = result.disclosure_id ? await confirmInInbox(result.disclosure_id, subject).catch(() => false) : false;
    return (await db.query<Delivery>(`
      UPDATE deliveries SET state=$2,reason=$3,disclosure_id=$4,
        confirmed_at=COALESCE(confirmed_at,CASE WHEN $5 THEN now() END)
        WHERE id=$1 RETURNING *
    `, [requestId, result.allowed ? "allowed" : "denied", result.reason, result.disclosure_id ?? null, confirmed])).rows[0];
  } catch (error) {
    await db.query("UPDATE deliveries SET state='pending',reason='upstream_unconfirmed' WHERE id=$1 AND state='pending'", [requestId]);
    throw error;
  }
}

export async function promotionalInbox(customerId: number) {
  const db = await database();
  return (await db.query<{ disclosure_id: string; received_at: string; message: string }>(
    "SELECT disclosure_id,received_at,message FROM promotional_inbox WHERE customer_id=$1 ORDER BY received_at DESC LIMIT 20",
    [customerId],
  )).rows;
}

export async function promotionalMessage(customerId: number, requestId: string) {
  if (!partner) throw new IntegrationError(503, "A demo delivery partner is required.");
  const { subject } = await linkCustomer(customerId);
  const result = await read<{ allowed: boolean; reason: string | null; disclosure_id: string | null }>(
    "/partner-corrections/partners/" + partner + "/disclosures",
    { sms: true, method: "POST", data: { request_id: requestId, subject_id: subject, purpose: "promo_sms" } },
  );
  const db = await database();
  if (result.disclosure_id) {
    const cookie = await courierSession();
    const inbox = await read<CourierShare[]>("/partner-corrections/disclosures?disclosure_id=" + result.disclosure_id, { cookie });
    if (inbox.some((message) => message.id === result.disclosure_id && message.customer_reference === subject)) {
      await db.query(`WITH live AS (
        SELECT id FROM customers WHERE id=$2 AND subject_id=$3 AND erased_at IS NULL FOR UPDATE
      ) INSERT INTO promotional_inbox (disclosure_id,customer_id,message)
        SELECT $1,id,'Padma Market demo offer' FROM live ON CONFLICT (disclosure_id) DO NOTHING`,
      [result.disclosure_id, customerId, subject]);
    }
  }
  const inbox = await promotionalInbox(customerId);
  const confirmed = result.disclosure_id ? !!(await db.query(
    "SELECT 1 FROM promotional_inbox WHERE customer_id=$1 AND disclosure_id=$2", [customerId, result.disclosure_id],
  )).rowCount : false;
  return { ...result, inbox, confirmed };
}

export type CustomerNotice = { id: string; correction_id: string; status: string; reason: string | null;
  created_at: string; read_at: string | null };

export async function readCustomerNotice(id: number, notice: string) {
  const { cookie } = await linkCustomer(id);
  await upstream("/partner-corrections/customer-notices/" + notice + "/read", { cookie, method: "PUT" });
  return rights(id);
}

export type Correction = { id: string; field: string; status: string; proposed_value: string; corrected_at: string | null; requested_at: string; refusal_reason?: string };
export type ExportRequest = { id: string; state: string; created_at: string };
export type Erasure = { id: string; status: string; requested_at: string };
export type Dispute = { correction_id: string; status: string };

export async function rights(id: number) {
  const { cookie } = await linkCustomer(id);
  const [corrections, exports, erasures, disputes, notices] = await Promise.all([
    read<Correction[]>("/partner-corrections/corrections", { cookie }),
    read<ExportRequest[]>("/secure-access/exports", { cookie }),
    read<Erasure[]>("/storage-retention/erasures", { cookie }),
    read<Dispute[]>("/catalog-consent/disputes", { cookie }),
    read<CustomerNotice[]>("/partner-corrections/customer-notices", { cookie }),
  ]);
  return { corrections, exports, erasures, disputes, notices };
}

export async function requestRight(id: number, kind: "export" | "erase" | "correction" | "dispute", data?: object | FormData) {
  const { cookie } = await linkCustomer(id);
  if (kind === "dispute") {
    const correctionId = (data as { correction_id: string }).correction_id;
    await upstream("/catalog-consent/disputes/" + correctionId, { cookie, method: "PUT", data: { notify_authority: true } });
  } else {
    const path = { export: "/secure-access/exports", erase: "/storage-retention/erasures", correction: "/partner-corrections/corrections" }[kind];
    await upstream(path, { cookie, method: "POST", data });
  }
  return rights(id);
}

export async function download(id: number, requestId: string, format: "pdf" | "json") {
  const { cookie } = await linkCustomer(id);
  const file = await upstream("/secure-access/exports/" + requestId + "/" + format, { cookie });
  return new Response(file.body, {
    headers: {
      "Content-Type": format === "pdf" ? "application/pdf" : "application/json",
      "Content-Disposition": 'attachment; filename="dataghor-export.' + format + '"',
      "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
    },
  });
}

export type TraceEvent = { system: string; action: string; status: string; at: string; reference: string };
export type DeliveryDecision = {
  request_id: string;
  allowed: boolean;
  reason: "destination_not_approved" | "destination_check_unavailable" | "consent_missing" | "partner_paused" | "partner_blocked" | "field_not_authorized" | "approved" | "storage_unavailable" | null;
  disclosure_id: string | null;
  occurred_at: string;
  purpose: string;
  evidence: {
    method: string; path: string; partner: string; partner_state: string;
    consent: "granted" | "withdrawn" | "missing"; receipt_sequence: number | null;
    notice_version: string | null; fields: string[];
  } | null;
};

export type StaffResult = {
  request_id: string; reason: string; allowed: boolean; count: number; policy: string; fields: string[]; mask_name: boolean;
  bulk_attempt?: number; bulk_limit?: number; staff_key_paused?: boolean; staff_key_revoked?: boolean; email_queued?: boolean;
};

export type StaffState = {
  last_bulk_block?: StaffResult | null;
  store_generation?: string | null;
  staff_access?: "active" | "paused" | "revoked" | null;
};

export function staffState() {
  return read<StaffState>("/integration/walkthrough-staff", {company:true});
}

export type Observation = StaffState & {
  subject: string;
  account: "active" | "frozen" | "erased";
  backup: { version: number; status: string; tokenized: boolean } | null;
  scan: string | null;
  delivery_consent: boolean | null;
  requests: { id: string; kind: "correction" | "export" | "erasure"; status: string; source_collected: boolean }[];
  events: TraceEvent[];
  delivery_decisions: DeliveryDecision[];
  observed_at: string;
};

export function observeCustomer(subject: string, recordId: string | null) {
  const params = new URLSearchParams();
  if (recordId) params.set("record_id", recordId);
  if (partner) params.set("partner_id", partner);
  const query = params.size ? "?" + params.toString() : "";
  return read<Observation>(sourcePath + "/customers/" + subject + "/observation" + query, { company: true });
}

export function middlewareReadiness() {
  return read<{ worker: boolean; source_scan: boolean }>("/integration/walkthrough-readiness", { company: true });
}

export async function isConnected(reportPause = false) {
  try {
    if (manual) return !!(await middlewareReadiness());
    const health = await read<Record<string, string>>("/health");
    return Object.values(health).every((state) => state === "available");
  } catch (error) {
    if (reportPause && error instanceof IntegrationError && error.status === 423) throw error;
    return false;
  }
}


type SourceJob = {
  id: string; action_id: string; subject_id: string; kind: "correction" | "erase" | "dispute" | "export";
  reference: string; field: "name" | "address" | null; value: string | null; disputed: boolean;
};

async function applySource(job: SourceJob) {
  const db = await database();
  if (job.kind === "export") {
    const snapshot = (await db.query<{ reference: string; profile: object; orders: object[] }>(`
      SELECT 'PM-' || lpad(c.id::text,4,'0') AS reference,
        json_build_object('name',c.name,'city',c.city,'email',c.email,'address',c.address) AS profile,
        COALESCE((SELECT json_agg(json_build_object('id',o.id,'amount',o.amount,'ordered_on',o.ordered_on)
          ORDER BY o.ordered_on DESC,o.id) FROM orders o WHERE o.customer_id=c.id),'[]') AS orders
      FROM customers c WHERE c.subject_id=$1 AND c.erased_at IS NULL
    `, [job.subject_id])).rows[0];
    if (!snapshot || job.reference !== snapshot.reference) throw new Error("Storefront subject mapping is missing.");
    const snapshotId = createHash("sha256").update(JSON.stringify(snapshot)).digest("hex");
    const pageCount = Math.max(1, Math.ceil(snapshot.orders.length / 500));
    for (let page = 0; page < pageCount; page++) {
      await upstream(sourcePath + "/jobs/" + job.id + "/export/pages/" + page, {
        company: true, method: "PUT", data: {
          snapshot: snapshotId, page_count: pageCount, profile: page === 0 ? snapshot.profile : undefined,
          orders: snapshot.orders.slice(page * 500, (page + 1) * 500),
        },
      });
    }
    return;
  }
  const cx = await db.connect();
  try {
    await cx.query("BEGIN");
    const existing = await cx.query("SELECT 1 FROM source_applied WHERE job_id=$1", [job.id]);
    if (!existing.rowCount) {
      const match = /^PM-(\d{4})$/.exec(job.reference);
      if (!match) throw new Error("Unknown storefront reference.");
      const id = Number(match[1]);
      const found = (await cx.query<{ erased_at: Date | null }>(
        "SELECT erased_at FROM customers WHERE id=$1 AND subject_id=$2 FOR UPDATE", [id, job.subject_id],
      )).rows[0];
      if (!found) throw new Error("Storefront subject mapping is missing.");
      if (!found.erased_at && job.kind === "erase") {
        await cx.query("DELETE FROM orders WHERE customer_id=$1", [id]);
        await cx.query("DELETE FROM deliveries WHERE customer_id=$1", [id]);
        await cx.query("DELETE FROM promotional_inbox WHERE customer_id=$1", [id]);
        await cx.query(`UPDATE customers SET name='Erased customer',city='',email='erased-' || id || '@example.test',
          address=NULL,upstream_session=NULL,session_at=NULL,record_id=NULL,record_version=NULL,token_hint=NULL,
          sync_status=NULL,sync_stage='erased',disputed=false,erased_at=now() WHERE id=$1`, [id]);
      } else if (!found.erased_at && job.kind === "correction" && job.value) {
        if (job.field === "name") await cx.query("UPDATE customers SET name=$2,disputed=$3 WHERE id=$1", [id, job.value, job.disputed]);
        else if (job.field === "address") await cx.query("UPDATE customers SET address=$2,disputed=$3 WHERE id=$1", [id, job.value, job.disputed]);
        else throw new Error("Unknown corrected field.");
      } else if (!found.erased_at && job.kind === "dispute") {
        await cx.query("UPDATE customers SET disputed=$2 WHERE id=$1", [id, job.disputed]);
      }
      await cx.query("INSERT INTO source_applied(job_id) VALUES($1)", [job.id]);
    }
    await cx.query("COMMIT");
  } catch (error) {
    await cx.query("ROLLBACK");
    throw error;
  } finally { cx.release(); }
  await upstream(sourcePath + "/jobs/" + job.id + "/acknowledgment", { company: true, method: "PUT" });
}

async function applyCourier(notice: CourierNotice, cookie: string) {
  const db = await database();
  const cx = await db.connect();
  try {
    await cx.query("BEGIN");
    const known = await cx.query("SELECT 1 FROM customers WHERE subject_id=$1 FOR UPDATE", [notice.customer_reference]);
    if (!known.rowCount) { await cx.query("ROLLBACK"); return; }
    const applied = await cx.query("INSERT INTO courier_applied(action_id) VALUES($1) ON CONFLICT DO NOTHING RETURNING action_id",
      [notice.action_id]);
    if (applied.rowCount) {
      if (notice.action_type === "deletion") {
        await cx.query("DELETE FROM courier_records WHERE subject_id=$1", [notice.customer_reference]);
      } else if (notice.action_type === "correction" && !notice.corrected_value) {
        await cx.query("DELETE FROM courier_records WHERE subject_id=$1", [notice.customer_reference]);
      } else if (notice.action_type === "correction" && notice.corrected_value) {
        if (notice.field === "name") await cx.query(
          "UPDATE courier_records SET name=$2,updated_at=now() WHERE subject_id=$1 AND name IS NOT NULL",
          [notice.customer_reference, notice.corrected_value],
        );
        else if (notice.field === "address") await cx.query(
          "UPDATE courier_records SET address=$2,updated_at=now() WHERE subject_id=$1",
          [notice.customer_reference, notice.corrected_value],
        );
        else throw new Error("Unknown partner notice field.");
      }
    }
    await cx.query("COMMIT");
  } catch (error) {
    await cx.query("ROLLBACK");
    throw error;
  } finally { cx.release(); }
  await upstream("/partner-corrections/notices/" + notice.action_id + "/acknowledge", { cookie, method: "PUT" });
}

let sourceCursor: string | null = null;
let protectionCursor = 0;

export async function reconcile() {
  if (manual && !(await isConnected())) return;
  const db = await database();
  const lock = await db.connect();
  try {
    if (!(await lock.query<{ acquired: boolean }>("SELECT pg_try_advisory_lock(4713002) AS acquired")).rows[0].acquired) return;
    if (manual) {
      // Enrollment failures must not prevent correction, erasure or existing delivery jobs.
      await syncSelection(<T>(route:string,data:object)=>read<T>("/integration/padma/sync"+route,{
        company:true,method:"POST",data,
      })).catch(()=>console.warn("Store synchronization will retry."));
    } else {
      const saved = await db.query<{ id: number; subject_id: string; address: string | null }>(
        "SELECT id,subject_id,address FROM customers WHERE subject_id IS NOT NULL AND source_linked_at IS NULL AND erased_at IS NULL ORDER BY id LIMIT 30",
      );
      for (const customer of saved.rows) {
        await registerSource(customer.id, customer.subject_id, customer.address).then(() => db.query(
          "UPDATE customers SET source_linked_at=now() WHERE id=$1", [customer.id],
        )).catch(() => {});
      }
      const changed = await db.query<Customer>(
        `SELECT * FROM customers WHERE erased_at IS NULL AND record_id IS NOT NULL
          AND (sync_stage='protected' OR (sync_stage='policy_protected' AND protection_synced < protection_revision)) AND id > $1 ORDER BY id LIMIT 20`, [protectionCursor],
      );
      protectionCursor = changed.rows.at(-1)?.id ?? 0;
      for (const row of changed.rows) {
        try {
          await protect(row);
        } catch {
          // A source change remains pending until the middleware confirms it.
        }
      }
    }
    const after = sourceCursor ? "?after=" + sourceCursor : "";
    const jobs = await read<SourceJob[]>(sourcePath + "/jobs" + after, { company: true }).catch((error: unknown) => {
      if (sourceCursor && error instanceof IntegrationError && error.status === 404) {
        sourceCursor = null;
        return [];
      }
      throw error;
    });
    sourceCursor = jobs.at(-1)?.id ?? null;
    for (const job of jobs) await applySource(job).catch(() => {});
    const cookie = await courierSession();
    const notices = await read<CourierNotice[]>("/partner-corrections/notices?pending=true&source=" + encodeURIComponent(source), { cookie });
    const failedRecipients = new Set<string>();
    for (const notice of notices) {
      if (notice.acknowledged_at || failedRecipients.has(notice.customer_reference)) continue;
      await applyCourier(notice, cookie).catch(() => { failedRecipients.add(notice.customer_reference); });
    }
    const records = await db.query<Customer>(
      "SELECT * FROM customers WHERE erased_at IS NULL AND record_id IS NOT NULL ORDER BY (sync_status IS DISTINCT FROM 'synced') DESC, sync_checked_at NULLS FIRST,id LIMIT 20",
    );
    for (const customer of records.rows) {
      await syncState(customer).catch(() => {});
      await db.query("UPDATE customers SET sync_checked_at=now() WHERE id=$1", [customer.id]);
    }
    await db.query(`INSERT INTO helper_worker_health(id, checked_at) VALUES(true, now())
      ON CONFLICT (id) DO UPDATE SET checked_at=excluded.checked_at`);
  } finally {
    try { await lock.query("SELECT pg_advisory_unlock(4713002)"); }
    finally { lock.release(); }
  }
}

export async function staffExport(customer: number, requestId: string, bulk: boolean) {
  await assertDemo();
  if (!partner) throw new IntegrationError(503, "Configure the courier destination.");
  const db = await database();
  const records = await db.query<{ id: number }>(
    "SELECT id FROM customers WHERE erased_at IS NULL AND ($1 OR id = $2) ORDER BY id", [bulk, customer],
  );
  if (!records.rowCount) throw new IntegrationError(409, "No active customers selected.");
  if (!bulk) await linkCustomer(customer);
  return read("/protection/exports", {
    staff: true, method: "POST",
    data: {
      request_id: requestId, source, destination: bulk ? "external" : partner, purpose: "home_delivery",
      fields: bulk ? ["national_id", "phone"] : ["customer_reference", "name", "address"],
      references: records.rows.map(row => "PM-" + String(row.id).padStart(4, "0")),
    },
  });
}
