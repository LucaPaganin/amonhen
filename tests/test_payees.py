"""Gli esercenti: negozi, fornitori, persone (desiderata 5.23)."""
import datetime as dt
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from amonhen.api import create_app
from amonhen.db import connect, initialize
from amonhen.ledger import Ledger

MINIMAL_CONFIG = Path(__file__).resolve().parent / "fixtures" / "config" / "minimal.json"


def line(description: str, total: float, *, quantity: float = 1) -> dict:
    return {
        "raw_description": description, "quantity": quantity, "line_total": total,
        "vat_code": "B", "discounts": [],
    }


def receipt(api, *, store: str, day: str, items: list[dict]) -> dict:
    subtotal = sum(item["line_total"] for item in items)
    body = {"store": {"name": store}, "datetime": day, "subtotal": round(subtotal, 2), "items": items}
    answer = api.post("/api/receipts", json=body)
    assert answer.status_code == 201, answer.text
    return answer.json()


@pytest.fixture
def api(tmp_path):
    from tests.fixed_clock import FixedClock

    db_path = tmp_path / "payees.db"
    conn = connect(db_path)
    initialize(conn)
    Ledger(conn).category("Alimentari")
    conn.close()
    client = TestClient(create_app(
        db_path, web_dist=tmp_path / "missing", config_path=MINIMAL_CONFIG,
        clock=FixedClock(dt.date(2026, 11, 30)),
    ))
    written = client.post("/api/product-aliases", json={
        "raw_description": "LATTE PS 1L", "product": "Latte parzialmente scremato",
        "category": "Alimentari",
    })
    assert written.status_code == 201, written.text
    receipt(client, store="IPERCOOP IL GABBIANO", day="2026-11-29", items=[line("LATTE PS 1L", 1.15)])
    receipt(client, store="EKOM CART", day="2026-11-20", items=[line("LATTE PS 1L", 1.79)])
    return client


def payees(api, **params) -> dict:
    answer = api.get("/api/payees", params=params)
    assert answer.status_code == 200, answer.text
    return answer.json()


def by_name(api, name: str) -> dict:
    return next(row for row in payees(api, limit=100)["items"] if row["name"] == name)


def test_importing_a_receipt_creates_a_shop_payee_with_its_printed_sign(api):
    page = payees(api)
    assert [(row["name"], row["kind"], row["kind_label"], row["receipts"], row["spent"])
            for row in page["items"]] == [
        ("EKOM CART", "negozio", "Negozio", 1, "1.79"),
        ("IPERCOOP IL GABBIANO", "negozio", "Negozio", 1, "1.15"),
    ]
    card = api.get(f"/api/payees/{by_name(api, 'EKOM CART')['id']}").json()
    assert [alias["raw_name"] for alias in card["aliases"]] == ["EKOM CART"]
    assert [(row["printed_name"], row["amount"]) for row in card["receipts"]] == [
        ("EKOM CART", "1.79"),
    ]


def test_a_receipt_answers_with_the_payee_behind_its_sign(api):
    written = receipt(api, store="Conad City", day="2026-11-28", items=[line("LATTE PS 1L", 1.05)])
    assert written["store"]["name"] == "Conad City"
    assert written["payee"]["name"] == "Conad City"
    assert written["payee"]["kind"] == "negozio"
    assert written["payee"]["id"] == by_name(api, "Conad City")["id"]


def test_two_spellings_of_the_same_sign_are_one_payee(api):
    receipt(api, store="  ekom cart ", day="2026-11-10", items=[line("LATTE PS 1L", 1.60)])

    page = payees(api)
    ekom = by_name(api, "EKOM CART")
    assert [row["name"] for row in page["items"]].count("EKOM CART") == 1
    assert (ekom["receipts"], ekom["spent"], ekom["aliases"]) == (2, "3.39", 1)
    # E in *Negozi* è un negozio solo, con tutti e due gli scontrini.
    stores = api.get("/api/receipt-stores", params={"months": 0}).json()["stores"]
    assert [(row["store"], row["receipts"]) for row in stores if row["store"] == "EKOM CART"] == [
        ("EKOM CART", 2),
    ]


def test_renaming_changes_the_label_and_leaves_the_printed_sign(api):
    ekom = by_name(api, "EKOM CART")

    renamed = api.patch(f"/api/payees/{ekom['id']}", json={"name": "Ekom Cart Savona"})

    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["payee"]["name"] == "Ekom Cart Savona"
    # La prova stampata resta quella del foglio.
    card = api.get(f"/api/payees/{ekom['id']}").json()
    assert [alias["raw_name"] for alias in card["aliases"]] == ["EKOM CART"]
    assert [row["printed_name"] for row in card["receipts"]] == ["EKOM CART"]
    # E il nome nuovo si legge dove si guarda il negozio: *Negozi* e *Documenti*.
    stores = api.get("/api/receipt-stores", params={"months": 0}).json()["stores"]
    assert "Ekom Cart Savona" in [row["store"] for row in stores]
    assert "EKOM CART" not in [row["store"] for row in stores]
    documents = api.get("/api/paperwork", params={"kind": "Scontrino"}).json()["items"]
    assert "Ekom Cart Savona" in [row["issuer"] for row in documents]


def test_renaming_onto_a_name_already_in_use_is_refused(api):
    ekom = by_name(api, "EKOM CART")
    answer = api.patch(f"/api/payees/{ekom['id']}", json={"name": "ipercoop il gabbiano"})
    assert answer.status_code == 422
    assert api.get(f"/api/payees/{ekom['id']}").json()["name"] == "EKOM CART"


def test_the_kind_is_chosen_from_a_closed_list(api):
    ekom = by_name(api, "EKOM CART")

    marked = api.patch(f"/api/payees/{ekom['id']}", json={"kind": "fornitore"})
    assert marked.status_code == 200, marked.text
    assert (marked.json()["payee"]["kind"], marked.json()["payee"]["kind_label"]) == (
        "fornitore", "Fornitore",
    )
    assert api.patch(f"/api/payees/{ekom['id']}", json={"kind": "banca"}).status_code == 422
    assert api.get(f"/api/payees/{ekom['id']}").json()["kind"] == "fornitore"


def test_merging_moves_receipts_and_printed_signs_to_the_payee_that_stays(api):
    receipt(api, store="EKOM CART SRL", day="2026-11-12", items=[line("LATTE PS 1L", 1.70)])
    target = by_name(api, "EKOM CART")
    source = by_name(api, "EKOM CART SRL")

    merged = api.post("/api/payees/merge", json={"source": source["id"], "target": target["id"]})

    assert merged.status_code == 200, merged.text
    assert (merged.json()["receipts"], merged.json()["aliases"]) == (1, 1)
    assert merged.json()["payee"]["id"] == target["id"]
    card = api.get(f"/api/payees/{target['id']}").json()
    assert (len(card["receipts"]), card["spent"]) == (2, "3.49")
    assert sorted(alias["raw_name"] for alias in card["aliases"]) == ["EKOM CART", "EKOM CART SRL"]
    assert api.get(f"/api/payees/{source['id']}").status_code == 404
    assert [row["name"] for row in payees(api)["items"]] == [
        "EKOM CART", "IPERCOOP IL GABBIANO",
    ]
    # Lo scontrino che portava l'altra insegna ora sta sotto lo stesso negozio.
    assert sorted(row["printed_name"] for row in card["receipts"]) == [
        "EKOM CART", "EKOM CART SRL",
    ]


def test_a_payee_is_not_merged_into_itself_and_a_missing_one_is_a_404(api):
    ekom = by_name(api, "EKOM CART")
    assert api.post("/api/payees/merge", json={"source": ekom["id"], "target": ekom["id"]}
                    ).status_code == 422
    assert api.post("/api/payees/merge", json={"source": 9999, "target": ekom["id"]}).status_code == 404
    assert api.patch("/api/payees/9999", json={"name": "Nessuno"}).status_code == 404


def test_the_list_searches_names_and_printed_signs_and_filters_the_kind(api):
    assert [row["name"] for row in payees(api, q="gabbiano")["items"]] == ["IPERCOOP IL GABBIANO"]
    assert [row["name"] for row in payees(api, q="ekom")["items"]] == ["EKOM CART"]
    assert payees(api, kind="fornitore")["items"] == []
    # La ricerca guarda anche l'insegna stampata, che dopo la rinomina non è più il nome.
    ekom = by_name(api, "EKOM CART")
    api.patch(f"/api/payees/{ekom['id']}", json={"name": "Spesa sotto casa"})
    assert [row["name"] for row in payees(api, q="ekom")["items"]] == ["Spesa sotto casa"]


def test_the_list_walks_a_page_at_a_time(api):
    first = payees(api, limit=1)
    second = payees(api, limit=1, offset=1)
    assert (first["total"], second["total"]) == (2, 2)
    assert [row["name"] for row in first["items"]] == ["EKOM CART"]
    assert [row["name"] for row in second["items"]] == ["IPERCOOP IL GABBIANO"]


def test_the_old_receipts_get_their_payee_from_the_migration(tmp_path):
    """Il ledger che esisteva prima della tabella: senza il giro resterebbe senza esercente."""
    from amonhen.db import _backfill_payees

    conn = connect(tmp_path / "old.db")
    initialize(conn)
    conn.execute(
        """INSERT INTO receipt (store_name, purchased_at, subtotal, created_at)
           VALUES ('Conad City', '2026-11-01', '2.00', '2026-11-01T10:00'),
                  ('conad city', '2026-11-02', '3.00', '2026-11-02T10:00')"""
    )
    _backfill_payees(conn)
    _backfill_payees(conn)
    payees_rows = conn.execute("SELECT id, name, kind FROM payee").fetchall()
    assert [(row["name"], row["kind"]) for row in payees_rows] == [("Conad City", "negozio")]
    assert conn.execute("SELECT count(*) FROM payee_alias").fetchone()[0] == 1
    assert conn.execute(
        "SELECT count(*) FROM receipt WHERE payee_id = ?", (payees_rows[0]["id"],)
    ).fetchone()[0] == 2
    conn.close()
