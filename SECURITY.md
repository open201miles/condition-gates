# Security Policy / Sicherheitsrichtlinie

---

## English

### Supported Versions

Currently, only the `main` branch and the latest release series are supported with security updates.

| Version | Supported          |
| ------- | ------------------ |
| 0.1.x   | :white_check_mark: |

### Reporting a Vulnerability

Please report security vulnerabilities (e.g. proof bypass, gate record forgery, subprocess argument injection, or unauthorized file I/O) privately via **GitHub Security Advisories** ([Report a vulnerability](https://github.com/open201miles/condition-gates/security/advisories/new) on the Security tab of this repository).

Do **NOT** create public issues or pull requests for undisclosed security vulnerabilities.

#### Service Level Agreement (SLA — `INV-SLA-10`)
- **Initial Acknowledgement:** Within **48 hours** of report submission.
- **Triage & Assessment:** Within **5 business days**.
- **Remediation Target & Disclosure:** Fix delivery and coordinated advisory publication within **30 calendar days** for confirmed vulnerabilities.

### Data Privacy & Architectural Security Invariants

- **Local-First & Zero External Network Egress (`INV-GATE-04`):** `condition-gates` operates entirely offline. It persists state strictly via USMC (if present) or local SQLite (`~/.condition-gates/gates.db`). No telemetry, analytics, or external API calls are made.
- **Shell-Free Native Process Boundary (`CWE-78` / `CWE-88` / `CWE-426`):** `UsmcStore` invokes the `usmc` binary directly with `shell=False`, `stdin=DEVNULL`, strict agent-identifier option guards, and absolute `PATH` resolution (excluding relative CWD entries).
- **Lossless Record Encoding & Fail-Closed Integrity (`CWE-150` / `INV-FILTER-06`):** Versioned USMC records (`format=json-v1`) JSON-encode all text fields and escape structural delimiters (`|`, line breaks) so user or tool text can never inject gate fields. Corrupted, duplicate-key, or unknown-status records raise `GateIntegrityError` fail-closed and never trigger an automatic fallback to an empty SQLite database.
- **Terminal Lifecycle & Proof Enforcement (`INV-GATE-02`):** Only `OPEN` (`OFFEN`) gates can transition once to `MET` (`ERFÜLLT`, requiring non-empty empirical evidence) or `DROPPED` (`VERWORFEN`), stamped with timezone-aware UTC ISO-8601 timestamps.
- **Unprivileged User Mode & Isolated File Creation (`RunAsInvoker`, `CWE-59` / `CWE-732`):** All operations execute within standard user privileges. `SqliteStore` rejects symlink and directory database targets and creates new state directories/files with restrictive user-only permissions (`0700` / `0600` on POSIX) without altering pre-existing shared parent directories.

---

## Deutsch

### Unterstützte Versionen

Aktuell erhalten der `main`-Branch sowie die jüngste Release-Linie Sicherheitsaktualisierungen.

| Version | Unterstützt        |
| ------- | ------------------ |
| 0.1.x   | :white_check_mark: |

### Meldung von Sicherheitslücken

Bitte melde Sicherheitslücken (z. B. Umgehung der Evidenzpflicht, Fälschung von Gate-Datensätzen, Subprozess-Argumentinjektion oder unautorisierte Dateizugriffe) vertraulich über **GitHub Security Advisories** ([Sicherheitslücke privat melden](https://github.com/open201miles/condition-gates/security/advisories/new) im Reiter *Security* dieses Repositories).

Erstelle für unveröffentlichte Schwachstellen **keine** öffentlichen Issues oder Pull Requests.

#### Verbindliche Reaktions- und Behebungsfristen (SLA — `INV-SLA-10`)
- **Eingangsbestätigung:** Innerhalb von **48 Stunden** nach Eingang der Meldung.
- **Triage & Ersteinschätzung:** Innerhalb von **5 Werktagen**.
- **Behebungsziel & Offenlegung:** Bereitstellung eines verifizierten Patches und koordinierte Veröffentlichung eines Security Advisory innerhalb von **30 Kalendertagen** bei bestätigten Sicherheitslücken.

### Datenschutz & Architektonische Sicherheitsinvarianten

- **Local-First & Null Netzwerk-Egress (`INV-GATE-04`):** `condition-gates` arbeitet vollständig lokal. Zustände werden ausschließlich über USMC (sofern installiert) oder lokal in SQLite (`~/.condition-gates/gates.db`) gespeichert — ohne Telemetrie, Analytik oder externe API-Aufrufe.
- **Shell-freie Prozessgrenze (`CWE-78` / `CWE-88` / `CWE-426`):** `UsmcStore` startet die `usmc`-Binärdatei direkt mit `shell=False`, `stdin=DEVNULL`, strikter Agent-ID-Optionsprüfung und absoluter `PATH`-Auflösung ohne relatives Arbeitsverzeichnis.
- **Verlustfreie Datensatzkodierung & Fail-Closed-Integrität (`CWE-150` / `INV-FILTER-06`):** Versionierte USMC-Einträge (`format=json-v1`) kodieren alle Textfelder als JSON-Strings und maskieren Trennzeichen (`|`, Zeilenumbrüche), sodass Freitext keine Statusfelder überschreiben kann. Beschädigte oder mehrdeutige Datensätze lösen `GateIntegrityError` aus und weichen niemals still auf eine leere SQLite-Datenbank aus.
- **Terminaler Lebenszyklus & Evidenzpflicht (`INV-GATE-02`):** Ausschließlich offene Gates (`OFFEN`) können genau einmal erfüllt (`ERFÜLLT`, nur mit nicht-leerer Werkzeug-Evidenz) oder verworfen (`VERWORFEN`) werden; Zeitstempel werden zonenbewusst in UTC (ISO-8601) erfasst.
- **Unprivilegierter Benutzermodus & Dateischutz (`RunAsInvoker`, `CWE-59` / `CWE-732`):** Alle Operationen laufen ohne Administrator- oder Root-Rechte. `SqliteStore` weist Symlinks und Verzeichnisse als Datenbankziel ab und legt neue Speicherordner/-dateien mit restriktiven Berechtigungen (`0700` / `0600` unter POSIX) an, ohne bestehende übergeordnete Verzeichnisse zu verändern.
