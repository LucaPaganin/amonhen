import { useCallback, useEffect, useState } from "react";

import { api, errorMessage } from "../api";
import { formatAmount } from "../format";
import type { Category, ProductComparison, ReceiptStoresPage } from "../types";

/** The windows a person can ask for, in months back from today: zero is everything. */
const WINDOWS = [
  { months: 6, label: "6 mesi" },
  { months: 12, label: "12 mesi" },
  { months: 24, label: "24 mesi" },
  { months: 0, label: "Tutto" },
] as const;

/** The window a person asks for when they ask for nothing: it is not a filter, it is the default. */
const DEFAULT_MONTHS = 12;

/** The receipts read by shop: how much is spent where, and which shop is cheaper on what. */
export function StoresScreen({ refreshToken }: { refreshToken: number }) {
  const [page, setPage] = useState<ReceiptStoresPage | null>(null);
  const [months, setMonths] = useState<number>(DEFAULT_MONTHS);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [categories, setCategories] = useState<Category[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [filtersOpen, setFiltersOpen] = useState(false);
  // Le righe aperte sui prezzi: gli id dei prodotti di cui si leggono i negozi.
  const [open, setOpen] = useState<number[]>([]);

  useEffect(() => {
    api
      .categories()
      .then((rows) => setCategories(rows))
      .catch((err) => setError(errorMessage(err)));
  }, [refreshToken]);

  const load = useCallback(async (window: number, text: string, which: string) => {
    try {
      setPage(await api.receiptStores(window, text, which, 0));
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
      const next = await api.receiptStores(months, query, category, page.items.length);
      setPage({ ...page, items: [...page.items, ...next.items] });
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const activeFilters =
    (months === DEFAULT_MONTHS ? 0 : 1) + (query.trim() === "" ? 0 : 1) + (category === "" ? 0 : 1);

  const clearFilters = () => {
    setMonths(DEFAULT_MONTHS);
    setQuery("");
    setCategory("");
  };

  const toggle = (productId: number) =>
    setOpen((current) =>
      current.includes(productId)
        ? current.filter((id) => id !== productId)
        : [...current, productId],
    );

  return (
    <section className="screen">
      <header className="screen__header">
        <div>
          <h1 className="screen__title">Negozi</h1>
          <p className="screen__subtitle">
            Gli scontrini letti per negozio: quanto spendi dove, e su quali prodotti conviene
            l'uno o l'altro.
          </p>
        </div>
        <div className="screen__actions">
          <button
            type="button"
            className="button"
            aria-expanded={filtersOpen}
            aria-controls="stores-filters"
            onClick={() => setFiltersOpen(!filtersOpen)}
          >
            {activeFilters === 0 ? "Filtri" : `Filtri · ${activeFilters}`}
          </button>
        </div>
      </header>

      {filtersOpen ? (
        <section className="panel" id="stores-filters">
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
            <label htmlFor="stores-search">Cerca un prodotto</label>
            <input
              id="stores-search"
              className="input"
              value={query}
              placeholder="es. latte, yogurt, salsa"
              onChange={(event) => setQuery(event.target.value)}
            />
          </div>

          <div className="field">
            <label htmlFor="stores-category">Categoria</label>
            <select
              id="stores-category"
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
          <p className="hint">
            {page.period.months === 0
              ? `Ho letto ${page.period.text}.`
              : `Ho letto gli scontrini ${page.period.text}.`}{" "}
            {category === "" ? "Tutte le categorie" : `Categoria ${category}`}
            {query.trim() === "" ? "" : ` · ricerca «${query.trim()}»`}.
          </p>

          <div className="summary-strip">
            <span><strong>{formatAmount(page.summary.spent)}</strong> spesi</span>
            <span><strong>{page.summary.shops}</strong> negozi</span>
            <span><strong>{page.summary.receipts}</strong> scontrini</span>
            <span><strong>{page.summary.compared}</strong> prodotti in comune</span>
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
                I soldi spesi in un negozio sono la somma delle righe dei suoi scontrini al netto
                degli sconti stampati sotto: è il <strong>carrello</strong>, e i negozi dove lo
                scontrino non si prende non ci sono.
              </li>
              <li>
                Due negozi si confrontano <strong>solo su un prodotto comprato in entrambi</strong>,
                al prezzo al pezzo (la spesa divisa per i pezzi). Un prodotto comprato in un negozio
                solo compare nei suoi totali ma non in un confronto: non c'è un secondo prezzo.
              </li>
              <li>
                Il <strong>prezzo unitario</strong> è la spesa divisa per i pezzi: due formati
                diversi (una confezione da 150 g e una da 500 g) non si paragonano a scatola chiusa.
              </li>
              <li>
                L'<strong>indice</strong> di un negozio è la media, sui prodotti in comune, di quanto
                quel negozio costa rispetto al più economico per quel prodotto: 100 vuol dire «il più
                economico su tutto», 112 «il 12% in più, in media». Ogni prodotto conta una volta, e
                accanto all'indice sta su quanti prodotti è stato calcolato.
              </li>
              <li>
                Le righe la cui sigla non ha ancora un prodotto restano nei totali del negozio ma
                non entrano nel confronto: senza prodotto non si sa cosa si sta confrontando.
              </li>
            </ul>
          </details>

          {page.stores.length === 0 ? (
            <p className="state">Nessuno scontrino importato in questo periodo.</p>
          ) : (
            <>
              <h2 className="section-title">I negozi</h2>
              <ul className="flag-list">
                {page.stores.map((row) => (
                  <li key={row.store} className="flag-row account-row">
                    <div className="account-row__name">
                      {row.store}
                      <span className="hint">
                        {`${row.receipts} scontrin${row.receipts === 1 ? "o" : "i"}`}
                        {` · ${row.lines} righe`}
                        {` · ${row.products} prodotti`}
                        {row.saved === "0.00" ? "" : ` · ${formatAmount(row.saved)} di sconti`}
                      </span>
                    </div>
                    <div className="account-row__balance">
                      {formatAmount(row.spent)}
                      <span className="hint">
                        {row.index === null
                          ? " · nessun prodotto in comune con altri negozi"
                          : ` · indice ${decimal(row.index)} su ${row.index_products} prodott${row.index_products === 1 ? "o" : "i"} in comune`}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            </>
          )}

          <h2 className="section-title">Dove costa meno</h2>
          {page.items.length === 0 ? (
            <p className="state">
              {page.stores.length === 0
                ? "Nessuno scontrino importato in questo periodo."
                : "Nessun prodotto comprato in più di un negozio in questa finestra: senza un secondo prezzo non c'è confronto."}
            </p>
          ) : (
            <ul className="flag-list">
              {page.items.map((row) => (
                <ComparisonRow
                  key={row.product_id}
                  row={row}
                  open={open.includes(row.product_id)}
                  onToggle={() => toggle(row.product_id)}
                />
              ))}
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

/** One product bought in two shops or more: the gap, and the prices behind it. */
function ComparisonRow({
  row,
  open,
  onToggle,
}: {
  row: ProductComparison;
  open: boolean;
  onToggle: () => void;
}) {
  return (
    <li className="flag-row account-row">
      <div className="account-row__name">
        {row.product ?? "Senza prodotto"}
        <span className="hint">
          {row.category ?? "nessuna categoria"}
          {` · in ${row.shops.length} negozi`}
        </span>
      </div>
      <div className="account-row__balance">
        {formatAmount(row.gap)}
        <span className="hint">
          {` €/pz in più`}
          {row.gap_percent === null ? "" : ` · +${decimal(row.gap_percent)}%`}
        </span>
      </div>
      <div className="invoices__links">
        <button
          type="button"
          className="button button--ghost"
          aria-expanded={open}
          onClick={onToggle}
        >
          {open ? "Nascondi i prezzi" : "Vedi i prezzi"}
        </button>
      </div>
      {open ? (
        <div className="services__picker">
          <ul className="trash-list">
            {row.shops.map((shop) => (
              <li key={shop.store} className="services__payment">
                <span>
                  {shop.store}
                  <span className="hint">
                    {shop.cheapest ? " il più economico" : ""}
                    {` · ${shop.pieces} pz · ${formatAmount(shop.spent)} spesi`}
                  </span>
                </span>
                <strong>{formatAmount(shop.unit_price)} €/pz</strong>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </li>
  );
}

/** A decimal string the way a person reads it: comma, one digit. */
function decimal(value: string): string {
  return Number(value).toLocaleString("it-IT", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
}
