# Padma Market helper

A local synthetic storefront for the sibling DataGhor project. Its PostgreSQL database holds 1,205 customers, orders, tenant-bound links to DataGhor subjects, and courier attempts. The browser calls the helper server, which uses separate company, staff export, courier and SMS keys and a separate scoped customer session for privacy actions.

## Run the local demo

This checkout is the [helper branch](https://github.com/AhnafZ778/DataGhor/tree/helper). If you need the middleware, run the following command from the directory that contains this checkout.

```sh
git clone --branch main --single-branch https://github.com/AhnafZ778/DataGhor.git DataGhor
```

Keep the sibling folders named **DataGhor** and **DataGhor-helper**. Docker and Compose are required.

```sh
python3 scripts/start-demo.py
```

| Open | Purpose |
| --- | --- |
| http://localhost:3001/demo | Live walkthrough |
| http://localhost:3001 | Customer directory and full storefront |
| http://localhost:13000 | Dashboard for this helper's isolated middleware |
| http://localhost:18080/docs | FastAPI for this helper's isolated middleware |

The starter creates a separate Compose project and database volumes for the middleware, records a labeled test entitlement for its seeded synthetic company, and obtains scoped keys through the normal DataGhor issuance endpoint. It sends no payment request to Stripe. The primary DataGhor dashboard and API can keep running on ports 3000 and 8000. The helper and fixture service bind to loopback. Keep the generated **.env** and **.middleware.env** files private.

## Walkthrough

Run `python3 scripts/start-demo.py --check` to check the three paired services. Open **Live walkthrough**, then use the storefront buttons on the left and follow the DataGhor trace on the right.

1. Protect the selected customer record. Watch the middleware link, token status and encrypted backup confirmation.
2. Grant delivery consent and send to the demo courier. Retry the same request to check that the receiving count stays one. Withdraw consent and send a new request to see the denial.
3. Request address correction, export and erasure. Open **Review this customer** for the exact subject. The reviewer remains in DataGhor while the storefront updates automatically.
4. Choose **Use fresh customer** for another round. Previous evidence stays in the paired databases.

### Module 3 · Export protection

With delivery consent active, choose **Send masked delivery** in **Staff export**. Then choose **Request bulk export**. The storefront submits customer references and requests restricted fields for an external destination. DataGhor checks the destination first and releases zero records. **Retry export request** returns the same request ID.

For ordinary courier requests, the **Trace** link in **Courier decisions** opens the same request in the dashboard. For the blocked export, follow the review link and select **Compliance reviewer**. Download the redacted timeline, revoke the staff key, and repeat the bulk request. It now fails authentication. **Send to courier** still works with its own credential while consent remains active. Run `python3 scripts/start-demo.py --no-build` from the helper folder to provision a replacement demo key using the installed images. The previous credential stays revoked.

Open a customer’s privacy preview for the bilingual consent pop-up, the promotional SMS demo inbox, correction notices, and disputes. The helper accepts synthetic National ID or passport images for correction review. The full [faculty walkthrough](https://github.com/AhnafZ778/DataGhor/blob/main/docs/industry-walkthrough.md) includes the official references.

The paired middleware scans a SELECT-only view of the helper source. The starter installs reviewed rules for synthetic identity tokenization and encrypted address backups. Direct updates to an enrolled policy-protected profile are picked up by the worker. The helper worker pulls approved source corrections, erasure, dispute status, and profile and order export jobs through the company API. The demo courier processes its assigned notices and acknowledges after updating its receiving copy. Live SMS, external courier delivery, government reporting and geographic Dhaka deployment require separate integrations. An ambiguous record or tokenization write remains pending reconciliation to avoid creating duplicate protected records. Local sign-in and the synthetic preview are for the loopback demo environment.

## Connect an existing demo instance

Use an approved company with verified Stripe Sandbox entitlement. Configure **DATAGHOR_NETWORK**, **DATAGHOR_API_ORIGIN**, **DATAGHOR_DASHBOARD_ORIGIN**, **DATAGHOR_COMPANY_KEY**, **DATAGHOR_TENANT_ID** and **DATAGHOR_PARTNER_ID** in the helper's private environment. Set random **HELPER_DB_PASSWORD** and **HELPER_SECRET** values, with 64 hexadecimal characters for the helper secret. Start it with `docker compose up --build --wait`. The helper's customer linking uses the selected instance's synthetic enrollment and OTP flow. If the middleware sets **DATAGHOR_SESSION_NAMESPACE**, configure the helper with the same value. Source jobs and backup polling are enabled by default. Set **DATAGHOR_SOURCE** to select the link namespace, which defaults to `padma-market`. Set **HELPER_SCANNER_PASSWORD** in the helper's private environment to set up its read-only scanner login, then configure the DataGhor source DSN for `helper_scanner` and the source view `public.scan_customer_profiles` for the same tenant. The starter sets both automatically.

For lint and TypeScript checks, run `npm ci`, `npm run lint`, and `npm run typecheck`. Use `docker compose stop` to stop just the helper services while retaining the demonstration data.
