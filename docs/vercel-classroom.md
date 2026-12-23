# Put DataGhor and Padma Market on Vercel

For a class demo, **keep Docker running on this laptop**. Vercel serves both websites. The laptop handles sign-in, the databases, background sync and backups. A [Cloudflare Quick Tunnel](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/) gives the two sites a temporary HTTPS connection to the laptop.

## Publish

Run these commands from the DataGhor folder with Docker, Python 3 and the Vercel CLI installed. Sign in to the Vercel account that should own the two projects.

```sh
vercel login
python3 scripts/vercel_demo.py --publish
```

The script creates or updates two [Vercel projects](https://vercel.com/docs/monorepos) from separate folders in the same repository. It uploads the current website files directly. GitHub pushes and a second repository are unnecessary. It sets the production environment variables through the CLI and prints both addresses. Keep the randomly generated project names in the ignored `.vercel/classroom-id` file to reuse them. Run the publish command again after edits or a laptop restart.

## Open the websites

1. At each browser password prompt, use **demo** and the value of `CLASSROOM_PASSWORD` in the private file `.env.classroom`. Give this password only to trusted classmates. Everyone with it can interact with the synthetic store.
2. In DataGhor, sign in as **admin** with `DATAGHOR_ADMIN_PASSWORD` or **reviewer** with `DATAGHOR_REVIEWER_PASSWORD` from that same file. The verification code appears on screen.
3. As admin, open Overview. If disconnected, generate a connection key and paste it into Padma Market. Use the dashboard to select customers and fields or revoke access. Browser sessions are separate between the two websites.
4. Register customers after pairing. Customers and companies can reuse one inbox with different usernames.

## Stop

```sh
python3 scripts/vercel_demo.py --stop
```

This closes the tunnel and stops the dedicated containers. The Vercel projects and database volumes remain. The websites need the laptop online to work. If the temporary address changes, run the publish command again. Remove the projects in Vercel when you no longer need them.

## What gets deployed

| Project folder | Production environment variables |
| --- | --- |
| `frontend` | `NEXT_API_ORIGIN`, `NEXT_PUBLIC_HELPER_ORIGIN`, `CLASSROOM_PASSWORD` |
| `DataGhor-helper` | `NEXT_API_ORIGIN`, `CLASSROOM_PASSWORD` |

Each folder has its own Next.js configuration and Vercel build. The dashboard forwards `/api/v1` requests to FastAPI. Padma forwards `/api` to the persistent helper service under `/padma/api`. Both websites and the gateway check the classroom password. Only the gateway binds a host port, on loopback. The script sends the classroom password as a [sensitive Vercel variable](https://vercel.com/docs/environment-variables/sensitive-environment-variables) using standard input. Keep all other credentials off Vercel.

The classroom uses fresh keys, synthetic PostgreSQL data, a 30-day sandbox subscription fixture renewed on startup, and on-screen verification. Your existing Prisma database, Stripe, AI and email providers stay separate. External alerts are disabled by default. Use synthetic data only. The dedicated backup database is on the same machine. This is a temporary demo with no guarantee of uptime.

Run `python3 scripts/vercel_demo.py` without flags to validate and prepare locally without publishing. For permanent hosting, provide a Docker server with a DNS name, allow ports 80 and 443, and run the following on that server from the same codebase with your own addresses.

```sh
python3 scripts/classroom.py --start --api https://api.yourschool.edu --dashboard https://your-dashboard.vercel.app --helper https://your-shop.vercel.app
```

For this permanent alternative, import the two project folders in Vercel and set the variables in the table manually. Use the server API origin, the helper's actual URL and the password from the server's `.env.classroom`. Use HTTPS origins without trailing slashes. Redeploy both projects after changes. The [dashboard-only setup](vercel.md) disables the coursework features and pairing.
