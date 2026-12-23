# Three external APIs for the DataGhor viva

Use the paired demo on ports **3001** and **13000**. The integrations are optional. Count a live call only after you see the result below.

## “Where is the API call?”

| What to click | What the server calls | What to point at |
| --- | --- | --- |
| In [DataGhor](http://localhost:13000), choose **Compliance reviewer**. Open [Catalog & consent](http://localhost:13000/catalog-consent) → **Scan connected database** → **Explain finding**. | **OpenRouter** receives generic indicators like `nid_candidate` at `POST /api/v1/chat/completions`. | The explanation starts with **OpenRouter**. **Rules** means DataGhor answered locally. Show the [button](../frontend/src/features/catalog-consent/workspace.tsx#L78) and [server call](../backend/app/features/partner_corrections/router.py#L361). |
| In [Padma Market](http://localhost:3004), send a delivery to the courier. | **Prisma REST API** is asked whether an entry named from a hash of the company and partner IDs exists, at `GET /v1/projects/{project}/variable-groups/dataghor-destinations/variables/{key}`. | Open the request in DataGhor and point to **Partner sharing check**. Show the [server call](../backend/app/features/integration/destinations.py). |
| On [Sign in](http://localhost:13000/sign-in), register a customer using your configured inbox and synthetic profile details. Sign in with that address and choose **Continue to verification**. | **Resend** receives the recipient address and one-time code at `POST /emails`. | Show the email prompt and delivery status. Enter the code privately. Show the [login request](../frontend/src/app/sign-in/page.tsx#L44), [delivery choice](../backend/app/features/catalog_consent/identity.py#L159) and [server call](../backend/app/features/catalog_consent/otp.py#L20). |

Browser Network shows the browser's call to your app. The external call runs in FastAPI. For stronger evidence, match the time of the action to the provider's activity or request log. Hide credentials, cookies, inbox contents and sign-in codes.

## “Can you prove it stops data?”

Keep consent on. In DataGhor's **Partners & corrections**, pause the demo courier. In Padma Market click **Send to courier**. Open the request in DataGhor. **Partner sharing check** shows **Blocked** and **Customer consent check** shows **Not checked**. Resume sharing, withdraw delivery consent and send a fresh request. Now the partner check shows **Passed** and the consent check shows **Blocked**. **Retry same request** returns the saved decision, so it cannot prove a policy change.

The [consent check](../backend/app/features/catalog_consent/export_consent.py) and the [partner check](../backend/app/features/partner_corrections/export_policy.py) are separate. Both run inside DataGhor.

DataGhor controls traffic that goes through those routes. Direct database access, unrelated routes and previously downloaded copies are outside that boundary.

## Prisma recipient list

Set `PRISMA_SERVICE_TOKEN`, `DATAGHOR_PRISMA_PROJECT_ID` and `DATAGHOR_PRISMA_DESTINATIONS=true` in the ignored `.env.dg-cloud`. Then, from **DataGhor**:

```sh
python3 scripts/prisma_destinations.py approve
python3 scripts/prisma_destinations.py remove   # the next new request is blocked
python3 scripts/prisma_destinations.py status
```

The list is kept in a Prisma variable group that no deployment receives. It is an approval list, not a database query. A service token can also manage the account, so keep it on the server and give it an expiry date.

## Enable one service at a time

Run the [paired demo setup](../README.md#run-the-paired-storefront-and-dashboard) first. Run these commands in the **DataGhor** directory, in a private terminal. Each prompt hides the key. The script changes only the chosen provider in the ignored `DataGhor-helper/.middleware.env` file. It makes no external calls.

* **OpenRouter** — Revoke any exposed key in [OpenRouter keys](https://openrouter.ai/settings/keys). Create a replacement with a spending limit. Run `python3 scripts/configure-providers.py openrouter`. An explanation can use paid credits.
* **Resend** — Revoke any exposed key in [Resend keys](https://resend.com/api-keys). Use a sending-only key, a [verified sender domain](https://resend.com/docs/dashboard/domains/introduction) and an inbox you control. Run `python3 scripts/configure-providers.py resend`. In demo mode only the chosen account gets real email. Other accounts keep the local code. Outside demo mode, a configured Resend account handles all sign-ins.

Apply the changes to the paired demo from **DataGhor**. Rebuild the helper once after a code change.

```sh
docker compose -p dataghor-helper-middleware --env-file DataGhor-helper/.middleware.env up -d --no-deps --build --wait api
(cd DataGhor-helper && docker compose up -d --no-deps --build --wait web && python3 scripts/start-demo.py --check)
```

To remove a provider locally, append `--disable` to its setup command and recreate the API. Removing a local key does not revoke it on the provider's website.

The standalone port 3000 demo uses a separate `.env`. For that demo only, append `--standalone` and apply with `docker compose up -d --no-deps --build --wait api`.
