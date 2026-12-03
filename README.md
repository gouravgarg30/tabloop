# Tabloop: Browser History and Tab Cycle Engine

A Python + Flask browser simulator built with **0% JavaScript** that visualizes a **Doubly Linked List** (per-tab browsing history) and a **Circular Doubly Linked List** (tab ring), complete with an **8-check Validator**, **Chaos Test Bench**, and **Action Audit Log**.

## Project Files

- `engine.py` — Pure standard-library (`datetime`, `random`) data structures and runtime (`PageNode`, `History`, `Tab`, `TabRing`, `Validator`, `LogEntry`, `AuditLog`, `BrowserEngine`).
- `app.py` — Flask routes using Post/Redirect/Get (PRG), one global `BrowserEngine`, 6 fixed bookmarks, and `.txt` log export.
- `templates/index.html` — Single-page Jinja2 dashboard with CSS and inline SVG (zero `<script>` tags).
- `test_engine.py` — 27 plain `assert` tests covering history, tab ring, URL checking, chaos faults, validator checks, Auto-Heal, Floyd cycle detection, bounded walks, and audit log export.
- `JUDGE_QA.md` — Concise answers to common hackathon judge and code-reviewer questions.

## Quick Start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 app.py
```

Open `http://127.0.0.1:5000` in your browser.

## Run Automated Engine Tests

```bash
python3 test_engine.py
```

Expected output: `27 passed, 0 failed, 27 total`.
