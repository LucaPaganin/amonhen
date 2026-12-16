import { useCallback, useEffect, useState } from "react";

import { api, errorMessage } from "../api";
import { formatAmount, formatDateWithYear } from "../format";
import type { PayeeCard, PayeePage, PayeeRow } from "../types";

/** I tipi di esercente, gli stessi dell'elenco chiuso del server. */
const KINDS = [
  { value: "negozio", label: "Negozio" },
  { value: "fornitore", label: "Fornitore" },
  { value: "persona", label: "Persona" },
  { value: "ente", label: "Ente" },
  { value: "altro", label: "Altro" },
] as const;

/** Chi ha ricevuto i soldi degli scontrini: il negozio nato dall'insegna, e gli altri a mano. */
export function PayeesScreen({ refreshToken }: { refreshToken: number }) {
  const [page, setPage] = useState<PayeePage | null>(null);
  const [kind, setKind] = useState("");
  const [query, setQuery] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [openId, setOpenId] = useState<number | null>(null);
  // La lista degli altri esercenti serve all'unione: si rilegge a ogni gestione aperta.
  const [choices, setChoices] = useState<PayeeRow[]>([]);

  const load = useCallback(async (which: string, text: string) => {
    try {
      setPage(await api.payees(which, text, 0));
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    }
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => void load(kind, query), 250);
    return () => clearTimeout(timer);
  }, [load, kind, query, refreshToken]);

  const more = async () => {
    if (page === null) return;
    try {
      const next = await api.payees(kind, query, page.items.length);
      setPage({ ...page, items: [...page.items, ...next.items] });
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const open = async (payeeId: number) => {
    if (openId === payeeId) {
      setOpenId(null);
      return;
    }
    setOpenId(payeeId);
    try {
      setChoices((await api.payees("", "", 0)).items);
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const activeFilters = (kind === "" ? 0 : 1) + (query.trim() === "" ? 0 : 1);

  return (
    <section className="screen">
      <header className="screen__header">
        <div>
          <h1 className="screen__title">Esercenti</h1>
          <p className="screen__subtitle">
            Chi ha ricevuto i soldi degli scontrini: il negozio nato dall'insegna stampata, o un
            fornitore, una persona, un ente.
          </p>
        </div>
        <div className="screen__actions">
          <button
            type="button"
            className="button"
            aria-expanded={filtersOpen}
            aria-controls="payees-filters"
            onClick={() => setFiltersOpen(!filtersOpen)}
          >
            {activeFilters === 0 ? "Filtri" : `Filtri · ${activeFilters}`}
          </button>
        </div>
      </header>

      {filtersOpen ? (
        <section className="panel" id="payees-filters">
          <div className="field">
            <span className="filters__caption">Tipo</span>
            <div className="filters__chips" role="group" aria-label="Tipo">
              {[{ value: "", label: "Tutti" }, ...KINDS].map((choice) => (
                <button
                  key={choice.value}
                  type="button"
                  aria-pressed={kind === choice.value}
                  className={kind === choice.value ? "chip chip--toggle chip--on" : "chip chip--toggle"}
                  onClick={() => setKind(choice.value)}
                >
                  {choice.label}
                </button>
              ))}
            </div>
          </div>

          <div className="field">
            <label htmlFor="payees-search">Cerca un esercente</label>
            <input
              id="payees-search"
              className="input"
              value={query}
              placeholder="es. coop, ekom"
              onChange={(event) => setQuery(event.target.value)}
            />
            <p className="hint">La ricerca guarda il nome e le insegne stampate sugli scontrini.</p>
          </div>

          {activeFilters === 0 ? null : (
            <button
              type="button"
              className="button button--ghost"
              onClick={() => {
                setKind("");
                setQuery("");
              }}
            >
              Togli i filtri
            </button>
          )}
        </section>
      ) : null}

      {error !== null ? (
        <div className="state state--error" role="alert">
          <p>{error}</p>
          <button type="button" className="button" onClick={() => void load(kind, query)}>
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
            {kind === ""
              ? "Tutti i tipi di esercente"
              : `Tipo ${KINDS.find((choice) => choice.value === kind)?.label ?? kind}`}
            {query.trim() === "" ? "" : ` · ricerca «${query.trim()}»`}.
          </p>

          {page.items.length === 0 ? (
            <p className="state">
              {query.trim() === "" && kind === ""
                ? "Nessuno scontrino importato: gli esercenti nascono dall'insegna."
                : "Nessun esercente con questa ricerca."}
            </p>
          ) : (
            <ul className="flag-list">
              {page.items.map((row) => (
                <li key={row.id} className="flag-row account-row">
                  <div className="account-row__name">
                    {row.name}
                    <span className="hint">
                      {row.kind_label}
                      {` · ${row.receipts} scontrin${row.receipts === 1 ? "o" : "i"}`}
                      {` · ${row.aliases} insegn${row.aliases === 1 ? "a" : "e"} stampat${row.aliases === 1 ? "a" : "e"}`}
                      {row.last_seen === null ? "" : ` · ultimo ${formatDateWithYear(row.last_seen)}`}
                    </span>
                  </div>
                  <div className="account-row__balance">{formatAmount(row.spent)}</div>
                  <div className="invoices__links">
                    <button
                      type="button"
                      className="button button--ghost"
                      aria-expanded={openId === row.id}
                      onClick={() => void open(row.id)}
                    >
                      {openId === row.id ? "Chiudi" : "Gestisci"}
                    </button>
                  </div>
                  {openId === row.id ? (
                    <PayeePanel
                      payeeId={row.id}
                      choices={choices.filter((choice) => choice.id !== row.id)}
                      onChanged={() => void load(kind, query)}
                    />
                  ) : null}
                </li>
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

/** La scheda di un esercente: nome, tipo, insegne stampate, scontrini e l'unione. */
function PayeePanel({
  payeeId,
  choices,
  onChanged,
}: {
  payeeId: number;
  choices: PayeeRow[];
  onChanged: () => void;
}) {
  const [card, setCard] = useState<PayeeCard | null>(null);
  const [name, setName] = useState("");
  const [mergeInto, setMergeInto] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const read = useCallback(async () => {
    try {
      const next = await api.payee(payeeId, 0);
      setCard(next);
      setName(next.name);
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    }
  }, [payeeId]);

  useEffect(() => {
    void read();
  }, [read]);

  const write = async (body: { name?: string; kind?: string }) => {
    try {
      await api.updatePayee(payeeId, body);
      setNotice(body.name !== undefined ? "Nome aggiornato." : "Tipo aggiornato.");
      await read();
      onChanged();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const merge = async () => {
    if (mergeInto === "") return;
    try {
      const done = await api.mergePayees(Number(mergeInto), payeeId);
      setNotice(`Uniti: ${done.receipts} scontrini e ${done.aliases} insegne in questo esercente.`);
      setMergeInto("");
      await read();
      onChanged();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const more = async () => {
    if (card === null) return;
    try {
      const next = await api.payee(payeeId, card.receipts.length);
      setCard({ ...card, receipts: [...card.receipts, ...next.receipts] });
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <div className="services__picker">
      {error !== null ? <p className="hint" role="alert">{error}</p> : null}
      {notice !== null ? <p className="hint" role="status">{notice}</p> : null}

      {card === null ? (
        <p className="hint" aria-busy="true">Carico la scheda…</p>
      ) : (
        <>
          <p className="hint">
            {`${card.kind_label} · ${formatAmount(card.spent)} in ${card.total} scontrin${card.total === 1 ? "o" : "i"}`}
            {card.last_seen === null ? "" : ` · ultimo ${formatDateWithYear(card.last_seen)}`}
          </p>

          <div className="field">
            <label htmlFor={`payee-name-${payeeId}`}>Nome</label>
            <input
              id={`payee-name-${payeeId}`}
              className="input"
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
            <p className="hint">
              Cambia il nome, non le insegne stampate sugli scontrini: quelle restano com'erano.
            </p>
            <button
              type="button"
              className="button"
              disabled={name.trim() === "" || name.trim() === card.name}
              onClick={() => void write({ name })}
            >
              Rinomina
            </button>
          </div>

          <div className="field">
            <span className="filters__caption">Tipo</span>
            <div className="filters__chips" role="group" aria-label="Tipo di esercente">
              {KINDS.map((choice) => (
                <button
                  key={choice.value}
                  type="button"
                  aria-pressed={card.kind === choice.value}
                  className={
                    card.kind === choice.value ? "chip chip--toggle chip--on" : "chip chip--toggle"
                  }
                  onClick={() => void write({ kind: choice.value })}
                >
                  {choice.label}
                </button>
              ))}
            </div>
          </div>

          <h2 className="section-title">Insegne stampate</h2>
          <ul className="trash-list">
            {card.aliases.map((alias) => (
              <li key={alias.raw_name}>{alias.raw_name}</li>
            ))}
          </ul>

          <h2 className="section-title">Scontrini</h2>
          <ul className="trash-list">
            {card.receipts.map((receipt) => (
              <li key={receipt.id} className="services__payment">
                <span>
                  {receipt.date === "" ? "senza data" : formatDateWithYear(receipt.date)}
                  {receipt.printed_name === card.name ? "" : ` · ${receipt.printed_name}`}
                </span>
                <strong>{formatAmount(receipt.amount)}</strong>
              </li>
            ))}
          </ul>
          {card.receipts.length < card.total ? (
            <button type="button" className="button button--ghost" onClick={() => void more()}>
              Altri scontrini ({card.total - card.receipts.length})
            </button>
          ) : null}

          {choices.length === 0 ? null : (
            <div className="field">
              <label htmlFor={`payee-merge-${payeeId}`}>Unisci un altro esercente in questo</label>
              <select
                id={`payee-merge-${payeeId}`}
                className="input"
                value={mergeInto}
                onChange={(event) => setMergeInto(event.target.value)}
              >
                <option value="">— scegli —</option>
                {choices.map((choice) => (
                  <option key={choice.id} value={choice.id}>
                    {choice.name}
                  </option>
                ))}
              </select>
              <p className="hint">
                Sposta scontrini e insegne qui, e l'altro esercente sparisce. Non si torna indietro.
              </p>
              <button
                type="button"
                className="button button--ghost"
                disabled={mergeInto === ""}
                onClick={() => void merge()}
              >
                Unisci qui
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
