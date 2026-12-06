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


def test_a_receipt_bought_on_the_last_day_of_the_window_still_counts(api):
    """Il giorno con l'ora ordina *dopo* il giorno nudo: la finestra se lo mangiava."""
    receipt(api, store="EKOM CART", day="2026-11-30T10:30", items=[line("LATTE PS 1L", 1.20)])
    page = api.get("/api/receipt-items").json()
    latte = next(row for row in page["items"] if row["product"] == "Latte parzialmente scremato")
    assert page["summary"]["receipts"] == 4
    assert (latte["spent"], latte["last_seen"]) == ("4.40", "2026-11-30")
    # La ricerca per sigla legge la stessa finestra: anche lei deve trovarlo.
    found = api.get("/api/receipt-items", params={"q": "LATTE PS"}).json()["items"]
    assert [row["product"] for row in found] == ["Latte parzialmente scremato"]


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


# -- la scheda di un prodotto (desiderata 5.20) -------------------------------------------
#
# La scheda risponde a «fammi vedere questo articolo»: gli stessi numeri della riga, i
# mesi, e gli scontrini in cui è stato comprato con la sigla come la stampa il foglio.


def latte_id(api) -> int:
    """L'id del prodotto, che è la chiave con cui la riga apre la sua scheda."""
    page = api.get("/api/receipt-items").json()
    return next(row["product_id"] for row in page["items"]
                if row["product"] == "Latte parzialmente scremato")


def test_a_row_carries_the_key_of_its_own_card(api):
    page = api.get("/api/receipt-items").json()
    by_name = {row["product"]: row["product_id"] for row in page["items"]}
    assert isinstance(by_name["Latte parzialmente scremato"], int)
    # «Senza prodotto» non ha un id: è la chiave None, e la scheda sa leggerla.
    assert by_name[None] is None


def test_the_card_shows_the_purchases_behind_the_numbers(api):
    card = api.get("/api/receipt-products", params={"product_id": latte_id(api)}).json()

    assert card["product"]["name"] == "Latte parzialmente scremato"
    assert card["summary"]["spent"] == "3.20"
    assert [row["date"] for row in card["purchases"]] == [
        "2026-11-29", "2026-10-15", "2026-09-20",
    ]
    assert {row["sigla"] for row in card["purchases"]} == {"LATTE PS 1L"}
    assert [row["net"] for row in card["purchases"]] == ["1.15", "1.05", "1.00"]
    assert card["purchases"][0]["store"] == "IPERCOOP IL GABBIANO"
    # Il prezzo unitario è spesa divisa pezzi, mese per mese: la stessa serie della riga.
    assert [(month["month"], month["unit_price"]) for month in card["months"]] == [
        ("2026-09", "1.00"), ("2026-10", "1.05"), ("2026-11", "1.15"),
    ]


def test_the_card_walks_its_purchases_a_page_at_a_time(api):
    card = api.get(
        "/api/receipt-products", params={"product_id": latte_id(api), "limit": 2}
    ).json()
    assert card["total"] == 3
    assert len(card["purchases"]) == 2
    rest = api.get(
        "/api/receipt-products", params={"product_id": latte_id(api), "limit": 2, "offset": 2}
    ).json()
    assert [row["date"] for row in rest["purchases"]] == ["2026-09-20"]


def test_the_card_of_a_product_nothing_was_bought_of_still_opens(api):
    written = api.post("/api/product-aliases", json={
        "raw_description": "BURRO NOVITA", "product": "Burro", "category": "Alimentari",
    })
    assert written.status_code == 201
    product_id = next(
        row["product_id"] for row in api.get("/api/product-aliases").json()["aliases"]
        if row["product"] == "Burro"
    )

    card = api.get("/api/receipt-products", params={"product_id": product_id}).json()

    assert card["summary"]["spent"] == "0.00"
    assert card["purchases"] == []
    assert card["product"]["name"] == "Burro"

    missing = api.get("/api/receipt-products", params={"product_id": 9999})
    assert missing.status_code == 404


def test_the_search_finds_a_product_by_the_sigla_printed_on_the_paper(api):
    """Chi ricorda «SHOP BIO» non deve sapere che l'abbiamo chiamato «Senza prodotto»."""
    found = rows(api, q="shop bio")
    assert [(row["product"], row["spent"]) for row in found] == [(None, "0.15")]


def test_two_sigle_that_look_alike_are_a_suspect_and_never_a_merge(api):
    receipt(api, store="Conad City", day="2026-11-28", items=[line("LATTE PS IL", 1.20)])

    card = api.get("/api/receipt-products", params={"product_id": latte_id(api)}).json()

    suspect = next(item for item in card["similar"] if item["sigla"] == "LATTE PS IL")
    assert suspect["kind"] == "sigla"
    assert int(suspect["score"]) >= 82
    # Sospetto e basta: il latte vale ancora i suoi soldi, non quelli dell'altra sigla.
    assert card["summary"]["spent"] == "3.20"
    assert api.get("/api/receipt-items").json()["summary"]["unmapped_lines_spent"] == "1.35"


def test_an_orphan_sigla_points_at_the_product_it_belongs_to(api):
    """Dalla scheda di «Senza prodotto» il sospetto è il prodotto che aspetta la riga."""
    receipt(api, store="Conad City", day="2026-11-26", items=[line("LATTE PS IL", 1.20)])

    card = api.get("/api/receipt-products").json()

    assert card["product"]["id"] is None
    suspect = next(item for item in card["similar"] if item["sigla"] == "LATTE PS IL")
    assert suspect["kind"] == "product"
    assert suspect["name"] == "Latte parzialmente scremato"
    assert suspect["spent"] == "1.20"


def test_attributing_a_sigla_rewrites_the_lines_already_imported(api):
    """Il difetto che questo chiude: l'alias nuovo non ripuntava le righe già dentro."""
    latte = latte_id(api)
    alias = api.get("/api/product-aliases").json()["aliases"]
    assert all(row["raw_description"] != "SHOP BIO COOP 35X65" for row in alias)

    answer = api.post(
        f"/api/receipt-products/{latte}/sigle", json={"sigla": "SHOP BIO COOP 35X65"}
    )

    assert answer.status_code == 200, answer.text
    assert answer.json()["lines"] == 1
    card = api.get("/api/receipt-products", params={"product_id": latte}).json()
    assert card["summary"]["spent"] == "3.35"
    assert api.get("/api/receipt-items").json()["summary"]["unmapped_lines_spent"] == "0.00"


def test_merging_two_products_moves_the_lines_and_the_sigle(api):
    written = api.post("/api/product-aliases", json={
        "raw_description": "LATTE PS 1 L", "product": "Latte PS 1 L", "category": "Alimentari",
    })
    assert written.status_code == 201
    receipt(api, store="Conad City", day="2026-11-27", items=[line("LATTE PS 1 L", 1.30)])
    clone = api.get("/api/receipt-items", params={"q": "latte ps 1 l"}).json()["items"][0]
    assert clone["spent"] == "1.30"

    merged = api.post(
        "/api/receipt-products/merge",
        json={"source": clone["product_id"], "target": latte_id(api)},
    )

    assert merged.status_code == 200, merged.text
    assert merged.json()["lines"] == 1
    assert [row["product_id"] for row in rows(api) if row["product"] == "Latte PS 1 L"] == []
    card = api.get("/api/receipt-products", params={"product_id": latte_id(api)}).json()
    assert card["summary"]["spent"] == "4.50"
    assert {row["sigla"] for row in card["purchases"]} == {"LATTE PS 1L", "LATTE PS 1 L"}


def test_a_product_is_not_merged_into_itself(api):
    latte = latte_id(api)
    answer = api.post("/api/receipt-products/merge", json={"source": latte, "target": latte})
    assert answer.status_code == 422


def test_renaming_a_product_keeps_the_sigla_and_the_lines(api):
    """Un nome letto male si corregge: la sigla stampata resta quella del foglio."""
    latte = latte_id(api)

    renamed = api.patch(f"/api/receipt-products/{latte}", json={"name": "Latte PS intero"})

    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["product"]["name"] == "Latte PS intero"
    card = api.get("/api/receipt-products", params={"product_id": latte}).json()
    # I numeri non si muovono, e le righe portano ancora la sigla del foglio.
    assert card["product"]["name"] == "Latte PS intero"
    assert card["summary"]["spent"] == "3.20"
    assert {row["sigla"] for row in card["purchases"]} == {"LATTE PS 1L"}
    assert next(row for row in rows(api) if row["product_id"] == latte)["product"] == (
        "Latte PS intero"
    )


def test_renaming_a_product_onto_another_name_is_refused(api):
    """Due prodotti con lo stesso nome sono un'unione, e un'unione la decide una persona."""
    burro = api.post("/api/product-aliases", json={
        "raw_description": "BURRO 250G", "product": "Burro", "category": "Alimentari",
    })
    assert burro.status_code == 201
    receipt(api, store="Conad City", day="2026-11-25", items=[line("BURRO 250G", 2.40)])
    burro_id = next(row["product_id"] for row in rows(api) if row["product"] == "Burro")

    # Il confronto è senza maiuscole: «latte PARZIALMENTE scremato» è il latte che c'è già.
    answer = api.patch(
        f"/api/receipt-products/{burro_id}", json={"name": "latte PARZIALMENTE scremato"}
    )

    assert answer.status_code == 422
    assert api.get("/api/receipt-products", params={"product_id": burro_id}).json()["product"][
        "name"
    ] == "Burro"


def test_renaming_a_product_that_does_not_exist_is_a_404(api):
    assert api.patch("/api/receipt-products/9999", json={"name": "Niente"}).status_code == 404
