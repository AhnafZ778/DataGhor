# DataGhor helper demo build context

Build a small, independent storefront that shows what happens when a company routes customer data and partner requests through DataGhor. The storefront owns synthetic customer and order records. DataGhor owns protection policies, consent evidence, backup and vault operations, and the operator review queues. The demo should show the source action and its downstream result in the same walkthrough.

## Local architecture

| Service | Local entry | Responsibility |
| --- | --- | --- |
| DataGhor dashboard | localhost:13000 | Company admins manage the integration and API keys. Compliance reviewers handle classifications and customer rights requests. |
| DataGhor FastAPI | localhost:18080/api/v1 | Authenticates company calls, checks policies, persists receipts and decisions, and coordinates Main and Dhaka storage. |
| Helper storefront | localhost:3001 | Provides a searchable synthetic customer directory, a customer privacy page, and a delivery activity view. Its server calls DataGhor. |
| Helper PostgreSQL | Internal Docker network | Stores storefront customers, orders, customer-to-subject links, integration request IDs, and local delivery evidence. Its data and migrations belong to the helper. |

The [DataGhor-helper](../DataGhor-helper/) folder on `main` starts a separate paired instance of this repository. Run `python3 scripts/start-demo.py` from that folder. The standalone stack on 3000 and 8000 has separate data. Reuse Next.js for the helper UI and server routes, with its own database and cookie name. Keep the company key, middleware origin, and configured demo partner ID in server-side settings. With Compose, the helper server reaches FastAPI at **http://api:8000** over the internal network. The browser calls its own storefront server. Company secrets stay outside client bundles, browser storage and request logs. Port separation alone shares cookie scope across the same hostname, so give the helper an independent session and use a server-side integration.

## Who does what

- **Storefront customer** signs in to a synthetic account and sees only that customer's profile and privacy actions. The customer grants or withdraws consent and submits requests for correction, export or erasure.
- **Storefront operator** browses the synthetic directory, saves an order or linked record, and observes delivery attempts. Source enrollment uses the company key. Staff exports, courier deliveries and promotional messages each require their own scoped key.
- **Company admin and compliance reviewer** use the DataGhor dashboard for key management, review decisions, and operational evidence. These are the two roles offered by its local demo selector.
- **Demo courier and test SMS inbox** are receiving systems. They record what arrived and can acknowledge supported changes through their own paths. The helper presents both as system activity.

## Dataset and customer linking

Seed **1,205 deterministic synthetic customers** across a few fictional Bangladeshi locations. Give each a stable storefront customer ID and enough synthetic order and consent scenarios to demonstrate search, filtering and rights requests. Use identifiers and provider destinations reserved for fixtures. Keep one second-tenant fixture for isolation tests. Keep the seed repeatable, and allow a reset scoped to the helper demo data.

Return paginated search results from PostgreSQL and support a direct lookup by storefront customer ID. Include recognizable scenario records past the first page. Persist the mapping from storefront customer ID to DataGhor subject UUID under the tenant and source. Store DataGhor record IDs and operation IDs after submission. Use the external ID for UI navigation, and resolve tenancy and authorization on the server.

DataGhor currently exposes subject UUIDs through the dashboard's list and associates registered demo customers with the demo tenant. A tenant-aware external customer link and a customer authorization handoff are integration work. Establish them before enabling privacy actions for arbitrary seeded rows. Derive the subject for a customer action from the authenticated customer and verified mapping. A company key authenticates company operations. A customer session authorizes that customer's consent and rights requests.

## Implemented middleware calls

These paths are relative to **/api/v1**. The company routes accept the issued Bearer key. Customer routes need a properly scoped customer session or the new handoff described above.

| Action | Current endpoint and result |
| --- | --- |
| Create or update a linked record | POST **/storage-retention/records**, PUT **/storage-retention/records/{record_id}**. A linked write needs a valid subject and approved field input. An update includes the current record version. A write queues Dhaka sync. |
| Read backup status | GET **/storage-retention/records/{record_id}**. Show the returned version and status as pending, failed or synced. Confirm the expected version before presenting it as synced. |
| Tokenize a field | POST **/secure-access/vault/{record_id}** with field, value and purpose. The response returns the token and queues the updated version. Route the configured field through this call without first storing its clear value in the linked Main record. |
| Apply a consent decision | POST **/secure-access/permission-check** with subject ID and purpose. An outbound storefront operation evaluates the decision at dispatch and treats an unavailable check as a pending or denied operation. |
| Request a staff export | POST **/protection/exports** with a staff key. Use **Send masked delivery** or **Request bulk export**. Open the matching case in DataGhor and check the requested count, release decision and key. |
| Send a courier disclosure | POST **/partner-corrections/partners/{partner_id}/disclosures** with request ID, subject ID and purpose. Allowed creates one item in DataGhor's partner inbox. Denied returns a reason. Reusing a request ID with the same input returns the recorded outcome. Use a new request ID for a new send. |
| Read or change customer consent | GET **/catalog-consent/permissions**, PUT **/catalog-consent/permissions/{purpose}**. The DataGhor consent update and receipt commit together. Use home delivery or promotional SMS independently and retrieve the relevant notice version. |
| Submit customer rights requests | Use **/partner-corrections/corrections**, **/catalog-consent/disputes**, **/secure-access/exports**, and **/storage-retention/erasures** with a customer session. Reviewer actions and local notices already live in DataGhor. |

Provision an API key through company approval and a verified Stripe Sandbox payment. Use an explicitly controlled fixture for automated tests. Inspect [the company API guide](../README.md#connect-a-company-app) and [the current API schema](http://localhost:18080/docs) before wiring each request.

## Build and demonstrate in this order

1. **Connect and browse.** Start the helper on port 3001, seed the database and open an identifiable customer past the first results page. Set up one verified customer link and verify that a second tenant cannot use it.
2. **Protect a storefront write.** Save a synthetic delivery profile. Call the linked-record and vault APIs from the helper server, record the resulting ID/version, and display worker-confirmed Dhaka sync. Use a clear pending or failed state during delays and keep enough job state to retry safely. The existing record create and tokenization endpoints require separate calls. Add idempotency or an explicit reconciliation step before automatically retrying ambiguous writes.
3. **Prove consent changes an outcome.** As the customer, grant Home delivery consent in the helper. Trigger a courier disclosure and show one receiving record and the corresponding DataGhor activity. Replay the same request ID and verify the count stays one. Withdraw consent, use a new request ID and show the denial and no new delivery. Test a blocked courier and a revoked key as separate cases. If adding an SMS path, route deliveries to a local test inbox and record its actual result.
4. **Prove rights reach the data owner.** Add the customer-side correction, dispute, PDF/JSON export and deletion screens. Use DataGhor for review. Add authenticated propagation and acknowledgment for the storefront and recipients before claiming their copies changed or were removed. Preview the new source value, the reviewed export contents, and any retained records with their basis and expiry. Keep the VAT and non-VAT hold cases separate.

Connect the helper's read-only PostgreSQL source for the scanner walkthrough. Show scanned and skipped coverage, classification and officer review. Applying reviewed classification rules automatically to helper writes requires a policy integration. Keep Porichoy, external Authority reporting, physical Dhaka hosting and live partner delivery clearly identified as configured, simulated or pending. The [Modules 1 and 2 gap audit](modules-1-2-gap-audit.md) records the remaining coursework requirements and proofs.

## UI and completion checks

Give the helper three simple surfaces. The **Customers** page has search, pagination, a direct customer link, and the selected customer's source and sync status. The **Privacy** page has Bangla and English consent controls and the correction, export and erasure requests available to that customer. The **Delivery activity** page lists the purpose, request ID, policy decision and actual destination or denial. Use the existing DataGhor UI for operator reviews and API activity.

A run is ready to present when the browser can navigate the 1,205-customer dataset, both origins start independently, no key appears in a browser response, and the same customer ID can be traced from a storefront action to the middleware and receiving system. Verify consent withdrawal and partner blocking, retries, wrong-tenant access, revoked keys, sync failure and recovery. Show the full correction and erasure path only once its effects can be verified in the source and relevant receiving store.

Start implementation with the customer mapping, seed and one consent-gated courier action. The helper and its PostgreSQL service are proposed deliverables.
