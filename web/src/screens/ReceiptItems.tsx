import { useCallback, useEffect, useState } from "react";

import { api, errorMessage } from "../api";
import { ProductSheet } from "../components/ProductSheet";
import { formatAmount, formatDateWithYear } from "../format";
import type { Category, ReceiptItemRow, ReceiptItemsPage } from "../types";

/** The windows a person can ask for, in months back from today: zero is everything. */
const WINDOWS = [
  { months: 6, label: "6 mesi" },
  { months: 12, label: "12 mesi" },
  { months: 24, label: "24 mesi" },
  { months: 0, label: "Tutto" },
] as const;

/** The window a person asks for when they ask for nothing: it is not a filter, it is the default. */
const DEFAULT_MONTHS = 12;

/** What the receipts say, product by product: what it cost, how much of it, where the price is going. */
export function ReceiptItemsScreen({ refreshToken }: { refreshToken: number }) {
  const [page, setPage] = useState<ReceiptItemsPage | null>(null);
  const [months, setMonths] = useState<number>(DEFAULT_MONTHS);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [categories, setCategories] = useState<Category[]>([]);
  const [error, setError] = useState<string | null>(null);
  // I filtri stanno dietro il comando: entrando nella schermata la lista si vede subito.
  const [filtersOpen, setFiltersOpen] = useState(false);
  // La scheda aperta: null è chiusa, e `undefined` dentro la scheda è «Senza prodotto».
  const [sheet, setSheet] = useState<{ open: boolean; productId: number | null }>({
    open: false,
    productId: null,
  });

  useEffect(() => {
    api
      .categories()
      .then((rows) => setCategories(rows))
      .catch((err) => setError(errorMessage(err)));
  }, [refreshToken]);

  const load = useCallback(async (window: number, text: string, which: string) => {
    try {
      setPage(await api.receiptItems(window, text, which, 0));
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    }
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => void load(months, query, category), 250);
    return () => clearTimeout(timer);
  }, [load, months, query, category, refreshToken]);

  const more = async () => {
    if (page === null) return;
    try {
      const next = await api.receiptItems(months, query, category, page.items.length);
      setPage({ ...next, items: [...page.items, ...next.items] });
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  // Quello che il comando dichiara: la finestra scelta non è un filtro, quindi non si conta.
  const activeFilters =
    (months === DEFAULT_MONTHS ? 0 : 1) + (query.trim() === "" ? 0 : 1) + (category === "" ? 0 : 1);

  const clearFilters = () => {
    setMonths(DEFAULT_MONTHS);
    setQuery("");
    setCategory("");
  };

  return (
    <section className="screen">
      <header className="screen__header">
        <div>
          <h1 className="screen__title">Spesa per prodotto</h1>
          <p className="screen__subtitle">
            Quello che gli scontrini dicono prodotto per prodotto: quanto costa, quanto ne compri, e se
            il prezzo sta salendo.
          </p>
        </div>
        <div className="screen__actions">
          <button
            type="button"
            className="button"
            aria-expanded={filtersOpen}
            aria-controls="items-filters"
            onClick={() => setFiltersOpen(!filtersOpen)}
          >
            {activeFilters === 0 ? "Filtri" : `Filtri · ${activeFilters}`}
          </button>
        </div>
      </header>

      {filtersOpen ? (
        <section className="panel" id="items-filters">
          <div className="field">
            <span className="filters__caption">Periodo</span>
            <div className="filters__chips" role="group" aria-label="Periodo">
              {WINDOWS.map((choice) => (
                <button
                  key={choice.months}
                  type="button"
                  aria-pressed={months === choice.months}
                  className={
                    months === choice.months ? "chip chip--toggle chip--on" : "chip chip--toggle"
                  }
                  onClick={() => setMonths(choice.months)}
                >
                  {choice.label}
                </button>
              ))}
            </div>
          </div>

          <div className="field">
            <label htmlFor="items-search">Cerca un prodotto</label>
            <input
              id="items-search"
              className="input"
              value={query}
              placeholder="es. latte, olio, cracker"
              onChange={(event) => setQuery(event.target.value)}
            />
          </div>

          <div className="field">
            <label htmlFor="items-category">Categoria</label>
            <select
              id="items-category"
              className="input"
              value={category}
              onChange={(event) => setCategory(event.target.value)}
            >
              <option value="">Tutte le categorie</option>
              {categories.map((row) => (
                <option key={row.name} value={row.name}>
                  {row.name}
                </option>
              ))}
            </select>
          </div>

          {activeFilters === 0 ? null : (
            <button type="button" className="button button--ghost" onClick={clearFilters}>
              Togli i filtri
            </button>
          )}
        </section>
      ) : null}

      {error !== null ? (
        <div className="state state--error" role="alert">
          <p>{error}</p>
          <button type="button" className="button" onClick={() => void load(months, query, category)}>
            Riprova
          </button>
        </div>
      ) : null}

      {page === null && error === null ? (
        <p className="state" aria-busy="true">Caricamento…</p>
      ) : null}

      {page !== null ? (
        <section className="panel">
          {/* La finestra dichiarata resta a schermo anche a filtri chiusi: il comando può
              nascondere i selettori, non il periodo che la pagina ha letto. */}
          <p className="hint">
            {page.period.months === 0
              ? `Ho letto ${page.period.text}.`
              : `Ho letto gli scontrini ${page.period.text}.`}{" "}
            {category === "" ? "Tutte le categorie" : `Categoria ${category}`}
            {query.trim() === "" ? "" : ` · ricerca «${query.trim()}»`}.
          </p>

          <div className="summary-strip">
            <span><strong>{formatAmount(page.summary.spent)}</strong> spesi</span>
            <span><strong>{formatAmount(page.summary.saved)}</strong> di sconti</span>
            <span><strong>{page.summary.products}</strong> prodotti</span>
            <span><strong>{page.summary.receipts}</strong> scontrini</span>
            {page.summary.unmapped_lines_spent === "0.00" ? null : (
              <span>
                <strong>{formatAmount(page.summary.unmapped_lines_spent)}</strong> su righe senza
                prodotto
              </span>
            )}
          </div>

          <details className="metric-help">
            <summary>Come leggo questi numeri</summary>
            <ul className="metric-help__list">
              <li>
                La spesa è quella del <strong>carrello</strong>, non tutta quella alimentare: contano
                solo gli scontrini importati, e i negozi dove lo scontrino non si prende non ci sono.
              </li>
              <li>
                La spesa di un prodotto è la somma delle sue righe al netto degli sconti stampati
                sotto. Il <strong>prezzo unitario</strong> è la spesa divisa per i pezzi, ed è
                l'unico prezzo che due spese si possono confrontare: un pacco da mezzo chilo e uno da
                un chilo non si paragonano a scatola chiusa.
              </li>
              <li>
                La variazione guarda il periodo precedente della stessa lunghezza
                {page.period.months === 0
                  ? ""
                  : ` (dal ${italian(page.previous.from)} al ${italian(page.previous.to)})`}
                . Se là il prodotto non c'era, la variazione non si scrive: un «+100%» perché prima
                non lo compravi sarebbe un numero vero e una bugia.
              </li>
              <li>
                <strong>«Senza prodotto»</strong> raccoglie le righe la cui sigla non ha ancora un
                prodotto. Ogni riga di scontrino arriva con la descrizione com'è stampata — «YOG.FAGE
                TOT 2% 150G», «SNACK PAPRIKA GR.60 RISO SCOTT» — e un <strong>alias</strong> è la
                regola che dice a quale prodotto quella sigla appartiene. Senza alias la riga resta
                contata nella spesa ma non entra in nessun prodotto: quella cifra è il lavoro di
                alias che manca, non un errore di import.
              </li>
              <li>
                Un alias si scrive dalla schermata <strong>Scheda</strong> del prodotto, dove le sigle
                senza nome si attribuiscono a un prodotto che esiste già; e vale anche per le righe
                già importate, che vengono ripuntate.
              </li>
            </ul>
          </details>

          {page.items.length === 0 ? (
            <p className="state">
              {page.summary.receipts === 0
                ? "Nessuno scontrino importato in questo periodo."
                : "Nessun prodotto con questa ricerca."}
            </p>
          ) : (
            <ul className="flag-list">
              {page.items.map((row) => {
                const key = `${row.product ?? "senza"}-${row.category ?? ""}`;
                return (
                  <li key={key} className="flag-row account-row">
                    <div className="account-row__name">
                      {row.product ?? "Senza prodotto"}
                      <span className="hint">
                        {row.product === null
                          ? "la sigla stampata non ha ancora un alias"
                          : (row.category ?? "nessuna categoria")}
                        {row.shops.length === 0 ? "" : ` · ${row.shops.join(", ")}`}
                        {` · ${row.receipts} scontrin${row.receipts === 1 ? "o" : "i"}`}
                        {row.last_seen === null ? "" : ` · ultimo ${formatDateWithYear(row.last_seen)}`}
                      </span>
                    </div>
                    <div className="account-row__balance">
                      {formatAmount(row.spent)}
                      <span className="hint">
                        {row.unit_price === null ? "" : ` · ${formatAmount(row.unit_price)}/pz`}
                        {row.change === null
                          ? ""
                          : ` · ${Number(row.change) > 0 ? "+" : ""}${row.change}%`}
                      </span>
                    </div>
                    <div className="invoices__links">
                      <Sparkline row={row} />
                      <button
                        type="button"
                        className="button button--ghost"
                        onClick={() => setSheet({ open: true, productId: row.product_id })}
                      >
                        Scheda
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}

          {page.items.length < page.total ? (
            <button type="button" className="button button--block" onClick={() => void more()}>
              Carica altri ({page.total - page.items.length})
            </button>
          ) : null}
        </section>
      ) : null}

      <ProductSheet
        open={sheet.open}
        productId={sheet.productId}
        months={months}
        onClose={() => setSheet({ open: false, productId: sheet.productId })}
        onChanged={() => void load(months, query, category)}
      />
    </section>
  );
}

/** The shape of the price over the months: a line, no axes, no tooltip to interpret. */
function Sparkline({ row }: { row: ReceiptItemRow }) {
  const values = row.months
    .map((month) => (month.unit_price === null ? null : Number(month.unit_price)))
    .filter((value): value is number => value !== null && Number.isFinite(value));
  if (values.length < 2) return null;
  const lowest = Math.min(...values);
  const highest = Math.max(...values);
  const spread = highest - lowest || 1;
  const step = 100 / (values.length - 1);
  const points = values
    .map((value, index) => `${(index * step).toFixed(1)},${(28 - ((value - lowest) / spread) * 24).toFixed(1)}`)
    .join(" ");
  return (
    <svg className="spark" viewBox="0 0 100 30" role="img"
      aria-label={`prezzo unitario in ${values.length} mesi`}>
      <polyline points={points} />
    </svg>
  );
}

/** A stored `YYYY-MM-DD` as a date in a sentence. */
function italian(day: string): string {
  const parts = day.split("-");
  return parts.length === 3 ? `${parts[2]}/${parts[1]}/${parts[0]}` : day;
}
