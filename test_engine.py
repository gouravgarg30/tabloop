"""Automated test suite (27 plain assert tests) for Tabloop's core engine."""
from __future__ import annotations

import os
import sys
import tempfile

from engine import (
    CHECK_NAMES,
    BrowserEngine,
    History,
    PageNode,
    TabRing,
    Validator,
    clean_url,
    has_loop,
)


# ---------------------------------------------------------------------------
# Category 1: History and navigation (6 tests)
# ---------------------------------------------------------------------------


def test_visit_builds_list_in_order() -> None:
    """Visiting pages appends nodes in order and updates head, tail, current, size."""
    hist = History()
    hist.visit("https://a.com")
    hist.visit("https://b.com")
    hist.visit("https://c.com")
    assert hist.size == 3
    assert hist.head is not None and hist.head.url == "https://a.com"
    assert hist.tail is not None and hist.tail.url == "https://c.com"
    assert hist.current is hist.tail
    assert hist.head.next is not None and hist.head.next.url == "https://b.com"
    assert hist.tail.prev is hist.head.next


def test_back_and_forward_move_current_page() -> None:
    """Back and Forward step one node at a time without changing size."""
    hist = History()
    hist.visit("https://a.com")
    hist.visit("https://b.com")
    hist.visit("https://c.com")
    assert hist.back() is True
    assert hist.current is not None and hist.current.url == "https://b.com"
    assert hist.back() is True
    assert hist.current is hist.head
    assert hist.forward() is True
    assert hist.current is not None and hist.current.url == "https://b.com"
    assert hist.size == 3


def test_back_on_empty_and_first_is_noop() -> None:
    """Back on empty history or on head returns False (NOOP) and logs NOOP in engine."""
    hist = History()
    assert hist.back() is False
    engine = BrowserEngine()
    ok, msg = engine.back()
    assert ok is False
    assert "NOOP" in msg
    assert engine.audit_log.entries[-1].action == "NOOP"
    engine.visit("example.com")
    ok2, _ = engine.back()
    assert ok2 is False


def test_forward_at_end_is_noop() -> None:
    """Forward when already at tail returns False and logs NOOP in engine."""
    engine = BrowserEngine()
    engine.visit("example.com")
    engine.visit("wikipedia.org")
    ok, msg = engine.forward()
    assert ok is False
    assert "NOOP" in msg
    assert engine.audit_log.entries[-1].action == "NOOP"


def test_visit_after_back_cuts_forward_pages_and_fixes_size() -> None:
    """Visiting a new page after going back removes forward pages and updates size."""
    engine = BrowserEngine()
    engine.visit("a.com")
    engine.visit("b.com")
    engine.visit("c.com")
    assert engine.back()[0] is True
    assert engine.back()[0] is True
    ok, details = engine.visit("d.com")
    assert ok is True
    assert "cut 2 forward pages" in details
    hist = engine.tab_ring.active_tab.history
    assert hist.size == 2
    assert hist.head is not None and hist.head.url == "https://a.com"
    assert hist.tail is not None and hist.tail.url == "https://d.com"
    assert hist.tail.next is None


def test_history_current_position_reports_1_based_index() -> None:
    """current_position returns (position, total) accurately across navigation."""
    hist = History()
    assert hist.current_position() == (0, 0)
    hist.visit("https://a.com")
    hist.visit("https://b.com")
    hist.visit("https://c.com")
    assert hist.current_position() == (3, 3)
    hist.back()
    assert hist.current_position() == (2, 3)


# ---------------------------------------------------------------------------
# Category 2: Tabs and ring (7 tests)
# ---------------------------------------------------------------------------


def test_next_and_prev_wrap_around_ring() -> None:
    """Next on the last tab wraps to Tab 1, and Prev on Tab 1 wraps to the last tab."""
    ring = TabRing()
    t2 = ring.open_tab()
    t3 = ring.open_tab()
    assert ring.active_tab is t3
    moved, active = ring.cycle_next()
    assert moved is True and active.tab_id == 1
    moved2, active2 = ring.cycle_prev()
    assert moved2 is True and active2 is t3
    moved3, active3 = ring.cycle_prev()
    assert moved3 is True and active3 is t2


def test_single_tab_cycle_stays_put_and_logs_noop() -> None:
    """With only one tab open, cycle_next and cycle_prev stay put and log NOOP."""
    engine = BrowserEngine()
    ok1, msg1 = engine.cycle_next()
    assert ok1 is False and "NOOP" in msg1
    ok2, msg2 = engine.cycle_prev()
    assert ok2 is False and "NOOP" in msg2
    assert engine.tab_ring.active_tab.tab_id == 1


def test_each_tab_keeps_isolated_history() -> None:
    """Visiting pages in one tab does not alter another tab's history."""
    engine = BrowserEngine()
    engine.visit("example.com")
    t2 = engine.open_tab()
    engine.visit("python.org")
    assert t2.history.current is not None
    assert t2.history.current.url == "https://python.org"
    engine.switch_tab(1)
    assert engine.tab_ring.active_tab.history.current is not None
    assert engine.tab_ring.active_tab.history.current.url == "https://example.com"


def test_tab_ids_are_unique_and_never_reused() -> None:
    """Closing a tab never causes its numeric tab_id to be reused by new tabs."""
    ring = TabRing()
    t2 = ring.open_tab()
    assert t2.tab_id == 2
    assert ring.close_tab(2)[0] is True
    t3 = ring.open_tab()
    assert t3.tab_id == 3


def test_closing_active_tab_moves_to_next_neighbour() -> None:
    """Closing the active tab passes focus to its next neighbour in the ring."""
    ring = TabRing()
    t2 = ring.open_tab()
    t3 = ring.open_tab()
    ring.switch_to(t2.tab_id)
    ok, _ = ring.close_tab(t2.tab_id)
    assert ok is True
    assert ring.active_tab is t3
    assert ring.tab_count == 2


def test_last_tab_cannot_be_closed() -> None:
    """Attempting to close the sole remaining tab is refused cleanly."""
    engine = BrowserEngine()
    ok, msg = engine.close_tab(1)
    assert ok is False
    assert "last open tab" in msg.lower()
    assert engine.tab_ring.tab_count == 1


def test_switching_to_unknown_tab_is_noop() -> None:
    """Switching to a nonexistent tab_id keeps active tab unchanged and logs NOOP."""
    engine = BrowserEngine()
    ok, msg = engine.switch_tab(999)
    assert ok is False and "NOOP" in msg
    assert engine.tab_ring.active_tab.tab_id == 1
    assert engine.audit_log.entries[-1].action == "NOOP"


# ---------------------------------------------------------------------------
# Category 3: Input checking (2 tests)
# ---------------------------------------------------------------------------


def test_invalid_urls_raise_value_error() -> None:
    """Blank, space-only, spaced, and ftp addresses raise ValueError."""
    bad_inputs = ["", "   ", "two words", "ftp://files.example.com", "javascript:alert(1)"]
    for bad in bad_inputs:
        raised = False
        try:
            clean_url(bad)
        except ValueError:
            raised = True
        assert raised is True, f"Expected ValueError for {bad!r}"

    engine = BrowserEngine()
    ok, _ = engine.visit("two words")
    assert ok is False
    assert engine.tab_ring.active_tab.history.size == 0


def test_missing_scheme_gets_https_prefix() -> None:
    """Addresses without a scheme get https:// prepended automatically."""
    assert clean_url("wikipedia.org") == "https://wikipedia.org"
    assert clean_url("http://127.0.0.1:8765/mock") == "http://127.0.0.1:8765/mock"


# ---------------------------------------------------------------------------
# Category 4: Chaos and validator (5 tests)
# ---------------------------------------------------------------------------


def test_fresh_engine_passes_all_8_checks() -> None:
    """A freshly created BrowserEngine is HEALTHY with 8/8 checks passing."""
    engine = BrowserEngine()
    report = engine.validate()
    assert report["healthy"] is True
    assert report["passed_count"] == 8
    assert report["total_checks"] == len(CHECK_NAMES) == 8


def test_chaos_break_prev_is_detected() -> None:
    """break_prev corrupts Check 3 (2+ pages) or Check 1 (1 page)."""
    engine = BrowserEngine()
    engine.visit("a.com")
    engine.visit("b.com")
    engine.inject_pointer_bug("break_prev")
    report = engine.last_validation
    assert report["healthy"] is False
    assert report["checks"][2]["passed"] is False  # Check 3

    engine_single = BrowserEngine()
    engine_single.visit("a.com")
    engine_single.inject_pointer_bug("break_prev")
    assert engine_single.last_validation["checks"][0]["passed"] is False  # Check 1


def test_chaos_make_cycle_is_detected_by_floyd_and_checks() -> None:
    """make_cycle causes Checks 2, 3, 4 (Floyd), and 6 to fail."""
    engine = BrowserEngine()
    engine.visit("a.com")
    engine.visit("b.com")
    engine.inject_pointer_bug("make_cycle")
    report = engine.last_validation
    assert report["healthy"] is False
    assert report["floyd_loop_found"] is True
    for idx in (1, 2, 3, 5):  # 0-based for checks 2, 3, 4, 6
        assert report["checks"][idx]["passed"] is False


def test_chaos_wrong_size_is_detected() -> None:
    """wrong_size causes Check 6 to fail."""
    engine = BrowserEngine()
    engine.visit("a.com")
    engine.inject_pointer_bug("wrong_size")
    report = engine.last_validation
    assert report["healthy"] is False
    assert report["checks"][5]["passed"] is False


def test_empty_tab_with_wrong_size_is_detected() -> None:
    """Injecting chaos into an empty tab defaults to wrong_size and fails Check 6."""
    engine = BrowserEngine()
    bug_kind = engine.inject_pointer_bug()
    assert bug_kind == "wrong_size"
    report = engine.last_validation
    assert report["healthy"] is False
    assert report["checks"][5]["passed"] is False


# ---------------------------------------------------------------------------
# Category 5: Auto-heal (2 tests)
# ---------------------------------------------------------------------------


def test_auto_heal_repairs_all_three_bug_kinds() -> None:
    """Auto-Heal repairs break_prev, make_cycle, and wrong_size back to 8/8."""
    for kind in ("break_prev", "make_cycle", "wrong_size"):
        engine = BrowserEngine()
        engine.visit("a.com")
        engine.visit("b.com")
        engine.visit("c.com")
        engine.inject_pointer_bug(kind)
        assert engine.last_validation["healthy"] is False
        engine.auto_heal()
        assert engine.last_validation["healthy"] is True
        assert engine.last_validation["passed_count"] == 8


def test_auto_heal_restores_lost_current_pointer_to_tail() -> None:
    """If current points outside the list or is None, Auto-Heal sets it to tail."""
    engine = BrowserEngine()
    engine.visit("a.com")
    engine.visit("b.com")
    hist = engine.tab_ring.active_tab.history
    hist.current = PageNode("https://orphan.com")
    report = engine.validate()
    assert report["checks"][4]["passed"] is False
    summary = engine.auto_heal()
    assert summary["currents_restored"] == 1
    assert engine.last_validation["healthy"] is True
    assert hist.current is hist.tail


# ---------------------------------------------------------------------------
# Category 6: Floyd and bounded walks (2 tests)
# ---------------------------------------------------------------------------


def test_floyd_detects_hand_made_loop_and_handles_none() -> None:
    """has_loop returns False on None/linear lists and True on a manual cycle."""
    assert has_loop(None) is False
    n1 = PageNode("https://a.com")
    n2 = PageNode("https://b.com")
    n3 = PageNode("https://c.com")
    n1.next = n2
    n2.next = n3
    assert has_loop(n1) is False
    n3.next = n2
    assert has_loop(n1) is True


def test_walks_on_broken_list_stay_bounded() -> None:
    """Validator and X-Ray terminate promptly even on manually corrupted cycles."""
    engine = BrowserEngine()
    engine.visit("a.com")
    engine.visit("b.com")
    hist = engine.tab_ring.active_tab.history
    assert hist.head is not None and hist.tail is not None
    hist.tail.next = hist.head  # manual loop without updating size
    report = Validator().run(engine.tab_ring)
    assert report["healthy"] is False
    xray = engine.get_xray_window()
    assert xray["total_nodes"] <= hist.size + 2


# ---------------------------------------------------------------------------
# Category 7: Audit log and display (3 tests)
# ---------------------------------------------------------------------------


def test_audit_log_records_actions_and_exports_with_total() -> None:
    """Each engine action adds one log line and export_txt writes header and total."""
    engine = BrowserEngine()
    engine.visit("a.com")
    engine.visit("b.com")
    engine.back()
    assert len(engine.audit_log.entries) == 3

    with tempfile.TemporaryDirectory() as tmp_dir:
        out_path = os.path.join(tmp_dir, "browser_audit_log.txt")
        written = engine.audit_log.export_txt(out_path)
        assert os.path.isfile(written)
        content = open(written, encoding="utf-8").read()
        assert "Tabloop" in content
        assert "Total entries: 3" in content
        assert "VISIT" in content
        assert "BACK" in content


def test_audit_log_records_fail_while_broken_and_pass_after_heal() -> None:
    """Entries written while broken carry FAIL, then PASS once Auto-Heal completes."""
    engine = BrowserEngine()
    engine.visit("a.com")
    engine.visit("b.com")
    engine.inject_pointer_bug("make_cycle")
    assert engine.audit_log.entries[-1].status == "FAIL"
    engine.back()
    assert engine.audit_log.entries[-1].status == "FAIL"
    engine.auto_heal()
    assert engine.audit_log.entries[-1].status == "PASS"


def test_tab_title_is_shortened_for_strip() -> None:
    """Tab title is 'New Tab' when empty and capped at 22 characters when populated."""
    engine = BrowserEngine()
    tab = engine.tab_ring.active_tab
    assert tab.title == "New Tab"
    engine.visit("https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference")
    assert len(tab.title) == 22
    assert tab.title.endswith("...")


ALL_TESTS = [
    test_visit_builds_list_in_order,
    test_back_and_forward_move_current_page,
    test_back_on_empty_and_first_is_noop,
    test_forward_at_end_is_noop,
    test_visit_after_back_cuts_forward_pages_and_fixes_size,
    test_history_current_position_reports_1_based_index,
    test_next_and_prev_wrap_around_ring,
    test_single_tab_cycle_stays_put_and_logs_noop,
    test_each_tab_keeps_isolated_history,
    test_tab_ids_are_unique_and_never_reused,
    test_closing_active_tab_moves_to_next_neighbour,
    test_last_tab_cannot_be_closed,
    test_switching_to_unknown_tab_is_noop,
    test_invalid_urls_raise_value_error,
    test_missing_scheme_gets_https_prefix,
    test_fresh_engine_passes_all_8_checks,
    test_chaos_break_prev_is_detected,
    test_chaos_make_cycle_is_detected_by_floyd_and_checks,
    test_chaos_wrong_size_is_detected,
    test_empty_tab_with_wrong_size_is_detected,
    test_auto_heal_repairs_all_three_bug_kinds,
    test_auto_heal_restores_lost_current_pointer_to_tail,
    test_floyd_detects_hand_made_loop_and_handles_none,
    test_walks_on_broken_list_stay_bounded,
    test_audit_log_records_actions_and_exports_with_total,
    test_audit_log_records_fail_while_broken_and_pass_after_heal,
    test_tab_title_is_shortened_for_strip,
]


def main() -> int:
    """Run all 27 automated engine tests and return 0 iff all pass."""
    passed = 0
    failed = 0
    for fn in ALL_TESTS:
        try:
            fn()
            print(f"PASS {fn.__name__}")
            passed += 1
        except Exception as exc:  # noqa: BLE001
            print(f"FAIL {fn.__name__}: {exc}")
            failed += 1
    total = passed + failed
    print(f"\n{passed} passed, {failed} failed, {total} total")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
