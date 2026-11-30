"""Desiderata 5.19, pure: the arithmetic a receipt must pass and how far its payment may sit.

A shop receipt states a subtotal of its own, and the lines plus their discounts
have to add up to it: that sum is the only thing telling a misread line from a
real one, so a receipt that does not add up is refused instead of stored.

The payment is a movement with the same amount a couple of days around the
receipt's own moment. Two candidates are a choice, and a choice is a person's:
this module never picks between them.
"""
from __future__ import annotations

import datetime as dt
from decimal import ROUND_HALF_UP, Decimal

# How far from the receipt's day its payment may sit. A card payment lands on
# the day or the one after; a delayed one a little later. Wider than this and
# two identical shops on the same week become each other's candidate.
MATCH_BEFORE_DAYS = 2
MATCH_AFTER_DAYS = 2

# A cent is the smallest thing a receipt may be off by and still be a rounding
# difference rather than a misread line.
TOLERANCE = Decimal("0.01")

CENT = Decimal("0.01")


def window_text() -> str:
    """The window in a person's words, never as two signed numbers."""
    return (
        f"da {MATCH_BEFORE_DAYS} giorni prima a {MATCH_AFTER_DAYS} giorni dopo "
        "la data dello scontrino"
    )


def euro(value: float | str | Decimal | None, field: str) -> Decimal | None:
    """A JSON amount as euro, refusing what carries less than a cent.

    The extraction reads a printed figure, so a third decimal means it read
    something else: rounding it silently would store a number the paper does not
    say.
    """
    if value is None:
        return None
    amount = Decimal(str(value))
    rounded = amount.quantize(CENT, rounding=ROUND_HALF_UP)
    if rounded != amount:
        raise ValueError(f"{field}: {value} non è un importo in centesimi")
    return rounded


def money(value: Decimal) -> str:
    """A figure the way the receipt writes it: comma for the cents."""
    return f"{value:.2f}".replace(".", ",")


def receipt_day(purchased_at: str | None) -> dt.date | None:
    """The day of the receipt, from the `YYYY-MM-DDTHH:MM` the extraction gives."""
    if not purchased_at:
        return None
    try:
        return dt.date.fromisoformat(purchased_at[:10])
    except (TypeError, ValueError):
        return None


def lines_total(items) -> Decimal:
    """What the lines and the discounts on them add up to: the figure the subtotal must equal."""
    total = Decimal("0.00")
    for item in items:
        total += item.line_total
        for discount in item.discounts:
            total += discount.amount
    return total


def discounts_total(items) -> Decimal:
    """What the discounts took off, as a positive figure: the saving a person reads."""
    total = Decimal("0.00")
    for item in items:
        for discount in item.discounts:
            total += discount.amount
    return -total


def validation_problem(subtotal: Decimal, items) -> str | None:
    """Why the receipt does not add up, or None when it does.

    The sentence names both figures and the difference: the person who shot the
    photo has to see which number to correct without opening the image again.
    """
    difference = lines_total(items) - subtotal
    if abs(difference) <= TOLERANCE:
        return None
    return (
        f"righe e sconti sommano {money(lines_total(items))} euro e lo scontrino dice "
        f"{money(subtotal)} euro: differenza {money(difference)} euro"
    )
