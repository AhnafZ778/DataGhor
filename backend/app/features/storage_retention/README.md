# Storage and retention

Run the shared Compose demo, then open `/storage-retention`. The role selector uses synthetic local accounts.

1. As compliance officer or company developer, add a synthetic restricted record. The worker acknowledges the version after committing the encrypted write in the separate Dhaka database.
2. As customer, record a demo grant and withdrawal. As officer, verify the receipt chain. These demo actions append receipts. The customer consent manager calls `append_consent_receipt(session, change)` in its grant or withdrawal transaction.
3. As customer, request erasure. As officer, review and approve it. Check that the eligible linked record disappears and the seeded VAT invoice enters the restricted archive. As demo partner, acknowledge the deletion notice to complete the displayed workflow.

Applicable VAT invoices use the five-year example from the requirements. The demo retains eligible invoices through five full fiscal years after the invoice’s fiscal year and extends documented holds until an officer releases them. The receipt chain provides consent evidence. The separate processing register stores versioned processing activities and their recorded policies. The paired demo verifies acknowledgment from its enrolled storefront and demo courier. Independent evidence is needed for other recipients. See the [current claims review](../../../../docs/modules-1-2-claim-review.md).

## Integration boundaries

- The versioned linked record and outbox are owned by this feature. The shared enqueue adapter accepts only a matching record and version. Tokenized fields carry only the reference in the main database and encrypted backup.
- Erasure approval places a barrier on the subject before processing. Other feature writers must honor it under the shared subject lock. The production path waits for registered cleanup callbacks for consent, secure access and partner corrections. Vault purging and partner notice operations remain with their owners and must tolerate repeats keyed by the action ID.
- Recipients are captured before feature cleanup can erase disclosure history. Notice jobs are then queued in the same main database transaction. Partner notice acknowledgment is separate from erasure in our stores. Each pending acknowledgment is polled fairly and a failed provider read can retry.
- Main and Dhaka migrations can be applied on their independent histories using `python -m app.manage migrate`. Run the storage tests with `./scripts/check-demo.sh`. Compose runs them against disposable schemas in both databases.
