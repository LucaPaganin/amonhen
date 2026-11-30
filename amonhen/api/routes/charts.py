"""I grafici su misura (desiderata 5.21) e le viste che li ricordano."""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, HTTPException, Query

from amonhen.api.context import AppContext
from amonhen.api.payloads import _period, _scope
from amonhen.api.schemas import ChartViewRequest
from amonhen.services import charts


def _spec_date(spec: dict, key: str) -> dt.date:
    """An ISO date a saved view carries, refused with a message instead of a traceback."""
    try:
        return dt.date.fromisoformat(spec[key])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=422, detail=f"the view has no readable {key!r} date") from None


def build(ctx: AppContext) -> APIRouter:
    router = APIRouter()
    clock = ctx.clock
    ledger_scope = ctx.ledger_scope

    @router.get("/api/charts")
    def chart(
        metric: str = "spending",
        grouping: str = "total",
        granularity: str = "month",
        from_date: str | None = Query(default=None, alias="from"),
        to_date: str | None = Query(default=None, alias="to"),
        accounts: str | None = None,
        categories: str | None = None,
        tags: str | None = None,
    ) -> dict:
        """One series, read the way the screen asks.

        The period defaults to the last twelve months, like every other chart;
        the filters are comma-separated names, as the dashboard reads them.
        """
        start, end = _period(from_date, to_date, clock.today())
        scope = _scope(accounts, categories, tags)
        with ledger_scope() as ledger:
            try:
                return charts.build(
                    ledger,
                    metric=metric,
                    grouping=grouping,
                    granularity=granularity,
                    start=start,
                    end=end,
                    scope=scope,
                    today=clock.today(),
                )
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.get("/api/charts/views")
    def chart_views() -> list[dict]:
        with ledger_scope() as ledger:
            return [
                {
                    "id": row["id"],
                    "name": row["name"],
                    "spec": ledger.chart_view_spec(row),
                    "created_at": row["created_at"],
                }
                for row in ledger.chart_views()
            ]

    @router.post("/api/charts/views")
    def save_chart_view(body: ChartViewRequest) -> dict:
        """Save the lens under a name, and say whether it replaced one.

        The spec is read once before it is stored: a view that cannot be read
        back is a name that lies about what it shows.
        """
        try:
            charts.check_spec(body.spec)
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        _spec_date(body.spec, "from")
        _spec_date(body.spec, "to")
        with ledger_scope() as ledger:
            try:
                row, replaced = ledger.save_chart_view(body.name, body.spec)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            return {
                "view": {
                    "id": row["id"],
                    "name": row["name"],
                    "spec": ledger.chart_view_spec(row),
                    "created_at": row["created_at"],
                },
                "replaced": replaced,
            }

    @router.delete("/api/charts/views/{view_id}")
    def delete_chart_view(view_id: int) -> dict:
        with ledger_scope() as ledger:
            try:
                name = ledger.delete_chart_view(view_id)
            except KeyError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            return {"ok": True, "name": name}

    return router
