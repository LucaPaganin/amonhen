"""Documenti: fatture, bollette e scontrini in una lista sola (desiderata 5.16-bis, 5.19)."""
import datetime as dt
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from amonhen.api import create_app
from amonhen.db import connect
from amonhen.ledger import Ledger
from amonhen.models import Account, IncomingTransaction

MINIMAL_CONFIG = Path(__file__).resolve().parent / "fixtures" / "config" / "minimal.json"


class FakePaperless:
    """The documents Paperless holds, one per kind of paperwork."""

    def __init__(self) -> None:
        self.documents = [
            {"paperless_id": 42, "title": "Fattura Lenti - settembre 2026",
             "created": "2026-10-01", "kind": "Fattura", "correspondent": "Gabriele Lenti",
             "amount": "255.00"},
            {"paperless_id": 43, "title": "Bolletta Eni - agosto 2026",
             "created": "2026-09-15", "kind": "Bolletta", "correspondent": "Eni Plenitude",
             "amount": "68.20"},
            {"paperless_id": 44, "title": "Ricevuta Lenti - 02/11/2026",
             "created": "2026-11-02", "kind": "Ricevuta sanitaria",
             "correspondent": "Gabriele Lenti", "amount": "51.00"},
        ]

    def invoices(
        self, query: str = "", offset: int = 0, limit: int = 20, *,
        kinds: tuple[str, ...] | None = None,
    ) -> tuple[list[dict], int]:
        found = [
            dict(document) for document in self.documents
            if query.lower() in document["title"].lower()
            and (not kinds or document["kind"] in kinds)
        ]
        return found[offset:offset + limit], len(found)


def movement(db_path, *, day: str, amount: str, description: str) -> int:
    conn = connect(db_path)
    try:
        ledger = Ledger(conn)
        account = ledger.ensure_account(Account(name="Revolut", type="real"))
        transaction_id, _ = ledger.record(IncomingTransaction(
            account_id=account, date=dt.date.fromisoformat(day), amount=Decimal(amount),
            description=description, status="BOOK", source="psd2",
            balancing_account_id=ledger.uncategorized(),
        ))
    finally:
        conn.close()
    return transaction_id


def receipt(api, *, store: str, day: str, subtotal: float, paperless_id: int) -> dict:
    body = {
        "store": {"name": store},
        "datetime": day,
        "subtotal": subtotal,
        "total": subtotal,
        "paperless_document_id": paperless_id,
        "items": [{"raw_description": "SPESA", "line_total": subtotal, "vat_code": "B"}],
    }
    answer = api.post("/api/receipts", json=body)
    assert answer.status_code == 201, answer.text
    return answer.json()


@pytest.fixture
def api(tmp_path, monkeypatch):
    from amonhen.api import routes

    db_path = tmp_path / "paperwork.db"
    monkeypatch.setattr(routes.transactions, "invoice_source", lambda: FakePaperless())
    client = TestClient(create_app(db_path, web_dist=tmp_path / "missing", config_path=MINIMAL_CONFIG))
    client.db_path = db_path
    movement(db_path, day="2026-11-29", amount="-151.52", description="Ipercoop Il Gabbiano")
    receipt(client, store="IPERCOOP IL GABBIANO", day="2026-11-29", subtotal=151.52, paperless_id=1201)
    receipt(client, store="Conad City", day="2026-11-20", subtotal=20.00, paperless_id=1202)
    return client


def titles(api, **params) -> list[str]:
    answer = api.get("/api/paperwork", params=params)
    assert answer.status_code == 200, answer.text
    return [item["title"] for item in answer.json()["items"]]


def test_the_list_puts_fatture_bollette_e_scontrini_in_one_order(api):
    assert titles(api) == [
        "Scontrino IPERCOOP IL GABBIANO 29/11/2026",
        "Scontrino Conad City 20/11/2026",
        "Ricevuta Lenti - 02/11/2026",
        "Fattura Lenti - settembre 2026",
        "Bolletta Eni - agosto 2026",
    ]


def test_a_kind_narrows_the_list_and_asks_paperless_for_that_type_alone(api):
    assert titles(api, kind="Scontrino") == [
        "Scontrino IPERCOOP IL GABBIANO 29/11/2026",
        "Scontrino Conad City 20/11/2026",
    ]
    assert titles(api, kind="Bolletta") == ["Bolletta Eni - agosto 2026"]


def test_the_search_finds_a_receipt_by_its_shop(api):
    assert titles(api, q="conad") == ["Scontrino Conad City 20/11/2026"]


def test_the_page_walks_the_whole_list_without_repeating_or_skipping(api):
    first = api.get("/api/paperwork", params={"limit": 2, "offset": 0}).json()
    second = api.get("/api/paperwork", params={"limit": 2, "offset": 2}).json()
    third = api.get("/api/paperwork", params={"limit": 2, "offset": 4}).json()
    seen = [item["title"] for page in (first, second, third) for item in page["items"]]
    assert len(seen) == 5
    assert seen == titles(api)
    assert first["total"] == 5


def test_a_receipt_row_says_what_paid_it_and_points_at_its_lines(api):
    row = next(
        item for item in api.get("/api/paperwork", params={"kind": "Scontrino"}).json()["items"]
        if item["issuer"] == "IPERCOOP IL GABBIANO"
    )
    assert row["receipt_id"] == 1
    assert row["paperless_id"] == 1201
    assert row["amount"] == "151.52"
    assert [movement["amount"] for movement in row["movements"]] == ["-151.52"]
    lines = api.get(f"/api/receipts/{row['receipt_id']}").json()
    assert lines["subtotal"] == "151.52"


def test_without_paperless_the_receipts_still_answer(api, monkeypatch):
    from amonhen.api import routes

    monkeypatch.setattr(routes.transactions, "invoice_source", lambda: None)
    page = api.get("/api/paperwork").json()
    assert page["configured"] is False
    assert [item["kind"] for item in page["items"]] == ["Scontrino", "Scontrino"]
