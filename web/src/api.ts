import { ApiError } from "./apiError";
import { offlineApi } from "./offline/api";
import { isOffline, whenReady } from "./offline/session";
import type { CategoryFlags } from "./useCategories";
import type {
  Account,
  AccountFlags,
  Anomaly,
  BudgetMonth,
  BudgetItemDraft,
  Category,
  CsvImportOutcome,
  CsvPreview,
  DashboardFilters,
  DocumentLinkResult,
  DocumentRule,
  Declaration,
  Flows,
  Spending,
  Health,
  Metrics,
  MonthReading,
  NetWorth,
  NewAccount,
  OpeningPreview,
  ReviewQueue,
  ReviewState,
  Rule,
  RuleDraft,
  RulePreview,
  BatchDeletion,
  BatchCategory,
  AccountDeletion,
  SetupBanks,
  SetupCredentials,
  SetupState,
  Statistics,
  Plan,
  GoalDraft,
  Comparison,
  Projection,
  Portfolio,
  ServiceList,
  ServiceDetail,
  ServiceDraft,
  PaperworkPage,
  ReceiptDetail,
  ReceiptItemsPage,
  ReceiptStoresPage,
  PayeeCard,
  PayeePage,
  ReceiptProductCard,
  PaperlessHit,
  PaymentCandidatePage,
  CalendarOutcome,
  CalendarWindow,
  ChartPayload,
  ChartSpec,
  SavedChart,
  Suggestion,
  Tag,
  DeletedMovement,
  Deletion,
  SuggestionDecision,
  SuggestionDecisionOutcome,
  SyncOutcome,
  PeriodSyncOutcome,
  HeldMovement,
  RecordAction,
  Transaction,
  TransactionPage,
  TransferDecision,
  TransferLabels,
  TransferUnlink,
  VirtualAccount,
} from "./types";

export { ApiError };

export function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof TypeError) return "connessione non disponibile";
  if (error instanceof Error) return error.message;
  return "errore sconosciuto";
}

async function toResult<T>(response: Response): Promise<T> {
  if (response.ok) return (await response.json()) as T;

  let detail = `errore ${response.status}`;
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string" && body.detail !== "") detail = body.detail;
  } catch {
    // Non-JSON error body: keep the status-derived message.
  }
  throw new ApiError(response.status, detail);
}

async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  return toResult<T>(await fetch(`/api${path}`, { signal, headers: { Accept: "application/json" } }));
}

async function send<T>(method: string, path: string, body: unknown): Promise<T> {
  return toResult<T>(
    await fetch(`/api${path}`, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  );
}

export interface TransactionQuery {
  from?: string;
  to?: string;
  accountId?: number;
  category?: string;
  status?: string;
  search?: string;
  /** true: only transfer legs. false: everything else. */
  transfer?: boolean;
  /** Only the movements posted to this virtual account. */
  virtualAccountId?: number;
  tag?: string;
  /** Sizes, sign left out, both ends included. */
  amountMin?: string;
  amountMax?: string;
  /** Leaves out what only moves own money; the page says how many. */
  everyday?: boolean;
  limit?: number;
  offset?: number;
}

function chartSearch(spec: ChartSpec): string {
  const params = new URLSearchParams({
    metric: spec.metric,
    grouping: spec.grouping,
    granularity: spec.granularity,
    from: spec.from,
    to: spec.to,
  });
  // I nomi viaggiano separati da virgole, come li legge il cruscotto.
  if (spec.accounts.length > 0) params.set("accounts", spec.accounts.join(","));
  if (spec.categories.length > 0) params.set("categories", spec.categories.join(","));
  if (spec.tags.length > 0) params.set("tags", spec.tags.join(","));
  return params.toString();
}

function transactionSearch(query: TransactionQuery): string {
  const params = new URLSearchParams();
  if (query.from) params.set("from", query.from);
  if (query.to) params.set("to", query.to);
  if (query.accountId !== undefined) params.set("account_id", String(query.accountId));
  if (query.category) params.set("category", query.category);
  if (query.status) params.set("status", query.status);
  if (query.search) params.set("search", query.search);
  if (query.transfer !== undefined) params.set("transfer", String(query.transfer));
  if (query.virtualAccountId !== undefined) params.set("virtual_account_id", String(query.virtualAccountId));
  if (query.tag) params.set("tag", query.tag);
  if (query.amountMin) params.set("amount_min", query.amountMin);
  if (query.amountMax) params.set("amount_max", query.amountMax);
  if (query.everyday) params.set("everyday", "true");
  if (query.limit !== undefined) params.set("limit", String(query.limit));
  if (query.offset !== undefined) params.set("offset", String(query.offset));
  return params.toString();
}

export interface SplitInput {
  category: string;
  amount: string;
}

/** The column map the import screen built: one field per choice it offered.
 *
 * An empty column means "not chosen": a statement carries either one signed
 * amount column or a debit and a credit pair, and the half left blank is what
 * the preview reports back as a problem.
 */
export interface CsvMapping {
  delimiter: string;
  skip_rows: number;
  date_column: string;
  date_format: string;
  amount_column: string;
  debit_column: string;
  credit_column: string;
  decimal_separator: string;
  description_columns: string[];
  external_id_column: string;
  invert_sign: boolean;
}

/** A statement pasted as text, the account it belongs to, and its map. */
export interface CsvImportRequest {
  filename: string;
  content: string;
  account: string;
  mapping: CsvMapping;
}

export interface ReviewQuery {
  state?: ReviewState | "all";
  accountId?: number | null;
  search?: string;
}

function reviewSearch(query: ReviewQuery): string {
  const params = new URLSearchParams({ limit: "50" });
  if (query.state && query.state !== "all") params.set("state", query.state);
  if (query.accountId) params.set("account_id", String(query.accountId));
  if (query.search) params.set("search", query.search);
  return params.toString();
}

async function drop<T>(path: string): Promise<T> {
  return toResult<T>(
    await fetch(`/api${path}`, { method: "DELETE", headers: { Accept: "application/json" } }),
  );
}

/** The dashboard reads: a period of days, and the names to narrow it to. */
function filterSearch(filters: DashboardFilters): string {
  const params = new URLSearchParams({ from: filters.from, to: filters.to });
  if (filters.accounts.length > 0) params.set("accounts", filters.accounts.join(","));
  if (filters.categories.length > 0) params.set("categories", filters.categories.join(","));
  if (filters.tags.length > 0) params.set("tags", filters.tags.join(","));
  return params.toString();
}

function budgetQuery(month: string, months: number): string {
  return `month=${encodeURIComponent(month)}&months=${months}`;
}

export const onlineApi = {
  health: (signal?: AbortSignal) => get<Health>("/health", signal),
  // Synchronous on purpose: the button asked for this run, and the answer is
  // what the run wrote. A second one while it is going answers 409.
  sync: () => send<SyncOutcome>("POST", "/sync", {}),
  // One connected account over a chosen period; `preview` writes nothing.
  syncPeriod: (accountId: number, from: string, to: string, preview: boolean) =>
    send<PeriodSyncOutcome>("POST", "/sync/period", { account_id: accountId, from, to, preview }),
  // The probable duplicates a period sync held, and the decision on each one.
  held: (signal?: AbortSignal) => get<HeldMovement[]>("/sync/held", signal),
  decideHeld: (heldId: number, decision: "write" | "discard") =>
    send<{ transaction_id: number | null; action: RecordAction | null; held: HeldMovement[] }>(
      "POST",
      `/sync/held/${heldId}/${decision}`,
      {},
    ),
  accounts: (signal?: AbortSignal) => get<Account[]>("/accounts", signal),
  virtualAccounts: (signal?: AbortSignal) => get<VirtualAccount[]>("/virtual-accounts", signal),
  categories: (signal?: AbortSignal) => get<Category[]>("/categories", signal),
  transactions: (query: TransactionQuery, signal?: AbortSignal) =>
    get<TransactionPage>(`/transactions?${transactionSearch(query)}`, signal),
  transaction: (id: number, signal?: AbortSignal) => get<Transaction>(`/transactions/${id}`, signal),
  review: (query: ReviewQuery = {}, signal?: AbortSignal) =>
    get<ReviewQueue>(`/review?${reviewSearch(query)}`, signal),
  metrics: (filters: DashboardFilters, signal?: AbortSignal) =>
    get<Metrics>(`/metrics?${filterSearch(filters)}`, signal),
  month: (filters: DashboardFilters, signal?: AbortSignal) =>
    get<MonthReading>(`/month?${filterSearch(filters)}`, signal),
  spending: (filters: DashboardFilters, signal?: AbortSignal) =>
    get<Spending>(`/spending?${filterSearch(filters)}`, signal),
  flows: (filters: DashboardFilters, signal?: AbortSignal) =>
    get<Flows>(`/flows?${filterSearch(filters)}`, signal),
  // Net worth is what the accounts are worth: categories have nothing to say.
  netWorth: (filters: DashboardFilters, signal?: AbortSignal) =>
    get<NetWorth>(`/networth?${filterSearch({ ...filters, categories: [], tags: [] })}`, signal),
  setCategory: (transactionId: number, category: string) =>
    send<Transaction>("POST", `/transactions/${transactionId}/category`, { category }),
  setSplits: (transactionId: number, splits: SplitInput[]) =>
    send<Transaction>("PUT", `/transactions/${transactionId}/splits`, { splits }),
  // A note is the one field of a movement the app writes: everything else is
  // the bank's own statement.
  paperwork: (kind: string, query: string, offset: number) =>
    get<PaperworkPage>(
      `/paperwork?kind=${encodeURIComponent(kind)}&q=${encodeURIComponent(query)}&offset=${offset}`,
    ),
  receipt: (id: number) => get<ReceiptDetail>(`/receipts/${id}`),
  receiptItems: (months: number, query: string, category: string, offset: number) =>
    get<ReceiptItemsPage>(
      `/receipt-items?months=${months}&q=${encodeURIComponent(query)}&category=${encodeURIComponent(category)}&offset=${offset}`,
    ),
  /** I negozi del periodo e i prodotti comprati in più di uno. */
  receiptStores: (months: number, query: string, category: string, offset: number) =>
    get<ReceiptStoresPage>(
      `/receipt-stores?months=${months}&q=${encodeURIComponent(query)}&category=${encodeURIComponent(category)}&offset=${offset}`,
    ),
  /** Gli esercenti: chi ha ricevuto i soldi degli scontrini. */
  payees: (kind: string, query: string, offset: number) =>
    get<PayeePage>(
      `/payees?kind=${encodeURIComponent(kind)}&q=${encodeURIComponent(query)}&offset=${offset}`,
    ),
  payee: (id: number, offset: number) => get<PayeeCard>(`/payees/${id}?offset=${offset}`),
  updatePayee: (id: number, body: { name?: string; kind?: string }) =>
    send<{ ok: boolean; payee: { id: number; name: string; kind: string; kind_label: string } }>(
      "PATCH",
      `/payees/${id}`,
      body,
    ),
  mergePayees: (source: number, target: number) =>
    send<{ ok: boolean; aliases: number; receipts: number }>("POST", "/payees/merge", {
      source,
      target,
    }),
  /** Una scheda prodotto: `productId` null è «Senza prodotto». */
  receiptProduct: (productId: number | null, months: number, offset: number) =>
    get<ReceiptProductCard>(
      `/receipt-products?months=${months}&offset=${offset}` +
        (productId === null ? "" : `&product_id=${productId}`),
    ),
  mergeProducts: (source: number, target: number) =>
    send<{ ok: boolean; lines: number; aliases: number }>("POST", "/receipt-products/merge", {
      source,
      target,
    }),
  attachSigla: (productId: number, sigla: string) =>
    send<{ ok: boolean; lines: number }>("POST", `/receipt-products/${productId}/sigle`, { sigla }),
  renameProduct: (productId: number, name: string) =>
    send<{ ok: boolean; product: { id: number | null; name: string | null; category: string | null } }>(
      "PATCH",
      `/receipt-products/${productId}`,
      { name },
    ),
  deleteReceipt: (receiptId: number) =>
    send<{ ok: boolean; deleted: { id: number; lines: number; discounts: number; movement_id: number | null } }>(
      "DELETE",
      `/receipts/${receiptId}`,
      {},
    ),
  searchDocuments: (query: string) =>
    get<{ configured: boolean; items: PaperlessHit[] }>(
      `/documents/search?q=${encodeURIComponent(query)}`,
    ),
  documentRules: (signal?: AbortSignal) => get<{ rules: DocumentRule[] }>("/document-rules", signal),
  setDocumentRule: (
    correspondent: string,
    rule: { before_days: number; after_days: number; match_text?: string | null; active?: boolean },
  ) =>
    send<DocumentRule>("PUT", `/document-rules/${encodeURIComponent(correspondent)}`, rule),
  removeDocumentRule: (correspondent: string) =>
    drop<{ removed: string }>(`/document-rules/${encodeURIComponent(correspondent)}`),
  linkDocuments: () => send<DocumentLinkResult>("POST", "/documents/link", {}),
  linkDocument: (transactionId: number, paperlessId: number) =>
    send<Transaction>("PUT", `/transactions/${transactionId}/documents/${paperlessId}`, {}),
  unlinkDocument: (transactionId: number, paperlessId: number) =>
    send<Transaction>("DELETE", `/transactions/${transactionId}/documents/${paperlessId}`, {}),
  setNotes: (transactionId: number, notes: string) =>
    send<Transaction>("PUT", `/transactions/${transactionId}/notes`, { notes }),
  setTags: (transactionId: number, tags: string[]) =>
    send<Transaction>("PUT", `/transactions/${transactionId}/tags`, { tags }),
  tagTransactions: (ids: number[], tag: string) =>
    send<{ tagged: number }>("POST", "/transactions/tag", { ids, tag }),
  tags: (signal?: AbortSignal) => get<Tag[]>("/tags", signal),
  createTag: (name: string) => send<{ id: number; name: string }>("POST", "/tags", { name }),
  setTagFlags: (tagId: number, flags: { episodic?: boolean; essential?: boolean }) =>
    send<{ id: number }>("PATCH", `/tags/${tagId}`, flags),
  deleteTag: (tagId: number) => drop<{ id: number }>(`/tags/${tagId}`),
  deleteTransaction: (transactionId: number) =>
    drop<Deletion>(`/transactions/${transactionId}`),
  // The movements a person deleted and has not brought back, for the trash in
  // the Conti section; the restore answer is the movement itself.
  deleted: (signal?: AbortSignal) => get<DeletedMovement[]>("/deleted", signal),
  restoreDeleted: (deletedId: number) =>
    send<Transaction>("POST", `/deleted/${deletedId}/restore`, {}),
  setCategoryFlags: (categoryId: number, flags: CategoryFlags) =>
    send<Category>("PATCH", `/categories/${categoryId}`, flags),
  // The account's own flags: whether it is a broker, whether the movements deleted from it may come back at the next sync, and whether its
  // balance is read from its movements.
  setAccountFlags: (accountId: number, flags: AccountFlags) =>
    send<Account>("PATCH", `/accounts/${accountId}`, flags),
  createAccount: (body: NewAccount) => send<Account>("POST", "/accounts", body),
  declareBalance: (accountId: number, body: Declaration) =>
    send<Account>("PUT", `/accounts/${accountId}/declaration`, body),
  previewOpening: (accountId: number, body: Declaration) =>
    send<OpeningPreview>("POST", `/accounts/${accountId}/opening/preview`, body),
  setOpening: (accountId: number, body: Declaration) =>
    send<Account>("PUT", `/accounts/${accountId}/opening`, body),
  reviewTransfer: (legA: number, legB: number, decision: TransferDecision) =>
    send<{ ok: boolean }>("POST", `/transfers/${legA}/${legB}/review`, { decision }),
  transferLabels: (signal?: AbortSignal) => get<TransferLabels>("/transfers/labels", signal),
  transferCandidates: (id: number, signal?: AbortSignal) =>
    get<Transaction[]>(`/transfers/${id}/candidates`, signal),
  pairTransfer: (legA: number, legB: number) =>
    send<Transaction>("POST", "/transfers/pair", { leg_a: legA, leg_b: legB }),
  markPassthrough: (transactionId: number, destination: string) =>
    send<Transaction>("POST", "/transfers/passthrough", {
      transaction_id: transactionId,
      destination,
    }),
  mirrorTransfer: (transactionId: number, account: string) =>
    send<Transaction>("POST", "/transfers/mirror", {
      transaction_id: transactionId,
      account,
    }),
  unlinkTransfer: (transactionId: number) =>
    send<TransferUnlink>("POST", "/transfers/unlink", { transaction_id: transactionId }),
  rules: (signal?: AbortSignal) => get<Rule[]>("/rules", signal),
  statistics: (months: number, signal?: AbortSignal) =>
    get<Statistics>(`/statistics?months=${months}`, signal),
  chart: (spec: ChartSpec, signal?: AbortSignal) =>
    get<ChartPayload>(`/charts?${chartSearch(spec)}`, signal),
  chartViews: (signal?: AbortSignal) => get<SavedChart[]>("/charts/views", signal),
  saveChartView: (name: string, spec: ChartSpec) =>
    send<{ view: SavedChart; replaced: boolean }>("POST", "/charts/views", { name, spec }),
  deleteChartView: (id: number) =>
    send<{ ok: boolean; name: string }>("DELETE", `/charts/views/${id}`, {}),
  portfolio: (signal?: AbortSignal) => get<Portfolio>("/portfolio", signal),
  setNav: (month: string, value: string) => send<Portfolio>("POST", "/portfolio/nav", { month, value }),
  services: (signal?: AbortSignal) => get<ServiceList>("/services", signal),
  service: (id: number, signal?: AbortSignal) => get<ServiceDetail>(`/services/${id}`, signal),
  createService: (draft: ServiceDraft) => send<ServiceDetail>("POST", "/services", draft),
  updateService: (id: number, draft: ServiceDraft) => send<ServiceDetail>("PUT", `/services/${id}`, draft),
  paymentCandidates: (id: number, query: string, offset: number) =>
    get<PaymentCandidatePage>(
      `/services/${id}/candidates?q=${encodeURIComponent(query)}&offset=${offset}`,
    ),
  closeSession: (eventId: string, note: string) =>
    send<ServiceDetail>("PUT", `/services/sessions/${encodeURIComponent(eventId)}/closed`, { note }),
  reopenSession: (eventId: string) =>
    send<ServiceDetail>("DELETE", `/services/sessions/${encodeURIComponent(eventId)}/closed`, {}),
  setSessionAmount: (eventId: string, amount: string) =>
    send<ServiceDetail>("PUT", `/services/sessions/${encodeURIComponent(eventId)}/amount`, { amount }),
  linkPayment: (transactionId: number, serviceId: number | null) =>
    send<ServiceDetail | Record<string, never>>("PUT", `/services/payments/${transactionId}`, {
      service_id: serviceId,
    }),
  syncCalendars: () =>
    send<{ calendars: CalendarOutcome[]; default_window: CalendarWindow; services: ServiceList["services"] }>(
      "POST",
      "/services/sync",
      {},
    ),
  plan: (signal?: AbortSignal) => get<Plan>("/plan", signal),
  saveGoal: (draft: GoalDraft) => send<Plan>("PUT", "/plan/goals", draft),
  endGoal: (series: number) => send<Plan>("DELETE", `/plan/goals/${series}`, {}),
  setProfileFact: (key: string, value: string, validFrom: string) =>
    send<Plan>("PUT", `/plan/profile/${key}`, { value, valid_from: validFrom }),
  setTaxParameter: (year: number, key: string, value: string, source: string) =>
    send<Plan>("PUT", `/plan/tax/${year}/${key}`, { value, source }),
  deleteTaxParameter: (year: number, key: string) =>
    send<Plan>("DELETE", `/plan/tax/${year}/${key}`, {}),
  setScenario: (name: string, realReturn: string, inflation: string) =>
    send<Plan>("PUT", `/plan/scenarios/${name}`, { real_return: realReturn, inflation }),
  deleteScenario: (name: string) => send<Plan>("DELETE", `/plan/scenarios/${name}`, {}),
  project: (start: string, monthly: string | null, scenario: string) =>
    send<Projection>("POST", "/plan/projection", { start, monthly, scenario }),
  compare: (series: number, returnRate: string, allocations: { fund: string; pac: string }[]) =>
    send<Comparison>("POST", "/plan/compare", { series, return_rate: returnRate, allocations }),
  // Writing a rule applies it at once — a deleting one empties what it matches —
  // so the editor asks for the preview first.
  createRule: (draft: RuleDraft) => send<Rule>("POST", "/rules", draft),
  previewRule: (draft: RuleDraft) => send<RulePreview>("POST", "/rules/preview", draft),
  removeRule: (id: number) =>
    send<{ id: number; pattern: string; held: number }>("POST", "/rules/remove", { id }),
  deleteTransactions: (ids: number[]) => send<BatchDeletion>("POST", "/transactions/delete", { ids }),
  categorizeTransactions: (ids: number[], category: string) =>
    send<BatchCategory>("POST", "/transactions/category", { ids, category }),
  deleteAccount: (id: number) => drop<AccountDeletion>(`/accounts/${id}`),
  createCategory: (name: string) => send<{ id: number; name: string }>("POST", "/categories", { name }),
  csvPreview: (body: CsvImportRequest) => send<CsvPreview>("POST", "/import/csv/preview", body),
  csvImport: (body: CsvImportRequest) => send<CsvImportOutcome>("POST", "/import/csv", body),
  recordValuation: (id: number, body: { date: string; value: string }) =>
    send<{ difference: string; account: Account }>("POST", `/accounts/${id}/valuation`, body),
  categorize: () => send<{ applied: number }>("POST", "/categorize", {}),
  // Every budget write answers with the whole month it was made for: a default
  // changed from a month, or an item moved to another category, changes more
  // than the row that was touched.
  budgets: (month: string, months: number, signal?: AbortSignal) =>
    get<BudgetMonth>(`/budgets?${budgetQuery(month, months)}`, signal),
  /** The default from `month` on; the months before keep theirs. */
  setBudget: (categoryId: number, amount: string | null, month: string, months: number) =>
    send<BudgetMonth>("PUT", `/budgets/${categoryId}?${budgetQuery(month, months)}`, { amount }),
  /** This month only; null hands the month back to the default. */
  setBudgetOverride: (categoryId: number, amount: string | null, month: string, months: number) =>
    send<BudgetMonth>("PUT", `/budgets/${categoryId}/override?${budgetQuery(month, months)}`, {
      amount,
    }),
  copyBudgetItems: (categoryId: number, fromMonth: string, toMonth: string, months: number) =>
    send<{ copied: number; budgets: BudgetMonth }>(
      "POST",
      `/budgets/${categoryId}/copy?months=${months}`,
      { from_month: fromMonth, to_month: toMonth },
    ),
  createBudgetItem: (draft: BudgetItemDraft, months: number) =>
    send<BudgetMonth>("POST", `/budget-items?months=${months}`, draft),
  /** Answers for `month`, the one on screen, even when the item moved out of it. */
  updateBudgetItem: (id: number, draft: BudgetItemDraft, month: string, months: number) =>
    send<BudgetMonth>("PUT", `/budget-items/${id}?${budgetQuery(month, months)}`, draft),
  deleteBudgetItem: (id: number, months: number) =>
    drop<BudgetMonth>(`/budget-items/${id}?months=${months}`),
  anomalies: (days = 31, signal?: AbortSignal) => get<Anomaly[]>(`/anomalies?days=${days}`, signal),
  suggestions: (signal?: AbortSignal) => get<Suggestion[]>("/suggestions", signal),
  decideSuggestion: (
    merchant: string,
    decision: SuggestionDecision,
    options: { category?: string; rule?: string } = {},
  ) =>
    // The merchant travels in the body: names routinely contain a slash. The
    // category travels with it because a person may correct the proposal, and
    // the rule only when its text was written for it: without one the ledger
    // decides the movements and leaves `rules` alone.
    send<SuggestionDecisionOutcome>("POST", "/suggestions/decision", {
      merchant,
      decision,
      category: options.category ?? null,
      rule: options.rule ?? null,
    }),
  propose: () => send<{ considered: number; recorded: number }>("POST", "/propose", {}),
  llmSuggest: () => send<{ recorded: number }>("POST", "/llm-suggest", {}),
  // The first setup. Every write answers with the whole setup payload, so the
  // screen that asked for it never re-reads what it has just changed.
  setup: (signal?: AbortSignal) => get<SetupState>("/setup", signal),
  saveCredentials: (body: SetupCredentials) =>
    send<SetupState>("PUT", "/setup/credentials", body),
  setupBanks: (country: string, signal?: AbortSignal) =>
    get<SetupBanks>(`/setup/banks?country=${encodeURIComponent(country)}`, signal),
  // The authorization happens at the bank: this answers with where to send the
  // browser, which the caller navigates to.
  setupConnect: (bank: string, country: string) =>
    send<{ url: string }>("POST", "/setup/connect", { bank, country }),
  // An empty start date clears the one on the file, and the sync falls back to
  // its own default backfill from then on.
  renameConfiguredAccount: (accountUid: string, name: string, startSyncDate: string) =>
    send<SetupState>("PATCH", `/setup/accounts/${encodeURIComponent(accountUid)}`, {
      name,
      start_sync_date: startSyncDate,
    }),
  removeConfiguredAccount: (accountUid: string) =>
    drop<SetupState>(`/setup/accounts/${encodeURIComponent(accountUid)}`),
};

type Api = typeof onlineApi;

/**
 * What the screens call. Online it is the server; offline, a method the copy can answer
 * is answered from it and every other one says that it needs the network. The choice is
 * made at each call, after the copy has been read from the phone's storage, so a screen
 * never has to know which of the two it is talking to.
 */
export const api: Api = new Proxy(onlineApi, {
  get(target, name: string) {
    const online = target[name as keyof Api] as (...args: unknown[]) => Promise<unknown>;
    const offline = (offlineApi as Record<string, ((...args: unknown[]) => Promise<unknown>) | undefined>)[name];
    return async (...args: unknown[]) => {
      await whenReady();
      if (!isOffline()) return online(...args);
      if (offline) return offline(...args);
      throw new ApiError(0, "serve la rete");
    };
  },
});
