import { useCallback, useEffect, useState } from "react";

import { api, errorMessage } from "../api";
import { ProductPriceChart } from "../components/Charts";
import { formatAmount, formatDateWithYear } from "../format";
import type { Category, ReceiptItemRow, ReceiptItemsPage } from "../types";

/** The windows a person can ask for, in months back from today: zero is everything. */
const WINDOWS = [
  { months: 6, label: "6 mesi" },
  { months: 12, label: "12 mesi" },
  { months: 24, label: "24 mesi" },
  { months: 0, label: "Tutto" },
] as const;

/** What the receipts say, product by product: what it cost, how much of it, where the price is going. */
export function ReceiptItemsScreen({ refreshToken }: { refreshToken: number }) {
  const [page, setPage] = useState<ReceiptItemsPage | null>(null);
  const [months, setMonths] = useState<number>(12);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [categories, setCategories] = useState<Category[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [openProduct, setOpenProduct] = useState<string | null>(null);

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
      </header>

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
          <div className="filters__chips" role="group" aria-label="Periodo">
            {WINDOWS.map((choice) => (
              <button key={choice.months} type="button" aria-pressed={months === choice.months}
                className={months === choice.months ? "chip chip--toggle chip--on" : "chip chip--toggle"}
                onClick={() => setMonths(choice.months)}>
                {choice.label}
              </button>
            ))}
          </div>

          <div className="field">
            <label htmlFor="items-search">Cerca un prodotto</label>
            <input id="items-search" className="input" value={query}
              placeholder="es. latte, olio, cracker"
              onChange={(event) => setQuery(event.target.value)} />
          </div>

          <div className="field">
            <label htmlFor="items-category">Categoria</label>
            <select id="items-category" className="input" value={category}
              onChange={(event) => setCategory(event.target.value)}>
              <option value="">Tutte le categorie</option>
              {categories.map((row) => (
                <option key={row.name} value={row.name}>{row.name}</option>
              ))}
            </select>
          </div>

          <p className="hint">
            Leggo{" "}
            {page.period.months === 0 ? page.period.text : `gli scontrini ${page.period.text}`}. La
            spesa è al netto degli sconti; il prezzo unitario è
            la spesa divisa per i pezzi, ed è quello che si confronta fra un mese e l'altro. La variazione
            guarda il periodo precedente uguale
            {page.period.months === 0 ? "" : ` (dal ${italian(page.previous.from)} al ${italian(page.previous.to)})`}.
          </p>

          <div className="summary-strip">
            <span><strong>{formatAmount(page.summary.spent)}</strong> spesi</span>
            <span><strong>{formatAmount(page.summary.saved)}</strong> di sconti</span>
            <span><strong>{page.summary.products}</strong> prodotti</span>
            <span><strong>{page.summary.receipts}</strong> scontrini</span>
            {page.summary.unmapped_lines_spent === "0.00" ? null : (
              <span>
                <strong>{formatAmount(page.summary.unmapped_lines_spent)}</strong> su sigle senza alias
              </span>
            )}
          </div>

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
                      {row.product ?? "Senza prodotto (sigla senza alias)"}
                      <span className="hint">
                        {row.category ?? "nessuna categoria"}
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
                      {row.months.length > 1 ? (
                        <button type="button" className="button button--ghost"
                          onClick={() => setOpenProduct(openProduct === key ? null : key)}>
                          {openProduct === key ? "Nascondi i mesi" : "Vedi i mesi"}
                        </button>
                      ) : null}
                      {openProduct === key ? (
                        <>
                          <ProductPriceChart months={row.months} />
                          {row.months.length > 1 ? (
                            <p className="chart-note">
                              Prezzo unitario (spesa ÷ pezzi) mese per mese. I mesi in cui il
                              prodotto non è stato comprato non ci sono: non sono un prezzo a zero.
                            </p>
                          ) : null}
                          <ul className="trash-list">
                            {row.months.map((month) => (
                              <li key={month.month} className="services__payment">
                                <span>{italianMonth(month.month)}</span>
                                <span>
                                  {formatAmount(month.spent)} · {month.pieces} pz
                                  {month.unit_price === null
                                    ? ""
                                    : ` · ${formatAmount(month.unit_price)}/pz`}
                                </span>
                              </li>
                            ))}
                          </ul>
                        </>
                      ) : null}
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

/** A stored `YYYY-MM` the way a month is said: «nov 2026». */
function italianMonth(month: string): string {
  const [year, number] = month.split("-");
  const names = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"];
  const index = Number(number) - 1;
  return names[index] === undefined ? month : `${names[index]} ${year}`;
}

/** A stored `YYYY-MM-DD` as a date in a sentence. */
function italian(day: string): string {
  const parts = day.split("-");
  return parts.length === 3 ? `${parts[2]}/${parts[1]}/${parts[0]}` : day;
}
