import { useCallback, useEffect, useId, useState } from "react";

import { api, errorMessage } from "../api";
import { formatAmount, formatDateWithYear, windowText } from "../format";
import type {
  DocumentRule,
  PaperworkPage,
  PaperworkRow,
  ReceiptDetail,
  Transaction,
} from "../types";

/** The rule being written: two day counts and an optional word from the description. */
interface RuleDraft {
  correspondent: string;
  before: number;
  after: number;
  match: string;
  active: boolean;
}

/** The kinds the list shows, in the order a person looks for them. */
const KINDS = [
  { value: "", label: "Tutti" },
  { value: "Fattura", label: "Fatture" },
  { value: "Bolletta", label: "Bollette" },
  { value: "Ricevuta sanitaria", label: "Ricevute" },
  { value: "Scontrino", label: "Scontrini" },
] as const;

/** Fatture, bollette, ricevute e scontrini: una lista sola, e il pagamento che salda ognuno. */
export function DocumentsScreen({ refreshToken }: { refreshToken: number }) {
  const [page, setPage] = useState<PaperworkPage | null>(null);
  const [kind, setKind] = useState<string>("");
  const [query, setQuery] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [linking, setLinking] = useState<PaperworkRow | null>(null);
  const [rules, setRules] = useState<DocumentRule[]>([]);
  const [draft, setDraft] = useState<RuleDraft | null>(null);
  const [running, setRunning] = useState(false);
  const [savingRule, setSavingRule] = useState(false);
  const [openReceipt, setOpenReceipt] = useState<number | null>(null);
  const [receipt, setReceipt] = useState<ReceiptDetail | null>(null);

  const loadRules = useCallback(async () => {
    try {
      setRules((await api.documentRules()).rules);
    } catch (err) {
      setError(errorMessage(err));
    }
  }, []);

  useEffect(() => {
    void loadRules();
  }, [loadRules, refreshToken]);

  const runRules = async () => {
    setRunning(true);
    try {
      const result = await api.linkDocuments();
      const parts = [`${result.linked} collegati`];
      if (result.ambiguous.length > 0) parts.push(`${result.ambiguous.length} da scegliere a mano`);
      if (result.skipped > 0) parts.push(`${result.skipped} già a posto`);
      setNotice(`Regole: ${parts.join(", ")}.`);
      await reload();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setRunning(false);
    }
  };

  const saveRule = async (rule: RuleDraft) => {
    setSavingRule(true);
    try {
      const written = await api.setDocumentRule(rule.correspondent.trim(), {
        before_days: rule.before, after_days: rule.after,
        match_text: rule.match.trim() === "" ? null : rule.match.trim(),
        active: rule.active,
      });
      setRules((rows) => [...rows.filter((row) => row.correspondent !== written.correspondent), written]
        .sort((a, b) => a.correspondent.localeCompare(b.correspondent)));
      setDraft(null);
      setNotice(`«${written.correspondent}»: ${written.window}.`);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSavingRule(false);
    }
  };

  const removeRule = async (correspondent: string) => {
    try {
      await api.removeDocumentRule(correspondent);
      setRules((rows) => rows.filter((row) => row.correspondent !== correspondent));
      setNotice(`«${correspondent}»: regola rimossa, i suoi documenti si collegano a mano.`);
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const load = useCallback(async (which: string, text: string) => {
    try {
      setPage(await api.paperwork(which, text, 0));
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
      const next = await api.paperwork(kind, query, page.items.length);
      setPage({ ...next, items: [...page.items, ...next.items] });
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const reload = async (text = query, which = kind) => {
    await load(which, text);
    if (linking !== null) setLinking(null);
  };

  const showLines = async (row: PaperworkRow) => {
    if (row.receipt_id === null) return;
    if (openReceipt === row.receipt_id) {
      setOpenReceipt(null);
      setReceipt(null);
      return;
    }
    setOpenReceipt(row.receipt_id);
    setReceipt(null);
    try {
      setReceipt(await api.receipt(row.receipt_id));
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <section className="screen">
      <header className="screen__header">
        <div>
          <h1 className="screen__title">Documenti</h1>
          <p className="screen__subtitle">
            Fatture, bollette e scontrini in una lista sola, e il movimento che li salda.
          </p>
        </div>
        <div className="screen__actions">
          <button type="button" className="button button--primary" disabled={running}
            onClick={() => void runRules()}>
            {running ? "Collego…" : "Collega i documenti"}
          </button>
        </div>
      </header>

      {error !== null ? (
        <div className="state state--error" role="alert">
          <p>Qualcosa non ha risposto: {error}</p>
          <button type="button" className="button" onClick={() => void load(kind, query)}>
            Riprova
          </button>
        </div>
      ) : null}
      {notice !== null ? <p className="hint" role="status">{notice}</p> : null}

      {page === null && error === null ? (
        <p className="state" aria-busy="true">Caricamento…</p>
      ) : null}

      {page !== null && !page.configured ? (
        <p className="hint">
          Paperless non è configurato: servono AMONHEN_PAPERLESS_URL e AMONHEN_PAPERLESS_TOKEN.
          Gli scontrini si vedono lo stesso, perché stanno nel ledger.
        </p>
      ) : null}

      {page !== null ? (
        <section className="panel">
          <details className="account-row__more" open={draft !== null}>
            <summary>
              Regole di abbinamento
              {rules.length === 0 ? " · nessuna: si collega a mano" : ` · ${rules.length}`}
            </summary>
            <p className="hint">
              Una regola dice quanto vicino al documento deve stare il movimento che lo paga, in giorni
              prima e dopo la data del documento: un pagamento in acconto sta prima, un addebito sta dopo.
              Se il movimento è uno solo, la regola lo collega; se sono due, decide una persona.
            </p>
            <ul className="flag-list">
              {rules.map((rule) => (
                <li key={rule.correspondent} className="flag-row account-row">
                  <div className="account-row__name">
                    {rule.correspondent}
                    <span className="hint">
                      {rule.window}
                      {rule.match_text === null ? "" : ` · descrizione contiene «${rule.match_text}»`}
                      {rule.active ? "" : " · spenta"}
                    </span>
                  </div>
                  <div className="account-row__actions">
                    <button type="button" className="button button--ghost"
                      onClick={() => setDraft({
                        correspondent: rule.correspondent, before: rule.before_days,
                        after: rule.after_days, match: rule.match_text ?? "", active: rule.active,
                      })}>
                      Modifica
                    </button>
                    <button type="button" className="button button--ghost"
                      onClick={() => void removeRule(rule.correspondent)}>
                      Elimina
                    </button>
                  </div>
                </li>
              ))}
            </ul>
            {draft === null ? (
              <button type="button" className="button"
                onClick={() => setDraft({ correspondent: "", before: 0, after: 20, match: "", active: true })}>
                Aggiungi regola
              </button>
            ) : (
              <div className="services__picker">
                <div className="field">
                  <label htmlFor="rule-correspondent">Emittente, come lo chiama Paperless</label>
                  <input id="rule-correspondent" className="input" value={draft.correspondent}
                    list="rule-correspondents"
                    onChange={(event) => setDraft({ ...draft, correspondent: event.target.value })} />
                  <datalist id="rule-correspondents">
                    {page.items.map((row) => row.issuer).filter(
                      (name): name is string => name !== null && name !== "").filter(
                      (name, index, all) => all.indexOf(name) === index).map((name) => (
                        <option key={name} value={name} />
                      ))}
                  </datalist>
                </div>
                <div className="field">
                  <label htmlFor="rule-before">Giorni prima del documento</label>
                  <input id="rule-before" className="input" type="number" min={0} max={3650}
                    value={draft.before}
                    onChange={(event) => setDraft({ ...draft, before: Number(event.target.value) })} />
                </div>
                <div className="field">
                  <label htmlFor="rule-after">Giorni dopo il documento</label>
                  <input id="rule-after" className="input" type="number" min={0} max={3650}
                    value={draft.after}
                    onChange={(event) => setDraft({ ...draft, after: Number(event.target.value) })} />
                </div>
                <div className="field">
                  <label htmlFor="rule-match">Testo che la descrizione deve contenere (facoltativo)</label>
                  <input id="rule-match" className="input" value={draft.match}
                    placeholder="es. eni, iliad, lenti"
                    onChange={(event) => setDraft({ ...draft, match: event.target.value })} />
                </div>
                <p className="hint" role="status">
                  Il movimento deve stare {windowText(draft.before, draft.after)}.
                </p>
                <div className="account-row__actions">
                  <button type="button" className="button button--primary" disabled={savingRule}
                    onClick={() => void saveRule(draft)}>
                    {savingRule ? "Salvo…" : "Salva regola"}
                  </button>
                  <button type="button" className="button button--ghost" onClick={() => setDraft(null)}>
                    Annulla
                  </button>
                </div>
              </div>
            )}
          </details>

          <div className="filters__chips" role="group" aria-label="Tipo di documento">
            {KINDS.map((choice) => (
              <button key={choice.value} type="button" aria-pressed={kind === choice.value}
                className={kind === choice.value ? "chip chip--toggle chip--on" : "chip chip--toggle"}
                onClick={() => setKind(choice.value)}>
                {choice.label}
              </button>
            ))}
          </div>

          <div className="field">
            <label htmlFor="documents-search">Cerca per titolo, negozio o emittente</label>
            <input id="documents-search" className="input" value={query}
              placeholder="es. Lenti, bolletta, ipercoop"
              onChange={(event) => setQuery(event.target.value)} />
          </div>

          <p className="hint">
            {page.total === 0
              ? "Nessun documento con questa ricerca."
              : `${page.total} document${page.total === 1 ? "o" : "i"}${page.items.length < page.total ? `, ${page.items.length} in vista` : ""}, i più recenti prima.`}
          </p>

          <ul className="flag-list">
            {page.items.map((row) => {
              const key = `${row.kind}-${row.paperless_id ?? row.receipt_id}`;
              const rule = ruleOf(rules, row.issuer);
              const isReceipt = row.receipt_id !== null;
              return (
                <li key={key} className="flag-row account-row">
                  <div className="account-row__name">
                    {row.title}
                    <span className="hint">
                      {row.date === null ? "" : `${formatDateWithYear(row.date)} · `}
                      {row.kind}
                      {row.issuer === null ? "" : ` · ${row.issuer}`}
                      {row.amount === null ? "" : ` · ${formatAmount(row.amount)}`}
                      {rule === null ? "" : ` · ${rule.window}`}
                    </span>
                  </div>
                  <div className="account-row__balance">
                    {row.movements.length === 0
                      ? (isReceipt
                          ? (row.vouchers_only ? "pagato con buoni pasto" : "senza movimento")
                          : "da collegare")
                      : ""}
                  </div>
                  <div className="invoices__links">
                    {row.movements.map((movement) => (
                      <span key={movement.id} className="services__payment">
                        <span>
                          {formatDateWithYear(movement.date)} · {formatAmount(movement.amount)} ·{" "}
                          {movement.description.slice(0, 40)}
                        </span>
                        {isReceipt ? null : (
                          <button type="button" className="button button--ghost" onClick={async () => {
                            try {
                              await api.unlinkDocument(movement.id, row.paperless_id as number);
                              setNotice(`«${row.title}» scollegato dal movimento del ${formatDateWithYear(movement.date)}`);
                              await reload();
                            } catch (err) {
                              setError(errorMessage(err));
                            }
                          }}>
                            Scollega
                          </button>
                        )}
                      </span>
                    ))}
                    {isReceipt ? (
                      <button type="button" className="button" onClick={() => void showLines(row)}>
                        {openReceipt === row.receipt_id ? "Nascondi le righe" : "Vedi le righe"}
                      </button>
                    ) : null}
                    {isReceipt || linking?.paperless_id === row.paperless_id ? null : (
                      <button type="button" className="button" onClick={() => setLinking(row)}>
                        {row.movements.length === 0 ? "Collega a un movimento" : "Collega un altro movimento"}
                      </button>
                    )}
                    {!isReceipt && linking?.paperless_id === row.paperless_id ? (
                      <MovementPicker
                        row={row}
                        onCancel={() => setLinking(null)}
                        onLinked={async (movement) => {
                          setNotice(`«${row.title}» collegato al movimento del ${formatDateWithYear(movement.date)}`);
                          await reload();
                        }}
                        onError={setError}
                      />
                    ) : null}
                    {isReceipt && openReceipt === row.receipt_id ? (
                      <ReceiptLines
                        receipt={receipt}
                        onError={setError}
                        onDeleted={async (righe) => {
                          setNotice(`«${row.title}» eliminato: ${righe} righe fuori dal ledger`);
                          setOpenReceipt(null);
                          setReceipt(null);
                          await reload();
                        }}
                      />
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>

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

/** The rule of this issuer, when it has one: its window explains a row that stayed alone. */
function ruleOf(rules: DocumentRule[], issuer: string | null): DocumentRule | null {
  if (issuer === null) return null;
  return rules.find((rule) => rule.correspondent === issuer && rule.active) ?? null;
}

/** The lines of one receipt, as the paper printed them, with what the discounts took off. */
function ReceiptLines({
  receipt,
  onDeleted,
  onError,
}: {
  receipt: ReceiptDetail | null;
  /** Lo scontrino non c'è più: la lista si rilegge e la riga aperta si chiude. */
  onDeleted: (righe: number) => void;
  onError: (message: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  if (receipt === null) {
    return <p className="hint" aria-busy="true">Leggo le righe…</p>;
  }

  const remove = async () => {
    setBusy(true);
    try {
      const answer = await api.deleteReceipt(receipt.id);
      onDeleted(answer.deleted.lines);
    } catch (err) {
      onError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="services__picker">
      <p className="hint">
        {receipt.store.name}
        {receipt.store.address === null ? "" : ` · ${receipt.store.address}`}
        {receipt.datetime === null ? "" : ` · ${formatDateWithYear(receipt.datetime.slice(0, 10))}`}
        {" · "}subtotale {formatAmount(receipt.subtotal)}
        {receipt.meal_vouchers === null || receipt.meal_vouchers === undefined
          ? ""
          : ` · buoni pasto ${formatAmount(receipt.meal_vouchers)}`}
        {receipt.meal_voucher_count === null || receipt.meal_voucher_count === undefined
          ? ""
          : ` (${receipt.meal_voucher_count} buoni)`}
        {receipt.saved === "0.00" ? "" : ` · risparmio ${formatAmount(receipt.saved)}`}
      </p>
      <ul className="trash-list">
        {receipt.items.map((line) => (
          <li key={line.line} className="services__payment">
            <span>
              {line.line}. {line.raw_description}
              {line.product === null ? "" : ` · ${line.product}`}
              {line.not_for_sale ? " · NS" : ""}
              {line.discounts.map((discount) => (
                <span key={`${line.line}-${discount.amount}`} className="hint">
                  {" · sconto "}
                  {formatAmount(discount.amount)}
                  {discount.percent === null ? "" : ` (${discount.percent}%)`}
                </span>
              ))}
            </span>
            <span>{formatAmount(line.line_total)}</span>
          </li>
        ))}
      </ul>
      <p className="hint">{receipt.match.text}.</p>
      <details className="account-row__more">
        <summary>Elimina questo scontrino</summary>
        <p className="hint">
          Escono dal ledger le {receipt.items.length} righe e gli sconti stampati sotto: lo scontrino
          non conterà più in <em>Spesa per prodotto</em> e questa riga esce dalla lista — la foto
          resta in Paperless, dove si ritrova cercandola. Il movimento resta nel ledger, senza
          collegamento: il denaro è uscito lo stesso. Non si torna indietro.
        </p>
        <button type="button" className="button" disabled={busy} onClick={() => void remove()}>
          {busy ? "Elimino…" : "Elimina lo scontrino"}
        </button>
      </details>
    </div>
  );
}

/** Finds the movement that pays this document: same issuer, same days, to read. */
function MovementPicker({
  row,
  onLinked,
  onCancel,
  onError,
}: {
  row: PaperworkRow;
  onLinked: (movement: Transaction) => void;
  onCancel: () => void;
  onError: (message: string) => void;
}) {
  const [query, setQuery] = useState(row.issuer ?? "");
  const [found, setFound] = useState<Transaction[] | null>(null);
  const fieldId = useId();

  useEffect(() => {
    let live = true;
    const timer = setTimeout(() => {
      api
        .transactions({ search: query, limit: 10 })
        .then((page) => live && setFound(page.items))
        .catch((err) => live && onError(errorMessage(err)));
    }, 250);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [query, onError]);

  const attach = async (movement: Transaction) => {
    if (row.paperless_id === null) return;
    try {
      await api.linkDocument(movement.id, row.paperless_id);
      onLinked(movement);
    } catch (err) {
      onError(errorMessage(err));
    }
  };

  return (
    <div className="services__picker">
      <div className="field">
        <label htmlFor={`${fieldId}-q`}>Movimento che lo paga</label>
        <input id={`${fieldId}-q`} className="input" autoFocus value={query}
          placeholder="controparte, descrizione o importo"
          onChange={(event) => setQuery(event.target.value)} />
      </div>
      {found === null ? (
        <p className="hint" aria-busy="true">Cerco…</p>
      ) : found.length === 0 ? (
        <p className="hint">Nessun movimento con questa ricerca.</p>
      ) : (
        <ul className="trash-list">
          {found.map((movement) => (
            <li key={movement.id} className="services__payment">
              <span>
                {formatDateWithYear(movement.date)} · {formatAmount(movement.amount)} ·{" "}
                {movement.counterparty ?? movement.description.slice(0, 48)}
              </span>
              <button type="button" className="button button--primary"
                onClick={() => void attach(movement)}>
                Collega
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="account-row__actions">
        <button type="button" className="button button--ghost" onClick={onCancel}>
          Chiudi
        </button>
      </div>
    </div>
  );
}
