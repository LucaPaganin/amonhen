"""Desiderata 5.23: gli esercenti — chi riceve i soldi — e i nomi con cui arrivano.

Un negozio, un fornitore, una persona: la stessa entità con una tipologia. Il
negozio nasce da solo all'import di uno scontrino, dall'insegna stampata in cima;
le altre tipologie si scelgono a mano. L'insegna resta scritta sullo scontrino —
è quello che il foglio diceva — e la tabella degli alias dice a quale esercente
quel testo appartiene, così due grafie della stessa insegna non dividono i totali
in due e rinominare l'esercente non riscrive la prova.
"""
from __future__ import annotations

import sqlite3

from amonhen.core.payees import DEFAULT_KIND, checked_kind, payee_key


class PayeesMixin:
    """One part of `Ledger`: the payees and the printed names that point at them."""

    conn: sqlite3.Connection

    # -- lettura -----------------------------------------------------------

    def payee(self, payee_id: int) -> sqlite3.Row | None:
        """Un esercente, o niente: la scheda sa dire 404."""
        return self.conn.execute(
            "SELECT id, name, kind, created_at FROM payee WHERE id = ?", (payee_id,)
        ).fetchone()

    def payees_page(
        self, *, kind: str = "", query: str = "", limit: int = 20, offset: int = 0,
    ) -> tuple[list[sqlite3.Row], int]:
        """A page of payees, by name, with the filters a person can ask for."""
        where: list[str] = []
        params: list = []
        if kind.strip():
            where.append("kind = ?")
            params.append(checked_kind(kind))
        if query.strip():
            where.append("(lower(name) LIKE lower(?) OR EXISTS ("
                         "SELECT 1 FROM payee_alias a WHERE a.payee_id = payee.id"
                         " AND lower(a.raw_name) LIKE lower(?)))")
            params.extend([f"%{query.strip()}%", f"%{query.strip()}%"])
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        total = self.conn.execute(f"SELECT count(*) FROM payee {clause}", tuple(params)).fetchone()[0]
        rows = self.conn.execute(
            f"""SELECT id, name, kind, created_at FROM payee {clause}
                ORDER BY lower(name), id LIMIT ? OFFSET ?""",
            (*params, limit, offset),
        ).fetchall()
        return rows, int(total)

    def payee_aliases(self, payee_id: int) -> list[sqlite3.Row]:
        """Le insegne stampate che puntano a questo esercente."""
        return self.conn.execute(
            """SELECT key, raw_name, created_at FROM payee_alias
               WHERE payee_id = ? ORDER BY raw_name""",
            (payee_id,),
        ).fetchall()

    def payee_totals(self) -> list[sqlite3.Row]:
        """Ogni scontrino con il suo esercente e il suo subtotale: le somme si fanno in Decimal."""
        return self.conn.execute(
            "SELECT payee_id, subtotal, purchased_at FROM receipt"
        ).fetchall()

    def payee_receipts(self, payee_id: int, *, limit: int = 20, offset: int = 0
                       ) -> tuple[list[sqlite3.Row], int]:
        """Gli scontrini di un esercente, dal più recente, con l'insegna come la stampa il foglio."""
        total = self.conn.execute(
            "SELECT count(*) FROM receipt WHERE payee_id = ?", (payee_id,)
        ).fetchone()[0]
        rows = self.conn.execute(
            """SELECT id, store_name, purchased_at, subtotal, total, payee_id
               FROM receipt WHERE payee_id = ?
               ORDER BY purchased_at DESC, id DESC LIMIT ? OFFSET ?""",
            (payee_id, limit, offset),
        ).fetchall()
        return rows, int(total)

    # -- scrittura ---------------------------------------------------------

    def payee_for_store(self, store_name: str, *, created_at: str) -> int:
        """L'esercente dell'insegna: quello che l'alias già conosce, o uno nuovo di tipo negozio.

        Chiamata dentro l'import di uno scontrino: l'insegna è la verità del foglio,
        l'esercente è la persona a cui quei soldi sono andati. La prima volta nasce,
        con l'insegna come nome e tipo negozio; la seconda volta lo trova.
        """
        raw = store_name.strip()
        if not raw:
            raise ValueError("un'esercente senza nome non si cerca e non si legge")
        key = payee_key(raw)
        found = self.conn.execute(
            """SELECT p.id FROM payee_alias a JOIN payee p ON p.id = a.payee_id
               WHERE a.key = ?""",
            (key,),
        ).fetchone()
        if found is not None:
            return int(found["id"])
        named = self.conn.execute(
            "SELECT id FROM payee WHERE lower(name) = lower(?)", (raw,)
        ).fetchone()
        if named is not None:
            payee_id = int(named["id"])
        else:
            created = self.conn.execute(
                "INSERT INTO payee (name, kind, created_at) VALUES (?, ?, ?)",
                (raw, DEFAULT_KIND, created_at),
            )
            payee_id = int(created.lastrowid or 0)
        self.conn.execute(
            """INSERT OR IGNORE INTO payee_alias (key, raw_name, payee_id, created_at)
               VALUES (?, ?, ?, ?)""",
            (key, raw, payee_id, created_at),
        )
        return payee_id

    def rename_payee(self, payee_id: int, name: str) -> None:
        """L'etichetta cambia; l'insegna stampata resta quella dello scontrino."""
        if self.payee(payee_id) is None:
            raise KeyError(f"esercente {payee_id} inesistente")
        clean = " ".join(name.split())
        if not clean:
            raise ValueError("un esercente senza nome non si cerca e non si legge")
        other = self.conn.execute(
            "SELECT id FROM payee WHERE lower(name) = lower(?) AND id != ?",
            (clean, payee_id),
        ).fetchone()
        if other is not None:
            raise ValueError(
                f"esiste già un esercente «{clean}»: due nomi uguali sono un'unione, non una rinomina"
            )
        with self.conn:
            self.conn.execute("UPDATE payee SET name = ? WHERE id = ?", (clean, payee_id))

    def set_payee_kind(self, payee_id: int, kind: str) -> None:
        """La tipologia di un esercente: negozio, fornitore, persona, ente o altro."""
        if self.payee(payee_id) is None:
            raise KeyError(f"esercente {payee_id} inesistente")
        clean = checked_kind(kind)
        with self.conn:
            self.conn.execute("UPDATE payee SET kind = ? WHERE id = ?", (clean, payee_id))

    def merge_payees(self, source_id: int, target_id: int) -> dict:
        """Due esercenti in uno: scontrini e insegne passano a quello che resta.

        Il nome e la tipologia del bersaglio restano quelli scritti da una persona;
        l'insegna stampata sugli scontrini non si tocca.
        """
        if source_id == target_id:
            raise ValueError("un esercente non si unisce a se stesso")
        for payee_id in (source_id, target_id):
            if self.payee(payee_id) is None:
                raise KeyError(f"esercente {payee_id} inesistente")
        with self.conn:
            aliases = self.conn.execute(
                "UPDATE payee_alias SET payee_id = ? WHERE payee_id = ?",
                (target_id, source_id),
            ).rowcount
            receipts = self.conn.execute(
                "UPDATE receipt SET payee_id = ? WHERE payee_id = ?",
                (target_id, source_id),
            ).rowcount
            self.conn.execute("DELETE FROM payee WHERE id = ?", (source_id,))
        return {"aliases": aliases, "receipts": receipts}
