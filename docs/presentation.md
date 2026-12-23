# Connect Padma Market in front of the faculty

For a live Prisma Postgres source, follow [Import selected Padma customer fields from Prisma Postgres](prisma-source.md). The steps below use the original local store.

Run `python3 scripts/present.py` once from the repository root to build the images. Run `python3 scripts/present.py --stop` to stop them. For a faster start in class, run `python3 scripts/present.py --no-build`. Rebuild after changing code. The first launch creates the local demo accounts and sample data. Starting alone does not connect the store.

This presentation uses separate Docker projects, volumes, credentials and browser sessions. The regular automatic walkthrough on ports 3001 and 13000 is still available. Keep the ignored `.env.presentation` private. Only use the synthetic local demo on a trusted machine. The role selector and test entitlement simulate an approved company.

## How does DataGhor know the count?

> The key proves that this store is allowed to connect. We also gave DataGhor a separate read-only connection to a list that Padma Market prepared. Each row represents one active customer. DataGhor counts the rows, so if I add one customer and refresh, the number goes up by one. I choose which records to back up in a separate step.

If the faculty asks whether pasting a key into any website would work, say **no**. The website needs a connector and permission to read a particular data source. Here [Padma Market's database setup](../DataGhor-helper/lib/db.ts) creates `public.scan_customer_profiles` and grants the scanner permission to read it. The [pairing endpoint](../backend/app/features/integration/pairing.py) verifies both the one-time key and the previously configured store server. The [inventory query](../backend/app/features/integration/inventory.py) runs `COUNT(*)` and reads the active customer numbers for selection. Orders and erased customers are outside this view.

**Found** is the last successful count, shown with its Dhaka time. **Selected** is what the admin has authorized. **Confirmed** means the local backup database has acknowledged a copy of the current version for this selection. The number is a count of customers, not a storage size. The [field scanner](../backend/app/features/catalog_consent/scanner.py) separately samples up to 24 rows to identify sensitive fields. Discovery reads the sample and saves the customer ID list and classification results. It creates zero customer backups.

## What to click

1. Open [Padma Market](http://localhost:3002). Show **Synthetic customers**. A fresh store starts with 1,205. Search for **PM-1204** and select that row.
2. Open [DataGhor](http://localhost:14000) in another tab. Choose **Continue as company admin**, **Generate connection key**, then **Copy key**.
3. Back in Padma Market, paste the key and click **Connect to DataGhor**. Switch to DataGhor. Point to **Padma Market connected**, match the active customer count with the store and expand **How was this counted?** The backup still says **Awaiting selection**.
4. Prove it live. Click **Add demo customer** in Padma Market. Click **Refresh count** in DataGhor. Both totals should rise by one. The source changed before you started a backup.
5. Keep **Selected customers**. Check that only **PM-1204** is selected. Keep full name and address for delivery. Leave national ID checked to demonstrate tokenization. Click **Start synchronization**. Wait for **1 of 1 confirmed** and match the ID and backup version in both tabs. **View backups** opens the storage page.
6. In Padma Market choose **Follow this customer**. Open **Courier delivery**, grant delivery consent, then send. Withdraw consent and send a new request. Compare the two decisions and the courier inbox. Replaying the earlier request ID repeats that decision.
7. In DataGhor use **Change selection** to demonstrate the other options below. When finished, **Revoke connection** stops new requests under the four issued credentials. Reconnecting requires a fresh key. Restarting preserves previous records and backups.

## What if the faculty asks about migration?

| Choice | What the system does |
| --- | --- |
| Selected customers | Search for IDs and choose the fields. Only those customers enter the sync. |
| All customers | Back up the selected fields for every active customer, including customers added later. The original records stay in Padma Market. |
| New customers only | Click **Watch new customers**. DataGhor remembers the IDs present at that moment and skips them. Add a customer in Padma Market and refresh to see the first new copy. |

The [store worker](../DataGhor-helper/lib/selection.ts) sends up to 40 records per batch. [DataGhor checks each batch](../backend/app/features/integration/selection.py) against the current selection. The worker checks for source updates while the sync is running. **Pause sync** stops new batches. Queued backups may finish. **Resume sync** continues the same selection. Changing the selection leaves previous copies outside the new scope in place.

The key is single-use and expires in ten minutes. Choose **Replace key** to invalidate a lost key. If the exchange was interrupted and only DataGhor shows a connection, revoke it and reconnect. When a count fails, check the store and choose **Refresh count**. When a batch fails, check the connection and use **Retry sync**.

## Choose an account for erasure

1. In DataGhor open **Storage & retention → Account erasure → Choose account** as the demo company admin or compliance reviewer. Search by customer number or name. Select the exact PM number. If a name was omitted from synchronization, search by ID.
2. Check the number on **Request erasure for PM-…**. **Change account** switches customers. **Cancel** leaves the account untouched. Submitting sends one request for review.
3. An admin can choose **Open reviewer session** for a Padma request. As the compliance reviewer, open **Review request** and check the account again. Approval can permanently erase the selected records. For a practice run that keeps the records, stop before approval or refuse the request with a reason.
4. In Padma Market’s **Live walkthrough → Account erasure**, use **Choose account** to match the same customer. After approval, keep both services connected while the store acknowledges the change. Check for **Verified** in DataGhor. Approved retention exceptions can preserve certain records.

The account selector in DataGhor is for synthetic demo accounts. A customer signing in normally can only request erasure for their own account.

## What you can claim

> The store keeps its existing database. Our connector applies selected protection policies, queues an encrypted local backup and checks permission on the sharing routes we integrated. We can demonstrate those decisions with a customer number and version.

A separate PostgreSQL database represents the local store. The application cannot prove geographic residency, intercept unrelated transfers or certify legal compliance.

[Section 29 of Bangladesh's Personal Data Protection Act, 2026](https://bdlaws.minlaw.gov.bd/act-1692/section-57295.html) addresses classification and cross-border transfer conditions. It does not impose a blanket local-copy obligation for all cloud records. Present the local copy as an engineering safeguard. Assess applicable rules, destinations and legal obligations separately for any real deployment.
