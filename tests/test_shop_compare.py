"""I negozi degli scontrini: dove si spende e dove conviene (desiderata 5.22)."""
import datetime as dt
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from amonhen.api import create_app
from amonhen.db import connect, initialize
from amonhen.ledger import Ledger

MINIMAL_CONFIG = Path(__file__).resolve().parent / "fixtures" / "config" / "minimal.json"

ALIASES = {
    "LATTE PS 1L": "Latte parzialmente scremato",
    "KEFIR CREM": "Kefir cremoso",
    "PANE CAS": "Pane della Cascina",
}


def line(description: str, total: float, *, quantity: float = 1, discounts: list | None = None) -> dict:
    return {
        "raw_description": description,
        "quantity": quantity,
        "line_total": total,
        "vat_code": "B",
        "discounts": discounts or [],
    }


def receipt(api, *, store: str, day: str, items: list[dict]) -> None:
    subtotal = sum(
        item["line_total"] + sum(discount["amount"] for discount in item["discounts"])
        for item in items
    )
    body = {"store": {"name": store}, "datetime": day, "subtotal": round(subtotal, 2), "items": items}
    answer = api.post("/api/receipts", json=body)
    assert answer.status_code == 201, answer.text


@pytest.fixture
def api(tmp_path):
    from tests.fixed_clock import FixedClock

    db_path = tmp_path / "stores.db"
    conn = connect(db_path)
    initialize(conn)
    Ledger(conn).category("Alimentari")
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
        line("KEFIR CREM", 1.13),
        line("PANE CAS", 2.00),
        line("SACCHETTO", 0.10),
    ])
    receipt(client, store="EKOM CART", day="2026-10-20", items=[
        line("LATTE PS 1L", 1.79),
        line("KEFIR CREM", 1.99),
        line("PANE CAS", 3.00),
    ])
    receipt(client, store="EKOM CART", day="2026-10-25", items=[
        line("LATTE PS 1L", 3.20, quantity=2),
    ])
    return client


def page(api, **params) -> dict:
    answer = api.get("/api/receipt-stores", params=params)
    assert answer.status_code == 200, answer.text
    return answer.json()


def store(payload: dict, name: str) -> dict:
    return next(row for row in payload["stores"] if row["store"] == name)


def test_every_shop_says_what_its_receipts_add_up_to(api):
    payload = page(api)
    iper = store(payload, "IPERCOOP IL GABBIANO")
    assert (iper["spent"], iper["lines"], iper["receipts"], iper["products"]) == ("4.38", 4, 1, 3)
    # La riga senza alias resta nei soldi del negozio, e si dichiara a parte.
    assert iper["unmapped_lines_spent"] == "0.10"
    ekom = store(payload, "EKOM CART")
    assert (ekom["spent"], ekom["lines"], ekom["receipts"], ekom["products"]) == ("9.98", 4, 2, 3)
    assert payload["summary"] == {
        "spent": "14.36", "saved": "0.00", "pieces": "9.00", "receipts": 3, "shops": 2,
        "products": 3, "compared": 3, "unmapped_lines_spent": "0.10",
    }


def test_a_product_is_compared_only_where_it_was_bought_twice(api):
    payload = page(api)
    assert [row["product"] for row in payload["items"]] == [
        "Pane della Cascina", "Kefir cremoso", "Latte parzialmente scremato",
    ]
    pane = next(row for row in payload["items"] if row["product"] == "Pane della Cascina")
    assert [shop["store"] for shop in pane["shops"]] == ["IPERCOOP IL GABBIANO", "EKOM CART"]
    assert [shop["cheapest"] for shop in pane["shops"]] == [True, False]
    assert (pane["gap"], pane["gap_percent"]) == ("1.00", "50.0")


def test_the_price_of_a_piece_is_the_spent_money_over_the_pieces(api):
    latte = next(row for row in page(api)["items"] if row["product"] == "Latte parzialmente scremato")
    ekom = next(shop for shop in latte["shops"] if shop["store"] == "EKOM CART")
    # 3,20 per due pezzi più 1,79 per uno: 4,99 su tre pezzi, non il prezzo di listino.
    assert (ekom["pieces"], ekom["spent"], ekom["unit_price"]) == ("3.00", "4.99", "1.66")


def test_the_index_says_how_much_more_a_shop_costs_on_the_products_in_common(api):
    payload = page(api)
    iper = store(payload, "IPERCOOP IL GABBIANO")
    ekom = store(payload, "EKOM CART")
    # Ipercoop è il più economico su tutti e tre: 100. Ekom costa in media il 56,8% in più.
    assert (iper["index"], iper["index_products"]) == ("100.0", 3)
    assert (ekom["index"], ekom["index_products"]) == ("156.8", 3)


def test_a_shop_with_no_product_in_common_has_no_index(api):
    receipt(api, store="Conad City", day="2026-11-25", items=[line("BURRO", 2.40)])

    payload = page(api)
    conad = store(payload, "Conad City")

    assert (conad["spent"], conad["index"], conad["index_products"]) == ("2.40", None, 0)
    # Sta in fondo: un negozio senza confronto non è né il più conveniente né l'ultimo.
    assert payload["stores"][-1]["store"] == "Conad City"
    assert payload["summary"]["shops"] == 3
    assert payload["summary"]["compared"] == 3


def test_the_search_and_the_category_filter_the_shops_too(api):
    only_latte = page(api, q="latte")
    assert [row["product"] for row in only_latte["items"]] == ["Latte parzialmente scremato"]
    assert store(only_latte, "IPERCOOP IL GABBIANO")["spent"] == "1.15"
    assert store(only_latte, "EKOM CART")["spent"] == "4.99"

    nothing = page(api, category="Salute")
    assert (nothing["stores"], nothing["items"], nothing["summary"]["spent"]) == ([], [], "0.00")


def test_a_narrower_window_leaves_a_shop_without_a_comparison(api):
    payload = page(api, months=1)
    assert payload["period"]["text"] == "dal 01/11/2026 al 30/11/2026"
    assert payload["period"]["months"] == 1
    # Dentro novembre resta solo Ipercoop: i prodotti ci sono, il secondo prezzo no.
    assert [row["store"] for row in payload["stores"]] == ["IPERCOOP IL GABBIANO"]
    assert payload["items"] == []
    assert payload["total"] == 0
    assert store(payload, "IPERCOOP IL GABBIANO")["index"] is None


def test_the_comparisons_walk_a_page_at_a_time(api):
    first = page(api, limit=2)
    second = page(api, limit=2, offset=2)
    assert first["total"] == 3
    assert [row["product"] for row in first["items"]] == [
        "Pane della Cascina", "Kefir cremoso",
    ]
    assert [row["product"] for row in second["items"]] == ["Latte parzialmente scremato"]
