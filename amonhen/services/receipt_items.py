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
from decimal import Decimal

from amonhen.ledger import Ledger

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
    kept = [
        reading for reading in current.values()
        if (not text or text in (reading["product"] or "").lower())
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
        reading["shops"].add(row["store_name"])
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
