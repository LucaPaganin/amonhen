"""I grafici su misura (desiderata 5.21): serie, filtri, viste salvate.

L'aritmetica non è nuova — sono le stesse postings di categoria di burn e budget,
la stessa query delle entrate, la stessa serie dei saldi — quindi i test
confrontano il grafico con le funzioni che già rispondono a quelle domande, e
guardano le cose che solo il grafico aggiunge: i bucket, i filtri, il taglio
delle serie e le viste.
"""
import datetime as dt
import json
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from amonhen.api import create_app
from amonhen.db import connect
from amonhen.ledger import Ledger
from amonhen.metrics import LedgerScope, monthly_flows
from amonhen.models import Account, IncomingTransaction
from amonhen.services import charts


def make_txn(ledger, account_id, date, amount, description, balancing=None):
    return IncomingTransaction(
        account_id=account_id,
        date=dt.date.fromisoformat(date),
        amount=Decimal(amount),
        description=description,
        status="BOOK",
        source="import",
        balancing_account_id=balancing or ledger.uncategorized(),
        raw={},
    )


def record(ledger, account_id, date, amount, description, balancing=None) -> int:
    return ledger.record(make_txn(ledger, account_id, date, amount, description, balancing))[0]


def setup(ledger):
    """Due conti reali, due categorie di spesa e una di entrata."""
    revolut = ledger.ensure_account(Account(name="Revolut", type="real"))
    fineco = ledger.ensure_account(Account(name="Fineco", type="real"))
    casa = ledger.ensure_account(Account(name="Casa", type="category"))
    cibo = ledger.ensure_account(Account(name="Cibo", type="category"))
    stipendio = ledger.ensure_account(Account(name="Stipendio", type="category"))
    # Money in on an income category is income, not a refund (sezione 5.6).
    ledger.set_category_flag(stipendio, "income", True)
    return revolut, fineco, casa, cibo, stipendio


def chart(ledger, **kwargs):
    today = kwargs.pop("today", dt.date(2026, 11, 30))
    return charts.build(
        ledger,
        start=kwargs.pop("start", dt.date(2026, 9, 1)),
        end=kwargs.pop("end", today),
        today=today,
        **kwargs,
    )


def values(chart_payload, name):
    return [None if value is None else Decimal(value) for value in next(
        series["values"] for series in chart_payload["series"] if series["name"] == name
    )]


def test_the_months_add_up_to_what_the_dashboard_says(ledger):
    """Il grafico delle spese non può dire un numero diverso dal cruscotto."""
    revolut, fineco, casa, cibo, _ = setup(ledger)
    record(ledger, revolut, "2026-09-10", "-120.00", "Spesa casa", casa)
    record(ledger, revolut, "2026-10-02", "-80.00", "Spesa cibo", cibo)
    record(ledger, fineco, "2026-10-20", "-45.50", "Spesa casa", casa)
    # Un rimborso abbassa la categoria nel mese in cui arriva.
    record(ledger, fineco, "2026-10-25", "5.50", "Reso", casa)

    payload = chart(ledger, metric="spending", grouping="total", granularity="month")

    assert payload["buckets"] == ["2026-09", "2026-10", "2026-11"]
    assert values(payload, "") == [Decimal("120.00"), Decimal("120.00"), Decimal("0.00")]

    flows = monthly_flows(ledger, dt.date(2026, 9, 1), dt.date(2026, 11, 30))
    assert [flow.expenses for flow in flows] == values(payload, "")


def test_spending_by_category_and_by_account_name_the_same_money(ledger):
    revolut, fineco, casa, cibo, _ = setup(ledger)
    record(ledger, revolut, "2026-10-02", "-80.00", "Spesa cibo", cibo)
    record(ledger, fineco, "2026-10-20", "-45.50", "Spesa casa", casa)

    by_category = chart(ledger, metric="spending", grouping="category", granularity="month")
    by_account = chart(ledger, metric="spending", grouping="account", granularity="month")

    assert {series["name"] for series in by_category["series"]} == {"Cibo", "Casa"}
    assert {series["name"] for series in by_account["series"]} == {"Fineco", "Revolut"}
    # Le spese si leggono positive, come la colonna «Uscite» del cruscotto.
    assert sum(Decimal(series["total"]) for series in by_category["series"]) == Decimal("125.50")
    assert sum(Decimal(series["total"]) for series in by_account["series"]) == Decimal("125.50")


def test_income_leaves_transfers_and_refunds_out(ledger):
    revolut, fineco, casa, cibo, stipendio = setup(ledger)
    record(ledger, revolut, "2026-10-01", "2000.00", "Stipendio", stipendio)
    record(ledger, revolut, "2026-10-03", "30.00", "Rimborso", casa)
    record(ledger, revolut, "2026-10-04", "-300.00", "Verso deposito")
    ledger.mark_passthrough(3, "Deposito")

    payload = chart(ledger, metric="income", grouping="account", granularity="month")

    # Il primo bucket è ottobre: prima del primo movimento non si disegna niente.
    assert payload["buckets"] == ["2026-10", "2026-11"]
    assert values(payload, "Revolut")[0] == Decimal("2000.00")
    assert payload["series"][0]["total"] == "2000.00"


def test_net_is_income_minus_spending(ledger):
    revolut, _, casa, _, stipendio = setup(ledger)
    record(ledger, revolut, "2026-10-01", "1000.00", "Stipendio", stipendio)
    record(ledger, revolut, "2026-10-02", "-250.00", "Spesa", casa)

    payload = chart(ledger, metric="net", grouping="total", granularity="month")

    assert values(payload, "")[0] == Decimal("750.00")


def test_the_period_closes_at_the_first_movement_and_at_today(ledger):
    """Un mese che il ledger non copre non si disegna come uno vuoto."""
    revolut, _, casa, _, _ = setup(ledger)
    record(ledger, revolut, "2026-10-02", "-250.00", "Spesa", casa)

    payload = chart(
        ledger,
        metric="spending",
        grouping="total",
        granularity="month",
        start=dt.date(2026, 1, 1),
        today=dt.date(2026, 11, 30),
    )

    assert payload["buckets"] == ["2026-10", "2026-11"]
    assert payload["covered"]["first"] == "2026-10-02"


def test_a_week_and_a_day_are_buckets_of_their_own(ledger):
    revolut, _, casa, _, _ = setup(ledger)
    record(ledger, revolut, "2026-11-02", "-10.00", "Lunedì", casa)
    record(ledger, revolut, "2026-11-04", "-5.00", "Mercoledì", casa)

    weekly = chart(
        ledger, metric="spending", grouping="total", granularity="week",
        start=dt.date(2026, 11, 1), today=dt.date(2026, 11, 30),
    )
    daily = chart(
        ledger, metric="spending", grouping="total", granularity="day",
        start=dt.date(2026, 11, 1), today=dt.date(2026, 11, 30),
    )

    # La settimana comincia il lunedì: due spese dello stesso periodo, un bucket.
    assert weekly["buckets"] == ["2026-11-02", "2026-11-09", "2026-11-16", "2026-11-23", "2026-11-30"]
    assert values(weekly, "")[0] == Decimal("15.00")
    assert values(daily, "")[0] == Decimal("10.00")
    assert values(daily, "")[2] == Decimal("5.00")


def test_the_filters_narrow_only_what_they_are_about(ledger):
    revolut, fineco, casa, cibo, stipendio = setup(ledger)
    record(ledger, revolut, "2026-10-02", "-80.00", "Spesa cibo", cibo)
    record(ledger, fineco, "2026-10-02", "-20.00", "Spesa cibo", cibo)
    record(ledger, fineco, "2026-10-03", "1000.00", "Stipendio", stipendio)

    only_revolut = chart(
        ledger, metric="spending", grouping="total", granularity="month",
        scope=LedgerScope(accounts=("Revolut",)),
    )
    only_cibo = chart(
        ledger, metric="spending", grouping="total", granularity="month",
        scope=LedgerScope(categories=("Cibo",)),
    )
    income_one_account = chart(
        ledger, metric="income", grouping="total", granularity="month",
        scope=LedgerScope(accounts=("Fineco",), categories=("Cibo",)),
    )

    assert only_revolut["series"][0]["total"] == "80.00"
    assert only_cibo["series"][0]["total"] == "100.00"
    # Una categoria non restringe il denaro che entra.
    assert income_one_account["series"][0]["total"] == "1000.00"


def test_a_movement_with_two_tags_counts_in_both_and_the_response_says_so(ledger):
    revolut, _, casa, _, _ = setup(ledger)
    transaction = record(ledger, revolut, "2026-10-02", "-80.00", "Spesa", casa)
    ledger.set_tags(transaction, ["Elettrodomestici", "Casa nuova"])
    record(ledger, revolut, "2026-10-03", "-10.00", "Senza tag", casa)

    by_tag = chart(ledger, metric="spending", grouping="tag", granularity="month")

    assert by_tag["overlapping"] is True
    assert {series["name"] for series in by_tag["series"]} == {
        "Casa nuova", "Elettrodomestici", "Senza tag",
    }
    assert values(by_tag, "Senza tag")[0] == Decimal("10.00")


def test_more_than_eight_series_become_altre(ledger):
    revolut, _, _, _, _ = setup(ledger)
    for index in range(10):
        category = ledger.ensure_account(Account(name=f"Categoria {index}", type="category"))
        record(ledger, revolut, "2026-10-02", f"-{index + 1}.00", f"Spesa {index}", category)

    payload = chart(ledger, metric="spending", grouping="category", granularity="month")

    assert len(payload["series"]) == 9
    assert payload["series"][-1]["name"] == "Altre 2"
    assert payload["collapsed"] == 2
    # Le due più piccole: 1,00 e 2,00.
    assert payload["series"][-1]["total"] == "3.00"


def test_liquidity_is_the_observed_balance_and_not_a_reconstruction(ledger):
    revolut, fineco, _, _, _ = setup(ledger)
    ledger.record_declared_balance(revolut, dt.date(2026, 10, 31), Decimal("500.00"), "manual")
    ledger.record_declared_balance(revolut, dt.date(2026, 11, 20), Decimal("700.00"), "manual")
    ledger.record_declared_balance(fineco, dt.date(2026, 10, 31), Decimal("100.00"), "manual")

    payload = chart(
        ledger, metric="liquidity", grouping="total", granularity="month",
        start=dt.date(2026, 9, 1), today=dt.date(2026, 11, 30),
    )

    # Settembre non è osservato: un vuoto, non zero.
    assert values(payload, "") == [None, Decimal("600.00"), Decimal("800.00")]
    assert payload["covered"]["first"] == "2026-10-31"
    # Un saldo non si somma: la cifra accanto è l'ultimo osservato.
    assert payload["series"][0]["total"] == "800.00"


def test_a_period_with_nothing_in_it_is_a_line_at_zero(ledger):
    """Un mese senza movimenti è zero, non un grafico senza serie."""
    revolut, _, casa, _, _ = setup(ledger)
    record(ledger, revolut, "2026-10-02", "-80.00", "Spesa", casa)

    payload = chart(
        ledger, metric="spending", grouping="total", granularity="month",
        start=dt.date(2026, 9, 1), end=dt.date(2026, 9, 30), today=dt.date(2026, 11, 30),
    )

    # Il ledger comincia a ottobre: settembre non esiste, e non si inventa.
    assert payload["buckets"] == []
    assert payload["series"][0]["values"] == []

    payload = chart(
        ledger, metric="spending", grouping="total", granularity="month",
        start=dt.date(2026, 9, 1), today=dt.date(2026, 11, 30),
    )
    assert payload["buckets"] == ["2026-10", "2026-11"]
    assert payload["series"][0]["values"] == ["80.00", "0.00"]


def test_a_grouping_that_does_not_describe_the_metric_is_refused(ledger):
    with pytest.raises(ValueError, match="cannot be grouped"):
        chart(ledger, metric="income", grouping="category", granularity="month")
    with pytest.raises(ValueError, match="unknown metric"):
        chart(ledger, metric="spese", grouping="total", granularity="month")
    with pytest.raises(ValueError, match="unknown granularity"):
        chart(ledger, metric="spending", grouping="total", granularity="trimestre")


def test_a_view_keeps_the_lens_and_reopening_it_reads_today(ledger):
    revolut, _, casa, _, _ = setup(ledger)
    record(ledger, revolut, "2026-10-02", "-80.00", "Spesa", casa)
    spec = {
        "metric": "spending", "grouping": "category", "granularity": "month",
        "from": "2026-09-01", "to": "2026-10-31",
        "accounts": [], "categories": [], "tags": [],
    }

    row, replaced = ledger.save_chart_view("Casa mese per mese", spec)
    assert replaced is False
    assert ledger.chart_view_spec(row) == spec

    # Salvare di nuovo lo stesso nome sostituisce la lente, non ne aggiunge una.
    row, replaced = ledger.save_chart_view(
        "Casa mese per mese", {**spec, "granularity": "week"}
    )
    assert replaced is True
    assert ledger.chart_view_spec(row)["granularity"] == "week"
    assert len(ledger.chart_views()) == 1

    assert ledger.delete_chart_view(row["id"]) == "Casa mese per mese"
    assert ledger.chart_views() == []
    with pytest.raises(KeyError):
        ledger.delete_chart_view(row["id"])


def test_the_api_draws_and_saves(tmp_path):
    config = tmp_path / "accounts.json"
    config.write_text(
        json.dumps(
            {
                "application_id": "app-under-test",
                "pem_path": "private.pem",
                "redirect_url": "http://localhost:8000/callback",
                "account_holder_name": "",
                "accounts": [],
            }
        ),
        encoding="utf-8",
    )
    db_path = tmp_path / "ledger.db"
    client = TestClient(create_app(db_path, web_dist=tmp_path / "missing", config_path=config))
    conn = connect(db_path)
    ledger = Ledger(conn)
    revolut, _, casa, _, _ = setup(ledger)
    record(ledger, revolut, "2026-10-02", "-80.00", "Spesa", casa)
    conn.close()

    drawn = client.get(
        "/api/charts",
        params={
            "metric": "spending", "grouping": "category", "granularity": "month",
            "from": "2026-10-01", "to": "2026-10-31",
        },
    )
    assert drawn.status_code == 200, drawn.text
    assert drawn.json()["series"][0]["name"] == "Casa"
    assert drawn.json()["period"]["text"] == "dal 01/10/2026 al 31/10/2026"

    bad = client.get("/api/charts", params={"metric": "income", "grouping": "category"})
    assert bad.status_code == 422, bad.text

    saved = client.post(
        "/api/charts/views",
        json={
            "name": "Casa",
            "spec": {
                "metric": "spending", "grouping": "category", "granularity": "month",
                "from": "2026-10-01", "to": "2026-10-31",
                "accounts": [], "categories": [], "tags": [],
            },
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["replaced"] is False
    assert client.get("/api/charts/views").json()[0]["name"] == "Casa"

    # Una vista illeggibile si rifiuta al salvataggio, non si scopre riaprendola.
    broken = client.post(
        "/api/charts/views",
        json={
            "name": "Rotta",
            "spec": {
                "metric": "spending", "grouping": "total", "granularity": "mese",
                "from": "2026-10-01", "to": "2026-10-31",
            },
        },
    )
    assert broken.status_code == 422, broken.text

    view_id = saved.json()["view"]["id"]
    assert client.delete(f"/api/charts/views/{view_id}").status_code == 200
    assert client.delete(f"/api/charts/views/{view_id}").status_code == 404
    client.close()
