"""Spesa per prodotto: cosa dicono gli scontrini, mese per mese (desiderata 5.20)."""
import datetime as dt
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from amonhen.api import create_app
from amonhen.db import connect, initialize
from amonhen.ledger import Ledger

MINIMAL_CONFIG = Path(__file__).resolve().parent / "fixtures" / "config" / "minimal.json"


def test_the_window_said_in_words_does_not_invent_a_1970():
    """«Tutto» non è «dal 1970»: la frase dice cosa è stato letto davvero."""
    from amonhen.services.receipt_items import _period_text

    assert _period_text(dt.date(1970, 1, 1), dt.date(2026, 11, 30), 0) == (
        "tutti gli scontrini importati, fino al 30/11/2026"
    )
    assert _period_text(dt.date(2025, 12, 1), dt.date(2026, 11, 30), 12) == (
        "dal 01/12/2025 al 30/11/2026"
    )


def line(description: str, total: float, *, quantity: float = 1, discounts: list | None = None) -> dict:
    return {
        "raw_description": description,
        "quantity": quantity,
        "line_total": total,
        "vat_code": "B",
        "discounts": discounts or [],
    }


ALIASES = {
    "LATTE PS 1L": "Latte parzialmente scremato",
    "PASTA SF": "Pasta sfoglia",
    "OLIO DANTE": "Olio extravergine Dante",
}


def receipt(api, *, store: str, day: str, items: list[dict]) -> None:
    """One receipt, with the subtotal its lines and discounts add up to."""
    subtotal = sum(
        item["line_total"] + sum(discount["amount"] for discount in item["discounts"])
        for item in items
    )
    body = {
        "store": {"name": store},
        "datetime": day,
        "subtotal": round(subtotal, 2),
        "items": items,
    }
    answer = api.post("/api/receipts", json=body)
    assert answer.status_code == 201, answer.text


@pytest.fixture
def api(tmp_path):
    from tests.fixed_clock import FixedClock

    db_path = tmp_path / "items.db"
    conn = connect(db_path)
    initialize(conn)
    ledger = Ledger(conn)
    ledger.category("Alimentari")
    conn.close()
    client = TestClient(create_app(
        db_path, web_dist=tmp_path / "missing", config_path=MINIMAL_CONFIG,
        clock=FixedClock(dt.date(2026, 11, 30)),
    ))
    for description, product in ALIASES.items():
        written = client.post("/api/product-aliases", json={
            "raw_description": description, "product": product, "category": "Alimentari",
        })
        assert written.status_code == 201, written.text

    receipt(client, store="IPERCOOP IL GABBIANO", day="2026-11-29", items=[
        line("LATTE PS 1L", 1.15),
        line("PASTA SF", 2.55, discounts=[{"amount": -0.78, "percent": 30.2, "type": "clienti"}]),
        line("OLIO DANTE", 31.60, quantity=4, discounts=[{"amount": -15.80, "type": "altro"}]),
        line("SHOP BIO COOP 35X65", 0.15),
    ])
    receipt(client, store="Conad City", day="2026-10-15", items=[line("LATTE PS 1L", 1.05)])
    receipt(client, store="Conad City", day="2026-09-20", items=[line("LATTE PS 1L", 1.00)])
    return client


def rows(api, **params) -> list[dict]:
    answer = api.get("/api/receipt-items", params=params)
    assert answer.status_code == 200, answer.text
    return answer.json()["items"]


def test_the_products_are_ordered_by_what_they_cost(api):
    page = api.get("/api/receipt-items").json()
    assert [row["product"] for row in page["items"]] == [
        "Olio extravergine Dante", "Latte parzialmente scremato", "Pasta sfoglia", None,
    ]
    assert page["items"][0]["spent"] == "15.80"


def test_a_price_that_can_be_compared_is_the_price_of_one_piece(api):
    olio = rows(api)[0]
    assert (olio["pieces"], olio["unit_price"], olio["last_unit_price"]) == ("4.00", "3.95", "3.95")


def test_a_product_bought_three_times_keeps_its_months(api):
    latte = next(row for row in rows(api) if row["product"] == "Latte parzialmente scremato")
    assert (latte["spent"], latte["pieces"], latte["unit_price"]) == ("3.20", "3.00", "1.07")
    assert [month["month"] for month in latte["months"]] == ["2026-09", "2026-10", "2026-11"]
    assert (latte["receipts"], latte["last_seen"], latte["last_unit_price"]) == (3, "2026-11-29", "1.15")


def test_the_change_looks_at_the_previous_window_of_the_same_length(api):
    page = api.get("/api/receipt-items", params={"months": 2}).json()
    assert page["period"] == {
        "months": 2, "from": "2026-10-01", "to": "2026-11-30",
        "text": "dal 01/10/2026 al 30/11/2026",
    }
    latte = next(row for row in page["items"] if row["product"] == "Latte parzialmente scremato")
    # 1,05 e 1,15 nel periodo (1,10 di media) contro l'1,00 di settembre: +10,0%.
    assert latte["change"] == "10.0"


def test_a_window_narrows_the_months_it_reads(api):
    page = api.get("/api/receipt-items", params={"months": 1}).json()
    assert page["summary"]["receipts"] == 1
    latte = next(row for row in page["items"] if row["product"] == "Latte parzialmente scremato")
    # Un mese prima il latte costava 1,05: dentro la finestra non c'è, ma il prima c'è.
    assert (latte["spent"], latte["change"]) == ("1.15", "9.5")


def test_the_summary_counts_what_the_list_shows(api):
    page = api.get("/api/receipt-items").json()
    assert page["summary"] == {
        "spent": "20.92", "saved": "16.58", "pieces": "9.00", "products": 4, "receipts": 3,
        "unmapped_lines_spent": "0.15",
    }
    only_latte = api.get("/api/receipt-items", params={"q": "latte"}).json()
    assert (only_latte["total"], only_latte["summary"]["spent"]) == (1, "3.20")


def test_the_search_and_the_category_filter_the_same_list(api):
    assert [row["product"] for row in rows(api, q="olio")] == ["Olio extravergine Dante"]
    assert [row["product"] for row in rows(api, category="Alimentari")] == [
        "Olio extravergine Dante", "Latte parzialmente scremato", "Pasta sfoglia",
    ]
    assert rows(api, category="Salute") == []


def test_the_list_walks_a_page_at_a_time(api):
    first = api.get("/api/receipt-items", params={"limit": 2}).json()
    second = api.get("/api/receipt-items", params={"limit": 2, "offset": 2}).json()
    assert first["total"] == 4
    assert [row["product"] for row in first["items"]] == [
        "Olio extravergine Dante", "Latte parzialmente scremato",
    ]
    assert [row["product"] for row in second["items"]] == ["Pasta sfoglia", None]
