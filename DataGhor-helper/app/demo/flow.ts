import type { Walkthrough } from "@/lib/walkthrough";
import type { DeliveryDecision, StaffResult } from "@/lib/dataghor";
import type { Picture } from "./illustrations";
import { code, humanStatus } from "../ui";

export const chapters = {
  protect: ["Record protection", "How is a customer record protected?"],
  delivery: ["Courier delivery", "Can the courier see this address?"],
  staff: ["Staff exports", "Can staff export every customer?"],
  correction: ["Address correction", "Who updates a wrong address?"],
  export: ["Personal export", "Can the customer get a copy?"],
  erasure: ["Account erasure", "What happens to each copy?"],
} as const;
export type Chapter = keyof typeof chapters;
export const sequence = Object.keys(chapters) as Chapter[];
export type StaffRequest = { request_id: string; bulk: boolean };
export type { StaffResult };
export type Staff = StaffRequest & { result?: StaffResult };
export type Command = "protect" | "delivery" | "send" | "retry" | "grant" | "withdraw" | "staff" | "bulk" | "masked" | "repeat" |
  "correction" | "export" | "erase" | "review" | "pdf" | "json" | "fresh" | "dispute" | "nextCorrection";
export type Tone = "ready" | "waiting" | "success" | "blocked";
export type Scene = {
  from: string; check: string; target: string; end: Picture; outcome: string;
  tone: Tone; headline: string; detail: string; action: Command; label: string;
};
export const fieldNames: Record<string,string> = {
  customer_reference: "Customer reference", address: "Address", name: "Name", national_id: "National ID", phone: "Phone",
};
export const reasons: Record<string,string> = {
  consent_missing: "The customer has not granted delivery consent.",
  partner_paused: "The courier is paused.",
  partner_blocked: "The courier is blocked.",
  storage_unavailable: "Protected storage is unavailable.",
  field_not_authorized: "A required field is restricted to another purpose.",
  destination_not_approved: "The destination is missing from the approved list.",
  destination_check_unavailable: "The destination list could not be checked.",
};
export function explanation(row: DeliveryDecision) {
  if (row.allowed) return "DataGhor approved the handoff.";
  if (row.reason === "consent_missing" && row.evidence?.consent === "withdrawn") return "The customer withdrew delivery consent.";
  return reasons[row.reason ?? ""] ?? "The current policy blocked this handoff.";
}

export function deliveryState(state: Walkthrough) {
  const { middleware: trace, last_delivery: last } = state;
  const decision = trace?.delivery_decisions.find(row => row.request_id === last?.id);
  const receipt = trace?.events.find(row => row.action === "Delivery consent");
  const granted = trace?.delivery_consent === true;
  const withdrawn = trace?.delivery_consent === false;
  const afterChoice = !!decision && (!receipt || (decision.evidence?.receipt_sequence != null
    ? receipt.reference === "Receipt " + decision.evidence.receipt_sequence
    : Date.parse(receipt.at) <= Date.parse(decision.occurred_at)));
  return { decision, receipt, granted, withdrawn, afterChoice };
}

function deliveryScene(state: Walkthrough): Scene {
  const { decision, receipt, granted, withdrawn, afterChoice } = deliveryState(state);
  const last = state.last_delivery;
  const base = { from: "Name and address", target: "Demo courier", end: "truck" as const };
  const send = { action: "send" as const, label: "Send to courier" };
  const grant = { action: "grant" as const, label: "Grant delivery consent" };
  if (last?.state === "pending" || (last && !decision)) {
    return { ...base, tone: "waiting", check: "Checking decision", outcome: "Receipt unverified",
      headline: "Waiting for a matching decision", detail: "Retry the same request ID to check its outcome without making another disclosure.", action: "retry", label: "Retry same request" };
  }
  if (decision && afterChoice && last) {
    if (!decision.allowed) {
      const denied = decision.reason === "consent_missing";
      return { ...base, tone: "blocked", check: denied ? "Consent missing" : "Release blocked", outcome: "No new copy",
        headline: "Stopped at DataGhor", detail: explanation(decision) + " This request released no fields.",
        ...(!granted ? {action:"staff" as const, label:"Continue to staff exports"} : send) };
    }
    if (!last.confirmed_at) {
      return { ...base, check: "Release allowed", outcome: "Receipt pending", tone: "waiting", headline: "Approved, awaiting the courier",
        detail: "DataGhor allowed this request. Retry the same ID to check for a receipt.", action: "retry", label: "Retry same request" };
    }
    return { ...base, check: "Release allowed", outcome: "Receipt confirmed", tone: "success",
      headline: "The courier received the delivery details", detail: "Withdraw consent, then try a new delivery. The first receipt stays on file.",
      ...(granted ? { action: "withdraw" as const, label: "Withdraw delivery consent" } : grant) };
  }
  if (granted) return { ...base, check: "Consent granted", outcome: "Awaiting request", tone: "waiting",
    headline: "Delivery permission is on", detail: "Send a request. DataGhor will also check the courier, the fields and the purpose.", ...send };
  if (withdrawn) return { ...base, check: "Consent withdrawn", outcome: "Awaiting new request", tone: "waiting",
    headline: "Consent withdrawn", detail: "Send a fresh request to test the change. Withdrawing consent cannot recall a previous delivery.", ...send };
  return { ...base, check: receipt?.reference ?? "Needs consent", outcome: "No request yet", tone: "ready",
    headline: "Ask for delivery permission", detail: "Grant permission to share the customer’s name and address for this delivery purpose until they withdraw it.", ...grant };
}

function staffScene(granted: boolean, staff?: Staff): Scene {
  const result = staff?.result;
  const bulk = staff?.bulk ?? true;
  const base = { from: bulk ? "IDs and phone numbers" : "One delivery", target: bulk ? "External destination" : "Courier inbox", end: bulk ? "external" as const : "truck" as const };
  if (!staff) return { ...base, tone: "ready", check: "Check staff access", outcome: "No request yet",
    headline: "Test a bulk export", detail: "Ask to send everyone’s ID and phone number outside the company. Four blocked requests will pause this staff key.",
    action: "bulk", label: "Request bulk export" };
  if (!result) return { ...base, tone: "waiting", check: "Result unknown", outcome: "No confirmation",
    headline: "This export still needs a decision", detail: "Use the same ID to recover the response.", action: "repeat", label: "Retry export request" };
  if (result.bulk_attempt && result.bulk_limit) {
    const left = result.bulk_limit - result.bulk_attempt;
    if (result.staff_key_paused) return { ...base, tone: "blocked", check: "Staff key paused", outcome: "No records released",
      headline: "Staff key paused · 4 of 4", detail: result.email_queued ?
        "The company admin must use the Reactivate key button in the warning email." :
        "Email is off. Configure administrator email to restore this key.",
      action: "review", label: "Open case in DataGhor" };
    if (result.staff_key_revoked) return { ...base, tone: "blocked", check: "Staff key revoked", outcome: "No records released",
      headline: "Staff key revoked after four blocks", detail: result.email_queued ?
        "DataGhor stopped all four exports. Open the case to check the administrator email." :
        "DataGhor stopped all four exports. Administrator email is off for this connection.",
      action: "review", label: "Open case in DataGhor" };
    return { ...base, tone: "blocked", check: result.reason, outcome: "No records released",
      headline: "Bulk export blocked · " + result.bulk_attempt + " of " + result.bulk_limit,
      detail: (result.reason === "Unapproved destination" ? "This destination is not approved." : result.reason + ".") +
        (left === 1 ? " One more block will pause the key." : " " + left + " more blocks will pause the key."),
      action: "bulk", label: "Request bulk export" };
  }
  if (!bulk && !result.allowed && result.reason === "Missing delivery permission") {
    if (granted) return { ...base, tone: "waiting", check: "Consent granted", outcome: "Awaiting new request",
      headline: "Permission is now on", detail: "The previous request stays blocked. Send a new request for one masked delivery.",
      action: "masked", label: "Send masked delivery" };
    return { ...base, tone: "blocked", check: "No delivery consent", outcome: "No fields released",
      headline: "The customer must allow delivery", detail: "Grant permission to share the name and address for delivery until the customer withdraws it.",
      action: "grant", label: "Grant delivery consent" };
  }
  const next = bulk ? {action: "masked" as const, label: "Send masked delivery"} : {action: "bulk" as const, label: "Request bulk export"};
  return { ...base, tone: result.allowed ? "success" : "blocked", check: result.allowed ? "Within policy" : result.reason,
    outcome: result.allowed ? "Released to inbox" : "No records released",
    headline: result.allowed ? "Delivery sent to the courier inbox" : "DataGhor blocked the export",
    detail: result.allowed ? "The staff key permits this delivery." + (result.mask_name ? " DataGhor masked the name." : "")
      : result.reason + (result.count === 1 ? ". The requested record stayed in the shop." :
        ". None of the " + result.count.toLocaleString("en") + " requested records left through this route."),
    ...(!bulk && result.allowed ? {action:"nextCorrection", label:"Continue to corrections"} : next) };
}

function rightsScene(kind: "correction" | "export" | "erasure", state: Walkthrough): Scene {
  const { customer, middleware } = state;
  const row = middleware?.requests.find(r => r.kind === kind);
  const isErase = kind === "erasure";
  const item = kind === "correction" ? "Address correction" : isErase ? "Erasure request" : "Personal data copy";
  const request: Scene = {
    from: item, check: "Reviewer required", target: kind === "export" ? "Customer" : "Stored copies",
    end: isErase ? "archive" : "file", outcome: "No change yet", tone: "ready",
    headline: kind === "correction" ? "Submit a corrected address" : isErase ? "Request account erasure" : "Request a personal copy",
    detail: kind === "correction" ? "Send the proposed address and a sample evidence image for review." :
      isErase ? "Check the customer ID before submitting. Approval can permanently remove records." :
      "The shop collects this customer’s data. A reviewer decides whether to release the download.",
    action: isErase ? "erase" : kind, label: kind === "correction" ? "Request address correction" : isErase ? "Request erasure" : "Request export",
  };
  if (!row) return request;
  const ack = middleware?.events.find(e => e.reference === row.id && e.system === "Padma Market")?.status === "Acknowledged";
  const review: Scene = { ...request, action: "review", label: "Review in DataGhor", tone: "waiting", check: "Awaiting review", outcome: "Waiting for approval",
    headline: "The reviewer has the request", detail: "Open this customer in DataGhor. The decision will appear here automatically." };
  if (row.status === "refused") return { ...request, tone: "blocked", check: "Request refused", outcome: "No change approved",
    headline: "The reviewer refused the request", detail: "Open the review to check the decision." };
  if (kind === "export") {
    if (["ready","approved"].includes(row.status)) {
      if (!row.source_collected) return { ...request, headline: "A fresh snapshot is needed", detail: "Request a new export to include the storefront data." };
      return { ...review, tone: "success", check: "Release approved", outcome: "Ready to download", headline: "The customer’s copy is ready",
        detail: "Download the approved data as a PDF or JSON file.", action: "pdf", label: "Download PDF" };
    }
    return { ...review, check: row.source_collected ? "Snapshot received" : "Collecting data" };
  }
  if (kind === "correction" && row.status === "approved") {
    return { ...review, tone: ack ? "success" : "waiting", check: "Change approved", outcome: ack ? "Shop updated" : "Sync pending",
      headline: ack ? "The shop confirmed the change" : "Waiting for the shop to update",
      detail: ack ? "Current address · " + customer.address : "The reviewer approved the correction. The shop has yet to acknowledge it.",
      ...(ack ? {action:"export",label:"View personal export"} : {}) };
  }
  if (isErase && row.status === "verified") return { ...review, tone: "success", check: "Erasure verified",
    outcome: customer.erased ? "Shop copy removed" : "Check source status", headline: "DataGhor verified erasure",
    detail: "Check the acknowledgments in Activity. Records under a retention hold follow a separate policy.", action:"fresh", label:"Switch customer" };
  if (isErase && !["pending","pending_review"].includes(row.status)) return { ...review,
    check: humanStatus(row.status), outcome: customer.erased ? "Shop copy removed" : "Check pending copies",
    headline: row.status === "proceeding_hold" ? "Erasure is on hold" : "Erasure is in progress",
    detail: "Check the reviewer’s decision and the latest acknowledgments before calling this complete." };
  return review;
}

export function sceneFor(chapter: Chapter, state: Walkthrough, staff?: Staff): Scene {
  if (chapter === "delivery") return deliveryScene(state);
  if (chapter === "staff" && (state.middleware ?? state.staff_state)?.staff_access === "revoked") {
    return { from: "Staff exports", target: "External destination", end: "external",
      tone: "blocked", check: "Staff key revoked", outcome: "No access",
      headline: "This staff key was permanently revoked",
      detail: "This key cannot be reactivated. Ask the company administrator for a new key.",
      action: "review", label: "Open DataGhor" };
  }
  if (chapter === "staff") return staffScene(state.middleware?.delivery_consent === true, staff);
  if (chapter !== "protect") return rightsScene(chapter, state);
  const b = state.middleware?.backup;
  if (!b && state.managedSync) return {
    from: code(state.customer.id) + " · Customer profile", check: "Check sync selection",
    target: "Dhaka backup", end: "vault", outcome: "Awaiting record", tone: "waiting",
    headline: "Waiting for this customer’s record",
    detail: "If this customer is already selected, leave sync running. This page updates automatically. Otherwise, select the customer in DataGhor.",
    action: "review", label: "Check sync in DataGhor",
  };
  const synced = b?.status === "synced";
  return { from: code(state.customer.id) + " · Customer profile", check: !b ? "Check field rules" : b.tokenized ? "ID tokenized" : "Record linked",
    target: "Dhaka backup", end: "vault", outcome: !b ? "Awaiting record" : "Version " + b.version + " · " + humanStatus(b.status),
    tone: !b ? "ready" : synced ? "success" : "waiting", headline: !b ? "Protect this customer’s record" : synced ? "Encrypted backup confirmed" : "Backup submitted",
    detail: !b ? "DataGhor applies the field rules and queues an encrypted copy in the local Dhaka store." :
      (b.tokenized ? "DataGhor replaced the ID with a token. " : "") + (synced ? "The backup store confirmed version " + b.version + "." : "Check the sync status before claiming a backup."),
    action: b ? "delivery" : "protect", label: b ? "Continue to delivery" : "Protect record" };
}
