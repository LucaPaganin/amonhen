"""The API version the PWA checks before it reads a payload.

`REQUIRED_API_VERSION` in `web/src/App.tsx` moves with it: bump both whenever a
response shape changes. What each version changed is in the comment below."""
from __future__ import annotations

# Before 20, and the three the paragraph below skips: `/api/rules` moved from
# `merchant`/`released` to `pattern`/`held` in 5; a transaction's `is_transfer`
# became the `transfer` object in 6; in 7 the dashboard reads took
# `from`/`to`/`accounts`/`categories` and answer with `applied` (`/api/spending`
# lost its `month`, `/api/flows` its `months`, an account row gained
# `opening_balance`). 18 is the first setup: `/api/setup` and the four writes
# around it, `/callback` answering a 303 into the app. 19 is the CSV import:
# `/api/import/csv` and its preview. 28 is the virtual accounts:
# `GET /api/virtual-accounts` and `virtual_account_id` on `/api/transactions`. 29 is
# the broker's value: `POST /api/accounts/{id}/valuation` and
# `POST /api/import/scalable[/preview]`; 30 took the Scalable routes away again.
# Bump when a response shape changes: the PWA compares this with the version it
# was built for and, when the server is older, says so instead of crashing on a
# key that is not there. The bundle is read from disk on every request while the
# Python process keeps running its old code, so the two can drift. Version 20 is
# the queue's decision: the request carries the text of a rule to write and the
# answer says what the decision did, and an older server would take the text as
# absent — writing a rule named after the merchant, which is the behaviour this
# version removed. 21 is the budget planned by month (desiderata 5.12): a budget
# row carries its default, its month override and its items, and every budget
# write answers with the whole month instead of one row. 22 is the general rule
# (desiderata 5.5): a rule has an id, an action, a target and conditions, and the
# writes around it are new, with the account deletion and the movements' batch
# writes beside them. 23 is the sync of one account over a chosen period:
# `/api/sync/period` and the probable duplicates it holds (`/api/sync/held`),
# and an account row says whether it is `connected`. 24 is the release in
# `/api/health` (`version`), which the app shows beside the bundle's own. 25 is
# the account added by hand that a transfer rule writes the other half on: an
# account row carries `computed_balance`, a transaction's `transfer` says
# `by_rule`, and `/api/transfers/labels` lists those `accounts`. 26 is the
# movements behind a proposal: a suggestion's `stake` carries its `items`. 27 is
# the opening shown before it is written: `/api/accounts/{id}/opening/preview`,
# and a sync's account says the opening it `anchored` from the bank's figure. 31
# is the essential on screen: `/api/month`, the tags (`/api/tags`, a transaction's
# `tags`, a `tag` rule, `tag` and `everyday` on `/api/transactions`, `tags` on the
# dashboard reads) and `savings_flow` gone from the metrics. 32 is the refund: a
# category gained `income`, and what `/api/month` and the budgets read as spent can
# now be negative. 33 is the contribution: a category gained `contribution` and
# `description`, `/api/month` `contributions` and `net`, the metrics
# `contributions_monthly`. 34 is the bank's forecast: an account row gained
# `forecast`, and a forecast left the verification. 35 is the credits waiting for a
# decision: `/api/review` gained `credits` and `credits_total`. 36 is the bank's
# unknown balance types: an account row gained `unrecognized_balances`. 37 is the
# bank's rate limit: an account row gained `sync_limit`, and a sync's account
# `rate_limited` and `last_read`. 38 took the assistant's routes away and added
# `/api/statistics`; a budget row gained `usual`. 39 is the size of a movement:
# `amount_min` and `amount_max` on `/api/transactions`, which an older server would
# ignore and answer with the whole list as if it were the filtered one. 40 is the
# wallet that does not report its top-ups: an account row gained
# `unreported_funding`, which a transfer rule towards a connected account needs.
# 41 is the budget month whole: `/api/budgets` and every budget write answer with
# `categories`, `unassigned` items and a `total` instead of a list, a row gained
# `source` and `usual_mean`, and an item may come without `category_id`.
# 42 is the month at a glance: `/api/month` gained `summary`, this month, the month
# before up to the same day and the month before whole, each with `spent`,
# `contributions`, `net`, `income` and `balance`.
# 43 is the plan (desiderata 5.16): `/api/plan`, its goals, profile and tax years,
# and `/api/plan/compare`. 44 is the projection by scenario: `/api/plan` gained
# `scenarios` and `observed`, and `/api/plan/scenarios` and `/api/plan/projection` are new.
# 45 is the portfolio: `GET /api/portfolio`. 46 is the unit value written by hand:
# `/api/portfolio` gained `nav_missing`, and `POST /api/portfolio/nav` is new.
# 47 is the tracked services (desiderata 5.17): `/api/services` and the routes under
# it, and a sync answers with `calendars`, what each calendar of a service did.
# 48 is the offline copy (desiderata 5.18): `/api/offline/bundle`, `/api/offline/preview` and
# `/api/offline/commit`. The operations they read have a format of their own,
# `services.offline.FORMAT`, which does not move with this number.
# 49 is the shop receipts (desiderata 5.19): `/api/product-aliases` and the routes
# under `/api/receipts`, which validate a receipt against its own subtotal, refuse
# a duplicate and write the movement that paid it when exactly one fits. 50 is the
# unified document list: `GET /api/paperwork` answers with fatture, bollette and
# scontrini in one page, each row carrying `kind`, `date`, `issuer`, `receipt_id`.
# 51 is the spend by product (desiderata 5.20): `GET /api/receipt-items`, whose rows
# carry `unit_price`, `change` and the month series, and whose `period.text` says
# which days the figures were read from. 52 is the other half of a transfer
# written by hand: `POST /api/transfers/mirror`, for a movement towards an own
# account that reports no movements of its own. 53 is the charts built by hand
# (desiderata 5.21): `GET /api/charts`, whose buckets, series and `period.text`
# are the whole answer, and the saved views under `/api/charts/views`. 54 is the
# product card (desiderata 5.20): `GET /api/receipt-products` with the purchases
# behind the numbers and the sigle that look like duplicates, plus
# `POST /api/receipt-products/merge` and `/sigle`, which rewrite the lines already
# imported; a receipt row and an alias now carry `product_id`. 55 is the rename of
# a product (desiderata 5.20): `PATCH /api/receipt-products/{id}`, for a name read
# wrong, which leaves the printed sigla and the lines where they are. 56 is the
# deletion of a receipt (desiderata 5.19): `DELETE /api/receipts/{id}`, which takes
# the lines and the discounts out of the ledger and leaves the photo and the
# movement where they are. 57 is the shops side of the receipts (desiderata 5.22):
# `GET /api/receipt-stores`, which splits the money by shop and compares a product's
# unit price only across the shops that actually sold it, with the index of each shop.
# 58 is the payees (desiderata 5.23): `GET /api/payees` and its card, `PATCH` for the
# label or the kind, `POST /api/payees/merge` for two signs that are one shop; a
# receipt answers with its `payee`, and Negozi groups by that instead of the printed name.
# 59 is the meal vouchers on a receipt (desiderata 5.19): `POST /api/receipts` accepts
# `meal_vouchers` and `meal_voucher_count`, a receipt answers with `meal_vouchers`,
# `meal_voucher_count` and `card_amount`, `match` gained the status `vouchers` (paid in
# vouchers only) and a paperwork row carries `vouchers_only`.
API_VERSION = 59
