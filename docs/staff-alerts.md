# Ahnaf · Module 3, Feature 2 · Automatic API Key Pause & Email Alert

> DataGhor blocks each unauthorized bulk export. After four blocked attempts with the same staff key, it pauses API access for the paired store and emails the administrator. The administrator can review the case and turn the key back on.

## Show it in class

1. Open [DataGhor](http://localhost:14002) and [Padma Market](http://localhost:3004). In DataGhor choose **Continue as company admin → Generate connection key → Copy key**. Paste the code in Padma and click **Connect to DataGhor**. Skip this step if the sites are connected.
2. In Padma choose **Staff export demo**. Click **Request bulk export**. Point to **No records released**. The first request is already blocked.
3. Press **Request bulk export** three more times, waiting for each result. The fourth block freezes the company, staff, courier and SMS credentials. Open **Customers** and show that **Add demo customer** and delivery controls are disabled.
4. On DataGhor Overview choose **Open case in DataGhor**. Show the number requested and the zero released. Open the warning in the administrator’s mailbox. The dashboard alone cannot restore the key.
5. If safe, click **Reactivate key** in the email on the demo computer. DataGhor restores access in the signed-in admin tab. If asked, choose **Continue as company admin**. In Padma try the same export once more. The key works, the unauthorized export is still blocked and the count starts at one.

The connection code pairs the shop once. The staff key is separate. No profile import or role change is required. The counter follows the staff key across customers and restarts. Replaying a request ID adds nothing. A request while paused is rejected without another alert. After reactivation, four new blocked attempts trigger a new pause and email.

## Rehearse without emailing anyone

Run `python3 scripts/import_padma.py --local` in the repository root. Use [local DataGhor](http://localhost:14001), [local Padma](http://localhost:3003) and the [local inbox](http://localhost:8024). The **Open demo inbox** link appears in the case after SMTP accepts the message. The classroom video uses its own isolated copy of this setup.

## Administrator email

In the [Prisma presentation](prisma-source.md), alerts go to the configured administrator through [Resend](https://resend.com/docs/api-reference/emails/send-email). Until configured, email stays in the [demo inbox](http://localhost:8025). The case distinguishes queueing, provider acceptance and delivery failure. Check the actual mailbox to confirm arrival. This setup uses localhost links, so open the link on the demo computer.

To set up or replace the staff alert sender, run the commands below from the repository root. Enter credentials only at the private prompt. For personal testing press Enter for the [Resend test sender](https://resend.com/docs/knowledge-base/403-error-resend-dev-domain) and use your Resend account address. Other recipients need a verified sending domain.

```sh
python3 scripts/configure-providers.py staff-alerts && python3 scripts/import_padma.py --prisma --no-build
```

Omit `--no-build` the first time after a code change. To switch back, add `--disable` immediately after `staff-alerts`.

## If asked where this happens

- [Staff export](../backend/app/features/incidents.py) checks each request. The shop submits customer references and requested field names. The unapproved outside destination gets no records.
- [Pause and email](../backend/app/features/export_alerts.py) counts new policy denials involving multiple customers. Local PostgreSQL stores the count and current pause on the staff key, the case in `export_reviews` and one email job per pause in `export_alerts`. Customer profiles stay in the source unless selected for import.
- [The worker](../backend/app/manage.py) retries mail separately. A failed email leaves the key paused. Each email has a single-use button that expires after 30 minutes. The signed-in admin browser submits its proof to DataGhor. A plain GET cannot restore access. After one minute the admin can request a new email in the case. This invalidates the old button. An old link cannot restore a later pause or a permanently revoked key.
