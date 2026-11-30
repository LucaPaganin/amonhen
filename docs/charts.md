# Grafici

Part of what `CLAUDE.md` says before changing code. A rule that changes changes here, in the same change as the code.

Desiderata 5.21. One screen under *Gestione* builds a series from choices and
draws it; the arithmetic is not new, and that is the point — a chart that
computed its own spending would eventually disagree with the burn above it.

## The four metrics and where they come from

|Metric|What it sums|Function|
|---|---|---|
|`spending`|The category postings of `SPENDING_SQL` — net of refunds, contributions included (they take the expenses down), read positive|`services/charts._spending`|
|`income`|`t.amount > 0` on a real account, skipping any transaction with a virtual posting (a transfer leg) or a non-income category posting (a refund)|`services/charts._income`|
|`net`|income − spending, bucket by bucket|`services/charts._net`|
|`liquidity`|`net_worth_series` — the last balance a bank declared, carried forward|`services/charts._liquidity`|

The first three mirror `metrics.monthly_flows` on purpose. If `SPENDING_SQL` or
the income query changes, this module changes with it or the two screens tell
different numbers about the same money. A test compares the spending chart's
months against `monthly_flows` on the same period.

Two details that are easy to get wrong:

- **The spending sign is positive.** Category postings are positive when money
  leaves the real account. `net` therefore subtracts, and the screen's *Spese*
  series reads like the dashboard's *Uscite* column.
- **The payer is `t.account_id`, not a join on every real posting.** A transfer's
  category side lives on the clearing or a virtual account, so it never reaches
  this query; a split has several category postings and one real side, and the
  join stays one row per posting.

## Buckets

- `month` → `YYYY-MM`, `week` → the Monday's ISO date, `day` → the ISO date.
- The series starts at `start` **or at the ledger's first movement**, whichever
  is later: a month nobody covered is not a month of zero. `covered.first` says
  which it was, and the screen prints it.
- The series ends at `end` **or today**: a chart cannot show a month that has not
  happened.
- Empty buckets inside the range are zeros for spending, income and net, and
  `null` for liquidity — a balance nobody observed is not zero.

## Series and the collapse

`MAX_SERIES = 8`. By absolute total, the heaviest eight keep their own name and
the rest are summed into `Altre N` (grey in the chart, because it is not a
thing). `collapsed` says how many were folded in, and the screen prints it.

A tag grouping is **not a partition**: a movement with two tags counts in both
series, so the series sum to more than the period's total. The response says
`overlapping: true` and the screen says it in words.

## Allowed lenses

`ALLOWED_GROUPINGS` in `services/charts.py` is the single list. `income` has no
category lens (a category does not describe money coming in) and `net` /
`liquidity` have none at all. A request outside the list is a 422, and the screen
never offers one.

Filters follow the same idea, and the backend applies all of them:
`accounts` narrows everything of an account, `categories` and `tags` only the
spending. `_income` ignores category and tag filters on purpose — the same
contract the dashboard's charts have.

## Saved views

`chart_views(id, name UNIQUE, spec JSON, created_at)`, in `SCHEMA` (a table a new
install gets and an existing ledger creates on boot — no migration).

`POST /api/charts/views` validates the spec with `charts.check_spec` and the two
dates before writing: a view that cannot be read back is a name that lies about
what it shows. Saving the same name replaces the lens and answers
`replaced: true`. Deleting takes the name, not the data: the ledger is untouched.

The spec is the same shape the GET endpoint accepts:

```json
{"metric": "spending", "grouping": "category", "granularity": "month",
 "from": "2025-12-01", "to": "2026-11-30",
 "accounts": [], "categories": ["Casa"], "tags": []}
```

## What is not here

No per-account liquidity series (only the total), no comparison of two periods on
one chart, no export of a view to an image. Each is a slice of its own; the lens
object is where they would land.
