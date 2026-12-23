# Import selected Padma customer fields from Prisma Postgres

**What to say to the faculty**

> The one-time key pairs Padma Market with DataGhor. We set up a separate database connection beforehand. DataGhor’s code only reads an approved view with one row per active customer, in read-only transactions. DataGhor uses that view to count customers and list IDs and column names. I choose which customers and fields to import. Watch what changes in the local database when I choose only City.

| Where | What lives there |
| --- | --- |
| Padma Market on Prisma Postgres | Active synthetic customers and their orders in the private `padma_source` schema. Padma continues to read and write here. |
| DataGhor before approval | Connection details, count, active customer IDs, column metadata and classification results. No customer profiles are imported by pairing. |
| DataGhor after approval | Selected profile values, customer references, revision numbers and sync state in the local main PostgreSQL database. The worker writes an encrypted backup to a separate local PostgreSQL database. |

## Set up once

Use Docker with Compose, Python 3 and the backend dependencies. If needed, run `(cd backend && uv sync --frozen)`. Start in the DataGhor repository root. Use synthetic data only.

1. Start the original presentation with `python3 scripts/present.py` if it is stopped. The installer takes a snapshot from its Padma database. Check that it contains only synthetic data. Erased customers, earlier pairings, sessions and delivery history are excluded.
2. In [Prisma Console](https://console.prisma.io), open the dedicated Prisma Postgres database. Create **two connection strings**, one named for Padma Market and one for DataGhor. Leave **Connection pooling** off so the host is `db.prisma.io`. See [Prisma connection strings](https://www.prisma.io/docs/postgres/database/connecting-to-your-database).
3. In a private local terminal run `python3 scripts/import_padma.py --prisma`. Paste each connection string at its hidden prompt. Do not paste one into the browser or chat. This command creates a private schema, copies the active synthetic customers and their orders to Prisma Postgres, compares the rows in one transaction, then starts both sites. The original presentation stays separate.
4. Open [DataGhor](http://localhost:14002) and [Padma Market](http://localhost:3004). Check the source label **Prisma Postgres**. These two sites share the new setup. Keep the old tabs on ports 14000 and 3002 separate.

To rehearse without cloud access, use `python3 scripts/import_padma.py --local`. Open [local DataGhor](http://localhost:14001) and [local Padma](http://localhost:3003). The same schema runs on an isolated PostgreSQL server in Docker. Its label says **Local PostgreSQL rehearsal**.

### If the connection fails

The installer displays separate messages for certificate, hostname, network and login errors. A certificate failure happens before password verification. If the login is rejected, create a new connection string in Prisma Console. The pooled host `pooled.db.prisma.io` is refused because the store sets its schema once per connection.

Prisma Postgres uses a publicly trusted certificate. The installer, DataGhor and Padma all check the certificate and hostname, so there is no certificate file to maintain.

### What the database does and does not enforce

Prisma Postgres [does not support custom database roles](https://www.prisma.io/docs/postgres/faq). Both connection strings have full access to this database. DataGhor's own code limits it to the approved view and opens each read as a read-only transaction. The database itself would not stop that login from reading orders. The local rehearsal still uses two restricted logins and does enforce this.

## Demonstrate one import

1. Show the customer count in Padma. In DataGhor select **Continue as company admin**, then **Generate connection key** and **Copy key**. Paste that one-time key in Padma and click **Connect to DataGhor**.
2. Return to DataGhor. Expand **How was this counted?** Compare the active count and the five supported headings. Before pressing Import, run the local query below. A fresh installation has zero profile records.
3. Optionally click **Add demo customer** in Padma and **Refresh count** in DataGhor. The total should increase by one. This demonstrates a real database query.
4. Keep **Selected customers**, choose one active ID and check **City** only. Check the included and skipped field lists. **All customers** includes future customers. **New customers only** skips everyone present when you start.
5. Click **Import and keep in sync**. Wait for **Local backup confirmed**. Match the customer number and version in Padma. Run the local queries again. For a fresh single-customer import, the only profile field should be `city`. The backup should have a nonzero byte count.
6. Try **Pause sync**, **Resume sync** or **Change selection**. Changing the field list replaces the current profile for the selected customers on the next sync. Customers removed from scope keep previous copies. **Revoke connection** stops further imports through that pairing. Use the erasure workflow for deletion.

### Verify the source in Prisma Console

```sql
SELECT count(*) AS active_customers FROM padma_source.customers WHERE erased_at IS NULL;
SELECT count(*) AS orders FROM padma_source.orders;
SELECT count(*) AS visible_customers FROM padma_source.scan_customer_profiles;
```

The two customer counts should match. Orders stay in Padma. DataGhor queries only the view, never the underlying customers or orders tables. The view exposes two tracking columns and up to five selectable profile columns. Selection is enforced by the DataGhor server. There is no automatic access to other databases or arbitrary tables.

### Verify the local copy in a terminal

For the local rehearsal, substitute `dg-import` for `dg-cloud` in both commands.

```sh
docker exec dg-cloud-main-db-1 psql -U dataghor -c "SELECT label, version, jsonb_object_keys(values::jsonb) AS field FROM storage_records ORDER BY label, field"
docker exec dg-cloud-dhaka-db-1 psql -U dataghor -c "SELECT version, octet_length(ciphertext) AS encrypted_bytes FROM storage_encrypted_backups"
```

The main database can hold readable selected values. The demo national ID is generated from the source ID and replaced with a token in the local profile. Backup encryption applies to the separate backup. Both local databases run on one computer. This demonstrates selective copying and backup controls. Legal compliance and physical data residency need separate verification.

## Follow the implementation

- [Installer](../scripts/import_padma.py) and [schema](../scripts/padma-source.sql) create the store tables and the approved view. The local rehearsal also applies [restricted logins](../scripts/padma-roles.sql). Prisma Postgres serves PostgreSQL over TLS. This integration uses direct database connections, not the Prisma ORM.
- [Exchange](../backend/app/features/integration/pairing.py) validates the one-time key and the installed Padma server. [Discovery](../backend/app/features/integration/inventory.py) counts rows, reads IDs and inspects headings. [Classification](../backend/app/features/catalog_consent/scanner.py) uses metadata only for this view.
- [Selection screen](../frontend/src/app/store-sync.tsx) submits the chosen scope and columns. [Sync endpoints](../backend/app/features/integration/selection.py) validate the company, active connection, selection and run. Padma reports changed IDs to `/api/v1/integration/padma/sync/batch` in groups of up to 40. [The reader](../backend/app/features/integration/padma_source.py) fetches the approved columns directly from the view for those IDs. The local worker confirms the backup separately.

## Restart or recover

Repeat the setup command with `--no-build` after a successful build. Restarting reuses the data and pairing. Use `--stop` with the same mode to stop the sites. The hosted schema and Docker volumes remain in place.

Keep the generated `.env.dg-cloud` or `.env.dg-import` confidential. It holds runtime credentials and local encryption keys. If setup stops midway, keep any matching `.pending` file and rerun the original command with the same connection strings. The installer checks its installation fingerprint before recovering a committed migration. It refuses to adopt an unrelated schema. If access fails, check the connection string, database status and network access. The hosted mode has no automatic local fallback.
