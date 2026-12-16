"""Desiderata 5.20: cosa dicono gli scontrini, prodotto per prodotto.

Uno scontrino è una fotografia di un giorno; molti scontrini sono una serie. Questa
pagina risponde a due domande che una persona si fa davanti alla spesa: *quanto
spendo di questo prodotto* e *sta diventando più caro?* — la spesa netta del
periodo (righe meno sconti), i pezzi, il prezzo unitario, e la sua variazione
rispetto al periodo precedente della stessa lunghezza.

Le somme si fanno qui, in Decimal, sulle righe lette dal ledger: gli importi sono
testo al centesimo e una somma in virgola mobile su centinaia di righe sbaglia
l'ultimo centesimo. Il periodo è dichiarato in chiaro e la variazione si calcola
solo quando entrambi i periodi hanno un prezzo: senza il prima non c'è un dopo.
"""
from __future__ import annotations

import datetime as dt
import sqlite3
from decimal import Decimal

from amonhen.core.receipts import SIMILAR_SIGLA, sigla_similarity
from amonhen.ledger import Ledger
from amonhen.ledger.definitions import RECEIPT_DAY_SQL

# La finestra che una persona sceglie: mesi interi fino a oggi. Zero è tutto.
WINDOWS = (6, 12, 24)
DEFAULT_MONTHS = 12

# Quante cifre porta la variazione: un decimo di punto è la precisione che una
# persona legge, e il resto è rumore di arrotondamento.
CHANGE_STEP = Decimal("0.1")


def overview(
    ledger: Ledger, today: dt.date, *, months: int = DEFAULT_MONTHS, query: str = "",
    category: str = "", limit: int = 20, offset: int = 0,
) -> dict:
    """The products of the receipts in the window, the ones that weighed most first."""
    start, end = _period(today, months)
    current = _readings(*ledger.receipt_lines(start=start.isoformat(), end=end.isoformat()))
    before = _readings(*ledger.receipt_lines(
        start=_previous_start(start, end).isoformat(), end=(start - dt.timedelta(days=1)).isoformat()
    ))

    text = query.strip().lower()
    wanted = category.strip()
    # La ricerca guarda il nome del prodotto e la sigla stampata: chi ricorda
    # «BUC.TON» non deve sapere che l'abbiamo chiamato «Bucatini tonno/carciofi».
    by_sigla = _products_from_sigla(ledger, text, start, end) if text else set()
    kept = [
        reading for reading in current.values()
        if (not text or text in (reading["product"] or "").lower()
            or reading["key"][0] in by_sigla)
        and (not wanted or (reading["category"] or "") == wanted)
    ]
    kept.sort(key=lambda reading: reading["spent"], reverse=True)

    return {
        "period": {
            "months": months,
            "from": start.isoformat(),
            "to": end.isoformat(),
            "text": _period_text(start, end, months),
        },
        "previous": {
            "from": _previous_start(start, end).isoformat(),
            "to": (start - dt.timedelta(days=1)).isoformat(),
        },
        "summary": _summary(kept),
        "total": len(kept),
        "limit": limit,
        "offset": offset,
        "items": [
            _payload(reading, before.get(reading["key"]))
            for reading in kept[offset:offset + limit]
        ],
    }


def product_card(
    ledger: Ledger, *, product_id: int | None, today: dt.date,
    months: int = DEFAULT_MONTHS, limit: int = 20, offset: int = 0,
) -> dict:
    """Un prodotto solo: i suoi numeri, i mesi, e gli scontrini in cui è stato comprato.

    Le cifre sono quelle della riga nella lista — `_readings` e `_payload` sono gli
    stessi — così la scheda non può dire un numero diverso da quello da cui si è
    aperta. Gli acquisti portano la sigla come la stampa il foglio: è quella che si
    cerca, non il nome che le abbiamo dato.
    """
    start, end = _period(today, months)
    lines, discounts = ledger.receipt_lines(start=start.isoformat(), end=end.isoformat())
    current = _readings(
        [row for row in lines if row["product_id"] == product_id], discounts
    )
    before_lines, before_discounts = ledger.receipt_lines(
        start=_previous_start(start, end).isoformat(), end=(start - dt.timedelta(days=1)).isoformat()
    )
    before = _readings(
        [row for row in before_lines if row["product_id"] == product_id], before_discounts
    )

    reading = next(iter(current.values()), None)
    if reading is None:
        # Il prodotto esiste ma in questa finestra non è stato comprato: la scheda
        # resta apribile e dice zero, invece di sparire.
        known = ledger.product_name(product_id) if product_id is not None else None
        if product_id is not None and known is None:
            raise KeyError(f"prodotto {product_id} inesistente")
        reading = {
            "key": (product_id, known["name"] if known else None),
            "product": known["name"] if known else None,
            "category": known["category"] if known else None,
            "spent": Decimal("0.00"), "saved": Decimal("0.00"), "pieces": Decimal("0.00"),
            "receipts": set(), "shops": set(), "months": {}, "last_seen": None,
            "last_unit_price": None,
        }
    previous = next(iter(before.values()), None)
    payload = _payload(reading, previous)

    purchases = ledger.product_purchases(
        product_id=product_id, start=start.isoformat(), end=end.isoformat()
    )
    return {
        "product": {
            "id": product_id,
            "name": payload["product"],
            "category": payload["category"],
        },
        "period": {
            "months": months,
            "from": start.isoformat(),
            "to": end.isoformat(),
            "text": _period_text(start, end, months),
        },
        "previous": {
            "from": _previous_start(start, end).isoformat(),
            "to": (start - dt.timedelta(days=1)).isoformat(),
        },
        "summary": {
            "spent": payload["spent"],
            "saved": payload["saved"],
            "pieces": payload["pieces"],
            "purchases": len(purchases),
            "receipts": payload["receipts"],
            "shops": payload["shops"],
        },
        "unit_price": payload["unit_price"],
        "last_unit_price": payload["last_unit_price"],
        "last_seen": payload["last_seen"],
        "change": payload["change"],
        "months": payload["months"],
        # I sospetti doppioni: mostrati, mai uniti da soli.
        "similar": similar_to(ledger, product_id),
        "total": len(purchases),
        "limit": limit,
        "offset": offset,
        "purchases": [
            {
                "date": (row["purchased_at"] or "")[:10],
                "store": row["payee_name"] or row["store_name"],
                "sigla": row["raw_description"],
                "quantity": row["quantity"] or "0",
                "unit_price": _unit_price(
                    Decimal(row["line_total"]) + Decimal(row["discount"]),
                    Decimal(row["quantity"] or "0"),
                ),
                "net": _money(Decimal(row["line_total"]) + Decimal(row["discount"])),
            }
            for row in purchases[offset:offset + limit]
        ],
    }


def similar_to(ledger: Ledger, product_id: int | None, *, limit: int = 8) -> list[dict]:
    """Le sigle che sembrano questa senza esserlo (ancora).

    Due tipi di sospetto, mai uniti da soli: un altro **prodotto** con una sigla
    simile — da unire a questo — e una sigla **senza alias** che somiglia a una di
    questo prodotto — da attribuirgli. La somiglianza si misura sulla forma
    canonica (`core.receipts.canonical_sigla`), che ignora punteggiatura, spazi
    doppi e i caratteri che lo stampo confonde.
    """
    aliases = _alias_rows(ledger)
    unmapped = _unmapped_sigle(ledger)
    suggestions: list[dict] = []

    if product_id is None:
        # Dalla scheda di «Senza prodotto» il sospetto è un prodotto che aspetta
        # proprio questa riga: la sigla da attribuire è la nostra, non la sua.
        for sigla in unmapped:
            best, best_alias = _best_product_for(aliases, sigla["sigla"])
            if best < SIMILAR_SIGLA:
                continue
            suggestions.append({
                "kind": "product",
                "product_id": best_alias["product_id"],
                "name": best_alias["product"],
                "category": best_alias["category"],
                "sigla": sigla["sigla"],
                "score": _score(best),
                "purchases": sigla["lines"],
                "spent": _money(sigla["spent"]),
            })
    else:
        mine = [row["raw_description"] for row in aliases if row["product_id"] == product_id]
        if not mine:
            return []
        for row in aliases:
            if row["product_id"] == product_id:
                continue
            best, best_sigla = _best_match(mine, [row["raw_description"]])
            if best >= SIMILAR_SIGLA:
                suggestions.append({
                    "kind": "product",
                    "product_id": row["product_id"],
                    "name": row["product"],
                    "category": row["category"],
                    "sigla": best_sigla,
                    "score": _score(best),
                })
        for row in unmapped:
            best, _ = _best_match(mine, [row["sigla"]])
            if best >= SIMILAR_SIGLA:
                suggestions.append({
                    "kind": "sigla",
                    "product_id": None,
                    "name": None,
                    "category": None,
                    "sigla": row["sigla"],
                    "score": _score(best),
                    "purchases": row["lines"],
                    "spent": _money(row["spent"]),
                })

    suggestions.sort(key=lambda item: (-int(item["score"]), item["sigla"]))
    return suggestions[:limit]


def _best_product_for(aliases: list[sqlite3.Row], sigla: str) -> tuple[float, dict]:
    """Il prodotto la cui sigla somiglia di più a questa, e quanto."""
    best, best_row = 0.0, {"product_id": None, "product": None, "category": None}
    for row in aliases:
        score = sigla_similarity(sigla, row["raw_description"])
        if score > best:
            best, best_row = score, row
    return best, best_row


def _alias_rows(ledger: Ledger) -> list[sqlite3.Row]:
    return ledger.conn.execute(
        """SELECT a.raw_description, a.product_id, p.name AS product, c.name AS category
           FROM product_alias a
           JOIN product p ON p.id = a.product_id
           LEFT JOIN accounts c ON c.id = p.category_id
           ORDER BY a.key"""
    ).fetchall()


def _unmapped_sigle(ledger: Ledger) -> list[dict]:
    """Le sigle che nessun alias spiega, con quante righe e quanti soldi muovono."""
    readings: dict[str, dict] = {}
    for row in ledger.conn.execute(
        """SELECT i.raw_description AS sigla, i.line_total AS total,
                  COALESCE((SELECT SUM(d.amount) FROM receipt_discount d
                            WHERE d.item_id = i.id), '0.00') AS discount
           FROM receipt_item i
           WHERE i.product_id IS NULL"""
    ):
        key = row["sigla"].strip().lower()
        reading = readings.setdefault(key, {"sigla": row["sigla"].strip(), "lines": 0,
                                            "spent": Decimal("0.00")})
        reading["lines"] += 1
        reading["spent"] += Decimal(row["total"]) + Decimal(row["discount"])
    return list(readings.values())


def _best_match(mine: list[str], theirs: list[str]) -> tuple[float, str]:
    """Il migliore accostamento fra due gruppi di sigle: quanto, e quale sigla."""
    best, best_sigla = 0.0, theirs[0] if theirs else ""
    for left in mine:
        for right in theirs:
            score = sigla_similarity(left, right)
            if score > best:
                best, best_sigla = score, right
    return best, best_sigla


def _score(value: float) -> str:
    """Una somiglianza in percentuale intera: 87% si legge, 0,8713 no."""
    return str(round(value * 100))


def _products_from_sigla(
    ledger: Ledger, text: str, start: dt.date, end: dt.date
) -> set[int | None]:
    """I prodotti con una riga stampata che contiene il testo cercato."""
    return {
        row["product_id"]
        for row in ledger.conn.execute(
            f"""SELECT DISTINCT i.product_id
               FROM receipt_item i
               JOIN receipt r ON r.id = i.receipt_id
               WHERE lower(i.raw_description) LIKE ?
                 AND {RECEIPT_DAY_SQL} >= ? AND {RECEIPT_DAY_SQL} <= ?""",
            (f"%{text}%", start.isoformat(), end.isoformat()),
        )
    }


def _readings(lines, discounts) -> dict[tuple, dict]:
    """The lines folded by product: what it cost, how much of it, and month by month.

    A line with no alias yet has no product and lands under `None`: it still counts
    in the totals, because the money was spent whether or not the sigla is known.
    """
    readings: dict[tuple, dict] = {}
    for row in lines:
        key = (row["product_id"], row["product"] or "")
        reading = readings.setdefault(key, {
            "key": key,
            "product": row["product"],
            "category": row["category"],
            "spent": Decimal("0.00"),
            "saved": Decimal("0.00"),
            "pieces": Decimal("0.00"),
            "receipts": set(),
            "shops": set(),
            "months": {},
            "last_seen": None,
            "last_unit_price": None,
        })
        under = discounts.get(row["id"], [])
        net = Decimal(row["line_total"]) + sum((Decimal(row["amount"]) for row in under), Decimal("0.00"))
        saved = -sum((Decimal(row["amount"]) for row in under), Decimal("0.00"))
        quantity = Decimal(row["quantity"] or "0")
        day = (row["purchased_at"] or "")[:10]
        month = day[:7]

        reading["spent"] += net
        reading["saved"] += saved
        reading["pieces"] += quantity
        reading["receipts"].add(row["receipt_id"])
        reading["shops"].add(row["payee"] or row["store_name"])
        bucket = reading["months"].setdefault(month, {"spent": Decimal("0.00"), "pieces": Decimal("0.00")})
        bucket["spent"] += net
        bucket["pieces"] += quantity
        if day and (reading["last_seen"] is None or day >= reading["last_seen"]):
            reading["last_seen"] = day
            reading["last_unit_price"] = _unit_price(net, quantity)
    return readings


def _payload(reading: dict, before: dict | None) -> dict:
    """One row of the list: what the product cost, and where it is going."""
    unit = _unit_price(reading["spent"], reading["pieces"])
    previous = _unit_price(before["spent"], before["pieces"]) if before is not None else None
    return {
        # La chiave con cui la riga apre la sua scheda: None è «Senza prodotto».
        "product_id": reading["key"][0],
        "product": reading["product"],
        "category": reading["category"],
        "spent": _money(reading["spent"]),
        "saved": _money(reading["saved"]),
        "pieces": _money(reading["pieces"]),
        "receipts": len(reading["receipts"]),
        "shops": sorted(reading["shops"]),
        "unit_price": unit,
        "last_unit_price": reading["last_unit_price"],
        "last_seen": reading["last_seen"],
        "change": _change(unit, previous),
        "months": [
            {
                "month": month,
                "spent": _money(values["spent"]),
                "pieces": _money(values["pieces"]),
                "unit_price": _unit_price(values["spent"], values["pieces"]),
            }
            for month, values in sorted(reading["months"].items())
        ],
    }


def _summary(readings: list[dict]) -> dict:
    """What the list adds up to: the same set the person is looking at, not another."""
    spent = sum((reading["spent"] for reading in readings), Decimal("0.00"))
    saved = sum((reading["saved"] for reading in readings), Decimal("0.00"))
    pieces = sum((reading["pieces"] for reading in readings), Decimal("0.00"))
    receipts = set()
    for reading in readings:
        receipts |= reading["receipts"]
    unmapped = [reading for reading in readings if reading["product"] is None]
    return {
        "spent": _money(spent),
        "saved": _money(saved),
        "pieces": _money(pieces),
        "products": len(readings),
        "receipts": len(receipts),
        # Le righe senza alias restano contate: dicono quanta spesa non ha ancora un nome.
        "unmapped_lines_spent": _money(sum((r["spent"] for r in unmapped), Decimal("0.00"))),
    }


def _period(today: dt.date, months: int) -> tuple[dt.date, dt.date]:
    """From the first day of the window's first month to today, included."""
    if months <= 0:
        return dt.date(1970, 1, 1), today
    start = _add_months(today.replace(day=1), -(months - 1))
    return start, today


def _period_text(start: dt.date, end: dt.date, months: int) -> str:
    """The window in words: «tutto» is not «dal 1970», which nobody read."""
    if months <= 0:
        return f"tutti gli scontrini importati, fino al {_italian(end)}"
    return f"dal {_italian(start)} al {_italian(end)}"


def _previous_start(start: dt.date, end: dt.date) -> dt.date:
    """The first day of a window as long as this one, ending the day before it starts."""
    return start - dt.timedelta(days=(end - start).days + 1)


def _add_months(day: dt.date, months: int) -> dt.date:
    index = day.year * 12 + (day.month - 1) + months
    return dt.date(index // 12, index % 12 + 1, 1)


def _unit_price(total: Decimal, pieces: Decimal) -> str | None:
    """What one piece cost: the only price two trips to the shop can be compared by."""
    if pieces <= 0:
        return None
    return _money(total / pieces)


def _change(now: str | None, before: str | None) -> str | None:
    """How much the unit price moved since the previous window, in percent."""
    if now is None or before is None or Decimal(before) == 0:
        return None
    percent = (Decimal(now) - Decimal(before)) / Decimal(before) * 100
    return str(percent.quantize(CHANGE_STEP))


def _money(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.01")))


def _italian(day: dt.date) -> str:
    return day.strftime("%d/%m/%Y")
