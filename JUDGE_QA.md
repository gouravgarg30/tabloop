# Tabloop — Judge Q&A Notes

### 1. Why use two different linked structures?
- **Per-tab history** uses a **Doubly Linked List** (`History`) because `Back` and `Forward` only move one pointer (`current.prev` / `current.next`) in **$O(1)$** time, and history has clear start (`head.prev = None`) and end (`tail.next = None`) boundaries.
- **Open tabs** use a **Circular Doubly Linked List** (`TabRing`) so `Next Tab` on the last tab and `Prev Tab` on the first tab wrap around automatically in **$O(1)$** without boundary `if` branches.

### 2. What happens if you visit a new page after pressing Back?
`History.visit()` severs all $k$ forward pages after `current` in $O(k)$ time, appends the new `PageNode` as `tail` and `current`, updates `size`, and records `"cut k forward pages"` in the audit log.

### 3. How do you ensure a broken list never hangs the server?
Every traversal is bounded: page walks stop after `size + 2` steps (and track visited node IDs), tab ring walks stop after `tab_count` steps, and Floyd's tortoise-and-hare (`has_loop`) always terminates in $O(n)$ time and $O(1)$ space.

### 4. How does the Chaos Test Bench prove the validator works?
`Inject Pointer Bug` ($O(1)$) randomly introduces one of three bugs:
- `break_prev` (fails Check 3, or Check 1 on a 1-page history)
- `make_cycle` (fails Checks 2, 3, 4/Floyd, and 6)
- `wrong_size` (fails Check 6)

`Auto-Heal` ($O(n^2)$ per tab) walks from `head`, cuts any cycle at the real last node, rebuilds every `prev` and `next` link, recounts `size`, and restores `current` to `tail` if lost—bringing the shield back to **8/8 HEALTHY**.

### 5. Why is there 0% JavaScript?
Every control is a standard HTML `<form>` posting to a Flask route using the **Post/Redirect/Get (PRG)** pattern (except `/export` which streams `browser_audit_log.txt`). Refreshing the page never repeats an action, and `templates/index.html` contains zero `<script>` tags.

### 6. What are the known limitations?
- Some sites (`GitHub*`, `Hacker News*`) block `<iframe>` embedding via headers (`X-Frame-Options` / CSP); an `"Open in new tab"` link sits beneath the viewport.
- Link clicks inside the `<iframe>` don't notify the server; only the address bar and bookmarks bar update `History`.
- State lives in a single global in-memory `BrowserEngine` and resets when the server restarts.
