# -*- coding: utf-8 -*-
"""condition-gates — Bedingungen als nachprüfbare, sessionübergreifende Gates.

Nutzt ein vorhandenes Gedächtnis (USMC), wenn eines da ist, und speichert sonst selbst
in einer eigenen SQLite-Datei. Siehe store.open_store().
"""
from .core import GateBook, GateError, GateNotFoundError
from .store import (
    DROPPED,
    MET,
    OPEN,
    Gate,
    GateIntegrityError,
    SqliteRecordError,
    SqliteStore,
    UsmcRecordError,
    UsmcStore,
    open_store,
)

__version__ = "0.1.2"
__all__ = [
    "DROPPED",
    "MET",
    "OPEN",
    "Gate",
    "GateBook",
    "GateError",
    "GateIntegrityError",
    "GateNotFoundError",
    "SqliteRecordError",
    "SqliteStore",
    "UsmcRecordError",
    "UsmcStore",
    "__version__",
    "open_store",
]
