# DataGhor Modules 1 and 2 gap audit

For the implemented storefront and feature-by-feature verdict verified on 11 December, use the [current claim review](modules-1-2-claim-review.md). The tables below preserve the earlier baseline.

**10 December 2026 · Current working tree on main at aa5cf0d**, including the local edits present at the start of the audit. The [coursework requirements](../CSE471Assignment_01-Functional_Requirements%20.docx) define the promises. The [README](../README.md) describes the narrower integrated demo. This audit covers the project overview, roles, external integrations, both common workflows, all eight Module 1 features, and all four Module 2 features.

DataGhor has working consent, encrypted backup, vault, disclosure, correction, export, and erasure workflows inside its dashboard. The biggest gap is the integration between those workflows and a company's own app. A separate storefront can ask the API whether a customer allows promotional SMS. It still needs a way to link its customer, submit protected records, route real actions through the policy checks, and apply corrections or deletions to the storefront database.

The comparisons below record the original audit snapshot. The first implementation increment added an operational overview and company-key access for linked-record writes, tokenization, sync status and consent-gated partner inbox disclosures. For the implemented API surface, see [Connect a company app](../README.md#connect-a-company-app).

The paired implementation and the remaining production work are tracked in the [industry walkthrough](industry-walkthrough.md).

## What would have broken the separate demo at the start

| Priority | Gap | Evidence |
| --- | --- | --- |
| P0 | **A company key can check permission and resolve a vault value.** The company cannot use that key to link a storefront customer, ingest or update a record, tokenize on write, request an authorized disclosure, or learn that a correction or deletion must be applied. Those features either use dashboard sessions or lack an integration endpoint. | [Company API key routes](../backend/app/features/secure_access/access_keys.py#L111), [record creation](../backend/app/features/storage_retention/router.py#L230), [vault writes](../backend/app/features/secure_access/router.py#L28), [partner sharing](../backend/app/features/partner_corrections/router.py#L91) |
| P0 | **DataGhor and the storefront have no shared customer mapping.** The API expects DataGhor's internal subject UUID. Customer enrollment pins users to Padma Market in demo mode, and the account model associates a customer with one company and one subject. There is no storefront customer ID mapping, customer authorization handoff, or customer view of all connected companies holding their data. | [Registration](../backend/app/features/catalog_consent/identity.py#L86), [account model](../backend/app/features/catalog_consent/models.py#L11), [subject model](../backend/app/core/models.py#L17) |
| P0 | **Cross-port browser requests need a proxy or an origin policy.** The existing dashboard uses a same-origin Next.js proxy. The API is already available on loopback, ordinarily port 8000. A preflight from a second origin returned HTTP 405 without CORS headers. A dashboard session write carrying browser fetch metadata from another port returned HTTP 403. Session cookies share the hostname across both ports. OpenAPI exposed 63 operations without declaring authentication schemes. | [Compose](../compose.yaml#L65), [Next.js rewrite](../frontend/next.config.ts#L3), [API setup](../backend/app/main.py#L26), [session cookies and write guard](../backend/app/core/auth.py#L26) |
| P0 | **Customer selection breaks at demo scale.** The seed creates two customer subjects across two tenants, one primary customer available through the role switcher, one scanner row, and one VAT invoice. After adding 1,205 synthetic customer rows to the isolated audit database, the picker API returned 100 rows. Sending an offset returned the same page. Records, disclosures, receipts and rights queues also have hard caps without pagination. Several dashboard actions use the capped customer list as their picker. Throughput and latency remain unmeasured. | [Foundation fixtures](../backend/app/core/demo.py#L9), [scanner fixture](../backend/app/features/catalog_consent/runtime.py#L72), [VAT fixture](../backend/app/features/storage_retention/runtime.py#L22), [subject and record lists](../backend/app/features/storage_retention/router.py#L173), [customer picker](../frontend/src/features/secure-access/workspace.tsx#L96) |

## Common workflows

### C1. Registration, login, and role onboarding

**Status · Partial.** Customers can register a name, phone, email and NID. Companies can register with a trade-license identifier, TIN/BIN and officer email. Passwords are hashed. Redis stores short-lived, single-use OTP challenges, and role-specific screens exist. Demo mode displays the OTP to the tester. SMTP over TLS supports external OTP delivery.

**Gaps.** Customer registration outside demo mode is disabled. A newly registered company gets a developer account but no provisioning path for its compliance officer or partner users through onboarding. A freshly approved tenant cannot operate the full workflow with its own people through the normal registration UI. The role selector changes to seeded actors for the demo company. There is no SMS OTP integration or tenant-aware customer enrollment. [Registration and OTP](../backend/app/features/catalog_consent/identity.py#L86), [demo actors](../backend/app/core/demo.py#L16), [role switch](../backend/app/core/auth.py#L126).

**Proof to show.** Register a separate company, onboard its developer and compliance officer, link a storefront customer, and show each actor sees only the correct tenant's records and actions.

### C2. Trade-license approval, subscriptions, and key issuance

**Status · Core payment gate implemented.** Admin approval and three Sandbox plan amounts are present. Checkout and the signed invoice handler match the tenant, price, currency, amount and subscription state before activating access. Keys are stored as digests, can be revoked, and are rechecked against approval and payment when used.

**Gaps.** The review screen shows submitted identifiers and records an admin click. It has no license evidence, verification record, rejection flow, or external verification. Plans are fixed in code and configured by environment. Billing can show “configured” when the secret and webhook exist but a plan's Stripe price is missing. The fresh test verifies signature and payment logic against a mocked Stripe lookup. The earlier project checkpoint records a live Sandbox Startup payment. The current run used no live Sandbox credentials and did not retest hosted checkout, its return, or all three plans. [Approval UI](../frontend/src/features/secure-access/workspace.tsx#L18), [approval and keys](../backend/app/features/secure_access/access_keys.py#L33), [billing](../backend/app/features/partner_corrections/billing.py#L23), [payment test](../backend/tests/test_modules.py#L261).

**Proof to show.** Record what the admin verified, then show pending and unpaid calls denied, a signed Sandbox payment unlocking a key, and a revoked key denied on the next storefront request.

## Module 1

### M1.1. Automatic database scanner and data sorter

**Status · Working scanner with manual integration.** A developer or officer can start a read-only PostgreSQL scan. It reflects table columns, samples rows, suggests the four documented categories and lets an officer override them. The audit ran it against the six-column fixture.

**Gaps.** A real company source requires server-side DSN configuration by company UUID. There is no self-service connection setup or automatic first or repeat scan. The scan silently caps coverage at 12 tables, 25 columns per table and 24 rows per table. Bank detection relies on matching column names. Numeric NID candidates are pattern matches, so legitimate numeric IDs can be classified Restricted. The approved classification lives in a findings table and does not configure what is backed up or tokenized. [Source configuration and scan](../backend/app/features/catalog_consent/scanner.py#L17), [review persistence](../backend/app/features/catalog_consent/runtime.py#L26).

**Proof to show.** Scan the separate storefront's PostgreSQL source, show inspected and skipped coverage, review the classification of a synthetic field, and show the reviewed rule governing the next write.

### M1.2. Automatic Dhaka backup for Restricted data

**Status · Working for DataGhor linked records.** Creates and updates enqueue a versioned job. The worker encrypts and writes to the separate PostgreSQL database and reports success after checking the stored version. Pending, failed, retried and superseded jobs are represented. The audit observed the fresh worker acknowledging the current record version.

**Gaps.** The worker listens to DataGhor's linked-record writes. Changes from the scanned storefront database require a separate integration. Field selection is manual through the record payload. A Restricted value supplied with a linked record is stored in a Main JSON field and encrypted for the backup. The default “Dhaka” instance is a local Docker volume, so sync success establishes a write to the second database. Physical location and end-to-end recovery are unverified. [Record creation and update](../backend/app/features/storage_retention/router.py#L230), [job and backup implementation](../backend/app/features/storage_retention/services.py#L172), [database deployment](../compose.yaml#L49).

**Proof to show.** Edit a synthetic record in the storefront, correlate its new version with the encrypted write, and show pending, failure and recovery when the second database is interrupted.

### M1.3. Sensitive data masking and token vault

**Status · Cryptographic mechanism implemented.** Explicit tokenization uses 16 random bytes encoded as unpadded URL-safe Base64 with a tkn_ prefix, collision retries and AES-256-GCM. The vault enforces token and nonce uniqueness for stored rows. It binds access to the company, record and purpose, checks consent on the company resolve route, and logs successful decryptions without plaintext.

**Gaps.** The primary-app workflow is a manual mask operation on a DataGhor record. There is no classify-and-tokenize path before storing a configured field in the storefront. Registration NID uses a separate encrypted Main account field. Vault entries commit separately from Main record changes, so a later Main write failure can leave an unreferenced entry. The audit replaced one field and confirmed that both ciphertext versions stayed in the vault until whole-subject erasure. Detokenization keys are company-level, without distinct permissions for services. [Token generation, scoping and audit](../backend/app/features/secure_access/vault.py#L35), [nonce uniqueness](../backend/app/features/secure_access/models.py#L11), [cross-store mask write](../backend/app/features/secure_access/router.py#L28), [registration NID storage](../backend/app/features/catalog_consent/identity.py#L86).

**Proof to show.** Create a configured field through the storefront, show the Main token and separate ciphertext, then verify wrong-purpose, withdrawn-consent and failed-replacement behavior.

### M1.4. Partner sharing tracker and one-click block

**Status · Working for disclosures routed through DataGhor.** The app maintains a partner directory and an encrypted disclosure inbox. It checks purpose-specific consent and partner status, and prevents new sharing and ordinary inbox access when consent is withdrawn or a partner is blocked. Assigned correction and erasure notices remain available. The audit verified the denial and notice behavior.

**Gaps.** Partners are manually entered and the tracker sees only calls handled by DataGhor. It cannot enumerate outside transfers that bypass it. Disclosures arrive only in the internal inbox, and the runnable vendor account is seeded. No external partner delivery integration exists. Blocking leaves previously received copies dependent on the recipient's handling. [Share and inbox routes](../backend/app/features/partner_corrections/router.py#L62), [recipient lookup](../backend/app/features/partner_corrections/runtime.py#L27).

**Proof to show.** Route a storefront share to a demo partner with its own receiving store. A successful call creates a recipient-side record, and the next attempt after blocking creates none.

### M1.5. Bangla and English permission manager

**Status · Dashboard purpose controls implemented.** Customers can grant or withdraw identity check, home delivery and promotional SMS separately. The in-app panel localizes the labels and main action text. The permission and receipt commit together.

**Gaps.** The promised company-side pop-up is absent. The dashboard panel relies on a DataGhor session. The three purposes and one notice version are fixed, with no tenant notice configuration, persisted localized notice text, or receipt evidence of which language the customer saw. SMTP serves OTP only. There is no customer receipt inbox or receipt delivery by email or SMS. [Permission UI](../frontend/src/features/catalog-consent/workspace.tsx#L78), [permission API](../backend/app/features/catalog_consent/router.py#L19), [purpose catalog](../backend/app/core/contracts.py#L27), [SMTP](../backend/app/features/catalog_consent/identity.py#L125).

**Proof to show.** Let a signed-in storefront customer act on the Bangla or English notice. Show the persisted purpose and notice version, then withdraw consent and verify the company sees the change.

### M1.6. Tamper-proof permission logbook

**Status · Tamper-evident chain implemented.** Changes are appended with a company-specific sequence and HMAC linkage to the prior entry. The sealed head helps detect missing or modified records. Tests cover parallel appends, replay and integrity failures.

**Gaps.** Both the chain and its head live in Main. There is no independent anchor, trusted timestamp or portable verification artifact. The local verifier has no independent evidence that the database is at its latest state. The officer-only receipt UI also prevents customers from retrieving their own receipt. A legacy demo endpoint can append a synthetic receipt without changing the underlying permission. The supported claim is tamper-evident consent receipts. [Receipt writer and verifier](../backend/app/features/storage_retention/services.py#L75), [receipt routes](../backend/app/features/storage_retention/router.py#L305), [integrity test](../backend/tests/storage_retention/test_workspace.py#L111).

**Proof to show.** Produce a grant and withdrawal through the real consent endpoint, show the corresponding receipts and integrity checks, and scope any stronger tamper claim to the evidence available.

### M1.7. Live API permission checker

**Status · Bearer-key decision endpoint implemented.** The company endpoint fetches current consent and defaults to deny when consent is absent. The integrated sharing route enforces a similar decision. The dashboard walkthrough calls a separate session-based preview endpoint.

**Gaps.** The company endpoint returns a decision. The storefront still has to make that decision govern SMS or profile sharing and handle timeouts or service failures without sending. The checker has no partner argument, so an allowed response does not confirm the vendor is active. No storefront send path, outbound queue integration or latency measurement establishes automatic blocking or the promised response speed. [Company checker and preview](../backend/app/features/secure_access/access_keys.py#L111), [dashboard preview](../frontend/src/features/secure-access/workspace.tsx#L96), [sharing enforcement](../backend/app/features/partner_corrections/router.py#L91).

**Proof to show.** Demonstrate a synthetic send arriving in a test inbox while allowed. After withdrawal or an unavailable checker, show a denied attempt and zero new deliveries.

### M1.8. AI-assisted OpenRouter scan explanations

**Status · Provider adapter and manual review implemented.** An officer can request Bangla or English text, see the response source, and accept or override its suggestion. Only allowlisted generic pattern indicators go to the provider. The fallback was exercised on the fresh stack.

**Gaps.** The request uses generic indicators and asks the model to invent synthetic examples. It supplies no sanitized column metadata such as type, and the fallback repeats that the scanner suggested a category without explaining which signal led to it. Live bilingual provider responses were unverified in this run. [Provider integration and fallback](../backend/app/features/partner_corrections/router.py#L184), [officer UI](../frontend/src/features/catalog-consent/workspace.tsx#L42).

**Proof to show.** Explain why a concrete synthetic column matched a rule, demonstrate the officer overriding it, and confirm the provider payload excludes raw customer values.

## Module 2

### M2.1. NID or passport correction and 30-day partner updates

**Status · Working in-app review, propagation and acknowledgment.** Images are validated, re-encoded and encrypted for manual review. Approval changes the subject and matching linked fields, queues Dhaka sync, records the 30-day deadline from correction time, and creates notices for recorded recipients. The audit verified the computed deadline and partner acknowledgment.

**Gaps.** There is no Porichoy OCR or identity verification. Approval changes DataGhor's records. The independently connected source has no update path. The customer notice and partner delivery timestamps mark in-app availability. No email/SMS delivery, retry, reminder or escalation workflow exists. The reporting field records a manually supplied reference. The recipient lookup uses every historical recipient for the subject, regardless of whether the recipient received the corrected field. The notice sends the corrected value, which makes field-specific recipient selection important. In the audit, a partner acknowledged the name correction yet its existing ordinary disclosure still served the old name. [Approval and reporting](../backend/app/features/partner_corrections/corrections.py#L148), [recipient and delivery implementation](../backend/app/features/partner_corrections/runtime.py#L27), [disclosure and notice payloads](../backend/app/features/partner_corrections/router.py#L124).

**Proof to show.** Approve one address correction and verify the updated storefront row, Dhaka version and relevant partner copy. Retain separate timestamps for decision, dispatch and acknowledgment.

### M2.2. Disputed record tagging and Authority notice

**Status · Written refusal, dispute request and manual Authority reference implemented.** A customer sees the officer's refusal reason, can flag a dispute and request notification, and can appeal the refusal. The officer can enter a reference for an external submission.

**Gaps.** “Disputed by Customer” is a row in DataGhor tied to the correction request. There is no flag on the linked or external source record, or integration for Authority submission or acknowledgment. The dispute has no resolved status. The audit approved an appeal and the same dispute still appeared as “Disputed by Customer.” [Dispute and Authority routes](../backend/app/features/catalog_consent/router.py#L110), [appeal and decision routes](../backend/app/features/partner_corrections/corrections.py#L122), [dispute UI](../frontend/src/features/catalog-consent/workspace.tsx#L107).

**Proof to show.** Refuse a correction with a written reason, raise the dispute, render the flag on the source record, and show how a later decision resolves the flag while preserving history. Label any simulated Authority receipt as simulated.

### M2.3. Deletion, legal retention, and processing register

**Status · Working erasure worker and VAT example.** The worker freezes writes, removes eligible DataGhor records and Dhaka backup and vault rows, archives qualifying VAT invoices, and waits for recorded partner acknowledgments. Compliance officers can see archive metadata and release invoice holds. The archive purges expired invoices after holds are cleared.

**Gaps.** The worker cannot erase a storefront row or a partner's external copy. The acknowledgment marks the partner's declaration in the internal inbox. The proceeding hold applies only to invoices, with one built-in VAT basis. There is no general per-record exception policy or separate processing register. In the audit, approval accepted a proceeding hold but deleted the non-VAT linked record and its Dhaka data. Demo login credentials survive erasure and allow sign-in as a fresh customer. Consent receipts remain linked to the old subject UUID. The scope and basis for those surviving rows need to be explicit in the erasure evidence. [Erasure approval](../backend/app/features/storage_retention/router.py#L430), [invoice archive and erasure](../backend/app/features/storage_retention/retention.py#L76), [purge](../backend/app/features/storage_retention/retention.py#L221), [demo account cleanup](../backend/app/features/catalog_consent/runtime.py#L54).

**Proof to show.** Erase a customer across the source, Main, Dhaka and partner copy. Show what survived with a record-specific reason and review or expiry date. Exercise a non-VAT proceeding hold, then release it and verify the final purge.

### M2.4. One-click PDF and machine-readable data export

**Status · PDF and JSON generation implemented.** The customer can request a report, then download either format. Linked records trigger officer review. The report includes the DataGhor profile, linked records, active permissions and tracked recipients. Customer and tenant access are checked before download.

**Gaps.** The report covers selected DataGhor data. It has no connector for data held in the company's source and excludes personal data held in receipts, corrections/disputes, retained invoices or disclosure payloads. These categories need an explicit inclusion or withholding policy. The review rule is whether a linked record exists. The audit showed a registered customer's report containing an NID was immediately ready when there were no linked rows. The report is assembled from current data at download. The linked-record update check does not bind changes in the profile, permissions, or recipients to approval. The UI first creates a request and then offers separate links. [Review and download](../backend/app/features/secure_access/exports.py#L34), [download UI](../frontend/src/features/secure-access/workspace.tsx#L120).

**Proof to show.** Seed known data across the storefront and tracked disclosures. Reconcile PDF and JSON against that inventory and check that a material change after approval follows the chosen release policy.

## Overview and demo claim boundaries

- **Technology stack.** FastAPI, Next.js, Tailwind, PostgreSQL, Redis and Docker are in use. The repository proves a loopback Compose deployment. A geographically located Dhaka instance, remote Main instance, and Vercel deployment are unverified. [Compose](../compose.yaml#L49), [local walkthrough](../README.md#L5).
- **Customer and developer roles.** A customer has a single-tenant privacy dashboard. A developer has scan controls and keys, with source configuration outside the UI and no automated storefront integration. [Accounts](../backend/app/features/catalog_consent/models.py#L11), [scanner source configuration](../backend/app/features/catalog_consent/scanner.py#L43).
- **Compliance officer, vendor and admin roles.** The officer can review requests and see deadlines and acknowledgments. Customer data downloads exist. The overview's officer audit-report export is absent. Vendors see in-app inboxes, and admin plan management is absent. [Officer export queue](../frontend/src/features/secure-access/workspace.tsx#L120), [partner inbox](../backend/app/features/partner_corrections/router.py#L152), [admin review](../frontend/src/features/secure-access/workspace.tsx#L18).
- **External integrations.** Stripe Sandbox has an adapter and earlier payment evidence. OpenRouter has a configurable adapter and a verified rules fallback. SMTP supports OTP. Porichoy, SMS, customer receipt delivery, correction reminders, external partner delivery and live Authority reporting have no configured end-to-end workflows. The README already discloses the simulated integrations described there. [README integration boundaries](../README.md#L35).

## Automation and API backlog

The dashboard already uses HTTP for many actions. The remaining work starts when the storefront saves a record, a customer changes consent, or an officer makes a decision. DataGhor should act on those events and expose the resulting state to the storefront and dashboard.

| Current workaround | Trigger and required behavior | Evidence of completion |
| --- | --- | --- |
| **Connect and scan.** An operator sets the source DSN in the environment, then someone clicks Scan. | An authorized company user registers a source through the API with a server-held credential reference. DataGhor verifies connectivity and queues the initial scan. Later scans run on a configured schedule or a schema-change signal. The officer reviews suggested classifications and ambiguous findings. | A new source starts a scan without an operator editing environment variables. Job status reports scanned and skipped coverage and the policy versions produced. [Scanner](../backend/app/features/catalog_consent/scanner.py#L43), [scan route](../backend/app/features/catalog_consent/router.py#L50) |
| **Classify, tokenize and sync.** An officer creates a linked record, labels fields Restricted and tokenizes selected values in a second form. | A storefront create or update sends a versioned event through a company API. DataGhor applies published field rules, tokenizes configured fields before persisting their values in Main, and queues the existing Dhaka worker. The storefront integration must apply the same rule before storing any field it promises to keep token-only. | One storefront save produces one linked version and one sync job. A replay produces the same result. A failed vault operation leaves no plaintext fallback. Dhaka status reflects the worker's actual result. [Linked records](../backend/app/features/storage_retention/router.py#L216), [tokenization](../backend/app/features/secure_access/router.py#L28), [sync worker](../backend/app/features/storage_retention/services.py#L211) |
| **Consent and receipts.** The customer visits a separate DataGhor panel. The storage demo also offers a receipt-only fixture. | The storefront reads the published notice from DataGhor, and an authenticated customer grant or withdrawal updates consent and appends a receipt in one transaction. The storefront and dashboard read that same state. Delivery of a customer receipt follows the committed change through a configured channel. | An actual storefront toggle changes the next decision and generates the matching receipt, including the purpose and notice version shown. [Consent transaction](../backend/app/features/catalog_consent/router.py#L83), [receipt-only fixture](../backend/app/features/storage_retention/router.py#L337) |
| **SMS and partner sharing.** Someone previews permission or explicitly clicks Share in the dashboard. | The storefront submits the outbound action automatically. At dispatch, DataGhor checks current consent and recipient state, then creates a delivery or records a denial. A timeout leaves delivery pending or denied according to the action policy. | An allowed request creates one delivery. Withdrawal or a partner block prevents the next delivery, including a queued attempt that has yet to dispatch. [Checker and preview](../backend/app/features/secure_access/access_keys.py#L123), [sharing route](../backend/app/features/partner_corrections/router.py#L91) |
| **Correction, dispute and notifications.** An officer accepts or refuses evidence. DataGhor records an inbox entry or a manually supplied Authority reference. | Customer submissions enter a review queue, with OCR prefill when configured. Officer decisions trigger source updates, Dhaka sync, customer notification and notices to recipients of the affected fields. A dispute status follows the source record and changes when resolved. Track dispatch and external acknowledgment where an adapter exists. | A single decision changes the appropriate downstream records. Repeated notices are safe to retry. Delivery status reflects acknowledged actions. The Authority reference remains a manual recording step if no submission channel exists. [Correction decisions](../backend/app/features/partner_corrections/corrections.py#L148), [disputes](../backend/app/features/catalog_consent/router.py#L127), [notice insertion](../backend/app/features/partner_corrections/runtime.py#L52) |
| **Erasure and retention.** The worker clears its own stores, an invoice-only hold is applied, and a partner can acknowledge in the dashboard. | After the officer approves, resolve retained records against the applicable hold and retention rules. Queue erasure for the storefront, DataGhor stores and relevant partners. Track acknowledgments per destination and schedule expiry and purge checks. | A held non-VAT record survives while the obligation is active. Each eligible copy is removed, and the case shows what is still pending. [Erasure worker](../backend/app/features/storage_retention/retention.py#L110), [invoice archive](../backend/app/features/storage_retention/retention.py#L76) |
| **Export.** A customer requests a report and the presence of a linked record decides whether the officer must review it. | The request triggers compilation from the data inventory across configured sources. Apply an explicit release policy, preserve the version reviewed and publish PDF and JSON after clearance. | An automated comparison accounts for each seeded data category. A material update after review follows the release policy before a new report can be delivered. [Export request](../backend/app/features/secure_access/exports.py#L43), [download logic](../backend/app/features/secure_access/exports.py#L110) |

Trade-license verification, ambiguous classifications, evidence approval, disputed corrections, legal holds and sensitive releases still need an authorized decision where the workflow calls for one. Save who decided, what evidence or policy applied, and when the decision was made. The resulting work starts without a second operator repeating the decision from another screen.

## Hardcoded values and their sources of truth

| Hardcoded or duplicated today | Proposed API-backed data or policy |
| --- | --- |
| **Demo company, customer and vendor IDs.** The role switcher and customer registration depend on seeded IDs. | Resolve tenant, source and role from the authenticated account or company credential. Store the mapping from that source's customer ID to the DataGhor subject. Pick synthetic scenarios from the seeded dataset through normal queries. [Demo actors](../backend/app/core/demo.py#L9), [registration](../backend/app/features/catalog_consent/identity.py#L86) |
| **Scanner source and limits.** A server-side company-to-DSN map and fixed sampling caps drive scans. | Store source metadata, health, scan policy and last result per tenant. Keep credentials in server-side secret storage. Return the actual coverage and configured bounds with each scan result. [Source settings](../backend/app/core/config.py#L7), [scanner limits](../backend/app/features/catalog_consent/scanner.py#L56) |
| **Purposes, translations and notice version.** The backend enum, frontend labels and single version are maintained separately. | Publish a canonical purpose catalog and immutable Bangla/English notice versions. Enable supported purposes per tenant and let both UIs read them from the API. Keep old purpose IDs and receipt meanings stable. [Purpose enum](../backend/app/core/contracts.py#L27), [notice version](../backend/app/features/catalog_consent/router.py#L19), [frontend purpose choices](../frontend/src/components/feature.tsx#L80) |
| **Partner fields and recipients.** The sharing code chooses which fields to include for each purpose. Correction notices derive recipients from all previous disclosures for the subject. | Store approved partner, purpose and field rules. Record which fields each recipient received, then use that history for correction routing and export. [Payload mapping](../backend/app/features/partner_corrections/router.py#L91), [recipient lookup](../backend/app/features/partner_corrections/runtime.py#L27) |
| **Plan amounts and Stripe price IDs.** Three amounts in code are paired with three environment variables. | Use one versioned plan catalog with verified Sandbox price IDs and amounts. Read it through the API and save the selected terms on the checkout attempt so a catalog change preserves the pending payment contract. [Plan constants and status](../backend/app/features/partner_corrections/billing.py#L23), [invoice verification](../backend/app/features/partner_corrections/billing.py#L146) |
| **VAT rule and review heuristic.** The archive supports one VAT basis, and the presence of a linked record triggers export review. | Store versioned rules for record type, retention basis, expiry, evidence and review requirements. Record which rule each case used. Keep the coursework's 30-day correction requirement in server-owned policy, with a deadline calculated from the correction time. [Invoice basis and expiry](../backend/app/features/storage_retention/retention.py#L27), [export review heuristic](../backend/app/features/secure_access/exports.py#L43), [correction deadline](../backend/app/features/partner_corrections/corrections.py#L41) |
| **Fixed list cutoffs and counts.** The dashboard counts rows in truncated responses. | Add bounded search and continuation cursors with a stable sort. Return tenant-scoped summary counts from the API for counters labeled as totals. [List caps](../backend/app/features/storage_retention/router.py#L173), [dashboard counters](../frontend/src/features/storage-retention/workspace.tsx#L92) |

Keep authorization rules, supported crypto algorithms and deployment secrets under server control. Business settings that can vary by company or change over time belong in the appropriate versioned catalog, policy or integration record.

### First API increment

The two clients are the storefront server and the signed-in customer. Start with one scoped company integration, an external customer mapping, searchable test data and the promotional SMS purpose. Reuse the existing consent and receipt transaction.

- **Customer access.** A storefront customer can fetch the current notice and grant or withdraw their own permission through a subject-bound session. The company credential can look up its mapped customers and submit protected record writes or delivery requests.
- **Inputs and status.** Use a stable external customer reference, purpose, partner reference when applicable, and action ID. Reject cross-tenant references. Repeated submissions with the same ID and payload return the original outcome. New async requests expose an operation ID and a status describing pending, delivered, denied or failed where applicable.
- **Acceptance.** Search a 1,000-plus customer dataset and find a customer beyond the first page. Grant consent and send a message to a separate test inbox. Withdraw consent from the storefront, verify the linked receipt, repeat the send with a new action ID, and confirm the inbox gained no message. Retry the original action and confirm it produced exactly one delivery.

## Build order for the storefront demo

1. **Establish one real integration.** Keep the current workspace on port 3000 and FastAPI on port 8000. Use port 3001 for an independent storefront with its own PostgreSQL customer table. Use its server to call DataGhor with a scoped credential and stable external customer mapping. Keep customer authorization and company machine access distinct. Define request IDs, retry behavior and documented authentication.
2. **Make 1,000-plus customers usable.** Seed a deterministic synthetic dataset in the storefront. Add paginated search and direct lookup by stable reference. Give a small set of recognizable test customers the consent, correction, partner and retention scenarios. Include a second tenant to verify data boundaries.
3. **Connect write, enforcement and rights flows.** Demonstrate a storefront write reaching classification, tokenization and Dhaka sync. Route a real outbound action through the consent and partner checks into a test inbox. Apply correction and erasure to the storefront and a simulated partner store with acknowledgment. Complete the hold and export checks before claiming those promises.
4. **Show evidence for each step.** Record the source row and response, tenant and customer reference, decision, downstream effect and acknowledgment as applicable. Show an allowed and denied send, a failed sync with recovery, corrected source and partner data, an export reconciled with the seed, and an erasure with an explainable retained record. Label simulated providers and the local Dhaka stand-in in the demo.

## Verification on the current source

- A fresh isolated Compose stack started with separate Main and Dhaka volumes and Redis. Both database migration chains ran and the API returned healthy for all three dependencies. The dashboard returned HTTP 200. Frontend ESLint and a fresh Next.js production build with TypeScript checks passed. Ruff passed and the backend suite returned **17 passed**. Tests exercise storage retry/version acknowledgment, receipt integrity, tenant separation, the linked rights workflow, and the verified-invoice key gate.
- Additional HTTP and database checks used disposable synthetic records. They verified the cross-port response, 100-row listing limit, worker acknowledgment, preserved superseded vault entries, stale partner disclosure after correction, unresolved dispute after approval on appeal, immediate NID export without linked rows, and loss of a non-VAT linked record under an accepted proceeding hold. The temporary 1,205 rows were audit evidence. The reusable storefront and dataset are the next phase.
- The audit grounds the privacy promises in the coursework document and source. Hosted-provider behavior, public deployment, physical data location, complete external delivery and sustained-load performance require separate evidence.
