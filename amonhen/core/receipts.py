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
from difflib import SequenceMatcher

# How far from the receipt's day its payment may sit. A card payment lands on
# the day or the one after; a delayed one a little later. Wider than this and
# two identical shops on the same week become each other's candidate.
MATCH_BEFORE_DAYS = 2
MATCH_AFTER_DAYS = 2

# A cent is the smallest thing a receipt may be off by and still be a rounding
# difference rather than a misread line.
TOLERANCE = Decimal("0.01")

CENT = Decimal("0.01")


# Due sigle «simili» non sono lo stesso prodotto: sono un sospetto da mostrare a una
# persona. La soglia è alta apposta — due formati o due gusti si somigliano, e
# unirli in automatico sarebbe un danno silenzioso.
SIMILAR_SIGLA = 0.82

# Un carattere che lo stampo e l'occhio confondono: 0/O, 1/l/I, 2/Z, 5/S, 8/B.
_CONFUSABLES = str.maketrans({"0": "o", "1": "l", "2": "z", "5": "s", "8": "b"})


def canonical_sigla(sigla: str) -> str:
    """La sigla ridotta a ciò che l'occhio confronta: niente punteggiatura, spazi singoli.

    Non è la chiave dell'alias — quella resta il testo trimmato e in minuscolo, e due
    sigle con la stessa forma canonica restano due alias — è l'indice con cui si
    cercano i sospetti di doppione.
    """
    plain = "".join(char if char.isalnum() or char.isspace() else " " for char in sigla.lower())
    return " ".join(plain.split()).translate(_CONFUSABLES)


def sigla_similarity(left: str, right: str) -> float:
    """Quanto due sigle si somigliano, da 0 a 1, sulla forma canonica."""
    return SequenceMatcher(None, canonical_sigla(left), canonical_sigla(right)).ratio()


def looks_like_the_same(left: str, right: str) -> bool:
    """Se una sigla è un sospetto doppione dell'altra: simile, e non banale."""
    if min(len(canonical_sigla(left)), len(canonical_sigla(right))) < 3:
        return False
    return sigla_similarity(left, right) >= SIMILAR_SIGLA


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


def card_amount(total: Decimal, meal_vouchers: Decimal | None) -> Decimal:
    """Quanto ha pagato la carta: il totale meno i buoni pasto.

    Il buono pasto è denaro che non passa dalla banca, quindi il movimento che lo
    scontrino cerca è il resto. Quando i buoni coprono tutto il resto è zero e non
    c'è niente da cercare: un movimento da zero euro non esiste.
    """
    if meal_vouchers is None:
        return total
    return total - meal_vouchers


def voucher_problem(
    total: Decimal, meal_vouchers: Decimal | None, count: int | None
) -> str | None:
    """Perché i buoni pasto dichiarati non stanno in piedi, o None quando stanno.

    Un buono pasto non è uno sconto: il totale pagato resta quello del foglio e
    `saved` resta la somma degli sconti stampati. Quello che i buoni cambiano è
    chi ha pagato — la carta per il resto — e questo controllo sta all'ingresso
    perché un importo più grande del conto renderebbe negativo il resto.
    """
    if meal_vouchers is None:
        if count is not None:
            return "il numero dei buoni pasto senza il loro importo non si legge"
        return None
    if meal_vouchers < 0:
        return f"i buoni pasto si scrivono positivi: {money(meal_vouchers)} euro"
    if meal_vouchers > total:
        return (
            f"i buoni pasto ({money(meal_vouchers)} euro) superano il totale dello scontrino "
            f"({money(total)} euro)"
        )
    if count is not None and count <= 0:
        return f"un numero di buoni pasto di {count} non paga {money(meal_vouchers)} euro"
    return None
