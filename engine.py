"""Core data structures, validator, chaos bench, and audit engine for Tabloop.

This module uses only the Python standard library (datetime and random) and
contains zero web/Flask code so it can be tested and inspected standalone.
"""
from __future__ import annotations

from datetime import datetime
import random

CHECK_NAMES: list[str] = [
    "History: head has no previous page (head.prev is None)",
    "History: tail has no next page (tail.next is None)",
    "History: every page links both ways (next.prev is the page)",
    "History: Floyd finds no loop",
    "History: current page is inside the list",
    "History: real page count equals size",
    "Tabs: walking tab_count steps from the active tab comes back to it",
    "Tabs: every tab links both ways and tab ids are unique",
]

CHECK_SHORT_NAMES: list[str] = [
    "Head",
    "Tail",
    "Links",
    "Floyd",
    "Current",
    "Count",
    "Ring",
    "IDs",
]

UNSUPPORTED_INLINE_SCHEMES = (
    "ftp:",
    "file:",
    "javascript:",
    "data:",
    "vbscript:",
    "mailto:",
    "tel:",
    "about:",
)


def has_loop(head: PageNode | None) -> bool:
    """Detect a cycle in a singly/doubly linked page chain via Floyd's algorithm.

    Time complexity: O(n) where n is the number of reachable nodes.
    Space complexity: O(1).
    """
    slow = head
    fast = head
    while fast is not None and fast.next is not None:
        slow = slow.next  # type: ignore[union-attr]
        fast = fast.next.next
        if slow is fast:
            return True
    return False


def clean_url(raw_url: str) -> str:
    """Validate and normalize a user-supplied web address.

    Time complexity: O(m) where m is the length of raw_url.
    """
    if not isinstance(raw_url, str):
        raise ValueError("Web address cannot be blank.")
    cleaned = raw_url.strip()
    if not cleaned:
        raise ValueError("Web address cannot be blank.")
    if any(ch.isspace() for ch in cleaned):
        raise ValueError("Web address cannot contain spaces.")

    if "://" in cleaned:
        scheme, rest = cleaned.split("://", 1)
        scheme_lower = scheme.lower()
        if scheme_lower not in ("http", "https"):
            raise ValueError(
                f"Scheme '{scheme}' is not allowed; only http and https are supported."
            )
        if not rest or rest.startswith("/"):
            raise ValueError("Web address must include a host name.")
        return f"{scheme_lower}://{rest}"

    lowered = cleaned.lower()
    if lowered.startswith(UNSUPPORTED_INLINE_SCHEMES):
        scheme_name = lowered.split(":", 1)[0]
        raise ValueError(
            f"Scheme '{scheme_name}' is not allowed; only http and https are supported."
        )

    return f"https://{cleaned}"


class PageNode:
    """One visited page inside a tab's doubly linked browsing history."""

    def __init__(
        self,
        url: str,
        prev: PageNode | None = None,
        next: PageNode | None = None,
    ) -> None:
        """Initialize a PageNode. Time complexity: O(1)."""
        self.url: str = url
        self.prev: PageNode | None = prev
        self.next: PageNode | None = next


class History:
    """Per-tab browsing history backed by a doubly linked list of PageNodes."""

    def __init__(self) -> None:
        """Initialize an empty History list. Time complexity: O(1)."""
        self.head: PageNode | None = None
        self.tail: PageNode | None = None
        self.current: PageNode | None = None
        self.size: int = 0

    def visit(self, url: str) -> tuple[PageNode, int]:
        """Visit a new URL, severing any forward pages after current.

        Time complexity: O(1) + O(k) where k is the number of cut forward pages.
        """
        new_node = PageNode(url)
        if self.head is None or self.current is None:
            self.head = new_node
            self.tail = new_node
            self.current = new_node
            self.size = 1
            return new_node, 0

        cut_count = 0
        forward_node = self.current.next
        if forward_node is not None:
            limit = max(self.size, 0) + 2
            seen_ids: set[int] = set()
            cursor: PageNode | None = forward_node
            while cursor is not None and cut_count < limit and id(cursor) not in seen_ids:
                seen_ids.add(id(cursor))
                nxt = cursor.next
                cursor.prev = None
                cursor.next = None
                cut_count += 1
                cursor = nxt
            self.current.next = None

        new_node.prev = self.current
        self.current.next = new_node
        self.tail = new_node
        self.current = new_node

        # Recount boundedly from head if size was out of sync, else O(1) update.
        self.size = max(1, self.size - cut_count + 1)
        return new_node, cut_count

    def back(self) -> bool:
        """Move the current page pointer one step backward.

        Time complexity: O(1).
        """
        if self.current is None or self.current.prev is None:
            return False
        self.current = self.current.prev
        return True

    def forward(self) -> bool:
        """Move the current page pointer one step forward.

        Time complexity: O(1).
        """
        if self.current is None or self.current.next is None:
            return False
        self.current = self.current.next
        return True

    def can_back(self) -> bool:
        """Return True when a previous page exists. Time complexity: O(1)."""
        return self.current is not None and self.current.prev is not None

    def can_forward(self) -> bool:
        """Return True when a forward page exists. Time complexity: O(1)."""
        return self.current is not None and self.current.next is not None

    def current_position(self) -> tuple[int, int]:
        """Return (1-based current index, bounded page count).

        Time complexity: O(n) bounded by size + 2 steps.
        """
        if self.head is None:
            return (0, 0)
        limit = max(self.size, 0) + 2
        seen_ids: set[int] = set()
        nodes: list[PageNode] = []
        cursor: PageNode | None = self.head
        steps = 0
        while cursor is not None and steps < limit and id(cursor) not in seen_ids:
            seen_ids.add(id(cursor))
            nodes.append(cursor)
            cursor = cursor.next
            steps += 1
        pos = 0
        for idx, node in enumerate(nodes, start=1):
            if node is self.current:
                pos = idx
                break
        return (pos, len(nodes))

    def heal(self) -> dict[str, int | bool]:
        """Rebuild prev/next links from head, break any loop, recount size, and restore current.

        Time complexity: O(n^2) because each node is checked against collected nodes.
        """
        if self.head is None:
            had_bad_state = self.tail is not None or self.current is not None or self.size != 0
            self.tail = None
            self.current = None
            self.size = 0
            return {"nodes": 0, "loop_cut": False, "current_restored": had_bad_state}

        collected: list[PageNode] = []
        loop_cut = False
        cursor: PageNode | None = self.head
        while cursor is not None:
            if any(existing is cursor for existing in collected):
                loop_cut = True
                break
            collected.append(cursor)
            cursor = cursor.next

        collected[0].prev = None
        for idx in range(len(collected) - 1):
            collected[idx].next = collected[idx + 1]
            collected[idx + 1].prev = collected[idx]
        collected[-1].next = None

        self.head = collected[0]
        self.tail = collected[-1]
        self.size = len(collected)

        current_restored = False
        if self.current is None or not any(node is self.current for node in collected):
            self.current = self.tail
            current_restored = True

        return {
            "nodes": len(collected),
            "loop_cut": loop_cut,
            "current_restored": current_restored,
        }


class Tab:
    """One browser tab inside the circular doubly linked TabRing."""

    def __init__(self, tab_id: int) -> None:
        """Initialize a Tab with an empty History and self-linked ring pointers.

        Time complexity: O(1).
        """
        self.tab_id: int = tab_id
        self.history: History = History()
        self.next: Tab = self
        self.prev: Tab = self

    @property
    def title(self) -> str:
        """Return the current page address shortened to 22 characters, or 'New Tab'.

        Time complexity: O(1).
        """
        if self.history.current is None:
            return "New Tab"
        url = self.history.current.url
        display = url
        for prefix in ("https://", "http://"):
            if display.startswith(prefix):
                display = display[len(prefix) :]
                break
        if len(display) > 22:
            return display[:19] + "..."
        return display


class TabRing:
    """Circular doubly linked list managing all open browser tabs."""

    def __init__(self) -> None:
        """Initialize the ring with one blank tab (tab_id=1). Time complexity: O(1)."""
        first_tab = Tab(1)
        self.head: Tab = first_tab
        self.active_tab: Tab = first_tab
        self.tab_count: int = 1
        self.next_id: int = 2

    def open_tab(self) -> Tab:
        """Open a new blank tab at the end of the ring and make it active.

        Time complexity: O(1).
        """
        new_tab = Tab(self.next_id)
        self.next_id += 1
        last_tab = self.head.prev
        new_tab.prev = last_tab
        new_tab.next = self.head
        last_tab.next = new_tab
        self.head.prev = new_tab
        self.tab_count += 1
        self.active_tab = new_tab
        return new_tab

    def cycle_next(self) -> tuple[bool, Tab]:
        """Move active_tab to the next tab in the ring (wrapping automatically).

        Time complexity: O(1).
        """
        if self.tab_count <= 1:
            return False, self.active_tab
        self.active_tab = self.active_tab.next
        return True, self.active_tab

    def cycle_prev(self) -> tuple[bool, Tab]:
        """Move active_tab to the previous tab in the ring (wrapping automatically).

        Time complexity: O(1).
        """
        if self.tab_count <= 1:
            return False, self.active_tab
        self.active_tab = self.active_tab.prev
        return True, self.active_tab

    def find_tab(self, tab_id: int) -> Tab | None:
        """Locate a tab by tab_id using a walk bounded by tab_count.

        Time complexity: O(n) where n is tab_count.
        """
        cursor: Tab | None = self.head
        steps = 0
        seen_ids: set[int] = set()
        while cursor is not None and steps < self.tab_count and id(cursor) not in seen_ids:
            seen_ids.add(id(cursor))
            if cursor.tab_id == tab_id:
                return cursor
            cursor = cursor.next
            steps += 1
        return None

    def switch_to(self, tab_id: int) -> bool:
        """Switch active_tab to the tab matching tab_id.

        Time complexity: O(n) where n is tab_count.
        """
        target = self.find_tab(tab_id)
        if target is None:
            return False
        self.active_tab = target
        return True

    def close_tab(self, tab_id: int) -> tuple[bool, str]:
        """Close the tab with tab_id unless it is the last open tab.

        Time complexity: O(n) where n is tab_count.
        """
        if self.tab_count <= 1:
            return False, "Cannot close the last open tab."
        target = self.find_tab(tab_id)
        if target is None:
            return False, f"Tab {tab_id} was not found."

        next_neighbour = target.next
        target.prev.next = target.next
        target.next.prev = target.prev

        if self.head is target:
            self.head = next_neighbour
        if self.active_tab is target:
            self.active_tab = next_neighbour

        self.tab_count -= 1
        return True, f"Closed tab {tab_id}."

    def iter_tabs(self) -> list[Tab]:
        """Return tabs in ring order using a walk bounded by tab_count.

        Time complexity: O(n) where n is tab_count.
        """
        tabs: list[Tab] = []
        cursor: Tab | None = self.head
        steps = 0
        seen_objs: set[int] = set()
        while cursor is not None and steps < self.tab_count and id(cursor) not in seen_objs:
            seen_objs.add(id(cursor))
            tabs.append(cursor)
            cursor = cursor.next
            steps += 1
        return tabs


class Validator:
    """Runs the 8 structural integrity checks across all tab histories and the tab ring."""

    def run(self, tab_ring: TabRing) -> dict:
        """Execute all 8 integrity checks and return a full diagnostic report.

        Time complexity: O(T * n) where T is tab_count and n is max pages per tab.
        """
        check_errors: list[list[str]] = [[] for _ in range(8)]
        broken_tab_ids: set[int] = set()
        broken_node_ids: set[int] = set()
        floyd_loop_found = False

        tabs = tab_ring.iter_tabs()
        for tab in tabs:
            history = tab.history
            prefix = f"Tab {tab.tab_id} history"

            # Check 1: head has no previous page
            if history.head is not None and history.head.prev is not None:
                check_errors[0].append(
                    f"{prefix}: head.prev should be None, but it points to a page"
                )
                broken_tab_ids.add(tab.tab_id)
                broken_node_ids.add(id(history.head))

            # Check 2: tail has no next page
            if history.tail is not None and history.tail.next is not None:
                check_errors[1].append(
                    f"{prefix}: tail.next should be None, but it points to a page"
                )
                broken_tab_ids.add(tab.tab_id)
                broken_node_ids.add(id(history.tail))

            # Bounded walk for Checks 3, 5, 6
            visited_nodes: list[PageNode] = []
            visited_ids: set[int] = set()
            loop_in_walk = False
            over_limit = False
            limit = max(history.size, 0) + 2
            cursor = history.head
            steps = 0
            while cursor is not None:
                if id(cursor) in visited_ids:
                    loop_in_walk = True
                    broken_node_ids.add(id(cursor))
                    break
                if steps >= limit:
                    over_limit = True
                    break
                visited_ids.add(id(cursor))
                visited_nodes.append(cursor)
                cursor = cursor.next
                steps += 1

            # Check 3: every page links both ways (next.prev is the page)
            for node in visited_nodes:
                if node.next is not None and node.next.prev is not node:
                    check_errors[2].append(
                        f"{prefix}: page '{node.url}' is linked forward to "
                        f"'{node.next.url}', but that page does not point back"
                    )
                    broken_tab_ids.add(tab.tab_id)
                    broken_node_ids.add(id(node))
                    broken_node_ids.add(id(node.next))

            # Check 4: Floyd finds no loop
            if has_loop(history.head):
                floyd_loop_found = True
                check_errors[3].append(
                    f"{prefix}: Floyd found a loop; a page points back into the list"
                )
                broken_tab_ids.add(tab.tab_id)
                if history.tail is not None:
                    broken_node_ids.add(id(history.tail))

            # Check 5: current page is inside the list
            if history.head is None:
                if history.current is not None:
                    check_errors[4].append(
                        f"{prefix}: history is empty, but current points to a page"
                    )
                    broken_tab_ids.add(tab.tab_id)
            else:
                if history.current is None or not any(
                    node is history.current for node in visited_nodes
                ):
                    check_errors[4].append(
                        f"{prefix}: current page was lost or is not inside the list"
                    )
                    broken_tab_ids.add(tab.tab_id)

            # Check 6: real page count equals size
            real_count = len(visited_nodes)
            if loop_in_walk or over_limit:
                check_errors[5].append(
                    f"{prefix}: size says {history.size} but the real page count "
                    f"is looped or exceeds {limit}"
                )
                broken_tab_ids.add(tab.tab_id)
            elif real_count != history.size:
                check_errors[5].append(
                    f"{prefix}: size says {history.size} but the real page count "
                    f"is {real_count}"
                )
                broken_tab_ids.add(tab.tab_id)

        # Check 7: walking tab_count steps from active_tab comes back to it
        cursor_tab: Tab | None = tab_ring.active_tab
        ring_ok = True
        for step in range(tab_ring.tab_count):
            if cursor_tab is None:
                ring_ok = False
                check_errors[6].append(
                    f"Tab ring: broken next pointer at step {step + 1}"
                )
                break
            if step > 0 and cursor_tab is tab_ring.active_tab:
                ring_ok = False
                check_errors[6].append(
                    f"Tab ring: returned to active tab early after {step} steps "
                    f"(expected {tab_ring.tab_count})"
                )
                broken_tab_ids.add(cursor_tab.tab_id)
                break
            cursor_tab = cursor_tab.next
        if ring_ok and cursor_tab is not tab_ring.active_tab:
            check_errors[6].append(
                f"Tab ring: walking {tab_ring.tab_count} steps did not return to "
                f"active tab {tab_ring.active_tab.tab_id}"
            )
            broken_tab_ids.add(tab_ring.active_tab.tab_id)

        # Check 8: every tab links both ways and tab ids are unique
        seen_tab_ids: set[int] = set()
        if len(tabs) != tab_ring.tab_count:
            check_errors[7].append(
                f"Tab ring: expected {tab_ring.tab_count} tabs from head, found {len(tabs)}"
            )
        for tab in tabs:
            if tab.tab_id in seen_tab_ids:
                check_errors[7].append(f"Tab ring: duplicate tab id {tab.tab_id}")
                broken_tab_ids.add(tab.tab_id)
            seen_tab_ids.add(tab.tab_id)
            if tab.next is None or tab.next.prev is not tab:
                check_errors[7].append(
                    f"Tab {tab.tab_id}: forward link does not match next.prev"
                )
                broken_tab_ids.add(tab.tab_id)
            if tab.prev is None or tab.prev.next is not tab:
                check_errors[7].append(
                    f"Tab {tab.tab_id}: backward link does not match prev.next"
                )
                broken_tab_ids.add(tab.tab_id)

        checks: list[dict] = []
        all_errors: list[str] = []
        passed_count = 0
        for idx, name in enumerate(CHECK_NAMES):
            errs = check_errors[idx]
            passed = len(errs) == 0
            if passed:
                passed_count += 1
            else:
                all_errors.extend(errs)
            checks.append(
                {
                    "number": idx + 1,
                    "short_name": CHECK_SHORT_NAMES[idx],
                    "name": name,
                    "passed": passed,
                    "errors": errs,
                }
            )

        healthy = passed_count == len(CHECK_NAMES)
        return {
            "healthy": healthy,
            "status": "HEALTHY" if healthy else "BROKEN",
            "passed_count": passed_count,
            "total_checks": len(CHECK_NAMES),
            "checks": checks,
            "errors": all_errors,
            "floyd_loop_found": floyd_loop_found,
            "broken_tab_ids": broken_tab_ids,
            "broken_node_ids": broken_node_ids,
        }


class LogEntry:
    """Single immutable-style record inside the Action Audit Log."""

    def __init__(
        self,
        entry_id: int,
        timestamp: str,
        action: str,
        tab_id: int,
        details: str,
        status: str,
    ) -> None:
        """Initialize a LogEntry. Time complexity: O(1)."""
        self.entry_id: int = entry_id
        self.timestamp: str = timestamp
        self.action: str = action
        self.tab_id: int = tab_id
        self.details: str = details
        self.status: str = status

    def format_line(self) -> str:
        """Format this entry as one human-readable audit log line.

        Time complexity: O(1).
        """
        return (
            f"#{self.entry_id:03d} [{self.timestamp}] "
            f"{self.action:<12} | Tab {self.tab_id} | {self.details} | {self.status}"
        )


class AuditLog:
    """Append-only session log recording every engine action and health verdict."""

    def __init__(self) -> None:
        """Initialize an empty AuditLog. Time complexity: O(1)."""
        self.entries: list[LogEntry] = []
        self._next_id: int = 1

    def record(self, action: str, tab_id: int, details: str, passed: bool) -> LogEntry:
        """Append one audit log entry.

        Time complexity: O(1).
        """
        timestamp = datetime.now().strftime("%H:%M:%S")
        entry = LogEntry(
            entry_id=self._next_id,
            timestamp=timestamp,
            action=action,
            tab_id=tab_id,
            details=details,
            status="PASS" if passed else "FAIL",
        )
        self._next_id += 1
        self.entries.append(entry)
        return entry

    def recent(self, limit: int = 15) -> list[LogEntry]:
        """Return up to the newest `limit` entries, newest first.

        Time complexity: O(k) where k = min(limit, len(entries)).
        """
        if limit <= 0:
            return []
        return list(reversed(self.entries[-limit:]))

    def export_txt(self, filepath: str = "browser_audit_log.txt") -> str:
        """Write the full audit log to a plain-text file and return its path.

        Time complexity: O(m) where m is the total number of log entries.
        """
        lines = [
            "Tabloop — Action Audit Log",
            f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"Total entries: {len(self.entries)}",
            "=" * 72,
        ]
        for entry in self.entries:
            lines.append(entry.format_line())
        with open(filepath, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
        return filepath


class BrowserEngine:
    """Top-level facade combining TabRing, per-tab History, Validator, and AuditLog."""

    def __init__(self) -> None:
        """Initialize a fresh browser engine with one blank tab.

        Time complexity: O(1).
        """
        self.tab_ring: TabRing = TabRing()
        self.validator: Validator = Validator()
        self.audit_log: AuditLog = AuditLog()
        self.last_validation: dict = self.validator.run(self.tab_ring)

    def _finish(self, action: str, tab_id: int, details: str) -> dict:
        """Run all 8 validator checks and record one audit line.

        Time complexity: O(T * n).
        """
        self.last_validation = self.validator.run(self.tab_ring)
        self.audit_log.record(
            action=action,
            tab_id=tab_id,
            details=details,
            passed=self.last_validation["healthy"],
        )
        return self.last_validation

    def validate(self) -> dict:
        """Run the validator without adding an audit line (used on page render).

        Time complexity: O(T * n).
        """
        self.last_validation = self.validator.run(self.tab_ring)
        return self.last_validation

    def visit(self, raw_url: str) -> tuple[bool, str]:
        """Validate and visit raw_url in the active tab.

        Time complexity: O(1) + O(k) + O(T * n) validation.
        """
        try:
            url = clean_url(raw_url)
        except ValueError as exc:
            return False, str(exc)

        tab = self.tab_ring.active_tab
        _, cut_count = tab.history.visit(url)
        if cut_count > 0:
            details = f"visited {url} (cut {cut_count} forward pages)"
        else:
            details = f"visited {url}"
        self._finish("VISIT", tab.tab_id, details)
        return True, details

    def back(self) -> tuple[bool, str]:
        """Move one step back in the active tab's history.

        Time complexity: O(1) pointer move + O(T * n) validation.
        """
        tab = self.tab_ring.active_tab
        if tab.history.back():
            current_url = tab.history.current.url if tab.history.current else ""
            details = f"back to {current_url}"
            self._finish("BACK", tab.tab_id, details)
            return True, details
        reason = "NOOP: already at the oldest page"
        if tab.history.head is None:
            reason = "NOOP: tab has no history yet"
        self._finish("NOOP", tab.tab_id, f"back refused ({reason})")
        return False, reason

    def forward(self) -> tuple[bool, str]:
        """Move one step forward in the active tab's history.

        Time complexity: O(1) pointer move + O(T * n) validation.
        """
        tab = self.tab_ring.active_tab
        if tab.history.forward():
            current_url = tab.history.current.url if tab.history.current else ""
            details = f"forward to {current_url}"
            self._finish("FORWARD", tab.tab_id, details)
            return True, details
        reason = "NOOP: already at the newest page"
        if tab.history.head is None:
            reason = "NOOP: tab has no history yet"
        self._finish("NOOP", tab.tab_id, f"forward refused ({reason})")
        return False, reason

    def open_tab(self) -> Tab:
        """Open a new blank tab and switch focus to it.

        Time complexity: O(1) ring splice + O(T * n) validation.
        """
        new_tab = self.tab_ring.open_tab()
        self._finish("NEW_TAB", new_tab.tab_id, f"opened Tab {new_tab.tab_id}")
        return new_tab

    def switch_tab(self, tab_id: int) -> tuple[bool, str]:
        """Switch active focus to tab_id.

        Time complexity: O(n) ring lookup + O(T * n) validation.
        """
        if self.tab_ring.switch_to(tab_id):
            details = f"switched to Tab {tab_id}"
            self._finish("SWITCH_TAB", tab_id, details)
            return True, details
        reason = f"NOOP: Tab {tab_id} does not exist"
        self._finish("NOOP", self.tab_ring.active_tab.tab_id, reason)
        return False, reason

    def close_tab(self, tab_id: int) -> tuple[bool, str]:
        """Close tab_id unless it is the last remaining tab.

        Time complexity: O(n) ring lookup + O(T * n) validation.
        """
        ok, message = self.tab_ring.close_tab(tab_id)
        active_id = self.tab_ring.active_tab.tab_id
        if ok:
            self._finish("CLOSE_TAB", active_id, message)
            return True, message
        self._finish("NOOP", active_id, f"close Tab {tab_id} refused ({message})")
        return False, message

    def cycle_next(self) -> tuple[bool, str]:
        """Cycle forward to the next tab in the circular ring.

        Time complexity: O(1) pointer move + O(T * n) validation.
        """
        moved, active = self.tab_ring.cycle_next()
        if moved:
            details = f"cycled next to Tab {active.tab_id}"
            self._finish("CYCLE_NEXT", active.tab_id, details)
            return True, details
        reason = "NOOP: only one tab is open"
        self._finish("NOOP", active.tab_id, f"cycle next ({reason})")
        return False, reason

    def cycle_prev(self) -> tuple[bool, str]:
        """Cycle backward to the previous tab in the circular ring.

        Time complexity: O(1) pointer move + O(T * n) validation.
        """
        moved, active = self.tab_ring.cycle_prev()
        if moved:
            details = f"cycled prev to Tab {active.tab_id}"
            self._finish("CYCLE_PREV", active.tab_id, details)
            return True, details
        reason = "NOOP: only one tab is open"
        self._finish("NOOP", active.tab_id, f"cycle prev ({reason})")
        return False, reason

    def inject_pointer_bug(self, kind: str | None = None) -> str:
        """Intentionally corrupt one pointer or counter in the active tab.

        Time complexity: O(1) mutation + O(T * n) validation.
        """
        tab = self.tab_ring.active_tab
        history = tab.history

        if history.head is None:
            chosen = "wrong_size"
        elif kind in ("break_prev", "make_cycle", "wrong_size"):
            chosen = kind
        else:
            chosen = random.choice(("break_prev", "make_cycle", "wrong_size"))

        if chosen == "break_prev":
            if history.head is not None and history.head.next is not None:
                history.head.next.prev = None
                detail = "removed prev link on page 2 (break_prev)"
            elif history.head is not None:
                history.head.prev = history.head
                detail = "pointed page 1 prev to itself (break_prev)"
            else:
                history.size += 1
                chosen = "wrong_size"
                detail = "incremented empty history size (wrong_size)"
        elif chosen == "make_cycle":
            if history.tail is not None and history.head is not None:
                history.tail.next = history.head
                detail = "linked tail.next back to head (make_cycle)"
            else:
                history.size += 1
                chosen = "wrong_size"
                detail = "incremented empty history size (wrong_size)"
        else:
            history.size += 1
            detail = f"corrupted size to {history.size} (wrong_size)"

        self._finish("CHAOS_INJECT", tab.tab_id, detail)
        return chosen

    def auto_heal(self) -> dict:
        """Repair every tab's history links, loops, size, and lost current pointer.

        Time complexity: O(T * n^2) across T tabs.
        """
        healed_tabs = 0
        loops_cut = 0
        currents_restored = 0
        for tab in self.tab_ring.iter_tabs():
            report = tab.history.heal()
            healed_tabs += 1
            if report["loop_cut"]:
                loops_cut += 1
            if report["current_restored"]:
                currents_restored += 1

        details = (
            f"healed {healed_tabs} tab(s); loops_cut={loops_cut}, "
            f"currents_restored={currents_restored}"
        )
        self._finish("AUTO_HEAL", self.tab_ring.active_tab.tab_id, details)
        return {
            "healed_tabs": healed_tabs,
            "loops_cut": loops_cut,
            "currents_restored": currents_restored,
        }

    def get_xray_window(self, tab: Tab | None = None) -> dict:
        """Build a bounded up-to-5-card History X-Ray view centered on current.

        Time complexity: O(n) bounded by size + 2 steps.
        """
        target = tab or self.tab_ring.active_tab
        history = target.history
        if history.head is None:
            return {
                "cards": [],
                "earlier_count": 0,
                "later_count": 0,
                "total_nodes": 0,
                "declared_size": history.size,
                "current_pos": 0,
            }

        nodes: list[PageNode] = []
        seen_ids: set[int] = set()
        limit = max(history.size, 0) + 2
        cursor: PageNode | None = history.head
        steps = 0
        loop_tail = False
        while cursor is not None and steps < limit:
            if id(cursor) in seen_ids:
                loop_tail = True
                break
            seen_ids.add(id(cursor))
            nodes.append(cursor)
            cursor = cursor.next
            steps += 1

        total = len(nodes)
        current_idx = 0
        for idx, node in enumerate(nodes):
            if node is history.current:
                current_idx = idx
                break

        if total <= 5:
            start = 0
            end = total
        else:
            start = max(0, current_idx - 2)
            end = start + 5
            if end > total:
                end = total
                start = max(0, end - 5)

        broken_nodes = self.last_validation.get("broken_node_ids", set())
        cards: list[dict] = []
        for idx in range(start, end):
            node = nodes[idx]
            next_broken = False
            prev_broken = False
            if node.next is not None and node.next.prev is not node:
                next_broken = True
            if idx == total - 1 and (node.next is not None or loop_tail):
                next_broken = True
            if idx == 0 and node.prev is not None:
                prev_broken = True
            if idx > 0 and node.prev is not nodes[idx - 1]:
                prev_broken = True

            addr_val = 0x1000 + (target.tab_id * 0x100) + ((idx + 1) * 0x43)
            cards.append(
                {
                    "url": node.url,
                    "addr": f"0x{addr_val:04X}",
                    "is_head": node is history.head,
                    "is_tail": node is history.tail,
                    "is_current": node is history.current,
                    "is_broken": id(node) in broken_nodes or next_broken or prev_broken,
                    "next_broken": next_broken,
                    "prev_broken": prev_broken,
                    "has_next_arrow": idx < end - 1 or (end == total and node.next is not None),
                    "has_prev_arrow": idx > start,
                }
            )

        current_pos = (current_idx + 1) if any(n is history.current for n in nodes) else 0
        return {
            "cards": cards,
            "earlier_count": start,
            "later_count": max(0, total - end),
            "total_nodes": total,
            "declared_size": history.size,
            "current_pos": current_pos,
        }
