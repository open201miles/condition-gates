# -*- coding: utf-8 -*-
"""Vertragstests für Repository-Metadaten, Bilinguale READMEs, Invarianten und Supply-Chain-Gates."""

import json
import re
import subprocess
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib  # type: ignore[no-redef]

import condition_gates

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_pyproject_metadata_completeness():
    pyproject_file = REPO_ROOT / "pyproject.toml"
    assert pyproject_file.is_file(), "pyproject.toml muss existieren"

    data = tomllib.loads(pyproject_file.read_text(encoding="utf-8"))
    project = data.get("project", {})

    assert project.get("name") == "condition-gates"
    assert project.get("version") == condition_gates.__version__
    assert project.get("license") == "MIT"
    assert project.get("requires-python") == ">=3.10"
    assert project.get("dependencies") == []

    classifiers = project.get("classifiers", [])
    assert not any(c.startswith("License ::") for c in classifiers), "PEP 639 verbietet License-Classifier neben SPDX-String"
    assert "Typing :: Typed" in classifiers

    urls = project.get("urls", {})
    for key in (
        "Homepage",
        "Documentation",
        "Repository",
        "Issues",
        "Changelog",
        "Security",
        "Third-Party Licenses",
        "Organization",
        "Umbrella",
        "LLM Ready",
    ):
        assert key in urls
    assert "Marketing Log" not in urls
    assert "condition-gates" in project.get("scripts", {})


def test_pep561_py_typed_and_no_relative_basetemp():
    py_typed = REPO_ROOT / "condition_gates" / "py.typed"
    assert py_typed.is_file(), "PEP-561-Marker condition_gates/py.typed muss existieren"

    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    pkg_data = data.get("tool", {}).get("setuptools", {}).get("package-data", {})
    assert "py.typed" in pkg_data.get("condition_gates", [])

    pytest_opts = data.get("tool", {}).get("pytest", {}).get("ini_options", {})
    addopts = pytest_opts.get("addopts", "")
    assert "--basetemp" not in addopts, "Relatives --basetemp ist in addopts verboten (CWD-Löschgefahr)"
    assert ".pytest_temp" in pytest_opts.get("norecursedirs", [])


def test_version_parity():
    pkg_version = condition_gates.__version__

    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["version"] == pkg_version

    manifest_file = REPO_ROOT / "ellmos-module.v2.json"
    if manifest_file.is_file():
        manifest_data = json.loads(manifest_file.read_text(encoding="utf-8"))
        assert manifest_data.get("version") == pkg_version


def test_readme_bilingual_files_and_badges():
    en_readme = REPO_ROOT / "README.md"
    de_readme = REPO_ROOT / "README_de.md"

    assert en_readme.is_file(), "README.md muss existieren"
    assert de_readme.is_file(), "README_de.md muss existieren"

    en_text = en_readme.read_text(encoding="utf-8")
    de_text = de_readme.read_text(encoding="utf-8")

    assert "README_de.md" in en_text
    assert "README.md" in de_text

    for text in (en_text, de_text):
        assert "img.shields.io/badge/python" in text
        assert "img.shields.io/badge/license" in text
        assert "img.shields.io/badge/tests" in text
        assert "img.shields.io/badge/code%20style-ruff" in text
        assert "format=json-v1" in text


def test_mermaid_diagrams_present_and_strictly_quoted():
    """Prüft, ob Architektur- und Sequenzdiagramme vorhanden und HOOK-BANNER-ASSET-01 konform sind."""
    en_text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    de_text = (REPO_ROOT / "README_de.md").read_text(encoding="utf-8")

    for lang, text in [("EN", en_text), ("DE", de_text)]:
        assert "```mermaid" in text, f"{lang} README muss Mermaid-Blöcke enthalten"
        assert "flowchart TD" in text or "graph TD" in text, f"{lang} README muss Flowchart enthalten"
        assert "sequenceDiagram" in text, f"{lang} README muss sequenceDiagram enthalten"
        assert "autonumber" in text, f"{lang} sequenceDiagram muss autonumber nutzen"

        edge_matches = re.findall(r"(?:--+>|<-+>|-\.-+>|==+>)\|([^|\r\n]+)\|", text)
        for label in edge_matches:
            stripped = label.strip()
            if any(c in stripped for c in "()[]{}<>&:"):
                assert stripped.startswith('"') and stripped.endswith('"'), (
                    f"In {lang} README ist Kantenbeschriftung {stripped!r} nicht in doppelte Anführungszeichen gesetzt!"
                )


def test_governance_invariants_documented():
    en_text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    de_text = (REPO_ROOT / "README_de.md").read_text(encoding="utf-8")

    for idx in range(1, 9):
        inv = f"INV-GATE-0{idx}"
        assert inv in en_text, f"{inv} fehlt in README.md"
        assert inv in de_text, f"{inv} fehlt in README_de.md"


def test_context_and_marketing_artifacts():
    llms_file = REPO_ROOT / "llms.txt"
    assert llms_file.is_file(), "llms.txt muss im Repository-Root existieren"
    llms_text = llms_file.read_text(encoding="utf-8")
    assert "condition-gates" in llms_text
    assert "GateBook" in llms_text

    proc = subprocess.run(
        ["git", "ls-files", "MARKETING-LOG.txt"],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
        check=False,
    )
    assert proc.stdout.strip() == "", "MARKETING-LOG.txt darf NICHT in Git getrackt sein!"


def test_public_release_readiness_and_todo_status():
    private_file = REPO_ROOT / "PRIVATE.txt"
    assert not private_file.exists(), "PRIVATE.txt darf nach Freigabe D-20261107-014 nicht mehr existieren"
    manifest_data = json.loads((REPO_ROOT / "ellmos-module.v2.json").read_text(encoding="utf-8"))
    assert manifest_data.get("visibility") == "public"

    todo_text = (REPO_ROOT / "TODO.md").read_text(encoding="utf-8")
    assert "## STATUS" in todo_text
    assert "| Category | Status | Notes |" in todo_text


def test_ci_and_dependabot_workflows():
    ci_file = REPO_ROOT / ".github" / "workflows" / "ci.yml"
    assert ci_file.is_file(), ".github/workflows/ci.yml muss existieren"
    content = ci_file.read_text(encoding="utf-8")

    assert "ubuntu-latest" in content
    assert "windows-latest" in content
    for ver in ('"3.10"', '"3.11"', '"3.12"', '"3.13"'):
        assert ver in content
    assert "actions/checkout@v4" in content
    assert "persist-credentials: false" in content
    assert "actions/setup-python@v5" in content
    assert "compileall" in content
    assert "ruff check" in content
    assert "pytest" in content

    dep_file = REPO_ROOT / ".github" / "dependabot.yml"
    assert dep_file.is_file(), ".github/dependabot.yml muss existieren"
    dep_text = dep_file.read_text(encoding="utf-8")
    assert 'package-ecosystem: "pip"' in dep_text
    assert 'package-ecosystem: "github-actions"' in dep_text
    assert 'interval: "weekly"' in dep_text


def test_stale_and_welcome_workflows():
    stale_content = (REPO_ROOT / ".github" / "workflows" / "stale.yml").read_text(encoding="utf-8")
    assert "actions/stale@v9" in stale_content
    assert "cron:" in stale_content

    welcome_content = (REPO_ROOT / ".github" / "workflows" / "welcome.yml").read_text(encoding="utf-8")
    assert "actions/first-interaction@v3" in welcome_content
    assert "actions/checkout" not in welcome_content


def test_gitignore_data_gate_and_secret_patterns():
    gitignore = REPO_ROOT / ".gitignore"
    assert gitignore.is_file(), ".gitignore muss existieren"
    content = gitignore.read_text(encoding="utf-8")

    for required in (
        "__pycache__/",
        "*.pyc",
        ".env",
        "*.db",
        "*.sqlite*",
        "*.bachdb*",
        "*export*.csv",
        "*dump*",
        "TO-DECIDE-USER*",
        ".venv/",
        ".idea/",
        ".vscode/",
        "data/",
        "*conflicted copy*",
        "*-ASUS*",
        "*-IDEAPAD-GEI*",
        "*-WORKSTATION*",
        "LOCK*.txt",
        "LOCK-CACHE*",
        "CONFLICT_REVIEW_LOG*",
        "MARKETING-LOG.txt",
        "credentials.json",
        "tokens.json",
        "*.pem",
        "*.key",
    ):
        assert required in content, f"Pflichteintrag {required!r} fehlt in .gitignore"

    probe = subprocess.run(
        [
            "git",
            "check-ignore",
            "--no-index",
            ".env",
            "runtime.db",
            "audit.sqlite3",
            "backup.bachdb",
            "users_export.csv",
            "mem_dump.sql",
            "TO-DECIDE-USER.txt",
            "credentials.json",
            "tokens.json",
            "private.pem",
        ],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
        check=False,
    )
    ignored = {line.strip() for line in probe.stdout.splitlines() if line.strip()}
    assert len(ignored) == 10


def test_pyproject_python_313_classifier_and_settings():
    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    classifiers = data.get("project", {}).get("classifiers", [])

    assert "Programming Language :: Python :: 3.13" in classifiers
    license_files = data.get("project", {}).get("license-files", [])
    assert "LICENSE" in license_files
    assert "THIRD_PARTY_LICENSES.md" in license_files

    pytest_opts = data.get("tool", {}).get("pytest", {}).get("ini_options", {})
    assert pytest_opts.get("minversion") == "7.0"
    assert "norecursedirs" in pytest_opts


def test_security_policy_bilingual_and_30d_sla_contract():
    content = (REPO_ROOT / "SECURITY.md").read_text(encoding="utf-8")

    assert "## English" in content
    assert "## Deutsch" in content
    assert "Supported Versions" in content
    assert "Unterstützte Versionen" in content
    assert "0.1.x" in content
    assert "48 hours" in content and "48 Stunden" in content
    assert "5 business days" in content and "5 Werktagen" in content
    assert "30 calendar days" in content and "30 Kalendertagen" in content
    assert "https://github.com/open201miles/condition-gates/security/advisories/new" in content


def test_third_party_licenses_and_zero_personal_paths():
    content = (REPO_ROOT / "THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8")

    assert "dependencies = []" in content
    assert "Zero-Copyleft Guarantee" in content
    assert "RunAsInvoker" in content
    assert "INV-GATE-01" in content
    assert "INV-LOCAL-01" in content
    assert "30-calendar-day" in content

    user_path_re = re.compile(r"(?:[A-Za-z]:[\\/]+Users[\\/]+|/c/Users/|/home/|/Users/)(?:lukas|User)\b", re.IGNORECASE)
    secret_re = re.compile(r"(?:sk-[A-Za-z0-9]{20,}|gh[po]_[A-Za-z0-9]{36,}|-----BEGIN [A-Z0-9_\s-]*PRIVATE KEY-----)")
    proc = subprocess.run(
        ["git", "ls-files"],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
        check=True,
    )
    for rel in proc.stdout.splitlines():
        if rel.lower().endswith((".png", ".jpg", ".ico")):
            continue
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert not user_path_re.search(text), f"Persönlicher Pfad in {rel}"
        assert not secret_re.search(text), f"Secret-Muster in {rel}"


def test_standalone_launcher_contract(tmp_path):
    launcher = REPO_ROOT / "gates.py"
    assert launcher.is_file(), "gates.py muss existieren"

    isolated_db = tmp_path / "launcher_doctor.db"
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            "-X",
            "utf8",
            str(launcher),
            "--backend",
            "sqlite",
            "--db",
            str(isolated_db),
            "doctor",
            "--json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=str(tmp_path),
        check=False,
    )
    assert proc.returncode == 0, f"gates.py doctor fehlgeschlagen: {proc.stderr}"
    data = json.loads(proc.stdout)
    assert data["meta"]["backend"] == "sqlite"
    assert data["diagnostics"]["gate_count"] == 0
