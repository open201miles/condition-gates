# -*- coding: utf-8 -*-
"""Gate-Lebenszyklus: setzen, prüfen, schließen, verwerfen.

Die Regeln stehen hier und nicht in der CLI, damit ein Aufrufer (MCP-Adapter, anderer
Agent, Test) dieselbe Semantik bekommt wie die Kommandozeile.

Die wichtigste Regel ist die Evidenzpflicht beim Schließen: Ein Gate, das ungeprüft als
erfüllt gilt, ist schlimmer als gar keins — es erzeugt Vertrauen in eine Reihenfolge, die
nie eingehalten wurde. Deshalb ist `evidence` beim Schließen erzwungen, nicht empfohlen.
"""
from __future__ import annotations

from .store import (
    DROPPED,
    MET,
    OPEN,
    Gate,
    _timestamp_sort_key,
    _utc_now_iso,
    open_store,
)

_MAX_GATE_ID_LEN = 128


class GateError(RuntimeError):
    """Fachlicher Fehler (ungültige Eingabe, verbotener Zustandsübergang, fehlende Evidenz)."""


class GateNotFoundError(GateError):
    """Angefragte Gate-ID existiert nicht im aktiven Store (CLI Exit-Code 2)."""


def _require_text(value: object, field_name: str, *, allow_none: bool = False) -> str:
    if value is None and allow_none:
        return ""
    if not isinstance(value, str):
        raise GateError("Ungültiger Typ für '{}': Zeichenkette erwartet.".format(field_name))
    if "\x00" in value:
        raise GateError("Ungültiges NUL-Byte in '{}'.".format(field_name))
    return value


def _validate_gate_id(raw_id: str, *, for_open: bool = False) -> str:
    gid = _require_text(raw_id, "gate_id").strip()
    if not gid:
        raise GateError("Gate-ID darf nicht leer sein.")
    if for_open:
        if len(gid) > _MAX_GATE_ID_LEN:
            raise GateError("Gate-ID überschreitet die maximale Länge ({} Zeichen).".format(_MAX_GATE_ID_LEN))
        if gid.startswith("-"):
            raise GateError("Gate-ID '{}' darf nicht mit '-' beginnen.".format(gid))
        if "|" in gid or any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F or ch in "\x85\u2028\u2029" for ch in gid):
            raise GateError("Gate-ID '{}' enthält unzulässige Leer-, Trenn- oder Steuerzeichen.".format(gid))
    return gid


class GateBook:
    def __init__(self, store=None, **kw):
        self.store = store if store is not None else open_store(**kw)

    # ---------------------------------------------------------------- lesen
    def all(self) -> dict[str, Gate]:
        return self.store.load()

    def list(self, include_closed: bool = False) -> list[Gate]:
        if not isinstance(include_closed, bool):
            raise GateError("Ungültiger Typ für 'include_closed': bool erwartet.")
        gates = [g for g in self.all().values() if include_closed or g.is_open]
        gates.sort(
            key=lambda g: (
                not g.is_open,
                _timestamp_sort_key(g.get("created_at", "")),
                g.get("_row") if isinstance(g.get("_row"), int) and not isinstance(g.get("_row"), bool) else 0,
                g.get("gate_id", ""),
            )
        )
        return gates

    def get(self, gate_id: str) -> Gate:
        gid = _validate_gate_id(gate_id, for_open=False)
        existing = self.all()
        gate = existing.get(gid)
        if gate is None:
            known = ", ".join(sorted(existing)) or "(keine)"
            raise GateNotFoundError("Gate '{}' nicht gefunden. Vorhanden: {}".format(gid, known))
        return gate

    @staticmethod
    def _allocate_next_id(existing: dict[str, Gate]) -> str:
        n = 1
        while "g{}".format(n) in existing:
            n += 1
        return "g{}".format(n)

    def next_id(self) -> str:
        return self._allocate_next_id(self.all())

    # -------------------------------------------------------------- schreiben
    def open(self, condition: str, blocks: str = "", proof: str = "", gate_id: str = "") -> Gate:
        cond_text = _require_text(condition, "condition").strip()
        if not cond_text:
            raise GateError("Ein Gate ohne Bedingung ist keins.")
        blocks_text = _require_text(blocks, "blocks", allow_none=True).strip()
        proof_text = _require_text(proof, "proof", allow_none=True).strip()
        raw_gid = _require_text(gate_id, "gate_id", allow_none=True).strip()

        existing = self.all()
        gid = _validate_gate_id(raw_gid, for_open=True) if raw_gid else self._allocate_next_id(existing)
        if gid in existing:
            raise GateError("Gate '{}' existiert bereits.".format(gid))

        gate = Gate(
            gate_id=gid,
            status=OPEN,
            condition=cond_text,
            blocks=blocks_text,
            proof=proof_text,
            evidence="",
            reason="",
            created_at=_utc_now_iso(),
        )
        self.store.append(gate)
        return gate

    def meet(self, gate_id: str, evidence: str) -> Gate:
        gid = _validate_gate_id(gate_id, for_open=False)
        ev_text = _require_text(evidence, "evidence", allow_none=True).strip()
        if not ev_text:
            raise GateError(
                "Ein Gate ohne Evidenz zu schließen ist genau der Fehler, den dieses "
                "Modul verhindern soll. Belege die Bedingung mit einer Werkzeugabfrage."
            )
        gate = self.get(gid)
        if gate["status"] == MET:
            raise GateError("Gate '{}' ist bereits erfüllt.".format(gid))
        if gate["status"] != OPEN:
            raise GateError("Gate '{}' ist bereits verworfen und kann nicht mehr erfüllt werden.".format(gid))

        closed = Gate(gate)
        closed.update(
            status=MET,
            evidence=ev_text,
            created_at=_utc_now_iso(),
        )
        self.store.append(closed)
        return closed

    def drop(self, gate_id: str, reason: str = "") -> Gate:
        gid = _validate_gate_id(gate_id, for_open=False)
        reason_text = _require_text(reason, "reason", allow_none=True).strip() or "(kein Grund angegeben)"
        gate = self.get(gid)
        if gate["status"] == MET:
            raise GateError("Gate '{}' ist bereits erfüllt und kann nicht verworfen werden.".format(gid))
        if gate["status"] != OPEN:
            raise GateError("Gate '{}' ist bereits verworfen.".format(gid))

        dropped = Gate(gate)
        dropped.update(
            status=DROPPED,
            reason=reason_text,
            created_at=_utc_now_iso(),
        )
        self.store.append(dropped)
        return dropped
