# DataGhor

[Run both websites with the laptop off using Railway and Vercel](docs/railway.md)

[Deploy both websites on Vercel](docs/vercel-classroom.md) · [Dashboard only](docs/vercel.md)

[Ahnaf · Show the staff key pause, email and reactivation](docs/staff-alerts.md)

[Import selected Padma customer fields from Prisma Postgres](docs/prisma-source.md) covers the private setup, the two-site demo and how to verify the local copy.

DataGhor checks whether a company may share customer data, records each decision and manages encrypted backups. Use Padma Market to send a request and the DataGhor dashboard to inspect what happened.

[Feature walkthrough](docs/industry-walkthrough.md) · [External APIs](docs/providers.md) · [Team responsibilities](#who-owns-each-part)

## Show the API key connection

From the repository root, run `python3 scripts/present.py` with Docker running. Open [Padma Market](http://localhost:3002) and [DataGhor](http://localhost:14000). Choose **Company admin** in DataGhor, generate a one-time key and paste it in Padma Market. Verify the active customer count in DataGhor. Choose customers and fields before starting synchronization. The [faculty walkthrough](docs/presentation.md) covers the live backup and revocation. This uses separate data from the automatic setup below.

## Run the paired storefront and dashboard

Padma Market, the dashboard and the API are all on `main`. Install Python 3 and Docker with Compose, then start Docker. A new teammate can run these commands from any parent folder.

```sh
git clone https://github.com/AhnafZ778/DataGhor.git
cd DataGhor
python3 DataGhor-helper/scripts/start-demo.py
```

If you already have the repository on `main`, run `git pull --ff-only` in it and use the last command. If you ran the old two-folder demo on this computer, [keep your existing local configuration](DataGhor-helper/README.md#moving-an-existing-demo) before starting it here.

| What you want to see | Where to open the code | Where to run it |
| --- | --- | --- |
| Padma Market, the flow map and the courier | [DataGhor-helper/app/demo](DataGhor-helper/app/demo/) and [the API client](DataGhor-helper/lib/dataghor.ts) | [Live walkthrough](http://localhost:3001/demo) |
| DataGhor dashboard | [frontend/src](frontend/src/) | [Dashboard](http://localhost:13000) |
| API routes and privacy rules | [backend/app/features](backend/app/features/) | [API docs](http://localhost:18080/docs) |

Open this repository in VS Code. The videos show **DataGhor-helper** beside **DataGhor**. Here, expand **DataGhor-helper** inside the repository. All the paths inside it are the same.

Check the running demo with `python3 DataGhor-helper/scripts/start-demo.py --check`. Use **Protect record**, grant delivery consent and send to the courier. Withdraw consent and send a fresh request to compare the two decisions. The [walkthrough guide](docs/industry-walkthrough.md) covers the remaining features.

## Where to put API keys

Open **DataGhor/.env** beside **compose.yaml**. Run `python3 scripts/setup-demo.py` once to generate local secrets or merge older demo files. Keep this file private. Only `.env.example` belongs in Git.

For the standalone demo, paste your own key after the matching equals sign near the top, for example `OPENROUTER_API_KEY=`. Docker does not download provider keys. Re-run the start command after editing.

Other launchers add labeled sections to the same file. For example, the Prisma demo reads `DG_CLOUD__OPENROUTER_API_KEY` and the paired API reads `DG_PAIRED__OPENROUTER_API_KEY`. Each mode keeps its own database credentials and provider settings. Leave generated secrets intact. See [provider setup](docs/providers.md).

## Run the standalone demo

```sh
python3 scripts/setup-demo.py
docker compose up --build --wait
./scripts/check-demo.sh
```

Open [DataGhor](http://localhost:3000). Use **Sign in or register** to choose a unique username for each customer or company account. Usernames are case-insensitive. Several accounts can share one verification email. Sign in with your username and password, then enter the six-digit code. When both demo staff passwords are configured, the staff usernames are `admin` and `reviewer`. Local integration tests exercise the customer, partner, and platform admin fixtures in separate sessions. The two PostgreSQL services have separate volumes. The Dhaka volume represents a local stand-in for the intended storage location.

The overview shows the signed-in role's real sync counts, requests requiring attention, and recent company disclosure decisions. Company admins can open **API keys** directly from this page. See the [storefront setup](DataGhor-helper/README.md) for local demo settings.

## Connect a company app

After company approval and a verified Sandbox payment, issue a key from **Secure access**. Send it from the company server as an `Authorization: Bearer` credential. FastAPI documents the company routes at [localhost:8000/docs](http://localhost:8000/docs).

| Request | Effect |
| --- | --- |
| `POST /api/v1/secure-access/permission-check` | Check the current permission for a subject ID and purpose. |
| `POST /api/v1/storage-retention/records` and `PUT /api/v1/storage-retention/records/{record_id}` | Write a linked record and queue its encrypted Dhaka backup. Read the version and sync status with `GET /api/v1/storage-retention/records/{record_id}`. |
| `POST /api/v1/secure-access/vault/{record_id}` | Tokenize a configured field supplied by the company app and queue the new version for sync. |
| `POST /api/v1/protection/exports` | Use a staff key to submit a request UUID, source, destination, purpose, requested fields and source references. The entire batch passes or fails together. |
| `GET /api/v1/protection/reviews` | Review decisions in the company dashboard session. Filter by `request_id` or `pending=true`. |
| `POST /api/v1/partner-corrections/partners/{partner_id}/disclosures` | Use a courier or SMS key. Submit a subject ID, purpose, and stable request UUID. DataGhor checks current consent and partner status. An allowed request creates a disclosure in the partner inbox. A denied request returns the reason. Both appear in the company's overview. |
| `POST /api/v1/secure-access/vault/{record_id}/resolve` | Resolve a linked token when the subject has granted consent and the vault entry is approved for the requested purpose. |

A general company key cannot release partner data. Issue each disclosure key through `POST /api/v1/secure-access/keys` in the company admin session. Set `export_scope` with `mode` (staff, courier or sms), `source`, `partner_id`, `limit` (one for courier and SMS) and `mask_name`. Padma Market provisions these on startup. See the [paired walkthrough](docs/industry-walkthrough.md) and [paired API schema](http://localhost:18080/docs).

For a disclosure, send `request_id`, `subject_id`, and `purpose` in the JSON body. A retry with the same request ID and parameters returns the original decision. Use a new ID for a new attempt, including after a consent change.

## Who owns each part

| Owner | Backend | Frontend | Module 1 | Module 2 and shared workflow | Module 3 presentation responsibility |
| --- | --- | --- | --- | --- | --- |
| Anik Rahman | [catalog_consent](backend/app/features/catalog_consent/) | [catalog-consent](frontend/src/features/catalog-consent/) | Database scanner and classification, bilingual permissions | Disputed records, registration and OTP | [Consent check](backend/app/features/catalog_consent/export_consent.py). Check consent for every subject before release and demonstrate withdrawal with a new request ID. |
| Ahnaf Zakaria | [storage_retention](backend/app/features/storage_retention/) | [storage-retention](frontend/src/features/storage-retention/) | Dhaka backup, consent receipt chain | Deletion and legal retention, project setup and integration | Review incidents, contain a service or recipient, prepare notices and record external filing. |
| Noshin Anjum Nijhum | [secure_access](backend/app/features/secure_access/) | [secure-access](frontend/src/features/secure-access/) | Token vault, live permission checker | PDF and JSON exports, trade-license approval and API keys | Trace decisions and coverage, export redacted evidence and explain statutory ceilings. |
| Tabassum Islam Masratul | [partner_corrections](backend/app/features/partner_corrections/) | [partner-corrections](frontend/src/features/partner-corrections/) | Partner sharing controls, OpenRouter scan explanations | NID or passport correction and partner notifications, Stripe Sandbox | [Partner check](backend/app/features/partner_corrections/export_policy.py). Enforce scoped partner and export routes, field masking, batch limits and safe retries. |

Start with `router.py` for HTTP entry points and `runtime.py` for each domain's shared service. The [service contracts](backend/app/core/contracts.py), web shell, Compose file, dependencies, and ordered Alembic migrations are shared files. Coordinate changes to those files with Ahnaf and the affected owners. Each teammate opens a short-lived PR directly to `main`, commits their own contribution, and lists the commands and workflow they tested. Integrate from the latest `main` using a linear merge, then retire the merged branch.

## Coursework walkthrough

Use a signed-in synthetic customer for customer steps. The integration tests use local fixtures for partner acknowledgment, the seeded VAT example, and platform onboarding.

1. As Compliance reviewer, scan the synthetic PostgreSQL table in **Catalog & consent**. Confirm or override a classification. Request a Bangla or English explanation. OpenRouter receives generic pattern indicators only. The rules remain available if OpenRouter is unavailable.
2. As Company admin or Compliance reviewer, add a synthetic linked record in **Storage & retention**. Tokenize a field in **Secure access** and watch the corresponding record report **Synced with Dhaka** after the worker writes it.
3. As Customer, grant Home delivery and Promotional SMS separately. Use the **Live permission check** as Compliance reviewer to see the current decisions. Withdraw Promotional SMS as Customer and verify the change and its receipt.
4. Share a customer reference or permitted fields with the demo courier. Block ordinary sharing and try again. Existing correction and deletion notices stay available to the assigned partner.
5. Submit a synthetic NID or passport image and a new name or address. Approve one correction to see the 30-day notice deadline, and acknowledge as Partner. Refuse another with a written reason, then flag it as disputed as Customer.
6. Request a PDF and JSON export as Customer. For linked protected records, release it from the Compliance reviewer's export queue. Request and approve erasure. With the seeded customer fixture, inspect the retained VAT invoice and acknowledge the deletion from the partner inbox.

## Stripe Sandbox

In the private `.env`, configure `STRIPE_SECRET_KEY`, the three `STRIPE_PRICE_*` values, and the `STRIPE_WEBHOOK_SECRET` for the signing endpoint. Set `DATAGHOR_PUBLIC_ORIGIN` if the web app is served on a different origin. Point a Stripe Sandbox event destination or local Stripe CLI listener at `/api/v1/partner-corrections/billing/webhook` on the API. Checkout uses the monthly BDT prices in the requirements. API keys require both trade-license approval and a verified Stripe Sandbox invoice. A return from Checkout leads back to billing status.

## Demo integrations

Evidence images go through file validation, encrypted storage, and manual review in the app. Porichoy OCR, live government submissions, and external partner delivery are outside the configured demo. Notices and acknowledgments are visible in the role-specific inboxes. The officer can record an Authority reference after handling the submission. Demo sign-in uses a local code by default. The [provider viva guide](docs/providers.md) shows how to configure and demonstrate OpenRouter scan explanations and Resend sign-in emails. SMTP over TLS remains available outside demo mode. The privacy and storage workflows are tested with synthetic identities and records.
