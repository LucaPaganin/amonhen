# CLAUDE.md — AmonHen

## Project

`amonhen` is a personal finance monitoring system that unifies every
connected bank account into one reconciled double-entry ledger, so spending
and runway can be computed instead of guessed. It replaces the old
Enable Banking → Actual Budget connector that used to live in this repo; that
path (actualpy client, rule patches, `state.json`, Flask server, scheduler)
was removed in the phase 1 cutover and is gone from the branch.

The product definition is `desiderata-monitoring-finanziario.md` (Italian):
read the sections a slice touches **before** implementing it, and section 9 for the
order of work and the status of each phase. Keep it true in the same change —
a decision that adds, removes or changes a requirement edits the spec alongside
the code, bumps its version line and says what changed. A spec that trails the
code is worse than none, because the next slice implements the old product.

A section of the spec is written as a word, never with the section sign:
"sezione 5.12" in Italian, "section 5.12" in English — in replies, the spec,
`CLAUDE.md`, the README, the backlog, commit messages and comments alike. The
person reading asked for it.

## Stack

- Python 3.13+, `uv` for package management
- `sqlite3` from the standard library for the ledger — no ORM
- `requests`, `PyJWT[crypto]`, `cryptography` for the Enable Banking client
- `pytest` + `responses` for tests
- No Flask, no actualpy, no scheduler library: the sync loop is a `time.sleep`
  loop and the HTTP API arrives with phase 2 (FastAPI + React PWA)

## Entry point

```bash
uv run python -m amonhen <command>
uv run amonhen <command>              # the same entry point, as an installed script
```

Global options come **before** the subcommand: `uv run amonhen --db <path> validate`
(`--db` is how you point a command at a copy of the ledger).

Commands: `sync`, `daemon`, `serve`, `import`, `accounts`, `account-add`,
`spend`, `balances`, `anchor`, `balance-check`, `categorize`, `rules`,
`rule-add`, `rule-remove`, `category-add`, `category-rename`, `metrics`, `category-flags`, `account-flags`,
`split`, `set`, `budget`, `budgets`, `anomalies`, `suggest`, `llm-suggest`,
`validate`, `backup`, `instrument-add`, `position-open`, `prices-load`, `portfolio-sync`, `services`,
`services-sync`, `documents-link`, `document-rules`, `document-rule-add`, `document-rule-remove`.

## Architecture in one line

`sync`/`import` → normalizers (`adapters/enable_banking/` behind `ports.bank.BankProvider`, `adapters/`) → `IncomingTransaction`
→ `Ledger.record` (dedup + pending→booked) → postings in SQLite →
`services.ingest.settle_after_ingest` (`merchants.apply_transfer_rules` → `transfers.link_transfers` → passthrough → `validate` → `categorize`) → `spend_between` / `balance` / `check_balance`.

## File map

|File|Role|
|---|---|
|`amonhen/settings.py`|Paths and tunables, each overridable via `AMONHEN_<NAME>`; loads `.env` first|
|`amonhen/models.py`|`Account`, `Posting`, `IncomingTransaction`, decimal helpers|
|`amonhen/db.py`|Schema for accounts, transactions, postings, transfer_links, rules, tags, transaction_tags, budgets, budget_months, budget_items, merchant_suggestions, account_balances, settings, held_transactions, goals, profile_facts, tax_parameters, scenarios, instruments, instrument_trades, pension_contributions, prices, portfolio_snapshots, documents, services, service_sessions, service_payments, product, product_alias, payee, payee_alias, receipt, receipt_item, receipt_discount, chart_views|
|`amonhen/dedup.py`|`content_hash` fallback identity (whitespace/case normalized)|
|`amonhen/ledger/`|`Ledger` (`__init__.py`) composes one mixin per sub-domain: `accounts` (accounts, categories, settings), `ingest` (`record`, dedup, pending→booked, held duplicates), `deletions` (the trash), `categorization` (categories of a movement, splits, tags, notes, proposals), `transfer_legs` (pairs, virtual destinations, mirrors), `balances` (the double-entry check, spending, balances, declarations, the opening), `planning` (goals, profile facts, tax years, scenarios — desiderata 5.16), `portfolio` (instruments, trades, the fund's contributions, prices, snapshots), `tracking` (services, sessions, payments — desiderata 5.17), `receipts` (the shop receipts, their lines and the products behind their sigle — desiderata 5.19), `payees` (who received the money: the shop born from the printed sign and any other payee, its kind, aliases, rename, merge — desiderata 5.23); `definitions.py` holds the shared SQL fragments, the balance types and the result types, re-exported by `amonhen.ledger`|
|`amonhen/config.py`|Reads **and writes** `accounts.json`: Enable Banking credentials, accounts and the `passthrough` declarations; `setup_state` answers the first-setup screen for a file that does not exist yet|
|`amonhen/services/ingest.py`|`settle_after_ingest`: what follows every write of movements — transfer rules, pairing, passthrough, the double-entry check, the rules, the tracked services' payments and the receipts still without their movement — in that order, called by the sync, the import and a held movement written by hand|
|`amonhen/sync.py`|`SyncService`: per-account fetch → normalize → ledger, then links transfers; `run_period` is one account over a chosen period, window by window; `SyncBusy` is the process-wide guard on one run at a time|
|`amonhen/transfers.py`|Transfer candidate graph, weights, link review state|
|`amonhen/matching.py`|Exact maximum-weight bipartite matching (Hungarian)|
|`amonhen/merchants.py`|Merchant normalization, the rules on the description and their application|
|`amonhen/metrics.py`|Burn, episodic accrual, runway, the month against its usual pace, the dashboard series, and the statistics per category|
|`amonhen/core/planning.py`|Desiderata 5.16, pure: the profile and tax keys, the IRPEF on the brackets, the exit rate, one allocation's fund against PAC, the latest complete tax year|
|`amonhen/core/portfolio.py`|Desiderata 5.16, pure: a BTP's net coupons, accrued and value, the opening that bridges the documents not read yet, the pension contribution's states and statement matching, `fund_position`, the reconciliation types, `NetWorth`|
|`amonhen/core/returns.py`|`twr` and `mwr` (bracketed bisection), pure|
|`amonhen/ports/portfolio.py`|`BrokerSource`, `DocumentSource`, `NavSource`, the domain types they carry and `SourceError`: the portfolio's sources as the use cases see them|
|`amonhen/services/portfolio.py`|Read the sources, snapshot a month end, the reconciliations, and what the screen reads|
|`tests/memory_portfolio.py`|The three portfolio ports in memory, for tests of the use cases alone|
|`amonhen/core/projection.py`|Desiderata 5.16, pure: the monthly rate, the value at a date, the monthly payment that reaches a goal, Coast FI, one goal under one scenario|
|`amonhen/services/projection.py`|Every goal of today under the three scenarios, Coast FI in the chosen one, and the pace the ledger shows (`observed_monthly`)|
|`amonhen/services/planning.py`|The plan as the API answers it: goals, profile, tax years, the margin over the 12 complete months, and the comparison of two allocations|
|`amonhen/core/tracking.py`|Desiderata 5.17, pure: which event title is a session (`title_matches`), the FIFO `coverage` of the sessions by the payments|
|`amonhen/services/tracking.py`|`sync_calendars` (incremental with the sync token, one full read when it expired, then the IBAN links), `overview`, `detail`|
|`amonhen/core/receipts.py`|Desiderata 5.19, pure: the receipt's own arithmetic (`validation_problem`, one cent of tolerance), the euro conversion that refuses a third decimal, the window where its payment may sit, and the sigla's canonical form with its similarity (`canonical_sigla`, `sigla_similarity`, `SIMILAR_SIGLA`) that only ever *proposes* a duplicate|
|`amonhen/services/charts.py`|Desiderata 5.21: `build` turns a lens into buckets and series — the spending postings, the income query, their difference, or the observed balances — summing in `Decimal`; `check_spec` refuses a view that cannot be read back|
|`amonhen/ledger/charts.py`|Desiderata 5.21: the saved views (`chart_views`), a name and its JSON lens, unique by name|
|`amonhen/ledger/receipts.py`|Desiderata 5.19: the aliases (one product per printed sigla), the duplicate check, the candidate movements, and `record_receipt`, which writes the lines and links the one movement that fits; `link_receipts` retries the receipts still without one after every write of movements|
|`amonhen/ports/calendar.py`|`CalendarSource`, `CalendarEvent`, `CalendarChanges`, `CalendarError`, `SyncTokenExpired`|
|`amonhen/adapters/google_calendar.py`|`GoogleCalendar`: the events of a calendar with a service account, its token signed with PyJWT, pages followed, 410 as `SyncTokenExpired`|
|`web/src/screens/CustomCharts.tsx`|The *Grafici* section (desiderata 5.21): metric, lens, granularity, period and filters, the chart drawn as line, bars or area, and the saved views|
|`web/src/screens/Documents.tsx`|The *Documenti* section (desiderata 5.16-bis): the invoices, receipts and bills Paperless holds and the receipts of the ledger in one list, a filter per kind, the search, the rule windows, each row with the payment that justifies it or the search that finds it, and a receipt's lines read-only|
|`amonhen/services/paperwork.py`|The unified list: `page` merges the receipts of the ledger and the documents of Paperless into one order, `MAX_FETCH` is how deep each source is asked|
|`amonhen/services/receipt_items.py`|Desiderata 5.20: the receipts folded by product — net spent, pieces, unit price, the change against the previous window of the same length, and the month series (`overview`, `WINDOWS`)|
|`web/src/screens/ReceiptItems.tsx`|Desiderata 5.20: *Spesa per prodotto* — the window, the search, the category, the sparkline of the unit price and the months of one product|
|`amonhen/services/shop_compare.py`|Desiderata 5.22: the receipts split by shop — money per shop, the products bought in two shops or more with their unit price per shop, and each shop's `index` against the cheapest on those products (`compare`)|
|`web/src/screens/Stores.tsx`|Desiderata 5.22: *Negozi* — the shops with their index, the products in common with the gap per piece, and the prices behind it|
|`amonhen/core/payees.py`|Desiderata 5.23, pure: the closed list of payee kinds (`KIND_LABELS`, `PAYEE_KINDS`, `DEFAULT_KIND`), `checked_kind`, `payee_key`|
|`amonhen/ledger/payees.py`|Desiderata 5.23: the payees — `payee_for_store` (resolves or creates the shop at import), `payees_page`, `payee_aliases`, `payee_receipts`, `rename_payee`, `set_payee_kind`, `merge_payees`|
|`amonhen/services/payees.py`|Desiderata 5.23: `page` (payees with receipts and money, summed in `Decimal`) and `card` (the printed signs and the receipts of one payee)|
|`web/src/screens/Payees.tsx`|Desiderata 5.23: *Esercenti* — the payees with their kind, and the panel to rename, change kind and merge two|
|`amonhen/services/offline.py`|Desiderata 5.18: an offline operation (`Operation`, `FORMAT`), `preview` and `commit` over one loop (preview rolls back), the conflict test by base and the `token` a resolution carries|
|`amonhen/api/routes/offline.py`|`GET /api/offline/bundle`, `POST /api/offline/preview`, `POST /api/offline/commit`|
|`web/src/offline/`|Desiderata 5.18: `queue` and `view` (pure, tested), `store` (IndexedDB), `session` (state, download), `send`, `api` (what `api` answers offline), `describe`|
|`web/src/screens/Offline.tsx`|Desiderata 5.18: the copy, the download, *Lavora offline*, and **Da inviare** with preview, conflicts and confirmation|
|`web/src/screens/Services.tsx`|Desiderata 5.17: the services with their balance, a service's sessions and coverage, the payments, a link by hand, the service sheet|
|`amonhen/budgets.py`|Desiderata 5.12: a ceiling per category and month (a default from a month on, a month's own override) and the expenses planned inside it|
|`amonhen/anomalies.py`|Deterministic, explained spending outliers|
|`amonhen/classifier.py`|Char n-gram logistic proposals for uncovered merchants|
|`amonhen/llm.py`|The one place a chat-completion request is built, sent and parsed|
|`amonhen/suggestions.py`|Optional LLM proposals for merchants never seen|
|`amonhen/queries.py`|The reads the screens need, in SQL beside the ledger: a page of movements (`TransactionFilter`, `transaction_page`), the review queue, the virtual accounts, one row by id. Routes call these and write no SQL; what a missing row means (404, 422) stays the route's|
|`amonhen/api/app.py`|`create_app`: the exception handlers, one `AppContext`, every router built from it in the order the routes were declared, then the PWA host as the catch-all|
|`amonhen/api/routes/`|One `APIRouter` per section, each a `build(ctx)`: `setup` (consent flow and first setup; `/callback` answers 303 to `/?setup=1`), `dashboard`, `accounts`, `categories` (with tags and rules), `budgets`, `plan`, `portfolio` (read only), `services` (desiderata 5.17), `receipts` (desiderata 5.19), `payees` (desiderata 5.23), `review`, `transactions` (which also answers `/api/invoices`, `/api/documents/*` and the unified `/api/paperwork`), `transfers`, `sync`, `imports`|
|`amonhen/api/context.py`|`AppContext`: where the ledger and `accounts.json` live, `ledger_scope` (one connection per request, on the request's thread) and `credentials_or_409`|
|`amonhen/api/schemas.py`, `amonhen/api/payloads.py`|The request bodies, and what the routers share: the payloads they answer with, query parsing, the 404 checks (`_`-named: the package's own, not the API's surface)|
|`amonhen/api/version.py`|`API_VERSION`, and the history of what each version changed|
|`amonhen/backup.py`|`make_snapshot`: a dated snapshot of the living ledger (SQLite's backup API, not a file copy) plus the configuration it needs, a manifest, and the retention that keeps it bounded|
|`amonhen/ports/bank.py`|`BankProvider`, the port the sync speaks to a bank through: its operations, its data types and its three errors, none of them Enable Banking's|
|`amonhen/ports/clock.py`|`Clock` (`today`, `now`) and `SystemClock`: what day it is, handed to the API (`create_app(clock=)`, `AppContext.clock`) and the command line (`main(clock=)`) for every figure that depends on it. The ledger's own timestamps and the client's JWT read the real time on purpose|
|`amonhen/composition.py`|The composition root: the only place a bank client or provider is built (`bank_provider`, `enable_banking_client`, and `bank_factory` for FastAPI's `Depends`), and the portfolio's sources (`document_source` from `AMONHEN_PAPERLESS_*`, `nav_source`)|
|`amonhen/adapters/enable_banking/client.py`|EB HTTP client (JWT, windows, pagination, 429 backoff, balances, the consent flow)|
|`amonhen/adapters/enable_banking/normalize.py`|Raw EB payload → `Account` / `IncomingTransaction` / `BankAccount` / `DeclaredBalance` (pure)|
|`amonhen/adapters/enable_banking/provider.py`|`EnableBankingProvider`: the port implemented over the client, translating data and errors|
|`tests/fixed_clock.py`|`FixedClock`: a clock stopped on a date, for tests about today|
|`tests/memory_bank.py`|`MemoryBank`: the port implemented in memory, for tests of the sync alone|
|`amonhen/adapters/paperless.py`|`PaperlessDocuments`: the documents' source over Paperless's REST API — listed by type after a cursor, the original downloaded, the outcome written back as a tag and custom fields|
|`amonhen/adapters/paperless_invoices.py`|`PaperlessInvoices`: Paperless searched, to find the document behind a movement, with the type and issuer's names|
|`amonhen/adapters/payslips.py`|The only import of `payslip_parser`: `read_document` parses and translates to `PayslipContribution` / `ReadStatement`, a refusal becoming an error|
|`amonhen/adapters/borsa_italiana.py`|`BorsaItalianaNav` and `read_page`: the fund's unit value from its class's public page, refused for another class or month|
|`amonhen/adapters/csv_adapter.py`|CSV import with a `CsvProfile` per bank layout|
|`amonhen/csv_import.py`|The mapping the import screen sends, as a `CsvProfile` built at runtime|
|`amonhen/adapters/ofx_adapter.py`|OFX 1.x SGML and 2.x XML import|
|`amonhen/cli.py`|Argument parsing and the command implementations|
|`web/src/components/CreditCard.tsx`|One credit of *Accrediti da chiarire*: the type, then the category, and the rule on request|
|`web/src/components/OpeningRecalc.tsx`|Re-deriving an account's opening behind a preview of what it moves, closed at the foot of the account's panel (Conti and the wizard's *Saldi e verifica*)|
|`web/src/screens/Guide.tsx`|Desiderata 5.14: a card per concept, the only place the pages explain; `components/Help.tsx` is the `?` that opens one|
|`web/src/screens/Plan.tsx`|Desiderata 5.16: goals, the margin, fund against PAC for two allocations, the profile and the tax years with their sources|
|`web/src/screens/Portfolio.tsx`|Desiderata 5.16: what is held, the fund in transit, the reconciliations and the month-end net worth, read only|
|`web/src/screens/Statistics.tsx`|Desiderata 5.15: each category over the last complete months, the median and the mean, and its months on request|
|`web/src/components/TagEditor.tsx`|The tags of one movement, in its sheet; `useTags.ts` is the list every screen reads|
|`web/src/components/VirtualAccounts.tsx`|The virtual accounts under **Conti**: what each holds, how many movements put it there, and the movements on request (`/api/virtual-accounts`, `/api/transactions?virtual_account_id=`)|
|`web/src/components/PeriodRange.tsx`|A period of two dates, handed over only when valid: the dashboard's *Personalizzato* and Movimenti's *Periodo*|
|`web/src/components/PeriodSync.tsx`|The period sync in an account's panel under **Conti**: the dates, a line per window, the preview, and the held probable duplicates with *Scrivi* / *Scarta*|
|`web/`|React PWA source (recharts for the dashboard charts); the sections are declared once in `web/src/components/Navigation.tsx`, and five go in the bar, the others under *Gestione* in the drawer and the rail, the same list on phone and PC; the first-setup wizard (desiderata 5.10) is one of them — `Configurazione`, `inBar: false`; built to `web/dist`, served by the API|
|`tools/dump_raw.py`|Dumps raw EB payloads to disk, for regenerating fixtures|
|`tools/anonymize_dump.py`|Turns raw dumps into committed fixtures|
|`tools/eb_stub.py`|A stand-in for Enable Banking that serves the anonymized fixtures, so the first setup can be walked without a real consent (signs and verifies nothing)|
|`tools/rehearse_release.sh`|Rehearses a release on the NAS before deploying it: a fresh snapshot copied twice without the key, the same read-only commands and GET routes with the running image and the new one, compared by sha256 with `--network none`, then the migrated copy's version and integrity. Prints only identico/DIVERSO, so an agent can run it|
|`tools/rehearse_local.sh`|Rehearses the first start in containers inside WSL: builds from the checkout, proves the `/config` ownership the NAS needs, walks the wizard against the stub, then the snapshot and the restore|
|`tests/fixtures/enable_banking/`|Anonymized real payloads used by provider tests|
|`tests/fixtures/imports/`|Synthetic CSV/OFX fixtures|

## Module map

|Module|Public surface|
|---|---|
|`settings`|`ROOT`, `DB_PATH`, `CONFIG_FILE`, `EB_API`, `SYNC_INTERVAL_HOURS`, `UNCATEGORIZED`, `CREDITS_REVIEW_FROM`, `TRANSFER_MAX_GAP_DAYS`, `MANUAL_PAIR_MAX_GAP_DAYS`, `PAPERLESS_URL`, `PAPERLESS_TOKEN`, `PAPERLESS_PAYSLIP_TYPE`, `PAPERLESS_STATEMENT_TYPE`|
|`models`|`Account`, `Posting`, `IncomingTransaction`, `ReceiptStore`, `ReceiptDiscount`, `ReceiptItem`, `ReceiptDraft`, `parse_decimal`, `format_decimal`|
|`db`|`connect`, `initialize`, `open_ledger_db`, `LedgerConnection`, `deferred_commits`, `MIGRATIONS` (one-off migrations in order; `PRAGMA user_version` counts how many a file has had, and a new one goes at the end)|
|`ledger`|`Ledger` (with `preview_batch`, `probable_duplicate`, `held_transactions`, `decide_held`, `mirror_transfer`, `mirror_of`, `set_computed_balance`, `set_unreported_funding`, `unrecognized_balances`, `opening_from`, `anchor_opening`, `record_valuation`, `tag`, `tags`, `set_tag_flag`, `delete_tag`, `tags_of`, `add_tag`, `set_tags`, `remove_tag`), `BalanceCheck`, `DeletedTotal`, `Deletion`, `PENDING_WINDOW_DAYS`, `COUNTED_SOURCES_SQL`, `UNRECOGNIZED_SOURCES_SQL`, `bank_balance_source`, `TRANSFER_CLEARING`, `last_read_key`, `limited_key`, `account_setting_keys`, `VALUATION_PREFIX`, `INVESTMENTS_ACCOUNT`, `CREDITS_WHERE`, `RARE_SQL`, `ESSENTIAL_SQL`, `SPENDING_SQL`, `CONTRIBUTION_SQL`|
|`dedup`|`content_hash`, `normalize_description`|
|`config`|`MonitorConfig`, `ConfiguredAccount` (with `max_window_days`), `Passthrough`, `load_config`, `setup_state`, `save_credentials`, `save_account`, `rename_account`, `remove_account`|
|`services.ingest`|`settle_after_ingest`, `Settled`|
|`sync`|`SyncService` (with `settle`, `due_in`), `sync_limit`, `SyncResult`, `AccountSyncResult`, `SyncBusy`, `PeriodInvalid`, `PeriodSyncResult`, `WindowReport`, `PeriodMovement`|
|`transfers`|`link_transfers`, `link_passthrough_legs`, `pair_candidates`, `transfer_amount_total`|
|`matching`|`max_weight_matching`|
|`merchants`|`merchant_name`, `rule_key`, `matching_rule`, `Rule`, `Movement`, `RuleBook`, `ACTIONS`, `categorize`, `apply_transfer_rules`, `held_by_transfer_rules`, `apply_rule_changes`, `rule_usage`, `preview`, `deleting_rule`|
|`metrics`|`compute_metrics`, `Metrics`, `LedgerScope`, `month_reading`, `MonthReading`, `MonthCategory`, `month_summary`, `MonthSummary`, `period_summary`, `PeriodSummary`, `spending_statistics`, `SpendingStatistics`, `CategoryStatistics`, `SeriesStatistics`, `usual_spending`, `usual_reading`, `UsualReading`, `spend_by_category`, `monthly_flows`, `net_worth_series`, `latest_balances`, `complete_months`|
|`core.planning`|`PROFILE_KEYS`, `TAX_KEYS`, `LIQUIDITY`, `checked`, `parse_brackets`, `income_tax`, `exit_rate`, `compare`, `AllocationResult`, `complete_year`|
|`core.portfolio`|`BtpTerms`, `Opening`, `coupons`, `accrued`, `btp_value`, `Contribution`, `StatementOperation`, `match_statement`, `split_units`, `fund_position`, `Difference`, `match_flows`, `NetWorth`, `add_months`, `month_end`|
|`core.returns`|`twr`, `mwr`|
|`core.receipts`|`MATCH_BEFORE_DAYS`, `MATCH_AFTER_DAYS`, `TOLERANCE`, `window_text`, `euro`, `money`, `receipt_day`, `lines_total`, `discounts_total`, `validation_problem`, `card_amount`, `voucher_problem`|
|`ports.portfolio`|`BrokerSource`, `DocumentSource`, `NavSource`, `BrokerTrade`, `BrokerPosition`, `PricePoint`, `PayslipContribution`, `SourceError`, `SourceUnavailable`, `NavUnavailable`, `FetchedDocument`, `ReadStatement`, `DOCUMENT_KINDS`|
|`services.portfolio`|`opening`, `open_position`, `retire_opening`, `sync_broker`, `read_documents`, `fetch_nav`, `set_nav`, `nav_missing`, `take_snapshot`, `snapshot_through`, `reconciliations`, `overview`, `holding`|
|`core.projection`|`SCENARIOS`, `checked_rate`, `monthly_rate`, `growth`, `value_at`, `needed_monthly`, `coast_fi`, `project`, `Projection`|
|`services.planning`|`overview`, `margin`, `comparison`|
|`services.paperwork`|`page`, `MAX_FETCH`, `RECEIPT_KIND`|
|`services.receipt_items`|`overview`, `WINDOWS`, `DEFAULT_MONTHS`|
|`services.shop_compare`|`compare`|
|`services.payees`|`page`, `card`|
|`core.payees`|`KIND_LABELS`, `PAYEE_KINDS`, `DEFAULT_KIND`, `checked_kind`, `payee_key`|
|`services.projection`|`projection`, `observed_monthly`, `scenarios_payload`|
|`budgets`|`budget_status`, `budget_month`, `propose_category`, `set_default`, `set_month_override`, `ItemFields`, `add_item`, `update_item`, `delete_item`, `get_item`, `copy_items`, `fitting`, `move_day`, `month_of`, `month_bounds`, `parse_month`, `PRIORITIES`|
|`anomalies`|`detect_anomalies`, `Anomaly`|
|`classifier`|`CharNgramClassifier`, `propose_categories`, `apply_proposals`|
|`suggestions`|`LlmConfig`, `llm_config`, `unseen_merchants`, `propose_for_unseen`|
|`queries`|`TransactionFilter`, `TransactionPage`, `transaction_page`, `uncategorized_backlog`, `queue_rows`, `backlog_accounts`, `proposed_transfers`, `waiting_credits`, `virtual_account_usage`, `category_rows`, `mirror_destinations`, `real_account_ids`, `posted_on`, `account`, `real_account`, `transaction`, `deleted_movement`, `held_movement`, `suggestion`|
|`api`|`create_app`, `API_VERSION`; `api.context.AppContext`; `api.routes.<section>.build`|
|`backup`|`Snapshot`, `make_snapshot`|
|`ports.bank`|`BankProvider`, `BankAccount`, `DeclaredBalance`, `FetchedWindow`, `BankError`, `ConsentExpired`, `RateLimited`, `BankUnavailable`|
|`ports.clock`|`Clock`, `SystemClock`|
|`composition`|`bank_provider`, `enable_banking_client`, `bank_factory`, `BankFactory`, `document_source`, `nav_source`|
|`adapters.enable_banking`|`EnableBankingClient` (`fetch_transaction_windows` → its own `FetchedWindow` of raw payloads), `EnableBankingProvider`, `session_accounts`, `ConsentExpiredError`, `RateLimitedError`, `normalize_transaction`, `normalize_account`, `iban_of`; `normalize.describe`, `bank_account`, `declared_balances`|
|`adapters`|`parse_export`, `parse_csv`, `parse_ofx`, `CsvProfile`, `REVOLUT`, `FINECO`, `ACTUAL`|
|`cli`|`main`, `build_parser`|

## Read this before you touch that

The rules that used to fill this file live in `docs/`, one page per subject, moved there
word for word. Read the page before changing what it covers, and keep it true in the same
change, like the spec.

|Touching|Read|
|---|---|
|Movements, notes, deletions, balances, the opening, the 5.4 check, net worth, WAL, the broker|`docs/ledger.md`|
|The portfolio, the pension fund, documents from Paperless, prices, TWR/MWR, projections|`docs/investments.md`|
|Pairing, giroconti, `passthrough`, mirrors|`docs/transfers.md`|
|Rules, Da confermare, proposals, the classifier, the LLM, anomalies|`docs/rules-and-review.md`|
|Sync, periods, held duplicates, consents, `accounts.json`, the key, CSV import|`docs/sync-and-banks.md`|
|Metrics, `LedgerScope`, the dashboard, the statistics, contributions, budgets|`docs/metrics-and-budgets.md`|
|The shop receipts, product aliases, the movement that pays a receipt, the spend by product|`docs/receipts.md`|
|The charts built by hand, the metric behind each lens, and the saved views|`docs/charts.md`|
|Anything in `web/`|`docs/frontend.md`|
|The image, snapshots, `.env`|`docs/operations.md`|

## Non-obvious things to know before changing code

- **Dedup is two-tier and both tiers matter.** `external_id` (provider
  `entry_reference`/`transaction_id`, or a bank export's own reference) is
  checked first; otherwise `content_hash(account, date, amount, description)`
  decides. The hash is the only discriminator in the overlap zone between PSD2
  sync and file import, which is why `normalize_description` collapses
  whitespace and case.
- **The content hash is not a uniqueness constraint.** Real data contains
  identical transactions on the same day (four €250 top-ups, in the live
  Revolut account). When a hash match exists but both rows carry different
  provider ids, the new row is inserted with a suffixed hash so the base hash
  stays usable for the import path. Rows without provider ids are collapsed.
  Do not reintroduce a `UNIQUE` index on `content_hash`.
- **Pending → booked is a promotion, not an insert.** A booked row matching a
  pending row on (account, amount, ±3 days) updates the pending row in place,
  and a pending row arriving after its booked twin is ignored. The `PDNG`
  vs `BOOK` distinction must survive.
- **Transfers are excluded from spending by construction.** A transfer leg's
  balancing posting goes to the `Transfer clearing` virtual account instead of
  a category account, so `spend_between` never sees it. Candidates are equal
  magnitude, opposite sign, different real accounts, at most
  `settings.TRANSFER_MAX_GAP_DAYS` apart (2; a pairing by hand reaches
  `MANUAL_PAIR_MAX_GAP_DAYS`, 7).
  What corroborates a pair is the IBAN each bank printed on its own leg: a leg
  naming the *other* account is evidence, and a leg naming any other account
  contradicts the pair — an amount coincidence is exactly what the matcher
  exists to refuse, and two credits of the same amount on the same day used to
  be a coin flip. When an account's own IBAN is unknown the pair falls back to
  counting who named a counterparty at all, and the method records it
  (`…-unverified`). Ambiguity inside that graph is resolved exactly by
  `max_weight_matching`, never greedily: a locally best pair can block a larger
  total.
- **No call to the model starts by itself.** `/api/llm-suggest` is reached from a
  press in the queue and from the `llm-suggest` command; there is no effect, timer or
  background loop that asks in someone's place.
- **The mortgage instalment is gone on purpose.** It used to be a `settings`
  row feeding the runway denominator; it is not a concept any more
  (`compute_metrics` takes no such argument, there is no `/api/settings`
  endpoint, and `initialize` deletes a leftover `mortgage_monthly` key). A
  mortgage payment is a movement like any other, so if it should count it
  belongs in a category. Do not reintroduce a fixed monthly cost that is not a
  movement.
- **`API_VERSION` in `amonhen/api/version.py` and `REQUIRED_API_VERSION` in `web/src/App.tsx`
  move together.** The API serves `web/dist` from disk on every request while the
  Python process keeps running its old code, so a new bundle against an old
  server is a normal state; without the handshake the app rendered nothing at all
  when a payload was missing a key. Bump both whenever a response shape changes: the app then says the server is stale instead of
  crashing. What each version changed is in the comment above `API_VERSION`.
- **The API has no authentication** because it is served behind Tailscale and
  never exposed publicly. Do not add a public ingress without adding auth.
- **Spending is net of refunds, and `ledger.SPENDING_SQL` is the only definition.**
  Money out counts; money in counts when it sits on a category that is not `income`
  and is not `Uncategorized`, and its opposite posting takes the spending down in
  the month it arrived. `spend_between`, `compute_metrics`, `month_reading`, the
  charts and the budgets read that fragment, so a reading can be negative. Nothing
  pairs a refund with a spend, and nothing lists who still owes what. A credit left
  in `Uncategorized` counts as nothing here and as income in the charts, as it
  always did. `income` is a category flag: `_add_income_flag` sets it once, on the
  categories that held only credits, because an unmarked category counts its
  credits as refunds and the first start would otherwise net every salary. A new
  income category has to be marked by hand. The anomalies, the queue and the
  proposals stay on outflows.
- **PSD2 returns only ~90 days regardless of the requested range** (verified:
  asking for 2026-01-01 returned rows from 2026-06-14). Deep history exists
  only through `import`, which is why the 6- and 24-month metrics depend on
  backfill, and why import is a prerequisite rather than an extra.
- **Fixtures are anonymized real payloads.** Never commit raw dumps under
  `dumps/` (gitignored) or add real names, IBANs or amounts to
  `tests/fixtures/`. Regenerate with `tools/anonymize_dump.py`.

## Working on this checkout

- **The ledger worth testing against is a copy, and it is not in the repo.** The
  real ledger lives outside version control: `dumps/` and `mytest*` are
  gitignored. Copy it before a destructive experiment, point the command at the
  copy with the global `--db` (`uv run amonhen --db dumps/verify.db serve …`),
  delete the copy when done. **The configuration needs a copy too**: `--db` moves
  the ledger only, and the app writes `accounts.json` — deleting an account, the
  setup wizard, the OAuth callback — so a server on a copied ledger still edits the
  real configuration. Serve with `AMONHEN_CONFIG_FILE` pointing at a copy whose
  `pem_path` is absolute (relative, it resolves next to the copy and the app opens
  on the wizard). A UI walk of the account deletion once took a real entry out of
  the checkout's `accounts.json`; it had to be rebuilt from `dumps/`. `amonhen.db` in the repo root is an **empty shell**,
  so a command that finds nothing is usually pointed at it. Never commit raw
  dumps, or real names, IBANs and amounts — `tools/anonymize_dump.py` turns a
  dump into a fixture and needs `dumps/.anonymize-salt`, which is deliberately
  outside the repo.
- **The API serves `web/dist` from disk on every request, the Python process
  keeps its old code.** A rebuilt bundle therefore needs no restart, a Python
  change does: `npm --prefix web run build`, then restart. The handshake
  (`API_VERSION` / `REQUIRED_API_VERSION`) is what makes the app say the server
  is stale instead of rendering nothing.
- **The suite keeps its own configuration.** `tests/fixtures/config/minimal.json`
  is what the API and CLI tests point their app at, and `.env` is never read by a
  test: the defaults are the operator's `accounts.json` and `.env`, neither of
  which is in version control, so a test that read them would pass only on the
  machine that happens to have one. Eleven of them did, until the first CI run on
  a clean checkout found it. Run the suite from a tree without those files
  (`git archive HEAD | tar -x -C /tmp/x`) when touching anything that reads the
  configuration.
- **Verifying UI work means running it.** Start the server on a copy, drive a
  real browser tab and read the DOM; for anything visual, screenshot it and have
  a vision model describe the image. "The component renders this" is not
  evidence that the screen shows it.

## Ledger schema

One SQLite file (`amonhen.db`, overridable with `AMONHEN_DB_PATH`), thirty-six tables. The
ledger's shape is the first four, and **a transaction has no category column**: the
category lives on a posting, which is what makes an internal transfer not spending
by construction.

|Table|Columns|Holds|
|---|---|---|
|`accounts`|18|One row per real account, virtual account (transfer clearing, an investment destination) and category — `type` is what separates them. `episodic` / `essential` are the flags the metrics read; `income` says money in on a category is income, not a refund; `contribution` that it covers every expense; `description` is what a category is about, in a person's words; `investment` marks the broker, whose cash is declared by hand; `reimport_deleted` decides whether the next sync writes back the movements deleted from this account; `computed_balance` makes the net worth read the account from its postings instead of a declaration; `unreported_funding` lets a transfer rule write the other half on a connected wallet that never reports its top-ups (PayPal on a card)|
|`transactions`|17|One row per movement: `account_id`, `date`, `amount` (signed text, cents-exact), `description`, `status` (`BOOK` / `PDNG`), `external_id`, `content_hash` (the dedup key), `source` (`psd2` / `import`), `source_file`, `raw_payload` (the bank's payload verbatim), `counterparty`, `counterparty_account`, `currency`, `created_at`, `notes` (local, written by a person, never by an ingest path), `mirror_of` (the movement this row is the other half of, written by a transfer rule towards an account added by hand)|
|`postings`|5|The double-entry legs: `transaction_id`, `account_id`, `amount`, `note`. A spend is one leg on the real account and one on a category account; a transfer is one leg on each real account, or on the virtual clearing account when only one side is in the ledger; a split is several category legs on one transaction|
|`deleted_transactions`|19|A movement a person deleted, copied whole: the identity the ledger dedupes by, the bank's payload, the note, the tags a person wrote, when it went and when it came back. It is what keeps the next sync from writing the movement in again|
|`transfer_links`|5|A pairing, proposed or confirmed: the two legs, `confidence`, `method`, `confirmed_by_human`|
|`rules`|8|`id`; `key` (the text lower-cased, or the expression as typed — case is part of an expression, `\D` is not `\d`); `pattern` (what a person typed: a text, or `/an expression/`); `action` (`category` / `delete` / `transfer` / `tag`); `target` (the category, the destination or the tag, NULL for a deletion); `account_id`, `amount_min`, `amount_max` (the conditions, sizes without sign). One rule per text and conditions, and for a tag rule per tag too: the unique index `rules_identity` is created by `_allow_tag_rules`, and `_generalize_rules` rebuilt the old `key, pattern, category` table|
|`tags`|4|A free label: `name`, and the same `episodic` / `essential` flags a category has|
|`transaction_tags`|3|Which movement carries which tag, and `by_rule`, who put it there|
|`account_balances`|4|What a bank declared, one row per `(account, date, source)`: the available and booked figures coexist so the 5.4 assertion can check each|
|`budgets`|4|A category's default ceiling from `from_month` (YYYY-MM) on; a NULL `amount` removes it from that month|
|`budget_months`|4|One month's own ceiling for a category, over the default|
|`budget_items`|9|An expense planned inside a category's ceiling for one month: description, amount, optional date, priority, note; `category_id` is NULL while it waits for one|
|`merchant_suggestions`|5|A merchant → category proposal with its `source` and `decision` (`pending` / `accepted` / `dismissed`)|
|`held_transactions`|11|A movement a period sync did not write because it looks like one the other ingest path wrote under a different description: the movement as it arrived, its occurrence, the row it resembles (`twin_id`), and the `decision` (`pending` / `written` / `discarded`). One row per `(account_id, key)`|
|`goals`|8|Desiderata 5.16: a goal, one row per version — `series` ties the versions, `valid_from`/`valid_to` say when each held; `liquidity` is `liquida`, `alla_data` or `vincolabile`|
|`profile_facts`|3|A fact the ledger cannot see (`key`, `value`, `valid_from`): gross, months paid, the yearly base of the fund contribution (never derived from the gross), the two rates, the date the fund was joined|
|`tax_parameters`|4|One value of one tax year with its `source`, which cannot be empty|
|`scenarios`|3|Desiderata 5.16: one of `prudente`, `centrale`, `favorevole` with its yearly real return and inflation, written by hand; a projection does not run until all three exist|
|`instruments`|9|Desiderata 5.16: a thing held — `kind` is `etf`, `btp`, `fondo_pensione` or `immobile`; `terms` is a BTP's nominal, start, rates, tax and bonus as text, never constants of the code; `ownership` is the share of a house|
|`instrument_trades`|9|A trade the broker reported, unique per `(instrument, source, reference)`; a sale has negative units and amount|
|`pension_contributions`|12|A line of the fund's money: `trattenuto` from a payslip until a statement shows its value date, unit value and units, then `investito`; a payment straight to the fund is born `investito` with no payslip|
|`prices`|4|One value per instrument and day, with its source; a missing month is said, never borrowed|
|`portfolio_snapshots`|5|Units, value and net paid-in of an instrument at a month end|
|`transaction_documents`|6|Which Paperless documents justify a movement — a fattura, a ricevuta, a bolletta — with the title and date snapshotted at link time, so the movement shows its paperwork without asking Paperless again. `by_rule` says a rule made the link: a rule never undoes a person's link, a person may undo the rule's. A deleted movement takes its links with it|
|`product`|3|Desiderata 5.19: a product a printed sigla stands for, with the spending category (`category_id`) its lines belong to|
|`product_alias`|4|What one printed description reads as: `key` is the text trimmed and lower-cased (so `IPERCOOP` and `Ipercoop` are one alias), `raw_description` is kept as printed, `product_id` is the product it means|
|`payee`|4|Desiderata 5.23: who received the money of a receipt — `name`, a `kind` from the closed list (`negozio` / `fornitore` / `persona` / `ente` / `altro`), `created_at`. The shop is the case born on its own from a printed sign|
|`payee_alias`|4|What one printed sign reads as: `key` is the trim+lowered store name, `raw_name` as the paper printed it, `payee_id` the payee it points at|
|`receipt`|13|Desiderata 5.19: a shop receipt — `store_name` / `store_address` / `store_vat`, `purchased_at` (`YYYY-MM-DDTHH:MM` as printed, NULL when unreadable), `subtotal` (net of the discounts on the lines) and `total` (the money paid, when the paper states it apart), `meal_vouchers` and `meal_voucher_count` (what of the total was paid in meal vouchers, and how many vouchers: the card paid `total` minus that), `transaction_id` (the movement that paid it, `ON DELETE SET NULL`), `paperless_document_id` (the photo) and `payee_id` (who received the money — desiderata 5.23; the printed sign stays in `store_name`)|
|`receipt_item`|10|One line of a receipt in printed order (`line_no`): the description verbatim, the `product_id` it reads as (NULL until an alias says), quantity and unit price as text, `line_total` before the discounts under it, the VAT code, and `not_for_sale` for the paper's `NS` (the bags)|
|`receipt_discount`|5|A discount printed under a line, negative and hanging on `item_id`: the amount, the `percent` when the paper wrote one, and `kind` (`soci` / `clienti` / `promo` / `altro`)|
|`document_rules`|1|Desiderata 5.16-bis: one row per issuer, the window in days before and after the document's own date where its payment may sit, and the optional text that confirms the issuer in the movement's description. Empty table: every document links by hand|
|`documents`|6|A document read from Paperless, once: its Paperless id, kind, when, `outcome` (`importato` / `errore`), the layout and the error. A document here is never read again unless a failed one is retried|
|`services`|9|Desiderata 5.17: a service with an agreed price — `kind` is `lezione`, `seduta` or `altro`, `direction` `entrata` or `uscita`; `rate` per session or per hour (`billing` `sessione` / `ora`, `default_hours` for an hourly event with no end); the `calendar_id` and `title_pattern` (text the event title carries, or `/an expression/`) its sessions match; `match_text` is the text a movement's description carries to pay it, or `/an expression/` searched in it (case aside, `\\d+` for a month's count); `lookback_days` / `ahead_days` are how far its calendar is read (empty: the ledger's 90 and 90)|
|`service_sessions`|7|One calendar event a service matched, keyed by Google's `event_id`: `start`, `end`, `summary`, `hours` (the length the calendar gave, null when it gave none), `amount` (the rate, or the rate times the hours; `amount_by_hand` keeps a correction through a change of length), `status` `valida` / `annullata`. Which sessions are paid is computed, FIFO, never stored|
|`service_closures`|3|A session a person closed by hand, with the note that says how and why: out of the balance, taking no payment. A closure with no note is refused, and the row goes with its session|
|`service_payments`|3|Which movement pays which service; `by_rule` 0 is a link by hand, which no sync undoes, and a movement unlinked by hand is marked in `settings` (`tracking:unlinked:<id>`) so the rule does not link it again. It writes nothing on the movement, and a deleted movement takes its link with it (`ON DELETE CASCADE`)|
|`settings`|2|Key/value odds and ends (the units a source reported, and the Paperless cursor per kind, live here too)|
|`chart_views`|4|Desiderata 5.21: a chart saved under a name — `spec` is the JSON lens (`metric`, `grouping`, `granularity`, `from`, `to`, the three filter lists) that `/api/charts` accepts, so reopening it recomputes today's figures. The name is unique: saving it again replaces the lens|

Three shapes wrap the same movement: `IncomingTransaction` (`models.py`, 13 fields)
is what a source reports before the ledger assigns ids, the balancing posting and
the hash — a note is not part of what a source reports, which is why the class
does not carry one; the row above is what is stored; `Transaction`
(`web/src/types.ts`, 16 keys) is what the API returns — `category` is the posting's category (null when
there are several), `merchant` is the normalized name, and `review_state` /
`proposed_category` exist only in the queue.

## Common tasks

|Task|Where to look|
|---|---|
|Change what the product must do|The spec (`desiderata-monitoring-finanziario.md`) first, then the code — section 9 holds the order of work and the status of each phase|
|Change the sync cadence|`AMONHEN_SYNC_INTERVAL_HOURS` or `daemon --interval-hours`|
|Sync one account over a past period, or fill a gap|The account's panel in **Conti**, *Sincronizza un periodo* (preview first) — or `uv run amonhen sync --account <name> --from YYYY-MM-DD --to YYYY-MM-DD [--preview]`. Then decide the held probable duplicates in the same panel. A bank that refuses 30-day ranges gets `max_window_days` in its `accounts.json` entry|
|A bank refuses with 429|The body is in the logs (`Enable Banking rate limited (…)`), the account in **Conti** says so, and the other accounts carry on: see `docs/sync-and-banks.md`. Every press of *Sincronizza* spends the quota, a restart does not|
|Ask the banks for data now|The **Sincronizza** button in the app's top bar (`POST /api/sync`), or `uv run amonhen sync`|
|Mark a movement without touching what the bank said|The note field in the movement sheet (`PUT /api/transactions/{id}/notes`) — the only field of a movement the app writes|
|Track an account no bank exposes (the Revolut deposit)|**Conti**: add it by hand, then a transfer rule in **Categorie e regole** with the text the bank prints and the account as *Verso* — the rule writes the other half of every transfer on it. Declare today's balance and *Ricalcola il saldo iniziale* (it previews the opening first), then turn on *Saldo dai movimenti* so the net worth reads it; correct interest with a movement. CLI: `account-flags <name> --computed-balance`|
|A purchase paid through PayPal with a card counts twice|PayPal reports the purchase but not the top-up: in **Conti** mark PayPal *Non riporta le ricariche*, then a transfer rule on the card's bank (`paypal *`, restricted to that account) towards PayPal writes the top-up. CLI: `account-flags PayPal --unreported-funding`|
|Undo a deletion|The trash under the account in Conti (`POST /api/deleted/{id}/restore`), or the account's `reimport_deleted` flag for all of them at the next sync|
|Deploy a new image to the NAS|Follow README, *Updating safely*: rehearse the release with `tools/rehearse_release.sh vX.Y.Z --api`, tag `v*` and let CI publish, snapshot right before, pin `AMONHEN_TAG`, then `docker compose pull && docker compose up -d` and verify. A schema change is one-way, so its rollback restores the snapshot as well as the tag|
|Back up the ledger, or go back to a snapshot|`uv run amonhen backup --dest <dir> [--keep N]` writes `<dir>/<2026-09-26T101500Z>/`; restoring means stopping the app, removing `amonhen.db-wal`/`-shm`, copying that folder's `amonhen.db` over the live one, and `chown 10001:10001` inside the container (README, *Backup and restore*)|
|Rehearse the first start before the NAS does|`tools/rehearse_local.sh` inside WSL: it builds from the checkout, serves `tools/eb_stub.py` as the bank, and prints what to walk in the browser|
|Map a bank's CSV layout|The **Importa** section of the app: choose the file, then the columns — or add a `CsvProfile` in `adapters/csv_adapter.py` plus a synthetic fixture when the layout must be a named profile|
|Reset an account|Delete its rows / the database file, then `sync` and `import` again|
|Re-derive the opening balance|`uv run amonhen balances` then `uv run amonhen anchor`|
|Check duplicates or gaps|`uv run amonhen validate`, `uv run amonhen balance-check`|
|Record a transfer to an account that sends no movements|Open the movement and *Segna come giroconto*: the list offers the real accounts that cannot report their own half (added by hand, or `unreported_funding`), and naming one writes the opposite movement there and pairs the two — `POST /api/transfers/mirror` with `{transaction_id, account}`, the same thing a transfer rule does. A virtual destination records the leg alone, and a connected account is refused because its half arrives by itself|
|Inspect the ledger|`sqlite3 amonhen.db` — accounts, transactions, postings, transfer_links (see *Ledger schema* above)|
|See the balances behind the net worth|`sqlite3 amonhen.db "select * from account_balances"` — written by `sync`, `balances` and `anchor`|
|Plan a month|The **Budget** section: *Aggiungi una spesa* with a description and an amount (the category can wait: a rule gives one, or it waits under *Da assegnare* in the *Per voce* view), a category's ceiling under *Per categoria* (*Da questo mese in poi* or *Solo questo mese*; without one, the items are the budget), *Più dettagli* for the full form or a past movement, *Copia dal mese prima*; `uv run amonhen budget <category> <amount> [--from YYYY-MM]` sets a default from the command line|
|Track lessons or sessions with an agreed price|**Servizi** (under *Gestione*): *Nuovo servizio* with the calendar ID, a part of the event title (or `/an expression/`) and the counterparty's IBAN. The calendar is shared read-only with the service account whose key `AMONHEN_GOOGLE_SERVICE_ACCOUNT_FILE` points at; each service reads its own days back and ahead (90 and 90 when empty, `AMONHEN_CALENDAR_LOOKBACK_DAYS` / `_AHEAD_DAYS` as defaults) and the screen says so; *Sincronizza* reads it after the banks, or `uv run amonhen services-sync`. Saving a service reads its calendar straight away, and its answer already carries the sessions: the stored `syncToken` is bound to the window *and* to the services that claimed the titles, so a new service — or one whose calendar, title or days changed — makes the read a full one. Without that, a service created after the read stayed empty forever, because an event read while nobody claimed its title is not a difference any more. A payment is linked by itself when its description carries the service's text; the others are found with the search in the service's panel|
|Work without a network|**Offline** (under *Gestione*): *Scarica la copia* for a period while online, then *Lavora offline* or just lose the signal; changes wait under *Da inviare* and *Invia…* previews them, a conflict is always the person's to decide (`docs/frontend.md`, desiderata 5.18)|
|Compare fund and PAC|**Piano** (under *Gestione*): the goals, the profile, the tax year written by hand with its sources each January, then two allocations side by side at one return you write|
|Project a goal under the three scenarios|**Piano**: write the three scenarios (*Scenari*), then *Dove si arriva* with the capital already put aside and the monthly payment — left empty it is the pace the ledger shows. Coast FI appears for a goal that may stay locked|
|Attach a movement to its invoice|**Movimenti**: open a movement and *Collega una fattura* — or **Documenti** (under *Gestione*, desiderata 5.16-bis): fatture, ricevute and bollette from Paperless (with their `Importo`) and the shop receipts of the ledger, in one list filtered by kind and searched by title or shop. Each row names the movement that pays it or offers the search that finds one; a receipt's lines open from the row (`GET /api/receipts/{id}`). The pick is always yours, and the link keeps the title as it was. `AMONHEN_PAPERLESS_URL` and `AMONHEN_PAPERLESS_TOKEN` are what let the app ask|
|Import a shop receipt|`POST /api/receipts` with the body the extraction builds (desiderata 5.19, `docs/receipts.md`): the lines in euro, the subtotal they have to sum to, and the Paperless id of the photo. A 422 means the arithmetic does not add up and nothing was written; a 409 is a receipt already here. The known sigle come from `GET /api/product-aliases`, and a new one is written with `POST /api/product-aliases` once a person has said what it is. A receipt that will never say anything about products (a hardware store, a piece of furniture) is removed with `DELETE /api/receipts/{id}` — *Documenti* → *Vedi le righe* → *Elimina questo scontrino*: its lines and discounts leave the ledger, the Paperless photo and the paid movement stay, and the duplicate key is freed so a misread import can be redone. The row leaves **Documenti** too — that list takes receipts from the ledger, not from Paperless (`INVOICE_TYPES` has no `Scontrino`) — so the photo is found only in Paperless and the movement stays unlinked|
|See the portfolio|**Portafoglio** (under *Gestione*): read only but for a month's unit value the page did not give — figures enter through `portfolio-sync` (Paperless, the class's page on Borsa Italiana, the snapshots). Declare what is held once with `instrument-add`, load an ETF's past closes once with `prices-load`. While the documents of an ETF or the fund are not there yet, `position-open` declares what it held on a date; the documents up to it are reconciled against it, and `position-open --retire` hands it back to them when they explain it all (`docs/investments.md`). The broker is read from its documents, never through a session|
|Build the image with the private parser|`PAYSLIP_PARSER_TOKEN` (read access to `payslip-parser`) in the environment for a local build, the repository secret of the same name for CI: it is mounted for one command and lands in no layer (`docs/operations.md`)|
|Draw a chart of my own, and keep the lens|**Grafici** (under *Gestione*, desiderata 5.21): choose what it measures (spese, entrate, netto, liquidità), how it divides (totale, categoria, conto, tag), the granularity (giorno, settimana, mese), the two dates and the filters, then line, bars or area. `GET /api/charts?metric=&grouping=&granularity=&from=&to=&accounts=&categories=&tags=`; a lens is saved with `POST /api/charts/views` (same name replaces it), read back with `GET /api/charts/views` and removed with `DELETE /api/charts/views/{id}`. A saved view is the lens, not the figures: reopening it reads today's ledger|
|See one product's own receipts|**Spesa per prodotto** → *Scheda* on a row (desiderata 5.20): the same figures as the row, the price chart, and the purchases with the sigla as the paper printed it, the shop, the pieces and the net line, a page at a time. `GET /api/receipt-products?product_id=&months=&offset=`; no `product_id` is *Senza prodotto*. The card also lists the sigle that read almost the same: `POST /api/receipt-products/merge` unites two products (aliases **and** the lines already imported) and `POST /api/receipt-products/{id}/sigle` attributes a sigla to one, rewriting its lines too. A name read wrong is corrected with `PATCH /api/receipt-products/{id}` (`rename_product`): it changes the name only, so the printed sigla and the lines stay where they are, and a name already in use is refused with 422 instead of merging two products|
|See what a product costs, and whether it is going up|**Spesa per prodotto** (under *Gestione*, desiderata 5.20): one *Filtri* button holds the window (6, 12, 24 months or everything), the search and the category, and the window actually read stays on screen while they are closed; each row is net spent, pieces, unit price (spent ÷ pieces) and the change against the previous window of the same length, with the month series behind *Vedi i mesi*. `GET /api/receipt-items?months=&q=&category=&limit=&offset=`; lines with no alias are counted under *Senza prodotto*, explained in words under *Come leggo questi numeri*|
|See which shop is cheaper for what|**Negozi** (under *Gestione*, desiderata 5.22): money per shop and each shop's `index` (100 = cheapest on every product in common), the products bought in two shops or more ordered by the gap per piece, the prices behind *Vedi i prezzi*. `GET /api/receipt-stores?months=&q=&category=&limit=&offset=`; a product bought in one shop only is in the shop's total but in no comparison, and a shop with no product in common has no index|
|Rename, retype or merge a payee|**Esercenti** (under *Gestione*, desiderata 5.23): the shops born from the printed signs and any other payee. *Gestisci* opens the panel: `PATCH /api/payees/{id}` with `name` (the printed sign stays) or `kind` (`negozio` / `fornitore` / `persona` / `ente` / `altro`), and `POST /api/payees/merge` moves receipts and signs of `source` into `target`. `GET /api/payees?kind=&q=&limit=&offset=` and `GET /api/payees/{id}?limit=&offset=`; Negozi, Documenti and the product card read the payee's name, not the printed sign|
|See what a category usually takes|**Statistiche**: the median and the mean over 6, 12 or 24 complete months; the **Budget** row says *di solito*, the median of the six before that month|
|Change a dashboard chart|The series in `metrics.py`, then the panel in `web/src/screens/Dashboard.tsx`; the API returns the sums, the client only draws them|
|Change a colour, a spacing or the type scale|The `:root` tokens in `web/src/styles.css`; the font and its licence are in `web/src/assets/`|
|Regenerate parsing fixtures|`uv run python tools/dump_raw.py` then `uv run python tools/anonymize_dump.py dumps`|
|Connect a new bank|**Configurazione** in the app (the drawer, or the rail above 1024), *Banca* step (`POST /api/setup/connect`, then the login happens at the bank) — or `http://<host>:8000/connect?bank=Revolut&country=IT`, the same route for a script. Then `uv run amonhen sync`, unless the wizard's *Primo sync* step already did it|
|First setup on a fresh install|The app opens on the wizard by itself while `/api/setup` answers `configured: false` — *Credenziali* (application id, PEM key, redirect URL, holder: the URL it shows is what goes into the Enable Banking dashboard), *Banca*, *Conti*, *Primo sync*, *Saldi e verifica*. `PUT /api/setup/credentials` creates `accounts.json` and `private.pem`, so there is nothing to write by hand|
|Add or change a categorization rule|The **Categorie e regole** section of the app — under the category it assigns, or *Nuova regola* for a rule with conditions or one that deletes or records a transfer (the sheet previews what it takes) — or `uv run amonhen rule-add "addebito sdd" "Bollette"` (the text the description contains, or `/an expression/`); `uv run amonhen rule-remove "addebito sdd"` releases its movements|
|Add or flag a tag, or tag movements|The block *Tag* in **Categorie e regole**, the movement's sheet, *Seleziona* in **Movimenti**, or a rule whose action is *Mette un tag*|
|Explain a concept, or change how a figure is computed|The card in `web/src/screens/Guide.tsx`, in the same change|
|Clear up a credit|**Da confermare**, *Accrediti da chiarire*: the type, the category, *Crea una regola* when it repeats|
|Rename a category|Open its row in **Categorie e regole** and change the name — or `uv run amonhen category-rename <name> <new name>`|
|Add a category|The same section, *Nuova categoria* (or the picker on a movement, or a proposal's select) — `POST /api/categories`. A category categorizes nothing by itself|
|Run the UI locally|`uv run amonhen serve` and `npm --prefix web run dev` (Vite proxies `/api`)|
|Build the PWA|`npm --prefix web run build` — the API serves `web/dist`|

## What this system deliberately does NOT have

If asked to add any of these, push back first — the desiderata excludes them
on purpose (sections 3 and 8):

- AI in the synchronous sync path, or anywhere it produces numbers
- Natural-language queries over the ledger; hand-written SQL wins
- Generative anomaly detection where a robust statistic exists
- Talking to the broker, spending forecasts, budget optimization. AmonHen opens no
  session at the broker, not even read-only: the portfolio is read from the broker's
  documents through Paperless (section 5.16, spec 1.51). The long-term
  plan is not a forecast either: its projections are arithmetic on scenarios a person
  writes, or on the historical distribution declared as such, and it shows the
  consequences of a split without proposing one
- A model inside the plan: the periodic portfolio review happens outside the app, on a
  snapshot (section 8), and tax parameters are data a person writes with their source
- Multi-user, multi-currency, sharing
- Native app (the UI is a PWA)
- Balance-only providers (Binance, Coinbase, eToro)

## Reference for deeper questions

- `desiderata-monitoring-finanziario.md` — the product definition and roadmap.
- `../bridge-bank/` — the original full implementation; useful for Enable
  Banking field semantics and transaction parsing edge cases.
- `../bridge-bank/docs/` — longer explanations of the same concepts.
