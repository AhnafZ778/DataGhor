import Link from "next/link";

import { sources } from "@/components/legal-sources";

const entries = [
  {
    title: "Staff exports and breach response",
    text: "Officers review blocked transfers. If a breach risks significant harm, the company must notify the Authority. DataGhor prepares the notice and stores the filing reference.",
    references: [["PDPA §17", sources.safeguards], ["PDPA §20", sources.breach]],
  },
  {
    title: "Consent and sharing",
    text: "Each choice creates a receipt and applies to the next request. Section 5 also lists other lawful grounds.",
    references: [["PDPA §5", sources.consent], ["PDPA §13", sources.erasure]],
  },
  {
    title: "Classification, encryption and transfers",
    text: "Review the scanner’s suggested class. The demo uses a local backup. See §29 for overseas transfers and bulk notification rules.",
    references: [["PDPA §17", sources.safeguards], ["PDPA §29", sources.classification]],
  },
  {
    title: "Customer access and correction",
    text: "Customers can export PDF or JSON, request corrections and dispute refusals. Track notices from the correction date.",
    references: [["PDPA §11", sources.access], ["PDPA §12", sources.correction], ["PDPA §14", sources.propagation]],
  },
  {
    title: "Erasure and retention",
    text: "Check partner confirmations and legal holds before erasure. The demo retains VAT records for five full fiscal years after the invoice year.",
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
          <p>Key issuance requires approval and a verified Stripe test invoice. The walkthrough simulates payment.</p>
          <p><a href={sources.stripe}>Stripe test environments</a> · <a href={sources.stripeWebhooks}>Webhook verification</a> · <a href={sources.stripeCountries}>Merchant countries</a></p>
        </details>
        <details><summary>How the vault generates tokens</summary>
          <p>The vault creates a random token and encrypts the original with AES-256-GCM. It logs each successful lookup.</p>
          <p><Link href="/secure-access">Vault workflow</Link> · <a href={sources.safeguards}>PDPA §17</a></p>
        </details>
        <details><summary>Which records stay after erasure</summary>
          <p>Keep required records until the hold ends. Check the reason and review date.</p>
          <p><Link href="/storage-retention">Retention workflow</Link> · <a href={sources.erasure}>PDPA §13</a> · <a href={sources.vat}>VAT Act §107</a></p>
        </details>
        <details><summary>How fine caps are determined</summary>
          <p>Rights violations have a BDT 25 lakh cap, or 50 lakh for a designated significant fiduciary. The safeguards cap is 25 lakh. See §1(3) for commencement and §§32–34 for assessment.</p>
          <p><a href={sources.commencement}>PDPA §1(3)</a> · <a href={sources.fines}>PDPA §§32–34</a></p>
        </details>
      </section>
    </div>
  </>;
}
