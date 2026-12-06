import { useEffect, useId, useRef, useState } from "react";

import { api, errorMessage } from "../api";
import { formatAmount, formatDateWithYear } from "../format";
import { ProductPriceChart } from "./Charts";
import type { ReceiptProductCard, ReceiptPurchase, SimilarSigla } from "../types";

interface ProductSheetProps {
  open: boolean;
  /** Null is «Senza prodotto»: le righe che nessun alias spiega ancora. */
  productId: number | null;
  months: number;
  onClose: () => void;
  /** Un'unione o una sigla attribuita cambia la lista sotto: la schermata la rilegge. */
  onChanged: () => void;
}

/**
 * Desiderata 5.20: un articolo solo, con tutto quello che c'è dietro.
 *
 * La riga della lista dà i numeri; questa scheda dà i numeri *e* gli scontrini che
 * li producono — data, negozio, sigla come la stampa il foglio, pezzi, prezzo — più
 * i sospetti doppioni, che si uniscono solo se lo dice una persona.
 */
export function ProductSheet({ open, productId, months, onClose, onChanged }: ProductSheetProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [card, setCard] = useState<ReceiptProductCard | null>(null);
  const [purchases, setPurchases] = useState<ReceiptPurchase[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  /** Il nome come lo sta scrivendo: la scheda apre la casella col nome di adesso. */
  const [nameDraft, setNameDraft] = useState("");

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (!open) {
      if (dialog.open) dialog.close();
      return;
    }
    setCard(null);
    setPurchases([]);
    setError(null);
    setNotice(null);
    if (!dialog.open) dialog.showModal();
    void api
      .receiptProduct(productId, months, 0)
      .then((loaded) => {
        setCard(loaded);
        setPurchases(loaded.purchases);
        setNameDraft(loaded.product.name ?? "");
      })
      .catch((failure) => setError(errorMessage(failure)));
  }, [open, productId, months]);

  const more = async () => {
    if (card === null) return;
    setBusy(true);
    try {
      const next = await api.receiptProduct(productId, months, purchases.length);
      setPurchases([...purchases, ...next.purchases]);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  };

  const merge = async (suggestion: SimilarSigla) => {
    if (card === null || suggestion.product_id === null || card.product.id === null) return;
    setBusy(true);
    setError(null);
    try {
      const result = await api.mergeProducts(suggestion.product_id, card.product.id);
      setNotice(`Uniti: ${result.lines} righe e ${result.aliases} sigle passate a «${card.product.name}»`);
      const refreshed = await api.receiptProduct(productId, months, 0);
      setCard(refreshed);
      setPurchases(refreshed.purchases);
      onChanged();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  };

  /** Dalla scheda di «Senza prodotto» una sigla si attribuisce al prodotto che le somiglia. */
  const attributeTo = async (suggestion: SimilarSigla) => {
    if (suggestion.product_id === null) return;
    setBusy(true);
    setError(null);
    try {
      const result = await api.attachSigla(suggestion.product_id, suggestion.sigla);
      setNotice(`«${suggestion.sigla}» è di «${suggestion.name}»: ${result.lines} righe ripuntate`);
      const refreshed = await api.receiptProduct(productId, months, 0);
      setCard(refreshed);
      setPurchases(refreshed.purchases);
      onChanged();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  };

  const attribute = async (suggestion: SimilarSigla) => {
    if (card === null || card.product.id === null) return;
    setBusy(true);
    setError(null);
    try {
      const result = await api.attachSigla(card.product.id, suggestion.sigla);
      setNotice(`«${suggestion.sigla}» è questo prodotto: ${result.lines} righe ripuntate`);
      const refreshed = await api.receiptProduct(productId, months, 0);
      setCard(refreshed);
      setPurchases(refreshed.purchases);
      onChanged();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  };

  /** Il nome si corregge dove lo si legge: la scheda del prodotto. */
  const rename = async () => {
    if (card === null || card.product.id === null) return;
    setBusy(true);
    setError(null);
    try {
      const result = await api.renameProduct(card.product.id, nameDraft.trim());
      setNotice(`Ora si chiama «${result.product.name}»`);
      const refreshed = await api.receiptProduct(productId, months, 0);
      setCard(refreshed);
      setPurchases(refreshed.purchases);
      setNameDraft(refreshed.product.name ?? "");
      onChanged();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  };

  const name = card?.product.name ?? (productId === null ? "Senza prodotto" : "…");
  return (
    <dialog
      ref={dialogRef}
      className="sheet"
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClose={onClose}
      onClick={(event) => {
        if (event.target === dialogRef.current) onClose();
      }}
    >
      <div className="sheet__panel">
        <header className="sheet__header">
          <h2 className="sheet__title" id={titleId}>
            {name}
          </h2>
          <button type="button" className="button button--ghost" onClick={onClose} aria-label="Chiudi">
            ✕
          </button>
        </header>

        {card === null && error === null ? (
          <p className="state" aria-busy="true">
            Leggo…
          </p>
        ) : null}

        {error !== null ? (
          <p className="state state--error" role="alert">
            {error}
          </p>
        ) : null}
        {notice !== null ? (
          <p className="state" role="status">
            {notice}
          </p>
        ) : null}

        {card !== null ? (
          <>
            <p className="chart-note">Letto {card.period.text}.</p>
            <div className="summary-strip">
              <span>
                <strong>{formatAmount(card.summary.spent)}</strong> spesi
              </span>
              <span>
                <strong>{card.summary.pieces}</strong> pezzi
              </span>
              {card.unit_price === null ? null : (
                <span>
                  <strong>{formatAmount(card.unit_price)}</strong> al pezzo
                </span>
              )}
              {card.change === null ? null : (
                <span>
                  <strong>
                    {Number(card.change) > 0 ? "+" : ""}
                    {card.change}%
                  </strong>{" "}
                  sul periodo prima
                </span>
              )}
            </div>
            <p className="chart-note">
              {card.summary.purchases === 1 ? "1 acquisto" : `${card.summary.purchases} acquisti`} in{" "}
              {card.summary.receipts === 1 ? "1 scontrino" : `${card.summary.receipts} scontrini`} ·{" "}
              {card.summary.shops.join(", ")}
            </p>

            <ProductPriceChart months={card.months} />
            {card.months.length > 1 ? (
              <p className="chart-note">
                Prezzo unitario (spesa ÷ pezzi) mese per mese. I mesi in cui il prodotto non è stato
                comprato non ci sono: non sono un prezzo a zero.
              </p>
            ) : null}

            <h3 className="transfer__subtitle">Gli acquisti</h3>
            {purchases.length === 0 ? (
              <p className="state">Nessun acquisto in questa finestra.</p>
            ) : (
              <ul className="trash-list">
                {purchases.map((purchase, index) => (
                  <li className="services__payment" key={`${purchase.date}-${index}`}>
                    <span>
                      {formatDateWithYear(purchase.date)} · {purchase.store}
                      <br />
                      <span className="hint">{purchase.sigla}</span>
                    </span>
                    <span>
                      {formatAmount(purchase.net)}
                      {purchase.unit_price === null
                        ? ""
                        : ` · ${formatAmount(purchase.unit_price)}/pz`}
                      {Number(purchase.quantity) === 1 ? "" : ` · ${purchase.quantity} pz`}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {card.total > purchases.length ? (
              <button type="button" className="button button--block" disabled={busy} onClick={() => void more()}>
                {busy ? "Leggo…" : `Carica altri (${card.total - purchases.length})`}
              </button>
            ) : null}

            {card.similar.length > 0 ? (
              <>
                <h3 className="transfer__subtitle">Possibili doppioni</h3>
                <p className="chart-note">
                  Sigle che si leggono quasi uguale: nessuna è stata unita da sola. Unire sposta le
                  righe già importate, e non si torna indietro.
                </p>
                <ul className="trash-list">
                  {card.similar.map((suggestion) => (
                    <li className="services__payment" key={`${suggestion.kind}-${suggestion.sigla}`}>
                      <span>
                        <span className="hint">{suggestion.sigla}</span>
                        <br />
                        {suggestion.kind === "product" ? (
                          <>
                            prodotto «{suggestion.name}» · {suggestion.score}% simile
                          </>
                        ) : (
                          <>
                            senza prodotto · {suggestion.purchases} righe ·{" "}
                            {formatAmount(suggestion.spent ?? "0")} · {suggestion.score}% simile
                          </>
                        )}
                      </span>
                      {card.product.id === null ? (
                        <button
                          type="button"
                          className="button button--ghost"
                          disabled={busy || suggestion.product_id === null}
                          onClick={() => void attributeTo(suggestion)}
                        >
                          È di «{suggestion.name}»
                        </button>
                      ) : suggestion.kind === "product" ? (
                        <button
                          type="button"
                          className="button button--ghost"
                          disabled={busy || suggestion.product_id === null}
                          onClick={() => void merge(suggestion)}
                        >
                          Unisci a questo
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="button button--ghost"
                          disabled={busy || card.product.id === null}
                          onClick={() => void attribute(suggestion)}
                        >
                          È questo prodotto
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              </>
            ) : null}

            {card.product.id === null ? null : (
              <details className="account-row__more">
                <summary>Rinomina questo prodotto</summary>
                <div className="field">
                  <label htmlFor={`${titleId}-name`}>Nome del prodotto</label>
                  <input
                    id={`${titleId}-name`}
                    className="input"
                    value={nameDraft}
                    onChange={(event) => setNameDraft(event.target.value)}
                  />
                </div>
                <button
                  type="button"
                  className="button"
                  disabled={busy || nameDraft.trim() === "" || nameDraft.trim() === card.product.name}
                  onClick={() => void rename()}
                >
                  Salva il nome
                </button>
                <p className="hint">
                  Cambia il nome, non la sigla stampata sullo scontrino: righe e alias restano dove
                  sono, e il nome nuovo vale anche per gli acquisti già importati.
                </p>
              </details>
            )}
          </>
        ) : null}
      </div>
    </dialog>
  );
}
