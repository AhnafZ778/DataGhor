import { CircleCheck, ShieldX } from "lucide-react";

import type { DeliveryDecision, TraceEvent } from "@/lib/dataghor";

import { humanStatus, when } from "../ui";
import styles from "./walkthrough.module.css";

const fieldLabels: Record<string, string> = { address: "Delivery address", name: "Name", customer_reference: "Customer reference" };
const reasons: Record<string, string> = {
  storage_unavailable: "Protected storage unavailable",
  partner_paused: "Courier is paused",
  partner_blocked: "Courier is blocked",
  consent_missing: "No active delivery consent",
  field_not_authorized: "A required field uses a different approved purpose",
};

function Decision({ dashboard, decision, received }: { dashboard: string; decision: DeliveryDecision; received: TraceEvent | undefined }) {
  const { allowed, evidence, reason } = decision;
  const Icon = allowed ? CircleCheck : ShieldX;
  const explanation = allowed ? "DataGhor allowed sharing"
    : reason === "consent_missing" && evidence?.consent === "withdrawn" ? "Customer withdrew delivery consent"
    : reasons[reason ?? ""] ?? "Disclosure blocked";
  return <article className={styles.decision} data-allowed={allowed}>
    <div className={styles.decisionTitle}>
      <Icon size={18} aria-hidden /><h4>{allowed ? "Allowed" : "Blocked"}</h4><time dateTime={decision.occurred_at}>{when(decision.occurred_at)}</time>
    </div>
    <p className={styles.decisionReason}>{explanation}</p>
    <dl>
      {evidence && <div><dt>Consent checked</dt><dd>{humanStatus(evidence.consent)}{evidence.receipt_sequence !== null && " · Receipt " + evidence.receipt_sequence}</dd></div>}
      <div><dt>Courier handoff</dt><dd>{received ? "Receipt confirmed at delivery" : allowed ? "Receipt unconfirmed" : "No disclosure created"}</dd></div>
      {evidence && <div><dt>Fields disclosed</dt><dd>{evidence.fields.length
        ? evidence.fields.map(field => fieldLabels[field] ?? humanStatus(field)).join(", ") : "None"}</dd></div>}
    </dl>
    <a className="square-link" href={dashboard + "/?case=" + decision.request_id + "#protection"} target="_blank" rel="noreferrer">Trace {decision.request_id.slice(0, 8)} in DataGhor ↗</a>
    <details className={styles.more}>
      <summary>API evidence</summary>
      {evidence && <code className={styles.apiRoute}><b>{evidence.method}</b> {evidence.path}</code>}
      {!evidence && <p>This decision predates policy evidence capture.</p>}
      <pre className={styles.payload}>{JSON.stringify(decision, null, 2)}</pre>
    </details>
  </article>;
}

export function DeliveryProof({ dashboard, decisions, receipts }: { dashboard: string; decisions: DeliveryDecision[]; receipts: TraceEvent[] }) {
  const allowed = decisions.find(decision => decision.allowed);
  const blocked = decisions.find(decision => !decision.allowed);

  return <section className={styles.card} aria-labelledby="delivery-proof-title">
    <div className={styles.proofHeading}>
      <div><h3 id="delivery-proof-title">Courier decisions</h3><p>Latest outcome of each kind for this customer.</p></div>
    </div>
    {allowed || blocked ? <div className={styles.comparison}>
      {allowed ? <Decision dashboard={dashboard} key={allowed.request_id} decision={allowed} received={receipts.find(event => event.reference === allowed.request_id)} />
        : <div className={styles.awaitDecision}><strong>Allowed decision</strong><p>Grant delivery consent and send a new request.</p></div>}
      {blocked ? <Decision dashboard={dashboard} key={blocked.request_id} decision={blocked} received={undefined} />
        : <div className={styles.awaitDecision}><strong>Blocked decision</strong><p>Withdraw delivery consent, then send a new request.</p></div>}
    </div> : <p>Send a courier request to see the decision and what was shared.</p>}
  </section>;
}
