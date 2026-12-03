# Features added

These are the workflow enhancements delivered on top of the existing
request → source → award → order → receive → reconcile path. They use real
records and respect the same role permissions.

## 1. Global search

- Endpoint: `GET /api/v1/search?q=…`
- Searches requests, suppliers, RFQs, awards, purchase orders and invoices.
- Each domain is only searched when the caller holds that domain's read
  permission; tenant scoping is unchanged.
- UI: **Search** in the workspace navigation, with a result table that links
  straight to the record.
- Streamlit also has a **Search** page that uses the same endpoint.

## 2. Your queue

- A role-aware action list, not a generic “everything pending” list.
- Shows only work the signed-in role can act on:
  - approvers: requests in review, pending awards, matched invoices;
  - receiving officers: issued or partially received orders;
  - finance: invoices awaiting approval or posting;
  - administrators: the union of those queues.
- The sidebar badge counts only those items. A procurement officer or requester
  does not see an empty, misleading queue.
- Request decisions now require the new `request:decide` permission. Previously
  any reader could call the decision endpoint; only approvers and administrators
  hold it now.

## 3. CSV exports

- Every list page has **Export CSV**: requests, RFQs, awards, purchase orders,
  invoices, suppliers, audit trail, trial balance and ledger entries.
- Exports use the currently visible/filtered rows, quote values correctly and
  guard against spreadsheet formula injection.
- No server endpoint is needed; the browser only exports records the API has
  already authorised for that session.

## 4. Insights

- New **Spend and cycle** page for roles with `analytics:read`.
- All figures are computed from live records:
  - open commitments and posted spend;
  - committed value by supplier;
  - invoice match outcomes;
  - invoices posted by month;
  - award-to-order and invoice-to-post cycle times;
  - blocking match exceptions.
- Empty states are explicit; no forecast, projection or fabricated benchmark is
  shown.

## 5. Streamlit dashboard search

- The read-only ops dashboard now has a **Search** page backed by the same
  permission-aware endpoint, with links back to the workflow.

## Next candidates

These were deliberately not added in this pass because each needs a product
decision or a larger data model change:

- **Budget checks** at request submission and purchase-order commitment.
- **Supplier scorecards** for on-time delivery, quality evidence and price
  variance.
- **Approval delegation / out-of-office** with an auditable hand-off.
- **Comments and mentions** on a record, with notification delivery.
- **Scheduled digests** (email or webhook) for a person's queue.
- **Saved views** and column preferences for high-volume lists.
- **Bulk receiving** and partial-receipt capture from a packing list.
- **Contract repository** with renewal reminders.
