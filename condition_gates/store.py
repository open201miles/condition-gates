# -*- coding: utf-8 -*-
"""Speicher-Schicht für Gates: vorhandenes Gedächtnis nutzen, sonst selbst speichern.

Ein Gate ist wertlos, wenn es die Session nicht überlebt — „ab 06:00" muss um 04:00
gesetzt und um 06:15 noch auffindbar sein. Es darf aber auch nicht daran scheitern,
dass auf einem Host kein Gedächtnis-Dienst installiert ist. Deshalb zwei Backends
mit derselben Schnittstelle:

  * **UsmcStore** — nutzt die vorhandene USMC-Ablage (`usmc` CLI). Vorteil: Gates
    liegen dort, wo der übrige Prozess-State schon liegt, und andere Agenten sehen sie.
  * **SqliteStore** — Fallback ohne jede Fremdabhängigkeit (sqlite3 ist stdlib). Legt
    Datei und Tabelle bei Bedarf selbst an.

Die Auswahl passiert automatisch (`open_store()`), lässt sich aber erzwingen:
    CONDITION_GATES_BACKEND = auto | usmc | sqlite
    CONDITION_GATES_DB      = <pfad zur sqlite-datei>   (nur sqlite)
    CONDITION_GATES_AGENT   = <agent-id>                (nur usmc)

Beide Backends sind **append-only**: Ein Statuswechsel hängt einen neuen Datensatz an,
statt den alten zu ändern. Das ist bei USMC erzwungen (einzelne Working-Einträge lassen
sich nicht löschen) und beim SQLite-Backend bewusst gleich gehalten — so bleibt die
Historie samt Evidenz nachvollziehbar, und beide Backends verhalten sich identisch.
Pro Gate-ID gilt der jüngste Datensatz.
"""
from __future__ import annotations

from datetime import datetime, timezone
import errno
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import sys

OPEN, MET, DROPPED = "OFFEN", "ERFÜLLT", "VERWORFEN"
VALID_STATES = (OPEN, MET, DROPPED)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DEFAULT_USMC_AGENT = "condition-gates"
USMC_FORMAT_V1 = "json-v1"
_TEXT_FIELD_MAP = (
    ("bedingung", "condition"),
    ("blockiert", "blocks"),
    ("beleg", "proof"),
    ("evidenz", "evidence"),
    ("grund", "reason"),
)
_TEXT_KEYS = frozenset(k for k, _ in _TEXT_FIELD_MAP)
_WIN_SYMLINK_TAGS = frozenset({
    getattr(stat, "IO_REPARSE_TAG_SYMLINK", 0xA000000C),
    getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003),
})


class GateIntegrityError(RuntimeError):
    """Erkannter Gate-Datensatz ist beschädigt oder mehrdeutig (Fail-Closed, kein stiller Fallback)."""


class UsmcRecordError(GateIntegrityError):
    """Erkannter USMC-Gate-Datensatz enthält ungültige oder mehrdeutige Felder."""

    def __init__(self, detail: str = "USMC-Gate enthält ungültige oder mehrdeutige Felder."):
        super().__init__(detail)


class SqliteRecordError(GateIntegrityError):
    """Erkannter SQLite-Gate-Datensatz enthält ungültige Status- oder Pflichtfelder."""

    def __init__(self, detail: str = "SQLite-Gate enthält ungültige oder beschädigte Felder."):
        super().__init__(detail)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _timestamp_sort_key(raw: object) -> tuple[int, float, str]:
    """Normiert ISO-8601-Zeitstempel für deterministische Ordnung (UTC-aware vor lexikalischem Fallback)."""
    if not isinstance(raw, str) or not raw.strip():
        return (0, float("-inf"), "")
    text = raw.strip()
    candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        dt = datetime.fromisoformat(candidate)
        if dt.tzinfo is not None:
            return (1, dt.timestamp(), text)
    except ValueError:
        pass
    return (0, float("-inf"), text)


def _validate_usmc_agent(agent: object) -> str:
    if not isinstance(agent, str):
        raise ValueError("USMC-Agent muss eine Zeichenkette sein.")
    cleaned = agent.strip()
    if not cleaned:
        raise ValueError("USMC-Agent darf nicht leer sein.")
    if len(cleaned) > 128:
        raise ValueError("USMC-Agent überschreitet die maximale Länge (128 Zeichen).")
    if cleaned.startswith("-"):
        raise ValueError("USMC-Agent darf nicht mit '-' beginnen (Optionsschutz).")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F or ch in "\x85\u2028\u2029" for ch in cleaned):
        raise ValueError("USMC-Agent darf keine Steuer- oder Zeilenumbruchzeichen enthalten.")
    return cleaned


def _windows_native_exts() -> tuple[str, ...]:
    """Liefert nur direkt via CreateProcessW(shell=False) startbare PE-Endungen (.exe/.com)."""
    raw = os.environ.get("PATHEXT", ".EXE;.COM")
    ordered: list[str] = []
    for item in raw.split(";"):
        ext = item.strip().lower()
        if not ext:
            continue
        if not ext.startswith("."):
            ext = "." + ext
        if ext in (".exe", ".com") and ext not in ordered:
            ordered.append(ext)
    for fallback in (".exe", ".com"):
        if fallback not in ordered:
            ordered.append(fallback)
    return tuple(ordered)


def _find_usmc_executable() -> str | None:
    """Sucht `usmc` explizit nur in sicheren absoluten PATH-Ordnern (ohne os.curdir / shutil.which, CWE-426)."""
    raw_path = os.environ.get("PATH", "")
    if not raw_path:
        return None
    is_win = os.name == "nt"
    win_exts = _windows_native_exts() if is_win else ()

    for entry in raw_path.split(os.pathsep):
        stripped = entry.strip().strip('"')
        if not stripped or stripped in (".", "./", ".\\") or "\x00" in stripped:
            continue
        if is_win and stripped.startswith("\\\\"):
            # Keine SMB-/UNC-Netzwerkpfade laden (Zero-Egress INV-GATE-04).
            continue
        dir_path = Path(stripped)
        if not dir_path.is_absolute():
            continue
        if is_win:
            for ext in win_exts:
                cand = dir_path / f"usmc{ext}"
                try:
                    if cand.is_file():
                        return str(cand)
                except OSError:
                    continue
        else:
            cand = dir_path / "usmc"
            try:
                if cand.is_file() and os.access(cand, os.X_OK):
                    return str(cand)
            except OSError:
                continue
    return None


def _is_symlink_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    reparse_tag = getattr(st, "st_reparse_tag", 0)
    return bool(reparse_tag in _WIN_SYMLINK_TAGS)


def _validate_sqlite_target(path: Path) -> None:
    for candidate in (path, Path(f"{path}-journal"), Path(f"{path}-wal"), Path(f"{path}-shm")):
        if _is_symlink_or_junction(candidate):
            raise SqliteRecordError("SQLite-Pfad oder Begleitdatei darf kein Symlink oder NTFS-Junction sein.")
        try:
            st = os.lstat(candidate)
        except FileNotFoundError:
            continue
        except OSError as e:
            raise SqliteRecordError("SQLite-Pfad konnte nicht geprüft werden: {}".format(e)) from None
        if not stat.S_ISREG(st.st_mode):
            raise SqliteRecordError("SQLite-Pfad oder Begleitdatei ist keine reguläre Datei.")


def _note_text(value: object) -> str:
    if not isinstance(value, str):
        raise UsmcRecordError("Gate-Textfeld muss eine Zeichenkette sein.")
    if "\x00" in value:
        raise UsmcRecordError("Gate-Textfeld darf kein NUL-Byte enthalten.")
    encoded = json.dumps(value, ensure_ascii=False)
    for code in (0x7C, 0x85, 0x2028, 0x2029):
        encoded = encoded.replace(chr(code), "\\u{:04x}".format(code))
    return encoded


def _read_note_text(value: str) -> str:
    if not (value.startswith('"') and value.endswith('"')):
        raise UsmcRecordError()
    try:
        decoded = json.loads(value)
    except ValueError:
        raise UsmcRecordError() from None
    if not isinstance(decoded, str) or "\x00" in decoded:
        raise UsmcRecordError()
    return decoded


class Gate(dict):
    """Ein Gate als schlichtes Mapping — bewusst dict, damit es trivial serialisiert."""

    @property
    def is_open(self) -> bool:
        return self.get("status") == OPEN

    def __str__(self) -> str:
        mark = {OPEN: "[ ]", MET: "[x]", DROPPED: "[-]"}.get(self.get("status"), "[?]")
        return "{} {:<16} {}".format(mark, self.get("gate_id", "?"), self.get("condition", ""))


# --------------------------------------------------------------------------- USMC

class UsmcStore:
    """Gates im USMC-Working-Memory. Format bleibt menschenlesbar (eine Zeile, JSON-escaped)."""

    name = "usmc"

    def __init__(self, agent: str | None = None):
        raw_agent = agent if agent is not None else os.environ.get("CONDITION_GATES_AGENT", DEFAULT_USMC_AGENT)
        self.agent = _validate_usmc_agent(raw_agent)

    @staticmethod
    def available() -> bool:
        return _find_usmc_executable() is not None

    def describe(self) -> str:
        return "USMC (agent={})".format(self.agent)

    def _run(self, args: list[str], timeout: float = 90):
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout)
            or timeout <= 0
        ):
            raise ValueError("timeout muss eine positive endliche Zahl sein.")
        if isinstance(args, (str, bytes)) or not isinstance(args, (list, tuple)):
            raise ValueError("args muss eine Liste oder ein Tupel von Zeichenketten sein.")
        clean_args: list[str] = []
        for item in args:
            if not isinstance(item, str) or "\x00" in item:
                raise ValueError("Jedes USMC-Argument muss eine NUL-freie Zeichenkette sein.")
            clean_args.append(item)

        exe = _find_usmc_executable()
        if exe is None:
            raise FileNotFoundError("usmc-CLI wurde in keinem sicheren absoluten PATH-Verzeichnis gefunden.")

        # Native Ausführung ohne Shell verhindert POSIX-Argumentverlust und Windows-cmd.exe-Expansion (CWE-78).
        return subprocess.run(
            [exe, "--agent", self.agent, *clean_args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout,
            shell=False,
            stdin=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
        )

    def append(self, gate: Gate) -> None:
        raw_gid = gate.get("gate_id")
        if not isinstance(raw_gid, str) or not raw_gid.strip() or "\x00" in raw_gid:
            raise UsmcRecordError("Ungültige Gate-ID für USMC-Speicherung.")
        status = gate.get("status")
        if status not in VALID_STATES:
            raise UsmcRecordError("Ungültiger Gate-Status für USMC-Speicherung.")
        raw_ev = gate.get("evidence")
        if status == MET and (not isinstance(raw_ev, str) or not raw_ev.strip()):
            raise UsmcRecordError("Erfülltes Gate erfordert nicht-leere Evidenz (INV-GATE-02).")

        token = re.sub(
            r"\s",
            lambda m: "\\u{:04x}".format(ord(m[0])),
            _note_text(raw_gid)[1:-1],
        )
        if not token:
            raise UsmcRecordError()

        parts = [
            "GATE {}".format(token),
            "format={}".format(USMC_FORMAT_V1),
            "status={}".format(status),
        ]
        for name, field in _TEXT_FIELD_MAP:
            val = gate.get(field)
            if val is None:
                val = ""
            parts.append("{}={}".format(name, _note_text(val)))

        prio = {OPEN: 7, MET: 5, DROPPED: 3}[status]
        tag_state = {OPEN: "offen", MET: "erfüllt", DROPPED: "verworfen"}[status]
        r = self._run([
            "note",
            " | ".join(parts),
            "--type",
            "loop",
            "--priority",
            str(prio),
            "--tags",
            "gate,{},condition".format(tag_state),
        ])
        if r.returncode != 0:
            raise RuntimeError("USMC-Schreiben fehlgeschlagen: {}".format((r.stderr or "").strip()[:300]))

    @staticmethod
    def _event_outranks(candidate: Gate, current: Gate) -> bool:
        cand_row = candidate.get("_row")
        curr_row = current.get("_row")
        cand_has_int = isinstance(cand_row, int) and not isinstance(cand_row, bool)
        curr_has_int = isinstance(curr_row, int) and not isinstance(curr_row, bool)
        if cand_has_int and curr_has_int and cand_row != curr_row:
            return cand_row > curr_row
        return _timestamp_sort_key(candidate.get("created_at")) > _timestamp_sort_key(current.get("created_at"))

    def load(self) -> dict[str, Gate]:
        r = self._run(["working", "--tags", "gate", "--limit", "300", "--json"])
        if r.returncode != 0:
            raise RuntimeError("USMC-Lesen fehlgeschlagen: {}".format((r.stderr or "").strip()[:300]))
        try:
            entries = json.loads(r.stdout or "[]")
        except ValueError as e:
            raise RuntimeError("USMC-Ausgabe nicht lesbar: {}".format(e)) from None
        if not isinstance(entries, list):
            raise RuntimeError("USMC-Ausgabe nicht lesbar: JSON-Liste erwartet.")

        newest: dict[str, Gate] = {}
        for e in entries:
            if not isinstance(e, dict):
                raise RuntimeError("USMC-Ausgabe nicht lesbar: Listenelement ist kein Objekt.")
            g = self._parse(e)
            if not g:
                continue
            prev = newest.get(g["gate_id"])
            if prev is None or self._event_outranks(g, prev):
                newest[g["gate_id"]] = g
        return newest

    @staticmethod
    def _parse(entry: dict) -> Gate | None:
        if not isinstance(entry, dict):
            raise UsmcRecordError()
        raw_content = entry.get("content")
        if raw_content is None or raw_content == "":
            return None
        if not isinstance(raw_content, str) or "\x00" in raw_content:
            raise UsmcRecordError()

        parts = raw_content.split("|")
        if len(parts) < 2:
            return None
        m = re.fullmatch(r"GATE\s+(\S+)\s*", parts[0])
        if not m:
            return None

        versioned = parts[1].partition("=")[0].strip().lower() == "format"
        if versioned and any(ch in raw_content for ch in "\r\n\x85\u2028\u2029"):
            raise UsmcRecordError()

        fields: dict[str, str] = {}
        for part in parts[1:]:
            if not part.strip() and not versioned:
                continue
            if "=" not in part:
                raise UsmcRecordError()
            key, value = part.split("=", 1)
            norm_key = key.strip().lower()
            if not norm_key or norm_key in fields:
                raise UsmcRecordError()
            fields[norm_key] = value.strip()

        if not fields or "status" not in fields or not fields["status"]:
            raise UsmcRecordError()

        if versioned:
            if (
                fields.get("format") != USMC_FORMAT_V1
                or set(fields) != (_TEXT_KEYS | {"format", "status"})
            ):
                raise UsmcRecordError()
            gid = _read_note_text('"' + m.group(1) + '"')
            decoded = {key: _read_note_text(fields[key]) for key in _TEXT_KEYS}
        else:
            if not set(fields) <= (_TEXT_KEYS | {"status"}):
                raise UsmcRecordError()
            gid = m.group(1)
            decoded = {key: fields.get(key, "") for key in _TEXT_KEYS}

        status = fields["status"].upper()
        if not gid or not gid.strip() or status not in VALID_STATES:
            raise UsmcRecordError()
        if status == MET and not decoded["evidenz"].strip():
            raise UsmcRecordError("Erfüllter USMC-Gate-Datensatz ohne Evidenz erkannt (INV-GATE-02).")

        created_at = entry.get("created_at", "")
        if created_at is None:
            created_at = ""
        if not isinstance(created_at, str):
            raise UsmcRecordError()

        row_id = entry.get("id")
        if row_id is not None and (isinstance(row_id, bool) or not isinstance(row_id, int)):
            raise UsmcRecordError()

        return Gate(
            gate_id=gid,
            status=status,
            condition=decoded["bedingung"],
            blocks=decoded["blockiert"],
            proof=decoded["beleg"],
            evidence=decoded["evidenz"],
            reason=decoded["grund"],
            created_at=created_at,
            _row=row_id,
        )


# ------------------------------------------------------------------------- SQLite

class SqliteStore:
    """Fallback ohne Fremdabhängigkeit. Legt Datei und Tabelle bei Bedarf selbst an."""

    name = "sqlite"

    def __init__(self, db_path: str | os.PathLike | None = None):
        raw = db_path if db_path is not None else os.environ.get("CONDITION_GATES_DB")
        if raw is not None:
            if isinstance(raw, (bytes, bytearray)) or not isinstance(raw, (str, os.PathLike)):
                raise ValueError("SQLite-Pfad muss ein Dateipfad (str oder PathLike) sein.")
            raw_str = os.fspath(raw)
            if not isinstance(raw_str, str) or not raw_str.strip() or "\x00" in raw_str:
                raise ValueError("SQLite-Pfad darf nicht leer sein oder NUL-Bytes enthalten.")
            self.path = Path(raw_str).expanduser()
        else:
            default_dir = Path.home() / ".condition-gates"
            if _is_symlink_or_junction(default_dir):
                raise SqliteRecordError("Standard-Speicherordner darf kein Symlink oder NTFS-Junction sein.")
            self.path = default_dir / "gates.db"

        _validate_sqlite_target(self.path)

        parent = self.path.parent
        missing_parents: list[Path] = []
        cursor = parent
        while not cursor.exists():
            if _is_symlink_or_junction(cursor):
                raise SqliteRecordError("Elternordner im SQLite-Pfad darf kein hängender Symlink/Junction sein.")
            missing_parents.append(cursor)
            if cursor.parent == cursor:
                break
            cursor = cursor.parent
        if _is_symlink_or_junction(parent):
            raise SqliteRecordError("Elternordner des SQLite-Pfads darf kein Symlink oder NTFS-Junction sein.")

        parent.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            for created_dir in reversed(missing_parents):
                try:
                    os.chmod(created_dir, 0o700)
                except OSError:
                    pass

        if not self.path.exists():
            flags = os.O_CREAT | os.O_EXCL | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
            try:
                fd = os.open(str(self.path), flags, 0o600)
            except FileExistsError:
                _validate_sqlite_target(self.path)
            except OSError as e:
                if e.errno == getattr(errno, "ELOOP", None):
                    raise SqliteRecordError("SQLite-Datenbankpfad darf kein Symlink sein.") from None
                raise
            else:
                try:
                    if hasattr(os, "fchmod"):
                        try:
                            os.fchmod(fd, 0o600)
                        except OSError:
                            pass
                finally:
                    os.close(fd)

        self._ensure_schema()

    @staticmethod
    def available() -> bool:
        return True  # sqlite3 ist Teil der Standardbibliothek

    def describe(self) -> str:
        return "SQLite ({})".format(self.path)

    def _connect(self):
        _validate_sqlite_target(self.path)
        con = sqlite3.connect(str(self.path), timeout=15)
        con.row_factory = sqlite3.Row
        return con

    def _ensure_schema(self) -> None:
        con = self._connect()
        try:
            con.execute("""
                CREATE TABLE IF NOT EXISTS gate_events (
                    row_id     INTEGER PRIMARY KEY AUTOINCREMENT,
                    gate_id    TEXT NOT NULL,
                    status     TEXT NOT NULL,
                    condition  TEXT NOT NULL DEFAULT '',
                    blocks     TEXT NOT NULL DEFAULT '',
                    proof      TEXT NOT NULL DEFAULT '',
                    evidence   TEXT NOT NULL DEFAULT '',
                    reason     TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                )""")
            con.execute("CREATE INDEX IF NOT EXISTS idx_gate_events_gate ON gate_events(gate_id, row_id)")
            con.commit()
        except sqlite3.DatabaseError as e:
            if not isinstance(e, sqlite3.OperationalError):
                raise SqliteRecordError("SQLite-Datenbank ist beschädigt: {}".format(e)) from None
            raise
        finally:
            con.close()

    def append(self, gate: Gate) -> None:
        gid = gate.get("gate_id")
        status = gate.get("status")
        if not isinstance(gid, str) or not gid.strip() or "\x00" in gid:
            raise SqliteRecordError("Ungültige Gate-ID für SQLite-Speicherung.")
        if status not in VALID_STATES:
            raise SqliteRecordError("Ungültiger Gate-Status für SQLite-Speicherung.")

        values: dict[str, str] = {}
        for field in ("condition", "blocks", "proof", "evidence", "reason"):
            raw_val = gate.get(field)
            if raw_val is None:
                raw_val = ""
            if not isinstance(raw_val, str) or "\x00" in raw_val:
                raise SqliteRecordError("Ungültiges Textfeld '{}' für SQLite-Speicherung.".format(field))
            values[field] = raw_val

        if status == MET and not values["evidence"].strip():
            raise SqliteRecordError("Erfülltes Gate erfordert nicht-leere Evidenz (INV-GATE-02).")

        raw_ts = gate.get("created_at")
        if raw_ts is None or raw_ts == "":
            created_at = _utc_now_iso()
        elif isinstance(raw_ts, str) and "\x00" not in raw_ts:
            created_at = raw_ts
        else:
            raise SqliteRecordError("Ungültiger Zeitstempel für SQLite-Speicherung.")

        con = self._connect()
        try:
            con.execute(
                "INSERT INTO gate_events (gate_id,status,condition,blocks,proof,evidence,reason,created_at)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (
                    gid,
                    status,
                    values["condition"],
                    values["blocks"],
                    values["proof"],
                    values["evidence"],
                    values["reason"],
                    created_at,
                ),
            )
            con.commit()
        except sqlite3.DatabaseError as e:
            if not isinstance(e, sqlite3.OperationalError):
                raise SqliteRecordError("SQLite-Datenbank ist beschädigt: {}".format(e)) from None
            raise
        finally:
            con.close()

    def load(self) -> dict[str, Gate]:
        con = self._connect()
        try:
            invalid_row = con.execute(
                "SELECT row_id FROM gate_events WHERE"
                " typeof(gate_id) != 'text' OR TRIM(gate_id) = ''"
                " OR typeof(status) != 'text' OR status NOT IN (?, ?, ?)"
                " OR typeof(condition) != 'text' OR typeof(blocks) != 'text'"
                " OR typeof(proof) != 'text' OR typeof(evidence) != 'text'"
                " OR typeof(reason) != 'text' OR typeof(created_at) != 'text'"
                " OR (status = ? AND TRIM(evidence) = '')"
                " LIMIT 1",
                (*VALID_STATES, MET),
            ).fetchone()
            if invalid_row is not None:
                raise SqliteRecordError()

            rows = con.execute(
                "SELECT * FROM gate_events WHERE row_id IN"
                " (SELECT MAX(row_id) FROM gate_events GROUP BY gate_id)"
            ).fetchall()
            return {
                r["gate_id"]: Gate(
                    gate_id=r["gate_id"],
                    status=r["status"],
                    condition=r["condition"],
                    blocks=r["blocks"],
                    proof=r["proof"],
                    evidence=r["evidence"],
                    reason=r["reason"],
                    created_at=r["created_at"],
                    _row=r["row_id"],
                )
                for r in rows
            }
        except sqlite3.DatabaseError as e:
            if not isinstance(e, sqlite3.OperationalError):
                raise SqliteRecordError("SQLite-Datenbank ist beschädigt: {}".format(e)) from None
            raise
        finally:
            con.close()


# ------------------------------------------------------------------------ Auswahl

def open_store(backend: str | None = None, db_path=None, agent=None, *, warn_stderr: bool = True):
    """Wählt das Backend: erzwungen per Parameter/Env, sonst USMC wenn vorhanden.

    Der Fallback bei nicht erreichbarem USMC-Transport ist absichtlich still — ein fehlendes
    USMC ist kein Fehler, sondern ein Host ohne diesen Dienst. Erkannte Integritätsfehler
    (`GateIntegrityError`) sowie ungültige Konfigurationseingaben (`ValueError`) werden
    dagegen niemals durch einen leeren SQLite-Fallback verdeckt (Fail-Closed).
    """
    raw_choice = backend if backend is not None else os.environ.get("CONDITION_GATES_BACKEND")
    if raw_choice is not None and not isinstance(raw_choice, str):
        raise RuntimeError("Backend-Auswahl muss eine Zeichenkette sein.")
    choice = (raw_choice or "auto").strip().lower() or "auto"

    if choice in ("usmc", "auto") and (agent is not None or "CONDITION_GATES_AGENT" in os.environ):
        raw_agent = agent if agent is not None else os.environ.get("CONDITION_GATES_AGENT", DEFAULT_USMC_AGENT)
        _validate_usmc_agent(raw_agent)

    if choice == "usmc":
        if not UsmcStore.available():
            raise RuntimeError("Backend 'usmc' erzwungen, aber die usmc-CLI ist nicht auffindbar.")
        return UsmcStore(agent=agent)
    if choice == "sqlite":
        return SqliteStore(db_path=db_path)
    if choice != "auto":
        raise RuntimeError("Unbekanntes Backend '{}'. Erlaubt: auto, usmc, sqlite.".format(choice))

    if UsmcStore.available():
        store = UsmcStore(agent=agent)
        try:
            store.load()          # Erreichbarkeit einmal echt prüfen, nicht nur die Datei
            return store
        except GateIntegrityError:
            raise                 # Datenfehler dürfen vorhandene Gates niemals durch leeres SQLite verdecken!
        except Exception as e:    # Transport nicht erreichbar/Timeout -> sauber auf SQLite ausweichen
            if warn_stderr:
                sys.stderr.write(
                    "[condition-gates] USMC vorhanden, aber nicht nutzbar ({}); "
                    "weiche auf SQLite aus.\n".format(str(e)[:120])
                )
    return SqliteStore(db_path=db_path)
