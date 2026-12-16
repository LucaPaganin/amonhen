"""The payees (desiderata 5.23): who the money of a receipt went to.

The shop is the case that is born on its own, from the sign printed at the top of
a receipt; the other kinds — a supplier, a person, an institution — are chosen by
hand. A rename changes the label and never the printed sign, which stays on the
receipt as the paper said it, and a merge moves receipts and signs to the payee
that stays.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from amonhen.api.context import AppContext
from amonhen.api.schemas import PayeeMergeRequest, PayeeUpdateRequest
from amonhen.services import payees as payees_service


def _row(ledger, payee_id: int) -> dict:
    """L'esercente come lo restituisce una scrittura: la riga, non la scheda intera."""
    row = ledger.payee(payee_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"esercente {payee_id} inesistente")
    return {
        "id": row["id"], "name": row["name"], "kind": row["kind"],
        "kind_label": payees_service.KIND_LABELS.get(row["kind"], row["kind"]),
    }


def build(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    ledger_scope = ctx.ledger_scope

    @router.get("/api/payees")
    def payees(
        kind: str = "", q: str = "",
        limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
    ) -> dict:
        """Gli esercenti, per nome, con tipo, scontrini e quanto hanno ricevuto."""
        with ledger_scope() as ledger:
            try:
                return payees_service.page(ledger, kind=kind, query=q, limit=limit, offset=offset)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.get("/api/payees/{payee_id}")
    def payee(
        payee_id: int,
        limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
    ) -> dict:
        """Un esercente solo: le insegne stampate e gli scontrini che lo compongono."""
        with ledger_scope() as ledger:
            try:
                return payees_service.card(ledger, payee_id, limit=limit, offset=offset)
            except KeyError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.patch("/api/payees/{payee_id}")
    def update_payee(payee_id: int, body: PayeeUpdateRequest) -> dict:
        """Rinomina un esercente o gli cambia tipologia: la prova stampata non si tocca."""
        with ledger_scope() as ledger:
            try:
                if body.name is not None:
                    ledger.rename_payee(payee_id, body.name)
                if body.kind is not None:
                    ledger.set_payee_kind(payee_id, body.kind)
            except KeyError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            return {"ok": True, "payee": _row(ledger, payee_id)}

    @router.post("/api/payees/merge")
    def merge_payees(body: PayeeMergeRequest) -> dict:
        """Due esercenti in uno: scontrini e insegne passano al bersaglio, la fonte sparisce."""
        with ledger_scope() as ledger:
            try:
                moved = ledger.merge_payees(body.source, body.target)
            except KeyError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            return {"ok": True, **moved, "payee": _row(ledger, body.target)}

    return router
