"""Desiderata 5.23, pure: chi riceve i soldi, e di che tipo è.

Un esercente è una persona o un'azienda a cui i soldi sono andati: un negozio, un
fornitore, una persona, un ente. Il negozio è il caso che nasce da solo, perché è
l'insegna stampata in cima a uno scontrino; gli altri tipi si scelgono a mano. La
tipologia è un elenco chiuso: un tipo inventato non lo capirebbe nessuna regola.
"""
from __future__ import annotations

# L'elenco chiuso dei tipi, e come si leggono a schermo.
KIND_LABELS = {
    "negozio": "Negozio",
    "fornitore": "Fornitore",
    "persona": "Persona",
    "ente": "Ente",
    "altro": "Altro",
}
PAYEE_KINDS = tuple(KIND_LABELS)
DEFAULT_KIND = "negozio"


def checked_kind(kind: str) -> str:
    """Il tipo come sta scritto nell'elenco, o un errore che dice quali esistono."""
    clean = kind.strip().lower()
    if clean not in KIND_LABELS:
        raise ValueError(
            f"tipo di esercente sconosciuto: «{kind}» (ammessi: {', '.join(PAYEE_KINDS)})"
        )
    return clean


def payee_key(name: str) -> str:
    """Come si confronta un'insegna stampata: senza maiuscole né spazi ai bordi."""
    return name.strip().lower()
