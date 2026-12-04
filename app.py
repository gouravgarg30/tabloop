"""Flask web layer for Tabloop (0% JavaScript, Post/Redirect/Get)."""
from __future__ import annotations

import html
from html.parser import HTMLParser
import json
import math
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from flask import Flask, Response, redirect, render_template, request, send_file, url_for
from werkzeug.middleware.proxy_fix import ProxyFix

from engine import BrowserEngine, Tab, clean_url

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
engine = BrowserEngine()
pending_error: str | None = None
_preview_cache: dict[str, dict] = {}


class _MetaParser(HTMLParser):
    """Extract page <title> and <meta name='description'> from HTML."""

    def __init__(self) -> None:
        super().__init__()
        self.in_title = False
        self.title_parts: list[str] = []
        self.description = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        if tag_lower == "title":
            self.in_title = True
        elif tag_lower == "meta" and not self.description:
            attr_map = {k.lower(): (v or "") for k, v in attrs}
            name = attr_map.get("name", "").lower()
            prop = attr_map.get("property", "").lower()
            if name == "description" or prop == "og:description":
                self.description = attr_map.get("content", "").strip()

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)


def _check_frame_block(headers) -> str | None:
    """Return the framing restriction reason if headers block iframe embedding."""
    xfo = (headers.get("X-Frame-Options") or "").strip()
    if xfo:
        upper = xfo.upper()
        if "DENY" in upper or "SAMEORIGIN" in upper or "ALLOW-FROM" in upper:
            return f"X-Frame-Options: {xfo}"

    csp = headers.get("Content-Security-Policy") or ""
    for directive in csp.split(";"):
        part = directive.strip()
        if part.lower().startswith("frame-ancestors"):
            tokens = part.split()[1:]
            if "'none'" in tokens or "'self'" in tokens or (
                tokens and "*" not in tokens and "http://127.0.0.1" not in part
            ):
                return f"CSP: {part[:90]}"
    return None


def _extract_youtube_id(url: str) -> str | None:
    """Return the YouTube video id for watch, short, youtu.be, or embed URLs."""
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if host.startswith("www.") or host.startswith("m."):
        host = host.split(".", 1)[1]
    vid: str | None = None
    if host == "youtu.be":
        vid = parsed.path.strip("/").split("/")[0]
    elif host == "youtube.com":
        if parsed.path == "/watch":
            vid = urllib.parse.parse_qs(parsed.query).get("v", [""])[0]
        elif parsed.path.startswith(("/shorts/", "/embed/", "/live/")):
            parts = [p for p in parsed.path.split("/") if p]
            if len(parts) >= 2:
                vid = parts[1]
    if vid and re.fullmatch(r"[A-Za-z0-9_-]{6,20}", vid):
        return vid
    return None


def _is_youtube_browse_url(url: str) -> bool:
    """Return True for non-embed YouTube pages like homepage or search results."""
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if host.startswith("www.") or host.startswith("m."):
        host = host.split(".", 1)[1]
    return host == "youtube.com" and _extract_youtube_id(url) is None


def _render_youtube_proxy(doc: str, final_url: str) -> str | None:
    """Extract ytInitialData videos from YouTube HTML into a playable 0-JS feed."""
    marker = "ytInitialData"
    idx = doc.find(marker)
    if idx == -1:
        return None
    brace_idx = doc.find("{", idx)
    if brace_idx == -1:
        return None
    try:
        data, _ = json.JSONDecoder().raw_decode(doc, brace_idx)
    except Exception:
        return None

    videos: list[dict[str, str]] = []
    seen_ids: set[str] = set()

    def _walk(node) -> None:
        if len(videos) >= 18:
            return
        if isinstance(node, dict):
            vr = node.get("videoRenderer")
            if isinstance(vr, dict):
                vid = vr.get("videoId")
                if isinstance(vid, str) and vid not in seen_ids:
                    seen_ids.add(vid)
                    title_obj = vr.get("title") or {}
                    title = title_obj.get("simpleText") or "".join(
                        r.get("text", "") for r in title_obj.get("runs", []) if isinstance(r, dict)
                    )
                    chan_obj = vr.get("ownerText") or vr.get("longBylineText") or {}
                    channel = chan_obj.get("simpleText") or "".join(
                        r.get("text", "") for r in chan_obj.get("runs", []) if isinstance(r, dict)
                    )
                    length = (vr.get("lengthText") or {}).get("simpleText", "")
                    views = (vr.get("shortViewCountText") or {}).get("simpleText", "")
                    if title:
                        videos.append(
                            {
                                "id": vid,
                                "title": title,
                                "channel": channel or "YouTube",
                                "length": length,
                                "views": views,
                            }
                        )
            for val in node.values():
                _walk(val)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(data)
    parsed = urllib.parse.urlparse(final_url)
    query_val = urllib.parse.parse_qs(parsed.query).get("search_query", [""])[0]
    search_action = html.escape(url_for("youtube_search", _external=True), quote=True)
    cards_html = []
    for v in videos:
        watch_url = f"https://www.youtube.com/watch?v={v['id']}"
        href = html.escape(url_for("open_link", url=watch_url, _external=True), quote=True)
        thumb = f"https://i.ytimg.com/vi/{html.escape(v['id'], quote=True)}/hqdefault.jpg"
        meta_parts = [p for p in (v["channel"], v["views"], v["length"]) if p]
        meta_line = html.escape(" · ".join(meta_parts))
        cards_html.append(
            f'<a class="yt-card" href="{href}" target="_top">'
            f'<img src="{thumb}" alt="thumbnail">'
            f'<div class="yt-info"><div class="yt-title">{html.escape(v["title"])}</div>'
            f'<div class="yt-meta">{meta_line}</div></div></a>'
        )
    grid = (
        "".join(cards_html)
        if cards_html
        else "<p style='color:#5b687a;'>No videos extracted here. Try searching above (e.g., <em>data structures</em>) or paste any YouTube video URL directly in the address bar.</p>"
    )
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'><style>"
        "body{margin:0;padding:14px;font-family:-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif;background:#f8fafc;color:#182230;}"
        ".yt-bar{display:flex;gap:8px;align-items:center;margin-bottom:14px;flex-wrap:wrap;}"
        ".yt-logo{font-weight:800;font-size:15px;color:#cf222e;}"
        ".yt-form{display:flex;gap:6px;flex:1;min-width:200px;margin:0;}"
        ".yt-input{flex:1;padding:6px 10px;border:1px solid #d8e0ea;border-radius:6px;font-size:13px;}"
        ".yt-btn{padding:6px 12px;border:none;border-radius:6px;background:#cf222e;color:#fff;font-weight:600;cursor:pointer;}"
        ".yt-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(185px,1fr));gap:10px;}"
        ".yt-card{display:flex;flex-direction:column;background:#fff;border:1px solid #d8e0ea;border-radius:8px;overflow:hidden;text-decoration:none;color:inherit;}"
        ".yt-card:hover{border-color:#0969da;}"
        ".yt-card img{width:100%;aspect-ratio:16/9;object-fit:cover;background:#000;}"
        ".yt-info{padding:8px;}"
        ".yt-title{font-size:12px;font-weight:600;line-height:1.3;margin-bottom:4px;}"
        ".yt-meta{font-size:11px;color:#5b687a;}"
        "</style></head><body>"
        "<div class='yt-bar'><span class='yt-logo'>YouTube</span>"
        f"<form class='yt-form' action='{search_action}' method='post' target='_top'>"
        f"<input class='yt-input' type='text' name='q' value='{html.escape(query_val, quote=True)}' placeholder='Search YouTube videos...'>"
        "<button class='yt-btn' type='submit'>Search</button></form></div>"
        f"<div class='yt-grid'>{grid}</div></body></html>"
    )


def inspect_remote_page(url: str) -> dict:
    """Probe URL headers and metadata (cached) to handle iframe-blocking sites cleanly."""
    if not url:
        return {"frame_blocked": False, "embed_url": ""}
    if url in _preview_cache:
        return _preview_cache[url]

    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc or url
    yt_id = _extract_youtube_id(url)
    if yt_id:
        res = {
            "frame_blocked": False,
            "embed_url": f"https://www.youtube.com/embed/{yt_id}",
            "reason": "",
            "title": f"YouTube Video ({yt_id})",
            "description": "",
            "status_code": 200,
            "final_url": url,
            "host": host,
            "unreachable": False,
            "error_detail": "",
        }
        _preview_cache[url] = res
        return res

    result: dict = {
        "frame_blocked": False,
        "embed_url": "",
        "reason": "",
        "title": host,
        "description": "",
        "status_code": None,
        "final_url": url,
        "host": host,
        "unreachable": False,
        "error_detail": "",
    }

    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X) Tabloop/1.0"},
        method="GET",
    )
    raw_html = ""
    try:
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            result["status_code"] = getattr(resp, "status", 200)
            result["final_url"] = resp.geturl() or url
            reason = _check_frame_block(resp.headers)
            if reason:
                result["frame_blocked"] = True
                result["reason"] = reason
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if "html" in ctype or not ctype:
                raw_html = resp.read(49152).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        result["status_code"] = exc.code
        reason = _check_frame_block(exc.headers)
        if reason:
            result["frame_blocked"] = True
            result["reason"] = reason
        try:
            raw_html = exc.read(32768).decode("utf-8", errors="replace")
        except Exception:
            raw_html = ""
    except Exception as exc:
        result["unreachable"] = True
        result["error_detail"] = str(exc)

    if raw_html:
        parser = _MetaParser()
        try:
            parser.feed(raw_html)
        except Exception:
            pass
        title = " ".join("".join(parser.title_parts).split())
        if title:
            result["title"] = title[:120]
        if parser.description:
            result["description"] = parser.description[:260]

    if not result["unreachable"]:
        if len(_preview_cache) >= 64:
            _preview_cache.clear()
        _preview_cache[url] = result
    return result

BOOKMARKS: list[dict[str, str | bool]] = [
    {"label": "Wikipedia", "url": "https://wikipedia.org", "blocked": False},
    {"label": "Python Docs", "url": "https://docs.python.org", "blocked": False},
    {"label": "MDN", "url": "https://developer.mozilla.org", "blocked": True},
    {"label": "example.com", "url": "https://example.com", "blocked": False},
    {"label": "GitHub", "url": "https://github.com", "blocked": True},
    {"label": "Hacker News", "url": "https://news.ycombinator.com", "blocked": True},
]


def build_ring_svg(
    tabs: list[Tab],
    active_tab: Tab,
    broken_tab_ids: set[int],
) -> dict:
    """Compute coordinates for the inline SVG circular doubly linked Tab Ring."""
    cx, cy, radius = 128.0, 110.0, 72.0
    node_r = 23.0
    count = len(tabs)
    nodes: list[dict] = []
    edges: list[dict] = []

    for idx, tab in enumerate(tabs):
        angle = (-math.pi / 2.0) + (2.0 * math.pi * idx / max(count, 1))
        nx = cx + radius * math.cos(angle)
        ny = cy + radius * math.sin(angle)
        nodes.append(
            {
                "tab_id": tab.tab_id,
                "label": f"Tab {tab.tab_id}",
                "x": round(nx, 1),
                "y": round(ny, 1),
                "badge_x": round(nx + 17.0, 1),
                "badge_y": round(ny - 17.0, 1),
                "is_active": tab.tab_id == active_tab.tab_id,
                "is_broken": tab.tab_id in broken_tab_ids,
            }
        )

    if count > 1:
        for idx in range(count):
            src = nodes[idx]
            dst = nodes[(idx + 1) % count]
            dx = dst["x"] - src["x"]
            dy = dst["y"] - src["y"]
            dist = math.hypot(dx, dy) or 1.0
            ux, uy = dx / dist, dy / dist
            # Slight outward bow from center so circular flow reads naturally.
            mx = (src["x"] + dst["x"]) / 2.0
            my = (src["y"] + dst["y"]) / 2.0
            ox, oy = mx - cx, my - cy
            olen = math.hypot(ox, oy) or 1.0
            ctrl_x = mx + (ox / olen) * (24.0 if count == 2 else 18.0)
            ctrl_y = my + (oy / olen) * (24.0 if count == 2 else 18.0)

            sx = src["x"] + ux * (node_r + 3.0)
            sy = src["y"] + uy * (node_r + 3.0)
            ex = dst["x"] - ux * (node_r + 5.0)
            ey = dst["y"] - uy * (node_r + 5.0)
            is_wrap = idx == count - 1
            lx = ctrl_x + (ox / olen) * 14.0
            ly = ctrl_y + (oy / olen) * 14.0
            edges.append(
                {
                    "path": f"M {sx:.1f} {sy:.1f} Q {ctrl_x:.1f} {ctrl_y:.1f} {ex:.1f} {ey:.1f}",
                    "is_wrap": is_wrap,
                    "label": "wraps" if is_wrap else "",
                    "label_x": round(lx, 1),
                    "label_y": round(ly, 1),
                }
            )

    wrap_text = (
        f"tab {tabs[-1].tab_id} -> tab {tabs[0].tab_id} wraps"
        if count > 1
        else f"tab {tabs[0].tab_id} points to itself"
    )
    return {
        "cx": cx,
        "cy": cy,
        "count": count,
        "nodes": nodes,
        "edges": edges,
        "wrap_text": wrap_text,
    }


@app.get("/")
def index():
    """Render the full Tabloop browser simulator from engine state."""
    global pending_error
    error_message = pending_error
    pending_error = None

    validation = engine.validate()
    tabs = engine.tab_ring.iter_tabs()
    active_tab = engine.tab_ring.active_tab
    pos, total_pages = active_tab.history.current_position()
    current_url = active_tab.history.current.url if active_tab.history.current else ""
    xray = engine.get_xray_window(active_tab)
    ring_svg = build_ring_svg(tabs, active_tab, validation["broken_tab_ids"])
    preview = inspect_remote_page(current_url)

    return render_template(
        "index.html",
        validation=validation,
        tabs=tabs,
        active_tab=active_tab,
        tab_count=engine.tab_ring.tab_count,
        current_url=current_url,
        page_pos=pos,
        total_pages=total_pages,
        can_back=active_tab.history.can_back(),
        can_forward=active_tab.history.can_forward(),
        xray=xray,
        ring_svg=ring_svg,
        preview=preview,
        bookmarks=BOOKMARKS,
        recent_logs=engine.audit_log.recent(15),
        total_logs=len(engine.audit_log.entries),
        error_message=error_message,
    )


@app.post("/visit")
def visit():
    """Visit the typed or bookmarked URL in the active tab."""
    global pending_error
    raw_url = request.form.get("url", "")
    ok, msg = engine.visit(raw_url)
    if not ok:
        pending_error = msg
    return redirect(url_for("index"))


@app.post("/back")
def back():
    """Move one page back in the active tab."""
    global pending_error
    ok, msg = engine.back()
    if not ok:
        pending_error = msg
    return redirect(url_for("index"))


@app.post("/forward")
def forward():
    """Move one page forward in the active tab."""
    global pending_error
    ok, msg = engine.forward()
    if not ok:
        pending_error = msg
    return redirect(url_for("index"))


@app.post("/new-tab")
def new_tab():
    """Open a new blank tab and switch focus to it."""
    engine.open_tab()
    return redirect(url_for("index"))


@app.post("/switch/<int:tab_id>")
def switch_tab(tab_id: int):
    """Switch focus to the selected tab."""
    global pending_error
    ok, msg = engine.switch_tab(tab_id)
    if not ok:
        pending_error = msg
    return redirect(url_for("index"))


@app.post("/close/<int:tab_id>")
def close_tab(tab_id: int):
    """Close the specified tab unless it is the last remaining tab."""
    global pending_error
    ok, msg = engine.close_tab(tab_id)
    if not ok:
        pending_error = msg
    return redirect(url_for("index"))


@app.post("/cycle/next")
def cycle_next():
    """Move focus to the next tab in the circular ring."""
    global pending_error
    ok, msg = engine.cycle_next()
    if not ok:
        pending_error = msg
    return redirect(url_for("index"))


@app.post("/cycle/prev")
def cycle_prev():
    """Move focus to the previous tab in the circular ring."""
    global pending_error
    ok, msg = engine.cycle_prev()
    if not ok:
        pending_error = msg
    return redirect(url_for("index"))


@app.post("/chaos/inject")
def inject():
    """Inject a random pointer/size fault into the active tab."""
    engine.inject_pointer_bug()
    return redirect(url_for("index"))


@app.post("/chaos/heal")
def heal():
    """Run Auto-Heal across every tab's browsing history."""
    engine.auto_heal()
    return redirect(url_for("index"))


def _rewrite_proxied_links(doc: str, base_url: str) -> str:
    """Route clicked <a> links and GET <form> submissions through Tabloop's history."""
    anchor_pattern = re.compile(r"<a\b([^>]*?)>", re.IGNORECASE | re.DOTALL)
    form_pattern = re.compile(r"<form\b([^>]*?)>", re.IGNORECASE | re.DOTALL)
    href_pattern = re.compile(r'(\bhref\s*=\s*)(["\'])([^"\']*)\2', re.IGNORECASE)
    action_pattern = re.compile(r'(\baction\s*=\s*)(["\'])([^"\']*)\2', re.IGNORECASE)
    method_pattern = re.compile(r'\bmethod\s*=\s*(["\']?)(\w+)\1', re.IGNORECASE)
    target_pattern = re.compile(r'\s*\btarget\s*=\s*(["\'])[^"\']*\1', re.IGNORECASE)

    def _replace_anchor(match: re.Match[str]) -> str:
        attrs = match.group(1)
        href_match = href_pattern.search(attrs)
        if not href_match:
            return match.group(0)
        raw_href = html.unescape(href_match.group(3)).strip()
        if not raw_href or raw_href.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
            return match.group(0)
        resolved = urllib.parse.urljoin(base_url, raw_href)
        parsed = urllib.parse.urlparse(resolved)
        if parsed.scheme.lower() not in ("http", "https"):
            return match.group(0)
        proxied_href = url_for("open_link", url=resolved, _external=True)
        cleaned_attrs = target_pattern.sub("", attrs)
        cleaned_attrs = href_pattern.sub(
            lambda hm: f'{hm.group(1)}"{html.escape(proxied_href, quote=True)}"',
            cleaned_attrs,
            count=1,
        )
        return f'<a{cleaned_attrs} target="_top">'

    def _replace_form(match: re.Match[str]) -> str:
        attrs = match.group(1)
        m_match = method_pattern.search(attrs)
        if m_match and m_match.group(2).lower() == "post":
            return match.group(0)
        a_match = action_pattern.search(attrs)
        raw_action = html.unescape(a_match.group(3)).strip() if a_match else ""
        resolved_action = urllib.parse.urljoin(base_url, raw_action) if raw_action else base_url
        parsed = urllib.parse.urlparse(resolved_action)
        if parsed.scheme.lower() not in ("http", "https"):
            return match.group(0)
        form_endpoint = html.escape(url_for("proxy_form", _external=True), quote=True)
        cleaned_attrs = target_pattern.sub("", attrs)
        if a_match:
            cleaned_attrs = action_pattern.sub(
                lambda am: f'{am.group(1)}"{form_endpoint}"',
                cleaned_attrs,
                count=1,
            )
        else:
            cleaned_attrs = f'{cleaned_attrs} action="{form_endpoint}"'
        hidden = (
            f'<input type="hidden" name="__tabloop_action" '
            f'value="{html.escape(resolved_action, quote=True)}">'
        )
        return f'<form{cleaned_attrs} target="_top">{hidden}'

    doc = anchor_pattern.sub(_replace_anchor, doc)
    return form_pattern.sub(_replace_form, doc)


@app.get("/proxy-form")
def proxy_form():
    """Handle GET search/navigation forms submitted from proxied pages."""
    global pending_error
    action_url = request.args.get("__tabloop_action", "").strip()
    if not action_url:
        return redirect(url_for("index"))
    params = [(k, v) for k, v in request.args.items(multi=True) if k != "__tabloop_action"]
    parsed = urllib.parse.urlparse(action_url)
    existing = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    merged_query = urllib.parse.urlencode(existing + params)
    full_url = urllib.parse.urlunparse(parsed._replace(query=merged_query))
    ok, msg = engine.visit(full_url)
    if not ok:
        pending_error = msg
    return redirect(url_for("index"))


@app.get("/open-link")
def open_link():
    """Visit a link clicked inside Page Preview and redirect back to /."""
    global pending_error
    raw_url = request.args.get("url", "")
    active_tab = engine.tab_ring.active_tab
    current_url = active_tab.history.current.url if active_tab.history.current else ""
    if raw_url and raw_url != current_url:
        ok, msg = engine.visit(raw_url)
        if not ok:
            pending_error = msg
    return redirect(url_for("index"))


@app.post("/youtube-search")
def youtube_search():
    """Navigate to YouTube search results inside Tabloop."""
    global pending_error
    query = request.form.get("q", "").strip()
    if not query:
        target = "https://www.youtube.com"
    else:
        target = "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": query})
    ok, msg = engine.visit(target)
    if not ok:
        pending_error = msg
    return redirect(url_for("index"))


@app.get("/proxy")
def proxy():
    """Fetch a public page server-side so frame-blocking sites can preview inside iframe."""
    raw_url = request.args.get("url", "")
    try:
        target_url = clean_url(raw_url)
    except ValueError as exc:
        return Response(f"Invalid URL: {html.escape(str(exc))}", status=400, mimetype="text/plain")

    host = (urllib.parse.urlparse(target_url).hostname or "").lower()
    if host in ("127.0.0.1", "localhost", "::1", "0.0.0.0"):
        return Response("Localhost URLs cannot be proxied.", status=400, mimetype="text/plain")

    req = urllib.request.Request(
        target_url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept-Encoding": "identity",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            status = getattr(resp, "status", 200)
            final_url = resp.geturl() or target_url
            ctype = resp.headers.get("Content-Type") or "text/html; charset=utf-8"
            raw_bytes = resp.read(2_500_000)
    except urllib.error.HTTPError as exc:
        status = exc.code
        final_url = target_url
        ctype = exc.headers.get("Content-Type") or "text/html; charset=utf-8"
        raw_bytes = exc.read(500_000)
    except Exception as exc:
        msg = html.escape(str(exc))
        return Response(
            f"<html><body style='font-family:sans-serif;padding:24px;'>"
            f"<h3>Could not load preview</h3><p>{msg}</p></body></html>",
            status=502,
            mimetype="text/html",
        )

    if "html" not in ctype.lower():
        return Response(raw_bytes, status=status, content_type=ctype)

    charset = "utf-8"
    m = re.search(r"charset=([^\s;]+)", ctype, re.IGNORECASE)
    if m:
        charset = m.group(1).strip("\"'")
    try:
        doc = raw_bytes.decode(charset, errors="replace")
    except LookupError:
        doc = raw_bytes.decode("utf-8", errors="replace")

    if _is_youtube_browse_url(final_url):
        yt_html = _render_youtube_proxy(doc, final_url)
        if yt_html is not None:
            return Response(yt_html, status=200, content_type="text/html; charset=utf-8")

    # Strip meta CSP/X-Frame-Options tags, inject <base>, and keep link clicks in Tabloop.
    doc = re.sub(
        r"<meta[^>]+http-equiv\s*=\s*['\"]?(?:Content-Security-Policy|X-Frame-Options)['\"]?[^>]*>",
        "",
        doc,
        flags=re.IGNORECASE,
    )
    doc = _rewrite_proxied_links(doc, final_url)
    base_tag = f'<base href="{html.escape(final_url, quote=True)}">'
    if re.search(r"<head[^>]*>", doc, re.IGNORECASE):
        doc = re.sub(
            r"(<head[^>]*>)",
            lambda match: match.group(1) + base_tag,
            doc,
            count=1,
            flags=re.IGNORECASE,
        )
    else:
        doc = base_tag + doc

    return Response(doc, status=status, content_type="text/html; charset=utf-8")


@app.post("/export")
def export():
    """Write browser_audit_log.txt and send it as a download."""
    export_path = os.path.join(BASE_DIR, "browser_audit_log.txt")
    engine.audit_log.export_txt(export_path)
    return send_file(
        export_path,
        as_attachment=True,
        download_name="browser_audit_log.txt",
        mimetype="text/plain",
    )


if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    app.run(host=host, port=port, debug=False)
