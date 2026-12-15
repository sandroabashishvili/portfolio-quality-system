# Project Quality & Release Inspector

[![CI](https://github.com/sandroabashishvili/portfolio-quality-system/actions/workflows/ci.yml/badge.svg)](https://github.com/sandroabashishvili/portfolio-quality-system/actions/workflows/ci.yml)

![Quality and release dashboard](assets/images/dashboard.png)

Eine konfigurationsgesteuerte QA-Plattform für mehrere Websites, Dashboards und Python-Anwendungen. Sie bündelt technische Prüfungen, vergleicht Scan-Ergebnisse und unterstützt eine klare Release-Entscheidung, ohne den geprüften Quellcode automatisch zu verändern.

> inspect → compare → prioritize → report → release decision

## Welches Problem löst das Projekt?

Mit wachsender Projektzahl werden manuelle Kontrollen schnell unübersichtlich: Links, Responsive-Verhalten, Tests, SEO, Accessibility, Security-Hinweise und Codequalität müssen immer wieder einzeln geprüft werden.

Der Inspector bringt diese Prüfungen in einen gemeinsamen Workflow und beantwortet pro Projekt drei zentrale Fragen:

1. **Was hat sich seit dem letzten Scan verändert?**
2. **Welche Probleme sind wirklich wichtig oder release-blockierend?**
3. **Ist das Projekt bereit für Veröffentlichung?**

Das Ergebnis ist ein nachvollziehbares Verdict: **READY**, **READY WITH WARNINGS** oder **NOT READY**.

## Was das System prüft

- Datei- und Git-Hygiene sowie Secret-Erkennung
- Veraltete/zurückgezogene Marken-URLs (`forbidden_strings`) und unerwünschte Share-Tracking-Parameter (`?si=`, `?mp_source=`)
- HTML, interne Links, Assets und strukturierte Daten
- SEO, `robots.txt`, Sitemap, Open Graph & Social-Card-Formatprüfung (`og:image` / echte WebP- & Größenkontrolle)
- exakte Google-Analytics-ID sowie Basic-Consent-Verhalten: kein Google-Request vor Zustimmung, Laden erst nach Freigabe
- Python-Codequalität und ausgewählte Security-/Dependency-Prüfungen
- JavaScript-Syntax und projektspezifische Tests
- Responsive-Verhalten in Browsern (Chromium, Firefox, WebKit) inkl. Geometrie- & Reihenfolgeprüfung geöffneter Mobilmenüs sowie moderner `light-dark()`-Theme-Erkennung
- Accessibility mit axe-core
- Lighthouse-Werte für Performance, Accessibility, Best Practices und SEO
- visuelle Regressionen gegen ausdrücklich freigegebene Baselines
- lokale Automatisierung, Publish-Skripte und ausgewählte Workflows
- Scan-Historie mit New / Fixed / Unchanged / Regression

## Warum konfigurationsgesteuert?

Neue Projekte werden über JSON-Konfiguration eingebunden. Ein statisches Webprojekt, ein Flask-CRM und ein JavaScript-Dashboard können dadurch denselben Core verwenden, ohne dass für jedes Projekt ein neues Prüfwerkzeug geschrieben werden muss.

Unterstützte Profile:

| Profil | Typischer Einsatz |
|---|---|
| `static_website` | Portfolio, Landingpage, redaktionelle Website |
| `flask_web_app` | Python-/Flask-Anwendung |
| `javascript_dashboard` | interaktives Dashboard |
| `python_automation` | Datenpipeline, Automation oder CLI |
| `documentation` | Dokumentationsprojekt |
| `custom` | projektspezifische Erweiterung |

Nur wenn ein Projekt eine wirklich einzigartige Prüfung benötigt, wird ein kleiner Adapter ergänzt.

## Architektur

```mermaid
flowchart LR
    A["Project Registry<br/>(JSON Config + Profiles)"] --> B["Static & Security Checks<br/>HTML · Links · SEO · Stale URLs<br/>Git Hygiene · Ruff · Bandit"]
    A --> C["Runtime & Browser Checks<br/>Playwright (3 Engines)<br/>axe-core · Lighthouse · Baselines"]
    B --> D["Policy & Scoring Engine<br/>Severity · Release Verdict"]
    C --> D
    D --> E["History Diff<br/>New · Fixed · Regressions"]
    E --> F["Outputs<br/>HTML Dashboard + JSON Report"]
```

Wichtige Module:

- `quality_system/checks.py` – statische, Python-, Git-, SEO- und Dependency-Prüfungen
- `quality_system/checks_operations.py` – Automation, Workflows und externe Links
- `quality_system/runner.py` – lokale Server, Browser und Lighthouse
- `quality_system/policy.py` – Prioritäten, Health Score und Release Verdict
- `quality_system/history.py` – Scan-Historie und Before/After
- `quality_system/report.py` – HTML- und JSON-Berichte
- `quality_system/adapters/` – optionale projektspezifische Erweiterungen

## Externe Repositories

Fremde GitHub-Repositories können im Inspector als externe Projekte markiert werden. In diesem Modus werden statische Prüfungen ausgeführt, aber projektdefinierte Befehle und Runtime-Prüfungen nicht automatisch gestartet.

```json
{
  "id": "external-project",
  "name": "External Project",
  "path": "../../external/example-project",
  "profile": "custom",
  "external": true
}
```

Bei `external: true` werden insbesondere `project_commands`, `test_command`, `start_command`, Generator-Contracts, Custom-Adapter sowie Browser- und Lighthouse-Runs übersprungen. Datei-, Struktur-, HTML/SEO-, JSON/XML-, Workflow- und Python-AST-Prüfungen bleiben aktiv. Geheimnismuster werden in lokalen Textdateien gesucht; Git-Status und Index werden nicht aufgerufen.

Externe Projekte starten keine Subprozesse und keine Netzwerkprüfungen. Auch pip-audit, Node, Ruff, Bandit, Radon, Vulture und jscpd werden übersprungen. Berichte markieren ausgelassene Prüfungen als Info mit „Skipped“, niemals als bestanden. Ohne blockierende Befunde lautet das Urteil „STATIC REVIEW ONLY“, nicht „READY“. Symbolische Links, Spezialdateien und konfigurierte Pfade außerhalb des Projektordners führen zum Abbruch der statischen Prüfung.

Dies ist keine Sandbox: nur unveränderte lokale Checkouts untersuchen, keine parallel manipulierten Verzeichnisse. Parserfehler und Ressourcenlimits sind damit nicht vollständig isoliert. Die Inspector-Konfiguration wird vom Betreiber verwaltet; fremde Konfigurationen nicht ungeprüft übernehmen. Interne Projekte behalten ihr bisheriges Verhalten.

## Quick und Full

**Quick** ist für die tägliche Entwicklung gedacht: Kernprüfungen, Projekt-Tests und Browserkontrolle.

```bash
bash scripts/run_quick.sh
```

Offline:

```bash
bash scripts/run_quick.sh --offline
```

**Full** ergänzt tiefere Code-, Security-, Browser-, Accessibility-, Visual- und Lighthouse-Prüfungen und ist für eine Release-Entscheidung gedacht.

```bash
bash scripts/run_full.sh
```

Ein einzelnes Projekt:

```bash
bash scripts/run_quick.sh --project company-site
bash scripts/run_full.sh --project crm
```

## Installation

Voraussetzungen: Python 3.12+, npm und Internet für die Erstinstallation.

```bash
git clone <repository-url>
cd quality-system
bash scripts/setup.sh
```

Danach laufen die meisten Prüfungen lokal. Nur Live-URL-Prüfungen, Vulnerability-Datenbanken und externe Ressourcen benötigen Internet.

## Ein Projekt hinzufügen

1. `config/projects.example.json` nach `config/projects.local.json` kopieren.
2. Projektname, Pfad und Profil eintragen.
3. Gewünschte Browser-Routen, Tests und Regeln ergänzen.
4. Quick- oder Full-Scan starten.

Minimalbeispiel:

```json
{
  "id": "company-site",
  "name": "Company Website",
  "path": "../company-site",
  "profile": "static_website",
  "live_url": "https://example.com/",
  "analytics_measurement_id": "G-XXXXXXXXXX",
  "analytics_consent_mode": "basic",
  "browser_paths": ["/", "/contact/"],
  "lighthouse_path": "/",
  "required_files": ["index.html", "robots.txt", "sitemap.xml"]
}
```

## Release-Logik

Findings behalten ihren technischen Status und erhalten zusätzlich eine Priorität:

- **Critical** – sofort prüfen, standardmäßig release-blockierend
- **High** – schweres Funktions-, Security- oder Responsive-Problem
- **Medium** – wichtig, aber nicht immer blockierend
- **Low** – Maintainability oder Verbesserung
- **Info** – Hinweis ohne Handlungsdruck

Standardentscheidung:

- **NOT READY** – Critical-Finding oder blockierender High-Error
- **READY WITH WARNINGS** – keine Blocker, aber offene Hinweise
- **READY** – keine offenen Errors oder Warnings
- **INCOMPLETE** – erforderliche Evidenz fehlt oder ein Check wurde übersprungen / konnte nicht ausgeführt werden. Der Health Score ist dann `N/A`, nicht 100. CI und CLI liefern Exit-Code 1.

Findings führen zusätzlich `status`: `passed`, `failed`, `completed` (ausgeführt,
ohne eigenes Pass-Urteil), `skipped` oder `unavailable`. Technische Severity und
Ausführungsstatus sind getrennt: ein nicht installiertes Tool ist kein bestandenes
Prüfergebnis. Bestehende Browser-Ergebnisse werden aus ihren Meldungen konservativ
klassifiziert; neue Checks sollten ihren Status ausdrücklich setzen.

Profile definieren `required_checks`; Projekte können diese Liste überschreiben.
Beispiel: `"required_checks": ["inventory", "html", "browser"]`. Namen beziehen
sich auf Check-Kategorien im Bericht. Quick/Offline ist keine vollständige
Release-Freigabe, wenn notwendige Prüfungen fehlen. Externe Projekte bleiben
`STATIC REVIEW ONLY`.

Timeouts beenden die eigene Prozessgruppe des Tools. Fehlende Programme und
Ausnahmen einzelner Checks werden als `unavailable` erfasst; unabhängige Checks
und die Berichtserstellung laufen weiter. Dies ist keine Garantie gegen einen
Absturz des Inspectors selbst oder fehlenden Speicherplatz.

Projektbefehle und `test_command` erhalten ebenfalls `start_env`, bevor Tests
Module importieren. `{artifacts_dir}` verweist dabei auf ein eigenes temporäres
Testverzeichnis, das danach entfernt wird; `{project_path}` bleibt der Projektpfad
und `{port}` ist 0. Browser-Starts behalten ihr separates Artefaktverzeichnis.
Damit isoliert z. B. `CRM_DB_PATH={artifacts_dir}/test.sqlite3` auch Datenbankzugriffe
während der Test-Discovery. Ohne korrekt konfigurierte Umgebungsvariablen sind
beliebige Projektbefehle weiterhin nicht automatisch sicher oder sandboxed.

## Reports und Historie

Nach einem Scan entstehen unter anderem:

```text
reports/latest.html
reports/latest.json
reports/latest-summary.json
history/scans/
history/index.json
```

Das Dashboard zeigt Health Score, Verdict, wichtigste Findings und Veränderungen gegenüber früheren Scans.

Vergleiche verwenden nur Scans mit gleichem Modus, Offline-Status, Projektumfang
und Konfigurations-Fingerprint. Ein verschwundener Befund gilt nur dann als
`fixed`, wenn seine Check-Kategorie erneut abgeschlossen wurde. Andernfalls ist
er `unverified`. Alte Scans ohne Fingerprint sind nicht mit neuen Scans vergleichbar.

Nach erfolgreichem Schreiben der Berichte wird generierter Altbestand begrenzt:
die neuesten 5 Artefaktverzeichnisse, 30 History-Scans und 30 datierte Report-Dateien
(ungefähr 10 Report-Sätze) bleiben mindestens erhalten. Ältere Einträge werden nur
entfernt, wenn sie außerdem älter als 30 Tage sind. `latest.*`, `history/index.json`,
Quellcode, Konfiguration, freigegebene `baselines/`, Symlinks und unbekannte Namen
werden nicht gelöscht. Alte History-Einträge können auf entfernte Screenshots zeigen.
Die Regel ist keine harte Speicherobergrenze; die Mindestbestände bleiben erhalten.

## Selbstprüfung

Im gemeinsamen `workspace-tools`-Repository läuft der GitHub-Workflow unter
`.github/workflows/code-quality.yml` (Repository-Wurzel), mit Arbeitsverzeichnis
`code_quality`. Pushes auf `main`, Pull Requests für diesen Ordner und manuelle
Starts prüfen Python-Lint, Python-/JavaScript-Regressionen und den Start der drei
Browser-Engines. Das ist die Selbstprüfung des Inspectors, kein vollständiger
Scan der lokalen Portfolio-Projekte; private Pfade/Konfigurationen fehlen in CI.

```bash
.venv/bin/python -m pytest -q
node --test browser/tests/*.test.mjs
.venv/bin/ruff check quality_system tests
```

## Grenzen

- Automatisierte Tests ersetzen keine fachliche Produktprüfung.
- Axe und Lighthouse finden nicht jedes UX- oder Accessibility-Problem.
- Eine visuelle Änderung kann beabsichtigt sein und muss von einem Menschen bewertet werden.
- Externe Dienste können automatisierte Linkprüfungen blockieren.
- Der Inspector nimmt bewusst keine automatischen Änderungen am geprüften Projekt vor.

## Portfolio-Einordnung

**Project Quality & Release Inspector** demonstriert, wie mehrere unterschiedliche Projekte über einen gemeinsamen, nachvollziehbaren QA- und Release-Prozess geprüft werden können.

Der Fokus liegt nicht auf möglichst vielen einzelnen Tools, sondern auf der Verbindung von **Prüfung → Vergleich → Priorisierung → Entscheidung**.

## Autor

Sandro Abashishvili

[Portfolio](https://sandro-abashishvili.de/) ·
[GitHub](https://github.com/sandroabashishvili)


## Local workspace tool

Located at `~/workspace_tools/code_quality`. Code checks only. GitHub uploads are handled independently by `../github_sync/run.sh`. The former public repository is being retired.
