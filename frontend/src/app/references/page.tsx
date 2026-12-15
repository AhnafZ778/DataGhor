import Link from "next/link";

import { sources } from "@/components/legal-sources";

const entries = [
  {
    title: "Staff exports and breach response",
    text: "A blocked transfer opens a review. The officer assesses whether a breach occurred and whether significant harm is likely. Section 20 requires the data fiduciary to notify the Authority in that case. DataGhor prepares the notice and records the external filing reference.",
    references: [["PDPA §17", sources.safeguards], ["PDPA §20", sources.breach]],
  },
  {
    title: "Consent and sharing",
    text: "DataGhor uses purpose-specific consent for the demo actions. A grant or withdrawal writes a tamper-evident receipt and controls the next courier call. Section 5 also recognizes other lawful bases under its conditions.",
    references: [["PDPA §5", sources.consent], ["PDPA §13", sources.erasure]],
  },
  {
    title: "Classification, encryption and transfers",
    text: "The scanner suggests the four statutory classes for reviewer confirmation. The encrypted backup and vault are DataGhor design choices. The demo uses a local second database. Section 29 sets conditions for transfers abroad and requires Authority notification for bulk transfers of specified sensitive identifiable data.",
    references: [["PDPA §17", sources.safeguards], ["PDPA §29", sources.classification]],
  },
  {
    title: "Customer access and correction",
    text: "The demo produces PDF and JSON exports. Sensitive requests require review. A refusal includes a written reason and a dispute can be flagged for Authority notification. The correction notice deadline runs from the correction date. DataGhor records local source and courier acknowledgments separately from statutory reporting.",
    references: [["PDPA §11", sources.access], ["PDPA §12", sources.correction], ["PDPA §14", sources.propagation]],
  },
  {
    title: "Erasure and retention",
    text: "Approved erasure waits for enrolled source and relevant partner acknowledgments. A reviewer can retain an individual linked record for an expiry period or proceeding. The demo VAT policy keeps records through five full fiscal years after the invoice’s fiscal year. The processing register is maintained separately in Storage & retention.",
    references: [["PDPA §13", sources.erasure], ["PDPA §18", sources.retention], ["PDPA §19", sources.register],
      ["VAT Act §107", sources.vat], ["VAT Rules r.95", sources.vatRules]],
  },
];

export default function References() {
  return <>
    <header className="page-heading"><h1>Control references</h1><p>Bangladesh Personal Data Protection Act, 2026 · Act 63</p></header>
    <div className="feature-stack">
      {entries.map((entry) => <section className="feature-panel" key={entry.title}>
        <h2>{entry.title}</h2>
        <p>{entry.text}</p>
        <div className="row-actions" aria-label={entry.title + " sources"}>
          {entry.references.map(([label, url]) => <a key={label} className="data-link secondary" href={url}>{label}</a>)}
        </div>
      </section>)}
      <section className="feature-panel">
        <h2>Faculty responses</h2>
        <details><summary>Trade-license approval and Stripe</summary>
          <p>A platform reviewer records company approval. The normal key issuance path requires a validated signed Stripe Sandbox invoice. This walkthrough uses a labeled local entitlement fixture. Stripe publishes merchant country availability separately.</p>
          <p><a href={sources.stripe}>Stripe test environments</a> · <a href={sources.stripeWebhooks}>Webhook verification</a> · <a href={sources.stripeCountries}>Merchant countries</a></p>
        </details>
        <details><summary>How the vault generates tokens</summary>
          <p>DataGhor encodes 16 random bytes as unpadded URL-safe Base64 and prefixes the result with tkn_. Token and nonce uniqueness are enforced in the vault. A separate, externally supplied key encrypts the value with AES-256-GCM. The company, subject and record bind the token, and successful reads record metadata.</p>
          <p><Link href="/secure-access">Vault workflow</Link> · <a href={sources.safeguards}>PDPA §17</a></p>
        </details>
        <details><summary>Which records stay after erasure</summary>
          <p>Section 13(3)(c) allows retention to satisfy an applicable legal obligation. VAT invoices fall within section 107 for registered taxpayers. Review the documented scope, basis and expiry or proceeding review date before release.</p>
          <p><Link href="/storage-retention">Retention workflow</Link> · <a href={sources.erasure}>PDPA §13</a> · <a href={sources.vat}>VAT Act §107</a></p>
        </details>
        <details><summary>How fine caps are determined</summary>
          <p>Module 3. Section 32 caps a rights violation at BDT 25 lakh, or BDT 50 lakh for a designated significant fiduciary, and separately addresses repeat violations. Section 33 caps a safeguards failure at BDT 25 lakh. Section 34 gives the Authority the factors for setting the amount. Section 1(3) defers commencement of sections 31–35 to a Gazette-appointed date after the statutory period.</p>
          <p><a href={sources.commencement}>PDPA §1(3)</a> · <a href={sources.fines}>PDPA §§32–34</a></p>
        </details>
      </section>
    </div>
  </>;
}
