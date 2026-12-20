"""The shop receipts (desiderata 5.19): the sigle, the arithmetic, the movement that paid.

The receipt is read from a photo, so these tests treat the API as the import does:
a body in euro, a status back, and the ledger read afterwards to see what landed.
"""
import datetime as dt
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from amonhen.api import create_app
from amonhen.db import connect
from amonhen.ledger import Ledger
from amonhen.models import Account, IncomingTransaction
from amonhen.services.ingest import settle_after_ingest

MINIMAL_CONFIG = Path(__file__).resolve().parent / "fixtures" / "config" / "minimal.json"


def spend(db_path, *, day: str, amount: str, description: str) -> int:
    """One movement the bank reported: what a receipt is matched against."""
    conn = connect(db_path)
    try:
        ledger = Ledger(conn)
        account = ledger.find_account(name="Revolut")["id"]
        transaction_id, _ = ledger.record(
            IncomingTransaction(
                account_id=account,
                date=dt.date.fromisoformat(day),
                amount=Decimal(amount),
                description=description,
                status="BOOK",
                source="psd2",
                balancing_account_id=ledger.uncategorized(),
            )
        )
    finally:
        conn.close()
    return transaction_id


@pytest.fixture
def api(tmp_path):
    """The app over a ledger with one shop, its category and one spend of 51,00."""
    db_path = tmp_path / "ledger.db"
    client = TestClient(
        create_app(db_path, web_dist=tmp_path / "missing", config_path=MINIMAL_CONFIG)
    )
    conn = connect(db_path)
    ledger = Ledger(conn)
    ledger.ensure_account(Account(name="Revolut", type="real"))
    ledger.category("Alimentari")
    conn.close()
    spend(db_path, day="2026-11-29", amount="-51.00", description="Ipercoop Il Gabbiano")
    client.db_path = db_path
    return client


def body(**over) -> dict:
    """A Coop receipt of 51,00: a line with its society discount, then another line."""
    receipt = {
        "store": {
            "name": "Ipercoop Il Gabbiano",
            "address": "Via Colombo 12, Savona",
            "vat_number": "01234567890",
        },
        "datetime": "2026-11-29T18:42",
        "subtotal": 51.00,
        "total": 51.00,
        "paperless_document_id": 42,
        "items": [
            {
                "raw_description": "LATTE PS 1L",
                "quantity": 1,
                "unit_price": 1.29,
                "line_total": 1.29,
                "vat_code": "B",
                "discounts": [{"amount": -0.29, "percent": 10.0, "type": "soci"}],
            },
            {
                "raw_description": "DETERSIVO 2L",
                "quantity": 1,
                "unit_price": 50.00,
                "line_total": 50.00,
                "vat_code": "A",
            },
        ],
    }
    receipt.update(over)
    return receipt


# -- the arithmetic ----------------------------------------------------------------


def test_a_receipt_that_does_not_add_up_is_refused_and_writes_nothing(api):
    wrong = body(subtotal=52.00, total=52.00)
    answer = api.post("/api/receipts", json=wrong)
    assert answer.status_code == 422
    assert "51,00" in answer.json()["detail"] and "52,00" in answer.json()["detail"]
    assert api.get("/api/receipts/1").status_code == 404


def test_a_cent_of_rounding_is_not_a_misread_line(api):
    answer = api.post("/api/receipts", json=body(subtotal=51.01, total=51.00))
    assert answer.status_code == 201
    assert answer.json()["subtotal"] == "51.01"


def test_the_discount_under_a_line_is_part_of_the_subtotal_and_is_kept(api):
    answer = api.post("/api/receipts", json=body())
    assert answer.status_code == 201
    payload = answer.json()
    assert payload["saved"] == "0.29"
    latte, detergent = payload["items"]
    assert latte["raw_description"] == "LATTE PS 1L"
    assert latte["discounts"] == [{"amount": "-0.29", "percent": "10.00", "type": "soci"}]
    assert detergent["discounts"] == []


def test_a_positive_discount_is_refused(api):
    wrong = body()
    wrong["items"][0]["discounts"] = [{"amount": 0.29, "type": "soci"}]
    answer = api.post("/api/receipts", json=wrong)
    assert answer.status_code == 422
    assert "negativo" in answer.json()["detail"]


def test_an_amount_with_more_than_a_cent_is_refused(api):
    answer = api.post("/api/receipts", json=body(subtotal=51.001))
    assert answer.status_code == 422
    assert "centesimi" in answer.json()["detail"]


# -- duplicates --------------------------------------------------------------------


def test_the_same_receipt_twice_is_a_conflict_that_writes_nothing(api):
    first = api.post("/api/receipts", json=body()).json()
    again = api.post("/api/receipts", json=body())
    assert again.status_code == 409
    assert str(first["id"]) in again.json()["detail"]
    assert api.get("/api/receipts/2").status_code == 404


def test_the_same_shop_with_another_moment_is_another_receipt(api):
    assert api.post("/api/receipts", json=body()).status_code == 201
    later = body(datetime="2026-11-29T19:15")
    assert api.post("/api/receipts", json=later).status_code == 201


# -- the movement that paid it -----------------------------------------------------


def test_the_movement_with_the_amount_on_the_day_is_linked(api):
    payload = api.post("/api/receipts", json=body()).json()
    assert payload["match"]["status"] == "linked"
    assert payload["movement"]["amount"] == "-51.00"
    assert payload["movement"]["description"] == "Ipercoop Il Gabbiano"


def test_two_movements_with_the_amount_are_left_to_a_person(api):
    spend(api.db_path, day="2026-11-30", amount="-51.00", description="Altro supermercato")
    payload = api.post("/api/receipts", json=body()).json()
    assert payload["match"]["status"] == "ambiguous"
    assert payload["movement"] is None
    assert len(payload["match"]["candidates"]) == 2


def test_a_movement_three_days_later_is_not_a_candidate(api):
    api.db_path  # the fixture already wrote one spend on the day
    conn = connect(api.db_path)
    Ledger(conn).delete_transaction(1)
    conn.close()
    spend(api.db_path, day="2026-12-02", amount="-51.00", description="Ipercoop Il Gabbiano")
    payload = api.post("/api/receipts", json=body()).json()
    assert payload["match"]["status"] == "none"
    assert payload["match"]["candidates"] == []


def test_a_receipt_without_a_date_does_not_look_for_a_movement(api):
    payload = api.post("/api/receipts", json=body(datetime=None)).json()
    assert payload["match"]["status"] == "undated"
    assert payload["movement"] is None


def test_a_movement_already_linked_to_a_receipt_is_not_a_candidate_again(api):
    api.post("/api/receipts", json=body())
    second = body(datetime="2026-11-29T20:00")
    payload = api.post("/api/receipts", json=second).json()
    assert payload["match"]["status"] == "none"


def small_body(**over) -> dict:
    """A receipt of 23,00 with one line: an amount the fixture's movement does not pay."""
    receipt = {
        "store": {"name": "LIDL", "address": "Via Nizza 4, Savona", "vat_number": "02275930233"},
        "datetime": "2026-11-20T18:45",
        "subtotal": 23.00,
        "total": 23.00,
        "items": [
            {
                "raw_description": "OLIVE KALAMON",
                "quantity": 1,
                "unit_price": 23.00,
                "line_total": 23.00,
                "vat_code": "10",
            }
        ],
    }
    receipt.update(over)
    return receipt


def settle(api):
    """The pass the sync runs after writing movements."""
    conn = connect(api.db_path)
    try:
        return settle_after_ingest(Ledger(conn), ())
    finally:
        conn.close()


def test_the_sync_links_a_receipt_whose_movement_arrived_later(api):
    """Il caso visto il 16/12/2026: lo scontrino c'è, la carta arriva al sync dopo."""
    recorded = api.post("/api/receipts", json=small_body()).json()
    assert recorded["match"]["status"] == "none"

    spend(api.db_path, day="2026-11-21", amount="-23.00", description="LIDL")
    settled = settle(api)

    assert settled.receipts == 1
    read = api.get(f"/api/receipts/{recorded['id']}").json()
    assert read["match"]["status"] == "linked"
    assert read["movement"]["amount"] == "-23.00"


def test_a_movement_that_fits_two_receipts_links_neither(api):
    """Un solo movimento per due scontrini dello stesso importo: la scelta è di una persona."""
    first = api.post("/api/receipts", json=small_body()).json()
    second = api.post("/api/receipts", json=small_body(datetime="2026-11-21T09:10")).json()

    spend(api.db_path, day="2026-11-21", amount="-23.00", description="LIDL")
    settled = settle(api)

    assert settled.receipts == 0
    for receipt_id in (first["id"], second["id"]):
        assert api.get(f"/api/receipts/{receipt_id}").json()["movement"] is None


# -- the sigle ---------------------------------------------------------------------


def test_two_sigle_are_compared_without_punctuation_or_confusables():
    """La forma canonica serve a sospettare un doppione, non a unire: è solo un indice."""
    from amonhen.core.receipts import canonical_sigla, looks_like_the_same

    assert canonical_sigla("DES.CRE.COCO.S.SAL.") == canonical_sigla("DES CRE COCO S SAL")
    assert canonical_sigla("BUC.TON/CAR GS CCOP") == "buc ton car gs ccop"
    # 0 e O, 1 e l: lo stampo li confonde, e l'occhio anche.
    assert canonical_sigla("YOGURT 0%") == canonical_sigla("YOGURT O%")
    assert looks_like_the_same("LATTE PS 1L", "LATTE PS IL")
    assert not looks_like_the_same("LATTE PS 1L", "LATTE INTERO")
    # Troppo corta per dire qualcosa: non è un sospetto.
    assert not looks_like_the_same("1L", "IL")


def test_an_alias_is_written_and_read_back(api):
    written = api.post(
        "/api/product-aliases",
        json={"raw_description": "LATTE PS 1L", "product": "Latte parzialmente scremato", "category": "Alimentari"},
    )
    assert written.status_code == 201
    aliases = api.get("/api/product-aliases").json()["aliases"]
    assert aliases == [
            {
                "raw_description": "LATTE PS 1L",
                # L'id del prodotto: è la chiave con cui la riga apre la sua scheda.
                "product_id": aliases[0]["product_id"],
                "product": "Latte parzialmente scremato",
            "category": "Alimentari",
            "created_at": aliases[0]["created_at"],
        }
    ]


def test_a_line_keeps_the_product_its_sigla_already_reads_as(api):
    api.post(
        "/api/product-aliases",
        json={"raw_description": "LATTE PS 1L", "product": "Latte parz. scremato", "category": "Alimentari"},
    )
    latte, detergent = api.post("/api/receipts", json=body()).json()["items"]
    assert (latte["product"], latte["category"]) == ("Latte parz. scremato", "Alimentari")
    assert detergent["product"] is None


def test_the_same_sigla_written_again_updates_the_product(api):
    api.post("/api/product-aliases", json={"raw_description": "LATTE PS 1L", "product": "Latte", "category": "Alimentari"})
    api.post("/api/product-aliases", json={"raw_description": "latte ps 1l", "product": "Latte PS", "category": "Alimentari"})
    aliases = api.get("/api/product-aliases").json()["aliases"]
    assert [(row["raw_description"], row["product"]) for row in aliases] == [("latte ps 1l", "Latte PS")]


def test_one_product_collects_the_sigle_that_read_as_it(api):
    api.post("/api/product-aliases", json={"raw_description": "LATTE PS 1L", "product": "Latte", "category": "Alimentari"})
    api.post("/api/product-aliases", json={"raw_description": "LATTE PS 1L GR", "product": "latte", "category": "Alimentari"})
    aliases = api.get("/api/product-aliases").json()["aliases"]
    assert {row["product"] for row in aliases} == {"Latte"}


def test_an_alias_wants_a_category_that_exists(api):
    answer = api.post(
        "/api/product-aliases",
        json={"raw_description": "LATTE PS 1L", "product": "Latte", "category": "Alimentare"},
    )
    assert answer.status_code == 422
    assert api.get("/api/product-aliases").json()["aliases"] == []


def test_an_alias_without_a_sigla_is_refused(api):
    answer = api.post(
        "/api/product-aliases", json={"raw_description": "  ", "product": "Latte", "category": "Alimentari"}
    )
    assert answer.status_code == 422


# -- la cancellazione --------------------------------------------------------------


def test_deleting_a_receipt_takes_its_lines_and_leaves_the_movement(api):
    """Uno scontrino che non dirà mai niente esce dal ledger; il denaro resta speso."""
    created = api.post("/api/receipts", json=body())
    assert created.status_code == 201, created.text
    receipt_id = created.json()["id"]
    movement = created.json()["movement"]["id"]
    assert receipt_id is not None and movement is not None

    removed = api.delete(f"/api/receipts/{receipt_id}")

    assert removed.status_code == 200, removed.text
    assert removed.json()["deleted"] == {
        "id": receipt_id,
        "store": "Ipercoop Il Gabbiano",
        "datetime": "2026-11-29T18:42",
        "subtotal": "51.00",
        "lines": 2,
        "discounts": 1,
        "movement_id": movement,
        "paperless_document_id": 42,
    }
    assert api.get(f"/api/receipts/{receipt_id}").status_code == 404
    assert api.get("/api/receipt-items?months=0").json()["summary"]["receipts"] == 0
    # Il movimento è ancora nel ledger: cancellare la carta non cancella la spesa.
    still = api.get(f"/api/transactions/{movement}")
    assert still.status_code == 200, still.text


def test_the_same_receipt_can_be_imported_again_after_deleting_it(api):
    """La riga cancellata libera la chiave del doppione: una lettura sbagliata si rifà."""
    first = api.post("/api/receipts", json=body()).json()
    assert api.post("/api/receipts", json=body()).status_code == 409

    assert api.delete(f"/api/receipts/{first['id']}").status_code == 200

    again = api.post("/api/receipts", json=body())
    assert again.status_code == 201, again.text


def test_deleting_a_receipt_that_does_not_exist_is_a_404(api):
    assert api.delete("/api/receipts/9999").status_code == 404


# -- i buoni pasto -----------------------------------------------------------------


def voucher_body(**over) -> dict:
    """Uno scontrino di 23,00 pagato in parte con buoni pasto: la carta mette il resto."""
    receipt = small_body(meal_vouchers=20.00, meal_voucher_count=2)
    receipt.update(over)
    return receipt


def test_the_card_movement_of_a_mixed_payment_is_the_remainder(api):
    """Il totale è 23,00, i buoni 20,00: in banca si vede −3,00, ed è quello che si collega."""
    spend(api.db_path, day="2026-11-20", amount="-3.00", description="LIDL")
    payload = api.post("/api/receipts", json=voucher_body()).json()

    assert payload["match"]["status"] == "linked"
    assert payload["movement"]["amount"] == "-3.00"
    assert payload["meal_vouchers"] == "20.00"
    assert payload["meal_voucher_count"] == 2
    assert payload["card_amount"] == "3.00"
    # I buoni non sono uno sconto: totale e risparmio restano quelli del foglio.
    assert payload["total"] == "23.00"
    assert payload["saved"] == "0.00"


def test_the_full_total_is_not_a_candidate_when_vouchers_paid_part_of_it(api):
    """Il movimento da 23,00 non è quello che ha pagato: la carta ne ha messi 3,00."""
    spend(api.db_path, day="2026-11-20", amount="-23.00", description="LIDL")
    payload = api.post("/api/receipts", json=voucher_body()).json()

    assert payload["match"]["status"] == "none"
    assert payload["movement"] is None
    assert "buoni pasto" in payload["match"]["text"]


def test_a_receipt_paid_only_in_vouchers_has_no_movement_to_look_for(api):
    """Resto zero: un movimento da zero euro non esiste, e lo scontrino lo dice."""
    payload = api.post(
        "/api/receipts", json=voucher_body(meal_vouchers=23.00, meal_voucher_count=3)
    ).json()

    assert payload["match"]["status"] == "vouchers"
    assert payload["movement"] is None
    assert payload["card_amount"] == "0.00"
    assert "buoni pasto" in payload["match"]["text"]


def test_vouchers_bigger_than_the_total_are_refused(api):
    answer = api.post("/api/receipts", json=voucher_body(meal_vouchers=24.00))
    assert answer.status_code == 422
    assert "superano" in answer.json()["detail"]
    assert api.get("/api/receipts/1").status_code == 404


def test_a_number_of_vouchers_without_the_amount_is_refused(api):
    answer = api.post("/api/receipts", json=small_body(meal_voucher_count=2))
    assert answer.status_code == 422
    assert "buoni pasto" in answer.json()["detail"]


def test_the_sync_links_the_remainder_when_the_card_movement_arrives(api):
    """Lo scontrino misto aspetta il resto, non il totale: il sync lo trova dopo."""
    recorded = api.post("/api/receipts", json=voucher_body()).json()
    assert recorded["match"]["status"] == "none"

    spend(api.db_path, day="2026-11-21", amount="-3.00", description="LIDL")
    settled = settle(api)

    assert settled.receipts == 1
    read = api.get(f"/api/receipts/{recorded['id']}").json()
    assert read["match"]["status"] == "linked"
    assert read["movement"]["amount"] == "-3.00"


def test_a_receipt_paid_only_in_vouchers_is_not_retried_by_the_sync(api):
    """Nessun movimento da cercare: la passata del sync non lo tocca e non lo conta."""
    api.post("/api/receipts", json=voucher_body(meal_vouchers=23.00, meal_voucher_count=3))
    spend(api.db_path, day="2026-11-21", amount="-3.00", description="LIDL")

    assert settle(api).receipts == 0
