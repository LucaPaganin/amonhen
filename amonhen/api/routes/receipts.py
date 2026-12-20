"""The shop receipts (desiderata 5.19): the sigle, the lines, the movement that paid them.

Two writes and two reads. A sigla maps to a product once, and the alias table is
what an import reads before proposing anything. A receipt is validated here,
against its own subtotal, before a single row is written: the figures arrive from
a photo, and the arithmetic is the only thing that says whether the photo was read
right. The movement that paid it is written only when the amount and the day leave
exactly one candidate; two candidates come back in the answer and stay a person's
choice.
"""
from __future__ import annotations

import logging
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Query

from amonhen.api.context import AppContext
from amonhen.api.schemas import (
    ProductAliasRequest,
    ProductMergeRequest,
    ProductRenameRequest,
    ProductSiglaRequest,
    ReceiptRequest,
)
from amonhen.core.receipts import (
    MATCH_AFTER_DAYS,
    MATCH_BEFORE_DAYS,
    card_amount,
    euro,
    money,
    receipt_day,
    validation_problem,
    voucher_problem,
)
from amonhen.ledger import Ledger
from amonhen.ledger.receipts import DuplicateReceipt, RecordedReceipt
from amonhen.services import receipt_items as items_service
from amonhen.services import shop_compare as shops_service
from amonhen.models import (
    ReceiptDiscount,
    ReceiptDraft,
    ReceiptItem,
    ReceiptStore,
    format_decimal,
)


log = logging.getLogger("amonhen.api")


def _product_payload(ledger: Ledger, product_id: int | None) -> dict:
    """A product as the screen names it, or nothing when there is no such product."""
    if product_id is None:
        return {"id": None, "name": None, "category": None}
    row = ledger.product_name(product_id)
    return {
        "id": product_id,
        "name": row["name"] if row else None,
        "category": row["category"] if row else None,
    }


def build(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    ledger_scope = ctx.ledger_scope

    @router.get("/api/product-aliases")
    def product_aliases() -> dict:
        """Every sigla the ledger already reads, with the product and its category."""
        with ledger_scope() as ledger:
            return {
                "aliases": [
                    {
                        "raw_description": row["raw_description"],
                        # L'id del prodotto: è la chiave con cui si apre la sua scheda.
                        "product_id": row["product_id"],
                        "product": row["product"],
                        "category": row["category"],
                        "created_at": row["created_at"],
                    }
                    for row in ledger.product_aliases()
                ]
            }

    @router.post("/api/product-aliases", status_code=201)
    def write_product_alias(body: ProductAliasRequest) -> dict:
        """Map a printed description to a product of an existing category.

        The category must exist: a typo would otherwise create a category nobody
        asked for, and the spending would land under it.
        """
        with ledger_scope() as ledger:
            category = ledger.find_account(name=body.category.strip())
            if category is None or category["type"] != "category":
                raise HTTPException(
                    status_code=422,
                    detail=f"nessuna categoria {body.category.strip()!r}",
                )
            ledger.set_product_alias(
                body.raw_description,
                product=body.product,
                category_id=category["id"],
                created_at=ctx.clock.now().isoformat(timespec="seconds"),
            )
            row = ledger.product_alias(body.raw_description)
        return {
            "raw_description": row["raw_description"],
            "product": row["product"],
            "category": row["category"],
        }

    @router.post("/api/receipts", status_code=201)
    def create_receipt(body: ReceiptRequest) -> dict:
        """Validate the receipt, then write it with its lines and its paper.

        The validation runs before the write, so a receipt that does not add up
        leaves nothing behind: not a row, not a line, not a Paperless id.
        """
        draft = _draft(body)
        problem = validation_problem(draft.subtotal, draft.items)
        if problem is None:
            paid = draft.total if draft.total is not None else draft.subtotal
            problem = voucher_problem(paid, draft.meal_vouchers, draft.meal_voucher_count)
        if problem is not None:
            raise HTTPException(status_code=422, detail=problem)
        created_at = ctx.clock.now().isoformat(timespec="seconds")
        with ledger_scope() as ledger:
            try:
                recorded = ledger.record_receipt(
                    draft,
                    paperless_document_id=body.paperless_document_id,
                    created_at=created_at,
                )
            except DuplicateReceipt as duplicate:
                paperless = duplicate.paperless_document_id
                where = f", documento Paperless {paperless}" if paperless else ""
                raise HTTPException(
                    status_code=409,
                    detail=f"lo scontrino è già importato (id {duplicate.receipt_id}{where})",
                ) from duplicate
            return _payload(ledger, recorded.id)

    @router.get("/api/receipt-items")
    def receipt_items(
        months: int = Query(12, ge=0, le=120),
        q: str = "",
        category: str = "",
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ) -> dict:
        """Cosa dicono gli scontrini, prodotto per prodotto: spesa, pezzi, prezzo unitario.

        La serie mese per mese e la variazione rispetto al periodo precedente stanno
        nella riga: un prodotto che rincara si vede senza aprire niente.
        """
        with ledger_scope() as ledger:
            return items_service.overview(
                ledger, ctx.clock.today(), months=months, query=q, category=category,
                limit=limit, offset=offset,
            )

    @router.get("/api/receipt-stores")
    def receipt_stores(
        months: int = Query(12, ge=0, le=120),
        q: str = "",
        category: str = "",
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ) -> dict:
        """Dove conviene comprare: i negozi del periodo e i prodotti comprati in più d'uno.

        I soldi spesi in un negozio sono quelli dei suoi scontrini; il confronto fra due
        negozi si fa solo su un prodotto comprato in entrambi, al prezzo al pezzo.
        """
        with ledger_scope() as ledger:
            return shops_service.compare(
                ledger, ctx.clock.today(), months=months, query=q, category=category,
                limit=limit, offset=offset,
            )

    @router.get("/api/receipt-products")
    def receipt_product(
        product_id: int | None = None,
        months: int = Query(12, ge=0, le=120),
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ) -> dict:
        """Un prodotto solo: i numeri della riga, i mesi, e gli scontrini in cui è stato comprato.

        `product_id` assente è «Senza prodotto»: le righe che nessun alias spiega
        ancora. La scheda legge la stessa finestra della lista, e la dichiara.
        """
        with ledger_scope() as ledger:
            try:
                return items_service.product_card(
                    ledger, product_id=product_id, today=ctx.clock.today(),
                    months=months, limit=limit, offset=offset,
                )
            except KeyError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/api/receipt-products/merge")
    def merge_products(body: ProductMergeRequest) -> dict:
        """Due prodotti in uno, righe già importate comprese.

        È la correzione che serve quando la stessa cosa è entrata con due sigle:
        senza ripuntare le righe, unire gli alias lascerebbe lo storico diviso.
        """
        with ledger_scope() as ledger:
            try:
                moved = ledger.merge_products(body.source, body.target)
            except KeyError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            return {"ok": True, **moved, "product": _product_payload(ledger, body.target)}

    @router.post("/api/receipt-products/{product_id}/sigle")
    def attach_sigla(product_id: int, body: ProductSiglaRequest) -> dict:
        """Una sigla stampata diventa questo prodotto, e le sue righe la seguono."""
        with ledger_scope() as ledger:
            try:
                lines = ledger.attach_sigla(
                    product_id=product_id,
                    raw_description=body.sigla,
                    created_at=ctx.clock.now().isoformat(timespec="seconds"),
                )
            except KeyError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            return {"ok": True, "lines": lines, "product": _product_payload(ledger, product_id)}

    @router.patch("/api/receipt-products/{product_id}")
    def rename_product(product_id: int, body: ProductRenameRequest) -> dict:
        """Il nome di un prodotto si corregge; le sigle stampate e le righe restano dov'erano."""
        with ledger_scope() as ledger:
            try:
                ledger.rename_product(product_id, body.name)
            except KeyError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            return {"ok": True, "product": _product_payload(ledger, product_id)}

    @router.delete("/api/receipts/{receipt_id}")
    def delete_receipt(receipt_id: int) -> dict:
        """Uno scontrino esce dal ledger: righe e sconti via, foto e movimento restano.

        È il gesto per gli scontrini che nell'analisi per prodotto non diranno mai
        niente — un mobile, un trapano: righe che nessun alias spiegherà, contate
        sotto «Senza prodotto» come lavoro che manca.
        """
        with ledger_scope() as ledger:
            try:
                removed = ledger.delete_receipt(receipt_id)
            except KeyError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            log.info(
                "scontrino %s cancellato: %s righe, %s sconti, movimento %s intatto",
                removed["id"], removed["lines"], removed["discounts"], removed["movement_id"],
            )
            return {"ok": True, "deleted": removed}

    @router.get("/api/receipts/{receipt_id}")
    def read_receipt(receipt_id: int) -> dict:
        """One receipt with its lines, its discounts and the movement that paid it."""
        with ledger_scope() as ledger:
            return _payload(ledger, receipt_id)

    return router


def _payload(ledger: Ledger, receipt_id: int) -> dict:
    """A receipt as the import reads it back: the paper, the lines, and who paid."""
    row = ledger.receipt(receipt_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"nessuno scontrino {receipt_id}")
    discounts = ledger.receipt_discounts(receipt_id)
    items = ledger.receipt_items(receipt_id)
    saved = sum(
        (Decimal(discount["amount"]) for lines in discounts.values() for discount in lines),
        Decimal("0.00"),
    )
    return {
        "id": row["id"],
        "store": {
            "name": row["store_name"],
            "address": row["store_address"],
            "vat_number": row["store_vat"],
        },
        # L'esercente dietro l'insegna: il nome che si legge in *Documenti* e *Negozi*
        # è questo, e rinominarlo non riscrive il testo stampato qui sopra.
        "payee": {
            "id": row["payee_id"],
            "name": row["payee_name"],
            "kind": row["payee_kind"],
        },
        "datetime": row["purchased_at"],
        "subtotal": row["subtotal"],
        "total": row["total"],
        # Il pagamento misto: i buoni pasto e il resto che la carta ha davvero pagato.
        "meal_vouchers": row["meal_vouchers"],
        "meal_voucher_count": row["meal_voucher_count"],
        "card_amount": format_decimal(_paid_by_card(row)),
        # What the discounts took off, positive: the saving a person reads.
        "saved": format_decimal(-saved),
        "paperless_document_id": row["paperless_document_id"],
        "created_at": row["created_at"],
        "items": [
            {
                "line": item["line_no"],
                "raw_description": item["raw_description"],
                "product": item["product"],
                "category": item["category"],
                "quantity": item["quantity"],
                "unit_price": item["unit_price"],
                "line_total": item["line_total"],
                "vat_code": item["vat_code"],
                "not_for_sale": bool(item["not_for_sale"]),
                "discounts": [
                    {"amount": d["amount"], "percent": d["percent"], "type": d["kind"]}
                    for d in discounts.get(item["id"], [])
                ],
            }
            for item in items
        ],
        "movement": (
            {
                "id": row["transaction_id"],
                "date": row["movement_date"],
                "amount": row["movement_amount"],
                "description": row["movement_description"],
                "account": row["movement_account"],
            }
            if row["transaction_id"] is not None
            else None
        ),
        "match": _match(ledger, row),
    }


def _match(ledger: Ledger, row) -> dict:
    """How the receipt stands with the movement that paid it, in words for a report.

    The candidates are read again rather than remembered: what matters to the
    person looking now is which movements the ledger would offer today.
    """
    window = f"da {MATCH_BEFORE_DAYS} giorni prima a {MATCH_AFTER_DAYS} giorni dopo"
    vouchers = _vouchers(row)
    paid = _paid_by_card(row)
    note = f" (al netto di {money(vouchers)} euro di buoni pasto)" if vouchers is not None else ""
    if row["transaction_id"] is not None:
        day = row["movement_date"] or ""
        return {
            "status": "linked",
            "text": f"collegato al movimento del {_italian_day(day)}{note}",
            "candidates": [],
        }
    if paid == 0:
        return {
            "status": "vouchers",
            "text": (
                f"pagato interamente con {money(vouchers or Decimal('0.00'))} euro di buoni pasto: "
                "nessun movimento da collegare"
            ),
            "candidates": [],
        }
    day = receipt_day(row["purchased_at"])
    if day is None:
        return {
            "status": "undated",
            "text": "la data dello scontrino non è stata letta: nessun movimento cercato",
            "candidates": [],
        }
    candidates = [
        {
            "id": candidate["id"],
            "date": candidate["date"],
            "amount": candidate["amount"],
            "description": candidate["description"],
            "account": candidate["account"],
        }
        for candidate in ledger.receipt_payment_candidates(day=day, total=paid)
    ]
    if len(candidates) > 1:
        return {
            "status": "ambiguous",
            "text": (
                f"{len(candidates)} movimenti da {money(paid)} euro{note} {window}: "
                "la scelta è di una persona"
            ),
            "candidates": candidates,
        }
    if candidates:
        return {
            "status": "candidate",
            "text": (
                f"un solo movimento da {money(paid)} euro{note} {window}, non collegato: "
                "arrivato dopo lo scontrino"
            ),
            "candidates": candidates,
        }
    return {
        "status": "none",
        "text": f"nessun movimento da {money(paid)} euro{note} {window}",
        "candidates": [],
    }


def _vouchers(row) -> Decimal | None:
    """La parte pagata in buoni pasto, o None quando lo scontrino non ne parla."""
    value = row["meal_vouchers"]
    return Decimal(value) if value else None


def _paid_by_card(row) -> Decimal:
    """Quanto ha pagato la carta: il totale meno i buoni pasto."""
    total = abs(Decimal(row["total"] or row["subtotal"]))
    return card_amount(total, _vouchers(row))


def _draft(body: ReceiptRequest) -> ReceiptDraft:
    """The request as the domain type, refusing what cannot be stored honestly."""
    name = body.store.name.strip()
    if not name:
        raise ValueError("lo scontrino vuole il negozio")
    if not body.items:
        raise ValueError("lo scontrino non ha righe")
    purchased_at = (body.datetime or "").strip() or None
    if purchased_at is not None and receipt_day(purchased_at) is None:
        raise ValueError(f"data dello scontrino illeggibile: {purchased_at!r}")

    items: list[ReceiptItem] = []
    for position, line in enumerate(body.items, start=1):
        description = line.raw_description.strip()
        label = f"riga {position}" + (f" ({description})" if description else "")
        if not description:
            raise ValueError(f"riga {position}: manca la descrizione stampata")
        quantity = euro(line.quantity, f"{label}: quantità")
        if quantity is None or quantity <= 0:
            raise ValueError(f"{label}: la quantità deve essere positiva")
        discounts: list[ReceiptDiscount] = []
        for discount in line.discounts:
            amount = euro(discount.amount, f"{label}: sconto")
            if amount is not None and amount > 0:
                raise ValueError(f"{label}: uno sconto si scrive negativo")
            discounts.append(
                ReceiptDiscount(
                    amount=amount,
                    percent=euro(discount.percent, f"{label}: percentuale"),
                    kind=discount.type,
                )
            )
        items.append(
            ReceiptItem(
                raw_description=description,
                line_total=euro(line.line_total, f"{label}: totale riga"),
                quantity=quantity,
                unit_price=euro(line.unit_price, f"{label}: prezzo unitario"),
                vat_code=(line.vat_code or "").strip() or None,
                not_for_sale=line.not_for_sale,
                discounts=tuple(discounts),
            )
        )

    subtotal = euro(body.subtotal, "subtotale")
    if subtotal is None:
        raise ValueError("lo scontrino vuole il subtotale")
    vouchers = euro(body.meal_vouchers, "buoni pasto")
    if vouchers is not None and vouchers == 0:
        # Zero buoni è nessun buono: non serve scriverlo.
        vouchers = None
    return ReceiptDraft(
        store=ReceiptStore(
            name=name,
            address=(body.store.address or "").strip() or None,
            vat_number=(body.store.vat_number or "").strip() or None,
        ),
        subtotal=subtotal,
        total=euro(body.total, "totale"),
        purchased_at=purchased_at,
        items=tuple(items),
        meal_vouchers=vouchers,
        meal_voucher_count=body.meal_voucher_count,
    )


def _italian_day(day: str) -> str:
    """A stored `YYYY-MM-DD` the way the app writes a date in a sentence."""
    parts = day[:10].split("-")
    if len(parts) != 3:
        return day
    year, month, number = parts
    return f"{number}/{month}/{year}"
