# Tabloop: Browser History and Tab Cycle Engine — Project Blueprint (`project.md`)

> **Source:** Tabloop Product Requirements Document (PRD), v1.0 (describes v10 build)  
> **Context:** College Hackathon 2026 — Problem Statement 2  
> **Author:** Gourav Garg (1st-year B.Tech CSE, Polaris School of Technology)  
> **Stack:** Python 3 (standard library only for the core engine), Flask, Server-rendered HTML/CSS + inline SVG (**0% JavaScript**)  
> **Runtime URL:** `http://127.0.0.1:5000`

---

## 1. Executive Summary

**Tabloop** is a local, single-user educational browser simulator designed to make classic linked data structures visually inspectable in real time.

- **Per-Tab Browsing History:** Each tab stores its visited pages in a **Doubly Linked List** (`History` of `PageNode`s), making `Back` and `Forward` $O(1)$ pointer moves and visibly truncating forward history when visiting a new page after going back.
- **Multi-Tab Cycling:** Open tabs sit in a **Circular Doubly Linked List** (`TabRing` of `Tab`s), so `Next Tab` and `Prev Tab` wrap seamlessly around both ends in $O(1)$ without boundary `if` branches.
- **Self-Verifying & Self-Healing:** After every action (and on every page render), an **8-check `Validator`** audits both data structures, updates a persistent `AuditLog`, and powers a **Chaos Test Bench** (`Inject Pointer Bug` + `Auto-Heal`) so hackathon judges can watch structural corruption get detected and repaired live.

---

## 2. Hard Constraints & Non-Goals

### 2.1 Engineering Constraints
| Constraint | Rule |
|---|---|
| **Python & Flask only** | `requirements.txt` contains a single dependency: `flask`. |
| **Pure stdlib engine** | `engine.py` imports **only** Python standard library modules (`datetime`, `random`, etc.) and contains **zero** Flask/web code. |
| **0% JavaScript** | `templates/index.html` must contain **no `<script>` tag** anywhere. Every user action is an HTML `<form>` `POST` using **Post/Redirect/Get (PRG)** (except `/export`). |
| **Pure Python OOP** | Explicit classes: `PageNode`, `History`, `Tab`, `TabRing`, `Validator`, `LogEntry`, `AuditLog`, `BrowserEngine`. |
| **Complexity documentation** | Every public method has a docstring stating its Big-O time (and space, where relevant) complexity. |
| **Bounded traversals** | No walk may ever infinite-loop on a corrupted list (page walk capped at `size + 2`, tab walk capped at `tab_count`, Floyd's loop check always terminates). |
| **In-memory single engine** | One global `BrowserEngine` instance lives in `app.py`; state resets on server restart. |

### 2.2 Explicit Non-Goals
- Not a real browser engine (no custom HTML rendering, cache, cookies, downloads manager, private mode, or extensions).
- No user accounts, database, analytics, or persistence between restarts.
- No multi-user session isolation (single global engine for demo use).
- No reload button, zoom, drag-and-drop, or tab reordering.
- Not a security scanner (does not classify site safety).
- Decorative `0x...` addresses on History X-Ray cards are computed from tab ID and position—they are not real C/Python memory pointers.

---

## 3. Target Users & User Stories

| Persona | Goal | Interaction |
|---|---|---|
| **Hackathon Judge** | Verify data structures work in ≤ 2 minutes | Follows the 2-minute live demo script |
| **Teacher / Code Reviewer** | Confirm code matches DSA theory | Reads docstrings in `engine.py`, runs `python test_engine.py` |
| **Student Team** | Maintain, explain, and extend code | Uses `README.md` and `JUDGE_QA.md` |
| **Casual Visitor** | Experience browser-like navigation | Types URLs and clicks bookmarks |

- **US-1:** Type a URL (or pick a bookmark) and see the page appear in the viewport (`FR-1`, `FR-15`).
- **US-2:** Use `Back` and `Forward` to move the current pointer, with buttons disabled/greyed out at list boundaries (`FR-2`, `FR-3`).
- **US-3:** Visit a new URL after pressing `Back`, truncating forward pages and seeing the exact cut count in the audit log (`FR-4`).
- **US-4:** Press `Next Tab` on the last tab and wrap cleanly to the first tab (`FR-8`).
- **US-5:** Inject a pointer bug on purpose, see the exact failed validator check(s) in red, and repair everything with one click (`FR-9`, `FR-10`, `FR-11`).
- **US-6:** Export the full audit log as a `.txt` file and run all automated engine tests with one command (`FR-13`, Section 10).
- **US-7:** Open any of the 6 bookmarked sites in one click (`FR-14`).

---

## 4. Repository File Architecture

```text
tabloop/
├── engine.py              # ~620 lines — Core DSA & runtime logic (stdlib only)
├── app.py                 # ~130 lines — Flask routes, global engine, bookmarks, export
├── templates/
│   └── index.html         # Single-page Jinja2 UI (HTML forms + CSS + inline SVG, 0 JS)
├── test_engine.py         # ~330 lines — 27 plain assert tests + CLI runner
├── requirements.txt       # Single line: flask
├── README.md              # Setup, run, and test instructions
└── JUDGE_QA.md            # Prepared answers for likely judge questions
```

---

## 5. Data Structure & Engine Design (`engine.py`)

### 5.1 URL Normalization (`clean_url`)
- Rejects:
  - Blank or whitespace-only strings
  - Inputs containing spaces (e.g., `"two words"`)
  - Schemes other than `http` or `https` (e.g., `ftp://...`)
- Behavior on invalid input: raises `ValueError` (caught by `BrowserEngine.visit`), returns an error flash message, and mutates **nothing**.
- Behavior on missing scheme: prepends `https://` (e.g., `wikipedia.org` → `https://wikipedia.org`).

### 5.2 Per-Tab History — Doubly Linked List (`PageNode`, `History`)

```text
None <- [head: Page 1] <-> [Page 2 (current)] <-> [tail: Page 3] -> None
```

| Class | Field | Type / Meaning |
|---|---|---|
| `PageNode` | `url` | `str` — normalized URL (e.g., `https://example.com`) |
| `PageNode` | `prev` | `PageNode \| None` — older page (`None` at `head`) |
| `PageNode` | `next` | `PageNode \| None` — newer page (`None` at `tail`) |
| `History` | `head` | `PageNode \| None` — oldest page |
| `History` | `tail` | `PageNode \| None` — newest page |
| `History` | `current` | `PageNode \| None` — currently displayed page |
| `History` | `size` | `int` — expected page count |

**Operations:**
- `History.visit(url)` — **$O(1) + O(k)$**: If `current` is not `tail`, severs and counts the $k$ forward pages after `current`, appends a new `PageNode` as the new `tail` and `current`, updates `size`, and reports `"cut k forward pages"` when $k > 0$.
- `History.back()` — **$O(1)$**: Moves `current = current.prev`. If `current` is `None` or `current.prev is None`, returns `NOOP` with reason.
- `History.forward()` — **$O(1)$**: Moves `current = current.next`. If `current` is `None` or `current.next is None`, returns `NOOP` with reason.
- `History.heal()` — **$O(n^2)$ per tab**: Walks from `head`, collects visited nodes (checking each node against previously collected nodes), cuts any cycle at the real last unique node, rebuilds every `prev` and `next` link symmetrically (`head.prev = None`, `tail.next = None`), recounts `size`, and restores `current = tail` if `current` was lost or outside the repaired list.

### 5.3 Tab Ring — Circular Doubly Linked List (`Tab`, `TabRing`)

```text
        +---> [Tab 1] <---> [Tab 2] <---> [Tab 3] <---+
        |                                             |
        +---------------- (wraps) --------------------+
```

| Class | Field | Type / Meaning |
|---|---|---|
| `Tab` | `tab_id` | `int` — monotonically increasing ID (never reused) |
| `Tab` | `history` | `History` — this tab's doubly linked list of pages |
| `Tab` | `next` | `Tab` — next tab in the ring |
| `Tab` | `prev` | `Tab` — previous tab in the ring |
| `Tab` | `title` (property/helper) | Current URL truncated to **22 characters**, or `"New Tab"` if empty |
| `TabRing` | `head` | `Tab` — any anchor tab in the ring used to start walks |
| `TabRing` | `active_tab` | `Tab` — currently focused tab |
| `TabRing` | `tab_count` | `int` — number of tabs currently in the ring |
| `TabRing` | `next_id` | `int` — next ID to assign (starts at 1 or 2, strictly increasing, never reused) |

**Operations:**
- `TabRing.open_tab()` — **$O(1)$**: Creates a `Tab(next_id)` with an empty `History`, splices it into the ring right before `head` (`head.prev`) or after `active_tab` so `last.next == head` and `head.prev == last`, increments `tab_count` and `next_id`, and sets `active_tab` to the new tab.
- `TabRing.cycle_next()` — **$O(1)$**: If `tab_count <= 1`, stays put and logs a `NOOP`. Otherwise `active_tab = active_tab.next` (automatically wraps from last to first).
- `TabRing.cycle_prev()` — **$O(1)$**: If `tab_count <= 1`, stays put and logs a `NOOP`. Otherwise `active_tab = active_tab.prev` (automatically wraps from first to last).
- `TabRing.switch_to(tab_id)` — **$O(n)$**: Walks at most `tab_count` steps from `head` to find `tab_id`; if found sets `active_tab`, else `NOOP`.
- `TabRing.close_tab(tab_id)` — **$O(n)$**: If `tab_count <= 1`, refuses with message + `NOOP` ("last open tab cannot be closed"). Otherwise locates `tab_id`, unlinks it from `prev`/`next`, updates `head` if needed, sets `active_tab = closed.next` if closing the active tab, and decrements `tab_count`.

### 5.4 Cycle Detection (`has_loop`) & Bounded Walks
- **`has_loop(head)`** — **$O(n)$ time, $O(1)$ space**: Floyd's tortoise-and-hare algorithm (`slow = head`, `fast = head`). Handles `None` safely and always terminates.
- **Bounded walks (NFR-5)**:
  - History page walks terminate after `size + 2` steps.
  - Tab ring walks terminate after `tab_count` steps.

### 5.5 Chaos Injection (`BrowserEngine.inject_pointer_bug`) — $O(1)$
Randomly picks one of 3 corruption modes on the active tab's `History` (if the active tab is empty, **only** `wrong_size` is eligible):

| Bug Kind | Mutation Applied | Validator Checks That Fail |
|---|---|---|
| `break_prev` | Sets `head.next.prev = None` (or `head.prev = head` if only 1 page exists) | Check `3` (one-way link), or Check `1` (`head.prev` not `None`) for 1-page tab |
| `make_cycle` | Sets `tail.next = head` | Checks `2`, `3`, `4`, and `6` |
| `wrong_size` | Increments `history.size += 1` | Check `6` (real page count ≠ `size`) |

### 5.6 The 8 Validator Checks (`Validator.run`, `CHECK_NAMES`) — $O(T \times n)$
Runs inside `BrowserEngine._finish()` after every action **and** on `GET /`:

| # | Short Label | Exact `CHECK_NAMES` String | Failure Meaning |
|---|---|---|---|
| 1 | `Head` | `History: head has no previous page (head.prev is None)` | First page has a stray `prev` link |
| 2 | `Tail` | `History: tail has no next page (tail.next is None)` | Last page points forward to something |
| 3 | `Links` | `History: every page links both ways (next.prev is the page)` | Forward `next` link lacks matching `prev` link |
| 4 | `Floyd` | `History: Floyd finds no loop` | Cycle detected in page linked list |
| 5 | `Current` | `History: current page is inside the list` | `current` pointer is missing or detached |
| 6 | `Count` | `History: real page count equals size` | Traversed node count does not match `size` |
| 7 | `Ring` | `Tabs: walking tab_count steps from the active tab comes back to it` | Tab ring count mismatch or broken link |
| 8 | `IDs` | `Tabs: every tab links both ways and tab ids are unique` | One-way tab link or duplicate `tab_id` |

- Overall status: **`HEALTHY`** (8/8 passed) or **`BROKEN`** (< 8 passed, listing exact failed check names and diagnostic details).

### 5.7 Audit Log (`LogEntry`, `AuditLog`)
- **`LogEntry`**: Stores sequential `id`, timestamp (`time`), `action` name, `tab` identifier, `details` (e.g., `"cut 2 forward pages"`, `"NOOP: ..."`), and `status` (`PASS` or `FAIL` based on the validator result immediately after that action).
- **`AuditLog`**:
  - `append`: $O(1)$
  - `export_txt`: $O(m)$ — writes `browser_audit_log.txt` (with a header and total entry count) to the project directory and returns the path for download.
  - UI displays the **newest 15 lines** plus total count.

### 5.8 Complexity Summary Table (to match UI & Docstrings)

| Operation | Big-O | Reason |
|---|---|---|
| `Back`, `Forward` | $O(1)$ | Move `current` one pointer step |
| `Visit` | $O(1) + O(k)$ | Append 1 node; cut $k$ forward pages |
| `Open tab`, `Next tab`, `Prev tab` | $O(1)$ | Splice at `head.prev`; follow `next`/`prev` |
| `Switch tab`, `Close tab` | $O(n)$ | Walk ring up to `tab_count` to match `tab_id` |
| `Floyd loop check` | $O(n)$ time, $O(1)$ space | Slow & fast pointers |
| `Validator` (all 8 checks) | $O(T \times n)$ | $T$ tabs × $n$ pages, bounded walks |
| `Inject Pointer Bug` | $O(1)$ | Single pointer/counter mutation |
| `Auto-Heal` | $O(n^2)$ per tab | Checks each visited node against collected list |
| `AuditLog` append / export | $O(1)$ / $O(m)$ | List append / linear file write |

---

## 6. Web Layer & HTTP Routes (`app.py`)

### 6.1 Global State & Bookmarks
- Instantiates one global `engine = BrowserEngine()` at startup (starts healthy with initial tab(s); note the 2-minute demo script shows `HEALTHY pill, three tabs, 8/8 checks` or starts with 1 blank tab on fresh server start as noted in Section 8.3 — verify initial tab setup cleanly in `BrowserEngine.__init__` vs demo prep).
- **`BOOKMARKS`** (6 fixed sites):
  1. `Wikipedia` → `https://wikipedia.org` (or `https://en.wikipedia.org`)
  2. `Python Docs` → `https://docs.python.org`
  3. `MDN` → `https://developer.mozilla.org`
  4. `example.com` → `https://example.com`
  5. `GitHub*` → `https://github.com` *(asterisk: blocks iframe embedding)*
  6. `Hacker News*` → `https://news.ycombinator.com` *(asterisk: blocks iframe embedding)*

### 6.2 Route Specification (Post/Redirect/Get)

| Method | Path | Handler | Behavior | Response |
|---|---|---|---|---|
| `GET` | `/` | `index` | Runs validator, renders `templates/index.html` from `engine` state | `200 OK` HTML |
| `POST` | `/visit` | `visit` | Calls `engine.visit(url)`; stores error flash if invalid | Redirect → `/` |
| `POST` | `/back` | `back` | Calls `engine.back()` | Redirect → `/` |
| `POST` | `/forward` | `forward` | Calls `engine.forward()` | Redirect → `/` |
| `POST` | `/new-tab` | `new_tab` | Calls `engine.open_tab()` | Redirect → `/` |
| `POST` | `/switch/<int:tab_id>` | `switch_tab` | Calls `engine.switch_tab(tab_id)` | Redirect → `/` |
| `POST` | `/close/<int:tab_id>` | `close_tab` | Calls `engine.close_tab(tab_id)` (warns if last tab) | Redirect → `/` |
| `POST` | `/cycle/next` | `cycle_next` | Calls `engine.cycle_next()` | Redirect → `/` |
| `POST` | `/cycle/prev` | `cycle_prev` | Calls `engine.cycle_prev()` | Redirect → `/` |
| `POST` | `/chaos/inject` | `inject` | Calls `engine.inject_pointer_bug()` | Redirect → `/` |
| `POST` | `/chaos/heal` | `heal` | Calls `engine.auto_heal()` | Redirect → `/` |
| `POST` | `/export` | `export` | Calls `engine.audit_log.export_txt()`, returns `browser_audit_log.txt` | File download (`as_attachment=True`) |

> **PRG Rule:** Every mutating `POST` route ends with `redirect(url_for("index"))` so browser refresh never repeats an action (`NFR-4`).

---

## 7. UI & Visual Design (`templates/index.html`)

### 7.1 Layout Structure (1440×900 Target)
1. **Top Status Bar:**
   - Brand icon + **Tabloop** — *Browser History and Tab Cycle Engine*
   - Right-side status pills (`FR-18`):
     - `HEALTHY` (green) or `BROKEN` (red)
     - `Page x of y` (for active tab)
     - `N tabs`
2. **Browser Chrome Card:**
   - **Tab Strip:** Each tab rendered as a form button showing truncated title (`22` chars or `"New Tab"`) + `×` close form button (`POST /close/<tab_id>`). Active tab highlights clearly; when structure is `BROKEN`, active tab shows a red **`!`** bubble. Right side has `+` (`POST /new-tab`), `< Prev Tab`, `"wraps around"` indicator, and `Next Tab >`.
   - **Navigation Toolbar:** `<` (`Back`), `>` (`Forward`) — disabled/greyed when `prev`/`next` unavailable — URL input (`Type a web address, e.g. wikipedia.org`), and `Visit` submit button (`POST /visit`). Validation/refusal errors appear in a red alert banner.
   - **Bookmarks Bar:** 6 single-click bookmark `<form>` buttons (`Wikipedia`, `Python Docs`, `MDN`, `example.com`, `GitHub*`, `Hacker News*`) plus helper note: `* Sites block being shown inside a frame. Use the "Open in new tab" link under the page.`
3. **Two-Column Dashboard Body:**
   - **Left Column:**
     - **History DLL X-Ray (`FR-17`):**
       - Header badges: `Back and Forward O(1)`, `Visit O(1), cut O(k)`, `tab X, Y pages`, `size = N`
       - Shows up to **5 page cards** centered on `CURRENT` when possible, with `"N earlier"` / `"N later"` pills at the ends
       - Each card displays decorative `0x...` address, URL, and badges (`HEAD`, `CURRENT` in cyan, `TAIL`)
       - `next` arrows drawn above cards, `prev` arrows drawn below cards; **broken links/cards render in red**
     - **Active Viewport (`FR-15`):**
       - Displays current URL inside an `<iframe>`
       - Empty state message when active tab has no pages yet
       - `"Open in new tab"` external link (`target="_blank" rel="noopener noreferrer"`) below the frame whenever a page is loaded
   - **Right Column:**
     - **Tab Ring Visualizer (`FR-16`):**
       - Inline **SVG** circular diagram of all open tabs, `"CIRCULAR / N tabs"` center label, clockwise `next` links, and a cyan `"wraps"` arrow from the last tab back to Tab 1
       - Red **`!`** marker on affected tab if broken
       - Side legend explaining `Circular Doubly Linked List: tab N -> tab 1 wraps`
     - **Integrity Checks (`FR-9`):**
       - Score banner: `8/8 checks passed` (green) or `<N>/8 checks passed` (red)
       - Floyd loop indicator (`Floyd loop check: no loop` / `LOOP FOUND`)
       - 8 numbered check pills (`1 Head`, `2 Tail`, `3 Links`, `4 Floyd`, `5 Current`, `6 Count`, `7 Ring`, `8 IDs`)
       - When broken: red error panel listing exact `CHECK_NAMES` and diagnostic messages for every failed check
     - **Chaos Test Bench (`FR-10`, `FR-11`):**
       - Red-outlined `Inject Pointer Bug` form button + dashed ghost `Auto-Heal` form button
       - Complexity badges: `Inject O(1)` and `Auto-Heal O(n^2)`
     - **Action Audit Log (`FR-12`, `FR-13`):**
       - Displays newest **15** log entries (`#id`, timestamp, action, tab, details, `PASS`/`FAIL` badge) + total entry count
       - `Export Log (.txt)` form button (`POST /export`)

---

## 8. Functional & Non-Functional Requirements Traceability

### 8.1 Functional Requirements (`FR-1` – `FR-18`)
- **P0 (Demo-Critical):** `FR-1` (URL visit & validation), `FR-2` (Back + NOOP), `FR-3` (Forward + NOOP), `FR-4` (Forward truncation + cut count), `FR-5` (Open tab), `FR-6` (Switch tab), `FR-7` (Close tab + last-tab protection + no ID reuse), `FR-8` (Cycle Next/Prev wrap + 1-tab NOOP), `FR-9` (8-check validator after every action), `FR-12` (Audit log with newest 15 + total), `FR-15` (Viewport iframe + empty state + open in new tab).
- **P1 (Core Feature):** `FR-10` (Chaos inject 3 bug types), `FR-11` (Auto-Heal all tabs), `FR-13` (Export `browser_audit_log.txt`), `FR-14` (6 bookmarks with `*` framing note), `FR-16` (SVG Tab Ring Visualizer), `FR-17` (History X-Ray 5-card window).
- **P2 (Polish):** `FR-18` (Top status pills: `HEALTHY`/`BROKEN`, `Page x of y`, tab count).

### 8.2 Non-Functional Requirements (`NFR-1` – `NFR-8`)
- `NFR-1`: $O(1)$ Back/Forward/Next/Prev; <1s response on demo-sized data (<100 pages/tab, <10 tabs).
- `NFR-2`: 8/8 checks pass in normal operation; all 27 tests pass.
- `NFR-3`: 1 audit line per action; Big-O docstrings on all public methods.
- `NFR-4`: 0% JavaScript (`<script>` absent); PRG pattern prevents duplicate action on refresh.
- `NFR-5`: Bounded walks (`size + 2`, `tab_count`) + Floyd loop check prevent hangs.
- `NFR-6`: `engine.py` testable standalone via `python test_engine.py`.
- `NFR-7`: Stdlib-only engine; Flask-only web dependency.
- `NFR-8`: In-memory only, no accounts, no database, no analytics.

---

## 9. Verification & Test Plan

### 9.1 Automated Engine Suite (`test_engine.py` — 27 Tests)
Run with: `python3 test_engine.py` (prints `PASS`/`FAIL` per test and summary `27 passed, 0 failed, 27 total`, exiting non-zero on any failure).

| Category | Count | Coverage |
|---|---|---|
| History & navigation | 6 | Visit builds list in order; Back/Forward move pointer; Back on empty & Forward at tail are NOOPs; visit after Back cuts forward pages & updates size |
| Tabs & ring | 7 | Next/Prev wrap around; 1-tab NOOP; per-tab isolated histories; unique non-reused IDs; closing active moves to neighbour; cannot close last tab; switch to unknown tab is NOOP |
| Input checking | 2 | Blank, spaces-only, internal spaces, and `ftp://` raise error; missing scheme gets `https://` |
| Chaos & validator | 5 | All 3 chaos bugs detected; Floyd flags loops; empty tab with wrong size detected; fresh engine passes 8/8 |
| Auto-heal | 2 | Repairs all 3 bug kinds back to 8/8; restores lost `current` pointer to `tail` |
| Floyd & bounded walks | 2 | `has_loop` detects manual cycle and handles `None`; walks on corrupted lists stay bounded |
| Audit log & display | 3 | Log entries match actions & export `.txt` with total; `FAIL` entry followed by `PASS` after heal; tab title truncation to 22 chars |

### 9.2 Manual Web UI Checks (`AC-1` – `AC-8`)
1. Type `wikipedia.org` → loads `https://wikipedia.org` in iframe.
2. Type `two words` → red error message; history, checks, and tabs unchanged.
3. Press `Back` on first page → button disabled/greyed; if submitted manually, warns and logs `NOOP`.
4. Visit 3 pages, press `Back` twice, visit a new page → log shows `"cut 2 forward pages"`.
5. Open multiple tabs → `Next Tab` on last tab wraps to first; `Prev Tab` on first wraps to last.
6. Close tabs down to 1, attempt close → refused with message.
7. Click `GitHub*` bookmark → frame blocked by site, `"Open in new tab"` works.
8. Click `Inject Pointer Bug` → status flips to `BROKEN`, failed checks listed, red visuals appear; click `Auto-Heal` → returns to `8/8` `HEALTHY`.
9. Click `Export Log (.txt)` → downloads `browser_audit_log.txt` with header and total count.
10. Refresh browser after any POST → action does not repeat (PRG verified).
11. Inspect page source → zero `<script` tags (`AC-7`).

---

## 10. 2-Minute Judge Demo Script

| Time | On Screen | Narration / Key Point |
|---|---|---|
| `0:00–0:15` | `HEALTHY`, open tabs, `8/8 checks` | "Tabloop uses two linked structures: pages in a doubly linked list, tabs in a circular one." |
| `0:15–0:35` | Visit Wikipedia, Python Docs; press Back & Forward | "Back is one pointer move, so it is $O(1)$. The X-Ray shows the `CURRENT` card moving." |
| `0:35–0:50` | Press Back once, visit MDN | "A new visit after Back cuts the forward pages, and the audit log records how many." |
| `0:50–1:05` | Open new tab (`+`), press `Next Tab` past end | "The ring wraps from the last tab to the first with no special boundary case." |
| `1:05–1:20` | Click `Inject Pointer Bug` | "The validator caught the broken pointer immediately after the action." |
| `1:20–1:35` | Click `Auto-Heal` | "Auto-Heal rebuilt the links and node count from the head back to 8/8." |
| `1:35–1:50` | Scroll Audit Log (`FAIL` → `PASS`), click `Export` | "Every action is logged and downloadable." |
| `1:50–2:00` | Terminal: `python test_engine.py` | "27/27 tests pass. Known limits: iframe restrictions, single global engine, in-memory only." |

---

## 11. Implementation Roadmap (Build Order)

1. **Phase 1 — Core Engine (`engine.py`)**
   - Implement `clean_url`, `has_loop`, `PageNode`, `History` (including `heal`), `Tab`, `TabRing`, `CHECK_NAMES`, `Validator`, `LogEntry`, `AuditLog`, and `BrowserEngine` (with `inject_pointer_bug`, `auto_heal`, `_finish`, and Big-O docstrings on all public methods).
2. **Phase 2 — Automated Tests (`test_engine.py`)**
   - Write all 27 unit tests covering every category in Section 9.1 and verify `python3 test_engine.py` prints `27 passed, 0 failed, 27 total`.
3. **Phase 3 — Flask Web App (`app.py` & `requirements.txt`)**
   - Create `requirements.txt` (`flask`), configure the 6 `BOOKMARKS`, instantiate one global `BrowserEngine`, wire all 12 routes with PRG redirects, error flashing (query param or server-side transient state — no JS), and `/export` download.
4. **Phase 4 — Zero-JS Dashboard Template (`templates/index.html`)**
   - Build the dark-mode responsive layout, browser chrome, 5-card History DLL X-Ray, iframe Active Viewport, inline SVG Tab Ring Visualizer, 8-check Integrity panel, Chaos Test Bench, and 15-row Audit Log viewer. Verify zero `<script>` tags exist.
5. **Phase 5 — Docs & End-to-End Verification (`README.md`, `JUDGE_QA.md`)**
   - Document run/test commands, verify all 11 manual checks (Section 9.2), and rehearse the 2-minute demo script.

---

## 12. Known Risks, Limitations & Future Scope

| Limitation | Impact / Mitigation |
|---|---|
| External sites block `<iframe>` (`X-Frame-Options` / CSP) | Marked with `*` on GitHub & Hacker News; `"Open in new tab"` link provided below viewport. |
| Links clicked inside iframe aren't tracked | Frame navigation doesn't notify the server without JS; only address bar & bookmarks update `History`. |
| Auto-Heal repairs histories only | Chaos Bench only corrupts `History`, never `TabRing`. |
| Export overwrites `browser_audit_log.txt` | Each export writes the same local filename before sending attachment. |
| Single global engine & in-memory state | Appropriate for single-laptop hackathon demo; restarting resets state. |

**Future Scope (v2+):** Per-visitor sessions, persistence (SQLite/JSON), `TabRing` auto-heal, automated Flask route tests (`pytest`/Flask test client), and link-click tracking where framing allows.
