# Run the classroom with the laptop off

Use Railway for the backend and Vercel for the dashboard and Padma Market. After deployment, the laptop can go offline. The Railway service needs active credits, and sleeping services may take time to wake up. Check [Railway pricing](https://docs.railway.com/pricing/plans) before starting. The deployment command provisions billable resources on the selected account. It does not choose a plan, add a card or set a spending limit.

From the DataGhor directory, sign in to both accounts. You only need to sign in again when a session expires.

```sh
railway login
vercel login
```

Use `python3 scripts/railway_demo.py` to prepare a local copy without publishing. Use `--build` to build the backend locally with Docker. To publish, run the following command after checking the selected workspace and plan.

```sh
python3 scripts/railway_demo.py --publish
```

If you have several workspaces, add `--workspace "your workspace name"`. The script uses the linked project in `.vercel/railway` on subsequent runs. Keep that directory, the project ID in `.vercel/classroom-id` and the private `.env.classroom` file. Keep a secure copy of the secrets. The data cannot be recovered from the encrypted records alone.

The browser prompt on each site takes the username **demo** and the value of `CLASSROOM_PASSWORD`. The DataGhor sign-in page takes **admin** or **reviewer** and their respective `DATAGHOR_ADMIN_PASSWORD` or `DATAGHOR_REVIEWER_PASSWORD`. Use the on-screen verification code. As admin, generate a connection key on Overview, then paste it into Padma Market. The store uses new synthetic data. Your laptop's database and external API credentials stay local.

## Hosting details

A single Railway container runs the API, worker, Redis, helper service, gateway and a PostgreSQL cluster with three databases. Attach a volume at `/data` and route the Railway HTTPS domain to port 8080. Only the gateway listens externally. The gateway exposes `/ready` for a startup check. Both Vercel projects use that domain as their API origin. Redis is temporary, so pending verification codes expire on restart. Persistent records share a volume, including the simulated backup database. This setup is for coursework with synthetic data. It has no independent disaster recovery or guarantee of data residency. Email, Stripe and AI integrations are excluded.

To stop cloud usage, manage the Railway deployment and volume in the Railway dashboard. Stopping local Docker or closing the laptop does not stop Railway charges. Deleting a volume destroys its data.
