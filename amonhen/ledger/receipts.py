"""The shop receipts (desiderata 5.19): the lines, the products behind their sigle, the payment.

A receipt is kept as the paper printed it — the description of every line verbatim,
the money in euro — because the point of keeping it is to read it again. What the
ledger adds on top is the alias table: a sigla becomes a product once, and every
later receipt of the same shop reads the same way without asking anyone.

The movement that paid a receipt is chosen only when the amount and the day leave
exactly one candidate. Two candidates are a choice, and a choice is a person's:
the receipt is written with no movement and the answer carries the candidates.
"""
from __future__ import annotations

import datetime as dt
import sqlite3
from dataclasses import dataclass
from decimal import Decimal

from amonhen.core.receipts import (
    MATCH_AFTER_DAYS,
    MATCH_BEFORE_DAYS,
    card_amount,
    receipt_day,
)
from amonhen.db import deferred_commits
from amonhen.ledger.definitions import RECEIPT_DAY_SQL
from amonhen.models import ReceiptDraft, format_decimal


class DuplicateReceipt(Exception):
    """The ledger already holds this receipt: the caller answers 409, it does not write."""

    def __init__(self, receipt_id: int, paperless_document_id: int | None) -> None:
        super().__init__(f"lo scontrino è già importato (id {receipt_id})")
        self.receipt_id = receipt_id
        self.paperless_document_id = paperless_document_id


@dataclass(frozen=True)
class RecordedReceipt:
    """What writing a receipt found: the movement that paid it, or the candidates."""

    id: int
    match: str
    """`linked` (one movement, written), `ambiguous` (several, none written),
    `none` (nothing with that amount in the window), `undated` (no date to look
    around) or `vouchers` (paid in meal vouchers only: no movement to look for)."""

    transaction: sqlite3.Row | None = None
    candidates: tuple[sqlite3.Row, ...] = ()


class ReceiptsMixin:
    """One part of `Ledger`: the receipts of the shops and the sigle they print."""

    conn: sqlite3.Connection

    # -- the sigle ---------------------------------------------------------

    def product_aliases(self) -> list[sqlite3.Row]:
        """Every sigla the ledger already reads, with the product and its category."""
        return self.conn.execute(
            """SELECT a.raw_description, a.product_id, p.name AS product,
                      c.name AS category, a.created_at
               FROM product_alias a
               JOIN product p ON p.id = a.product_id
               LEFT JOIN accounts c ON c.id = p.category_id
               ORDER BY a.key"""
        ).fetchall()

    def product_name(self, product_id: int) -> sqlite3.Row | None:
        """What a product is called and which category its lines belong to."""
        return self.conn.execute(
            """SELECT p.id, p.name, c.name AS category
               FROM product p LEFT JOIN accounts c ON c.id = p.category_id
               WHERE p.id = ?""",
            (product_id,),
        ).fetchone()

    def product_purchases(
        self, *, product_id: int | None, start: str, end: str
    ) -> list[sqlite3.Row]:
        """The lines one product was bought on, newest first, with the paper's own sigla.

        `product_id=None` is «Senza prodotto»: the lines no alias explains yet. The
        discount is summed from the rows printed under the line, as one number, so a
        join cannot multiply the line and the net is the money actually paid.
        """
        return self.conn.execute(
            f"""SELECT i.id, i.raw_description, i.quantity, i.unit_price, i.line_total,
                      COALESCE((SELECT SUM(d.amount) FROM receipt_discount d
                                WHERE d.item_id = i.id), '0.00') AS discount,
                      r.id AS receipt_id, r.store_name, r.purchased_at,
                      COALESCE(py.name, r.store_name) AS payee_name
               FROM receipt_item i
               JOIN receipt r ON r.id = i.receipt_id
               LEFT JOIN payee py ON py.id = r.payee_id
               WHERE i.product_id IS ?
                 AND {RECEIPT_DAY_SQL} >= ? AND {RECEIPT_DAY_SQL} <= ?
               ORDER BY r.purchased_at DESC, r.id DESC, i.line_no""",
            (product_id, start, end),
        ).fetchall()

    def merge_products(self, source_id: int, target_id: int) -> dict:
        """Due prodotti in uno: le sigle e le righe passano al prodotto che resta.

        Unire è l'unica correzione che ripulisce anche lo storico: `receipt_item`
        porta `product_id` dalla data dell'import, e sistemare il solo alias
        lascerebbe le righe dov'erano — sul prodotto sbagliato o su «Senza prodotto».
        """
        if source_id == target_id:
            raise ValueError("un prodotto non si unisce a se stesso")
        for product_id in (source_id, target_id):
            if self.product_name(product_id) is None:
                raise KeyError(f"prodotto {product_id} inesistente")
        with self.conn:
            aliases = self.conn.execute(
                "UPDATE product_alias SET product_id = ? WHERE product_id = ?",
                (target_id, source_id),
            ).rowcount
            lines = self.conn.execute(
                "UPDATE receipt_item SET product_id = ? WHERE product_id = ?",
                (target_id, source_id),
            ).rowcount
            self.conn.execute("DELETE FROM product WHERE id = ?", (source_id,))
        return {"aliases": aliases, "lines": lines}

    def rename_product(self, product_id: int, name: str) -> None:
        """Un prodotto si chiama diversamente; la sigla stampata resta quella del foglio.

        Rinomina è il gesto che serve quando un nome è stato letto male: unire due
        prodotti direbbe che la stessa cosa era entrata due volte, e sposterebbe
        righe che non c'era bisogno di spostare. Il nome è un'etichetta, e le
        etichette si correggono.
        """
        if self.product_name(product_id) is None:
            raise KeyError(f"prodotto {product_id} inesistente")
        clean = " ".join(name.split())
        if not clean:
            raise ValueError("un prodotto senza nome non si cerca e non si legge")
        other = self.conn.execute(
            "SELECT id FROM product WHERE lower(name) = lower(?) AND id != ?",
            (clean, product_id),
        ).fetchone()
        if other is not None:
            raise ValueError(
                f"esiste già un prodotto «{clean}»: due nomi uguali sono un'unione, non una rinomina"
            )
        with self.conn:
            self.conn.execute("UPDATE product SET name = ? WHERE id = ?", (clean, product_id))

    def delete_receipt(self, receipt_id: int) -> dict:
        """Uno scontrino esce dal ledger; la foto e il movimento restano dove sono.

        Serve per gli scontrini che nell'analisi per prodotto non diranno mai niente —
        un mobile, un trapano: righe che nessun alias spiegherà, contate sotto «Senza
        prodotto» come lavoro che manca. Cancellare lo scontrino toglie le sue righe e
        gli sconti stampati sotto (per cascata) e lascia il movimento al suo posto: il
        denaro è uscito lo stesso, e il documento resta in Paperless. Senza la riga,
        la chiave del doppione (negozio, momento, subtotale) è libera: lo stesso
        scontrino si può reimportare se la lettura era sbagliata.
        """
        row = self.conn.execute(
            """SELECT id, store_name, purchased_at, subtotal, transaction_id,
                      paperless_document_id
               FROM receipt WHERE id = ?""",
            (receipt_id,),
        ).fetchone()
        if row is None:
            raise KeyError(f"nessuno scontrino {receipt_id}")
        lines = self.conn.execute(
            "SELECT COUNT(*) FROM receipt_item WHERE receipt_id = ?", (receipt_id,)
        ).fetchone()[0]
        discounts = self.conn.execute(
            """SELECT COUNT(*) FROM receipt_discount d
               JOIN receipt_item i ON i.id = d.item_id
               WHERE i.receipt_id = ?""",
            (receipt_id,),
        ).fetchone()[0]
        with self.conn:
            self.conn.execute("DELETE FROM receipt WHERE id = ?", (receipt_id,))
        return {
            "id": receipt_id,
            "store": row["store_name"],
            "datetime": row["purchased_at"],
            "subtotal": row["subtotal"],
            "lines": lines,
            "discounts": discounts,
            "movement_id": row["transaction_id"],
            "paperless_document_id": row["paperless_document_id"],
        }

    def attach_sigla(self, *, product_id: int, raw_description: str, created_at: str) -> int:
        """Una sigla diventa questo prodotto, e le righe già importate la seguono.

        Il difetto che questo chiude: l'alias si scrive all'import, quindi un alias
        creato dopo non riscriveva niente e lo storico restava dov'era. Qui le righe
        con quella sigla vengono ripuntate nello stesso colpo.
        """
        if self.product_name(product_id) is None:
            raise KeyError(f"prodotto {product_id} inesistente")
        raw = raw_description.strip()
        if not raw:
            raise ValueError("una sigla vuota non è una sigla")
        key = _alias_key(raw)
        with self.conn:
            self.conn.execute(
                """INSERT INTO product_alias (key, raw_description, product_id, created_at)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT (key) DO UPDATE SET raw_description = excluded.raw_description,
                                                   product_id = excluded.product_id""",
                (key, raw, product_id, created_at),
            )
            return self.conn.execute(
                "UPDATE receipt_item SET product_id = ? WHERE lower(trim(raw_description)) = ?",
                (product_id, key),
            ).rowcount

    def product_alias(self, raw_description: str) -> sqlite3.Row | None:
        """The product one printed description reads as, if the ledger already knows it."""
        return self.conn.execute(
            """SELECT a.raw_description, p.name AS product, c.name AS category
               FROM product_alias a
               JOIN product p ON p.id = a.product_id
               LEFT JOIN accounts c ON c.id = p.category_id
               WHERE a.key = ?""",
            (_alias_key(raw_description),),
        ).fetchone()

    def set_product_alias(
        self, raw_description: str, *, product: str, category_id: int, created_at: str,
    ) -> None:
        """Map one printed description to one product, replacing what that sigla read before.

        The product is created on first sight and shared afterwards: two sigle of the
        same thing ("LATTE PS 1L" and "LATTE PS 1L GR") are two aliases of one product,
        which is the whole point of normalizing them.
        """
        raw = raw_description.strip()
        name = product.strip()
        if not raw or not name:
            raise ValueError("un alias vuole la sigla stampata e il prodotto")
        with self.conn:
            product_id = self._product_id(name, category_id)
            self.conn.execute(
                """INSERT INTO product_alias (key, raw_description, product_id, created_at)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT (key) DO UPDATE SET
                       raw_description = excluded.raw_description,
                       product_id = excluded.product_id""",
                (_alias_key(raw), raw, product_id, created_at),
            )

    # -- the receipts ------------------------------------------------------

    def receipt_duplicate(
        self, *, store_name: str, purchased_at: str | None, subtotal,
    ) -> sqlite3.Row | None:
        """The receipt already here with the same shop, moment and subtotal.

        The shop is compared without case or surrounding blanks, and the moment
        includes the hour: one shop issues two receipts of the same amount on two
        days, and another shop does on the same day. A receipt whose moment could
        not be read compares only with the other undated ones.
        """
        return self.conn.execute(
            """SELECT id, paperless_document_id FROM receipt
               WHERE lower(trim(store_name)) = lower(trim(?))
                 AND purchased_at IS ?
                 AND subtotal = ?
               ORDER BY id LIMIT 1""",
            (store_name, purchased_at, format_decimal(subtotal)),
        ).fetchone()

    def receipt_payment_candidates(self, *, day: dt.date, total) -> list[sqlite3.Row]:
        """The movements that may have paid a receipt of this amount on this day.

        Only money that left an account counts, a leg of a transfer is not a
        purchase, and a movement already claimed by another receipt is spoken for.
        """
        rows = self.conn.execute(
            """SELECT t.id, t.date, t.amount, t.description, a.name AS account
               FROM transactions t JOIN accounts a ON a.id = t.account_id
               WHERE CAST(t.amount AS REAL) < 0
                 AND t.date BETWEEN ? AND ?
                 AND t.id NOT IN (SELECT leg_a FROM transfer_links)
                 AND t.id NOT IN (SELECT leg_b FROM transfer_links)
                 AND t.id NOT IN (SELECT transaction_id FROM receipt
                                  WHERE transaction_id IS NOT NULL)
               ORDER BY t.date, t.id""",
            (
                (day - dt.timedelta(days=MATCH_BEFORE_DAYS)).isoformat(),
                (day + dt.timedelta(days=MATCH_AFTER_DAYS)).isoformat(),
            ),
        ).fetchall()
        wanted = abs(_cents(total) or 0)
        return [row for row in rows if abs(_cents(row["amount"]) or 0) == wanted]

    def record_receipt(
        self, draft: ReceiptDraft, *, paperless_document_id: int | None, created_at: str,
    ) -> RecordedReceipt:
        """Write a receipt whole, then look for the movement that paid it.

        The write comes first and the choice second: a receipt with no movement is
        still a receipt, and a person may link one later. A duplicate writes nothing
        and raises `DuplicateReceipt` with the id of the receipt already here.
        """
        duplicate = self.receipt_duplicate(
            store_name=draft.store.name, purchased_at=draft.purchased_at,
            subtotal=draft.subtotal,
        )
        if duplicate is not None:
            raise DuplicateReceipt(int(duplicate["id"]), duplicate["paperless_document_id"])

        with deferred_commits(self.conn):
            receipt_id = self._insert_receipt(
                draft, paperless_document_id=paperless_document_id, created_at=created_at
            )
            day = receipt_day(draft.purchased_at)
            paid = card_amount(
                abs(draft.total if draft.total is not None else draft.subtotal),
                draft.meal_vouchers,
            )
            if paid == 0:
                # Pagato tutto con i buoni: la banca non ha visto niente, e un
                # movimento da zero euro non esiste.
                return RecordedReceipt(id=receipt_id, match="vouchers")
            if day is None:
                return RecordedReceipt(id=receipt_id, match="undated")
            candidates = self.receipt_payment_candidates(day=day, total=paid)
            if len(candidates) != 1:
                return RecordedReceipt(
                    id=receipt_id,
                    match="ambiguous" if candidates else "none",
                    candidates=tuple(candidates),
                )
            movement = candidates[0]
            with self.conn:
                self.conn.execute(
                    "UPDATE receipt SET transaction_id = ? WHERE id = ?",
                    (movement["id"], receipt_id),
                )
            return RecordedReceipt(id=receipt_id, match="linked", transaction=movement)

    def link_receipts(self) -> int:
        """Look again for the movement of every receipt that still has none.

        A receipt is often written before the card movement reaches the ledger:
        the import looked once, and the sync brings the movement a day or two
        later. This pass runs after every write of movements and links only what
        is still one candidate. A movement that is the single candidate of two
        receipts links neither: which of the two it paid is a person's call, and
        the window alone cannot tell.
        """
        open_rows = self.conn.execute(
            """SELECT id, purchased_at, subtotal, total, meal_vouchers FROM receipt
               WHERE transaction_id IS NULL AND purchased_at IS NOT NULL
               ORDER BY id"""
        ).fetchall()
        chosen: dict[int, sqlite3.Row] = {}
        claims: dict[int, list[int]] = {}
        for row in open_rows:
            day = receipt_day(row["purchased_at"])
            if day is None:
                continue
            paid = row["total"] if row["total"] is not None else row["subtotal"]
            vouchers = Decimal(row["meal_vouchers"]) if row["meal_vouchers"] else None
            paid = card_amount(abs(Decimal(paid)), vouchers)
            if paid == 0:
                # Pagato tutto in buoni pasto: non c'è nessun movimento da cercare.
                continue
            candidates = self.receipt_payment_candidates(day=day, total=paid)
            if len(candidates) != 1:
                continue
            chosen[int(row["id"])] = candidates[0]
            claims.setdefault(int(candidates[0]["id"]), []).append(int(row["id"]))
        if not chosen:
            return 0
        linked = 0
        with self.conn:
            for receipt_id, movement in chosen.items():
                if len(claims[int(movement["id"])]) != 1:
                    continue
                self.conn.execute(
                    "UPDATE receipt SET transaction_id = ?"
                    " WHERE id = ? AND transaction_id IS NULL",
                    (movement["id"], receipt_id),
                )
                linked += 1
        return linked

    def receipts_page(
        self, *, query: str = "", offset: int = 0, limit: int = 20,
    ) -> tuple[list[sqlite3.Row], int]:
        """A page of receipts, the newest first, and how many match.

        The search looks at the shop's name: a receipt has no title of its own, and
        the shop is what a person types when they look for one.
        """
        text = query.strip()
        where = (
            "WHERE lower(r.store_name) LIKE lower(?)"
            " OR lower(COALESCE(py.name, r.store_name)) LIKE lower(?)"
            if text else ""
        )
        params: tuple = (f"%{text}%", f"%{text}%") if text else ()
        total = self.conn.execute(
            f"""SELECT count(*) FROM receipt r LEFT JOIN payee py ON py.id = r.payee_id {where}""",
            params,
        ).fetchone()[0]
        rows = self.conn.execute(
            f"""SELECT r.id, r.store_name, r.purchased_at, r.subtotal, r.total,
                       r.meal_vouchers, r.paperless_document_id, r.transaction_id,
                       COALESCE(py.name, r.store_name) AS issuer_name,
                       t.date AS movement_date, t.amount AS movement_amount,
                       t.description AS movement_description
                FROM receipt r LEFT JOIN transactions t ON t.id = r.transaction_id
                LEFT JOIN payee py ON py.id = r.payee_id
                {where}
                ORDER BY r.purchased_at DESC, r.id DESC
                LIMIT ? OFFSET ?""",
            (*params, limit, offset),
        ).fetchall()
        return rows, int(total)

    def receipt_lines(self, *, start: str, end: str) -> tuple[list[sqlite3.Row], dict[int, list]]:
        """The lines of every receipt bought between two days, and the discounts under them.

        The lines come in printed order with the product each one reads as and the
        shop it came from; the discounts come apart and are keyed by line, because a
        join would multiply the lines and the sums would be of the wrong rows.
        """
        lines = self.conn.execute(
            f"""SELECT i.id, i.receipt_id, i.quantity, i.line_total, i.not_for_sale,
                      p.id AS product_id, p.name AS product, c.name AS category,
                      r.purchased_at, r.store_name,
                      r.payee_id, py.name AS payee, py.kind AS payee_kind
               FROM receipt_item i
               JOIN receipt r ON r.id = i.receipt_id
               LEFT JOIN payee py ON py.id = r.payee_id
               LEFT JOIN product p ON p.id = i.product_id
               LEFT JOIN accounts c ON c.id = p.category_id
               WHERE {RECEIPT_DAY_SQL} >= ? AND {RECEIPT_DAY_SQL} <= ?
               ORDER BY r.purchased_at, r.id, i.line_no""",
            (start, end),
        ).fetchall()
        discounts = self.conn.execute(
            f"""SELECT d.item_id, d.amount
               FROM receipt_discount d
               JOIN receipt_item i ON i.id = d.item_id
               JOIN receipt r ON r.id = i.receipt_id
               WHERE {RECEIPT_DAY_SQL} >= ? AND {RECEIPT_DAY_SQL} <= ?
               ORDER BY d.item_id, d.id""",
            (start, end),
        ).fetchall()
        grouped: dict[int, list] = {}
        for row in discounts:
            grouped.setdefault(row["item_id"], []).append(row)
        return lines, grouped

    def receipt(self, receipt_id: int) -> sqlite3.Row | None:
        return self.conn.execute(
            """SELECT r.id, r.store_name, r.store_address, r.store_vat, r.purchased_at,
                      r.subtotal, r.total, r.transaction_id, r.paperless_document_id,
                      r.meal_vouchers, r.meal_voucher_count,
                      r.created_at, r.payee_id, py.name AS payee_name, py.kind AS payee_kind,
                      t.date AS movement_date, t.amount AS movement_amount,
                      t.description AS movement_description, a.name AS movement_account
               FROM receipt r
               LEFT JOIN payee py ON py.id = r.payee_id
               LEFT JOIN transactions t ON t.id = r.transaction_id
               LEFT JOIN accounts a ON a.id = t.account_id
               WHERE r.id = ?""",
            (receipt_id,),
        ).fetchone()

    def receipt_items(self, receipt_id: int) -> list[sqlite3.Row]:
        """The lines in the order the paper printed them, with the product each one reads as."""
        return self.conn.execute(
            """SELECT i.id, i.line_no, i.raw_description, i.quantity, i.unit_price,
                      i.line_total, i.vat_code, i.not_for_sale,
                      p.name AS product, c.name AS category
               FROM receipt_item i
               LEFT JOIN product p ON p.id = i.product_id
               LEFT JOIN accounts c ON c.id = p.category_id
               WHERE i.receipt_id = ?
               ORDER BY i.line_no""",
            (receipt_id,),
        ).fetchall()

    def receipt_discounts(self, receipt_id: int) -> dict[int, list[sqlite3.Row]]:
        """The discounts of one receipt, grouped by the line they hang on."""
        rows = self.conn.execute(
            """SELECT d.item_id, d.amount, d.percent, d.kind
               FROM receipt_discount d JOIN receipt_item i ON i.id = d.item_id
               WHERE i.receipt_id = ?
               ORDER BY d.item_id, d.id""",
            (receipt_id,),
        ).fetchall()
        grouped: dict[int, list[sqlite3.Row]] = {}
        for row in rows:
            grouped.setdefault(row["item_id"], []).append(row)
        return grouped

    # -- private helpers ---------------------------------------------------

    def _product_of_line(self, raw_description: str) -> int | None:
        """The product a printed line reads as, when an alias says: what the line keeps.

        The alias is read at import time, so a line imported before its sigla was
        known stays without a product until the table learns it. That is the truth:
        the receipt says what the paper said, and the product is what a person said.
        """
        found = self.conn.execute(
            "SELECT product_id FROM product_alias WHERE key = ?", (_alias_key(raw_description),)
        ).fetchone()
        return int(found["product_id"]) if found is not None else None

    def _product_id(self, name: str, category_id: int) -> int:
        """The product's id, created on first sight; the first spelling of a name is kept.

        `prodotto` and `Prodotto` are one product: a capital letter at the start of a
        sigla would otherwise split the totals of the shop in two.
        """
        found = self.conn.execute(
            "SELECT id FROM product WHERE lower(name) = lower(?)", (name,)
        ).fetchone()
        if found is not None:
            self.conn.execute(
                "UPDATE product SET category_id = ? WHERE id = ?", (category_id, found["id"])
            )
            return int(found["id"])
        created = self.conn.execute(
            "INSERT INTO product (name, category_id) VALUES (?, ?)", (name, category_id)
        )
        return int(created.lastrowid)

    def _insert_receipt(
        self, draft: ReceiptDraft, *, paperless_document_id: int | None, created_at: str,
    ) -> int:
        created = self.conn.execute(
            """INSERT INTO receipt
                   (store_name, store_address, store_vat, purchased_at, subtotal, total,
                    meal_vouchers, meal_voucher_count, paperless_document_id, payee_id,
                    created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                draft.store.name.strip(),
                (draft.store.address or "").strip() or None,
                (draft.store.vat_number or "").strip() or None,
                draft.purchased_at,
                format_decimal(draft.subtotal),
                format_decimal(draft.total) if draft.total is not None else None,
                format_decimal(draft.meal_vouchers) if draft.meal_vouchers else None,
                draft.meal_voucher_count,
                paperless_document_id,
                self.payee_for_store(draft.store.name, created_at=created_at),
                created_at,
            ),
        )
        receipt_id = int(created.lastrowid)
        for line_no, item in enumerate(draft.items, start=1):
            inserted = self.conn.execute(
                """INSERT INTO receipt_item
                       (receipt_id, line_no, raw_description, product_id, quantity, unit_price,
                        line_total, vat_code, not_for_sale)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    receipt_id, line_no, item.raw_description,
                    self._product_of_line(item.raw_description),
                    format_decimal(item.quantity),
                    format_decimal(item.unit_price) if item.unit_price is not None else None,
                    format_decimal(item.line_total), item.vat_code, int(item.not_for_sale),
                ),
            )
            item_id = int(inserted.lastrowid)
            for discount in item.discounts:
                self.conn.execute(
                    """INSERT INTO receipt_discount (item_id, amount, percent, kind)
                       VALUES (?, ?, ?, ?)""",
                    (
                        item_id, format_decimal(discount.amount),
                        format_decimal(discount.percent) if discount.percent is not None else None,
                        discount.kind,
                    ),
                )
        return receipt_id


def _alias_key(raw_description: str) -> str:
    """How a printed description is compared: no case, no leading or trailing blanks."""
    return raw_description.strip().lower()


def _cents(value) -> int | None:
    """An amount as whole cents, from the text the ledger stores."""
    if value is None or value == "":
        return None
    try:
        return int(round(float(str(value).replace(",", ".")) * 100))
    except ValueError:
        return None
