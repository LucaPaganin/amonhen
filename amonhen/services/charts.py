"""Desiderata 5.21: grafici su misura, con i filtri e la granularità scelti.

Una serie sola alla volta, letta dal ledger e sommata qui — in `Decimal`, sulle
righe, come ogni altra cifra dell'app: gli importi sono testo al centesimo e una
somma in virgola mobile su centinaia di righe sbaglia l'ultimo centesimo.

Le quattro metriche non inventano aritmetica nuova:

- **spese** sono le stesse postings di categoria da cui nascono burn, budget e
  statistiche (`SPENDING_SQL`): al netto dei rimborsi, con i contributi che
  abbassano le uscite come in ogni grafico (sezione 5.6);
- **entrate** è il denaro entrato nei conti reali, senza le gambe di un
  giroconto e senza i rimborsi, la stessa query del grafico entrate e uscite;
- **netto** è entrate meno spese dello stesso periodo;
- **liquidità** è l'ultimo saldo osservato dei conti reali: non una
  ricostruzione, e i bucket prima della prima osservazione restano vuoti.

Un raggruppamento non è una partizione quando raggruppa per tag: un movimento
con due tag conta in entrambi, ed è dichiarato nella risposta. Le serie sono al
massimo otto: le altre si sommano in una riga «Altre», perché un grafico con
trenta linee non si legge.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from amonhen.ledger import Ledger
from amonhen.ledger.definitions import SPENDING_SQL
from amonhen.metrics import LedgerScope, net_worth_series
from amonhen.models import parse_decimal
from amonhen.settings import UNCATEGORIZED

METRICS = ("spending", "income", "net", "liquidity")
GROUPINGS = ("total", "category", "account", "tag")
GRANULARITIES = ("day", "week", "month")

# Quali lenti ha senso accostare a una metrica: una categoria non descrive il
# denaro che entra, e il netto non si divide per categoria perché le entrate non
# ne hanno una.
ALLOWED_GROUPINGS: dict[str, tuple[str, ...]] = {
    "spending": ("total", "category", "account", "tag"),
    "income": ("total", "account"),
    "net": ("total",),
    "liquidity": ("total",),
}

# Quante linee disegna un grafico; il resto si somma nell'ultima.
MAX_SERIES = 8


def build(
    ledger: Ledger,
    *,
    metric: str,
    grouping: str,
    granularity: str,
    start: dt.date,
    end: dt.date,
    scope: LedgerScope = LedgerScope(),
    today: dt.date | None = None,
) -> dict:
    """One chart: the buckets, the series, and what the server actually read."""
    _refuse_unknown(metric, grouping, granularity)
    today = today or dt.date.today()
    end = min(end, today)
    if start > end:
        raise ValueError("the period starts after it ends")

    first = _first_day(ledger)
    readings, covered = _readings(ledger, metric, grouping, granularity, start, end, scope)
    # Da dove cominciano davvero i dati: la liquidità lo sa dalle osservazioni,
    # le altre metriche dal primo movimento.
    covered = covered or first
    keys = _keys(start, end, granularity, first)
    # Una liquidità non osservata è un vuoto vero; un mese senza movimenti è zero.
    missing = None if metric == "liquidity" else Decimal("0.00")

    collapsed = 0
    if grouping == "total":
        # Un periodo senza niente è una linea a zero, non un grafico vuoto.
        values = {
            name: [bucket.get(key, missing) for key in keys]
            for name, bucket in (readings or {"": {}}).items()
        }
    else:
        values, collapsed = _collapse(readings, keys, missing)

    return {
        "metric": metric,
        "grouping": grouping,
        "granularity": granularity,
        "period": {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "days": (end - start).days + 1,
            "text": f"dal {_italian(start)} al {_italian(end)}",
        },
        "applied": {
            "accounts": list(scope.accounts),
            "categories": list(scope.categories),
            "tags": list(scope.tags),
        },
        "buckets": keys,
        # Prime osservazioni: quando il ledger comincia dopo l'inizio chiesto, il
        # grafico non finge che prima ci fosse zero.
        "covered": {"first": covered.isoformat() if covered else None},
        "series": [
            {
                "name": name,
                "values": [None if value is None else _money(value) for value in values[name]],
                # Un saldo non si somma: la cifra accanto a una curva di liquidità
                # è l'ultima osservata, o direbbe quanto vale il conto due volte.
                "total": _money(_total_of(metric, values[name])),
            }
            for name in values
        ],
        "collapsed": collapsed,
        # Un tag non è una partizione: due tag sullo stesso movimento contano in due serie.
        "overlapping": grouping == "tag",
    }


def _total_of(metric: str, values: list[Decimal | None]) -> Decimal:
    """The one figure printed beside a series: a sum, or the last balance seen."""
    observed = [value for value in values if value is not None]
    if not observed:
        return Decimal("0.00")
    if metric == "liquidity":
        return observed[-1]
    return sum(observed, Decimal("0.00"))


def check_spec(spec: dict) -> None:
    """Una lente salvata si può riaprire: la stessa validazione del disegno.

    Controlla i tre enum e i filtri, senza leggere il ledger: una vista che
    nomina una metrica inesistente è un nome che mente, e si rifiuta al salvataggio.
    """
    metric = spec.get("metric")
    grouping = spec.get("grouping")
    granularity = spec.get("granularity")
    if not all(isinstance(value, str) for value in (metric, grouping, granularity)):
        raise ValueError("a view needs a metric, a grouping and a granularity")
    _refuse_unknown(metric, grouping, granularity)
    for key in ("accounts", "categories", "tags"):
        names = spec.get(key, [])
        if not isinstance(names, list) or any(not isinstance(name, str) for name in names):
            raise ValueError(f"the view's {key} must be a list of names")


def _refuse_unknown(metric: str, grouping: str, granularity: str) -> None:
    if metric not in METRICS:
        raise ValueError(f"unknown metric {metric!r}: one of {', '.join(METRICS)}")
    if granularity not in GRANULARITIES:
        raise ValueError(f"unknown granularity {granularity!r}: one of {', '.join(GRANULARITIES)}")
    if grouping not in GROUPINGS:
        raise ValueError(f"unknown grouping {grouping!r}: one of {', '.join(GROUPINGS)}")
    if grouping not in ALLOWED_GROUPINGS[metric]:
        raise ValueError(f"{metric!r} cannot be grouped by {grouping!r}")


def _first_day(ledger: Ledger) -> dt.date | None:
    row = ledger.conn.execute("SELECT MIN(date) AS first FROM transactions").fetchone()
    return dt.date.fromisoformat(row["first"]) if row["first"] else None


def _readings(
    ledger: Ledger,
    metric: str,
    grouping: str,
    granularity: str,
    start: dt.date,
    end: dt.date,
    scope: LedgerScope,
) -> tuple[dict[str, dict[str, Decimal]], dt.date | None]:
    """Per series and per bucket, what was measured — already summed."""
    if metric == "liquidity":
        return _liquidity(ledger, granularity, start, end, scope)
    spending = _spending(ledger, grouping, granularity, start, end, scope)
    if metric == "spending":
        return spending, None
    income = _income(ledger, grouping, granularity, start, end, scope)
    if metric == "income":
        return income, None
    # Netto: una serie sola, entrate meno spese, bucket per bucket.
    return _net(spending, income), None


def _spending(
    ledger: Ledger,
    grouping: str,
    granularity: str,
    start: dt.date,
    end: dt.date,
    scope: LedgerScope,
) -> dict[str, dict[str, Decimal]]:
    """Le spese, raggruppate come chiede la lente scelta.

    La controparte reale è quella su cui il movimento siede (`t.account_id`): un
    conto paga, e la categoria non ha un conto proprio.
    """
    sql = f"""
        SELECT t.id AS id, t.date AS date, p.amount AS amount,
               a.name AS category, payer.name AS payer
        FROM postings p
        JOIN transactions t ON t.id = p.transaction_id
        JOIN accounts a ON a.id = p.account_id
        JOIN accounts payer ON payer.id = t.account_id
        WHERE a.type = 'category' AND t.status = 'BOOK'
          AND {SPENDING_SQL}
          AND t.date >= ? AND t.date <= ?
    """
    params: list[object] = [start.isoformat(), end.isoformat()]
    if scope.accounts:
        sql += f" AND payer.name IN ({_placeholders(scope.accounts)})"
        params += list(scope.accounts)
    if scope.categories:
        sql += f" AND a.name IN ({_placeholders(scope.categories)})"
        params += list(scope.categories)
    if scope.tags:
        sql += (
            " AND EXISTS (SELECT 1 FROM transaction_tags st JOIN tags sg ON sg.id = st.tag_id"
            f" WHERE st.transaction_id = t.id AND sg.name IN ({_placeholders(scope.tags)}))"
        )
        params += list(scope.tags)

    tags = _tags_by_transaction(ledger) if grouping == "tag" else {}
    readings: dict[str, dict[str, Decimal]] = {}
    for row in ledger.conn.execute(sql, params):
        key = _bucket_key(dt.date.fromisoformat(row["date"]), granularity)
        amount = parse_decimal(row["amount"])
        for name in _group_names(row, grouping, tags):
            bucket = readings.setdefault(name, {})
            bucket[key] = bucket.get(key, Decimal("0.00")) + amount
    return readings


def _income(
    ledger: Ledger,
    grouping: str,
    granularity: str,
    start: dt.date,
    end: dt.date,
    scope: LedgerScope,
) -> dict[str, dict[str, Decimal]]:
    """Il denaro entrato nei conti reali: senza giroconti e senza rimborsi."""
    sql = f"""
        SELECT t.id AS id, t.date AS date, t.amount AS amount, a.name AS account
        FROM transactions t
        JOIN accounts a ON a.id = t.account_id
        WHERE a.type = 'real' AND t.status = 'BOOK'
          AND CAST(t.amount AS REAL) > 0
          AND t.date >= ? AND t.date <= ?
          AND NOT EXISTS (
              SELECT 1 FROM postings p JOIN accounts v ON v.id = p.account_id
              WHERE p.transaction_id = t.id AND v.type = 'virtual'
          )
          AND NOT EXISTS (
              SELECT 1 FROM postings p JOIN accounts c ON c.id = p.account_id
              WHERE p.transaction_id = t.id AND c.type = 'category'
                AND c.income = 0 AND c.name <> '{UNCATEGORIZED}'
          )
    """
    params: list[object] = [start.isoformat(), end.isoformat()]
    if scope.accounts:
        sql += f" AND a.name IN ({_placeholders(scope.accounts)})"
        params += list(scope.accounts)

    readings: dict[str, dict[str, Decimal]] = {}
    for row in ledger.conn.execute(sql, params):
        key = _bucket_key(dt.date.fromisoformat(row["date"]), granularity)
        name = row["account"] if grouping == "account" else ""
        bucket = readings.setdefault(name, {})
        bucket[key] = bucket.get(key, Decimal("0.00")) + parse_decimal(row["amount"])
    return readings


def _net(
    spending: dict[str, dict[str, Decimal]], income: dict[str, dict[str, Decimal]]
) -> dict[str, dict[str, Decimal]]:
    """Entrate meno spese, una serie sola: le due lenti non si sommano."""
    keys: set[str] = set()
    for bucket in [*spending.values(), *income.values()]:
        keys |= bucket.keys()
    readings: dict[str, Decimal] = {}
    for key in keys:
        taken = sum((bucket.get(key, Decimal("0.00")) for bucket in income.values()), Decimal("0.00"))
        spent = sum((bucket.get(key, Decimal("0.00")) for bucket in spending.values()), Decimal("0.00"))
        # Le spese si leggono positive, come la colonna «Uscite» del cruscotto.
        readings[key] = taken - spent
    return {"": readings}


def _liquidity(
    ledger: Ledger,
    granularity: str,
    start: dt.date,
    end: dt.date,
    scope: LedgerScope,
) -> tuple[dict[str, dict[str, Decimal]], dt.date | None]:
    """L'ultimo saldo osservato in ogni bucket, portato avanti: è un saldo, non un flusso."""
    points = net_worth_series(ledger, scope=scope)
    if not points:
        return {}, None
    readings: dict[str, Decimal] = {}
    current = None
    index = 0
    for key in _keys(start, end, granularity, None):
        bounds = _bucket_bounds(key, granularity)
        while index < len(points) and points[index].date <= bounds[1]:
            current = points[index].total
            index += 1
        if current is not None and bounds[1] >= points[0].date:
            readings[key] = current
    return {"": readings}, points[0].date


def _group_names(row, grouping: str, tags: dict[int, list[str]]) -> list[str]:
    if grouping == "category":
        return [row["category"]]
    if grouping == "account":
        return [row["payer"]]
    if grouping == "tag":
        # Un movimento senza tag resta nel grafico, in una riga che lo dice.
        return tags.get(row["id"]) or ["Senza tag"]
    return [""]


def _tags_by_transaction(ledger: Ledger) -> dict[int, list[str]]:
    tags: dict[int, list[str]] = {}
    for row in ledger.conn.execute(
        "SELECT tt.transaction_id AS transaction_id, tg.name AS name"
        " FROM transaction_tags tt JOIN tags tg ON tg.id = tt.tag_id ORDER BY tg.name"
    ):
        tags.setdefault(row["transaction_id"], []).append(row["name"])
    return tags


def _collapse(
    series: dict[str, dict[str, Decimal]], keys: list[str], missing: Decimal | None
) -> tuple[dict[str, list[Decimal | None]], int]:
    """Le otto serie più pesanti, e la somma delle altre in una riga sola."""
    ordered = sorted(
        series.items(),
        key=lambda item: (-abs(sum(item[1].values(), Decimal("0.00"))), item[0]),
    )
    kept = ordered[:MAX_SERIES]
    rest = ordered[MAX_SERIES:]
    values: dict[str, list[Decimal | None]] = {
        name: [bucket.get(key, missing) for key in keys] for name, bucket in kept
    }
    if rest:
        merged: list[Decimal | None] = [
            sum((bucket.get(key, Decimal("0.00")) for _, bucket in rest), Decimal("0.00"))
            for key in keys
        ]
        values[f"Altre {len(rest)}"] = merged
    return values, len(rest)


def _keys(start: dt.date, end: dt.date, granularity: str, first: dt.date | None) -> list[str]:
    """I bucket del periodo, dal primo giorno che il ledger copre."""
    if first is not None and first > end:
        return []
    begin = max(start, first) if first is not None else start
    keys: list[str] = []
    day = _bucket_start(begin, granularity)
    while day <= end:
        keys.append(_bucket_key(day, granularity))
        day = _step(day, granularity)
    return keys


def _step(day: dt.date, granularity: str) -> dt.date:
    if granularity == "month":
        return _add_months(day, 1)
    if granularity == "week":
        return day + dt.timedelta(days=7)
    return day + dt.timedelta(days=1)


def _bucket_key(day: dt.date, granularity: str) -> str:
    if granularity == "month":
        return f"{day.year:04d}-{day.month:02d}"
    if granularity == "week":
        return (day - dt.timedelta(days=day.weekday())).isoformat()
    return day.isoformat()


def _bucket_start(day: dt.date, granularity: str) -> dt.date:
    if granularity == "month":
        return day.replace(day=1)
    if granularity == "week":
        return day - dt.timedelta(days=day.weekday())
    return day


def _bucket_bounds(key: str, granularity: str) -> tuple[dt.date, dt.date]:
    if granularity == "month":
        year, month = int(key[:4]), int(key[5:7])
        return dt.date(year, month, 1), _add_months(dt.date(year, month, 1), 1) - dt.timedelta(days=1)
    start = dt.date.fromisoformat(key)
    return start, start + dt.timedelta(days=6 if granularity == "week" else 0)


def _add_months(day: dt.date, months: int) -> dt.date:
    index = day.year * 12 + (day.month - 1) + months
    return dt.date(index // 12, index % 12 + 1, 1)


def _placeholders(names: tuple[str, ...]) -> str:
    return ", ".join("?" for _ in names)


def _money(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.01")))


def _italian(day: dt.date) -> str:
    return day.strftime("%d/%m/%Y")
