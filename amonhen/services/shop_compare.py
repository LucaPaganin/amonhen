"""Desiderata 5.22: gli stessi scontrini, letti per negozio.

*Spesa per prodotto* dice quanto costa una cosa; questa pagina dice **dove** conviene
comprarla. I soldi spesi in ogni negozio sono la somma delle righe dei suoi scontrini
al netto degli sconti stampati sotto, e il confronto fra due negozi si fa solo su un
prodotto che è stato comprato in entrambi: il prezzo unitario è la spesa divisa per i
pezzi, come nella sezione 5.20, perché due formati diversi non si paragonano.

L'indice di convenienza di un negozio è la media, sui prodotti in comune, di quanto
quel negozio costa rispetto al più economico per quel prodotto: 100 vuol dire «il più
economico su tutto», 112 «il 12% in più, in media». I prodotti in comune sono pochi
finché gli scontrini sono pochi, e il numero di quanti ne ha letti viaggia con l'indice:
un indice su due prodotti è un'anatra zoppa, non un verdetto.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from amonhen.ledger import Ledger
from amonhen.services.receipt_items import (
    _money,
    _period,
    _period_text,
    _products_from_sigla,
    _unit_price,
)

# Un decimo di punto: la precisione che una persona legge, il resto è arrotondamento.
INDEX_STEP = Decimal("0.1")


def compare(
    ledger: Ledger, today: dt.date, *, months: int = 12, query: str = "",
    category: str = "", limit: int = 20, offset: int = 0,
) -> dict:
    """I negozi del periodo, e i prodotti su cui si possono davvero confrontare."""
    start, end = _period(today, months)
    lines, discounts = ledger.receipt_lines(start=start.isoformat(), end=end.isoformat())

    text = query.strip().lower()
    wanted = category.strip()
    # La ricerca guarda anche la sigla stampata: la stessa regola di *Spesa per prodotto*.
    by_sigla = _products_from_sigla(ledger, text, start, end) if text else set()

    stores = _stores(lines, discounts, text=text, wanted=wanted, by_sigla=by_sigla)
    comparisons = _comparisons(lines, discounts, text=text, wanted=wanted, by_sigla=by_sigla)
    _add_index(stores, comparisons)
    comparisons.sort(key=lambda row: (-Decimal(row["gap"]), row["product"] or ""))
    ordered = sorted(
        stores.values(),
        key=lambda row: (row["index"] is None, Decimal(row["index"] or "0"), -row["spent"]),
    )

    return {
        "period": {
            "months": months,
            "from": start.isoformat(),
            "to": end.isoformat(),
            "text": _period_text(start, end, months),
        },
        "summary": _summary(stores, comparisons, lines, discounts, text, wanted, by_sigla),
        "total": len(comparisons),
        "limit": limit,
        "offset": offset,
        "stores": [_store_payload(row) for row in ordered],
        "items": [_comparison_payload(row) for row in comparisons[offset:offset + limit]],
    }


def _lines(lines, discounts, *, text: str, wanted: str, by_sigla: set) -> list[dict]:
    """Le righe che i filtri lasciano passare, con il netto e i pezzi già letti."""
    kept: list[dict] = []
    for row in lines:
        product = row["product"]
        if wanted and (row["category"] or "") != wanted:
            continue
        if text and not (
            text in (product or "").lower() or row["product_id"] in by_sigla
        ):
            continue
        under = discounts.get(row["id"], [])
        net = Decimal(row["line_total"]) + sum(
            (Decimal(discount["amount"]) for discount in under), Decimal("0.00")
        )
        saved = -sum((Decimal(discount["amount"]) for discount in under), Decimal("0.00"))
        kept.append({
            "receipt_id": row["receipt_id"],
            # La chiave è l'esercente (payee), non l'insegna stampata: due grafie
            # dello stesso negozio sono un negozio solo, e rinominarlo lo rinomina qui.
            "store_key": row["payee_id"] if row["payee_id"] is not None else row["store_name"],
            "store": row["payee"] or row["store_name"],
            "product_id": row["product_id"],
            "product": product,
            "category": row["category"],
            "net": net,
            "saved": saved,
            "pieces": Decimal(row["quantity"] or "0"),
        })
    return kept


def _stores(lines, discounts, *, text: str, wanted: str, by_sigla: set) -> dict[str, dict]:
    """I soldi spesi in ogni negozio: tutto quello che gli scontrini dicono del negozio."""
    stores: dict = {}
    for row in _lines(lines, discounts, text=text, wanted=wanted, by_sigla=by_sigla):
        store = stores.setdefault(row["store_key"], {
            "store": row["store"], "spent": Decimal("0.00"), "saved": Decimal("0.00"),
            "pieces": Decimal("0.00"), "receipts": set(), "lines": 0, "products": set(),
            "unmapped": Decimal("0.00"),
        })
        store["spent"] += row["net"]
        store["saved"] += row["saved"]
        store["pieces"] += row["pieces"]
        store["receipts"].add(row["receipt_id"])
        store["lines"] += 1
        if row["product_id"] is None:
            store["unmapped"] += row["net"]
        else:
            store["products"].add(row["product_id"])
    return stores


def _comparisons(lines, discounts, *, text: str, wanted: str, by_sigla: set) -> list[dict]:
    """Un prodotto per riga, con il prezzo al pezzo di ogni negozio che lo vende."""
    by_product: dict[int, dict] = {}
    for row in _lines(lines, discounts, text=text, wanted=wanted, by_sigla=by_sigla):
        if row["product_id"] is None:
            continue
        product = by_product.setdefault(row["product_id"], {
            "product_id": row["product_id"], "product": row["product"],
            "category": row["category"], "shops": {},
        })
        shop = product["shops"].setdefault(row["store_key"], {
            "store_key": row["store_key"], "store": row["store"],
            "spent": Decimal("0.00"), "pieces": Decimal("0.00"),
        })
        shop["spent"] += row["net"]
        shop["pieces"] += row["pieces"]

    comparisons: list[dict] = []
    for product in by_product.values():
        if len(product["shops"]) < 2:
            continue
        shops = []
        for shop in product["shops"].values():
            price = _unit_price(shop["spent"], shop["pieces"])
            if price is None:
                continue
            shops.append({
                "store_key": shop["store_key"], "store": shop["store"],
                "unit_price": price,
                "pieces": _money(shop["pieces"]), "spent": _money(shop["spent"]),
            })
        if len(shops) < 2:
            continue
        lowest = min(Decimal(shop["unit_price"]) for shop in shops)
        highest = max(Decimal(shop["unit_price"]) for shop in shops)
        for shop in shops:
            shop["cheapest"] = Decimal(shop["unit_price"]) == lowest
        comparisons.append({
            "product_id": product["product_id"],
            "product": product["product"],
            "category": product["category"],
            "shops": sorted(shops, key=lambda shop: (Decimal(shop["unit_price"]), shop["store"])),
            "gap": _money(highest - lowest),
            "gap_percent": str(
                ((highest - lowest) / lowest * 100).quantize(INDEX_STEP)
            ) if lowest > 0 else None,
        })
    return comparisons


def _add_index(stores: dict[str, dict], comparisons: list[dict]) -> None:
    """Quanto costa un negozio rispetto al più economico, sui prodotti in comune.

    Ogni prodotto conta una volta, che lo si compri una volta o dieci: è un indice di
    prezzo, non di spesa, e un prodotto comprato spesso non deve pesare di più.
    """
    ratios: dict = {}
    for row in comparisons:
        lowest = min(Decimal(shop["unit_price"]) for shop in row["shops"])
        if lowest <= 0:
            continue
        for shop in row["shops"]:
            ratios.setdefault(shop["store_key"], []).append(Decimal(shop["unit_price"]) / lowest)
    for store, rows in stores.items():
        found = ratios.get(store, [])
        rows["index_products"] = len(found)
        rows["index"] = (
            str((sum(found, Decimal("0.00")) / len(found) * 100).quantize(INDEX_STEP))
            if found else None
        )


def _summary(stores, comparisons, lines, discounts, text, wanted, by_sigla) -> dict:
    """Le stesse righe filtrate che la lista mostra, contate una volta sola."""
    spent = sum((row["spent"] for row in stores.values()), Decimal("0.00"))
    saved = sum((row["saved"] for row in stores.values()), Decimal("0.00"))
    pieces = sum((row["pieces"] for row in stores.values()), Decimal("0.00"))
    receipts: set[int] = set()
    products: set[int] = set()
    for row in stores.values():
        receipts |= row["receipts"]
        products |= row["products"]
    unmapped = sum((row["unmapped"] for row in stores.values()), Decimal("0.00"))
    return {
        "spent": _money(spent),
        "saved": _money(saved),
        "pieces": _money(pieces),
        "receipts": len(receipts),
        "shops": len(stores),
        "products": len(products),
        "compared": len(comparisons),
        "unmapped_lines_spent": _money(unmapped),
    }


def _store_payload(row: dict) -> dict:
    return {
        "store": row["store"],
        "spent": _money(row["spent"]),
        "saved": _money(row["saved"]),
        "pieces": _money(row["pieces"]),
        "receipts": len(row["receipts"]),
        "lines": row["lines"],
        "products": len(row["products"]),
        "unmapped_lines_spent": _money(row["unmapped"]),
        "index": row["index"],
        "index_products": row["index_products"],
    }


def _comparison_payload(row: dict) -> dict:
    return {
        "product_id": row["product_id"],
        "product": row["product"],
        "category": row["category"],
        "gap": row["gap"],
        "gap_percent": row["gap_percent"],
        "shops": [
            {
                "store": shop["store"], "unit_price": shop["unit_price"],
                "pieces": shop["pieces"], "spent": shop["spent"],
                "cheapest": shop["cheapest"],
            }
            for shop in row["shops"]
        ],
    }
