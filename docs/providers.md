# Three external APIs for the DataGhor viva

Use the paired demo on ports **3001** and **13000**. The integrations are optional. Count a live call only after you see the result below. The course rubric determines whether the Supabase Data API qualifies.

## “Where is the API call?”

| What to click | What the server calls | What to point at |
| --- | --- | --- |
| In [DataGhor](http://localhost:13000), choose **Compliance reviewer**. Open [Catalog & consent](http://localhost:13000/catalog-consent) → **Scan connected database** → **Explain finding**. | **OpenRouter** receives generic indicators like `nid_candidate` at `POST /api/v1/chat/completions`. | The explanation starts with **OpenRouter**. **Rules** means DataGhor answered locally. Show the [button](../frontend/src/features/catalog-consent/workspace.tsx#L78) and [server call](../backend/app/features/partner_corrections/router.py#L357). |
| In [Padma Market](http://localhost:3001/demo), choose **Protect record** → **Continue to delivery** → **Grant delivery consent** → **Send to courier**. | **Supabase** receives a hash of the company and partner IDs at `GET /rest/v1/dataghor_destinations`. | Keep DataGhor signed in as **Compliance reviewer**. Open **API evidence**, then **Trace**. Match the request ID in DataGhor. Show the [courier check](../backend/app/features/partner_corrections/router.py#L201), [staff check](../backend/app/features/incidents.py#L79) and [server call](../backend/app/features/integration/destinations.py#L22). |
| On [Sign in](http://localhost:13000/sign-in), register a customer using your configured inbox and synthetic profile details. Sign in with that address and choose **Continue to verification**. | **Resend** receives the recipient address and one-time code at `POST /emails`. | Show the email prompt and delivery status. Enter the code privately. Show the [login request](../frontend/src/app/sign-in/page.tsx#L44), [delivery choice](../backend/app/features/catalog_consent/identity.py#L159) and [server call](../backend/app/features/catalog_consent/otp.py#L20). |

Browser Network shows the browser's call to your app. The external call runs in FastAPI. For stronger evidence, match the time of the action to the provider's activity or request log. Hide credentials, cookies, inbox contents and sign-in codes.

## “Can you prove it stops data?”

Keep consent on. In the demo Supabase table, set the seeded row's `enabled` to false. Under **Delivery options and consent notice**, click **Send to courier** again. Point to **Blocked**, **No disclosure created** and the empty fields list. Restore `enabled` to true and send a fresh request. **Retry same request** returns the saved decision, so it cannot prove a policy change.

DataGhor checks request scope, partner status and consent locally. It can reject a request before contacting Supabase. When enabled, the extra check applies to staff exports, courier and promotional SMS disclosures, partner reads and correction notices. An outage blocks new releases and partner reads. Corrections wait while deletion instructions can still pass through.

Padma Market still stores its records in PostgreSQL. DataGhor controls traffic that goes through those routes. Direct database access, unrelated routes and previously downloaded copies are outside that boundary. The public Supabase table contains only enabled destination tags visible to anonymous readers. A hash of known IDs can be recomputed. Keep all customer information out of it.

## Enable one service at a time

Run the [paired demo setup](../README.md#run-the-paired-storefront-and-dashboard) first. Run these commands in the **DataGhor** directory, in a private terminal. Each prompt hides the key. The script changes only the chosen provider in the ignored `DataGhor-helper/.middleware.env` file. It makes no external calls.

* **OpenRouter** — Revoke any exposed key in [OpenRouter keys](https://openrouter.ai/settings/keys). Create a replacement with a spending limit. Run `python3 scripts/configure-providers.py openrouter`. An explanation can use paid credits.
* **Resend** — Revoke any exposed key in [Resend keys](https://resend.com/api-keys). Use a sending-only key, a [verified sender domain](https://resend.com/docs/dashboard/domains/introduction) and an inbox you control. Run `python3 scripts/configure-providers.py resend`. In demo mode only the chosen account gets real email. Other accounts keep the local code. Outside demo mode, a configured Resend account handles all sign-ins.
* **Supabase** — Use a dedicated demo project with the Data API enabled for the public schema. In the SQL editor, review and run [the setup SQL](../scripts/supabase-destinations.sql) once. It creates a table, limits anonymous access to reading approved rows, and approves the seeded demo company and courier. Run `python3 scripts/configure-providers.py supabase`. Enter the HTTPS project URL and [publishable key](https://supabase.com/docs/guides/getting-started/api-keys). Keep secret and service-role keys out of this demo.

Apply the changes to the paired demo from **DataGhor**. Rebuild the helper once for the new block messages.

```sh
docker compose -p dataghor-helper-middleware --env-file DataGhor-helper/.middleware.env up -d --no-deps --build --wait api
(cd DataGhor-helper && docker compose up -d --no-deps --build --wait web && python3 scripts/start-demo.py --check)
```

To remove a provider locally, append `--disable` to its setup command and recreate the API. Disabling Supabase removes the extra check. The original local rules stay in force. Removing a local key does not revoke it on the provider's website.

The standalone port 3000 demo uses a separate `.env`. For that demo only, append `--standalone` and apply with `docker compose up -d --no-deps --build --wait api`.
