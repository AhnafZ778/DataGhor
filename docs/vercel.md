# Deploy DataGhor

Vercel serves the Next.js dashboard. A separate Linux host runs the FastAPI API, worker, Redis and two PostgreSQL databases. Caddy forwards HTTPS requests to the API. The browser sends requests to the dashboard's own `/api/v1` path so the session cookie stays on that domain.

Use synthetic data for this coursework deployment. Both database volumes live on the same host. The second database simulates the Dhaka store and cannot establish physical data residency.

## 1. Choose two addresses

For example, use `dataghor.example.com` for the dashboard and `api.example.com` for the API. Replace both with domains you control. A stable Vercel project URL also works for the dashboard. Point the API hostname at the Docker host and allow inbound TCP 80 and 443 for Caddy. Leave database and Redis ports private.

## 2. Start the API host

Use a fresh checkout on a persistent host with Python 3 and Docker Compose 2.24.4 or later. Run from the repository root.

```sh
python3 scripts/setup-demo.py
```

Open the generated `.env` next to `compose.yaml`. Keep the generated secrets. Edit existing names in place and uncomment the API domain. Use the unprefixed settings, with your own values.

| Setting | Example or source |
| --- | --- |
| DATAGHOR_API_DOMAIN | api.example.com |
| DATAGHOR_PUBLIC_ORIGIN | https://dataghor.example.com |
| DATAGHOR_DEMO_MODE | false |
| DATAGHOR_SECURE_COOKIES | true |
| RESEND_API_KEY | Private sending key from Resend |
| DATAGHOR_RESEND_FROM | Sender on a verified domain |

SMTP with a working sender is also supported. Sign-in requires email delivery. For automatic staff alerts, set `DATAGHOR_ALERT_CHANNEL=resend` and supply `DATAGHOR_ALERT_RESEND_KEY`, `DATAGHOR_ALERT_FROM`, and `DATAGHOR_ALERT_TO`. The [provider guide](providers.md) covers other integrations. Hosted settings use unprefixed names. The local Prisma demo's `DG_CLOUD__` settings stay separate.

```sh
python3 scripts/hosted.py
python3 scripts/hosted.py --start
curl -fsS https://api.example.com/api/v1/health
```

The first command validates the resolved configuration locally. The second builds the backend, migrates both databases, starts the worker and enables automatic TLS. Allow time for DNS and certificate issuance. Look for `available` for main, dhaka and redis. Back up the databases and private settings together before upgrades. Re-run the start command after changing server settings. Keep the same encryption keys.

## 3. Import the frontend in Vercel

1. Import the GitHub repository. Choose **frontend** as the [Root Directory](https://vercel.com/docs/monorepos) and **Next.js** as the framework. Use Node.js 24.x.
2. Under [Environment Variables](https://vercel.com/docs/environment-variables), add **NEXT_API_ORIGIN** with the value `https://api.example.com` for Production. Use only the origin. The [rewrite](https://vercel.com/docs/routing/rewrites) supplies the API path. Keep `.env`, signing keys and provider credentials off Vercel.
3. Set a separate API origin for Preview if enabling previews. Builds fail if the origin is absent or invalid. Deploy again after changing this value.
4. Deploy and attach the dashboard domain. Ensure the API host's `DATAGHOR_PUBLIC_ORIGIN` matches the actual dashboard origin, without a trailing slash. This controls email links and payment returns.

## 4. Check the complete route

```sh
curl -fsS https://dataghor.example.com/api/v1/health
curl -fsS https://dataghor.example.com/api/v1/session/mode
```

Expect all three services available and `{"demo":false}`. Open the dashboard, register a test company, verify the emailed login code, refresh, and sign out. Check the worker with `docker compose -p dataghor-hosted -f compose.yaml -f compose.vercel.yaml ps`.

The hosted configuration disables fixture seeding, role shortcuts, local customer enrollment and Padma demo pairing. Keep using the local launchers for those coursework demonstrations. The optional Padma storefront is a separate app.
