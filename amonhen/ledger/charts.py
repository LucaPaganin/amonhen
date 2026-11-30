"""I grafici salvati (desiderata 5.21): un nome e la lente che li ha costruiti.

Una vista non è un numero calcolato: è la richiesta — metrica, raggruppamento,
granularità, periodo, filtri — scritta sotto un nome. Riaprirla ricalcola le
cifre sul ledger di oggi, così una vista vecchia mostra i dati di oggi e non
quelli del giorno in cui è stata salvata. Togliere il grafico non tocca il
ledger: la tabella è solo la lista dei nomi.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3

# Un nome è ciò che si legge in una lista: lungo quanto una riga, non un tema.
MAX_NAME = 60


class ChartsMixin:
    """The saved charts, part of `Ledger` like every other sub-domain."""

    def chart_views(self) -> list[sqlite3.Row]:
        """Every saved view, the one saved last first."""
        return list(
            self.conn.execute(
                "SELECT * FROM chart_views ORDER BY created_at DESC, id DESC"
            )
        )

    def save_chart_view(self, name: str, spec: dict) -> tuple[sqlite3.Row, bool]:
        """Salva la lente sotto un nome. Stesso nome: la vista è quella nuova.

        Restituisce la riga e se un'altra vista con quel nome è stata sostituita.
        """
        cleaned = name.strip()
        if not cleaned:
            raise ValueError("a view needs a name")
        if len(cleaned) > MAX_NAME:
            raise ValueError(f"a view name is at most {MAX_NAME} characters")
        now = dt.datetime.now(dt.UTC).isoformat()
        with self.conn:
            existing = self.conn.execute(
                "SELECT id FROM chart_views WHERE name = ?", (cleaned,)
            ).fetchone()
            self.conn.execute(
                """INSERT INTO chart_views (name, spec, created_at) VALUES (?, ?, ?)
                   ON CONFLICT(name) DO UPDATE SET spec = excluded.spec,
                                                   created_at = excluded.created_at""",
                (cleaned, json.dumps(spec), now),
            )
        row = self.conn.execute(
            "SELECT * FROM chart_views WHERE name = ?", (cleaned,)
        ).fetchone()
        return row, existing is not None

    def delete_chart_view(self, view_id: int) -> str:
        """Toglie una vista e restituisce il suo nome. KeyError se non c'è."""
        row = self.conn.execute(
            "SELECT name FROM chart_views WHERE id = ?", (view_id,)
        ).fetchone()
        if row is None:
            raise KeyError(f"chart view {view_id} not found")
        with self.conn:
            self.conn.execute("DELETE FROM chart_views WHERE id = ?", (view_id,))
        return row["name"]

    def chart_view_spec(self, row: sqlite3.Row) -> dict:
        """La lente scritta in una riga, di nuovo un dizionario."""
        return json.loads(row["spec"])
