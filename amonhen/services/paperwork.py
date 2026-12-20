"""Desiderata 5.16-bis: the paperwork of the archive, one list for its kinds.

Fatture, ricevute e bollette sono documenti di Paperless; gli scontrini stanno nel
ledger, con la foto archiviata nello stesso posto. Una persona cerca una carta, non
il sistema che la tiene: la pagina unisce le due fonti, ordina per data e dice di
che tipo è ogni riga — così «dove è quella bolletta?» ha una risposta sola.

Le due fonti paginano ognuna per conto suo, quindi una pagina unificata si compone
chiedendo a ciascuna le prime `offset + limit` righe (non di più di `MAX_FETCH`),
unendole e tagliando. È il costo di una lista che attraversa due archivi; su un
archivio personale di qualche migliaio di documenti resta una richiesta per fonte.
"""
from __future__ import annotations

import datetime as dt

from amonhen.ledger import Ledger

# Quanto si chiede a ciascuna fonte per comporre una pagina: oltre questo, una
# pagina profonda costerebbe più di quanto una persona legga.
MAX_FETCH = 500

RECEIPT_KIND = "Scontrino"


def page(
    ledger: Ledger, source, *, kind: str = "", query: str = "", offset: int = 0, limit: int = 20,
) -> dict:
    """One page of paperwork across Paperless and the receipts, newest first.

    `kind` narrows the list to one of the row kinds ("Fattura", "Bolletta",
    "Ricevuta sanitaria", "Scontrino") and, when it names a Paperless type, keeps
    the request to that type alone.
    """
    wanted = kind.strip()
    fetch = min(offset + limit, MAX_FETCH)
    rows: list[dict] = []
    total = 0

    if wanted in ("", RECEIPT_KIND):
        receipts, receipt_total = ledger.receipts_page(
            query=query, offset=0, limit=fetch
        )
        rows.extend(_receipt_row(row) for row in receipts)
        total += receipt_total

    if source is not None and wanted != RECEIPT_KIND:
        kinds = (wanted,) if wanted else None
        documents, document_total = source.invoices(query, 0, fetch, kinds=kinds)
        links = ledger.movements_of_documents([item["paperless_id"] for item in documents])
        rows.extend(
            {
                "kind": item["kind"] or "Documento",
                "title": item["title"],
                "date": item["created"],
                "issuer": item["correspondent"],
                "amount": item["amount"],
                "paperless_id": item["paperless_id"],
                "receipt_id": None,
                "movements": [
                    {"id": row["id"], "date": row["date"], "amount": row["amount"],
                     "description": row["description"]}
                    for row in links.get(item["paperless_id"], [])
                ],
            }
            for item in documents
        )
        total += document_total

    ordered = sorted(rows, key=_order, reverse=True)
    return {
        "configured": source is not None,
        "kind": wanted,
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": ordered[offset:offset + limit],
    }


def _order(row: dict) -> tuple:
    """Newest first, and a receipt after the document of the same day: the receipt is the paper.

    The id is the tiebreak of its own source; the kind keeps two sources from
    interleaving by an id that means nothing across them.
    """
    return (row["date"] or "", row["kind"], row["paperless_id"] or row["receipt_id"] or 0)


def _receipt_row(row) -> dict:
    """A receipt as the unified list shows it: the same shape as a Paperless document."""
    day = (row["purchased_at"] or "")[:10]
    store = row["issuer_name"]
    total = row["total"] or row["subtotal"]
    vouchers = row["meal_vouchers"]
    return {
        "kind": RECEIPT_KIND,
        "title": f"Scontrino {store}" + (f" {_italian_day(day)}" if day else ""),
        "date": day or None,
        "issuer": store,
        "amount": total,
        # Pagato tutto in buoni pasto: non manca un movimento, la carta non c'entra.
        "vouchers_only": bool(vouchers) and _cents(total) == _cents(vouchers),
        "meal_vouchers": vouchers,
        "paperless_id": row["paperless_document_id"],
        "receipt_id": row["id"],
        "movements": (
            [{
                "id": row["transaction_id"],
                "date": row["movement_date"],
                "amount": row["movement_amount"],
                "description": row["movement_description"],
            }]
            if row["transaction_id"] is not None
            else []
        ),
    }


def _cents(value) -> int | None:
    """Un importo in centesimi interi: il confronto fra i buoni e il totale non si fa in virgola."""
    if value is None or value == "":
        return None
    return int(round(float(str(value).replace(",", ".")) * 100))


def _italian_day(day: str) -> str:
    """A stored `YYYY-MM-DD` the way the archive writes a date in a title."""
    try:
        return dt.date.fromisoformat(day).strftime("%d/%m/%Y")
    except ValueError:
        return day
