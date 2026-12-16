"""Desiderata 5.23: l'elenco degli esercenti e la scheda di uno solo.

Un esercente è chi ha ricevuto i soldi di uno scontrino: il negozio nato
dall'insegna stampata, o un fornitore, una persona, un ente scelto a mano. La
pagina conta gli scontrini e somma i subtotali in `Decimal` — gli importi sono
testo al centesimo — e la scheda porta le insegne stampate che puntano a lui.
"""
from __future__ import annotations

from decimal import Decimal

from amonhen.core.payees import KIND_LABELS
from amonhen.ledger import Ledger


def page(
    ledger: Ledger, *, kind: str = "", query: str = "", limit: int = 20, offset: int = 0,
) -> dict:
    """La pagina degli esercenti, in ordine di nome, con quanto pesa ciascuno."""
    rows, total = ledger.payees_page(kind=kind, query=query, limit=limit, offset=offset)
    totals = _totals(ledger)
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [
            {
                "id": row["id"],
                "name": row["name"],
                "kind": row["kind"],
                "kind_label": KIND_LABELS.get(row["kind"], row["kind"]),
                "aliases": len(ledger.payee_aliases(row["id"])),
                **_rollup(totals.get(row["id"])),
            }
            for row in rows
        ],
    }


def card(ledger: Ledger, payee_id: int, *, limit: int = 20, offset: int = 0) -> dict:
    """Un esercente: le insegne stampate, gli scontrini e quanto ha ricevuto."""
    row = ledger.payee(payee_id)
    if row is None:
        raise KeyError(f"esercente {payee_id} inesistente")
    receipts, total = ledger.payee_receipts(payee_id, limit=limit, offset=offset)
    totals = _totals(ledger).get(payee_id)
    rollup = _rollup(totals)
    # `receipts` nella scheda è l'elenco, non il conteggio: il numero sta in `total`.
    rollup.pop("receipts")
    return {
        "id": row["id"],
        "name": row["name"],
        "kind": row["kind"],
        "kind_label": KIND_LABELS.get(row["kind"], row["kind"]),
        **rollup,
        "aliases": [
            {"raw_name": alias["raw_name"], "created_at": alias["created_at"]}
            for alias in ledger.payee_aliases(payee_id)
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
        "receipts": [
            {
                "id": receipt["id"],
                "date": (receipt["purchased_at"] or "")[:10],
                "printed_name": receipt["store_name"],
                "amount": receipt["total"] or receipt["subtotal"],
            }
            for receipt in receipts
        ],
    }


def _totals(ledger: Ledger) -> dict[int, dict]:
    """Scontrini, speso e ultima volta di ogni esercente, sommati in Decimal."""
    totals: dict[int, dict] = {}
    for row in ledger.payee_totals():
        payee_id = row["payee_id"]
        if payee_id is None:
            continue
        bucket = totals.setdefault(payee_id, {
            "receipts": 0, "spent": Decimal("0.00"), "first_seen": None, "last_seen": None,
        })
        day = (row["purchased_at"] or "")[:10] or None
        bucket["receipts"] += 1
        bucket["spent"] += Decimal(row["subtotal"])
        if day and (bucket["first_seen"] is None or day < bucket["first_seen"]):
            bucket["first_seen"] = day
        if day and (bucket["last_seen"] is None or day > bucket["last_seen"]):
            bucket["last_seen"] = day
    return totals


def _rollup(bucket: dict | None) -> dict:
    bucket = bucket or {"receipts": 0, "spent": Decimal("0.00"), "first_seen": None,
                        "last_seen": None}
    return {
        "receipts": bucket["receipts"],
        "spent": str(bucket["spent"].quantize(Decimal("0.01"))),
        "first_seen": bucket["first_seen"],
        "last_seen": bucket["last_seen"],
    }
