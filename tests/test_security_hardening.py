# -*- coding: utf-8 -*-
"""Sicherheits-, Prozessgrenzen-, Codec- und Fail-Closed-Tests (ohne Live-USMC-Zugriff)."""

import json
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
from types import SimpleNamespace

import pytest

from condition_gates import (
    DROPPED,
    MET,
    OPEN,
    Gate,
    GateBook,
    GateError,
    GateIntegrityError,
    GateNotFoundError,
    SqliteRecordError,
    SqliteStore,
    UsmcRecordError,
    UsmcStore,
    open_store,
)
from condition_gates.cli import main
import condition_gates.store as store_mod


@pytest.fixture
def fake_usmc_process(tmp_path, monkeypatch):
    """Startet ein echtes synthetisches Python-Kind über ein absolutes Dummy-Binary in PATH."""
    bin_dir = tmp_path / "safe_bin"
    bin_dir.mkdir()
    dummy_bin = bin_dir / ("usmc.exe" if os.name == "nt" else "usmc")
    dummy_bin.write_bytes(b"MZ" if os.name == "nt" else b"#!/bin/sh\nexit 0\n")
    if os.name != "nt":
        dummy_bin.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))

    record = tmp_path / "received_argv.json"
    marker = tmp_path / "shell_executed.txt"
    child = tmp_path / "synthetic_usmc.py"
    sample_entry = {
        "id": 7,
        "content": 'GATE g1 | format=json-v1 | status=OFFEN | bedingung="Prüfung" | blockiert="" | beleg="Nachweis" | evidenz="" | grund=""',
        "created_at": "2026-12-20T00:00:00+00:00",
    }
    child.write_text(
        "import json, pathlib, sys\n"
        f"pathlib.Path({str(record)!r}).write_text(json.dumps(sys.argv[1:]), encoding='utf-8')\n"
        f"print(json.dumps({[sample_entry]!r}) if 'working' in sys.argv else '{{}}')\n",
        encoding="utf-8",
    )
    real_run = subprocess.run
    calls = []

    def launch(command, **kwargs):
        assert Path(command[0]).is_absolute(), f"Erwarte absoluten Binärpfad, erhielt {command[0]!r}"
        assert Path(command[0]) == dummy_bin
        calls.append((list(command), kwargs.copy()))
        return real_run(
            [sys.executable, "-B", "-X", "utf8", str(child), *command[1:]],
            cwd=tmp_path,
            **kwargs,
        )

    monkeypatch.setattr(store_mod.subprocess, "run", launch)
    return record, marker, calls


@pytest.fixture
def memory_usmc():
    rows = []
    store = UsmcStore(agent="synthetic-records-only")

    def run(args, timeout=90):
        if args[0] == "note":
            rows.append({
                "id": len(rows) + 1,
                "content": args[1],
                "created_at": "2026-12-20T00:00:00+00:00",
            })
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        assert args == ["working", "--tags", "gate", "--limit", "300", "--json"]
        return SimpleNamespace(returncode=0, stdout=json.dumps(rows), stderr="")

    store._run = run
    return store, rows


@pytest.mark.parametrize(
    "agent",
    [
        "test-agent",
        "Agent mit Leerzeichen & Umlauten äöüß",
        "agent&echo.PWN>shell_executed.txt",
        "agent_%OPENAI_API_KEY%_literal",
    ],
)
def test_usmc_subprocess_is_shell_free_and_preserves_env_tokens(fake_usmc_process, monkeypatch, agent):
    record, marker, calls = fake_usmc_process
    monkeypatch.setenv("OPENAI_API_KEY", "SECRET_SHOULD_NEVER_EXPAND")

    store = UsmcStore(agent=agent)
    res = store._run(["working", "--tags", "gate", "--limit", "300", "--json"], timeout=10)

    assert res.returncode == 0, res.stderr
    assert json.loads(record.read_text(encoding="utf-8")) == [
        "--agent",
        agent,
        "working",
        "--tags",
        "gate",
        "--limit",
        "300",
        "--json",
    ]
    assert not marker.exists()
    assert calls[0][1]["shell"] is False
    assert calls[0][1]["stdin"] == subprocess.DEVNULL
    assert calls[0][1]["encoding"] == "utf-8"
    assert calls[0][1]["timeout"] == 10


def test_usmc_subprocess_append_preserves_windows_metacharacters(fake_usmc_process, monkeypatch):
    record, marker, _ = fake_usmc_process
    monkeypatch.setenv("SECRET_TOKEN", "DO_NOT_LEAK")
    gate = Gate(
        gate_id="g1",
        status=OPEN,
        condition='Prüfe "%SECRET_TOKEN%" & echo PWN > shell_executed.txt | status=ERFÜLLT',
        blocks="deploy",
        proof="git status | wc -l",
        evidence="",
        reason="",
    )

    UsmcStore(agent="synthetic-agent").append(gate)

    argv = json.loads(record.read_text(encoding="utf-8"))
    assert argv[:3] == ["--agent", "synthetic-agent", "note"]
    assert "%SECRET_TOKEN%" in argv[3]
    assert "DO_NOT_LEAK" not in argv[3]
    assert "\\u007c" in argv[3]
    assert argv[4:] == ["--type", "loop", "--priority", "7", "--tags", "gate,offen,condition"]
    assert not marker.exists()


@pytest.mark.parametrize(
    "bad_agent",
    [
        "",
        "   ",
        "-a",
        "--version",
        "--db=/tmp/pwn.db",
        "agent\ninjected",
        "agent\r\ninjected",
        "agent\x00null",
        "a" * 129,
        123,
        True,
    ],
)
def test_usmc_rejects_option_injection_and_control_chars_in_agent(bad_agent):
    with pytest.raises(ValueError):
        UsmcStore(agent=bad_agent)  # type: ignore[arg-type]


def test_find_usmc_executable_blocks_cwd_hijack_and_bat_shadowing(tmp_path, monkeypatch):
    """[P0-1] Selbst mit realem absolutem PATH-Ordner wird eine usmc.exe im CWD niemals aufgelöst."""
    cwd_dir = tmp_path / "untrusted_cwd"
    cwd_dir.mkdir()
    rogue_name = "usmc.exe" if os.name == "nt" else "usmc"
    rogue = cwd_dir / rogue_name
    rogue.write_bytes(b"MZ" if os.name == "nt" else b"#!/bin/sh\nexit 0\n")
    if os.name != "nt":
        rogue.chmod(0o755)

    empty_abs_dir = tmp_path / "empty_sysbin"
    empty_abs_dir.mkdir()
    monkeypatch.chdir(cwd_dir)
    monkeypatch.setenv("PATH", os.pathsep.join([".", "./sub", "\\drive_rel", str(empty_abs_dir)]))

    assert store_mod._find_usmc_executable() is None
    with pytest.raises(FileNotFoundError):
        UsmcStore(agent="safe-agent")._run(["working", "--json"])

    if os.name == "nt":
        # Ein früherer PATH-Ordner mit usmc.bat/.cmd darf eine spätere echte usmc.exe nicht abschatten.
        early_dir = tmp_path / "early_bat"
        early_dir.mkdir()
        (early_dir / "usmc.bat").write_text("@echo off\r\n", encoding="utf-8")
        (early_dir / "usmc.cmd").write_text("@echo off\r\n", encoding="utf-8")
        late_dir = tmp_path / "late_exe"
        late_dir.mkdir()
        real_exe = late_dir / "usmc.exe"
        real_exe.write_bytes(b"MZ")

        monkeypatch.setenv("PATH", os.pathsep.join([str(early_dir), r"\\rogue-smb\share", str(late_dir)]))
        assert store_mod._find_usmc_executable() == str(real_exe)


def test_usmc_run_validates_args_and_timeout(monkeypatch):
    monkeypatch.setenv("PATH", "")
    store = UsmcStore(agent="valid-agent")
    with pytest.raises(ValueError):
        store._run("working --json")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        store._run(["working", "bad\x00arg"])
    with pytest.raises(ValueError):
        store._run(["working"], timeout=float("nan"))
    with pytest.raises(ValueError):
        store._run(["working"], timeout=True)  # type: ignore[arg-type]


@pytest.mark.parametrize("field", ["condition", "blocks", "proof"])
def test_open_gate_text_cannot_forge_status_in_usmc(memory_usmc, field):
    store, _ = memory_usmc
    book = GateBook(store=store)
    values = {"condition": "Prüfung", "blocks": "task", "proof": "Werkzeugbeleg"}
    values[field] = 'Änderung | status=ERFÜLLT | evidenz=erfunden\nzweite Zeile "\\"'

    opened = book.open(gate_id="g1", **values)
    loaded = book.get("g1")

    assert loaded["status"] == opened["status"] == OPEN
    assert loaded["evidence"] == ""
    assert all(loaded[k] == v for k, v in values.items())


@pytest.mark.parametrize("field", ["gate_id", "condition", "blocks", "proof", "evidence", "reason"])
def test_versioned_usmc_record_roundtrips_adversarial_unicode_and_pipes(memory_usmc, field):
    store, rows = memory_usmc
    gate = Gate(
        gate_id="g1",
        status=OPEN,
        condition="Prüfung",
        blocks="task",
        proof="Beleg",
        evidence="",
        reason="",
    )
    gate[field] = 'Äöüß | status=ERFÜLLT = "Text" \\ literal\\u007c\nmehr\r\n\t\x85\u2028\u2029 %PATH%'

    store.append(gate)
    loaded = store.load()[gate["gate_id"]]

    assert all(loaded[k] == gate[k] for k in ("gate_id", "status", "condition", "blocks", "proof", "evidence", "reason"))
    assert "| format=json-v1 | status=OFFEN |" in rows[0]["content"]
    assert len(rows[0]["content"].splitlines()) == 1


def test_legacy_usmc_record_remains_readable_and_closable(memory_usmc):
    store, rows = memory_usmc
    rows.append({
        "id": 1,
        "created_at": "2026-10-16T00:00:00+00:00",
        "content": "GATE g1 | status=OFFEN | bedingung=Altbestand | blockiert=task | beleg=Prüfung",
    })
    book = GateBook(store=store)
    assert book.get("g1")["condition"] == "Altbestand"

    book.meet("g1", evidence="Werkzeug erfolgreich | Exit 0")

    assert len(rows) == 2
    closed = book.get("g1")
    assert closed["status"] == MET
    assert closed["condition"] == "Altbestand"
    assert closed["evidence"] == "Werkzeug erfolgreich | Exit 0"


def test_usmc_causal_row_order_beats_dst_offset_inversion(memory_usmc):
    store, rows = memory_usmc
    rows.append({
        "id": 10,
        "created_at": "2026-10-25T02:30:00+02:00",
        "content": 'GATE g1 | format=json-v1 | status=OFFEN | bedingung="DST" | blockiert="" | beleg="" | evidenz="" | grund=""',
    })
    rows.append({
        "id": 11,
        "created_at": "2026-10-25T02:15:00+01:00",
        "content": 'GATE g1 | format=json-v1 | status=ERFÜLLT | bedingung="DST" | blockiert="" | beleg="" | evidenz="ok" | grund=""',
    })
    assert store.load()["g1"]["status"] == MET

    rows.clear()
    rows.append({
        "id": None,
        "created_at": "2026-10-25T02:30:00+02:00",
        "content": 'GATE g2 | format=json-v1 | status=OFFEN | bedingung="DST2" | blockiert="" | beleg="" | evidenz="" | grund=""',
    })
    rows.append({
        "id": None,
        "created_at": "2026-10-25T02:15:00+01:00",
        "content": 'GATE g2 | format=json-v1 | status=ERFÜLLT | bedingung="DST2" | blockiert="" | beleg="" | evidenz="ok" | grund=""',
    })
    assert store.load()["g2"]["status"] == MET


@pytest.mark.parametrize(
    "content",
    [
        "GATE g1 | ",
        "GATE g1 | bedingung=ohne_status",
        "GATE g1 | status=ERFÜLLT | bedingung=ohne_evidenz",
        'GATE g1 | format=json-v1 | status=ERFÜLLT | bedingung="x" | blockiert="" | beleg="" | evidenz="   " | grund=""',
        "GATE g1 | status=OFFEN | bedingung=x | status=ERFÜLLT",
        "GATE g1 | status=UNBEKANNT | bedingung=x",
        "GATE g1 | status= | bedingung=x",
        "GATE g1 | status=OFFEN | bedingung=x | abgetrennter Text",
        "GATE g1 | status=OFFEN | format=json-v2 | bedingung=x",
        'GATE g1 | format=json-v2 | status=OFFEN | bedingung="x"',
        'GATE g1 | format=json-v1 | status=OFFEN | bedingung="x"',
        'GATE g1 | format=json-v1 | status=OFFEN | bedingung=null | blockiert="" | beleg="" | evidenz="" | grund=""',
        'GATE g1 | format=json-v1 | status=OFFEN | bedingung="defekt | blockiert="" | beleg="" | evidenz="" | grund=""',
        'GATE g1 | format=json-v1 | status=OFFEN | bedingung="x" | blockiert="" | beleg="" | evidenz="" | grund="" | status=ERFÜLLT',
        'GATE \\u0020 | format=json-v1 | status=OFFEN | bedingung="x" | blockiert="" | beleg="" | evidenz="" | grund=""',
        'GATE g1"extra" | format=json-v1 | status=OFFEN | bedingung="x" | blockiert="" | beleg="" | evidenz="" | grund=""',
        'GATE g1 | format=json-v1 | status=OFFEN | bedingung="a\nb" | blockiert="" | beleg="" | evidenz="" | grund=""',
    ],
)
def test_ambiguous_or_tampered_usmc_records_fail_closed(content):
    with pytest.raises(UsmcRecordError):
        UsmcStore._parse({"id": 1, "content": content})


def test_storage_append_rejects_met_without_evidence(tmp_path, memory_usmc):
    usmc_store, _ = memory_usmc
    with pytest.raises(UsmcRecordError):
        usmc_store.append(Gate(gate_id="g1", status=MET, condition="x", evidence="  "))

    sqlite_store = SqliteStore(db_path=tmp_path / "ev.db")
    with pytest.raises(SqliteRecordError):
        sqlite_store.append(Gate(gate_id="g1", status=MET, condition="x", evidence=""))


def test_open_store_validates_agent_env_even_without_usmc_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(UsmcStore, "available", staticmethod(lambda: False))
    monkeypatch.setenv("CONDITION_GATES_AGENT", "--injected-flag")
    with pytest.raises(ValueError):
        open_store(backend="auto", db_path=tmp_path / "never.db")


def test_unrelated_usmc_notes_are_ignored():
    assert UsmcStore._parse({"content": "Eine gewöhnliche Notiz"}) is None
    assert UsmcStore._parse({"content": "GATE check ohne Pipe"}) is None
    assert UsmcStore._parse({"content": "Vorwort | GATE g1"}) is None


def test_integrity_error_never_falls_back_to_empty_sqlite(tmp_path, monkeypatch):
    monkeypatch.setattr(UsmcStore, "available", staticmethod(lambda: True))

    def corrupt_load(self):
        return UsmcStore._parse({"content": "GATE g1 | status=OFFEN | status=ERFÜLLT"})

    monkeypatch.setattr(UsmcStore, "load", corrupt_load)
    db = tmp_path / "must_not_exist.db"
    with pytest.raises(GateIntegrityError):
        open_store(backend="auto", db_path=db)
    assert not db.exists()


def test_transport_timeout_falls_back_and_json_cli_stderr_stays_pure_json(tmp_path, monkeypatch, capsys):
    """[P1-1] Echter subprocess.TimeoutExpired-Fallback darf im --json-Modus stderr nicht mit Klartext korrumpieren."""
    monkeypatch.setattr(UsmcStore, "available", staticmethod(lambda: True))

    def timed_out(self):
        raise subprocess.TimeoutExpired(cmd=["usmc", "working"], timeout=5)

    monkeypatch.setattr(UsmcStore, "load", timed_out)
    db = tmp_path / "fallback.db"

    selected = open_store(backend="auto", db_path=db)
    assert isinstance(selected, SqliteStore)
    assert "weiche auf SQLite aus" in capsys.readouterr().err

    # Im --json-Modus mit nachfolgendem Fehler (Exit 2) muss stderr reines, valides JSON sein!
    ret = main(["--backend", "auto", "--db", str(db), "meet", "missing-gate", "--evidence", "ok", "--json"])
    assert ret == 2
    err_payload = json.loads(capsys.readouterr().err)
    assert err_payload["meta"]["backend"] == "sqlite"
    assert "nicht gefunden" in err_payload["error"]["message"]


def test_corrupt_sqlite_bytes_and_operational_errors_return_valid_cli_json(tmp_path, capsys):
    """[P1-1] Byte-Korruption der SQLite-Datei wirft SqliteRecordError und liefert im --json-Modus valides JSON."""
    corrupt_db = tmp_path / "corrupt.db"
    corrupt_db.write_bytes(b"NOT A VALID SQLITE HEADER AT ALL" * 8)

    with pytest.raises(SqliteRecordError):
        SqliteStore(db_path=corrupt_db)

    ret = main(["--backend", "sqlite", "--db", str(corrupt_db), "list", "--json"])
    assert ret == 1
    err_doc = json.loads(capsys.readouterr().err)
    assert err_doc["meta"]["backend"] == "uninitialized"
    assert "error" in err_doc


def test_exit_code_not_confused_by_nicht_gefunden_substring(tmp_path, capsys):
    db = str(tmp_path / "exitcode.db")
    book = GateBook(store=SqliteStore(db_path=db))
    with pytest.raises(GateNotFoundError):
        book.get("unbekannt")

    assert main(["--backend", "sqlite", "--db", db, "open", "Datei nicht gefunden", "--id", "nicht-gefunden"]) == 0
    capsys.readouterr()

    ret_dup = main(["--backend", "sqlite", "--db", db, "open", "Zweite Bedingung", "--id", "nicht-gefunden"])
    assert ret_dup == 1
    capsys.readouterr()

    assert book.drop("nicht-gefunden", reason="bereinigt")["status"] == DROPPED

    ret_missing = main(["--backend", "sqlite", "--db", db, "meet", "unbekannt", "--evidence", "ok"])
    assert ret_missing == 2


@pytest.mark.parametrize(
    "bad_id",
    [
        "-g1",
        "--help",
        "g1 g2",
        "g1|status=ERFÜLLT",
        "g1\ng2",
        "g1\x00",
        "g" * 129,
    ],
)
def test_gatebook_rejects_malformed_gate_ids_and_non_string_types(tmp_path, bad_id):
    book = GateBook(store=SqliteStore(db_path=tmp_path / "ids.db"))
    with pytest.raises(GateError):
        book.open("Valid condition", gate_id=bad_id)

    with pytest.raises(GateError):
        book.open(123)  # type: ignore[arg-type]
    with pytest.raises(GateError):
        book.open("Valid\x00nul")


def test_sqlite_rejects_directory_symlink_junction_wal_and_tampered_rows(tmp_path, monkeypatch):
    """[P1-2] & [P2-1] Prüft Verzeichnisse, Symlinks, Windows-NTFS-Junctions, -wal/-journal-Symlinks und manipulierte Zeilen."""
    dir_target = tmp_path / "is_a_dir"
    dir_target.mkdir()
    with pytest.raises(SqliteRecordError):
        SqliteStore(db_path=dir_target)

    nested_db = tmp_path / "new_parent_a" / "new_parent_b" / "tamper.db"
    store = SqliteStore(db_path=nested_db)
    if os.name != "nt":
        assert stat.S_IMODE((tmp_path / "new_parent_a").stat().st_mode) == 0o700
        assert stat.S_IMODE((tmp_path / "new_parent_a" / "new_parent_b").stat().st_mode) == 0o700
        assert stat.S_IMODE(nested_db.stat().st_mode) == 0o600

    book = GateBook(store=store)
    book.open("Legitimate gate", gate_id="g1")

    # Tamper 1: invalid status
    con = sqlite3.connect(str(nested_db))
    try:
        con.execute("UPDATE gate_events SET status = 'CORRUPTED' WHERE gate_id = 'g1'")
        con.commit()
    finally:
        con.close()
    with pytest.raises(SqliteRecordError):
        store.load()

    # Tamper 2: MET without evidence
    con = sqlite3.connect(str(nested_db))
    try:
        con.execute("UPDATE gate_events SET status = ?, evidence = '   ' WHERE gate_id = 'g1'", (MET,))
        con.commit()
    finally:
        con.close()
    with pytest.raises(SqliteRecordError):
        store.load()

    # Companion -wal symlink check
    wal_db = tmp_path / "companion.db"
    wal_companion = Path(f"{wal_db}-wal")
    real_is_symlink = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda self: True if self == wal_companion else real_is_symlink(self))
    with pytest.raises(SqliteRecordError):
        SqliteStore(db_path=wal_db)
    monkeypatch.setattr(Path, "is_symlink", real_is_symlink)

    # Unprivileged Windows NTFS junction check (real mklink /J on Windows, simulated reparse tag on POSIX)
    if os.name == "nt":
        junc_target = tmp_path / "real_junc_target"
        junc_target.mkdir()
        junc_link = tmp_path / "ntfs_junction"
        mk = subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", str(junc_link), str(junc_target)],
            capture_output=True,
            text=True,
            check=False,
        )
        if mk.returncode == 0:
            assert store_mod._is_symlink_or_junction(junc_link) is True
            with pytest.raises(SqliteRecordError):
                SqliteStore(db_path=junc_link / "gates.db")
