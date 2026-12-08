# DataGhor

Coursework app for database classification, consent, Dhaka storage, and customer data rights. The [functional requirements](CSE471Assignment_01-Functional_Requirements%20.docx) define the graded work for Modules 1 and 2.

## Run the demo

```sh
python3 scripts/setup-demo.py
docker compose up --build --wait
./scripts/check-demo.sh
```

Open [DataGhor](http://localhost:3000). The role selector provides synthetic customer, company developer, compliance officer, partner, and system admin accounts. Use **Sign in or register** to try registration and password-plus-OTP separately. The two PostgreSQL services have separate volumes. The Dhaka volume represents a local stand-in for the intended storage location.

## Who owns each part

| Owner | Backend | Frontend | Module 1 | Module 2 and shared workflow |
| --- | --- | --- | --- | --- |
| Anik Rahman | [catalog_consent](backend/app/features/catalog_consent/) | [catalog-consent](frontend/src/features/catalog-consent/) | Database scanner and classification, bilingual permissions | Disputed records, registration and OTP |
| Ahnaf Zakaria | [storage_retention](backend/app/features/storage_retention/) | [storage-retention](frontend/src/features/storage-retention/) | Dhaka backup, consent receipt chain | Deletion and legal retention, project setup and integration |
| Noshin Anjum Nijhum | [secure_access](backend/app/features/secure_access/) | [secure-access](frontend/src/features/secure-access/) | Token vault, live permission checker | PDF and JSON exports, trade-license approval and API keys |
| Tabassum Islam Masratul | [partner_corrections](backend/app/features/partner_corrections/) | [partner-corrections](frontend/src/features/partner-corrections/) | Partner sharing controls, OpenRouter scan explanations | NID or passport correction and partner notifications, Stripe Sandbox |

Start with `router.py` for HTTP entry points and `runtime.py` for each domain's shared service. The [service contracts](backend/app/core/contracts.py), web shell, Compose file, dependencies, and ordered Alembic migrations are shared files. Coordinate changes to those files with Ahnaf and the affected owners. Each teammate opens a short-lived PR directly to `main`, commits their own contribution, and lists the commands and workflow they tested. Integrate from the latest `main` using a linear merge, then retire the merged branch.

## Coursework walkthrough

1. As Compliance officer, scan the synthetic PostgreSQL table in **Catalog & consent**. Confirm or override a classification. Request a Bangla or English explanation. OpenRouter receives generic pattern indicators only. The rules remain available if OpenRouter is unavailable.
2. As Company developer or Compliance officer, add a synthetic linked record in **Storage & retention**. Tokenize a field in **Secure access** and watch the corresponding record report **Synced with Dhaka** after the worker writes it.
3. As Customer, grant Home delivery and Promotional SMS separately. Use the **Live permission check** as Compliance officer to see the current decisions. Withdraw Promotional SMS as Customer and verify the change and its receipt.
4. Share a customer reference or permitted fields with the demo courier. Block ordinary sharing and try again. Existing correction and deletion notices stay available to the assigned partner.
5. Submit a synthetic NID or passport image and a new name or address. Approve one correction to see the 30-day notice deadline, and acknowledge as Partner. Refuse another with a written reason, then flag it as disputed as Customer.
6. Request a PDF and JSON export as Customer. For linked protected records, release it from the Compliance officer's export queue. Request erasure, approve it, and inspect the retained VAT example. Acknowledge the deletion from the partner inbox.

## Stripe Sandbox

In the private `.env`, configure `STRIPE_SECRET_KEY`, the three `STRIPE_PRICE_*` values, and the `STRIPE_WEBHOOK_SECRET` for the signing endpoint. Set `DATAGHOR_PUBLIC_ORIGIN` if the web app is served on a different origin. Point a Stripe Sandbox event destination or local Stripe CLI listener at `/api/v1/partner-corrections/billing/webhook` on the API. Checkout uses the monthly BDT prices in the requirements. API keys require both trade-license approval and a verified Stripe Sandbox invoice. A return from Checkout leads back to billing status.

## Demo integrations

Evidence images go through file validation, encrypted storage, and manual review in the app. Porichoy OCR, live government submissions, and external partner delivery are outside the configured demo. Notices and acknowledgments are visible in the role-specific inboxes. The officer can record an Authority reference after handling the submission. OTPs use a local fixture in demo mode. The server also supports SMTP over TLS when configured. `OPENROUTER_API_KEY` enables live sanitized scan explanations. The privacy and storage workflows are tested with synthetic identities and records.
