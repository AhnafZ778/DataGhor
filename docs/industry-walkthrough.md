# DataGhor Modules 1–3 industry walkthrough

Open [Live walkthrough](http://localhost:3001/demo). Choose a chapter or use **Find a feature**. Follow the request from the shop to DataGhor and the recipient. **Replay flow** repeats just the animation. **API & code** shows the route and handler, and **Activity** opens the event log. **Review this customer** opens the scoped operator view on the paired dashboard. The storefront, DataGhor and encrypted backup use separate local databases. Billing entitlement, Dhaka location and courier delivery are local fixtures.

From the repository root, run `python3 DataGhor-helper/scripts/start-demo.py` to start the paired services. Run `python3 DataGhor-helper/scripts/start-demo.py --check` before presenting. **Use fresh customer** picks an unused synthetic customer without resetting either database.

[Find the code](#where-to-find-the-code) · [External APIs](providers.md) · [Faculty questions](#faculty-responses)

## What to show

| Act in Padma Market | Show the result |
| --- | --- |
| **Protect record** | The customer links to DataGhor. The identity field becomes a token. The worker confirms a specific encrypted backup version. |
| **Courier delivery → Grant delivery consent**, then **Send to courier** | Find the numbered consent receipt and allowed request in **Courier decisions**. Expand **API evidence** to see the recorded API route and the names of fields that contained values. The receiving copy count increases. **Retry same request** keeps the ID and count. |
| **Withdraw delivery consent**, then **Send to courier** | Compare the blocked decision with the earlier allowed one. Each keeps the receipt DataGhor checked at the time. The receiving copy count stays the same. |
| **Address correction → Request address correction**, then **Review in DataGhor** | The bundled synthetic evidence opens in the reviewer view. Approve the correction. Watch the storefront address change, the source and courier acknowledge the correction, and the encrypted backup confirm a new version. |
| **Request export** | Approve release once the storefront snapshot arrives. Download the PDF or JSON from the walkthrough. |
| **Request erasure** | In the reviewer view, optionally add a proceeding hold and release it. Wait for erasure verification. The storefront shows zero orders and the trace retains the erasure acknowledgments. |

The [paired DataGhor dashboard](http://localhost:13000) has the full workspaces. Use **Catalog & consent** to show scanner findings, **Storage & retention** for receipt verification and the separate VAT fixture, and **Control references** for the faculty responses. The regular customer preview still shows the bilingual notices and lets you dispute a refused correction.

## Where to find the code

Start with the [walkthrough controls](../DataGhor-helper/app/demo/walkthrough.tsx). Follow the request through the [storefront API route](../DataGhor-helper/app/api/%5B%5B...path%5D%5D/route.ts) and [DataGhor client](../DataGhor-helper/lib/dataghor.ts). The table shows where the server handles each feature.

| Feature | What to point out | Code |
| --- | --- | --- |
| Source scan | The scanner reads a restricted view of the storefront database. The reviewer chooses a rule for each field. | [Scanner](../backend/app/features/catalog_consent/scanner.py) · [Review controls](../frontend/src/features/catalog-consent/workspace.tsx) |
| Backup and tokenization | A token replaces the original identifier. The backup worker checks the stored version before confirming the copy. | [Vault](../backend/app/features/secure_access/vault.py) · [Backup worker](../backend/app/features/storage_retention/services.py) |
| Consent | Changing delivery consent creates a receipt. Promotional SMS has a separate permission. | [Consent choice](../backend/app/features/catalog_consent/router.py) · [Receipt](../backend/app/features/storage_retention/services.py) |
| Partner sharing | The permission preview shows a decision. Sending to a courier also checks the partner’s status. | [Preview](../backend/app/features/secure_access/access_keys.py) · [Disclosure](../backend/app/features/partner_corrections/router.py) |
| Corrections | The reviewer decides the request. The recipient acknowledges an approved update. | [Corrections](../backend/app/features/partner_corrections/corrections.py) · [Acknowledgment](../backend/app/features/partner_corrections/router.py) |
| Retention | The worker tracks erasure and waits for required acknowledgments. | [Erasure and holds](../backend/app/features/storage_retention/retention.py) |
| Customer export | The reviewer releases a completed snapshot for PDF or JSON download. | [Export routes](../backend/app/features/secure_access/exports.py) |

## Module 3 · Export protection and incidents

1. Grant delivery consent in Padma Market and choose **Send masked delivery** in **Staff exports → Export options**. The helper sends source references to `POST /api/v1/protection/exports`. The scoped key permits up to 25 customers per request. Each customer must have active delivery permission. The approved courier inbox receives the customer reference, masked name and address.
2. Choose **Request bulk export**. Read the live record count, zero released records and policy version. The destination check runs first. Retrying the same request keeps one decision and one case.
3. Follow the review link as **Compliance reviewer**. Open **Disclosure gateway & incidents**. Ordinary courier requests have their own **Trace** links. Check the request ID against the helper. Download the redacted timeline and inspect **Coverage**. It shows linked records and configured routes. DataGhor cannot see direct database reads outside its API.
4. Revoke the staff key and try another export. Authentication now fails. **Send to courier** still works with the separate courier credential. Run `python3 scripts/start-demo.py --no-build` in the helper folder to issue a replacement for the next demonstration.
5. Use **Record a reported incident** for a separate synthetic breach. An officer can pause a linked recipient, assess harm, prepare a notice and record an external filing reference. A blocked attempt alone does not establish a breach. The demo never files with an authority.

### How to demonstrate enforcement

Padma Market calls the API from its server. The dashboard reads persisted decisions every five seconds. The application uses separate credentials for source management, courier delivery, promotional SMS and staff exports. The two deployment ports share the paired middleware database through the API. The standalone dashboard on port 3000 has its own data.

| What to try | What to verify |
| --- | --- |
| Withdraw consent, then send three new courier requests within ten minutes. | The third denied request opens a case. Retrying one request never increments this counter. This threshold is a demo policy. |
| Use **Open cases** and select a new reported incident. Open **Statutory fine caps** and save an unknown classification. | The case asks for review. No amount is inferred from the number of records. |
| Choose rights and safeguards together and select a designated significant fiduciary. | The ceilings appear separately. A prior rights case prompts the officer to check for recurrence. A blocked export alone establishes no violation. |
| Download the timeline. | Match the request ID, policy outcome and assessment to the dashboard. Customer fields appear as category names only. |

Malformed requests and invalid credentials fail before a tenant policy decision. A service outage can prevent a decision from being persisted. The helper treats an unconfirmed response as pending. Use the same request ID to reconcile it. The gateway protects integrated release paths only.

## Faculty responses

| Comment | Answer and evidence |
| --- | --- |
| Valid trade license and Stripe | An admin records approval against the submitted license and tax identifiers. Independent license verification requires a separate check. A normal key also requires a signed successful invoice from a Stripe Sandbox subscription. The isolated presentation uses a labeled local entitlement so the walkthrough can run without a Stripe event. Stripe's global page lists supported merchant countries. [Stripe testing](https://docs.stripe.com/testing-use-cases), [signature verification](https://docs.stripe.com/events/manage-webhook-endpoints#signature-errors), [global availability](https://stripe.com/global). |
| Explain exactly how the vault token is generated | FastAPI draws 16 bytes with Python's cryptographic randomness, encodes them as unpadded URL-safe Base64 and adds the `tkn_` prefix. The vault retries a collision, stores AES-256-GCM ciphertext with a unique 12-byte nonce, binds the ciphertext to customer, company and record, and records successful recovery metadata. [Vault implementation](../backend/app/features/secure_access/vault.py), [PDPA §17](https://bdlaws.minlaw.gov.bd/act-1692/section-57283.html). |
| Verify deletion and retention research | Section 13(3)(c) allows declining erasure for records held to meet a legal obligation. VAT Act §107 covers records including qualifying invoices. Rule 95 describes the fiscal-year basis. The demo retains VAT records through five full fiscal years after the invoice’s fiscal year and lets an officer document a proceeding hold. This is DataGhor’s conservative demo policy. The §19 register has its own requirements subject to §18. The activity feed shows operational evidence for the implemented flows. [PDPA §13](https://bdlaws.minlaw.gov.bd/act-1692/section-57279.html), [§18](https://bdlaws.minlaw.gov.bd/act-1692/section-57284.html), [§19](https://bdlaws.minlaw.gov.bd/act-1692/section-57285.html), [VAT Act §107](https://bdlaws.minlaw.gov.bd/act-1106/section-42401.html), [VAT Rules r.95](https://nbr.gov.bd/uploads/news-scroller/Authentic_English_Text_VAT_Rules_2016.pdf#page=54). |
| Explain the fine calculation | This comment is attached to Module 3. Section 32 gives rights-violation caps of BDT 25 lakh, or BDT 50 lakh for a designated significant data fiduciary. Section 33 sets a BDT 25 lakh cap for safeguards failures. Section 34 lists factors the Authority may consider, and §32(3) addresses additional penalties for repeat violations. Section 1(3) defines the separate Gazette commencement mechanism. The module does not determine an actual fine. [PDPA commencement](https://bdlaws.minlaw.gov.bd/act-1692/section-57267.html), [PDPA §§32–34](https://bdlaws.minlaw.gov.bd/act-1692/chapter-details-2700.html). |

## Release boundary

| Requirement | Demonstrable behavior | Remaining production work |
| --- | --- | --- |
| Enrollment and entitlement | Separate company, courier and staff credentials through the approval and billing gate. Local synthetic customer linking and scoped sessions. | Real company credential and connector provisioning, tenant enrollment, provider credentials and live billing evidence. |
| Source scanning and classification | Configured PostgreSQL view crawled automatically with a SELECT-only role. Human confirmation and sanitized explanation with rules fallback. | Schema discovery outside the enrolled view, review coverage and policy versioning per source. |
| Backup and masking | Source action queues real encrypted sync. The tested identity field is tokenized before it is stored in the linked record. | Add complete policy-driven writes across arbitrary customer schemas and prove physical data location, recovery and key operations. |
| Consent and disclosures | Bilingual controls, versioned receipt changes, live permission decision, partner block and exactly one demo receiving copy per disclosure ID. | Managed notice configuration, external receipt and message delivery, and broader processing-basis configuration. [PDPA §5](https://bdlaws.minlaw.gov.bd/act-1692/section-57271.html). |
| Correction and disputes | Manual synthetic evidence review. Source and relevant demo partner update via queued API work. Disputes appear at the source. | Live identity verification, approved government notification channel, and broader propagation scope. The 30-day period concerns notification after correction. [PDPA §12](https://bdlaws.minlaw.gov.bd/act-1692/section-57278.html), [PDPA §14](https://bdlaws.minlaw.gov.bd/act-1692/section-57280.html). |
| Erasure and evidence | Source and partner acknowledgments, retained invoice fixture, and a documented proceeding hold that prevents cleanup while open. | Per-record hold scope and provider-specific retention, backups and processing-register configuration. |
| Access and portability | Reviewed PDF and JSON, active permissions, recipients and the helper's snapshotted profile and orders. | Other company systems, source schema coverage and formal portability procedures. [PDPA §11](https://bdlaws.minlaw.gov.bd/act-1692/section-57277.html). |
| Cross-border controls | See the classifications and the distinct encrypted local store in the demo. | Deployment-specific review of destination, applicable transfer grounds and Authority notification for qualifying bulk transfers. [PDPA §29](https://bdlaws.minlaw.gov.bd/act-1692/section-57295.html). |
| Export controls and incident response | Scoped delivery checks, masked releases, case history, key revocation, partner suspension and downloadable notice drafts. | Route every relevant release through the API. Verify external recipients and file through the applicable authority channel. [PDPA §20](https://bdlaws.minlaw.gov.bd/act-1692/section-57286.html). |
