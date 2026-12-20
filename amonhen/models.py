"""Domain types shared by ingest, ledger and reporting."""
import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Literal

AccountType = Literal["real", "virtual", "category"]
TransactionStatus = Literal["BOOK", "PDNG"]
SourceKind = Literal["psd2", "import"]
RecordAction = Literal[
    "inserted", "duplicate", "promoted", "updated", "suppressed", "reimported",
    # A period sync holds a movement that looks like one a file import already
    # wrote under other words, until a person decides; a discarded one stays out.
    "held", "discarded",
]


def parse_decimal(value: str | Decimal | int | float) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def format_decimal(value: Decimal) -> str:
    """Canonical two-decimal text used for storage and hashing."""
    return str(value.quantize(Decimal("0.01")))


@dataclass(frozen=True)
class Account:
    name: str
    type: AccountType
    id: int | None = None
    institution: str | None = None
    iban: str | None = None
    external_uid: str | None = None
    currency: str = "EUR"
    opening_balance: Decimal | None = None
    opening_date: dt.date | None = None


@dataclass(frozen=True)
class Posting:
    account_id: int
    amount: Decimal
    note: str | None = None


@dataclass(frozen=True)
class IncomingTransaction:
    """One transaction as reported by a single source, before it reaches the ledger.

    `amount` is signed from the account holder's perspective: negative means the
    money left the account. The ledger balances it against
    `balancing_account_id`, which is a category account for a spend and the
    transfer clearing account for an internal transfer.
    """

    account_id: int
    date: dt.date
    amount: Decimal
    description: str
    status: TransactionStatus
    source: SourceKind
    balancing_account_id: int
    external_id: str | None = None
    counterparty: str | None = None
    counterparty_account: str | None = None
    currency: str = "EUR"
    raw: dict[str, Any] = field(default_factory=dict)
    source_file: str | None = None


@dataclass(frozen=True)
class ReceiptStore:
    """Who issued the receipt. The name is what a duplicate is recognised by."""

    name: str
    address: str | None = None
    vat_number: str | None = None


@dataclass(frozen=True)
class ReceiptDiscount:
    """A discount printed under a line, negative: society card, customer price, promo.

    `percent` is what the paper wrote when it wrote it (10 for 10%), and `kind`
    says who the discount was for, which is what a person asks first.
    """

    amount: Decimal
    percent: Decimal | None = None
    kind: str = "altro"


@dataclass(frozen=True)
class ReceiptItem:
    """One line of a receipt as printed: the description verbatim, the money in euro.

    `line_total` is what the line cost before the discounts printed under it, and
    the discounts hang on the item because that is where the paper puts them —
    the line above is the one a `SCONTO` belongs to.
    """

    raw_description: str
    line_total: Decimal
    quantity: Decimal = Decimal("1")
    unit_price: Decimal | None = None
    vat_code: str | None = None
    not_for_sale: bool = False
    discounts: tuple[ReceiptDiscount, ...] = ()


@dataclass(frozen=True)
class ReceiptDraft:
    """A receipt the extraction read and the arithmetic has not yet judged."""

    store: ReceiptStore
    subtotal: Decimal
    items: tuple[ReceiptItem, ...]
    total: Decimal | None = None
    purchased_at: str | None = None
    # Quanto del totale è stato pagato con buoni pasto, e quanti buoni erano: il
    # movimento della carta è il resto, e quando i buoni coprono tutto non c'è
    # niente da cercare in banca.
    meal_vouchers: Decimal | None = None
    meal_voucher_count: int | None = None
