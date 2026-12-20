export type TransactionStatus = "BOOK" | "PDNG";

export interface AccountRef {
  id: number;
  name: string;
}

/** The handshake with the server: `api_version` is absent on an older one. */
export interface Health {
  status: string;
  api_version?: number;
  /** The release the server runs; the bundle carries its own. */
  version?: string;
  /** The name the review bucket has on the server: a key, not a word to show. */
  uncategorized?: string;
}

/** A run of complete months and what they say together: the server computes all of it. */
export interface SeriesStatistics {
  median: string;
  mean: string;
  min: string;
  max: string;
  /** How many of the months spent something. */
  active_months: number;
  /** One amount per entry of `Statistics.months`. */
  series: string[];
}

export interface CategoryStatistics extends SeriesStatistics {
  category: string;
}

/** Desiderata 5.15: spending per category over the last complete months. */
export interface Statistics {
  applied: { months: number; available: number };
  months: string[];
  /** Null while no month has finished. */
  total: SeriesStatistics | null;
  categories: CategoryStatistics[];
}

export interface Account extends AccountRef {
  type: string;
  balance: string;
  /** The bank expects the account below zero on that date: an advisory, not a state. */
  forecast: { date: string; balance: string } | null;
  /** Balance types the bank declared that nothing reads: neither checked nor counted. */
  unrecognized_balances: { type: string; date: string; balance: string }[];
  /** Since when the bank refuses this account for too many requests. */
  sync_limit: { since: string; last_read: string | null } | null;
  investment: boolean;
  /** On: the next sync writes back the movements deleted from this account. */
  reimport_deleted: boolean;
  /**
   * On: the net worth reads this account's balance from its movements instead of
   * from a declared figure — for an account no bank reports, like a deposit fed
   * only by the transfers a rule writes on it.
   */
  computed_balance: boolean;
  /**
   * On, for a connected wallet that reports what it paid but never the top-up
   * that paid for it (PayPal on a card): a transfer rule writes that top-up.
   */
  unreported_funding: boolean;
  opening_date: string | null;
  /** The figure the ledger starts from, or null while nothing anchors it. */
  opening_balance: string | null;
  /** Seen by a sync: Enable Banking knows it, so a period can be asked for it. */
  connected: boolean;
  /** The 5.4 invariant per account: what the bank declared, and whether we agree. */
  verification: AccountVerification;
}

/** The flags of an account a person flips in Conti. */
export type AccountFlags = Partial<
  Pick<Account, "investment" | "reimport_deleted" | "computed_balance" | "unreported_funding">
>;

/** A real account added by hand: the broker, or a bank that is not connected. */
export interface NewAccount {
  name: string;
  institution?: string;
  currency?: string;
  opening_balance?: string;
  opening_date?: string;
}

/** A balance read off the bank, and which of its two figures it is. */
export interface Declaration {
  date: string;
  balance: string;
  kind: "available" | "booked";
}

/** What anchoring the opening to a declaration would move, before it is written. */
export interface OpeningPreview {
  current_balance: string | null;
  current_date: string | null;
  opening_balance: string;
  opening_date: string;
  /** The difference the 5.4 check stops reporting once the opening absorbs it. */
  change: string;
}

/**
 * One assertion per kind of declaration: the bank's available figure counts the
 * pending movements and its booked figure does not, so a failure says whether to
 * look at the pending rows or at duplicates and gaps.
 */
export interface DeclaredBalanceCheck {
  /** The difference is the movements a person deleted, and nothing else. */
  explained: boolean;
  /** What those deleted movements would have added to this figure, signed. */
  suppressed: string;
  suppressed_count: number;
  kind: "available" | "booked";
  source: string;
  date: string;
  declared: string;
  computed: string;
  difference: string;
  ok: boolean;
}

export type AccountVerification =
  | { state: "verified"; date: string; checks: DeclaredBalanceCheck[] }
  /** Reconciled except for what somebody deleted here, by hand. */
  | { state: "suppressed"; date: string; checks: DeclaredBalanceCheck[] }
  | { state: "mismatch"; date: string; checks: DeclaredBalanceCheck[] }
  | { state: "unverified"; date: null; checks: DeclaredBalanceCheck[] };

/** One account's part of a sync: what it returned, and what the ledger made of it. */
export interface SyncAccountResult {
  account: string;
  fetched: number;
  balances: number;
  /** How the movements were absorbed: `inserted`, `promoted`, `duplicate`, … */
  actions: Record<string, number>;
  error: string | null;
  rate_limited: boolean;
  /** The last read that worked, when `rate_limited`. */
  last_read: string | null;
  /** The sync's own 5.4 sentence, when the ledger and the bank disagreed. */
  balance_mismatch: string | null;
  /** The opening the sync derived from the bank's first figure, on that run only. */
  anchored: string | null;
  verification: AccountVerification | null;
}

/** What a sync wrote, per account, with what it could not read. */
export interface SyncOutcome {
  accounts: SyncAccountResult[];
  transfers_linked: number;
  rules_applied: number;
  passthrough_legs: number;
  errors: string[];
  /** What each calendar of a tracked service did after the banks (desiderata 5.17). */
  calendars: CalendarOutcome[];
}

/** One window of a period sync: what the bank returned, or why it did not. */
export interface PeriodWindow {
  from: string;
  to: string;
  fetched: number;
  error: string | null;
}

/** What writing a movement does, as the ledger answers it. */
export type RecordAction =
  | "inserted"
  | "duplicate"
  | "promoted"
  | "updated"
  | "suppressed"
  | "reimported"
  | "held"
  | "discarded";

/** One movement of a period preview, with what writing it would do. */
export interface PeriodMovement {
  date: string;
  amount: string;
  description: string;
  status: TransactionStatus;
  action: RecordAction;
  /** The row a probable duplicate resembles, and the path that wrote it. */
  twin_description: string | null;
  twin_source: string | null;
}

/** A sync of one account over a chosen period, or its preview. */
export interface PeriodSyncOutcome {
  account: string;
  from: string;
  to: string;
  preview: boolean;
  windows: PeriodWindow[];
  actions: Partial<Record<RecordAction, number>>;
  /** Filled by the preview only. */
  movements: PeriodMovement[];
  /** Probable duplicates of an import still waiting for a person, on this account. */
  held: number;
  transfers_linked: number;
  passthrough_legs: number;
  rules_applied: number;
  error: string | null;
  balance_mismatch: string | null;
  errors: string[];
  verification: AccountVerification;
}

/** A movement a period sync did not write: it looks like one an import wrote. */
export interface HeldMovement {
  id: number;
  account_id: number;
  account: string;
  date: string;
  amount: string;
  description: string;
  twin_id: number | null;
  twin_description: string | null;
  twin_source: string | null;
  twin_source_file: string | null;
}

export interface Category {
  id: number;
  name: string;
  episodic: boolean;
  essential: boolean;
  income: boolean;
  /** Money in on it covers every expense: it takes the total down, and no category. */
  contribution: boolean;
  description: string | null;
}

export interface Split {
  category: string;
  amount: string;
}

/**
 * What a leg is attached to. `target` is the account the other half sits on for
 * a pair, and the declared destination the money was recorded into when the
 * other half is not in the ledger — an own account that is not connected here,
 * or somebody else's money passing through. `proposed` is waiting for an answer;
 * a link a person made or confirmed is `confirmed`.
 */
export interface TransferDetail {
  kind: "pair" | "passthrough";
  target: string;
  state: "proposed" | "confirmed";
  /** The other leg, for a pair. Null when the other half is not in the ledger. */
  leg_id: number | null;
  /** A transfer rule wrote the other half: the pair is undone by changing the rule. */
  by_rule: boolean;
}

export interface Transaction {
  id: number;
  date: string;
  amount: string;
  description: string;
  merchant: string | null;
  status: TransactionStatus;
  account: AccountRef;
  category: string | null;
  splits: Split[];
  /** Null when the row is not a transfer leg at all. */
  transfer: TransferDetail | null;
  counterparty: string | null;
  source: string;
  /** The note a person wrote on this movement; the only field they may write. */
  notes: string | null;
  tags: string[];
  /** The paperwork behind the movement, as Paperless holds it. */
  documents: TransactionDocument[];
  /** Offline only: a change made on the phone and not sent yet touches this movement. */
  pending_offline?: boolean;
  /** Queue only: what the automatic passes already made of this row. */
  review_state?: ReviewState;
  /** Queue only: the category a pending proposal suggests, if any. */
  proposed_category?: string | null;
}

/** `proposed`: something is waiting for a decision. `unhandled`: nothing was. */
export type ReviewState = "proposed" | "unhandled";

/**
 * A movement taken out of the ledger. `unlinked_pair` says a transfer was
 * undone with it: the other leg is spending again, and the row that said so is
 * gone, so the app has to tell the person rather than let it look untouched.
 */
export interface Deletion {
  id: number;
  unlinked_pair: boolean;
}

/** Where an own transfer put the money: what it holds and since when. */
export interface VirtualAccount {
  id: number;
  name: string;
  /** Positive when money went in: the sum of the postings on it. */
  balance: string;
  movements: number;
  first_date: string | null;
  last_date: string | null;
}

/** A deleted movement as the trash reads it: enough to recognise, and to undo. */
export interface DeletedMovement {
  id: number;
  account: AccountRef;
  date: string;
  amount: string;
  description: string;
  merchant: string | null;
  status: TransactionStatus;
  notes: string | null;
  /** When it was deleted, ISO: the list says it without a time of day. */
  deleted_at: string;
}

export interface TransferCandidate {
  confidence: string;
  method: string;
  leg_a: Transaction;
  leg_b: Transaction;
}

export interface ReviewQueue {
  uncategorized: Transaction[];
  uncategorized_total: number;
  proposed_total: number;
  unhandled_total: number;
  /** Accounts with rows in the backlog: the filter offers only real choices. */
  accounts: AccountRef[];
  transfers: TransferCandidate[];
  transfers_total: number;
  proposals_total: number;
  /** Settled money in nobody has decided yet; the list's filters leave it alone. */
  credits: Transaction[];
  credits_total: number;
}

export interface TransactionPage {
  total: number;
  /** How many an `everyday` list left out; 0 for any other list. */
  hidden: number;
  items: Transaction[];
}

/**
 * What the server actually applied to a reading, echoed back so the client
 * never has to guess what it is looking at.
 */
export interface Applied {
  accounts: string[];
  categories: string[];
  tags: string[];
  from?: string;
  to?: string;
}

/**
 * The dashboard filters: a period in months, and what to read. Account names
 * narrow everything that belongs to an account; category names narrow the
 * spending alone. Both empty means the whole ledger.
 */
export interface DashboardFilters {
  from: string;
  to: string;
  accounts: string[];
  categories: string[];
  tags: string[];
}

export interface Metrics {
  currency: string;
  applied: Applied;
  period: { start: string; end: string };
  months_of_history: number;
  partial: boolean;
  episodic_partial: boolean;
  recurring_burn: string | null;
  episodic_accrual: string | null;
  expected_burn: string | null;
  liquidity: string | null;
  runway_months: string | null;
  essential_monthly: string | null;
  discretionary_monthly: string | null;
  contributions_monthly: string | null;
}

/** One category of the month in progress, against its own usual pace. */
export interface MonthCategory {
  category: string;
  spent: string;
  /** What it had reached by this day, in the middle of the months before. */
  usual: string;
}

/** The month in progress against the same point of the months before it. */
/** What a stretch of days cost and brought in: the top of the dashboard. */
export interface PeriodSummary {
  from: string;
  to: string;
  /** Everything that went out, rare spending included, gross of contributions. */
  spent: string;
  /** The part of the contributions that covered something: `spent - contributions = net`. */
  contributions: string;
  net: string;
  income: string;
  /** `income - net`. */
  balance: string;
}

export interface MonthReading {
  currency: string;
  applied: Applied;
  summary: {
    current: PeriodSummary;
    previous_to_date: PeriodSummary;
    previous: PeriodSummary;
  };
  month: string;
  day: number;
  /** Rare spending and contributions are outside both figures: each has a line of its own. */
  spent: string;
  usual: string | null;
  rare: string;
  contributions: string;
  /** What is left of `spent` once the contributions are taken off. */
  net: string;
  months_compared: number;
  categories: MonthCategory[];
}

/** A free label on a movement; its two flags mean what a category's mean. */
/** A document of Paperless linked to a movement, with the title it had when linked. */
export interface TransactionDocument {
  paperless_id: number;
  title: string;
  created: string | null;
  kind: string | null;
}

/**
 * One row of the Documenti list: a fattura, una bolletta, una ricevuta sanitaria o
 * uno scontrino, with the movement that pays it. The scontrini come dal ledger, gli
 * altri da Paperless: la riga ha la stessa forma perché la lista è una sola.
 */
export interface PaperworkRow {
  /** The document type as Paperless or the receipt calls it. */
  kind: string;
  title: string;
  /** The document's own date (YYYY-MM-DD): `created` on Paperless, the shopping day here. */
  date: string | null;
  /** Who issued it: Paperless's correspondent, or the shop of a receipt. */
  issuer: string | null;
  amount: string | null;
  /** Only on a receipt paid in meal vouchers only: the card saw nothing. */
  vouchers_only?: boolean;
  /** Only on a receipt: what of the total was paid with meal vouchers, if any. */
  meal_vouchers?: string | null;
  paperless_id: number | null;
  /** Only on a receipt: what `/api/receipts/{id}` answers with its lines. */
  receipt_id: number | null;
  movements: InvoiceMovement[];
}

export interface PaperworkPage {
  configured: boolean;
  kind: string;
  total: number;
  limit: number;
  offset: number;
  items: PaperworkRow[];
}

/** One month of a product bought with the receipts: what it cost, how much of it. */
export interface ReceiptItemMonth {
  month: string;
  spent: string;
  pieces: string;
  unit_price: string | null;
}

/** One product in the receipts, and where its price is going (desiderata 5.20). */
export interface ReceiptItemRow {
  /** The key its card opens with: null on a line no alias explains yet. */
  product_id: number | null;
  /** Null on a line no alias explains yet: the money is counted, the name is not there. */
  product: string | null;
  category: string | null;
  spent: string;
  /** What the discounts took off, positive. */
  saved: string;
  pieces: string;
  receipts: number;
  shops: string[];
  /** The average price of one piece in the window, and the one paid the last time. */
  unit_price: string | null;
  last_unit_price: string | null;
  last_seen: string | null;
  /** How the unit price moved against the previous window of the same length, in percent. */
  change: string | null;
  months: ReceiptItemMonth[];
}

/** One purchase of a product: the line as the paper printed it. */
export interface ReceiptPurchase {
  date: string;
  store: string;
  sigla: string;
  quantity: string;
  unit_price: string | null;
  /** The line net of the discounts printed under it. */
  net: string;
}

/** A sigla that looks like this product without being it yet: shown, never united. */
export interface SimilarSigla {
  /** `product`: another product to merge into this one. `sigla`: a line to attribute. */
  kind: "product" | "sigla";
  product_id: number | null;
  name: string | null;
  category: string | null;
  sigla: string;
  /** How alike they read, as a whole percentage. */
  score: string;
  purchases?: number;
  spent?: string;
}

/** Desiderata 5.20: one product's card — the numbers, the months, the receipts. */
export interface ReceiptProductCard {
  product: { id: number | null; name: string | null; category: string | null };
  period: { months: number; from: string; to: string; text: string };
  previous: { from: string; to: string };
  summary: {
    spent: string;
    saved: string;
    pieces: string;
    purchases: number;
    receipts: number;
    shops: string[];
  };
  unit_price: string | null;
  last_unit_price: string | null;
  last_seen: string | null;
  change: string | null;
  months: ReceiptItemMonth[];
  similar: SimilarSigla[];
  total: number;
  limit: number;
  offset: number;
  purchases: ReceiptPurchase[];
}

export interface ReceiptItemsPage {
  /** The window as the server read it, said in a sentence (`text`). */
  period: { months: number; from: string; to: string; text: string };
  previous: { from: string; to: string };
  summary: {
    spent: string;
    saved: string;
    pieces: string;
    products: number;
    receipts: number;
    unmapped_lines_spent: string;
  };
  total: number;
  limit: number;
  offset: number;
  items: ReceiptItemRow[];
}

/** One shop: what its receipts add up to, and how it compares on the products in common. */
export interface ShopRow {
  store: string;
  spent: string;
  saved: string;
  pieces: string;
  receipts: number;
  lines: number;
  products: number;
  unmapped_lines_spent: string;
  /** 100 is the cheapest on every product in common; null when there is none. */
  index: string | null;
  index_products: number;
}

/** One shop's price for a product, and whether it is the cheapest of them. */
export interface ShopPrice {
  store: string;
  unit_price: string;
  pieces: string;
  spent: string;
  cheapest: boolean;
}

/** A product bought in at least two shops: the only case where a comparison exists. */
export interface ProductComparison {
  product_id: number;
  product: string | null;
  category: string | null;
  gap: string;
  gap_percent: string | null;
  shops: ShopPrice[];
}

export interface ReceiptStoresPage {
  period: { months: number; from: string; to: string; text: string };
  summary: {
    spent: string;
    saved: string;
    pieces: string;
    receipts: number;
    shops: number;
    products: number;
    compared: number;
    unmapped_lines_spent: string;
  };
  total: number;
  limit: number;
  offset: number;
  stores: ShopRow[];
  items: ProductComparison[];
}

/** Who the money went to: a shop, a supplier, a person, an institution. */
export interface PayeeRow {
  id: number;
  name: string;
  kind: string;
  kind_label: string;
  receipts: number;
  spent: string;
  first_seen: string | null;
  last_seen: string | null;
  aliases: number;
}

/** One printed sign that points at a payee (the receipt's store name). */
export interface PayeeAlias {
  raw_name: string;
  created_at: string;
}

/** One receipt of a payee, with the sign as the paper printed it. */
export interface PayeeReceipt {
  id: number;
  date: string;
  printed_name: string;
  amount: string;
}

export interface PayeeCard {
  id: number;
  name: string;
  kind: string;
  kind_label: string;
  spent: string;
  first_seen: string | null;
  last_seen: string | null;
  aliases: PayeeAlias[];
  total: number;
  limit: number;
  offset: number;
  receipts: PayeeReceipt[];
}

export interface PayeePage {
  total: number;
  limit: number;
  offset: number;
  items: PayeeRow[];
}

/** One line of a receipt, as the paper printed it (desiderata 5.19). */
export interface ReceiptLine {
  line: number;
  raw_description: string;
  product: string | null;
  category: string | null;
  quantity: string;
  unit_price: string | null;
  line_total: string;
  vat_code: string | null;
  not_for_sale: boolean;
  discounts: { amount: string; percent: string | null; type: string }[];
}

export interface ReceiptDetail {
  id: number;
  store: { name: string; address: string | null; vat_number: string | null };
  datetime: string | null;
  subtotal: string;
  total: string | null;
  /** Pagato con buoni pasto: la parte che la banca non ha visto, e quanti buoni. */
  meal_vouchers: string | null;
  meal_voucher_count: number | null;
  /** Quanto ha pagato la carta: il totale meno i buoni pasto. */
  card_amount: string;
  /** What the discounts took off, positive. */
  saved: string;
  paperless_document_id: number | null;
  created_at: string;
  items: ReceiptLine[];
  movement: InvoiceMovement | null;
  /** How the receipt stands with its payment, in words (`linked`, `none`, …). */
  match: { status: string; text: string; candidates: InvoiceMovement[] };
}

/** How far from a document its payment may sit, in days on each side (5.16-bis). */
export interface DocumentRule {
  correspondent: string;
  before_days: number;
  after_days: number;
  /** The window as a sentence: «da 40 giorni prima a 20 giorni dopo il documento». */
  window: string;
  match_text: string | null;
  active: boolean;
}

/** What one pass of the rules did, and what it left to a person. */
export interface DocumentLinkResult {
  linked: number;
  ambiguous: number[];
  skipped: number;
}

export interface InvoiceMovement {
  id: number;
  date: string;
  amount: string;
  description: string;
}

/** One hit of a Paperless search: the document plus who issued it. */
export interface PaperlessHit extends TransactionDocument {
  correspondent: string | null;
}

export interface Tag extends Category {
  movements: number;
}

/** One slice of the spending pie: a category and what it took this month. */
export interface CategorySpend {
  category: string;
  amount: string;
}

export interface Spending {
  currency: string;
  applied: Applied;
  period: { start: string; end: string };
  total: string;
  /** Each slice is what that category took in the whole period. */
  categories: CategorySpend[];
}

/** One month of the income/expense chart; `partial` marks the month in progress. */
export interface MonthlyFlow {
  month: string;
  income: string;
  expenses: string;
  partial: boolean;
}

export interface Flows {
  currency: string;
  applied: Applied;
  months: MonthlyFlow[];
}

/** A balance the bank reported, never a reconstructed one. */
export interface NetWorthPoint {
  date: string;
  total: string;
}

export interface AccountBalance {
  account: string;
  date: string;
  balance: string;
}

export interface NetWorth {
  currency: string;
  applied: Applied;
  points: NetWorthPoint[];
  accounts: AccountBalance[];
}

export type TransferDecision = "confirm" | "reject";

/** The names a leg can be recorded into: declared in the config, or already used. */
export interface TransferLabels {
  configured: string[];
  recorded: string[];
  /** Real accounts added by hand: a rule writes the other half of the movement there. */
  accounts: string[];
}

export interface TransferUnlink {
  /** The declared destination the leg pointed at, when it was a lone leg. */
  released: string | null;
  /** True when a sync re-applies that label, so unlinking it will not stick. */
  configured: boolean;
  transaction: Transaction;
}

/** Read in this order: what cannot be skipped first, what can wait last. */
export type BudgetPriority = "essential" | "important" | "deferrable";

/** An expense planned inside a category's budget for one month (desiderata 5.12). */
export interface BudgetItem {
  id: number;
  /** null while the item waits for a category. */
  category_id: number | null;
  month: string;
  description: string;
  amount: string;
  /** A day inside the item's month, or null when it has none. */
  date: string | null;
  priority: BudgetPriority;
  note: string | null;
  /** Read in priority order, whether it still fits the budget; null without one. */
  fits: boolean | null;
}

/** A category's budget for one month, as the server computed it. */
export interface Budget {
  id: number;
  category: string;
  /**
   * What holds this month: the override, else the default, else — with items and
   * no ceiling written — what the items add up to.
   */
  budget: string | null;
  /** Where `budget` comes from; null without one. */
  source: "override" | "default" | "items" | null;
  /** The default the category holds this month, written in this or an earlier one. */
  default: string | null;
  /** This month's own budget, when it has one. */
  override: string | null;
  /** The category's median month before this one; null with nothing to read it from. */
  usual: string | null;
  /** The mean of the same months. */
  usual_mean: string | null;
  spent: string;
  /** null when there is no budget; negative when the month is over budget. */
  remaining: string | null;
  /** The sum of the items. */
  planned: string;
  /** The budget the items leave; negative when they exceed it, null without one. */
  free: string | null;
  over_plan: boolean;
  items: BudgetItem[];
}

/** The month's budgets added up, and the months before read the same way. */
export interface BudgetTotal {
  /** The ceilings of the categories that have one. */
  budget: string;
  /** Every category's spending this month. */
  spent: string;
  /** The spending of the categories that have a budget. */
  budgeted_spent: string;
  /** Every item of the month, assigned or not. */
  planned: string;
  /** The items still waiting for a category. */
  unassigned: string;
  /** How many categories have a budget. */
  categories: number;
  /** The whole spending's median and mean month. */
  usual: string | null;
  usual_mean: string | null;
  /** The categories with a budget, read as one series. */
  budgeted_usual: string | null;
  budgeted_usual_mean: string | null;
}

/** One month of budgets whole, as every budget endpoint answers it. */
export interface BudgetMonth {
  month: string;
  /** The complete months the usuals are read from; null bounds with none. */
  window: { from: string | null; to: string | null; months: number };
  categories: Budget[];
  /** Items written without a category no rule could give. */
  unassigned: BudgetItem[];
  total: BudgetTotal;
}

/** What a planned expense is written with, new or edited. */
export interface BudgetItemDraft {
  /** null: a category rule on the description decides, or it waits. */
  category_id: number | null;
  month: string;
  description: string;
  amount: string;
  date: string | null;
  priority: BudgetPriority;
  note: string | null;
}

export interface Anomaly {
  transaction_id: number;
  date: string;
  merchant: string;
  category: string;
  amount: string;
  median: string;
  mad: string;
  score: string;
  method: "mad" | "p95";
  /** Ready-to-show Italian explanation built by the backend. */
  sentence: string;
}

/** What a proposal would settle: a merchant's waiting movements, and their span. */
/** One movement a proposal would decide, as the bank printed it. */
export interface StakeMovement {
  id: number;
  date: string;
  /** What left the account, without its sign: the queue holds outflows only. */
  amount: string;
  description: string;
  account: string;
}

export interface SuggestionStake {
  movements: number;
  total: string;
  /** Null when nothing is waiting for this merchant any more. */
  first_date: string | null;
  last_date: string | null;
  /** The movements behind the figure, oldest first. */
  items: StakeMovement[];
}

export interface Suggestion {
  merchant: string;
  category: string;
  source: "classifier" | "llm";
  created_at: string;
  /** What accepting or rejecting decides: usually more than one movement. */
  stake: SuggestionStake;
}

export type SuggestionDecision = "accept" | "dismiss";

/** What a decision did: the category it assigned, the rule it wrote when one was
 * asked for, and how many movements that rule holds. A dismissal did nothing. */
export interface SuggestionDecisionOutcome {
  merchant: string;
  decision: SuggestionDecision;
  category: string | null;
  rule: string | null;
  movements: number;
}

/** What a rule does to the movements it matches. */
export type RuleAction = "category" | "delete" | "transfer" | "tag";

/**
 * A saved rule and how many movements it currently holds: a text, the conditions
 * that narrow it, and what follows. `target` is the category or the destination;
 * `category` repeats it for a category rule only.
 */
export interface Rule {
  id: number;
  pattern: string;
  action: RuleAction;
  target: string | null;
  category: string | null;
  account_id: number | null;
  account: string | null;
  /** Sizes, sign left out: "between 5 and 10 euro". */
  amount_min: string | null;
  amount_max: string | null;
  count: number;
}

/** A rule as the editor writes it; `id` changes that rule instead of matching by text. */
export interface RuleDraft {
  id?: number | null;
  pattern: string;
  action: RuleAction;
  target: string | null;
  account_id: number | null;
  amount_min: string | null;
  amount_max: string | null;
}

/** The movements a rule would take, before it is written. */
export interface RulePreview {
  count: number;
  items: { id: number; date: string; amount: string; description: string; account: string }[];
}

export interface BatchDeletion {
  deleted: number;
  unlinked_pairs: number;
}

export interface BatchCategory {
  categorized: number;
  skipped: number;
}

export interface AccountDeletion {
  name: string;
  movements: number;
  /** True when the account was also taken out of the sync's configuration. */
  disconnected: boolean;
}

/** What the first setup still has to write, as the machine key that names it. */
export type SetupRequirement = "application_id" | "private_key" | "accounts";

/** One entry of the configuration file: an account an authorization found. */
export interface ConfiguredAccount {
  /** Enable Banking's own identifier: how the entry is renamed or dropped. */
  account_uid: string;
  /** The ledger's name for the account, which is what a rename decides. */
  name: string;
  institution: string;
  country: string;
  /** From when the movements are imported; null imports everything. */
  start_sync_date: string | null;
  /** When the consent stops working, as the bank reported it. */
  session_expiry: string | null;
}

/** What the last authorization wrote, so the return from the bank is visible. */
export interface SetupLastConnect {
  when: string;
  /** Per account: added by this authorization, or an existing consent renewed. */
  written: { account: string; action: "added" | "refreshed" }[];
}

/**
 * The configuration as the server sees it, the file that does not exist yet
 * included: `missing` names what has to be written before the app can work, and
 * `configured` is true exactly when nothing is missing.
 */
export interface SetupState {
  configured: boolean;
  missing: SetupRequirement[];
  application_id: string;
  redirect_url: string;
  account_holder_name: string;
  /** Where the private key was written; the key itself never travels back. */
  pem_path: string;
  key_loads: boolean;
  accounts: ConfiguredAccount[];
  last_connect: SetupLastConnect | null;
}

/** The credentials the first step collects; the key only when it is being set. */
export interface SetupCredentials {
  application_id: string;
  redirect_url: string;
  account_holder_name?: string;
  private_key?: string;
}

/** One bank an authorization can be started for, by its exact ASPSP name. */
export interface SetupBank {
  name: string;
  country: string;
}

/** The banks one country has, already filtered and sorted by the server. */
export interface SetupBanks {
  country: string;
  banks: SetupBank[];
}

/** One row of a CSV as the chosen mapping reads it, before anything is written. */
export interface CsvPreviewRow {
  line: number;
  date: string;
  amount: string;
  description: string;
}

/** A row the mapping could not read: the line in the file and why. */
export interface CsvRejectedRow {
  line: number;
  reason: string;
}

/** What the file would become: the columns to choose from, and the first rows. */
export interface CsvPreview {
  ready: boolean;
  problem: string | null;
  columns: string[];
  rows: CsvPreviewRow[];
  parsed: number;
  rejected: CsvRejectedRow[];
}

/** What the import wrote, and what it left alone. */
export interface CsvImportOutcome {
  account: string;
  filename: string;
  parsed: number;
  /** How many rows each thing happened to: inserted, duplicate, and the rest. */
  actions: Record<string, number>;
  rejected: CsvRejectedRow[];
  passthrough: number;
  rules: number;
}

/** Desiderata 5.16: a goal as it holds today. */
export interface Goal {
  series: number;
  name: string;
  amount: string;
  target_date: string;
  liquidity: string;
  valid_from: string;
}

export interface GoalDraft {
  series: number | null;
  name: string;
  amount: string;
  target_date: string;
  liquidity: string;
  valid_from: string;
}

export interface ProfileFact {
  key: string;
  label: string;
  kind: string;
  value: string | null;
  valid_from: string | null;
}

export interface TaxYear {
  year: number;
  complete: boolean;
  values: { key: string; value: string; source: string }[];
}

export interface Plan {
  today: string;
  goals: Goal[];
  liquidity_kinds: string[];
  profile: ProfileFact[];
  tax: {
    current_year: number;
    /** The latest complete year up to this one, or null: never filled from another year. */
    used_year: number | null;
    current_missing: string[];
    keys: { key: string; label: string; kind: string }[];
    years: TaxYear[];
  };
  margin: {
    months: number;
    partial: boolean;
    total: string;
    yearly: string | null;
    ordinary_monthly: string | null;
    series: { month: string; income: string; margin: string }[];
  };
  /** The three scenarios in reading order; a figure is null until it is written. */
  scenarios: { name: string; real_return: string | null; inflation: string | null }[];
  /** What went into investments each month, over the complete months the ledger has. */
  observed: { months: number; monthly: string | null };
}

export interface AllocationOutcome {
  fund: string;
  pac: string;
  yearly: string;
  employer: string;
  employer_lost: boolean;
  deductible: string;
  cap_room: string;
  tax_saving: string;
  exit_rate: string;
  fund_net: string;
  pac_net: string;
  fund_reachable: boolean;
  reachable: string;
}

export interface Comparison {
  goal: Goal;
  years: number;
  return_rate: string;
  tax_year: number;
  tax_missing_year: number | null;
  margin_yearly: string | null;
  allocations: AllocationOutcome[];
}

export interface ScenarioOutcome {
  scenario: string;
  real_return: string;
  inflation: string;
  value: string;
  reaches: boolean;
  shortfall: string;
  needed_monthly: string;
  goal_nominal: string;
}

export interface GoalProjection {
  goal: Goal;
  months: number;
  projections: ScenarioOutcome[];
  coast: { scenario: string; capital: string; reached: boolean } | null;
  note?: string;
}

export interface Projection {
  start: string;
  monthly: string;
  monthly_observed: boolean;
  scenario: string;
  goals: GoalProjection[];
}

/** Desiderata 5.16: the portfolio, read only. Rates are percents as text, null when they cannot be read. */
export interface PortfolioPosition {
  name: string;
  kind: string;
  units: string;
  price: string | null;
  price_date: string | null;
  value: string | null;
  paid: string | null;
  twr: string | null;
  mwr: string | null;
  note: string | null;
}

export interface Reconciliation {
  label: string;
  expected: string;
  actual: string | null;
  difference: string | null;
  unit: string;
  note: string | null;
}

export interface Portfolio {
  today: string;
  positions: PortfolioPosition[];
  total: { value: string; mwr: string | null; twr: string | null };
  fund: { withheld: string; invested: string; in_transit: string } | null;
  reconciliations: Reconciliation[];
  series: { month: string; liquidity: string; portfolio: string; total: string; instruments: number }[];
  missing: string[];
  /** Complete months the fund held units in and has no unit value for: a person writes them. */
  nav_missing: string[];
}

/** Desiderata 5.17: one calendar read by the sync, or why it was not. */
export interface CalendarOutcome {
  calendar_id: string;
  /** Events the calendar returned for the window, sessions or not. */
  events: number;
  written: number;
  cancelled: number;
  error: string | null;
  /** The days this read asked for: the widest its services need. */
  start: string | null;
  end: string | null;
}

export type ServiceKind = "lezione" | "seduta" | "altro";
export type ServiceBilling = "sessione" | "ora";
export type ServiceDirection = "entrata" | "uscita";
export type SessionState = "pagata" | "parziale" | "da_pagare" | "futura" | "annullata" | "chiusa";

/** What a service is, as it is written. */
export interface ServiceDraft {
  name: string;
  kind: ServiceKind;
  direction: ServiceDirection;
  rate: string;
  calendar_id: string;
  title_pattern: string;
  /** The text a movement's description carries to pay this service. */
  match_text: string | null;
  /** `sessione`: the rate once; `ora`: the rate for each hour the event lasts. */
  billing: ServiceBilling;
  /** The hours an hourly service bills when the event carries no end. */
  default_hours: string;
  /** Ask the sessions already written again, recomputing their amounts. */
  recalculate: boolean;
  /** How far this service's calendar is read; null is the ledger's default. */
  lookback_days: number | null;
  ahead_days: number | null;
  active: boolean;
}

/** A service with its balance: due is the valid sessions up to today, paid the linked payments. */
export interface ServiceSummary extends ServiceDraft {
  id: number;
  due: string;
  paid: string;
  balance: string;
  sessions_due: number;
  sessions_unpaid: number;
}

export interface ServiceSession {
  event_id: string;
  start: string;
  summary: string;
  /** The length the calendar gave, in hours; null when the event has no end. */
  hours: string | null;
  /** How and why a session was closed by hand; null when it was not. */
  note: string | null;
  amount: string;
  covered?: string;
  state: SessionState;
}

export interface ServicePayment {
  transaction_id: number;
  date: string;
  amount: string;
  description: string;
  counterparty: string | null;
  /** Linked by the service's text, not by hand. */
  by_rule: boolean;
}

export interface ServiceDetail extends ServiceSummary {
  sessions: ServiceSession[];
  cancelled: ServiceSession[];
  payments: ServicePayment[];
}

export interface ServiceList {
  services: ServiceSummary[];
  calendar_configured: boolean;
  /** The days a read covers for a service that asks for none of its own. */
  default_window: CalendarWindow;
}

export interface CalendarWindow {
  start: string;
  end: string;
  lookback_days: number;
  ahead_days: number;
}

export interface PaymentCandidate {
  id: number;
  date: string;
  amount: string;
  description: string;
  counterparty: string | null;
}

export interface PaymentCandidatePage {
  items: PaymentCandidate[];
  total: number;
}

/** Desiderata 5.21: a chart built by choosing a lens, and the views that keep one. */
export type ChartMetric = "spending" | "income" | "net" | "liquidity";
export type ChartGrouping = "total" | "category" | "account" | "tag";
export type ChartGranularity = "day" | "week" | "month";

/** The lens: what is drawn, in what buckets, over which period, with which filter. */
export interface ChartSpec {
  metric: ChartMetric;
  grouping: ChartGrouping;
  granularity: ChartGranularity;
  from: string;
  to: string;
  accounts: string[];
  categories: string[];
  tags: string[];
}

export interface ChartSeries {
  name: string;
  /** Null is a bucket nobody observed: a liquidity before its first balance. */
  values: Array<string | null>;
  total: string;
}

export interface ChartPayload {
  metric: ChartMetric;
  grouping: ChartGrouping;
  granularity: ChartGranularity;
  period: { from: string; to: string; days: number; text: string };
  applied: { accounts: string[]; categories: string[]; tags: string[] };
  buckets: string[];
  /** Where the ledger's data really starts, when it is later than `period.from`. */
  covered: { first: string | null };
  series: ChartSeries[];
  /** How many series were summed into the last one. */
  collapsed: number;
  /** A tag is not a partition: two tags on one movement count twice. */
  overlapping: boolean;
}

export interface SavedChart {
  id: number;
  name: string;
  spec: ChartSpec;
  created_at: string;
}
