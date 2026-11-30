"""
Backup, Restore, and Agent Migration pages.
"""
import copy
import csv
import customtkinter as ctk
import hashlib
import json
import os
import platform
import re as _re
import threading
import unicodedata
from collections import Counter
from tkinter import filedialog, messagebox
from datetime import datetime, timezone
from typing import Optional

import theme
from app import (run_async, LogBox, CARD, GREEN, GREEN_HOVER, ACCENT,
                 ACCENT_HOVER, WARN, WARN_HOVER, INFO, cli_log,
                 _ConsoleProxy, _help_btn, _ToolTip, UI_FONT, MONO_FONT, BRAND,
                 BRAND_HOVER, CARD_ELEVATED, BORDER, NEUTRAL, NEUTRAL_HOVER,
                 TEXT, TEXT_MUTED, TEXT_FAINT, SIDEBAR_BG, CONSOLE_BG)
from export_utils import (export_report, capped_text, compares_an_account,
                          operator_only_detail, operator_only_notice,
                          OPERATOR_ONLY_TITLE, validation_export_prompt)
from s1_api import S1APIError, ENDPOINT_TAG_TYPE
from config import APP_VERSION
import migtools

EXCL_TYPES = ["white_hash", "path", "file_type", "certificate", "browser"]

BACKUP_ELEMENTS = [
    # ── Core config ──
    "policy",
    "exclusions",
    "unified_exclusions",
    "blocklist",
    # ── Firewall ──
    "firewall_rules",
    "firewall_config",
    # ── Network Quarantine ──
    "nq_config",
    "nq_rules",
    # ── Device Control ──
    "device_control_rules",
    "device_control_config",
    # ── Tags ──
    "tags_firewall",
    "tags_network_quarantine",
    "tags_endpoint",
    # ── Detection ──
    "star_rules",
    "saved_filters",
    "threat_intel",
    # ── Config ──
    "config_overrides",
    "log_collection_rules",
    "auto_upgrade_policies",
    "locations",
    # ── Settings ──
    "settings_notifications",
    "settings_sso",
    "settings_smtp",
    "settings_syslog",
    "settings_ad",
    "webhooks",
    "scheduled_reports",
    # ── Users & Roles ──
    "roles",
    "service_users",
    "console_users",
    # ── Other ──
    "gateways",
    "marketplace_apps",
    "scripts",
]

# Elements compared by Migration Validation. Defaults to everything backup
# captures so validation can't silently skip a migrated element — see the
# test_validation_covers_backup_elements guard test which fails if a backup
# element has no comparison category in _summarize_node_payload.
_VALIDATION_ELEMENTS = list(BACKUP_ELEMENTS)


ELEMENT_HELP = {
    "policy": "Endpoint protection policy (mitigation mode, engines, DV settings, etc.)",
    "exclusions": "Legacy exclusion types: hash, path, file type, certificate, browser",
    "unified_exclusions": "Unified Exclusions (v2.1) — includes tag-based exclusions and all "
                          "modern exclusion types. Use this instead of legacy exclusions when "
                          "the source console uses Unified Exclusions.",
    "blocklist": "SHA1/SHA256 hash blocklist (restrictions) entries",
    "firewall_rules": "Firewall Control rules for network traffic filtering",
    "firewall_config": "Firewall Control configuration (enabled, inheritance, location-aware)",
    "nq_config": "Network Quarantine configuration (auto-isolate infected endpoints)",
    "nq_rules": "Network Quarantine allow-rules for quarantined endpoints",
    "device_control_rules": "Device Control rules (USB, Bluetooth block/allow)",
    "device_control_config": "Device Control configuration (enabled, reporting)",
    "tags_firewall": "Firewall rule tags for organizing rules by location",
    "tags_network_quarantine": "Network Quarantine rule tags",
    "tags_endpoint": "Device inventory and unified endpoint tags",
    "star_rules": "STAR Custom Detection rules (S1QL-based threat hunting rules)",
    "saved_filters": "Saved Deep Visibility / SDL search filters",
    "threat_intel": "Threat Intelligence IOC indicators (account level only)",
    "config_overrides": "Persistent agent configuration overrides",
    "log_collection_rules": "XDR log collection rules for 3rd-party data ingestion",
    "auto_upgrade_policies": "Agent auto-upgrade policy schedules",
    "locations": "Network locations used by firewall location-awareness rules",
    "settings_notifications": "Notification settings and email recipients",
    "settings_sso": "SSO / SAML single sign-on configuration",
    "settings_smtp": "SMTP relay settings for email notifications",
    "settings_syslog": "Syslog forwarding configuration",
    "settings_ad": "Active Directory integration settings",
    "webhooks": "Notification webhook endpoints (Slack/Teams/generic HTTP)",
    "scheduled_reports": "Scheduled / saved console reports",
    "roles": "RBAC custom role definitions (account level only)",
    "service_users": "API service user accounts (account level only)",
    "console_users": "Console (human) login users — only locally-created "
                      "users are migrated; SSO/SCIM users auto-provision on "
                      "login. Each created user is sent an invitation email "
                      "by SentinelOne (account level only).",
    "gateways": "Management proxy / gateway configurations (no API — "
                "listed for manual setup on the destination)",
    "marketplace_apps": "Inventory of installed Singularity Marketplace apps "
                       "(read-only — re-install manually on destination as "
                       "each app requires its own OAuth / credentials)",
    "scripts": "Remote Scripts library (custom scripts). Inventory only — the "
               "script body is held in per-tenant cloud storage and isn't "
               "returned by the API, so each script is listed for manual "
               "re-upload on the destination (account level only).",
}


def _build_elements_section(parent, row, title="Elements"):
    """Build a collapsible elements section with checkboxes and help tooltips.
    Returns (container_frame, elem_vars dict)."""
    collapsed = ctk.BooleanVar(value=True)  # True = collapsed

    # header row
    hdr = ctk.CTkFrame(parent, fg_color="transparent")
    hdr.grid(row=row, column=0, columnspan=2, padx=12, pady=(8, 0), sticky="ew")

    toggle_btn = ctk.CTkButton(
        hdr, text=f"▶ {title} ({len(BACKUP_ELEMENTS)} items — all selected)",
        font=(UI_FONT, 13), fg_color="transparent", hover_color=NEUTRAL_HOVER,
        text_color=TEXT, anchor="w", height=28,
        command=lambda: _toggle())
    toggle_btn.pack(side="left", fill="x", expand=True)

    # content frame (hidden by default)
    content = ctk.CTkFrame(parent, fg_color="transparent")
    # don't grid yet — starts collapsed

    # checkboxes with help tooltips
    elem_vars = {}
    for i, el in enumerate(BACKUP_ELEMENTS):
        var = ctk.BooleanVar(value=True)
        f = ctk.CTkFrame(content, fg_color="transparent")
        f.grid(row=i // 4, column=i % 4, padx=4, pady=1, sticky="w")
        ctk.CTkCheckBox(f, text=el, variable=var,
                        font=(UI_FONT, 10), width=20).pack(
            side="left")
        help_text = ELEMENT_HELP.get(el, "")
        if help_text:
            tip = ctk.CTkLabel(f, text="ⓘ", font=(UI_FONT, 10),
                               text_color=TEXT_FAINT, cursor="hand2", width=16)
            tip.pack(side="left", padx=(2, 0))
            tt = _ToolTip(tip, f"{el}: {help_text}", wraplength=300)
            tip.bind("<Enter>", lambda e, w=tip:
                     w.configure(text_color=INFO), add="+")
            tip.bind("<Leave>", lambda e, w=tip:
                     w.configure(text_color=TEXT_FAINT), add="+")
            tip.bind("<Button-1>", lambda e, t=tt: t._toggle(), add="+")
        elem_vars[el] = var

    # select all / deselect all
    sel_frame = ctk.CTkFrame(content, fg_color="transparent")
    sel_frame.grid(row=len(BACKUP_ELEMENTS) // 4 + 1, column=0,
                   columnspan=4, pady=(4, 4), sticky="w")
    ctk.CTkButton(sel_frame, text="Select All", width=80, height=24,
                  font=(UI_FONT, 10), fg_color=NEUTRAL,
                  command=lambda: _update_all(True)
                  ).pack(side="left", padx=(0, 6))
    ctk.CTkButton(sel_frame, text="Deselect All", width=80, height=24,
                  font=(UI_FONT, 10), fg_color=NEUTRAL,
                  command=lambda: _update_all(False)
                  ).pack(side="left")

    def _count_selected():
        n = sum(1 for v in elem_vars.values() if v.get())
        return n

    def _update_header():
        n = _count_selected()
        arrow = "▼" if not collapsed.get() else "▶"
        toggle_btn.configure(
            text=f"{arrow} {title} ({n}/{len(BACKUP_ELEMENTS)} selected)")

    def _update_all(val):
        for v in elem_vars.values():
            v.set(val)
        _update_header()

    def _toggle():
        if collapsed.get():
            collapsed.set(False)
            content.grid(row=row + 1, column=0, columnspan=2,
                         padx=12, pady=(0, 8), sticky="ew")
        else:
            collapsed.set(True)
            content.grid_forget()
        _update_header()

    # track checkbox changes to update header count
    for var in elem_vars.values():
        var.trace_add("write", lambda *a: _update_header())

    _update_header()
    return hdr, elem_vars


class ProgressTable(ctk.CTkFrame):
    """Live progress for backup/restore runs, grouped by site.

    Each site is a card with its own number, badge, done/total count and
    bar, and its groups are numbered 1, 2, 3 within the site. Account and
    global settings get a card each.

    The cards are drawn as items on one `tk.Canvas`, not built from
    widgets: on macOS, Tk slows down quadratically with the number of
    visible child widgets (221 rows of CTkLabels took 33 s to appear),
    while canvas items cost microseconds.
    """

    # (bg, fg) per status; each is a (light, dark) pair — CTk labels accept them.
    STATUS_COLORS = {
        "pending":  (("#E4E7EC", "#444"),    ("#5A6270", "#888")),
        "running":  (("#DBEAFE", "#1a3a5c"), ("#1D4ED8", "#4da6ff")),
        "done":     (("#D1FAE5", "#0d3b2e"), ("#047857", "#00b894")),
        "error":    (("#FFE4E6", "#3b0d1e"), ("#BE123C", "#e94560")),
        "skipped":  (("#E4E7EC", "#333"),    ("#8A909C", "#666")),
    }
    STATUS_TEXT = {"pending": "waiting", "running": "running",
                   "done": "done", "error": "failed", "skipped": "skipped"}
    TALLIES = (("done", "✓", "done"), ("error", "✗", "failed"),
               ("skipped", "⏭", "skipped"), ("pending", "◌", "waiting"))
    RUNNING_TINT = ("#EEF0FF", "#2E2C48")
    FOLD_AT = 14
    HEAD_H, ROW_H, GAP = 44, 28, 8
    FONTS = {"title": (UI_FONT, 13, "bold"), "sub": (UI_FONT, 11),
             "issues": (UI_FONT, 11, "bold"), "count": (MONO_FONT, 11),
             "glyph": (UI_FONT, 11, "bold"), "chev": (UI_FONT, 16),
             "mark": (MONO_FONT, 11), "name": (UI_FONT, 12),
             "pill": (UI_FONT, 10, "bold"), "detail": (MONO_FONT, 10)}

    def __init__(self, master, height: int = 300,
                 empty_text: str = "Progress shows here, site by site, once "
                                   "the run starts.", **kw):
        kw.setdefault("fg_color", CARD)
        kw.setdefault("corner_radius", 12)
        super().__init__(master, **kw)
        import tkinter as _tk

        self._flush_job = None
        self._scroll_job = None
        self._resize_job = None
        self._scroll_pos = (0.0, 1.0)
        self._tip = {"win": None, "job": None}
        self._fonts = {}
        self._drawn_width = 0
        self._reset_model()
        self._build_strip()

        # Outer canvas (the scrollable viewport).
        self._view = _tk.Canvas(
            self, highlightthickness=0, bd=0, height=height)
        theme.tk_track(self._view, self._repaint_theme)
        self._vscroll = ctk.CTkScrollbar(
            self, orientation="vertical", command=self._view.yview)
        self._view.configure(yscrollcommand=self._queue_scrollbar)

        self._view.grid(row=1, column=0, sticky="nsew")
        self._vscroll.grid(row=1, column=1, sticky="ns")
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._view.bind("<Configure>", self._on_canvas_configure)
        # Wheel scrolling on the canvas (see _bind_wheel).
        self._bind_wheel(self._view)
        hand = (lambda _e: self._view.configure(cursor="hand2"),
                lambda _e: self._view.configure(cursor=""))
        for tag, seq, fn in (("head", "<Button-1>", self._on_head_click),
                             ("head", "<Enter>", hand[0]),
                             ("head", "<Leave>", hand[1]),
                             ("tip", "<Enter>", self._on_tip_enter),
                             ("tip", "<Leave>", self._tip_hide)):
            self._view.tag_bind(tag, seq, fn)

        self._empty = ctk.CTkLabel(self, text=empty_text, font=(UI_FONT, 12),
                                   text_color=TEXT_MUTED)
        self._show_empty(True)

    def _reset_model(self):
        self._rows = {}
        self._row_ids = []
        self._sections = {}
        self._order = []
        self._content_h = 1
        self._kinds = dict.fromkeys(("global", "account", "site", "other"), 0)
        self._groups = 0
        self._counts = dict.fromkeys(self.STATUS_COLORS, 0)
        self._only_failed = False

    def _build_strip(self):
        strip = ctk.CTkFrame(self, fg_color="transparent")
        strip.grid(row=0, column=0, columnspan=2, sticky="ew",
                   padx=14, pady=(10, 2))
        strip.grid_columnconfigure(1, weight=1)
        self._scope_lbl = ctk.CTkLabel(strip, text="", text_color=TEXT,
                                       font=(UI_FONT, 12, "bold"))
        self._scope_lbl.grid(row=0, column=0, sticky="w")
        tallies = ctk.CTkFrame(strip, fg_color="transparent")
        tallies.grid(row=0, column=1, sticky="w", padx=(16, 0))
        self._tally = {}
        for col, (key, mark, _word) in enumerate(self.TALLIES):
            lbl = ctk.CTkLabel(tallies, text="", font=(UI_FONT, 12),
                               text_color={"done": GREEN, "error": ACCENT}.get(
                                   key, TEXT_MUTED))
            lbl.grid(row=0, column=col, padx=(0, 14))
            lbl.grid_remove()
            self._tally[key] = (lbl, mark)
        self._fold_btn = _ghost_button(strip, "Fold all",
                                       command=self._toggle_fold_all,
                                       width=92, height=26, font=(UI_FONT, 11))
        self._fold_btn.grid(row=0, column=2, padx=(8, 0))
        self._failed_btn = _ghost_button(strip, "",
                                         command=self._toggle_only_failed,
                                         width=160, height=26,
                                         font=(UI_FONT, 11))
        self._failed_btn.grid(row=0, column=3, padx=(8, 0))
        for btn in (self._fold_btn, self._failed_btn):
            btn._busy_exempt = True
            btn.grid_remove()
        self._strip = strip

    def _show_empty(self, empty):
        for widget in (self._strip, self._view, self._vscroll):
            _grid_visible(widget, not empty)
        if empty:
            self._empty.grid(row=1, column=0, columnspan=2, sticky="nsew",
                             pady=24)
        else:
            self._empty.grid_remove()

    # ── scrolling plumbing ────────────────────────────────────────────

    def _on_canvas_configure(self, event):
        if event.width == self._drawn_width or not self._order:
            return
        if self._resize_job is not None:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(60, self._relayout)

    def _repaint_theme(self, canvas):
        canvas.configure(bg=theme.tkcolor(CARD))
        if self._order:
            self._relayout()

    def _set_scaling(self, *args, **kwargs):
        super()._set_scaling(*args, **kwargs)
        self._fonts = {}
        if self._order:
            self._relayout()

    def _queue_scrollbar(self, first, last):
        self._scroll_pos = (first, last)
        if self._scroll_job is None:
            self._scroll_job = self.after(15, self._apply_scrollbar)

    def _apply_scrollbar(self):
        self._scroll_job = None
        self._vscroll.set(*self._scroll_pos)

    def _bind_wheel(self, widget):
        """Bind mouse-wheel and arrow-keys to scroll the inner canvas.
        Tkinter's wheel events are platform-specific:
          • macOS:   `<MouseWheel>` with delta of ±1/2 per notch.
          • Windows: `<MouseWheel>` with delta of ±120 per notch.
          • X11:     `<Button-4>` (up) / `<Button-5>` (down).
        Calling `add='+'` keeps any existing bindings intact.
        """
        def on_wheel(event):
            d = getattr(event, "delta", 0)
            if d:
                step = -1 if d > 0 else 1
                if abs(d) >= 120:        # Windows
                    step = -1 * int(d / 120)
            else:                        # X11
                step = -1 if event.num == 4 else 1
            self._view.yview_scroll(step, "units")
            return "break"

        widget.bind("<MouseWheel>", on_wheel, add="+")
        widget.bind("<Button-4>", on_wheel, add="+")
        widget.bind("<Button-5>", on_wheel, add="+")
        # Arrow keys when the canvas has focus.
        widget.bind("<Up>",   lambda _e: (self._view.yview_scroll(-1, "units"), "break"), add="+")
        widget.bind("<Down>", lambda _e: (self._view.yview_scroll( 1, "units"), "break"), add="+")
        widget.bind("<Prior>", lambda _e: (self._view.yview_scroll(-1, "pages"), "break"), add="+")
        widget.bind("<Next>",  lambda _e: (self._view.yview_scroll( 1, "pages"), "break"), add="+")

    def clear(self):
        if self._flush_job is not None:
            try:
                self.after_cancel(self._flush_job)
            except Exception:
                pass
            self._flush_job = None
        self._tip_hide()
        self._view.delete("all")
        self._reset_model()
        self._view.yview_moveto(0)
        self._paint_summary()
        self._show_empty(True)

    @staticmethod
    def _place(path: str, ntype: str):
        parts = [p for p in str(path).strip("/").split("/") if p]
        if ntype == "global" or not parts:
            return "global", "global", "Global settings", "", \
                "Global settings"
        if ntype == "account":
            return f"a:{parts[0]}", "account", parts[0], "account", \
                "Account settings"
        if ntype == "site":
            acct, site = (parts[0], parts[1]) if len(parts) > 1 \
                else ("", parts[0])
            return f"s:{acct}/{site}", "site", site, acct, "Site settings"
        if len(parts) > 2:
            return f"s:{parts[0]}/{parts[1]}", "site", parts[1], parts[0], \
                "/".join(parts[2:])
        return f"o:{parts[0]}", "other", parts[0], "", \
            "/".join(parts[1:]) or parts[0]

    def add_node(self, node_id: str, path: str, ntype: str = "",
                 num: Optional[int] = None):
        """Add a pending row. Returns node_id for later updates."""
        if node_id in self._rows:
            return node_id
        key, kind, title, sub, label = self._place(path, ntype)
        sec = self._sections.get(key)
        if sec is None:
            self._kinds[kind] += 1
            sec = {"key": key, "kind": kind, "title": title, "sub": sub,
                   "num": self._kinds[kind], "pos": len(self._order),
                   "rows": [], "groups": 0,
                   "counts": dict.fromkeys(self.STATUS_COLORS, 0),
                   "open": None, "manual": False, "state": "",
                   "items": None, "y": 0, "bar_span": None}
            self._sections[key] = sec
            self._order.append(key)
        if ntype == "group":
            sec["groups"] += 1
            self._groups += 1
            mark = str(sec["groups"])
        else:
            mark = "⚙"
        self._rows[node_id] = {
            "id": node_id, "key": key, "ntype": ntype, "label": label,
            "mark": mark, "n": len(self._row_ids), "path": path, "num": num,
            "tip": path if num is None else f"{path}\nnode {num} in the "
                                            f"backup",
            "status": "pending", "detail": "", "tone": TEXT_MUTED,
            "items": None, "y": 0, "detail_w": 0}
        self._row_ids.append(node_id)
        sec["rows"].append(node_id)
        sec["counts"]["pending"] += 1
        self._counts["pending"] += 1
        if self._flush_job is None:
            self._flush_job = self.after_idle(self._flush)
        return node_id

    def export_rows(self) -> list:
        out = []
        for key in self._order:
            sec = self._sections[key]
            for nid in sec["rows"]:
                row = self._rows[nid]
                out.append({
                    "id": nid, "path": row.get("path", ""),
                    "type": row["ntype"], "num": row.get("num"),
                    "label": row["label"], "mark": row["mark"],
                    "status": row["status"], "detail": row["detail"],
                    "section": sec["title"], "section_kind": sec["kind"],
                    "section_num": sec["num"], "account": sec["sub"]})
        return out

    def _flush(self):
        self._flush_job = None
        big = len(self._rows) > self.FOLD_AT
        for key in self._order:
            sec = self._sections[key]
            if sec["open"] is None:
                sec["open"] = not big
        self._show_empty(not self._rows)
        self._relayout()
        self._paint_summary()

    def _px(self, value):
        return self._apply_widget_scaling(value)

    def _font(self, name):
        font = self._fonts.get(name)
        if font is None:
            import tkinter.font as _tkfont
            font = _tkfont.Font(
                root=self, font=self._apply_font_scaling(self.FONTS[name]))
            self._fonts[name] = font
        return font

    @staticmethod
    def _fit(text, font, width):
        text = " ".join(str(text).splitlines()).replace("\t", " ")
        if font.measure(text) <= width:
            return text
        if width <= font.measure("…"):
            return ""
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if font.measure(text[:mid] + "…") <= width:
                lo = mid
            else:
                hi = mid - 1
        return text[:lo].rstrip() + "…"

    def _round_rect(self, x0, y0, x1, y1, r, **kw):
        points = (x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r,
                  x1, y1, x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r,
                  x0, y0 + r, x0, y0)
        return self._view.create_polygon(points, smooth=True, **kw)

    def _relayout(self):
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass
            self._resize_job = None
        canvas, px = self._view, self._px
        self._tip_hide()
        canvas.delete("all")
        width = canvas.winfo_width()
        if width < px(200):
            width = px(760)
        self._drawn_width = width
        x0, x1 = px(10), width - px(8)
        y = px(10)
        for key in self._order:
            sec = self._sections[key]
            sec["items"] = None
            rows = [self._rows[nid] for nid in sec["rows"]]
            for row in rows:
                row["items"] = None
            if self._only_failed:
                if not sec["counts"]["error"]:
                    continue
                rows = [row for row in rows if row["status"] == "error"]
            elif not sec["open"]:
                rows = []
            bottom = y + px(self.HEAD_H)
            if rows:
                bottom += len(rows) * px(self.ROW_H) + px(8)
            self._draw_card(sec, x0, y, x1, bottom)
            row_y = y + px(self.HEAD_H)
            for row in rows:
                self._draw_row(row, x0, row_y, x1)
                row_y += px(self.ROW_H)
            y = bottom + px(self.GAP)
        self._content_h = max(1, y)
        canvas.configure(scrollregion=(0, 0, width, y))

    def _draw_card(self, sec, x0, top, x1, bottom):
        canvas, px, color = self._view, self._px, theme.tkcolor
        tags = ("head", f"h{sec['pos']}")
        items = {"card": self._round_rect(x0, top, x1, bottom, px(10),
                                          fill=color(CARD),
                                          outline=color(BORDER))}
        canvas.create_rectangle(x0 + px(2), top + px(2), x1 - px(2),
                                top + px(self.HEAD_H) - px(2),
                                fill=color(CARD), outline="", tags=tags)
        mid = top + px(self.HEAD_H) / 2
        left, r = x0 + px(12), px(12)
        items["badge"] = canvas.create_oval(left, mid - r, left + 2 * r,
                                            mid + r, outline="", tags=tags)
        items["glyph"] = canvas.create_text(left + r, mid, text="",
                                            font=self._font("glyph"),
                                            tags=tags)
        chev_x = x1 - px(14)
        items["chev"] = canvas.create_text(chev_x, mid, text="", anchor="e",
                                           font=self._font("chev"),
                                           fill=color(TEXT_MUTED), tags=tags)
        bar_r = chev_x - px(24)
        bar_l = bar_r - px(110)
        items["track"] = canvas.create_line(bar_l, mid, bar_r, mid,
                                            width=px(6), capstyle="round",
                                            fill=color(BORDER), tags=tags)
        items["bar"] = canvas.create_line(bar_l, mid, bar_l, mid,
                                          width=px(6), capstyle="round",
                                          fill=color(GREEN), tags=tags)
        sec["bar_span"] = (bar_l, bar_r, mid)
        count_r = bar_l - px(12)
        items["count"] = canvas.create_text(count_r, mid, text="",
                                            anchor="e",
                                            font=self._font("count"),
                                            fill=color(TEXT_MUTED), tags=tags)
        issues_r = count_r - self._font("count").measure("000/000") - px(12)
        items["issues"] = canvas.create_text(issues_r, mid, text="",
                                             anchor="e",
                                             font=self._font("issues"),
                                             tags=tags)
        text_x = left + 2 * r + px(10)
        room = max(px(60), issues_r - px(150) - text_x)
        title = self._fit(sec["title"], self._font("title"), room)
        items["title"] = canvas.create_text(text_x, mid, text=title,
                                            anchor="w",
                                            font=self._font("title"),
                                            fill=color(TEXT), tags=tags)
        sub_x = text_x + self._font("title").measure(title)
        sub = self._fit(f"  ·  {sec['sub']}" if sec["sub"] else "",
                        self._font("sub"), max(0, text_x + room - sub_x))
        items["sub"] = canvas.create_text(sub_x, mid, text=sub, anchor="w",
                                          font=self._font("sub"),
                                          fill=color(TEXT_MUTED), tags=tags)
        sec["items"], sec["y"] = items, top
        self._paint_section(sec)

    def _draw_row(self, row, x0, top, x1):
        canvas, px, color = self._view, self._px, theme.tkcolor
        tags = ("row", f"r{row['n']}")
        mid = top + px(self.ROW_H) / 2
        items = {"tint": self._round_rect(
            x0 + px(6), top + px(1), x1 - px(6), top + px(self.ROW_H) - px(1),
            px(6), fill="", outline="", state="hidden", tags=tags)}
        mark_r = x0 + px(46)
        items["mark"] = canvas.create_text(mark_r, mid, text=row["mark"],
                                           anchor="e", font=self._font("mark"),
                                           fill=color(TEXT_FAINT), tags=tags)
        name_x, name_w = mark_r + px(12), px(230)
        # Hover-tooltip: show the FULL path on mouse-over so the operator
        # can confirm what scope this row belongs to.
        items["name"] = canvas.create_text(
            name_x, mid, anchor="w", font=self._font("name"),
            text=self._fit(row["label"], self._font("name"), name_w),
            tags=tags + ("tip",))
        pill_l = name_x + name_w + px(10)
        pill_r = pill_l + px(70)
        items["pill"] = self._round_rect(pill_l, mid - px(11), pill_r,
                                         mid + px(11), px(6), outline="",
                                         tags=tags)
        items["pill_text"] = canvas.create_text(
            (pill_l + pill_r) / 2, mid, text="", font=self._font("pill"),
            tags=tags)
        detail_x = pill_r + px(14)
        row["detail_w"] = max(0, x1 - px(14) - detail_x)
        items["detail"] = canvas.create_text(detail_x, mid, text="",
                                             anchor="w",
                                             font=self._font("detail"),
                                             tags=tags + ("tip",))
        row["items"], row["y"] = items, top
        self._paint_row(row)

    def _item_tag(self, prefix):
        for tag in self._view.gettags("current"):
            if tag[:1] == prefix and tag[1:].isdigit():
                return int(tag[1:])
        return None

    def _on_head_click(self, _event=None):
        pos = self._item_tag("h")
        if pos is not None and pos < len(self._order):
            self._toggle_section(self._sections[self._order[pos]])

    def _on_tip_enter(self, event):
        self._tip_hide()
        n = self._item_tag("r")
        if n is None or n >= len(self._row_ids):
            return
        row = self._rows[self._row_ids[n]]
        text = row["tip"] + (f"\n{row['detail']}" if row["detail"] else "")
        x, y = event.x_root + 16, event.y_root + 14
        self._tip["job"] = self.after(450, lambda: self._tip_show(text, x, y))

    def _tip_show(self, text, x, y):
        import tkinter as _tk
        self._tip["job"] = None
        win = _tk.Toplevel(self)
        win.wm_overrideredirect(True)
        win.wm_geometry(f"+{x}+{y}")
        _tk.Label(win, text=text, justify="left", wraplength=560,
                  background=theme.tkcolor(CARD_ELEVATED),
                  foreground=theme.tkcolor(TEXT), relief="solid",
                  borderwidth=1, font=(MONO_FONT, 10), padx=6,
                  pady=3).pack()
        self._tip["win"] = win

    def _tip_hide(self, _event=None):
        if self._tip["job"] is not None:
            try:
                self.after_cancel(self._tip["job"])
            except Exception:
                pass
            self._tip["job"] = None
        if self._tip["win"] is not None:
            try:
                self._tip["win"].destroy()
            except Exception:
                pass
            self._tip["win"] = None

    def _set_status(self, node_id, status, detail=None, tone=None):
        row = self._rows.get(node_id)
        if row is None:
            return None
        sec = self._sections[row["key"]]
        old = row["status"]
        if old != status:
            for counts in (self._counts, sec["counts"]):
                counts[old] -= 1
                counts[status] += 1
            row["status"] = status
        if detail is not None:
            row["detail"] = detail
        if tone is not None:
            row["tone"] = tone
        moved = self._auto_fold(sec) or (
            self._only_failed and old != status and "error" in (old, status))
        if moved and self._flush_job is None:
            self._relayout()
        else:
            self._paint_row(row)
            self._paint_section(sec)
        self._paint_summary()
        return row

    def _auto_fold(self, sec):
        if sec["manual"]:
            return False
        counts = sec["counts"]
        if counts["running"] or counts["error"]:
            want = True
        elif counts["pending"] or len(self._rows) <= self.FOLD_AT:
            return False
        else:
            want = False
        if sec["open"] is want:
            return False
        sec["open"] = want
        return True

    def _toggle_section(self, sec):
        sec["manual"] = True
        sec["open"] = not sec["open"]
        self._relayout()
        self._paint_summary()

    def _toggle_fold_all(self):
        open_ = not any(self._sections[k]["open"] for k in self._order)
        for key in self._order:
            self._sections[key]["manual"] = True
            self._sections[key]["open"] = open_
        self._relayout()
        self._paint_summary()

    def _toggle_only_failed(self):
        self._only_failed = not self._only_failed
        self._view.yview_moveto(0)
        self._relayout()
        self._paint_summary()

    def _paint_row(self, row):
        items = row["items"]
        if items is None:
            return
        canvas, color = self._view, theme.tkcolor
        status = row["status"]
        bg, fg = self.STATUS_COLORS[status]
        running = status == "running"
        canvas.itemconfigure(items["tint"], state="normal" if running
                             else "hidden",
                             fill=color(self.RUNNING_TINT) if running else "")
        canvas.itemconfigure(items["pill"], fill=color(bg))
        canvas.itemconfigure(items["pill_text"], fill=color(fg),
                             text=self.STATUS_TEXT[status])
        canvas.itemconfigure(items["name"], fill=color(
            TEXT_FAINT if status == "skipped" else TEXT))
        canvas.itemconfigure(items["detail"], fill=color(row["tone"]),
                             text=self._fit(row["detail"],
                                            self._font("detail"),
                                            row["detail_w"]))

    def _paint_section(self, sec):
        counts = sec["counts"]
        total = len(sec["rows"])
        finished = counts["done"] + counts["error"] + counts["skipped"]
        if counts["running"] or (finished and counts["pending"]):
            state = "active"
        elif not finished:
            state = "todo"
        elif counts["error"]:
            state = "error"
        elif counts["done"]:
            state = "done"
        else:
            state = "skipped"
        sec["state"] = state
        items = sec["items"]
        if items is None:
            return
        canvas, color = self._view, theme.tkcolor
        fill, mark, ink, _edge = _STEP_LOOK[
            "todo" if state == "skipped" else state]
        if state == "skipped":
            mark = "–"
        own = {"site": str(sec["num"]), "account": "A",
               "global": "G"}.get(sec["kind"], "•")
        canvas.itemconfigure(items["badge"], fill=color(fill))
        canvas.itemconfigure(items["glyph"], text=mark or own,
                             fill=color(ink))
        canvas.itemconfigure(items["card"], outline=color(
            BRAND if state == "active" else ACCENT if state == "error"
            else BORDER))
        several = "normal" if total > 1 else "hidden"
        canvas.itemconfigure(items["count"], state=several,
                             text=f"{counts['done']}/{total}")
        canvas.itemconfigure(items["track"], state=several)
        left, right, mid = sec["bar_span"]
        value = counts["done"] / total if total else 0.0
        canvas.coords(items["bar"], left, mid, left + (right - left) * value,
                      mid)
        canvas.itemconfigure(items["bar"], state=several if value
                             else "hidden")
        notes = []
        if counts["error"]:
            notes.append(f"{counts['error']} failed")
        if counts["skipped"]:
            notes.append(f"{counts['skipped']} skipped")
        canvas.itemconfigure(items["issues"], text=" · ".join(notes),
                             fill=color(ACCENT if counts["error"]
                                        else TEXT_MUTED))
        canvas.itemconfigure(items["chev"],
                             text="▾" if sec["open"] else "▸")

    def _paint_summary(self):
        parts = ["global settings"] if self._kinds["global"] else []
        for word, n in (("account", self._kinds["account"]),
                        ("site", self._kinds["site"]),
                        ("group", self._groups)):
            if n:
                parts.append(f"{n} {word}{'' if n == 1 else 's'}")
        _configure_changed(self._scope_lbl, text=" · ".join(parts))
        for key, mark, word in self.TALLIES:
            lbl = self._tally[key][0]
            n = self._counts[key]
            if n:
                _configure_changed(lbl, text=f"{mark} {n} {word}")
            _grid_visible(lbl, n > 0)
        failed = self._counts["error"]
        if self._only_failed:
            _configure_changed(self._failed_btn, text="Show all")
        elif failed:
            _configure_changed(self._failed_btn,
                               text=f"Show failed only ({failed})")
        _grid_visible(self._failed_btn, bool(failed or self._only_failed))
        several = len(self._order) > 1
        if several:
            any_open = any(self._sections[k]["open"] for k in self._order)
            _configure_changed(self._fold_btn,
                               text="Fold all" if any_open else "Unfold all")
        _grid_visible(self._fold_btn, several)

    def position_text(self, node_id: str) -> str:
        row = self._rows.get(node_id)
        if row is None:
            return ""
        sec = self._sections[row["key"]]
        if sec["kind"] == "site":
            where = (f"site {sec['num']} of {self._kinds['site']} · "
                     f"{sec['title']}")
            if row["ntype"] == "group":
                return (f"{where} — group {row['mark']} of {sec['groups']}: "
                        f"{row['label']}")
            return f"{where} — site settings"
        if sec["kind"] == "account":
            return f"account {sec['title']} — account settings"
        if sec["kind"] == "global":
            return "global settings"
        return row["label"]

    def set_running(self, node_id: str):
        row = self._set_status(node_id, "running")
        if row is None:
            return
        # Auto-scroll so the active row is always visible. Defer one tick
        # so a pending first draw has happened.
        self.after(20, lambda r=row: self._scroll_to_row(r))

    def _scroll_to_row(self, row):
        sec = self._sections.get(row["key"])
        if self._rows.get(row["id"]) is not row or sec["items"] is None:
            return
        drawn = row["items"] is not None
        top = row["y"] if drawn else sec["y"]
        height = self._px(self.ROW_H if drawn else self.HEAD_H)
        total = self._content_h
        view_top, view_bot = (v * total for v in self._view.yview())
        # Only scroll if the row isn't comfortably in view already.
        if top < view_top + 20 or top + height > view_bot - 20:
            self._view.yview_moveto(
                max(0.0, min(1.0, (top - self._px(40)) / total)))

    def set_done(self, node_id: str, summary: str = ""):
        self._set_status(node_id, "done", summary, TEXT_MUTED)

    def set_error(self, node_id: str, msg: str = ""):
        self._set_status(node_id, "error", msg or None, ACCENT)

    def set_skipped(self, node_id: str, reason: str = ""):
        self._set_status(node_id, "skipped", reason or None, TEXT_FAINT)

    def set_detail(self, node_id: str, text: str):
        row = self._rows.get(node_id)
        if row:
            row["detail"], row["tone"] = text, TEXT_MUTED
            self._paint_row(row)


# The payload shaping lives in migtools so the Operations pages can create
# objects the same way a migration does — an importer that skips it posts
# raw exported JSON and the console rejects every item.
_STRIP_FIELDS = migtools.STRIP_FIELDS
_clean_for_restore = migtools.clean_for_restore


# Read-only / scope-binding fields that must never appear inside a role's
# create `data`. The scope lives in the top-level `filter` instead, and S1
# rejects every one of these in `data` with "Unknown field (code 4000010)".
_ROLE_DATA_READONLY = {
    "id", "createdAt", "updatedAt", "createdBy", "created_by_id",
    "created_by_name", "creator", "creatorId",
    "updatedBy", "updatedById", "updater", "updaterId",
    "usersInRole", "usersInRoles", "users",
    "predefined", "predefinedRole", "editable", "inherited", "inheritedFrom",
    "accountId", "accountName", "accountIds",
    "siteId", "siteName", "siteIds",
    "groupId", "groupName", "groupIds",
    "scope", "scopeId", "scopeName",
}

# Possible boolean keys on a single permission "action" across S1 schema
# variants (the GET role uses one name, the create template may use another).
_ACTION_BOOL_KEYS = ("isEnabled", "isAllowed", "enabled", "allowed", "value",
                     "checked", "granted")


def _role_scope_filter(dest_account_id: str = "", dest_site_id: str = "") -> dict:
    """Top-level `filter` that binds a new role to the destination scope."""
    if dest_site_id:
        return {"siteIds": [dest_site_id]}
    if dest_account_id:
        return {"accountIds": [dest_account_id]}
    return {}


def _perm_ident(d: dict) -> str:
    """Stable identifier for a permission group / action, matched across
    consoles by name (falls back to id/key). Role IDs never match across
    consoles but the permission taxonomy names do."""
    if not isinstance(d, dict):
        return ""
    return str(d.get("name") or d.get("id") or d.get("key") or "").strip().lower()


def _action_bool_key(d: dict):
    """Return the boolean field name present on an action/group dict, if any."""
    if not isinstance(d, dict):
        return None
    for k in _ACTION_BOOL_KEYS:
        if k in d and isinstance(d[k], bool):
            return k
    return None


def _child_action_list(group: dict):
    """The nested list of action dicts inside a permission group."""
    if not isinstance(group, dict):
        return None
    acts = group.get("actions")
    if isinstance(acts, list) and all(isinstance(x, dict) for x in acts):
        return acts
    # Fall back to the first list-of-dicts value (schema-name agnostic).
    for v in group.values():
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            return v
    return None


def _find_permission_list(data: dict):
    """Find the top-level list of permission groups in a role/template dict."""
    if not isinstance(data, dict):
        return None
    for k in ("pages", "roles", "permissions", "features", "groups"):
        v = data.get(k)
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            return v
    for v in data.values():
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            return v
    return None


def _build_source_perm_lookup(pages) -> dict:
    """{group_ident: {action_ident: bool, "__self__": bool}} from a source
    role's permission grants."""
    lookup: dict = {}
    for g in pages or []:
        if not isinstance(g, dict):
            continue
        gid = _perm_ident(g)
        if not gid:
            continue
        amap: dict = {}
        gkey = _action_bool_key(g)
        if gkey is not None:
            amap["__self__"] = bool(g.get(gkey))
        for a in (_child_action_list(g) or []):
            aid = _perm_ident(a)
            akey = _action_bool_key(a)
            if aid and akey is not None:
                amap[aid] = bool(a.get(akey))
        lookup[gid] = amap
    return lookup


def _overlay_role_permissions(template_data: dict, role_def: dict) -> None:
    """Copy the source role's granted permissions onto the destination
    template in place, matching groups/actions by name. Only permissions the
    destination actually exposes (present in the template) are set, so a
    license mismatch can never inject an unknown permission."""
    src = role_def.get("pages")
    if not isinstance(src, list):
        return
    tmpl_list = _find_permission_list(template_data)
    if not tmpl_list:
        return
    lookup = _build_source_perm_lookup(src)
    for g in tmpl_list:
        amap = lookup.get(_perm_ident(g))
        if not amap:
            continue
        gkey = _action_bool_key(g)
        if gkey is not None and "__self__" in amap:
            g[gkey] = amap["__self__"]
        for a in (_child_action_list(g) or []):
            akey = _action_bool_key(a)
            if akey is None:
                continue
            av = amap.get(_perm_ident(a))
            if av is not None:
                a[akey] = av


def _build_role_payload(role_def: dict, template=None) -> dict:
    """Build the create `data` for a custom RBAC role.

    Preferred path: start from the destination's own role template (the
    create-ready skeleton returned by GET /rbac/role for the target scope),
    stamp the source name/description, and overlay the source's granted
    permissions. This is authoritative for the destination schema and its
    licensed permission set, so it survives console-to-console differences.

    Fallback (no template available): a minimal name/description payload.
    """
    role_def = role_def or {}
    if isinstance(template, dict) and template:
        data = copy.deepcopy(template)
        for k in list(data.keys()):
            if k in _ROLE_DATA_READONLY:
                data.pop(k, None)
        data["name"] = role_def.get("name")
        desc = role_def.get("description")
        if desc is not None:
            data["description"] = desc
        _overlay_role_permissions(data, role_def)
        return data
    data = {"name": role_def.get("name")}
    desc = role_def.get("description")
    if desc is not None:
        data["description"] = desc
    return data


# S1 names the fields it doesn't know in the rejection itself, in one of
# two shapes:
#   "data: dict_values(['pages']): Unknown field (code 4000010)"
#   "data: pages: Unknown field"
_UNKNOWN_FIELD_RES = (
    _re.compile(r"dict_values\(\[([^\]]*)\]\)\s*:\s*unknown field",
                _re.IGNORECASE),
    _re.compile(r"data:\s*([\w, ]+?)\s*:\s*unknown field", _re.IGNORECASE),
)


def _strip_unknown_fields(payload: dict, err_text: str):
    """Drop the fields an "Unknown field" rejection names, for one retry.

    The destination's own role template (GET /rbac/role) comes back with a
    `pages` permission tree that POST /rbac/role then refuses — every
    custom role of the Beijer Ref account died on
    "data: dict_values(['pages']): Unknown field" (2026-09-02). Rather than
    guess what that console calls the field instead, re-send without the
    part it rejected: a role with no permissions is visible and fixable,
    an absent role is neither. Only fields actually present are reported
    as dropped, so a no-op retry never happens.
    """
    named = []
    for rx in _UNKNOWN_FIELD_RES:
        for m in rx.finditer(err_text or ""):
            for part in m.group(1).split(","):
                field = part.strip().strip("'\"")
                if field and field not in named:
                    named.append(field)
    dropped = [f for f in named if f in (payload or {})]
    if not dropped:
        return payload, []
    return ({k: v for k, v in payload.items() if k not in dropped}, dropped)


def _build_service_user_payload(src: dict, dest_account_id: str,
                                dest_sites: dict, dest_roles: dict) -> dict:
    """Build the create `data` for POST /service-users.

    A service user's API *token* can never be migrated — S1 reveals a token
    exactly once, at creation, so the backup only ever holds its metadata
    (`apiToken.expiresAt`, never the secret). The user itself is creatable,
    which is what this payload does; the operator issues a fresh token on the
    destination afterwards.

    Every ID in the source payload is meaningless on the destination, so the
    scope assignments are rebuilt from NAMES: each `scopeRoles` entry's site
    name resolves against `dest_sites` and its role name against
    `dest_roles`. Entries that resolve to nothing are dropped rather than
    sent with a stale ID (S1 answers those with an opaque 400); if that
    leaves no scope at all the user is bound to the destination account so
    the operator gets a re-scopable object instead of nothing.
    """
    src = src or {}
    data: dict = {"name": (src.get("name") or "").strip()}
    desc = src.get("description")
    if desc is not None:
        data["description"] = desc

    scope_roles = []
    for entry in (src.get("scopeRoles") or []):
        if not isinstance(entry, dict):
            continue
        role_id = dest_roles.get(
            (entry.get("roleName") or "").strip().lower())
        scope_id = dest_sites.get((entry.get("name") or "").strip().lower())
        if not scope_id and (entry.get("accountName") or "").strip().lower() \
                == (entry.get("name") or "").strip().lower():
            scope_id = dest_account_id
        if not scope_id or not role_id:
            continue
        scope_roles.append({"id": str(scope_id), "roleId": str(role_id)})

    if scope_roles:
        data["scope"] = src.get("scope") or "site"
        data["scopeRoles"] = scope_roles
    elif dest_account_id:
        data["scope"] = "account"
        data["scopeRoles"] = [{"id": str(dest_account_id)}]

    expires = (src.get("apiToken") or {}).get("expiresAt") \
        or src.get("expiresAt")
    if expires:
        data["expiresAt"] = expires
    else:
        data["unlimitedExpiry"] = True
    return data


def _unresolved_service_user_scopes(src: dict, dest_sites: dict,
                                    dest_roles: dict) -> list:
    """Names of the source scope assignments that don't exist on the
    destination, so the operator can be told exactly what to re-grant."""
    missing = []
    for entry in (src.get("scopeRoles") or []):
        if not isinstance(entry, dict):
            continue
        scope_name = (entry.get("name") or "").strip()
        role_name = (entry.get("roleName") or "").strip()
        if dest_sites.get(scope_name.lower()) \
                and dest_roles.get(role_name.lower()):
            continue
        missing.append(f"{scope_name or '?'}/{role_name or '?'}")
    return missing


def _drop_forensics_triggering(policy: dict) -> dict:
    """Return a copy of a policy without its `forensicsAutoTriggering` block.

    That block enables the agent to auto-run a RemoteOps forensic-collection
    script on detection, and it references the script *profiles* by ID
    (`windowsProfileId` / `macosProfileId` / `linuxProfileId`). Those
    profiles live on the SOURCE console and don't exist on the destination,
    so pushing the source policy verbatim is rejected with "Bad
    auto-triggering policy information provided (code 4000010)". Dropping the
    block lets the destination keep its own default (auto-triggering
    disabled); the operator can re-point it once the profiles are recreated.
    """
    return {k: v for k, v in policy.items() if k != "forensicsAutoTriggering"}


def _scope_inherits_config(node: dict, cfg) -> bool:
    """True when the SOURCE scope inherited this config (Firewall / Device
    Control / Network Quarantine) from its parent.

    Re-pushing an inherited config onto a destination scope that also
    inherits is unnecessary AND rejected by S1 with:
      "Cannot change firewall settings while inheriting settings from
       parent (code 4000010)".

    The two module families answer the question with different fields, and
    getting that wrong cost Beijer Ref 141 of those errors in one run
    (2026-09-02 — 103 groups + 38 sites):

      * Firewall (and Network Quarantine, which lives under the same API)
        report `inheritSettings`. Their `inherits` field is true on EVERY
        scope, including the ones holding a genuine override, so it says
        nothing about settings and must not be used here.
      * Device Control has no `inheritSettings`; it reports `inherits`
        together with an `inheritedFrom` naming the parent level.

    The node's own `group.inherits` is NOT a signal: it is the group's
    POLICY inheritance. Reading it as config inheritance silently dropped
    the firewall overrides of 4 Beijer groups that had `group.inherits`
    true and `inheritSettings` false.
    """
    if not isinstance(cfg, dict):
        return False
    if "inheritSettings" in cfg:
        return cfg.get("inheritSettings") is True
    if cfg.get("inheritedFrom"):
        return True
    return cfg.get("inherits") is True


# POST /report-tasks validates fields as non-null that GET /report-tasks
# hands back as null. Every one of Beijer Ref's 159 scheduled reports was
# rejected on 2026-09-02 with some combination of
#   "data: day: Field may not be null., recipients: Field may not be null.,
#    isTrend: Field may not be null."
# Only fields whose default cannot change WHAT the report says are filled
# in here. `fromDate` / `toDate` define the report's data window, so they
# are deliberately left alone: inventing a window would produce a report
# that looks migrated and covers the wrong period.
_SCHED_REPORT_DEFAULTS = {
    "recipients": [],   # the source task had no e-mail targets either
    "isTrend": False,   # trend comparison off
    "day": 1,           # only reached when the source carries no day at
                        # all, i.e. the schedule doesn't use one
}


def _sched_report_payload(rep: dict):
    """Create-payload for one scheduled report, plus the names of the
    fields that had to be defaulted so the run can say so out loud."""
    data = _clean_for_restore(rep)
    filled = []
    for key, default in _SCHED_REPORT_DEFAULTS.items():
        if data.get(key) is None:
            data[key] = default
            filled.append(key)
    return data, filled


def _clean_sso_for_restore(obj: dict) -> dict:
    """Clean SSO settings for restore.

    On top of the normal source-field stripping, this drops any key whose
    value is `null`. The /settings/sso endpoint validates nullable fields
    strictly: a disabled feature comes back from the source as
    `autoProvisioning: null`, but PUTting that null back is rejected with
    "data: autoProvisioning: Field may not be null. (code 4000010)".
    Omitting the key entirely lets the destination keep its own default.
    """
    return {k: v for k, v in _clean_for_restore(obj).items() if v is not None}


# SSO fields that are bound to the SOURCE tenant's console URL / SP identity.
# These are generated per-tenant by SentinelOne, so copying a source value to
# a different destination tenant makes /settings/sso return a 5xx. They are
# stripped on a retry so the destination keeps its own SP-side values while
# the portable IdP-side values (certificate, login URL, issuer) still apply.
_SSO_SP_BOUND = {
    "spEntityId", "spAcsUrl", "acsUrl", "samlAcsUrl",
    "spMetadataUrl", "metadataUrl", "spInitiatedLoginUrl",
    "samlSpInitiatedUrl", "redirectUrl", "consoleUrl",
    "audience", "audienceUri", "spIssuer", "replyUrl",
}


# ── Error explanation knowledge base ───────────────────────────────────
# Each entry maps a regex (matched against the lowercased error text) to a
# structured explanation the GUI can show the operator.
# Order matters — the first match wins, so put the more specific patterns
# above the generic ones.
_ERROR_RULES = [
    {
        "match": _re.compile(r"hash .* already exists|already exists.*hash"),
        "what": "Duplicate hash on destination",
        "why":  "This SHA1/SHA256 hash is already in the destination's "
                "blocklist or hash-exclusion list — most likely from a "
                "previous restore or because both consoles share the same "
                "Threat Intel feed.",
        "fix":  "Safe to ignore — the entry exists. No action needed.",
        "severity": "info",
    },
    {
        "match": _re.compile(r"filter with the given name already exists"),
        "what": "Saved DV filter already exists",
        "why":  "A Deep Visibility / SDL saved filter with this name "
                "already exists on the destination at the same scope.",
        "fix":  "Safe to ignore, or rename the destination filter and "
                "re-run the restore if you want both versions.",
        "severity": "info",
    },
    {
        "match": _re.compile(r"rule with same name|rule with the same name"),
        "what": "Duplicate rule name on destination",
        "why":  "A firewall, device-control or STAR rule with the same name "
                "already exists in this scope. S1 enforces unique names per "
                "scope.",
        "fix":  "Safe to ignore unless the destination rule's contents "
                "differ. To force replace, delete the destination rule "
                "first and re-run.",
        "severity": "info",
    },
    {
        "match": _re.compile(
            r"cannot update other settings without marking "
            r"scope as decoupled|marking scope.*decoupled|"
            r"cannot change (firewall|device control|network "
            r"quarantine) settings while inheriting|"
            r"inheriting settings from parent"),
        "what": "Scope inherits from parent",
        "why":  "The destination group/site inherits this configuration "
                "(Device Control / Firewall / NQ config) from its parent. "
                "S1 blocks per-scope writes until you explicitly 'decouple' "
                "the scope.",
        "fix":  "If the source ALSO inherited at this level, ignore — the "
                "inherited config is already correct.\n"
                "If the source had a custom override here, open the "
                "destination console → this scope → the relevant section "
                "(Firewall Control / Device Control / Network "
                "Quarantine) → click 'Override' / 'Decouple from "
                "parent', then re-run the restore. The migrator now "
                "always creates new groups with inherits=true, so this "
                "step is required when the source overrode at group "
                "level.",
        "severity": "info",
    },
    {
        "match": _re.compile(r"invalid locations? for this scope"),
        "what": "Firewall rule references locations that don't exist on the destination",
        "why":  "The source rule was bound to specific Locations (location-"
                "aware firewall rules). The destination console has "
                "different location IDs for the same logical networks — "
                "S1 location IDs never match across consoles.",
        "fix":  "The migrator now auto-retries by stripping the location "
                "binding so the rule lands as location-agnostic. "
                "After the restore finishes, open the destination "
                "console → Firewall Control → the affected rule → "
                "re-attach the matching Location(s). "
                "(If you see this error AFTER updating to v1.3.1+, the "
                "rule is still being rejected for some other reason — "
                "send the full error to support.)",
        "severity": "warning",
    },
    {
        "match": _re.compile(r"dict_values\(\[.?emails.?\]\).*unknown field|"
                             r"data:\s*emails:\s*unknown field"),
        "what": "Notification recipients payload shape rejected",
        "why":  "Older builds wrapped the recipients list as "
                "`data: {emails: [...]}` but the destination tenant's "
                "API only accepts the list directly. v1.3.1+ uses the "
                "correct shape and falls back automatically.",
        "fix":  "Update to S1 Command Center v1.3.1+ — the new build "
                "sends the right payload and falls back to per-recipient "
                "POSTs if the tenant rejects the bulk PUT. No data is "
                "lost: the recipients list is rebuilt from the backup.",
        "severity": "warning",
    },
    {
        "match": _re.compile(
            r"post /exclusions.*→\s*400|"
            r"data:\s*value:|"
            r"data:\s*pathexclusiontype|"
            r"invalid (path|hash|value)|"
            r"non-printable characters|"
            r"path must (start|end)"),
        "what": "Path / value exclusion rejected by destination validation",
        "why":  "S1 validates each exclusion's path against strict rules: "
                "Windows paths must start with a drive letter or a "
                "supported environment variable (%SystemRoot%, "
                "%ProgramFiles%, %ProgramData%, %SystemDrive%, "
                "%AllUsersProfile%, etc.), folder exclusions must end with "
                "'\\', and file exclusions must include an extension. The "
                "destination version may have stricter validation than the "
                "source.",
        "fix":  "1) Open the full error text (Copy button) — the S1 reason "
                "now appears after 'POST /exclusions → 400'.\n"
                "2) For unsupported env vars, replace with absolute paths "
                "or a vendor-supported variable on the destination.\n"
                "3) If many items fail with the same reason, edit the "
                "source exclusion list and re-export, then re-run the "
                "restore (existing items will be skipped).",
        "severity": "error",
    },
    {
        "match": _re.compile(
            r"exclusionname.*255|name.*exceeds.*max|"
            r"name.*too long|ensure this value has at most 255",
            _re.IGNORECASE),
        "what": "Exclusion name exceeds 255-character API limit",
        "why":  "The SentinelOne UI allows exclusion names longer than "
                "255 characters, but the API rejects them on create. "
                "S1 Command Center now auto-truncates names to 255 chars.",
        "fix":  "Update to the latest S1 Command Center — names are now "
                "automatically truncated to 255 characters on restore. "
                "Re-run the restore.",
        "severity": "warning",
    },
    {
        "match": _re.compile(
            r"post /unified-exclusions.*→\s*400|"
            r"unified.exclusion.*invalid|"
            r"modetype.*required|engines.*required|"
            r"scopelevel.*required",
            _re.IGNORECASE),
        "what": "Unified exclusion rejected by destination validation",
        "why":  "The unified exclusion POST requires fields like "
                "`modeType`, `type`, `engines`, `scopeLevel`, "
                "`scopeLevelId`, `value`, and `recommendation`. The "
                "source exclusion may be missing required fields or "
                "contain values the destination doesn't support.",
        "fix":  "1) Open the full error text (Copy button) to see the "
                "exact S1 rejection reason.\n"
                "2) If the destination doesn't support unified "
                "exclusions, use legacy 'exclusions' instead.\n"
                "3) Tag-based exclusions require the tags to exist on "
                "the destination first — ensure tags are restored "
                "before exclusions.",
        "severity": "error",
    },
    {
        "match": _re.compile(
            r"(templateruleid|treatasthre).*may not be null|star.*field may not be null",
            _re.IGNORECASE),
        "what": "STAR rule sent a null field the destination rejects",
        "why":  "The source STAR custom-detection rule carried "
                "`templateRuleId` or `treatAsThreat` as null (the rule "
                "wasn't based on a template / didn't have a treat-as-"
                "threat action). Older builds POST that null straight "
                "back, and the destination's API refuses it (code "
                "4000010).",
        "fix":  "Update to S1 Command Center v1.4.2+ — the restore now "
                "strips null-valued fields from STAR payloads so the "
                "destination uses its own defaults. Re-run the restore.",
        "severity": "warning",
    },
    {
        "match": _re.compile(
            r'scope.*"global".*not a valid choice|'
            r'overrides.*tenant.*unknown field',
            _re.IGNORECASE),
        "what": "Config override rejected — global scope not supported",
        "why":  "The source console had tenant-wide (global) config "
                "overrides, but the destination console is a single-"
                "account tenant that doesn't accept `scope=\"global\"` "
                "or `filter.tenant`. The override needs to be re-scoped "
                "to account level.",
        "fix":  "Update to S1 Command Center v1.4.2+ — the restore now "
                "auto-retries global overrides at account scope using the "
                "destination account ID. Re-run the restore.",
        "severity": "warning",
    },
    {
        "match": _re.compile(
            r"password is missing|smtp.*password",
            _re.IGNORECASE),
        "what": "SMTP password cannot be migrated",
        "why":  "The S1 API never returns SMTP passwords in GET "
                "responses (they are write-only secrets). The migrator "
                "therefore cannot capture or replay the password, so the "
                "destination rejects the PUT with 'Password is missing'.",
        "fix":  "After the restore finishes, open the destination "
                "console → Settings → SMTP → re-enter the SMTP password "
                "manually. All other SMTP fields (host, port, sender) "
                "were migrated successfully.",
        "severity": "info",
    },
    {
        "match": _re.compile(r"set-sso.*field may not be null|"
                             r"sso.*may not be null.*4000010|"
                             r"autoprovisioning.*null"),
        "what": "SSO setting sent a null field the destination rejects",
        "why":  "The source tenant returned an SSO sub-setting (e.g. "
                "`autoProvisioning`) as null because that feature was "
                "disabled there. Older builds PUT that null straight back, "
                "and the destination's /settings/sso validation refuses "
                "null values (code 4000010).",
        "fix":  "Update to S1 Command Center v1.3.9+ — the restore now "
                "drops null-valued SSO fields so the destination keeps its "
                "own default. No data is lost: a null field means the "
                "feature was off on the source. Re-run the restore.",
        "severity": "warning",
    },
    {
        "match": _re.compile(r"(fromdate|todate).*field may not be null",
                             _re.IGNORECASE),
        "what": "Scheduled report has no data window",
        "why":  "POST /report-tasks refuses a null `fromDate` / `toDate`, "
                "but the source console returned the report task without "
                "them. Those two fields decide WHICH period the report "
                "covers, so the migrator will not invent a value — a "
                "report that silently covers the wrong dates is worse "
                "than one that is visibly missing.",
        "fix":  "Re-create these few reports by hand on the destination "
                "(Reports → Scheduled → Add), picking the same date range "
                "as the source. Every other scheduled report migrates "
                "normally.",
        "severity": "warning",
    },
    {
        "match": _re.compile(r"\[ep-tags\].*(5000010|internal server error|"
                             r"server could not process|→ 5\d\d)|"
                             r"post /tag-manager.*→ 5\d\d",
                             _re.IGNORECASE),
        "what": "The console errored creating unified endpoint tags",
        "why":  "POST /tag-manager answered 500 for every key/value "
                "endpoint tag in the run (Beijer Ref, 2026-09-02 — 150 of "
                "150, at account, site and group scope alike). The route "
                "and the tag object are the ones the console itself "
                "reports through GET /agents/tags, and a 500 is the "
                "console failing on the request rather than rejecting it, "
                "so only the console can say which part it choked on.",
        "fix":  "Operations → Inventory → Tags → 'Diagnose endpoint tags' "
                "writes one throwaway tag per candidate request shape and "
                "reads each one back, so it names the shape THIS console "
                "actually stores. Run it against the destination and send "
                "the summary with this error.\n"
                "Until then the key/value tags have to be re-created by "
                "hand (Endpoints → Tag Manager). Named firewall / "
                "network-quarantine / device-inventory tags are a "
                "different API and migrate normally.",
        "severity": "error",
    },
    {
        "match": _re.compile(r"\[overrides\].*(5000010|internal server error|"
                             r"server could not process|→ 5\d\d)",
                             _re.IGNORECASE),
        "what": "The console errored creating a config override",
        "why":  "POST /config-override answered 500. Older builds sent the "
                "override still carrying the SOURCE console's scope "
                "objects, and the destination 500s trying to resolve a "
                "site/group id that does not exist there. The current "
                "build binds the override to the resolved DESTINATION "
                "site/group instead, so a 500 now means the destination "
                "failed on the payload, not that it was refused.",
        "fix":  "1) Update to the current build and re-run: the override "
                "create is idempotent-safe, an override that already "
                "exists is reported as such.\n"
                "2) If the same override fails again, re-create it by "
                "hand on the destination (Policy → Config Overrides) — "
                "the Gap Report names every one that failed.\n"
                "3) Send the failing override's name and this error to "
                "SentinelOne Support; a 5xx needs a server-side log.",
        "severity": "error",
    },
    {
        "match": _re.compile(r"put /settings/sso.*→ 5\d\d|"
                             r"sso.*server could not process"),
        "what": "SSO configuration rejected by destination",
        "why":  "The destination tenant returned an HTTP 5xx when applying "
                "the SAML/SSO settings. Common causes: the destination has "
                "no SSO provisioned yet, the SAML certificate is bound to "
                "the source tenant's URL, or your token lacks the SSO "
                "edit permission.",
        "fix":  "The restore already retries SSO once with the source-"
                "tenant-bound SP fields stripped; this error means even "
                "that was rejected.\n"
                "1) Confirm SSO is enabled for the destination tenant.\n"
                "2) Re-issue the SAML cert/metadata using the destination "
                "URL.\n"
                "3) If you don't need to migrate SSO right now, uncheck "
                "the 'settings_sso' element and re-run.\n"
                "4) If it still fails, copy this error and send it to "
                "SentinelOne Support — server-side log lookup is needed.",
        "severity": "warning",
    },
    {
        "match": _re.compile(r"expiration date must be within the next "
                             r"six months"),
        "what": "STAR rule expiration date out of range",
        "why":  "SentinelOne requires a temporary STAR custom-detection "
                "rule's expiration to fall within the next six months. The "
                "source rule carried a date that is already in the past or "
                "more than six months out, which the destination rejects "
                "(code 4000010).",
        "fix":  "Update to the current build — the restore now clamps any "
                "out-of-range STAR expiration to ~5 months ahead before "
                "creating the rule, then re-run. Adjust the date afterwards "
                "in the console if you need a specific expiry.",
        "severity": "warning",
    },
    {
        "match": _re.compile(r"\[overrides\].*filter:\s*"
                             r"(accountids|siteids|groupids):\s*"
                             r"unknown field"),
        "what": "Config override create rejected the scope filter",
        "why":  "POST /config-override takes no scope filter at all — the "
                "`filter` on that endpoint selects AGENTS, so accountIds, "
                "siteIds and groupIds are each rejected as 'Unknown field' "
                "(code 4000010). The target scope belongs inside the "
                "override body: `scope` plus a nested reference to the "
                "destination site/group.",
        "fix":  "Update to the current build — the restore now sends the "
                "override with no filter and binds it to the destination "
                "site/group inside the body, then re-run. If it still "
                "fails, recreate the override by hand: this endpoint needs "
                "Policy Override.create and a Global/Support user.",
        "severity": "warning",
    },
    {
        "match": _re.compile(r"name rename|default-site set/rename|"
                             r"site.*rename"),
        "what": "Default site could not be renamed",
        "why":  "You chose to map the source site onto an existing "
                "destination site (e.g. the auto-created 'Default site') "
                "and have it renamed to the source site name, but the "
                "rename PUT /sites/{id} was rejected. Common causes: the "
                "destination already has another site with that exact name, "
                "the token lacks 'Site Settings.edit', or the site is in a "
                "non-editable state (expiring/deleted).",
        "fix":  "1) Check the destination account for an existing site that "
                "already uses the source name — rename or remove it, then "
                "re-run.\n"
                "2) Confirm your destination token has the Site Settings "
                "edit permission.\n"
                "3) The settings were still restored onto the mapped site; "
                "only the rename failed, so you can also just rename the "
                "site manually in the console.",
        "severity": "warning",
    },
    {
        "match": _re.compile(r"at least one identifier must be defined"),
        "what": "Location has no identifiers",
        "why":  "S1 requires every Location to declare at least one "
                "identifier (IP, MAC, DNS suffix, gateway, AD site, or "
                "registry key). The migrator captured a location with an "
                "empty identifier set — usually the per-site 'Fallback' "
                "location, which S1 auto-creates at site creation.",
        "fix":  "Update to S1 Command Center v1.2.0+ — the restore now "
                "skips empty/auto-created locations automatically.\n"
                "If a non-Fallback location triggers this, the source "
                "location was misconfigured; re-create it manually with at "
                "least one identifier.",
        "severity": "warning",
    },
    {
        "match": _re.compile(r"filter:.*groupids.*unknown field|"
                             r"unknown field.*groupids"),
        "what": "Element doesn't exist at group scope",
        "why":  "S1 stores this element type (e.g. Locations) only at "
                "Account or Site scope. The migrator tried to write it at "
                "Group scope and the API rejected the `groupIds` filter.",
        "fix":  "Update to S1 Command Center v1.2.0+ — group-scoped writes "
                "for these elements are now skipped automatically. No data "
                "is lost: the parent site already holds the configuration.",
        "severity": "info",
    },
    {
        "match": _re.compile(r"scope.*missing data for required field|"
                             r"missing data for required field.*scope"),
        "what": "Destination scope filter missing",
        "why":  "The destination console wants the override/rule to be "
                "anchored to a scope (account/site/group), but the "
                "migrator didn't include one. This usually means the "
                "S1 Command Center version is out of date.",
        "fix":  "Update to the latest S1 Command Center build (v1.2.0+).\n"
                "If the error persists, copy it and send to the developer.",
        "severity": "error",
    },
    {
        "match": _re.compile(r"insufficient permissions|forbidden|→ 403"),
        "what": "API token lacks the required permission",
        "why":  "Your destination API token doesn't have the role/permission "
                "needed for this action (e.g. 'Policy Override.create', "
                "'Threat Intel.update', 'SSO.edit').",
        "fix":  "1) Open the destination console → Settings → Users → your "
                "service user → Role.\n"
                "2) Grant the missing permission listed in the error.\n"
                "3) Re-issue the API token if you changed the role, then "
                "re-run the restore.",
        "severity": "error",
    },
    {
        "match": _re.compile(r"→ 401|unauthorized"),
        "what": "API token invalid or expired",
        "why":  "The destination token was rejected. It may have expired, "
                "been revoked, or come from a different tenant.",
        "fix":  "Open the destination console → Settings → Users → API "
                "Tokens → generate a fresh token, paste it into the "
                "DESTINATION card, click 'Save & Connect', then re-run.",
        "severity": "error",
    },
    {
        "match": _re.compile(r"→ 404|not found"),
        "what": "Target endpoint or resource not found",
        "why":  "The destination console returned 404. Either the endpoint "
                "isn't enabled on this tenant (e.g. XDR / Marketplace / "
                "Singularity Mobile), or the parent scope (site/group) "
                "wasn't created before this element tried to write to it.",
        "fix":  "1) Confirm the matching product module is licensed on the "
                "destination.\n"
                "2) If it's a per-scope element, re-run after the parent "
                "site/group is fully created.\n"
                "3) Uncheck this element and continue if the feature isn't "
                "in use on the destination.",
        "severity": "warning",
    },
    {
        "match": _re.compile(r"→ 429|rate limit|too many requests"),
        "what": "Destination console rate-limited the migration",
        "why":  "The destination API throttled the request bursts. The "
                "migrator retries with backoff, but if the limit is hit "
                "repeatedly, large bulk creates can still fail.",
        "fix":  "Wait a few minutes and re-run — the migrator skips items "
                "that already exist, so a retry is cheap.\n"
                "For very large tenants, run the migration during "
                "off-peak hours.",
        "severity": "warning",
    },
    {
        "match": _re.compile(r"→ 5\d\d|server could not process|"
                             r"internal server error"),
        "what": "Destination console returned a server error (5xx)",
        "why":  "The S1 console itself errored while processing the request. "
                "This is almost always a server-side issue, not a problem "
                "with the migration tool.",
        "fix":  "1) Re-run — many 5xx errors are transient.\n"
                "2) If it persists for the same element, copy this error "
                "(use the Copy button) and send it to SentinelOne Support; "
                "they'll need the timestamp and full URL.\n"
                "3) Meanwhile, uncheck the failing element to let the rest "
                "of the migration complete.",
        "severity": "error",
    },
    {
        "match": _re.compile(r"connection.*refused|connection.*reset|"
                             r"name resolution|nodename nor servname|"
                             r"timed out|read timeout"),
        "what": "Network issue reaching the destination console",
        "why":  "Your machine couldn't talk to the destination URL — DNS "
                "failure, firewall block, VPN drop, or the console URL is "
                "typed wrong.",
        "fix":  "1) Verify the DESTINATION URL in the Connections page.\n"
                "2) Click 'Test' on the DESTINATION card — it should "
                "say 'OK — <your name>'.\n"
                "3) Check VPN/proxy, then re-run the restore.",
        "severity": "error",
    },
    {
        "match": _re.compile(r"ssl|certificate verify failed"),
        "what": "TLS certificate could not be verified",
        "why":  "The destination console's HTTPS certificate didn't pass "
                "verification. Usually means a corporate MITM proxy is "
                "rewriting TLS, or the console is using a self-signed cert.",
        "fix":  "On the DESTINATION connection card, tick the "
                "'Ignore SSL errors' checkbox, click 'Save & Connect', "
                "then re-run the restore.\n"
                "(Only do this if you trust the network between you and "
                "the console.)",
        "severity": "warning",
    },
]


def explain_error(label: str, detail: str, status_code: int = 0) -> dict:
    """Return a structured explanation for a restore error.

    Looks up the first matching rule from `_ERROR_RULES` and decorates it
    with the calling element label and a copy-friendly raw error blob.
    """
    raw = f"[{label}] HTTP {status_code} {detail}".strip()
    text = raw.lower()
    for rule in _ERROR_RULES:
        if rule["match"].search(text):
            return {
                "label":    label,
                "what":     rule["what"],
                "why":      rule["why"],
                "fix":      rule["fix"],
                "severity": rule["severity"],
                "raw":      raw,
            }
    # Fallback: unknown error pattern
    return {
        "label":    label,
        "what":     f"Unrecognised error from '{label}'",
        "why":      "The migration tool doesn't have a specific explanation "
                    "for this error code/message.",
        "fix":      "Copy the raw error using the Copy button below and "
                    "send it to SentinelOne Support (or the migrator "
                    "developer) — include the destination console URL, "
                    "the element name, and the time it happened.",
        "severity": "error",
        "raw":      raw,
    }


# Characters S1's exclusion validator treats as "non-printable" and
# rejects with `Invalid value <x> contains non-printable characters`.
# Source consoles sometimes accumulate these (LTR/RTL marks, zero-width
# joiners, BOMs, etc.) when paths get copy-pasted from rich-text. We
# scrub them on restore so the destination's stricter validator accepts.
_NON_PRINTABLE_RE = _re.compile(
    "[\u0000-\u0008\u000B-\u001F\u007F"   # C0/DEL control chars
    "\u00AD"                              # soft hyphen
    "\u200B-\u200F"                       # zero-width + LTR/RTL marks
    "\u202A-\u202E"                       # bidi embeddings/overrides
    "\u2060-\u206F"                       # word-joiner / invisible ops
    "\uFEFF"                              # BOM / zero-width no-break
    "]")


def _strip_non_printable(s):
    """Return `s` with invisible Unicode control marks removed. The
    backup format keeps strings as-is, but S1's exclusion validator
    rejects any value containing LTR/RTL/BOM/zero-width characters."""
    if not isinstance(s, str):
        return s
    return _NON_PRINTABLE_RE.sub("", s)


def _norm_name(value):
    """Normalise a scope name for comparison: strip invisible marks, apply
    NFKC, casefold and collapse whitespace so filters match regardless of
    case, Unicode form, or stray zero-width characters."""
    value = _strip_non_printable(str(value or ""))
    value = unicodedata.normalize("NFKC", value)
    return " ".join(value.casefold().split())


def _select_by_name(items, filt, key=None):
    """Filter `items` by a scope-name filter, preferring EXACT matches.

    A blank filter returns everything. If one or more item names equal the
    filter exactly (after normalisation) only those exact matches are
    returned — so a specific name like "Servers" no longer also selects
    supersets such as "HighQ_Servers" / "TR-Servers". When nothing matches
    exactly, fall back to substring matching for convenience (e.g. "Serv")."""
    nfilt = _norm_name(filt)
    if not nfilt:
        return list(items)
    if key is None:
        def key(it):
            return it
    exact = [it for it in items if _norm_name(key(it)) == nfilt]
    if exact:
        return exact
    return [it for it in items if nfilt in _norm_name(key(it))]


def _split_scope_names(value):
    """Split a scope-name filter into the names it lists.

    The restore's Site field takes several names separated by commas (the
    site chooser writes them that way). A name that itself holds a comma
    can be double-quoted: '"Paris, France", Rome'. A list passes straight
    through. Blank entries and repeats (after normalisation) drop out."""
    if isinstance(value, (list, tuple)):
        raw = [str(v) for v in value]
    else:
        text = str(value or "").replace("\r", ",").replace("\n", ",")
        try:
            raw = next(csv.reader([text], skipinitialspace=True), [])
        except csv.Error:
            raw = text.split(",")
    out, seen = [], set()
    for name in raw:
        name = name.strip()
        key = _norm_name(name)
        if key and key not in seen:
            seen.add(key)
            out.append(name)
    return out


def _join_scope_names(names):
    """Inverse of _split_scope_names: comma-separated, quoting any name that
    holds a comma or a double quote so it survives the round trip."""
    parts = []
    for name in names:
        name = str(name)
        if "," in name or '"' in name:
            name = '"' + name.replace('"', '""') + '"'
        parts.append(name)
    return ", ".join(parts)


def _match_scope_names(labels, filt, multi=True):
    """Pick from `labels` by a scope filter -> (indices picked, the filter's
    names that picked nothing).

    Each name prefers EXACT matches and falls back to substring, exactly as
    _select_by_name does. With `multi` the filter may list several names (a
    list, or comma-separated text); text that EXACTLY names a label is still
    taken whole, so a site called "Paris, France" needs no quotes. A blank
    filter picks everything."""
    labels = list(labels)
    every = list(range(len(labels)))
    if isinstance(filt, str):
        whole = _norm_name(filt)
        if not whole:
            return every, []
        exact = [i for i, lb in enumerate(labels) if _norm_name(lb) == whole]
        if exact:
            return exact, []
        names = _split_scope_names(filt) if multi else [filt]
    else:
        names = _split_scope_names(filt)
    if not names:
        return every, []
    pairs = list(enumerate(labels))
    keep, missing = set(), []
    for name in names:
        hit = [i for i, _lb in _select_by_name(pairs, name,
                                               key=lambda p: p[1])]
        keep.update(hit)
        if not hit:
            missing.append(name)
    return sorted(keep), missing


def _select_by_names(items, filt, key=None):
    """Several-names version of _select_by_name (see _match_scope_names);
    the picked items come back in their original order."""
    items = list(items)
    if key is None:
        def key(it):
            return it
    picked, _missing = _match_scope_names([key(it) for it in items], filt)
    return [items[i] for i in picked]


def _name_filter(labels, filt):
    if not _split_scope_names(filt):
        return (lambda _name: True), []
    labels = _unique_names(labels)
    picked, missing = _match_scope_names(labels, filt)
    keep = {_norm_name(labels[i]) for i in picked}
    return (lambda name: _norm_name(name) in keep), missing


def _node_scope_names(node):
    """(account, site, group) names a backup node sits under, read the way
    the restore resolves it: ancestors come from the PATH (Mangle Rename
    keeps it current and _resolve_dest_id anchors a group to path part 1),
    and the node names itself from its own object."""
    ntype = node.get("type")
    parts = (node.get("path") or "").strip("/").split("/")
    acct = parts[0] if ntype in ("account", "site", "group") else ""
    site = group = ""
    if ntype == "site":
        site = ((node.get("site") or {}).get("name")
                or (parts[1] if len(parts) > 1 else ""))
    elif ntype == "group":
        site = parts[1] if len(parts) > 1 else ""
        group = (node.get("group") or {}).get("name") or parts[-1]
    return acct, site, group


def _unique_names(labels):
    """Distinct non-blank names (after normalisation), first spelling wins."""
    seen, out = set(), []
    for lb in labels:
        key = _norm_name(lb)
        if key and key not in seen:
            seen.add(key)
            out.append(lb)
    return out


def _restore_scope(backup, levels=None, filters=None):
    """Decide which backup nodes a restore may touch.

    The Account / Site / Group fields apply HIERARCHICALLY: a site is in
    scope only when its account is, and a group only when its account AND
    its site are. Matching the Site field against site nodes alone left
    every OTHER site's groups in scope (FAO, 2026-10: asking for FAO-TEST
    still restored FAO-DEFAULT's groups). Nodes outside the scope are never
    resolved, written or even listed.

    The Site field may name several sites (comma-separated, or ticked in the
    chooser). Returns a dict:
      indices    - backup indices to restore, in backup order
      rank_nodes - every group node of an in-scope site: ranking needs the
                   site's whole source order, not just the groups the Group
                   field picked. Empty when Groups is unticked.
      accounts / sites / groups - what each NON-blank field picked
      unmatched  - {"account"|"site"|"group": [names that matched nothing]}
    """
    if levels is None:
        levels = {"global": True, "accounts": True, "sites": True,
                  "groups": True}
    filters = filters or {}
    named = [_node_scope_names(n) for n in backup]
    active = {k: bool(_split_scope_names(filters.get(k) or ""))
              for k in ("account", "site", "group")}

    def _pick(labels, field, multi=True):
        labels = _unique_names(labels)
        hit, missing = _match_scope_names(labels, filters.get(field) or "",
                                          multi=multi)
        return ({_norm_name(labels[i]) for i in hit},
                [labels[i] for i in hit], missing if active[field] else [])

    accts, acct_names, acct_miss = _pick((a for a, _s, _g in named),
                                         "account")

    def acct_ok(a):
        return not active["account"] or _norm_name(a) in accts

    sites, site_names, site_miss = _pick(
        (s for a, s, _g in named if acct_ok(a)), "site", multi=True)

    def site_ok(a, s):
        return acct_ok(a) and (not active["site"] or _norm_name(s) in sites)

    groups, group_names, group_miss = _pick(
        (g for a, s, g in named if site_ok(a, s)), "group")

    def group_ok(a, s, g):
        return site_ok(a, s) and (not active["group"]
                                  or _norm_name(g) in groups)

    if active["group"]:
        held = {(_norm_name(a), _norm_name(s)) for a, s, g in named
                if g and group_ok(a, s, g)}
    elif active["site"]:
        held = {(_norm_name(a), _norm_name(s)) for a, s, _g in named
                if s and site_ok(a, s)}
    else:
        held = None
    held_accts = None if held is None else {a for a, _s in held}
    held_sites = held if active["group"] else None

    def acct_kept(a):
        return acct_ok(a) and (held_accts is None
                               or _norm_name(a) in held_accts)

    def site_kept(a, s):
        return site_ok(a, s) and (
            held_sites is None
            or (_norm_name(a), _norm_name(s)) in held_sites)

    indices, rank_nodes = [], []
    parent_accts, parent_sites = [], []
    for i, (node, (a, s, g)) in enumerate(zip(backup, named)):
        ntype = node.get("type")
        if ntype == "global":
            keep = levels.get("global")
        elif ntype == "account":
            keep = levels.get("accounts") and acct_kept(a)
            if keep and held_accts is not None and not active["account"]:
                parent_accts.append(a)
        elif ntype == "site":
            keep = levels.get("sites") and site_kept(a, s)
            if keep and held_sites is not None and not active["site"]:
                parent_sites.append(s)
        elif ntype == "group":
            in_site = levels.get("groups") and site_kept(a, s)
            if in_site:
                rank_nodes.append(node)
            keep = in_site and group_ok(a, s, g)
        else:
            keep = not any(active.values())
        if keep:
            indices.append(i)
    return {
        "indices": indices,
        "rank_nodes": rank_nodes,
        "accounts": acct_names if active["account"] else [],
        "sites": site_names if active["site"] else [],
        "groups": group_names if active["group"] else [],
        "parent_accounts": _unique_names(parent_accts),
        "parent_sites": _unique_names(parent_sites),
        "unmatched": {"account": acct_miss, "site": site_miss,
                      "group": group_miss},
    }


def _backup_sites(backup, account_filter=""):
    """Sites in a backup, for the restore's site chooser:
    [{"name", "accounts", "groups"}] in backup order.

    A site is found through its own node AND through its groups' paths, so a
    backup taken without the Sites level still lists it. Narrowed to the
    account(s) the Account field picks; all accounts when that field is
    blank or matches nothing."""
    rows = [(n.get("type"),) + _node_scope_names(n) for n in backup]
    accts = _unique_names(a for _t, a, _s, _g in rows)
    hit, _miss = _match_scope_names(accts, account_filter or "")
    keep = ({_norm_name(accts[i]) for i in hit}
            or {_norm_name(a) for a in accts})
    sites = {}
    for ntype, a, s, _g in rows:
        if not s or _norm_name(a) not in keep:
            continue
        entry = sites.setdefault(_norm_name(s), {"name": s, "accounts": [],
                                                 "groups": 0})
        if a not in entry["accounts"]:
            entry["accounts"].append(a)
        if ntype == "group":
            entry["groups"] += 1
    return list(sites.values())


def _backup_accounts(backup):
    accounts = {}
    for node in backup:
        acct, site, _group = _node_scope_names(node)
        if not acct:
            continue
        entry = accounts.setdefault(_norm_name(acct), {
            "name": acct, "sites": [], "groups": 0})
        if site and _norm_name(site) not in entry["sites"]:
            entry["sites"].append(_norm_name(site))
        if node.get("type") == "group":
            entry["groups"] += 1
    return [{"name": e["name"], "sites": len(e["sites"]),
             "groups": e["groups"]} for e in accounts.values()]


def _backup_groups(backup, account_filter="", site_filter=""):
    rows = [_node_scope_names(n) for n in backup if n.get("type") == "group"]
    accts = _unique_names(a for a, _s, _g in rows)
    hit, _miss = _match_scope_names(accts, account_filter or "")
    keep_a = ({_norm_name(accts[i]) for i in hit}
              or {_norm_name(a) for a in accts})
    sites = _unique_names(s for a, s, _g in rows if _norm_name(a) in keep_a)
    hit, _miss = _match_scope_names(sites, site_filter or "")
    keep_s = ({_norm_name(sites[i]) for i in hit}
              or {_norm_name(s) for s in sites})
    picked = [(a, s, g) for a, s, g in rows
              if g and _norm_name(a) in keep_a and _norm_name(s) in keep_s]
    several = len({_norm_name(a) for a, _s, _g in picked}) > 1
    groups = {}
    for a, s, g in picked:
        entry = groups.setdefault(_norm_name(g), {"name": g, "sites": []})
        place = f"{a} / {s}" if several else s
        if place not in entry["sites"]:
            entry["sites"].append(place)
    return [{"name": e["name"], "where": _places_text(e["sites"], "sites")}
            for e in groups.values()]


def _restore_scope_problem(backup, scope):
    """Why a restore scope cannot run as typed, or "" when it can.

    A name that matches nothing stops the run before anything is written:
    restoring the rest would hide the typo, and ignoring the field would
    restore everything."""
    miss = scope.get("unmatched") or {}
    named = [_node_scope_names(n) for n in backup]

    def _listing(labels):
        labels = sorted(_unique_names(labels), key=_norm_name)
        text = ", ".join(labels[:15]) or "(none)"
        if len(labels) > 15:
            text += f" (+{len(labels) - 15} more)"
        return text

    if miss.get("account"):
        names = ", ".join(f"'{n}'" for n in miss["account"])
        return (f"No account in this backup matches {names}.\n\n"
                f"Accounts in the backup: "
                f"{_listing(a for a, _s, _g in named)}\n\n"
                "Fix or clear the Account field, use Choose… to tick the "
                "accounts from the backup, or rename the backup's account "
                "first (More options → Rename in the backup).")
    if miss.get("site"):
        chosen = {_norm_name(a) for a in scope.get("accounts") or []}
        names = ", ".join(f"'{n}'" for n in miss["site"])
        where = " under the chosen account" if chosen else ""
        have = _listing(s for a, s, _g in named
                        if not chosen or _norm_name(a) in chosen)
        return (f"No site named {names} in this backup{where}.\n\n"
                f"Sites in the backup: {have}\n\n"
                "Fix the Site field, or use Choose… to tick the sites "
                "from the backup.")
    if miss.get("group"):
        names = ", ".join(f"'{n}'" for n in miss["group"])
        return (f"No group in the chosen site(s) matches {names}.\n\n"
                "Fix or clear the Group field, or use Choose… to tick the "
                "groups from the backup.")
    if not scope.get("indices"):
        return ("Nothing to restore: no backup node matches the ticked "
                "restore levels and the Account / Site / Group fields.")
    return ""


def _describe_restore_scope(scope, total):
    """One line for the confirmation and the log: what the restore touches."""
    def _shown(names):
        text = ", ".join(names[:8])
        return text + (f" (+{len(names) - 8} more)" if len(names) > 8 else "")

    bits = []
    for label, key in (("Account", "accounts"), ("Site", "sites"),
                       ("Group", "groups")):
        names = scope.get(key) or []
        if names:
            bits.append(f"{label}{'' if len(names) == 1 else 's'}: "
                        f"{_shown(names)}")
    for label, key in (("site", "parent_sites"),
                       ("account", "parent_accounts")):
        names = scope.get(key) or []
        if names:
            one = len(names) == 1
            bits.append(f"with {'its' if one else 'their'} {label}"
                        f"{'' if one else 's'}: {_shown(names)}")
    count = len(scope.get("indices") or [])
    what = " · ".join(bits) if bits else (
        "everything in the backup" if count == total else "the ticked levels")
    return f"{what} — {count} of {total} backup node(s)"


_ACCOUNT_WIDE_KEYS = (("consoleUsers", "console user"),
                      ("serviceUsers", "service user"),
                      ("scheduledReports", "scheduled report"))


def _account_scope_warning(levels, filters, action):
    filters = filters or {}
    if not (levels or {}).get("accounts") or not any(
            (filters.get(k) or "").strip() for k in ("site", "group")):
        return ""
    return (f"Accounts is ticked, so {action} the whole parent account — "
            "its console users, service users, scheduled reports and every "
            "other account-level item — not only the site(s) in the Site "
            "field.")


def _restore_account_warning(backup, scope, filters):
    filters = filters or {}
    if not any((filters.get(k) or "").strip() for k in ("site", "group")):
        return ""
    names = []
    for i in scope.get("indices") or []:
        node = backup[i]
        if node.get("type") != "account":
            continue
        name = _node_scope_names(node)[0] or str(node.get("path") or "?")
        data = node.get("data") or {}
        bits = [f"{len(data[k]):,} {word}{'' if len(data[k]) == 1 else 's'}"
                for k, word in _ACCOUNT_WIDE_KEYS
                if isinstance(data.get(k), list) and data[k]]
        names.append(f"'{name}'" + (f" ({', '.join(bits)})" if bits else ""))
    if not names:
        return ""
    return ("Accounts is ticked, so this also restores the whole account "
            f"{', '.join(names)} — its users, service users, scheduled "
            "reports, exclusions and settings — not only the site(s) you "
            "picked. Untick Accounts to restore only the site(s).")


def _capped_total(items, total):
    try:
        total = int(total or 0)
    except (TypeError, ValueError):
        return 0
    return total if isinstance(items, list) and total > len(items) else 0


def _node_item_count(node) -> int:
    """How many settings items a backup node carries — what the restore's
    comparison window shows beside each scope."""
    return sum(n for _cat, n, _names in
               _summarize_node_payload(node.get("data") or {}))


def _backup_file_problem(data):
    """'' when parsed JSON is a backup the restore can use, else the reason
    in plain words. A backup is a list of node objects; the restore report
    the app also saves as JSON is an object, and loading one used to fail
    with "'str' object has no attribute 'get'"."""
    pick = ("Choose the backup file the Backup page saved "
            "(s1-backup-….json).")
    if isinstance(data, dict) and {"meta", "nodes"} <= set(data):
        return f"This is a restore report, not a backup. {pick}"
    if (not isinstance(data, list)
            or not all(isinstance(n, dict) for n in data)):
        return f"This file isn't a backup. {pick}"
    if not data:
        return "This backup is empty — it holds no nodes to restore."
    return ""


def _load_error_text(exc):
    """A file-load failure, worded for the operator rather than the log."""
    if isinstance(exc, json.JSONDecodeError):
        return ("This file isn't valid JSON — it may be damaged, or it "
                "isn't a backup.")
    if isinstance(exc, UnicodeDecodeError):
        return "This isn't a JSON text file — it can't be a backup."
    if isinstance(exc, OSError):
        return f"Can't open this file: {exc.strerror or exc}"
    return str(exc)


def _starts_like_backup(path):
    """Cheap check without parsing: a backup's JSON opens with '['."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            head = f.read(256)
    except (OSError, UnicodeDecodeError):
        return False
    return head.lstrip("\ufeff \t\r\n").startswith("[")


def _latest_backup_file(paths):
    """Newest file in `paths` that is a backup, or None — reports and other
    s1*.json files sitting next to backups are passed over."""
    def mtime(path):
        try:
            return os.path.getmtime(path)
        except OSError:
            return -1.0
    for path in sorted(set(paths), key=mtime, reverse=True):
        if mtime(path) >= 0 and _starts_like_backup(path):
            return path
    return None


def _backup_overview(backup):
    """One line for the backup card: what the file holds and where from."""
    kinds = Counter(n.get("type") for n in backup if isinstance(n, dict))
    bits = ["global settings"] if kinds.get("global") else []
    for kind in ("account", "site", "group"):
        n = kinds.get(kind, 0)
        if n:
            bits.append(f"{n:,} {kind}{'' if n == 1 else 's'}")
    meta = next((n.get("backupMetadata") for n in backup
                 if isinstance(n, dict) and n.get("backupMetadata")), {})
    host = (meta.get("url") or "").split("//", 1)[-1].split("/")[0]
    if meta.get("snapshot"):
        bits.insert(0, "Pre-restore snapshot")
    if host:
        bits.append(f"{'of' if meta.get('snapshot') else 'from'} {host}")
    return " · ".join(bits) or f"{len(backup):,} node(s)"


def _user_brief(user):
    if not isinstance(user, dict):
        return {}
    return {k: user.get(k) for k in ("fullName", "email", "scope")
            if user.get(k)}


def _stamp_backup_run(nodes, url, run, sys_info=None):
    if not nodes or not isinstance(nodes[0], dict):
        return
    meta = nodes[0].get("backupMetadata")
    if not isinstance(meta, dict) or not meta:
        meta = nodes[0]["backupMetadata"] = {
            "backupVersion": "gui-1.0",
            "scope": {"filters": run.get("filters"),
                      "levels": run.get("levels")},
            "start": run.get("started"),
            "restoreToContext": "",
        }
    if not meta.get("url"):
        meta["url"] = url
    if sys_info and not meta.get("systemInformation"):
        meta["systemInformation"] = sys_info
    meta["run"] = run


def _backup_file_info(path):
    info = {"path": path or "", "name": os.path.basename(path or "")}
    if not path or not os.path.isfile(path):
        return info
    try:
        st = os.stat(path)
        info["size"] = st.st_size
        info["modified"] = datetime.fromtimestamp(
            st.st_mtime, timezone.utc).isoformat()
        digest = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                digest.update(chunk)
        info["sha256"] = digest.hexdigest()
    except OSError:
        pass
    return info


def _ghost_button(parent, text, command, width=120, height=32, **kw):
    """A secondary action. On the Restore screen the next thing to do is
    the only filled button; everything else is a quiet outline."""
    opts = dict(text=text, command=command, width=width, height=height,
                font=(UI_FONT, 12), fg_color=theme.GHOST,
                hover_color=theme.GHOST_HOVER, text_color=TEXT,
                border_width=1, border_color=BORDER,
                corner_radius=theme.RADIUS_MD)
    opts.update(kw)
    return ctk.CTkButton(parent, **opts)


_PRIMARY_STYLE = dict(fg_color=BRAND, hover_color=BRAND_HOVER,
                      text_color="#FFFFFF", border_width=0)
_GHOST_STYLE = dict(fg_color=theme.GHOST, hover_color=theme.GHOST_HOVER,
                    text_color=TEXT, border_width=1)
_GO_STYLE = dict(fg_color=GREEN, hover_color=GREEN_HOVER,
                 text_color="#FFFFFF", border_width=0)
# step state -> (badge fill, glyph or None for the number, glyph colour,
#                card edge)
_STEP_LOOK = {
    "todo":   (CARD_ELEVATED, None, TEXT_MUTED, BORDER),
    "active": (BRAND, None, "#FFFFFF", BRAND),
    "done":   (GREEN, "✓", "#FFFFFF", BORDER),
    "warn":   (WARN, "!", "#FFFFFF", WARN),
    "error":  (ACCENT, "!", "#FFFFFF", ACCENT),
}
_NO_BACKUP_TEXT = ("No backup loaded yet — Browse for the s1-backup-….json "
                   "file the Backup page saved.")
_SCOPE_IDLE_TEXT = ("Load a backup in step 1 — this line then shows exactly "
                    "what will be restored.")
_RESULT_HINTS = {
    "progress": "A card per site, its groups counted 1, 2, 3 — click a "
                "card to fold or unfold it.",
    "compare": "Pick a node: what the backup holds vs what the destination "
               "has now. Preview or Restore fills in the destination side.",
}


def _configure_changed(widget, **opts):
    """configure() only the options that differ: every configure() on a
    visible CTk widget redraws it, and the Restore screen re-applies its
    state on each keystroke."""
    todo = {}
    for key, value in opts.items():
        try:
            if widget.cget(key) == value:
                continue
        except Exception:
            pass
        todo[key] = value
    if todo:
        widget.configure(**todo)


def _grid_visible(widget, visible):
    """grid() or grid_remove() a widget that was gridded once already."""
    if visible:
        if not widget.winfo_manager():
            widget.grid()
    elif widget.winfo_manager():
        widget.grid_remove()


# Whitelists for specific element types that are strict about accepted fields
_EXCL_FIELDS = {
    "type", "value", "osType", "description", "mode",
    "pathExclusionType", "actions", "includeChildren", "includeParents",
}

_UNIFIED_EXCL_FIELDS = {
    "exclusionName", "type", "value", "osType", "description",
    "mode", "modeType", "pathExclusionType", "actions",
    "includeChildren", "includeParents",
    "threatType", "engines", "interactionLevel",
    "reason", "recommendation", "note",
    "conditions", "tagIds", "tagNames",
}

_EXCL_NAME_MAX_LEN = 255

_BLOCKLIST_FIELDS = {
    "type", "value", "osType", "description", "sha256Value",
}

_FW_RULE_FIELDS = {
    # camelCase (API v2.1 format)
    "name", "description", "action", "direction", "protocol",
    "protocolS", "osType", "osTypes", "status", "order",
    "tag", "tagName",
    "localHost", "remoteHost", "localPort", "remotePort",
    # plural host arrays hold multi-IP rules — each entry is
    # {type, values:[...]}. The singular localHost/remoteHost only
    # carries the first host, so dropping these loses every extra IP.
    "localHosts", "remoteHosts",
    "localPortRanges", "remotePortRanges",
    "localHostRanges", "remoteHostRanges",
    "application", "applicationName", "serviceId", "service",
    "location", "locationIds", "locationType",
    "ruleType", "profile",
    # snake_case (CLI backup format)
    "os_types",
    "local_host", "remote_host", "local_port", "remote_port",
    "local_host_type", "remote_host_type",
    "local_port_type", "remote_port_type",
    "remote_hosts", "location_ids", "location_type",
    "application_type", "rule_type",
}

_DC_RULE_FIELDS = {
    "ruleName", "ruleType", "action", "status", "interface",
    "deviceClass", "deviceClassName", "deviceId", "deviceName",
    "vendorId", "productId", "uid", "version", "order",
    "accessPermission", "bluetoothAddress", "gattService",
    "manufacturerName", "minorClasses",
    "deviceInformationServiceInfoKey", "deviceInformationServiceInfoValue",
}

_STAR_RULE_FIELDS = {
    "name", "description", "s1ql", "queryType", "queryLang",
    "severity", "treatAsThreat", "status",
    "expirationMode", "expiration", "networkQuarantine",
}

_SITE_CREATE_FIELDS = {
    "name", "description", "siteType", "suite",
    "unlimitedLicenses", "inherits",
}


def _dest_site_type(src_type, dest_account) -> str:
    acct = dest_account if isinstance(dest_account, dict) else {}
    if str(acct.get("accountType") or "").lower() == "trial":
        return "Trial"
    return src_type or ""


_GROUP_CREATE_FIELDS = {
    "name", "description", "inherits", "rank", "policy",
}

# POST /accounts requires EVERY licence bundle to carry `surfaces`
# ([{name, count}], count -1 = unlimited). A bundle sent as just
# {"name": "complete"} is rejected with
#   "data: licenses: bundles: 0: surfaces: Missing data for required field".
# GET /accounts also returns read-only extras on each bundle/module
# (displayName, totalSurfaces, minorVersion) that the create schema
# rejects, so the licences block is rebuilt field by field.
_DEFAULT_SURFACE = {"name": "Total Agents", "count": -1}


def _bundle_payload(bundle: dict) -> dict:
    """One `licenses.bundles` entry, create-ready (name + surfaces)."""
    out = {"name": bundle.get("name")}
    if bundle.get("majorVersion") is not None:
        out["majorVersion"] = bundle["majorVersion"]
    surfaces = [{"name": s.get("name"), "count": s.get("count", -1)}
                for s in (bundle.get("surfaces") or [])
                if isinstance(s, dict) and s.get("name")]
    out["surfaces"] = surfaces or [dict(_DEFAULT_SURFACE)]
    return out


def _account_licenses_payload(licenses: dict,
                              bundles_only: bool = False) -> dict:
    """Sanitise an account's `licenses` block for POST /accounts.

    `bundles_only` keeps just the primary (core SKU) bundle and drops the
    add-on modules and licence settings — the destination tenant may not
    be entitled to them.
    """
    lic = licenses if isinstance(licenses, dict) else {}
    bundles = [_bundle_payload(b) for b in (lic.get("bundles") or [])
               if isinstance(b, dict) and b.get("name")]
    if bundles_only:
        return {"bundles": bundles[:1]} if bundles else {}
    out = {}
    if bundles:
        out["bundles"] = bundles
    modules = [{"name": m.get("name")} for m in (lic.get("modules") or [])
               if isinstance(m, dict) and m.get("name")]
    if modules:
        out["modules"] = modules
    settings = []
    for s in (lic.get("settings") or []):
        if not isinstance(s, dict):
            continue
        group = s.get("groupName") or s.get("settingGroup")
        value = s.get("setting") or s.get("displayName")
        if group and value:
            settings.append({"groupName": group, "setting": value})
    if settings:
        out["settings"] = settings
    return out


def _account_in_list(accts: list, new_id: str, name: str) -> bool:
    """Is an account with this id (preferred) or name present in `accts`?

    Used to confirm a create actually landed — a matching id OR the exact
    name both count, since some consoles echo a new id while others only
    surface the account by name on the next list.
    """
    for a in accts or []:
        if not isinstance(a, dict):
            continue
        if new_id and str(a.get("id")) == str(new_id):
            return True
        if name and a.get("name") == name:
            return True
    return False


def _failure_counts(nodes: list) -> tuple:
    """(failed items, nodes carrying them) across a restore's node reports.

    A node is only marked `status: "error"` when EVERY element on it
    failed, so counting those alone reports "N item(s) across 0 node(s)"
    for the common partial-failure run.
    """
    items = 0
    hit_nodes = 0
    for n in nodes or []:
        failed = len(n.get("failed_items") or [])
        items += failed
        if failed or n.get("status") == "error":
            hit_nodes += 1
    return items, hit_nodes


def _account_create_attempts(src_acct: dict, name: str,
                             dest_bundle: Optional[dict] = None) -> list:
    """POST /accounts payloads for a missing account, best fidelity first.

    The source account's own licences are tried first, then progressively
    simpler blocks, so a destination that lacks the source's add-on
    modules or expiry still ends up with the account.
    """
    src = src_acct if isinstance(src_acct, dict) else {}
    base = {"name": name}
    if src.get("accountType"):
        base["accountType"] = src["accountType"]
    expiry = {}
    if src.get("unlimitedExpiration"):
        expiry["unlimitedExpiration"] = True
    elif src.get("expiration"):
        expiry["expiration"] = src["expiration"]

    src_lic = src.get("licenses") or {}
    attempts: list = []

    def _add(lic: dict, with_expiry: bool = False):
        if not lic.get("bundles"):
            return
        payload = dict(base)
        if with_expiry:
            payload.update(expiry)
        payload["licenses"] = lic
        if payload not in attempts:
            attempts.append(payload)

    _add(_account_licenses_payload(src_lic), with_expiry=True)
    _add(_account_licenses_payload(src_lic, bundles_only=True),
         with_expiry=True)
    _add(_account_licenses_payload(src_lic, bundles_only=True))
    if isinstance(dest_bundle, dict) and dest_bundle.get("name"):
        _add({"bundles": [_bundle_payload(dest_bundle)]})
    sku = ((dest_bundle or {}).get("name")
           or next((b.get("name") for b in (src_lic.get("bundles") or [])
                    if isinstance(b, dict) and b.get("name")), "")
           or "complete")
    _add({"bundles": [{"name": sku, "surfaces": [dict(_DEFAULT_SURFACE)]}]})
    return attempts


# Named /tags objects (firewall, network-quarantine, device-inventory).
# `kind`, `affectedScopes` and `linkedRules` are read-only on the source and
# are rejected by the create endpoint, so they must never be sent.
_TAG_FIELDS = {
    "name", "description", "type", "key", "value", "scope",
}

# Unified endpoint tags (Tag Manager) are key/value pairs on a different API
# — POST /tag-manager, where `type`, `key` and `value` are all required. The
# rest of what GET /agents/tags returns (id, scopeLevel/scopeId/scopePath,
# the created/updated block, the endpoint counts, allowEdit) belongs to the
# source console and is not sent.
_ENDPOINT_TAG_FIELDS = {
    "key", "value", "description", "type",
}


def _whitelist(obj: dict, allowed: set) -> dict:
    """Keep only allowed fields, strip None values to avoid 'may not be null' errors."""
    return {k: v for k, v in obj.items() if k in allowed and v is not None}


def _excl_key(item: dict) -> tuple:
    """Identity of an exclusion, comparable across BOTH exclusion APIs.

    `GET /exclusions` and `GET /unified-exclusions` return the *same*
    objects — on the Beijer Ref backup, 1525 legacy exclusions and 1526
    unified ones, and every single legacy item matched a unified one on
    (type, osType, value). The unified copy additionally carries
    `exclusionName`, which the legacy resource has no field for at all
    (its create schema is actions / description / inject / mode / osType /
    pathExclusionType / source / type / value).

    So the two elements are two views of one set, and this key is what
    lets the restore avoid creating each exclusion through both.
    """
    if not isinstance(item, dict):
        return ()
    value = item.get("value")
    if isinstance(value, (dict, list)):
        value = json.dumps(value, sort_keys=True)
    return (str(item.get("type") or "").strip().lower(),
            str(item.get("osType") or "").strip().lower(),
            str(value or "").strip())


# `PUT /unified-exclusions` makes these mandatory on every edit, name
# change or not.
_UE_UPDATE_REQUIRED = ("id", "modeType", "osType", "reason",
                      "threatType", "type")


def _ue_rename_payload(dest_item: dict, name: str, src_item=None) -> dict:
    """Build the `PUT /unified-exclusions` data that only sets the name.

    Every other field is copied from the DESTINATION's own copy of the
    exclusion, so the write cannot change anything except
    `exclusionName`. The schema makes id / modeType / osType / reason /
    threatType / type mandatory even when they are not being changed,
    and the console returns `reason` as null on most exclusions (1012 of
    1526 in the Beijer Ref backup) — a required field that comes back
    null falls back to the source's value and then to the same "other"
    the create path already sends, because the API will not take null.

    Returns {} when the destination item has no id, since there is then
    nothing to address.
    """
    dest_item = dest_item or {}
    src_item = src_item or {}
    if not dest_item.get("id"):
        return {}
    data = {"id": str(dest_item["id"]), "exclusionName": name}
    for field in _UE_UPDATE_REQUIRED:
        if field == "id":
            continue
        value = dest_item.get(field) or src_item.get(field)
        if not value and field == "reason":
            value = "other"
        if value is not None:
            data[field] = value
    return data


def _rules_for_scope(rules: list, ntype: str) -> list:
    """Keep only rules whose OWN scope matches this node's type.

    The firewall-control and device-control APIs return inherited rules at
    every level (a site query also returns the account/global rules that
    flow down to it). Restoring that raw list re-creates parent-scope rules
    at the child scope — e.g. account firewall rules leaking into a site
    restore even when the Account level is unchecked. The rule's `scope`
    field is one of 'global' / 'account' / 'site' / 'group', which lines up
    1:1 with the node type."""
    return [r for r in (rules or [])
            if str(r.get("scope", "")).lower() == ntype]


def _nq_rules_for_scope(rules: list, ntype: str) -> list:
    """Network-Quarantine variant of _rules_for_scope.

    NQ rules are served by the firewall-control API
    (/firewall-control/network-quarantine) and are returned at every level
    exactly like firewall rules, so they need the same own-scope filter or
    an account rule is re-created under every site.

    They are kept when the rule carries NO `scope` field: until the route
    was corrected the rules were never captured at all, so the shape is
    unverified and dropping an unlabelled rule would trade one silent loss
    for another."""
    want = "global" if ntype in ("global", "tenant") else ntype
    out = []
    for r in rules or []:
        s = str(r.get("scope", "")).lower()
        if not s or s == want or (want == "global" and s == "tenant"):
            out.append(r)
    return out


def _star_rules_for_scope(rules: list, ntype: str) -> list:
    """STAR variant of _rules_for_scope. Custom-detection rules carry the same
    `scope` field ('account' / 'site' / 'group', and the tenant level reported
    as 'global' or 'tenant'), and /cloud-detection/rules ALSO returns inherited
    rules at every level — so an account rule is returned again under every
    child site. Keep only the rules whose own scope matches this node so one
    account rule isn't backed up (and later re-created) under every site."""
    ok = {"global", "tenant"} if ntype == "global" else {ntype}
    return [r for r in (rules or [])
            if str(r.get("scope", "")).lower() in ok]


def _tags_for_scope(tags: list, ntype: str) -> list:
    """Tag variant of _rules_for_scope. GET /tags also returns the tags this
    scope INHERITS from its parents, so a site query returns the account and
    global tags too. Restoring that raw list re-creates parent tags at every
    child scope. Tags carry the same `scope` field as rules ('global' /
    'account' / 'site' / 'group', with 'tenant' as a global alias).

    Tags with no `scope` field at all are kept: older backups (and some
    consoles) omit it, and dropping them would silently migrate nothing."""
    ok = {"global", "tenant"} if ntype == "global" else {ntype}
    out = []
    for tag in tags or []:
        sc = str(tag.get("scope", "")).strip().lower()
        if not sc or sc in ok:
            out.append(tag)
    return out


def _tag_payload(tag: dict, tag_type: str, ntype: str) -> dict:
    """Create-ready POST /tags `data` block for one backed-up tag.

    Keeps only the writable fields (`kind`/`linkedRules`/`affectedScopes` and
    the id/timestamp block are read-only and rejected), forces the tag type of
    the group being restored, and re-stamps the scope to the destination node
    so an account tag isn't recreated claiming site scope."""
    body = _whitelist(tag or {}, _TAG_FIELDS)
    body["type"] = tag_type
    body["scope"] = "global" if ntype == "global" else ntype
    return body


def _endpoint_tag_payload(tag: dict) -> dict:
    """Create-ready POST /tag-manager `data` block for a unified endpoint tag.

    `type`, `key` and `value` are all required together. The type is the
    tag's own — every tag GET /agents/tags returns is typed "agents" — and
    not a guess: sending "endpoints" is refused for every tag on every scope,
    which is what emptied the beijerrefab endpoint-tag migration. `value` is
    sent even when empty, because the console stores "" for a key-only tag
    but the API rejects the field being absent."""
    body = _whitelist(tag or {}, _ENDPOINT_TAG_FIELDS)
    body["type"] = body.get("type") or ENDPOINT_TAG_TYPE
    body.setdefault("value", "")
    return body


def _endpoint_tags_for_scope(tags: list, ntype: str) -> list:
    """Keep the endpoint tags a node owns, drop the ones it inherits.

    Same problem as `_tags_for_scope`, different field: unified endpoint tags
    record their level in `scopeLevel`, not `scope`, so they need their own
    filter — otherwise an account's tags are recreated again under every site
    beneath it. Tags carrying no level at all are kept."""
    ok = {"global", "tenant"} if ntype == "global" else {ntype}
    out = []
    for tag in tags or []:
        lvl = str(tag.get("scopeLevel") or tag.get("scope") or "").strip().lower()
        if not lvl or lvl in ok:
            out.append(tag)
    return out


def _overrides_for_scope(overrides: list, ntype: str) -> list:
    """Keep the config overrides a node owns, drop the ones it only sees.

    Same trap as _rules_for_scope / _tags_for_scope, but in the opposite
    direction: GET /config-override returns every DESCENDANT scope's
    overrides as well, so an account query also returns the overrides that
    belong to its sites and groups. Restoring that raw list re-creates a
    group's override at the account (and again at the site, and again at the
    group). Confirmed on the Beijer Ref backup: 17 real overrides were stored
    47 times across the tree, and not one of them actually belonged to the
    account node that returned them.

    Overrides with no `scope` field are kept: older backups omit it and
    dropping them would silently migrate nothing."""
    ok = {"global", "tenant"} if ntype == "global" else {ntype}
    out = []
    for ovr in overrides or []:
        sc = str((ovr or {}).get("scope", "")).strip().lower()
        if not sc or sc in ok:
            out.append(ovr)
    return out


# A config override echoes the source console's own scope objects back as
# nested {id, name} dicts. `STRIP_FIELDS` only removes the scalar
# accountId/siteId/groupId forms, so these would otherwise carry source-tenant
# IDs into the destination POST.
_OVERRIDE_SOURCE_REFS = ("account", "site", "group")


def _override_payload(ovr: dict, ntype: str, dest_id: str = "") -> dict:
    """Create-ready POST /config-override `data` block for one override.

    POST /config-override takes NO scope filter — `data` carries the whole
    binding: `scope` (a string like "site" / "group" / "account" /
    "global") plus a nested reference naming the scope object,
    `{"site": {"id": …}}` / `{"group": {"id": …}}`. So this has to undo two
    things `_clean_for_restore` does:

    * put `scope` back — using the override's OWN scope, not the node being
      restored, since stamping the node type turned a group-scoped override
      into an account-scoped one whenever the account query returned it;
    * replace the SOURCE console's nested account/site/group {id, name}
      objects with the DESTINATION id. Dropping them outright stopped
      source ids leaking into the destination POST, but left the override
      bound to nothing.

    `dest_id` is the destination id of the node being restored; it is only
    stamped when the override belongs to that node's own scope, which
    `_overrides_for_scope` has already guaranteed."""
    body = _clean_for_restore(ovr or {})
    for ref in _OVERRIDE_SOURCE_REFS:
        body.pop(ref, None)
    sc = str((ovr or {}).get("scope", "")).strip().lower()
    if sc == "tenant":
        sc = "global"
    sc = sc or ntype
    body["scope"] = sc
    if dest_id and sc == ntype and sc in _OVERRIDE_SOURCE_REFS:
        body[sc] = {"id": str(dest_id)}
    return body


def _collect_star_rules(api, acct_filter: str = "",
                        site_filter: str = "") -> list:
    """Fetch every STAR custom detection rule the token can see, for export.

    Queries per account (an account query also returns that account's
    descendant site rules), de-dupes by rule id, then applies the Account /
    Site NAME filters using the same exact-preferred matching the backup page
    uses. A Site filter keeps only the rules that live at that site, since
    account/global rules carry no siteName."""
    accounts = api.get_accounts() or []
    if acct_filter:
        accounts = _select_by_names(accounts, acct_filter,
                                    lambda a: a.get("name", ""))
        if not accounts:
            return []

    by_id = {}
    for acct in accounts:
        aid = acct.get("id")
        if not aid:
            continue
        try:
            for rule in api.get_star_rules({"accountIds": [aid]}):
                by_id[str(rule.get("id"))] = rule
        except S1APIError as exc:
            cli_log(f"Could not read STAR rules for "
                    f"{acct.get('name') or aid}: {exc}", "warning")

    rules = list(by_id.values())
    if site_filter:
        rules = _select_by_names(rules, site_filter,
                                 lambda r: r.get("siteName") or "")
    return rules


def _scope(scope_type, scope_id):
    """Build scope filter dict. Uses arrays for IDs (required by POST body filters)."""
    if scope_type == "global":
        return {"tenant": "true"}
    elif scope_type == "account":
        return {"accountIds": [scope_id]}
    elif scope_type == "site":
        return {"siteIds": [scope_id]}
    elif scope_type == "group":
        return {"groupIds": [scope_id]}
    return {}


# ─── Restore error classification (pure, module-level for testability) ──
# These were historically nested inside RestorePage._run_restore; they close
# over nothing, so hoisting them lets the test-suite exercise the
# "is this failure actually benign?" logic that drives skip-vs-error counts.

def _is_exists_error(exc) -> bool:
    """Treat duplicate-create and scope-inheritance errors as benign skips
    rather than real failures.
    S1APIError carries the human-readable reason in `.detail`, while
    `str(exc)` is only the short 'METHOD /path → code' line, so we inspect
    both."""
    sc = getattr(exc, "status_code", 0)
    msg = (str(exc) + " " + str(getattr(exc, "detail", ""))).lower()
    exists_words = ("already", "duplicate", "exists",
                    "conflict", "unique",
                    "filter with the given name",
                    "hash",
                    "rule with same name",
                    "with same name")
    # 403 + 'decoupled scope' wording = destination group inherits from its
    # parent, so per-scope writes are blocked. Not a bug — that's the
    # intended inherited-config state.
    inherit_words = ("decoupled", "marking scope",
                     "cannot update other settings")
    if sc in (400, 409) and any(w in msg for w in exists_words):
        return True
    if sc == 403 and any(w in msg for w in inherit_words):
        return True
    return False


def _err_detail(exc) -> str:
    """Best-effort human-readable error text from an exception.
    S1APIError carries `.detail` but the API sometimes returns an empty
    body, leaving detail = ''. Fall back to str(exc) whenever detail is
    missing or blank so the user never sees an empty error."""
    d = getattr(exc, "detail", "") or ""
    if not str(d).strip():
        d = str(exc) or repr(exc)
    return str(d)


def _item_id(item, label="") -> str:
    """Extract a human-readable identifier from a restore item."""
    # Unified endpoint tags are key/value pairs with no name; reporting only
    # the value ("Finance") doesn't say which tag failed.
    if item.get("key") and not item.get("name"):
        val = item.get("value")
        return (f"{item['key']}={val}" if val else str(item["key"]))[:80]
    for key in ("name", "ruleName", "value", "s1ql",
                "email", "fullName", "description", "type"):
        v = item.get(key)
        if v and isinstance(v, str):
            return v[:80]
    return label


# ─── Diff-panel summary helpers ────────────────────────────────────────
# Used by the side-by-side DiffPanel on the Restore page. The same shape
# is produced from a backup node's `data` dict AND from a live destination
# query, so the two columns line up element-by-element.

_CMP_NAME_MAXLEN = 256

# (category, count, top_names[])  — ordering matters: it's the row order
# the panel renders in.
def _summarize_node_payload(data: dict) -> list:
    def _nm(v):
        return str(v)[:_CMP_NAME_MAXLEN]

    out = []
    pol = (data or {}).get("policy") or {}
    if pol:
        mode = "inherit" if pol.get("inheritedFrom") else "custom"
        out.append(("policy", 1, [mode]))
    else:
        out.append(("policy", 0, []))

    excls = (data or {}).get("exclusions") or {}
    if isinstance(excls, dict):
        for etype in EXCL_TYPES:
            items = excls.get(etype) or []
            out.append((f"excl/{etype}", len(items),
                        [_nm(i.get("value", "")) for i in items]))

    u_excls = (data or {}).get("unified_exclusions") or []
    if u_excls:
        out.append(("unified_exclusions", len(u_excls),
                    [_nm(i.get("exclusionName") or i.get("value", ""))
                     for i in u_excls]))

    bl = (data or {}).get("restrictions") \
        or (data or {}).get("blocklist") or []
    out.append(("blocklist", len(bl),
                [_nm(b.get("value", "")) for b in bl]))

    fw = (data or {}).get("firewall", {}) or {}
    fw_rules = fw.get("rules") or []
    out.append(("fw-rules", len(fw_rules),
                [_nm(r.get("name", "")) for r in fw_rules]))
    fw_locs = fw.get("locations") or []
    out.append(("fw-locations", len(fw_locs),
                [_nm(l.get("name", "")) for l in fw_locs]))

    dc = (data or {}).get("deviceControl", {}) or {}
    dc_rules = dc.get("rules") or []
    out.append(("dc-rules", len(dc_rules),
                [_nm(r.get("ruleName") or r.get("name", ""))
                 for r in dc_rules]))

    nq = (data or {}).get("networkQuarantine", {}) or {}
    nq_rules = nq.get("rules") or []
    out.append(("nq-rules", len(nq_rules),
                [_nm(r.get("name", "")) for r in nq_rules]))

    dv = (data or {}).get("deepVisibility", {}) or {}
    flt = dv.get("filters") or (data or {}).get("saved_filters") or []
    out.append(("saved_filters", len(flt),
                [_nm(f.get("name", "")) for f in flt]))

    ovrs = ((data or {}).get("config", {}) or {}).get("overrides") or []
    out.append(("config_overrides", len(ovrs),
                [_nm(o.get("name", "")) for o in ovrs]))

    cusers = (data or {}).get("consoleUsers") or []
    if cusers:
        out.append(("console_users", len(cusers),
                    [_nm(u.get("email") or u.get("fullName", ""))
                     for u in cusers]))

    # ── Detection & hunting ──
    star = (data or {}).get("star") or (data or {}).get("star_rules") or []
    out.append(("star_rules", len(star),
                [_nm(r.get("name", "")) for r in star]))
    ti = (data or {}).get("threatIntel") \
        or (data or {}).get("threat_intel") or []
    out.append(("threat_intel", len(ti),
                [_nm(i.get("value") or i.get("name", "")) for i in ti]))

    # ── Tags ──
    cfg = (data or {}).get("config", {}) or {}
    tags = cfg.get("tags", {}) or {}
    ep_tags = list(tags.get("deviceInventory") or []) \
        + list(cfg.get("endpointTags") or [])
    def _tag_name(t):
        # Named /tags objects carry `name`; unified endpoint tags (Tag
        # Manager) are key/value pairs instead.
        if t.get("name"):
            return _nm(t["name"])
        key = t.get("key") or ""
        val = t.get("value") or ""
        return _nm(f"{key}={val}" if val else key)

    for items, cat in ((tags.get("firewall") or [], "tags_firewall"),
                       (tags.get("networkQuarantine") or [],
                        "tags_network_quarantine"),
                       (ep_tags, "tags_endpoint")):
        out.append((cat, len(items), [_tag_name(t) for t in items]))

    # ── Collections (account / site level) ──
    def _name(x):
        return (x.get("name") or x.get("scriptName") or x.get("email")
                or x.get("applicationName") or x.get("ip")
                or x.get("ipAddress") or x.get("value") or "")
    for key, cat in (("logCollectionRules", "log_collection_rules"),
                     ("autoUpgradePolicies", "auto_upgrade_policies"),
                     ("webhooks", "webhooks"),
                     ("scheduledReports", "scheduled_reports"),
                     ("roles", "roles"),
                     ("serviceUsers", "service_users"),
                     ("gateways", "gateways"),
                     ("marketplaceApps", "marketplace_apps"),
                     ("scripts", "scripts")):
        items = (data or {}).get(key) or []
        out.append((cat, len(items),
                    [_nm(_name(i)) for i in items]))

    # ── Config singletons (presence; value-level diff is out of scope) ──
    fw_cfg = ((data or {}).get("firewall", {}) or {}).get("config")
    out.append(("firewall_config", 1 if fw_cfg else 0, []))
    nq_cfg = ((data or {}).get("networkQuarantine", {}) or {}).get("config")
    out.append(("nq_config", 1 if nq_cfg else 0, []))
    dc_cfg = ((data or {}).get("deviceControl", {}) or {}).get("config")
    out.append(("device_control_config", 1 if dc_cfg else 0, []))

    # ── Settings singletons (presence) ──
    settings = (data or {}).get("settings", {}) or {}
    for skey, scat in (("notifications", "settings_notifications"),
                       ("sso", "settings_sso"), ("smtp", "settings_smtp"),
                       ("syslog", "settings_syslog"),
                       ("activeDirectory", "settings_ad")):
        out.append((scat, 1 if settings.get(skey) else 0, []))
    return out


def _node_identity(node: dict) -> dict:
    """Identity block displayed at the top of each diff column. Pulled
    from a backup node dict — the same shape is built for destination by
    `_dest_identity_from_data`."""
    ntype = node.get("type", "?")
    info = {"type": ntype, "path": node.get("path", "?")}
    if ntype == "group":
        g = node.get("group", {}) or {}
        info["name"] = g.get("name", "?")
        info["group_type"] = g.get("type", "?")
        info["filterId"] = g.get("filterId") \
            or (g.get("filter") or {}).get("id") or ""
        info["filterName"] = g.get("filterName") \
            or (g.get("filter") or {}).get("name") or ""
        info["inherits"] = g.get("inherits", "?")
    elif ntype == "site":
        s = node.get("site", {}) or {}
        info["name"] = s.get("name", "?")
        info["state"] = s.get("state", "?")
        info["siteType"] = s.get("siteType", "?")
    elif ntype == "account":
        a = node.get("account", {}) or {}
        info["name"] = a.get("name", "?")
        info["state"] = a.get("state", "?")
    return info


def _dest_identity_from_data(ntype: str, data: dict) -> dict:
    info = {"type": ntype}
    if ntype == "group":
        g = data.get("_group", {}) or {}
        info["name"] = g.get("name", "?")
        info["group_type"] = g.get("type", "?")
        info["filterId"] = g.get("filterId") \
            or (g.get("filter") or {}).get("id") or ""
        info["filterName"] = g.get("filterName") \
            or (g.get("filter") or {}).get("name") or ""
        info["inherits"] = g.get("inherits", "?")
    elif ntype == "site":
        s = data.get("_site", {}) or {}
        info["name"] = s.get("name", "?")
        info["state"] = s.get("state", "?")
    elif ntype == "account":
        a = data.get("_account", {}) or {}
        info["name"] = a.get("name", "?")
    return info


def _fetch_dest_snapshot(api, ntype: str, dest_id: str,
                         reader=None, elements=None, light=False) -> dict:
    """Snapshot a console for one node — shaped the same as a backup `data`
    dict so `_summarize_node_payload` works on both sides. Errors per-element
    are swallowed; missing keys just produce 0-count rows.

    When `reader` is given (the shared BackupPage._read_node), the FULL set of
    backed-up elements is read through the exact same code path backup uses —
    so validation compares everything that migration moves, and can't drift
    from the backup element list. When `reader` is None, only the lightweight
    subset below is read (used by the restore before/after diff panel).

    When `light` is True, only the cheap identity object is fetched and the
    ~12 per-scope element GETs are skipped. The restore's live before/after
    diff snapshots use this: reading every element twice per node was ~15k
    calls on a large migration, which made the run look frozen."""
    if not dest_id and ntype != "global":
        return {}
    scope = _scope(ntype, dest_id) if ntype != "global" else {"tenant": "true"}
    data: dict = {}
    if ntype == "group":
        try:
            grps = api.get_groups(params={"groupIds": dest_id})
            if grps:
                data["_group"] = grps[0]
        except Exception:
            pass
    elif ntype == "site":
        try:
            sites = api.get_sites(params={"siteIds": dest_id})
            if sites:
                data["_site"] = sites[0]
        except Exception:
            pass
    elif ntype == "account":
        try:
            accts = api.get_accounts()
            for a in accts:
                if str(a.get("id")) == str(dest_id):
                    data["_account"] = a
                    break
        except Exception:
            pass

    # Identity-only: skip the heavy per-element reads entirely.
    if light:
        return data

    # Full, drift-proof read through the shared backup reader.
    if reader is not None:
        try:
            full = reader(api, ntype, dest_id, scope,
                          elements or _VALIDATION_ELEMENTS, None)
            if isinstance(full, dict):
                data.update(full)
        except Exception:
            pass
        return data

    if ntype != "global":
        try:
            data["policy"] = api.get_policy(ntype, dest_id)
        except Exception:
            pass
        data["exclusions"] = {}
        for et in EXCL_TYPES:
            try:
                data["exclusions"][et] = api.get_exclusions(scope, et)
            except Exception:
                pass
        try:
            data["unified_exclusions"] = api.get_unified_exclusions(scope)
        except Exception:
            pass
        try:
            data["restrictions"] = api.get_blocklist(scope)
        except Exception:
            pass
        data["firewall"] = {}
        try:
            data["firewall"]["rules"] = api.get_firewall_rules(scope)
        except Exception:
            pass
        if ntype != "group":
            try:
                data["firewall"]["locations"] = api.get_locations(scope)
            except Exception:
                pass
        data["deviceControl"] = {}
        try:
            data["deviceControl"]["rules"] = \
                api.get_device_control_rules(scope)
        except Exception:
            pass
        data["networkQuarantine"] = {}
        try:
            data["networkQuarantine"]["rules"] = api.get_nq_rules(scope)
        except Exception:
            pass
        if ntype != "group":
            try:
                data["deepVisibility"] = {
                    "filters": api.get_saved_filters(scope)}
            except Exception:
                pass
        try:
            data.setdefault("config", {})["overrides"] = \
                api.get_config_overrides(scope)
        except Exception:
            pass
    return data


# ─── Migration-validation helpers ──────────────────────────────────────
# Reused by ValidationPage to enumerate the scope tree on BOTH consoles
# and explain, in plain English, every difference found between them.

# Human-readable names for the "⏭ Skip <element>" button. During a restore
# the button renames itself to name the step currently running, so the operator
# always knows exactly what a Skip click will jump past. Keys are the internal
# restore step labels; unknown labels fall back to the raw label.
_SKIP_DEFAULT = "⏭  Skip Element"
_SKIP_LABELS = {
    "snapshot": "snapshot",
    "policy": "policy",
    "excl": "exclusions",
    "unified-excl": "unified excl",
    "blocklist": "blocklist",
    "fw-cfg": "FW config",
    "fw-rules": "FW rules",
    "nq-cfg": "NQ config",
    "nq-rules": "NQ rules",
    "dc-cfg": "DC config",
    "dc-rules": "DC rules",
    "tags-fw": "FW tags",
    "tags-nq": "NQ tags",
    "tags-ep": "device tags",
    "ep-tags": "endpoint tags",
    "star": "STAR rules",
    "dv-filters": "saved filters",
    "overrides": "overrides",
    "threat-intel": "threat intel",
    "log-rules": "log rules",
    "upgrade-pol": "upgrade pols",
    "locations": "locations",
    "webhooks": "webhooks",
    "sched-rep": "reports",
    "recipients": "recipients",
    "set-noti": "notifications",
    "set-sysl": "syslog",
    "set-acti": "AD settings",
    "set-smtp": "SMTP",
    "set-sso": "SSO",
}


def _skip_button_text(label: str) -> str:
    """Return the Skip-button caption for the restore step `label`
    (e.g. 'fw-rules' → '⏭  Skip FW rules'). Empty label → the idle default."""
    if not label:
        return _SKIP_DEFAULT
    return f"⏭  Skip {_SKIP_LABELS.get(label, label)}"


# Friendly labels for the categories produced by _summarize_node_payload.
_CAT_LABELS = {
    "policy": "Policy",
    "unified_exclusions": "Unified Exclusions (tag-based)",
    "blocklist": "Blocklist / restrictions",
    "fw-rules": "Firewall rules",
    "fw-locations": "Firewall locations",
    "dc-rules": "Device-control rules",
    "nq-rules": "Network-quarantine rules",
    "saved_filters": "Saved filters (Deep Visibility)",
    "config_overrides": "Config overrides",
    "console_users": "Console users",
    "star_rules": "STAR custom detection rules",
    "threat_intel": "Threat Intel IOCs",
    "tags_firewall": "Tags · firewall",
    "tags_network_quarantine": "Tags · network quarantine",
    "tags_endpoint": "Tags · endpoint",
    "log_collection_rules": "Log collection rules",
    "auto_upgrade_policies": "Auto-upgrade policies",
    "webhooks": "Webhooks",
    "scheduled_reports": "Scheduled reports",
    "roles": "RBAC roles",
    "service_users": "Service users",
    "gateways": "Gateways",
    "marketplace_apps": "Marketplace apps",
    "scripts": "Remote scripts",
    "firewall_config": "Firewall config (present?)",
    "nq_config": "Network-quarantine config (present?)",
    "device_control_config": "Device-control config (present?)",
    "settings_notifications": "Notification settings (present?)",
    "settings_sso": "SSO settings (present?)",
    "settings_smtp": "SMTP settings (present?)",
    "settings_syslog": "Syslog settings (present?)",
    "settings_ad": "AD settings (present?)",
}


def _cat_label(cat: str) -> str:
    if cat in _CAT_LABELS:
        return _CAT_LABELS[cat]
    if cat.startswith("excl/"):
        return f"Exclusions · {cat.split('/', 1)[1]}"
    return cat


def _enumerate_tree(api, filters: dict, levels: dict) -> list:
    """List every scope node (global/account/site/group) on a console,
    honouring the same name filters as backup/restore. Each entry carries
    the names of its ancestors so two consoles can be matched by NAME
    (IDs are tenant-specific and never line up across consoles)."""
    acct_f = filters.get("account") or ""
    site_f = filters.get("site") or ""
    group_f = filters.get("group") or ""

    out = []
    if levels.get("global"):
        out.append({"type": "global", "path": "/", "name": "global",
                    "id": "", "account_name": "", "site_name": ""})
    try:
        accounts = api.get_accounts()
    except Exception as e:
        accounts = []
        cli_log(f"Could not list accounts: {e}", "error")
    for acct in _select_by_names(accounts, acct_f,
                                 key=lambda a: a.get("name", "?")):
        aname = acct.get("name", "?")
        aid = acct.get("id", "")
        if levels.get("accounts"):
            out.append({"type": "account", "path": f"{aname}/",
                        "name": aname, "id": aid,
                        "account_name": aname, "site_name": ""})
        if not (levels.get("sites") or levels.get("groups")):
            continue
        try:
            sites = api.get_sites(params={
                "accountIds": aid, "sortBy": "name", "sortOrder": "asc"})
        except Exception as e:
            sites = []
            cli_log(f"Could not list sites under {aname}: {e}", "warning")
        for site in _select_by_names(sites, site_f,
                                      key=lambda s: s.get("name", "?")):
            sname = site.get("name", "?")
            sid = site.get("id", "")
            if levels.get("sites"):
                out.append({"type": "site", "path": f"{aname}/{sname}",
                            "name": sname, "id": sid,
                            "account_name": aname, "site_name": sname})
            if not levels.get("groups"):
                continue
            try:
                groups = api.get_groups(params={
                    "siteIds": sid, "sortBy": "name", "sortOrder": "asc"})
            except Exception as e:
                groups = []
                cli_log(f"Could not list groups under {aname}/{sname}: {e}",
                        "warning")
            for g in _select_by_names(groups, group_f,
                                       key=lambda x: x.get("name", "?")):
                gname = g.get("name", "?")
                gid = g.get("id", "")
                out.append({"type": "group",
                            "path": f"{aname}/{sname}/{gname}",
                            "name": gname, "id": gid,
                            "account_name": aname, "site_name": sname})
    return out


def _explain_diff(cat: str, src: int, dst: int,
                  missing: list, extra: list) -> tuple:
    """Return (headline, why, fix) explaining a single element difference
    in language a non-expert can act on."""
    label = _cat_label(cat)
    miss_s = ", ".join(missing[:5]) + (" …" if len(missing) > 5 else "")
    extra_s = ", ".join(extra[:5]) + (" …" if len(extra) > 5 else "")
    if src and not dst:
        return ("Nothing migrated",
                f"The destination has NONE of the {src} {label} item(s) "
                f"that exist on the source. They were probably excluded "
                f"from the restore, filtered out by scope, or the restore "
                f"of this element failed.",
                "Re-run the Restore for this element at this scope, then "
                "validate again.")
    if missing and not extra:
        return ("Missing on destination",
                f"{len(missing)} {label} item(s) exist on the source but "
                f"are absent on the destination: {miss_s}.",
                "Re-run the Restore for these item(s), or confirm they were "
                "intentionally skipped.")
    if extra and not missing:
        inherit_note = ""
        if cat in ("fw-rules", "dc-rules", "nq-rules"):
            inherit_note = (" For rules, extra items are often inherited "
                            "from a parent scope (account/site) and are "
                            "expected.")
        return ("Extra on destination",
                f"The destination has {len(extra)} {label} item(s) that the "
                f"source does not: {extra_s}.{inherit_note}",
                "Usually safe — these pre-existed on the destination, were "
                "added manually, or are inherited from a parent scope. "
                "Delete them only if the destination must mirror the source "
                "exactly.")
    if missing and extra:
        return ("Items differ",
                f"{len(missing)} item(s) missing ({miss_s}) and "
                f"{len(extra)} extra ({extra_s}). The items may have been "
                f"renamed during migration, or it's a mix of failed and "
                f"pre-existing items.",
                "Compare the names, then re-run the Restore for the missing "
                "item(s).")
    # Same names but different counts (rare — duplicate names).
    return ("Count differs",
            f"Source has {src} {label} item(s), destination has {dst}, "
            f"but the names overlap — likely duplicate names on one side.",
            "Open both consoles and reconcile the duplicates manually.")


_CHOOSER_PAGE = 200
_CHOOSER_BATCH = 100


class _Choices(list):
    more = False


def _id_batches(items):
    if items is None:
        return [""]
    ids = [str(it.get("id")) for it in items if it.get("id")]
    return [",".join(ids[i:i + _CHOOSER_BATCH])
            for i in range(0, len(ids), _CHOOSER_BATCH)]


def _places_text(spots, where):
    if len(spots) > 1:
        extra = f" +{len(spots) - 3} more" if len(spots) > 3 else ""
        return f"in {len(spots)} {where}: {', '.join(spots[:3])}{extra}"
    return spots[0] if spots else ""


def _distinct_choices(items, place, where):
    seen = {}
    for item in items:
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        _first, spots = seen.setdefault(_norm_name(name), (name, []))
        spot = place(item)
        if spot and spot not in spots:
            spots.append(spot)
    rows = [(name, _places_text(spots, where)) for name, spots in seen.values()]
    return sorted(rows, key=lambda row: _norm_name(row[0]))


def _site_label(site):
    name = site.get("name") or "?"
    account = site.get("accountName")
    return f"{account} / {name}" if account else name


def _site_labels(api, groups, sites=None):
    known = {str(s.get("id", "")): s for s in sites or []}
    unknown = sorted({str(g.get("siteId")) for g in groups
                      if g.get("siteId")} - set(known))
    for i in range(0, len(unknown), _CHOOSER_BATCH):
        try:
            found = api.get_sites(params={
                "siteIds": ",".join(unknown[i:i + _CHOOSER_BATCH])}) or []
        except Exception:
            break
        for s in found:
            known[str(s.get("id", ""))] = s
    if len({s.get("accountName") for s in known.values()}) > 1:
        return {sid: _site_label(s) for sid, s in known.items()}
    return {sid: s.get("name") or "?" for sid, s in known.items()}


def _chooser_accounts(api, account, acct_id=""):
    if acct_id:
        try:
            hit = api.get_account_by_id(acct_id)
        except Exception:
            hit = None
        if hit:
            return [hit]
    names = _split_scope_names(account)
    if not names:
        return None
    found = {}
    for name in names:
        for acct in api.search_accounts(name, _CHOOSER_PAGE) or []:
            found.setdefault(str(acct.get("id", "")), acct)
    picked = _select_by_names(list(found.values()), account,
                              key=lambda a: a.get("name", ""))
    if not picked:
        raise ValueError(f"no account on this console matches "
                         f"'{account.strip()}' — fix or clear the Account "
                         f"Name field first")
    return picked


def _chooser_sites(api, site, accounts):
    names = _split_scope_names(site)
    if not names:
        return None
    found = {}
    for batch in _id_batches(accounts):
        for name in names:
            for s in api.search_sites(name, batch, _CHOOSER_PAGE,
                                      states="active") or []:
                found.setdefault(str(s.get("id", "")), s)
    picked = _select_by_names(list(found.values()), site,
                              key=lambda s: s.get("name", ""))
    if not picked:
        where = "" if accounts is None else " in the chosen account(s)"
        raise ValueError(f"no active site{where} matches '{site.strip()}' — "
                         f"fix or clear the Site Name field first")
    return picked


def _scope_chooser(api, kind, account="", site="", acct_id=""):
    lock = threading.Lock()
    scope = {}
    spelling = {}

    def resolve():
        with lock:
            if not scope:
                accounts = (None if kind == "account"
                            else _chooser_accounts(api, account, acct_id))
                sites = (_chooser_sites(api, site, accounts)
                         if kind == "group" else None)
                scope.update(accounts=accounts, sites=sites)
            return scope

    def fetch(query, limit):
        got = resolve()
        raw, more = [], False
        if kind == "account":
            raw = list(api.search_accounts(query, limit) or [])
            more = len(raw) >= limit
            rows = _distinct_choices(
                raw, lambda a: f"id {a.get('id', '?')}", "accounts")
        elif kind == "site":
            for batch in _id_batches(got["accounts"]):
                page = list(api.search_sites(query, batch, _CHOOSER_PAGE,
                                             states="active") or [])
                more = more or len(page) >= _CHOOSER_PAGE
                raw += page
            rows = _distinct_choices(
                raw, lambda s: s.get("accountName") or "", "accounts")
        else:
            owners, key = ((got["sites"], "siteIds")
                           if got["sites"] is not None
                           else (got["accounts"], "accountIds"))
            for batch in _id_batches(owners):
                params = {"sortBy": "name", "sortOrder": "asc"}
                if query:
                    params["query"] = query
                if batch:
                    params[key] = batch
                page = list(api.get_groups(params=params, limit=_CHOOSER_PAGE,
                                           max_items=_CHOOSER_PAGE) or [])
                more = more or len(page) >= _CHOOSER_PAGE
                raw += page
            where = _site_labels(api, raw, got["sites"])
            rows = _distinct_choices(
                raw, lambda g: where.get(str(g.get("siteId"))) or "", "sites")
        out = _Choices()
        for name, detail in rows[:limit]:
            spelling[_norm_name(name)] = name
            out.append((_norm_name(name), name, detail))
        out.more = more
        return out

    return fetch, spelling


def _chooser_note(kind, account="", site=""):
    if kind == "account":
        return ("Only the ticked accounts are backed up. Tick none to back "
                "up every account.")
    if kind == "site":
        if account:
            return ("Active sites in the account(s) named above. One name "
                    "stands for that site in each of them. Tick none to back "
                    "up every site.")
        return ("Active sites from every account — choose the account first "
                "to narrow the list. Tick none to back up every site.")
    if site:
        return ("Groups in the site(s) named above. One name stands for that "
                "group in each of them. Tick none to back up every group.")
    if account:
        return ("Groups in every site of the account(s) named above — choose "
                "the sites first to narrow the list. Tick none to back up "
                "every group.")
    return ("Groups from the whole console — choose the account and sites "
            "first to narrow the list. Tick none to back up every group.")


# ═══════════════════════════════════════════════════════════════════════
#  Backup Page
# ═══════════════════════════════════════════════════════════════════════

class BackupPage(ctk.CTkFrame):
    def __init__(self, master, app, **kw):
        super().__init__(master, fg_color="transparent", **kw)
        self.app = app
        self.grid_columnconfigure(0, weight=1)

        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=20, pady=(20, 2))
        ctk.CTkLabel(hdr, text="Backup from",
                     font=(UI_FONT, 22, "bold")).pack(side="left")
        self._console_var = ctk.StringVar(value="SOURCE")
        ctk.CTkOptionMenu(hdr, values=["SOURCE", "DESTINATION"],
                          variable=self._console_var, width=160, height=32,
                          font=(UI_FONT, 14, "bold"),
                          command=lambda _: self._update_indicator()).pack(
            side="left", padx=(8, 0))
        self._indicator = ctk.CTkLabel(hdr, text="",
                                       font=(UI_FONT, 11),
                                       text_color=GREEN)
        self._indicator.pack(side="left", padx=(12, 0))
        ctk.CTkLabel(self,
                     text="Reads accounts → sites → groups and saves config to a JSON file.",
                     font=(UI_FONT, 13), text_color=TEXT_MUTED).grid(
            row=1, column=0, sticky="w", padx=20, pady=(0, 12))

        # options card
        opts = ctk.CTkFrame(self, fg_color=CARD, corner_radius=12)
        opts.grid(row=2, column=0, sticky="ew", padx=20, pady=4)
        opts.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(opts, text="Levels:",
                     font=(UI_FONT, 13)).grid(
            row=0, column=0, padx=12, pady=8, sticky="w")
        lv_frame = ctk.CTkFrame(opts, fg_color="transparent")
        lv_frame.grid(row=0, column=1, padx=12, pady=8, sticky="w")
        self.level_vars = {}
        for lv in ["global", "accounts", "sites", "groups"]:
            var = ctk.BooleanVar(value=(lv != "global"))
            ctk.CTkCheckBox(lv_frame, text=lv.capitalize(), variable=var,
                            font=(UI_FONT, 12)).pack(side="left", padx=8)
            self.level_vars[lv] = var
        self.level_vars["global"].trace_add(
            "write", lambda *a: self._toggle_global_mode())

        # scope filters (hidden when Global is checked)
        self._scope_widgets = []
        self._choose_btns = {}
        for row_i, (lbl_text, ph, attr, kind) in enumerate([
            ("Account Name:", "(blank = all accounts)", "acct_filter",
             "account"),
            ("Site Name:", "(blank = all sites)", "site_filter", "site"),
            ("Group Name:", "(blank = all groups)", "group_filter", "group"),
        ], start=1):
            lbl = ctk.CTkLabel(opts, text=lbl_text,
                               font=(UI_FONT, 13))
            lbl.grid(row=row_i, column=0, padx=12, pady=6, sticky="w")
            entry = ctk.CTkEntry(opts, placeholder_text=ph, height=32)
            entry.grid(row=row_i, column=1, padx=(12, 6), pady=6, sticky="ew")
            setattr(self, attr, entry)
            btn = _ghost_button(opts, "Choose…",
                                lambda k=kind: self._choose_scope(k),
                                width=84, height=32)
            btn.grid(row=row_i, column=2, padx=(0, 12), pady=6)
            _ToolTip(btn, f"Tick the {kind}s to back up from the list on the "
                          f"console — or type several names, comma-separated.")
            self._choose_btns[kind] = btn
            self._scope_widgets.extend([lbl, entry, btn])

        self._elem_hdr, self.elem_vars = _build_elements_section(
            opts, row=4, title="Backup Elements")
        self._scope_widgets.append(self._elem_hdr)

        # buttons
        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.grid(row=3, column=0, sticky="ew", padx=20, pady=8)
        self._start_btn = ctk.CTkButton(
            btn_row, text="▶ Start Backup", height=38,
            fg_color=GREEN, hover_color=GREEN_HOVER,
            font=(UI_FONT, 14, "bold"),
            command=self._start)
        self._start_btn.pack(side="left", padx=(0, 4))
        self._stop_btn = ctk.CTkButton(
            btn_row, text="■ Stop", height=38, width=80,
            fg_color=ACCENT, hover_color=ACCENT_HOVER,
            font=(UI_FONT, 13, "bold"),
            command=self._stop, state="disabled")
        self._stop_btn.pack(side="left", padx=(0, 8))
        ctk.CTkButton(btn_row, text="Export Log", height=38,
                      fg_color=BRAND,
                      command=self._export).pack(side="left", padx=(0, 4))
        ctk.CTkButton(btn_row, text="📜 History", height=38,
                      fg_color=BRAND, hover_color=BRAND_HOVER,
                      command=self._show_history).pack(side="left", padx=(0, 4))
        self._star_btn = ctk.CTkButton(
            btn_row, text="⭐ STAR → Excel", height=38, width=150,
            fg_color=BRAND, hover_color=BRAND_HOVER,
            command=self._export_star_rules)
        self._star_btn.pack(side="left", padx=(0, 2))
        _help_btn(btn_row,
                  "Export every STAR custom detection rule from the selected "
                  "console straight to a detailed Excel workbook — all fields, "
                  "colour-coded by scope / status / severity, with a summary "
                  "sheet and filters already switched on.\n\n"
                  "Honours the Account Name / Site Name filters above. No "
                  "backup needed — it reads the console live."
                  ).pack(side="left", padx=(0, 4))

        # ── Scheduled (unattended) backups — fires while the app is open ──
        ctk.CTkLabel(btn_row, text="⏰", font=(UI_FONT, 14)).pack(
            side="left", padx=(8, 0))
        self._sched_var = ctk.StringVar(value="Off")
        self._sched_menu = ctk.CTkOptionMenu(
            btn_row, variable=self._sched_var, width=120, height=38,
            values=["Off", "Hourly", "Every 6h", "Every 12h", "Daily"],
            command=lambda _v: self._on_schedule_change())
        self._sched_menu.pack(side="left", padx=(2, 4))
        _help_btn(btn_row,
                  "Run this backup automatically on a cadence (while the app "
                  "is open) using the current console + scope + element "
                  "selection. Files land in ~/.s1-command-center/"
                  "scheduled-backups/. For true unattended backups when the "
                  "app is closed, use an OS scheduler."
                  ).pack(side="left", padx=(0, 4))

        # ── Migration profiles (reusable scope + element selections) ──
        prof_box = ctk.CTkFrame(btn_row, fg_color="transparent")
        prof_box.pack(side="right")
        ctk.CTkLabel(prof_box, text="Profile:",
                     font=(UI_FONT, 12)).pack(side="left", padx=(0, 4))
        self._profile_var = ctk.StringVar(value="—")
        self._profile_menu = ctk.CTkOptionMenu(
            prof_box, variable=self._profile_var, width=150, height=32,
            values=["—"], font=(UI_FONT, 12))
        self._profile_menu.pack(side="left", padx=2)
        ctk.CTkButton(prof_box, text="Load", height=32, width=56,
                      fg_color=BRAND, hover_color=BRAND_HOVER,
                      command=self._load_profile).pack(side="left", padx=2)
        ctk.CTkButton(prof_box, text="Save", height=32, width=56,
                      fg_color=BRAND, hover_color=BRAND_HOVER,
                      command=self._save_profile).pack(side="left", padx=2)
        ctk.CTkButton(prof_box, text="🗑", height=32, width=36,
                      fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      command=self._delete_profile).pack(side="left", padx=2)

        self.progress = ctk.CTkProgressBar(btn_row, width=200)
        self.progress.pack(side="left", padx=8)
        self.progress.set(0)
        self._timer_lbl = ctk.CTkLabel(btn_row, text="",
                                        font=(MONO_FONT, 12),
                                        text_color=TEXT_MUTED)
        self._timer_lbl.pack(side="left", padx=(8, 0))
        self._status_lbl = ctk.CTkLabel(btn_row, text="",
                                         font=(UI_FONT, 12, "bold"),
                                         text_color=TEXT_MUTED)
        self._status_lbl.pack(side="left", padx=(8, 0))

        # progress table
        self.grid_rowconfigure(4, weight=1)
        self.ptable = ProgressTable(
            self, height=300,
            empty_text="Progress shows here, site by site, once the backup "
                       "starts.")
        self.ptable.grid(row=4, column=0, sticky="nsew", padx=20, pady=(4, 12))

        self.log = _ConsoleProxy(self.app)
        self._timer_running = False
        self._timer_start = 0.0
        self._operation_log = []
        self._cancelled = False
        self._skip_element = False
        self._acct_id = ""  # set by JiraPage._load_ticket for ID-based validation
        self._sched_after_id = None
        self._refresh_profiles()
        self._load_schedule()

    def _show_history(self):
        """Print recent tool operations (audit history) to the console log."""
        entries = self.app.audit.recent(limit=25)
        if not entries:
            cli_log("No operation history yet.", "info")
            return
        cli_log(f"📜 Operation history (last {len(entries)}):", "cmd")
        for e in entries:
            when = (e.get("when") or "")[:19].replace("T", " ")
            action = (e.get("action") or "?").upper()
            extra = " ".join(
                f"{k}={v}" for k, v in e.items()
                if k not in ("when", "action") and v not in (None, ""))
            cli_log(f"  {when}  {action:<9} {extra}", "info")

    # ── Scheduled backups ─────────────────────────────────────────────────
    _SCHED_MINUTES = {"Off": 0, "Hourly": 60, "Every 6h": 360,
                      "Every 12h": 720, "Daily": 1440}

    def _schedule_file(self):
        d = os.path.join(os.path.expanduser("~"), ".s1-command-center")
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, "schedule.json")

    def _load_schedule(self):
        try:
            with open(self._schedule_file(), encoding="utf-8") as f:
                val = (json.load(f) or {}).get("interval", "Off")
            if val in self._SCHED_MINUTES:
                self._sched_var.set(val)
                self._arm_schedule()
        except Exception:
            pass

    def _on_schedule_change(self):
        try:
            with open(self._schedule_file(), "w", encoding="utf-8") as f:
                json.dump({"interval": self._sched_var.get()}, f)
        except Exception:
            pass
        self._arm_schedule()
        choice = self._sched_var.get()
        cli_log(f"⏰ Scheduled backup: {choice}"
                + ("" if choice == "Off" else " (while the app is open)"),
                "info")

    def _arm_schedule(self):
        # Cancel any pending tick, then (re)arm if enabled.
        old = getattr(self, "_sched_after_id", None)
        if old is not None:
            try:
                self.after_cancel(old)
            except Exception:
                pass
            self._sched_after_id = None
        minutes = self._SCHED_MINUTES.get(self._sched_var.get(), 0)
        if minutes > 0:
            self._sched_after_id = self.after(
                minutes * 60 * 1000, self._scheduled_tick)

    def _scheduled_tick(self):
        self._sched_after_id = None
        try:
            self._run_scheduled_backup()
        finally:
            self._arm_schedule()  # re-arm for the next interval

    def _run_scheduled_backup(self):
        if self._timer_running:
            cli_log("⏰ Scheduled backup skipped — a backup is already "
                    "running.", "warning")
            return
        api = self.app.source_api
        if not api:
            cli_log("⏰ Scheduled backup skipped — SOURCE not connected.",
                    "warning")
            return
        levels = {k: v.get() for k, v in self.level_vars.items()}
        elements = [k for k, v in self.elem_vars.items() if v.get()]
        if not elements:
            cli_log("⏰ Scheduled backup skipped — no elements selected.",
                    "warning")
            return
        filters = {
            "account": self.acct_filter.get().strip(),
            "site": self.site_filter.get().strip(),
            "group": self.group_filter.get().strip(),
        }
        warning = _account_scope_warning(levels, filters,
                                         "this scheduled backup also reads")
        if warning:
            cli_log(f"⏰ {warning}", "warning")
        folder = os.path.join(os.path.expanduser("~"), ".s1-command-center",
                              "scheduled-backups")
        os.makedirs(folder, exist_ok=True)
        host = (getattr(api, "base_url", "src") or "src")
        host = host.replace("https://", "").replace("http://", "").split("/")[0]
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        path = os.path.join(folder, f"scheduled-{host}-{ts}.json")
        import time as _time
        self.ptable.clear()
        self._operation_log = []
        self._cancelled = False
        self.progress.set(0)
        self._timer_start = _time.time()
        self._timer_running = True
        self._tick_timer()
        self._set_ui_running(True)
        cli_log(f"⏰ Scheduled backup starting → {os.path.basename(path)}",
                "cmd")

        def do():
            return self._run_backup(api, levels, elements, filters)

        def done(backup_data):
            self._timer_running = False
            self._set_ui_running(False)
            try:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(backup_data, f, indent=2, default=str)
                os.chmod(path, 0o600)
            except Exception as e:
                cli_log(f"⏰ Scheduled backup save failed: {e}", "error")
                return
            self.progress.set(1)
            cli_log(f"⏰ Scheduled backup saved → {os.path.basename(path)} "
                    f"({len(backup_data)} nodes)", "success")
            self.app.log_audit(
                "scheduled_backup", url=getattr(api, "base_url", ""),
                nodes=len(backup_data), elements=len(elements),
                file=os.path.basename(path))
            # Retention: keep the newest 20 scheduled backups, prune the rest.
            try:
                from migtools import select_backups_to_prune
                entries = [
                    (os.path.join(folder, f), os.path.getmtime(
                        os.path.join(folder, f)))
                    for f in os.listdir(folder)
                    if f.startswith("scheduled-") and f.endswith(".json")]
                for old in select_backups_to_prune(entries, keep_last=20):
                    os.remove(old)
                    cli_log(f"⏰ Pruned old scheduled backup "
                            f"{os.path.basename(old)}", "info")
            except Exception as _e:
                cli_log(f"⏰ Retention prune skipped: {_e}", "warning")

        def fail(e):
            self._timer_running = False
            self._set_ui_running(False)
            cli_log(f"⏰ Scheduled backup failed: {e}", "error")

        run_async(self, do, done, fail)

    # ── Migration profiles ────────────────────────────────────────────────
    def _refresh_profiles(self, select: str = None):
        names = self.app.profiles.names()
        self._profile_menu.configure(values=names or ["—"])
        if select and select in names:
            self._profile_var.set(select)
        elif self._profile_var.get() not in names:
            self._profile_var.set(names[0] if names else "—")

    def _current_selection(self):
        """Snapshot the current scope + element choices for a profile."""
        levels = {k: v.get() for k, v in self.level_vars.items()}
        elements = [k for k, v in self.elem_vars.items() if v.get()]
        filters = {
            "account": self.acct_filter.get().strip(),
            "site": self.site_filter.get().strip(),
            "group": self.group_filter.get().strip(),
        }
        return levels, elements, filters

    def _save_profile(self):
        dlg = ctk.CTkInputDialog(
            text="Profile name (re-saving an existing name overwrites it):",
            title="Save Migration Profile")
        name = (dlg.get_input() or "").strip()
        if not name:
            return
        levels, elements, filters = self._current_selection()
        if not elements:
            messagebox.showwarning(
                "Nothing selected",
                "Select at least one element before saving a profile.")
            return
        self.app.profiles.upsert(
            name, elements=elements, levels=levels, filters=filters,
            created_at=datetime.now(timezone.utc).isoformat())
        self._refresh_profiles(select=name)
        cli_log(f"Saved migration profile '{name}' "
                f"({len(elements)} element(s)).", "success")

    def _load_profile(self):
        name = self._profile_var.get()
        prof = self.app.profiles.get(name) if name and name != "—" else None
        if not prof:
            cli_log("No profile selected to load.", "warning")
            return
        # Levels (default missing keys to False).
        for k, var in self.level_vars.items():
            var.set(bool(prof.levels.get(k, False)))
        # Filters.
        for attr, key in (("acct_filter", "account"),
                          ("site_filter", "site"),
                          ("group_filter", "group")):
            entry = getattr(self, attr)
            entry.delete(0, "end")
            entry.insert(0, prof.filters.get(key, "") or "")
        # Elements — tick exactly the profile's set.
        wanted = set(prof.elements or [])
        for k, var in self.elem_vars.items():
            var.set(k in wanted)
        # Refresh the collapsible header count + global show/hide state.
        self._toggle_global_mode()
        cli_log(f"Loaded migration profile '{name}' "
                f"({len(wanted)} element(s)).", "success")

    def _delete_profile(self):
        name = self._profile_var.get()
        if not name or name == "—":
            return
        if not messagebox.askyesno(
                "Delete Profile", f"Delete migration profile '{name}'?"):
            return
        self.app.profiles.remove(name)
        self._refresh_profiles()
        cli_log(f"Deleted migration profile '{name}'.", "info")

    def _tick_timer(self):
        if not self._timer_running:
            return
        import time
        elapsed = time.time() - self._timer_start
        m, s = divmod(int(elapsed), 60)
        self._timer_lbl.configure(text=f"{m:02d}:{s:02d}")
        self.after(500, self._tick_timer)

    def _toggle_global_mode(self):
        """When Global is checked, hide scope filters and elements
        (will backup everything). When unchecked, show them."""
        is_global = self.level_vars["global"].get()
        for w in self._scope_widgets:
            if is_global:
                w.grid_remove()
            else:
                w.grid()

    def _choose_scope(self, kind):
        console = self._console_var.get()
        api = self.app.source_api if console == "SOURCE" else self.app.dest_api
        if not api:
            messagebox.showwarning(
                "Not connected",
                f"Connect the {console} console on the Connections page "
                f"first — the {kind} names come from it.")
            return
        entry = {"account": self.acct_filter, "site": self.site_filter,
                 "group": self.group_filter}[kind]
        typed = {_norm_name(n): n for n in _split_scope_names(entry.get())}
        account = self.acct_filter.get().strip()
        site = self.site_filter.get().strip()
        acct_id = (getattr(self, "_acct_id", "") or "").strip()
        fetch, spelling = _scope_chooser(api, kind, account=account,
                                         site=site, acct_id=acct_id)
        from agent_migrator import _ChoiceDialog
        picked = _ChoiceDialog(
            self, f"{kind.capitalize()}s to back up", fetch,
            chosen=list(typed), noun=kind,
            source=f"the {console.lower()} console",
            note=_chooser_note(kind, account or acct_id, site)).ask()
        if picked is None:
            return
        names = [spelling.get(k) or typed.get(k) or k for k in picked]
        entry.delete(0, "end")
        if names:
            entry.insert(0, _join_scope_names(names))
        if (kind == "account" and acct_id
                and {_norm_name(n) for n in names} != set(typed)):
            self._acct_id = ""
        cli_log(f"Backup {kind}s: {', '.join(names) or 'all'}", "info")

    def _update_indicator(self):
        choice = self._console_var.get()
        if choice == "SOURCE":
            ctx = self.app.cfg.get_by_role("source")
            color = GREEN
            self.app.set_active_console("source")
        else:
            ctx = self.app.cfg.get_by_role("destination")
            color = ACCENT
            self.app.set_active_console("destination")
        if ctx:
            self._indicator.configure(
                text=f"▶ {ctx.name}  ({ctx.display_url})", text_color=color)
        else:
            self._indicator.configure(
                text=f"▶ {choice} — not connected", text_color=TEXT_MUTED)

    def on_show(self):
        self._update_indicator()

    def _get_backup_api(self):
        """Return the API for the selected console, with a warning if non-default."""
        choice = self._console_var.get()
        if choice == "SOURCE":
            api = self.app.source_api
            if not api:
                cli_log("No SOURCE console connected.", "error")
                return None
            return api
        else:
            api = self.app.dest_api
            if not api:
                cli_log("No DESTINATION console connected.", "error")
                return None
            if not messagebox.askyesno(
                    "Non-standard direction",
                    "You are about to BACKUP from the DESTINATION console.\n"
                    "Normally backups are taken from SOURCE.\n\n"
                    "Are you sure you want to continue?"):
                return None
            return api

    def _stop(self):
        self._cancelled = True
        self._stop_btn.configure(state="disabled")
        self._status_lbl.configure(text="Stopping…", text_color=WARN)
        cli_log("Backup stop requested — finishing current node…", "warning")

    def _set_ui_running(self, running: bool):
        # Lock the rest of the app while a backup runs — only Stop (and the
        # OUTPUT drawer) stay clickable, so nothing disturbs the running job.
        self.app.set_busy(running, allow=(self._start_btn, self._stop_btn))
        if running:
            self._start_btn.configure(state="disabled")
            self._stop_btn.configure(state="normal")
            self._status_lbl.configure(text="Backup running…",
                                        text_color=INFO)
        else:
            self._start_btn.configure(state="normal")
            self._stop_btn.configure(state="disabled")

    def _start(self):
        api = self._get_backup_api()
        if not api:
            return

        levels = {k: v.get() for k, v in self.level_vars.items()}
        if levels.get("global"):
            if not messagebox.askyesno(
                    "⚠️ Global Backup",
                    "Global is checked — this will backup the ENTIRE console's "
                    "global-level configuration.\n\n"
                    "Are you sure you want to include Global?"):
                return
        warning = _account_scope_warning(
            levels, {"site": self.site_filter.get(),
                     "group": self.group_filter.get()},
            "this backup also reads")
        if warning and not messagebox.askyesno(
                "⚠️ Whole account included",
                f"{warning}\n\nUntick Accounts to back up only the "
                "site(s).\n\nInclude the whole account?", icon="warning"):
            return

        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            title="Save backup as",
            initialfile=f"s1-backup-{datetime.now():%Y%m%d-%H%M}.json")
        if not path:
            return

        elements = [k for k, v in self.elem_vars.items() if v.get()]
        filters = {
            "account": self.acct_filter.get().strip(),
            "site": self.site_filter.get().strip(),
            "group": self.group_filter.get().strip(),
        }
        import time as _time
        self.ptable.clear()
        self._operation_log = []
        self._cancelled = False
        self.progress.set(0)
        self._timer_start = _time.time()
        self._timer_running = True
        self._tick_timer()
        self._set_ui_running(True)
        cli_log(f"Starting backup from {self._console_var.get()} console…", "cmd")

        def do():
            return self._run_backup(api, levels, elements, filters)

        def done(backup_data):
            import time as _t
            self._timer_running = False
            self._set_ui_running(False)
            elapsed = _t.time() - self._timer_start
            m, s = divmod(int(elapsed), 60)
            if self._cancelled:
                self._timer_lbl.configure(
                    text=f"⊘ {m:02d}:{s:02d}", text_color=WARN)
                self._status_lbl.configure(
                    text=f"Stopped — {len(backup_data)} nodes saved",
                    text_color=WARN)
            elif len(backup_data) == 0:
                self._timer_lbl.configure(
                    text=f"⚠ {m:02d}:{s:02d}", text_color=WARN)
                self._status_lbl.configure(
                    text="0 nodes — check connection & filters",
                    text_color=WARN)
            else:
                self._timer_lbl.configure(
                    text=f"✓ {m:02d}:{s:02d}", text_color=GREEN)
                self._status_lbl.configure(
                    text=f"Done — {len(backup_data)} nodes",
                    text_color=GREEN)
            if len(backup_data) == 0:
                self.progress.set(0)
                cli_log("Backup returned 0 nodes — nothing was saved. "
                        "Check your connection and filters.", "warning")
                return
            with open(path, "w", encoding="utf-8") as f:
                json.dump(backup_data, f, indent=2, default=str)
            # Backup contains sensitive config (SSO/SMTP/Syslog/AD) — restrict it.
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
            self.app._last_backup_path = path  # share with Restore page
            self.app._last_backup_url = getattr(api, "base_url", "")
            self._operation_log.append(
                f"Backup saved to {path} ({len(backup_data)} nodes, "
                f"{m}m {s}s)")
            self.progress.set(1)
            self.app.set_status(f"Backup complete → {path}")
            cli_log(f"Backup: {len(backup_data)} nodes in {m}m {s}s → {os.path.basename(path)}", "success")
            self.app.log_audit(
                "backup", console=self._console_var.get(),
                url=getattr(api, "base_url", ""), nodes=len(backup_data),
                elements=len(elements), file=os.path.basename(path))

        def fail(e):
            self._timer_running = False
            self._set_ui_running(False)
            self._timer_lbl.configure(text="✗ failed", text_color=ACCENT)
            self._status_lbl.configure(text=f"Error: {str(e)[:40]}",
                                        text_color=ACCENT)
            cli_log(f"Backup failed: {e}", "error")
            self.progress.set(0)

        run_async(self, do, done, fail)

    def _run_backup(self, api, levels, elements, filters):
        # ── verify connection first ──
        try:
            me = api.get_my_user()
        except S1APIError as e:
            if e.status_code == 401:
                raise S1APIError("Connection refused — invalid or expired API token.", 401)
            short = e.message[:80] if len(e.message) > 80 else e.message
            raise S1APIError(f"Cannot reach console — {short}", e.status_code)
        except Exception:
            raise S1APIError(f"Cannot reach console — connection refused. Check URL and token.")

        nodes = []
        run_t0 = datetime.now(timezone.utc)
        failed_nodes = []
        acct_f    = filters.get("account", "")
        site_f    = filters.get("site", "")
        group_f   = filters.get("group", "")
        acct_id_f = getattr(self, "_acct_id", "").strip()
        pt = self.ptable

        def ui(fn):
            self.after(0, fn)

        def _acct_selected(acct):
            return str(acct.get("id", "")) in _selected_acct_ids

        def _make_summary(results):
            """Build compact summary from _read_node results."""
            parts = []
            for name, val in results:
                if val == 0 or (isinstance(val, str)
                                and val.startswith(("n/a", "ERR"))):
                    continue
                elif val == "ok":
                    parts.append(name)
                elif isinstance(val, int) and val > 0:
                    parts.append(f"{name}:{val}")
            return ", ".join(parts) if parts else "empty"

        def _backup_node(nid, scope_type, scope_id, scope):
            """Backup a single node, update table."""
            ui(lambda: pt.set_running(nid))
            data = self._read_node(api, scope_type, scope_id, scope,
                                   elements, lambda msg: None)
            # build summary from last _read_node results
            summary = _make_summary(self._last_results)
            ui(lambda: pt.set_done(nid, summary))
            return data

        # ── global ──
        if levels.get("global"):
            nid = "global"
            ui(lambda: pt.add_node(nid, "/", "global"))
            ui(lambda: pt.set_running(nid))
            scope = _scope("global", "")
            node = {"path": "/", "type": "global", "systemConfig": {},
                    "data": self._read_node(api, "global", "", scope,
                                            elements, lambda m: None)}
            summary = _make_summary(self._last_results)
            node["backupResults"] = dict(self._last_results)
            ui(lambda: pt.set_done(nid, summary))
            try:
                user_info = api.get_my_user()
                sys_info = {}
                try: sys_info = api.get_system_info()
                except Exception: pass
                node["backupMetadata"] = {
                    "backupVersion": "gui-1.0",
                    "systemInformation": sys_info,
                    "url": api.base_url,
                    "scope": {"filters": filters, "levels": levels},
                    "start": datetime.now(timezone.utc).isoformat(),
                    "runByUser": user_info,
                    "restoreToContext": "",
                }
            except Exception as e:
                cli_log(f"Backup metadata (user/system info) unavailable: {e}",
                        "warning")
            nodes.append(node)

        # ── discover structure ──
        accounts = api.get_accounts()
        id_match = []
        if acct_id_f:
            id_match = [a for a in accounts if str(a.get("id", "")) == acct_id_f]
            if not id_match:
                cli_log(f"⚠ Backup account ID {acct_id_f} not found — "
                        f"falling back to Account Name filter", "warning")
            else:
                cli_log(f"  ✓ Backup: account ID {acct_id_f} → "
                        f"'{id_match[0].get('name')}' confirmed", "success")
        acct_miss = []
        if id_match:
            _selected_acct_ids = {str(a.get("id", "")) for a in id_match}
        else:
            acct_ok, acct_miss = _name_filter(
                [a.get("name", "") for a in accounts], acct_f)
            _selected_acct_ids = {str(a.get("id", "")) for a in accounts
                                  if acct_ok(a.get("name", ""))}
        matched_accounts = [a for a in accounts if _acct_selected(a)]
        if acct_f and not matched_accounts:
            names = ", ".join(str(a.get("name", "?")) for a in accounts[:10])
            more = f" (+{len(accounts) - 10} more)" if len(accounts) > 10 else ""
            cli_log(f"No source account matched '{filters.get('account', '')}' "
                    f"on {api.base_url}. Visible API accounts: {names}{more}. "
                    f"Check the selected SOURCE connection and token scope.",
                    "warning")

        def _list_sites(aid):
            try:
                sites = api.get_sites(params={
                    "accountIds": aid, "states": "active",
                    "sortBy": "name", "sortOrder": "asc"})
                if not sites:
                    sites = api.get_sites(params={
                        "accountIds": aid,
                        "sortBy": "name", "sortOrder": "asc"})
            except Exception:
                sites = []
            return sites

        def _list_groups(sid):
            try:
                return api.get_groups(params={
                    "siteIds": sid, "sortBy": "name",
                    "sortOrder": "asc"})
            except Exception:
                return []

        tree = [(a, _list_sites(a.get("id", ""))) for a in matched_accounts]
        site_ok, site_miss = _name_filter(
            [s.get("name", "") for _a, sites in tree for s in sites], site_f)
        tree = [(a, [(s, _list_groups(s.get("id", ""))) for s in sites
                     if site_ok(s.get("name", ""))])
                for a, sites in tree]
        group_ok, group_miss = _name_filter(
            [g.get("name", "") for _a, sites in tree
             for _s, groups in sites for g in groups], group_f)
        for level, missing, looked in (
                ("Account", acct_miss, matched_accounts),
                ("Site", site_miss, matched_accounts),
                ("Group", group_miss, any(sites for _a, sites in tree))):
            if missing and looked:
                cli_log(f"No {level.lower()} matched "
                        f"{', '.join(repr(m) for m in missing)} on "
                        f"{api.base_url} — check the {level} Name field.",
                        "warning")

        # ── add all rows as pending first ──
        row_map = []  # (nid, type, path, obj, scope_id)
        idx = 0
        for acct, sites in tree:
            aname = acct.get("name", "?")
            aid = acct.get("id", "")
            nid = f"acct-{aid}"
            ui(lambda n=nid, p=f"{aname}/": pt.add_node(n, p, "account"))
            row_map.append((nid, "account", f"{aname}/", acct, aid))

            for site, groups in sites:
                sname = site.get("name", "?")
                sid = site.get("id", "")
                nid = f"site-{sid}"
                sp = f"{aname}/{sname}"
                ui(lambda n=nid, p=sp: pt.add_node(n, p, "site"))
                row_map.append((nid, "site", sp, site, sid))

                # Enrich dynamic-group payloads with the saved filter's
                # NAME (resolved from the source console) so restore can
                # map it to the destination filter by name. Some S1
                # versions don't include `filterName` in /groups responses.
                _src_filter_name_by_id: dict = {}
                for grp in (g for g in groups
                            if group_ok(g.get("name", ""))):
                    gname = grp.get("name", "?")
                    gid = grp.get("id", "")
                    fid = (grp.get("filterId")
                           or (grp.get("filter") or {}).get("id"))
                    if fid and not grp.get("filterName"):
                        fname = _src_filter_name_by_id.get(str(fid))
                        if fname is None:
                            try:
                                hits = api.get_saved_filters(
                                    {"ids": str(fid)})
                                fname = (hits[0].get("name")
                                         if hits else "")
                            except Exception:
                                fname = ""
                            _src_filter_name_by_id[str(fid)] = fname or ""
                        if fname:
                            grp["filterName"] = fname
                    nid = f"grp-{gid}"
                    gp = f"{aname}/{sname}/{gname}"
                    ui(lambda n=nid, p=gp: pt.add_node(n, p, "group"))
                    row_map.append((nid, "group", gp, grp, gid))

        # ── process each node ──
        import time as _time
        _time.sleep(0.1)  # let UI render pending rows
        for i, (nid, ntype, npath, obj, sid) in enumerate(row_map):
            # check for cancellation
            if self._cancelled:
                for j in range(i, len(row_map)):
                    ui(lambda n=row_map[j][0]: pt.set_skipped(n, "cancelled"))
                self._operation_log.append("— Backup cancelled by user —")
                break

            ui(lambda v=(i+1)/max(len(row_map), 1):
               self.progress.set(v * 0.95))

            level_map = {"account": "accounts", "site": "sites",
                         "group": "groups"}
            if not levels.get(level_map.get(ntype, "")):
                ui(lambda n=nid: pt.set_skipped(n, "level unchecked"))
                continue

            ui(lambda n=nid: pt.set_running(n))
            scope = _scope(ntype, sid)
            try:
                data = self._read_node(api, ntype, sid, scope,
                                       elements, lambda m: None)
                summary = _make_summary(self._last_results)
                pol = data.get("policy", {})
                broken = pol.get("inheritedFrom") is None if pol else False
                node_dict = {"path": npath, "type": ntype,
                             ntype: obj,
                             "policyInheritanceBroken": broken,
                             "data": data,
                             "backupResults": dict(self._last_results)}
                nodes.append(node_dict)
                ui(lambda n=nid, s=summary: pt.set_done(n, s))
                # detailed log
                self._operation_log.append(
                    f"[{ntype.upper()}] {npath} — {summary}")
                for rname, rval in self._last_results:
                    self._operation_log.append(
                        f"  {rname}: {rval}")
                if data.get("consoleUsersTotal"):
                    self._operation_log.append(
                        f"  ⚠ users: {len(data.get('consoleUsers') or []):,} "
                        f"of {data['consoleUsersTotal']:,}, capped — the "
                        f"backup holds only those")
            except Exception as exc:
                e_msg = str(exc)[:60]
                ui(lambda n=nid, m=e_msg: pt.set_error(n, m))
                self._operation_log.append(
                    f"[{ntype.upper()}] {npath} — ERROR: {e_msg}")
                failed_nodes.append({"path": npath, "type": ntype,
                                     "error": str(exc)[:300]})

        ui(lambda: self.progress.set(0.98))
        sys_info = None
        try:
            sys_info = api.get_system_info()
        except Exception:
            pass
        finished = datetime.now(timezone.utc)
        _stamp_backup_run(nodes, getattr(api, "base_url", ""), {
            "tool": "S1 Command Center", "toolVersion": APP_VERSION,
            "started": run_t0.isoformat(), "finished": finished.isoformat(),
            "seconds": round((finished - run_t0).total_seconds(), 1),
            "cancelled": bool(getattr(self, "_cancelled", False)),
            "elements": list(elements), "levels": dict(levels),
            "filters": dict(filters),
            "nodesPlanned": sum(
                1 for r in row_map if levels.get(
                    {"account": "accounts", "site": "sites",
                     "group": "groups"}.get(r[1], ""))
            ) + (1 if levels.get("global") else 0),
            "nodesSaved": len(nodes), "failedNodes": failed_nodes,
            "runBy": _user_brief(me)}, sys_info)
        return nodes

    def _read_node(self, api, scope_type, scope_id, scope, elements, log):
        """Fetch all selected config elements for a single scope node.
        Logs one compact line per element: ✓ name(count) or ✗ name."""
        data = {}
        p = "      "
        results = []  # collect (name, count_or_error) for summary

        def _fetch(key, label, fn, *a, store_path=None, **kw):
            """Helper: call fn, store result, track summary."""
            try:
                result = fn(*a, **kw)
                if store_path:
                    obj = data
                    for part in store_path[:-1]:
                        obj = obj.setdefault(part, {})
                    obj[store_path[-1]] = result
                else:
                    data[key] = result
                n = len(result) if isinstance(result, list) else "ok"
                results.append((label, n))
                return result
            except Exception as e:
                sc = getattr(e, "status_code", 0)
                # Every failure row carries its status and the console's own
                # words. A bare "ERR" / "n/a" is undiagnosable from the
                # exported log, which is all a customer sends: LHM's
                # 2026-09-03 backup failed `upgrade-pol` on all 109 nodes
                # and the log said nothing beyond "ERR" — the reason only
                # ever reached the live OUTPUT console.
                why = _err_detail(e)[:120]
                if sc == 403:
                    # Genuinely unavailable to this token — not our problem,
                    # but say which permission the console refused.
                    results.append((label, f"n/a (403: {why})"))
                elif sc == 404:
                    # The route does not exist. That is a defect in THIS
                    # tool, not a property of the console, and lumping it in
                    # with 403 as "n/a" is what hid four missing elements for
                    # a whole migration (Beijer Ref, 2026-08). Make it loud.
                    results.append((label, f"ERR 404: {why}"))
                    cli_log(f"Backup of {label} failed: endpoint not found "
                            f"({e}). This is a bug in the migration tool — "
                            f"please report it.", "error")
                else:
                    results.append(
                        (label, f"ERR {sc}: {why}" if sc else f"ERR: {why}"))
                    cli_log(f"Backup of {label} failed: {e}", "error")
                return None

        # ── Core ──
        if "policy" in elements:
            try:
                data["policy"] = api.get_policy(scope_type, scope_id)
                results.append(("policy", "ok"))
            except Exception as e:
                results.append(("policy", f"ERR: {_err_detail(e)[:120]}"))
                cli_log(f"Backup of policy failed: {e}", "error")

        if "exclusions" in elements:
            data["exclusions"] = {}
            total = 0
            for et in EXCL_TYPES:
                try:
                    items = api.get_exclusions(scope, et)
                    data["exclusions"][et] = items
                    total += len(items)
                except Exception as e:
                    cli_log(f"Backup of exclusions/{et} failed: {e}", "warning")
            results.append(("exclusions", total))

        if "unified_exclusions" in elements:
            try:
                items = api.get_unified_exclusions(scope)
                data["unified_exclusions"] = items
                results.append(("unified_exclusions", len(items)))
            except Exception as e:
                results.append(("unified_exclusions",
                                f"ERR: {_err_detail(e)[:120]}"))
                cli_log(f"Backup of unified_exclusions failed: {e}", "error")

        if "blocklist" in elements:
            _fetch("restrictions", "blocklist", api.get_blocklist, scope)

        # ── Firewall ──
        if "firewall_rules" in elements or "firewall_config" in elements:
            data["firewall"] = {}
            if "firewall_config" in elements:
                _fetch(None, "fw-config", api.get_firewall_config, scope,
                       store_path=["firewall", "config"])
            if "firewall_rules" in elements:
                _fetch(None, "fw-rules", api.get_firewall_rules, scope,
                       store_path=["firewall", "rules"])
            _fetch(None, "fw-locations", api.get_locations, scope,
                   store_path=["firewall", "locations"])

        # ── Network Quarantine ──
        if "nq_config" in elements or "nq_rules" in elements:
            data["networkQuarantine"] = {}
            if "nq_config" in elements:
                _fetch(None, "nq-config", api.get_nq_config, scope,
                       store_path=["networkQuarantine", "config"])
            if "nq_rules" in elements:
                _fetch(None, "nq-rules", api.get_nq_rules, scope,
                       store_path=["networkQuarantine", "rules"])

        # ── Device Control ──
        if "device_control_rules" in elements or "device_control_config" in elements:
            data["deviceControl"] = {}
            if "device_control_config" in elements:
                _fetch(None, "dc-config", api.get_device_control_config, scope,
                       store_path=["deviceControl", "config"])
            if "device_control_rules" in elements:
                _fetch(None, "dc-rules", api.get_device_control_rules, scope,
                       store_path=["deviceControl", "rules"])

        # ── Saved filters / DV ──
        if "saved_filters" in elements and scope_type != "group":
            r = _fetch(None, "dv-filters", api.get_saved_filters, scope,
                       store_path=["deepVisibility", "filters"])

        # ── Tags ──
        data.setdefault("config", {})
        data["config"]["tags"] = {}
        if "tags_firewall" in elements:
            _fetch(None, "tags-fw", api.get_tags, "firewall", scope,
                   store_path=["config", "tags", "firewall"])
        if "tags_network_quarantine" in elements:
            _fetch(None, "tags-nq", api.get_tags, "network-quarantine", scope,
                   store_path=["config", "tags", "networkQuarantine"])
        if "tags_endpoint" in elements:
            _fetch(None, "tags-ep", api.get_tags, "device-inventory", scope,
                   store_path=["config", "tags", "deviceInventory"])
            _fetch(None, "ep-tags", api.get_endpoint_tags, scope,
                   store_path=["config", "endpointTags"])

        # ── STAR ──
        if "star_rules" in elements and scope_type != "group":
            rules = _fetch("star", "star", api.get_star_rules, scope)
            # /cloud-detection/rules returns INHERITED rules at every level, so
            # an account rule is also returned under each child site. Keep only
            # this node's own-scope rules (except at global, the capture-all
            # scope) so a rule isn't stored — and later re-created — at every
            # site. See _star_rules_for_scope.
            if isinstance(rules, list) and scope_type != "global":
                scoped = _star_rules_for_scope(rules, scope_type)
                data["star"] = scoped
                for _i, (_nm, _v) in enumerate(results):
                    if _nm == "star":
                        results[_i] = ("star", len(scoped))
                        break

        # ── Threat Intel ──
        if "threat_intel" in elements and scope_type == "account":
            _fetch("threatIntel", "threat-intel", api.get_threat_intel,
                   params={"accountIds": scope_id}, max_items=5000)

        # ── Config overrides ──
        if "config_overrides" in elements:
            _ovr = _fetch(None, "overrides", api.get_config_overrides, scope,
                          store_path=["config", "overrides"])
            # /config-override returns the overrides of every DESCENDANT
            # scope too, so an account query also returns its sites' and
            # groups'. Store only this node's own, or the same override is
            # backed up (and later re-created) at every level above it.
            if isinstance(_ovr, list):
                _own_ovr = _overrides_for_scope(_ovr, scope_type)
                data.setdefault("config", {})["overrides"] = _own_ovr
                _dropped = len(_ovr) - len(_own_ovr)
                if _dropped:
                    # Not a loss: each of these belongs to a descendant scope
                    # and is captured on that node instead — unless that node
                    # is outside the backup's scope filters, in which case it
                    # has nowhere to be restored to and the operator needs to
                    # know it was seen here.
                    cli_log(
                        f"{scope_type} overrides: kept {len(_own_ovr)} owned, "
                        f"skipped {_dropped} belonging to a descendant scope",
                        "info")
                for _i, (_nm, _v) in enumerate(results):
                    if _nm == "overrides":
                        results[_i] = ("overrides", len(_own_ovr))
                        break

        # ── Log collection rules ──
        if "log_collection_rules" in elements and scope_type in ("account", "site"):
            _fetch("logCollectionRules", "log-rules",
                   api.get_log_collection_rules, scope)

        # ── Auto-upgrade policies ──
        # Scoped by scopeLevel/scopeId, not the usual filter dict, and valid
        # at every level including group — so don't restrict it to
        # account/site or group-level policies go missing.
        if "auto_upgrade_policies" in elements:
            _fetch("autoUpgradePolicies", "upgrade-pol",
                   api.get_auto_upgrade_policies, scope_type, scope_id)

        # ── Locations (firewall location-awareness) ──
        if "locations" in elements:
            _fetch("locations", "locations", api.get_locations, scope)

        # ── Webhooks ──
        # There is no webhook endpoint in the v2.1 API (see
        # S1API.WEBHOOKS_UNSUPPORTED). Say so instead of calling a route
        # that 404s and reporting the failure as "n/a".
        if "webhooks" in elements and scope_type in ("account", "site", "global"):
            results.append(("webhooks", "no API"))

        # ── Scheduled reports ──
        if "scheduled_reports" in elements and scope_type in ("account", "site", "global"):
            _fetch("scheduledReports", "sched-rep",
                   api.get_scheduled_reports, scope)

        # ── Marketplace integrations (inventory only) ──
        if "marketplace_apps" in elements and scope_type in ("account", "global"):
            _fetch("marketplaceApps", "mkt-apps",
                   api.get_marketplace_apps, scope)

        # ── Remote Scripts library (inventory only) ──
        if "scripts" in elements and scope_type in ("account", "global"):
            _fetch("scripts", "scripts", api.get_scripts, params=scope)

        # ── Settings ──
        if scope_type in ("account", "site", "global"):
            settings = {}
            smap = [
                ("settings_notifications", "notifications",
                 api.get_notification_settings),
                ("settings_sso", "sso", api.get_sso_settings),
                ("settings_smtp", "smtp", api.get_smtp_settings),
                ("settings_syslog", "syslog", api.get_syslog_settings),
                ("settings_ad", "activeDirectory", api.get_ad_settings),
            ]
            for ekey, sname, getter in smap:
                if ekey in elements:
                    try:
                        settings[sname] = getter(scope)
                        results.append((f"set-{sname[:4]}", "ok"))
                    except Exception as e:
                        results.append((f"set-{sname[:4]}",
                                        f"n/a ({_err_detail(e)[:120]})"))
                        cli_log(f"Backup of {sname} settings skipped: {e}",
                                "warning")
            if "settings_notifications" in elements:
                try:
                    settings["recipients"] = api.get_notification_recipients(scope)
                except Exception as e:
                    cli_log(f"Backup of notification recipients skipped: {e}",
                            "warning")
            if settings:
                data["settings"] = settings

        # ── RBAC roles ──
        if "roles" in elements and scope_type == "account":
            roles = _fetch("roles", "roles", api.get_roles,
                           params={"accountIds": scope_id})
            for r in (roles or []):
                # Skip predefined roles — they exist on every console and can't
                # be re-created. S1 flags them via `predefined` or the
                # `predefinedRole` boolean depending on the endpoint.
                if not isinstance(r, dict) or r.get("predefined") is True \
                        or r.get("predefinedRole") is True:
                    continue
                rid = r.get("id")
                if not rid:
                    continue
                try:
                    full = api.get_role(rid, params={"accountIds": scope_id})
                    if isinstance(full, dict):
                        r.update(full)
                except Exception as e:
                    cli_log(f"Role definition fetch failed for "
                            f"{r.get('name', rid)}: {e}", "warning")

        # ── Service users ──
        if "service_users" in elements and scope_type == "account":
            _fetch("serviceUsers", "svc-users", api.get_service_users,
                   params={"accountIds": scope_id})

        # ── Console (human) users ──
        if "console_users" in elements and scope_type == "account":
            seen = {}
            users = _fetch("consoleUsers", "users", api.get_users,
                           params={"accountIds": scope_id}, max_items=500,
                           progress_cb=lambda _n, total: seen.update(
                               total=total))
            capped = _capped_total(users, seen.get("total"))
            if capped:
                data["consoleUsersTotal"] = capped
                cli_log(f"Console users: {len(users):,} of {capped:,}, "
                        f"capped — the console returned only the first "
                        f"{len(users):,}.", "warning")

        # ── Gateways ──
        # No gateway route exists (see S1API.GATEWAYS_UNSUPPORTED). Say so
        # instead of calling one that 404s at every scope and logging it as
        # a tool bug on every node of every run.
        if "gateways" in elements and scope_type in ("account", "site"):
            results.append(("gateways", "no API"))

        # Store results for ProgressTable summary
        self._last_results = results

        return data

    def _export(self):
        if not self._operation_log:
            cli_log("No backup log to export.", "warning")
            return
        rows = [{"log": line} for line in self._operation_log]
        export_report("Backup Log", ["log"], rows)

    def _export_star_rules(self):
        """Read STAR custom detection rules live from the selected console and
        write a detailed, filterable Excel workbook. Independent of a backup —
        it only needs a connection, and honours the Account/Site filters."""
        api = self._get_backup_api()
        if not api:
            return

        acct_f = self.acct_filter.get().strip()
        site_f = self.site_filter.get().strip()
        console = self._console_var.get()

        path = filedialog.asksaveasfilename(
            title="Export STAR Rules to Excel",
            initialfile=f"s1-star-rules-{datetime.now():%Y%m%d-%H%M}",
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")])
        if not path:
            return

        self._star_btn.configure(state="disabled", text="⏳ Exporting…")
        cli_log("Collecting STAR custom detection rules…", "cmd")

        def do():
            rules = _collect_star_rules(api, acct_f, site_f)
            if not rules:
                return 0
            from export_utils import generate_star_rules_excel
            return generate_star_rules_excel(path, rules, meta={
                "console": getattr(api, "base_url", console),
                "account_filter": acct_f,
                "site_filter": site_f,
            })

        def _reset():
            self._star_btn.configure(state="normal", text="⭐ STAR → Excel")

        def done(count):
            _reset()
            if not count:
                cli_log("No STAR rules matched the current filters.",
                        "warning")
                messagebox.showinfo(
                    "No STAR rules",
                    "No custom detection rules matched the current "
                    "Account/Site filters on this console.")
                return
            cli_log(f"Exported {count} STAR rule(s) → "
                    f"{os.path.basename(path)}", "success")
            messagebox.showinfo(
                "STAR Rules Exported",
                f"{count} custom detection rule(s) written to:\n{path}")

        def fail(exc):
            _reset()
            cli_log(f"STAR export failed: {exc}", "error")
            messagebox.showerror("Export Error", str(exc))

        run_async(self, do, done, fail)


# ═══════════════════════════════════════════════════════════════════════
#  Set Defaults / Edit Properties Dialog
# ═══════════════════════════════════════════════════════════════════════

class SetDefaultsDialog(ctk.CTkToplevel):
    """Dialog to edit isDefault, expiration, unlimitedExpiration,
    and unlimitedLicenses on accounts/sites/groups in a backup JSON."""

    _COLS = [
        ("Type", 60), ("Name", 0), ("Default", 55),
        ("Expiration", 130), ("∞ Exp", 45), ("∞ Lic", 45),
    ]

    def __init__(self, parent, initial_path: Optional[str] = None,
                 on_save: Optional[callable] = None):
        super().__init__(parent)
        self.title("Edit Backup — Defaults & Licenses")
        self.geometry("980x580")
        self.configure(fg_color=CONSOLE_BG)
        self.transient(parent)
        self.grab_set()

        self._entries = []
        self._backup_data = None
        self._file_path = None
        self._row_widgets = []  # per-row widget refs
        self._on_save = on_save

        self._build()
        if initial_path and os.path.isfile(initial_path):
            self._load_file(initial_path)

    # ── UI ─────────────────────────────────────────────────────────────

    def _build(self):
        # file row
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=16, pady=(16, 8))
        self._file_lbl = ctk.CTkLabel(
            top, text="No file loaded", font=(UI_FONT, 12),
            text_color=TEXT_MUTED)
        self._file_lbl.pack(side="left", fill="x", expand=True, anchor="w")
        ctk.CTkButton(top, text="Browse…", width=90, height=30,
                      fg_color=NEUTRAL, hover_color=NEUTRAL_HOVER,
                      command=self._browse).pack(side="right")

        # filter row
        filt = ctk.CTkFrame(self, fg_color="transparent")
        filt.pack(fill="x", padx=16, pady=(0, 8))
        ctk.CTkLabel(filt, text="Show:", font=(UI_FONT, 12)).pack(
            side="left", padx=(0, 6))
        self._filter_var = ctk.StringVar(value="all")
        for val in ["all", "account", "site", "group"]:
            ctk.CTkRadioButton(filt, text=val.capitalize(),
                               variable=self._filter_var, value=val,
                               font=(UI_FONT, 12),
                               command=self._refresh).pack(
                side="left", padx=6)
        self._count_lbl = ctk.CTkLabel(filt, text="", font=(UI_FONT, 11),
                                        text_color=TEXT_MUTED)
        self._count_lbl.pack(side="right")

        # scrollable table
        self._table = ctk.CTkScrollableFrame(
            self, fg_color=CARD, corner_radius=12)
        self._table.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        for col, (txt, w) in enumerate(self._COLS):
            kw = {"text": txt, "font": (UI_FONT, 10, "bold"),
                  "text_color": "#888"}
            if w:
                kw["width"] = w
            ctk.CTkLabel(self._table, **kw).grid(
                row=0, column=col, padx=4, pady=4, sticky="w")
        self._table.grid_columnconfigure(1, weight=1)

        # buttons
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=16, pady=(0, 16))
        ctk.CTkButton(btns, text="∞ Exp ON", height=32, width=90,
                      fg_color=NEUTRAL, hover_color=NEUTRAL_HOVER,
                      font=(UI_FONT, 11),
                      command=lambda: self._bulk_bool("unlimitedExpiration", True)).pack(
            side="left", padx=(0, 4))
        ctk.CTkButton(btns, text="∞ Exp OFF", height=32, width=90,
                      fg_color=NEUTRAL, hover_color=NEUTRAL_HOVER,
                      font=(UI_FONT, 11),
                      command=lambda: self._bulk_bool("unlimitedExpiration", False)).pack(
            side="left", padx=(0, 8))
        ctk.CTkButton(btns, text="∞ Lic ON", height=32, width=90,
                      fg_color=NEUTRAL, hover_color=NEUTRAL_HOVER,
                      font=(UI_FONT, 11),
                      command=lambda: self._bulk_bool("unlimitedLicenses", True)).pack(
            side="left", padx=(0, 4))
        ctk.CTkButton(btns, text="∞ Lic OFF", height=32, width=90,
                      fg_color=NEUTRAL, hover_color=NEUTRAL_HOVER,
                      font=(UI_FONT, 11),
                      command=lambda: self._bulk_bool("unlimitedLicenses", False)).pack(
            side="left", padx=(0, 4))

        # save row
        save_row = ctk.CTkFrame(self, fg_color="transparent")
        save_row.pack(fill="x", padx=16, pady=(0, 12))
        ctk.CTkButton(save_row, text="Save to File", height=34,
                      fg_color=BRAND, hover_color=BRAND_HOVER,
                      command=self._save).pack(side="right")
        self._status = ctk.CTkLabel(save_row, text="", font=(UI_FONT, 11),
                                     text_color=TEXT_MUTED)
        self._status.pack(side="right", padx=12)

    # ── Load / Parse ───────────────────────────────────────────────────

    def _browse(self):
        p = filedialog.askopenfilename(
            title="Open backup JSON",
            filetypes=[("JSON", "*.json")])
        if p:
            self._load_file(p)

    def _load_file(self, path: str):
        try:
            with open(path, "r", encoding="utf-8") as f:
                self._backup_data = json.load(f)
            self._file_path = path
            self._file_lbl.configure(
                text=f"File: {os.path.basename(path)}",
                text_color=TEXT)
        except Exception as e:
            self._file_lbl.configure(text=f"Error: {e}", text_color=ACCENT)
            return

        self._entries = []
        for idx, node in enumerate(self._backup_data):
            ntype = node.get("type", "")
            if ntype not in ("account", "site", "group"):
                continue
            obj = node.get(ntype, {}) or {}
            if not isinstance(obj, dict):
                continue
            entry = {
                "idx": idx,
                "type": ntype,
                "name": obj.get("name", node.get("path", "?")),
                "accountName": obj.get("accountName", ""),
            }
            if "isDefault" in obj:
                entry["isDefault"] = bool(obj.get("isDefault"))
            if "expiration" in obj:
                entry["expiration"] = obj.get("expiration") or ""
            if "unlimitedExpiration" in obj:
                entry["unlimitedExpiration"] = bool(obj.get("unlimitedExpiration"))
            if "unlimitedLicenses" in obj:
                entry["unlimitedLicenses"] = bool(obj.get("unlimitedLicenses"))
            # only include if at least one editable field exists
            if any(k in entry for k in ("isDefault", "expiration",
                                         "unlimitedExpiration",
                                         "unlimitedLicenses")):
                self._entries.append(entry)
        self._refresh()

    # ── Table rendering ────────────────────────────────────────────────

    def _refresh(self):
        for w in list(self._table.winfo_children()):
            info = w.grid_info()
            if info and int(info.get("row", 0)) > 0:
                w.destroy()

        filt = self._filter_var.get()
        visible = [e for e in self._entries
                   if filt == "all" or e["type"] == filt]
        self._row_widgets = []

        for i, entry in enumerate(visible, start=1):
            rw = {"entry": entry}

            # col 0 — type
            icons = {"account": "🏢", "site": "🌐", "group": "📁"}
            ctk.CTkLabel(self._table,
                         text=f"{icons.get(entry['type'], '')} {entry['type']}",
                         font=(UI_FONT, 11), width=60).grid(
                row=i, column=0, padx=4, pady=2, sticky="w")

            # col 1 — name
            ctk.CTkLabel(self._table, text=entry["name"],
                         font=(UI_FONT, 12, "bold"),
                         text_color=TEXT).grid(
                row=i, column=1, padx=4, pady=2, sticky="w")

            # col 2 — isDefault checkbox
            if "isDefault" in entry:
                var = ctk.BooleanVar(value=entry["isDefault"])
                var._entry_ref = entry
                cb = ctk.CTkCheckBox(self._table, text="", variable=var,
                                     width=20,
                                     command=lambda v=var:
                                         self._on_toggle(v, "isDefault"))
                cb.grid(row=i, column=2, padx=4, pady=2, sticky="w")
                rw["isDefault"] = var
            else:
                ctk.CTkLabel(self._table, text="—", text_color=TEXT_FAINT,
                             width=55).grid(
                    row=i, column=2, padx=4, pady=2, sticky="w")

            # col 3 — expiration entry
            if "expiration" in entry:
                exp_e = ctk.CTkEntry(self._table, width=130, height=26,
                                     font=(MONO_FONT, 11))
                exp_e.insert(0, entry.get("expiration", ""))
                exp_e.grid(row=i, column=3, padx=4, pady=2, sticky="w")
                exp_e._entry_ref = entry
                exp_e.bind("<FocusOut>", lambda e, w=exp_e:
                           self._on_exp_change(w))
                rw["expiration"] = exp_e
            else:
                ctk.CTkLabel(self._table, text="—", text_color=TEXT_FAINT,
                             width=130).grid(
                    row=i, column=3, padx=4, pady=2, sticky="w")

            # col 4 — unlimitedExpiration checkbox
            if "unlimitedExpiration" in entry:
                var2 = ctk.BooleanVar(value=entry["unlimitedExpiration"])
                var2._entry_ref = entry
                ctk.CTkCheckBox(self._table, text="", variable=var2,
                                width=20,
                                command=lambda v=var2:
                                    self._on_toggle(v, "unlimitedExpiration")
                                ).grid(row=i, column=4, padx=4, pady=2,
                                       sticky="w")
                rw["unlimitedExpiration"] = var2
            else:
                ctk.CTkLabel(self._table, text="—", text_color=TEXT_FAINT,
                             width=45).grid(
                    row=i, column=4, padx=4, pady=2, sticky="w")

            # col 5 — unlimitedLicenses checkbox
            if "unlimitedLicenses" in entry:
                var3 = ctk.BooleanVar(value=entry["unlimitedLicenses"])
                var3._entry_ref = entry
                ctk.CTkCheckBox(self._table, text="", variable=var3,
                                width=20,
                                command=lambda v=var3:
                                    self._on_toggle(v, "unlimitedLicenses")
                                ).grid(row=i, column=5, padx=4, pady=2,
                                       sticky="w")
                rw["unlimitedLicenses"] = var3
            else:
                ctk.CTkLabel(self._table, text="—", text_color=TEXT_FAINT,
                             width=45).grid(
                    row=i, column=5, padx=4, pady=2, sticky="w")

            self._row_widgets.append(rw)

        self._count_lbl.configure(
            text=f"{len(visible)} entries"
            + (f" (of {len(self._entries)})" if filt != "all" else ""))

    # ── Callbacks ──────────────────────────────────────────────────────

    def _on_toggle(self, var, field):
        var._entry_ref[field] = var.get()

    def _on_exp_change(self, widget):
        widget._entry_ref["expiration"] = widget.get().strip()

    def _bulk_bool(self, field, value: bool):
        n = 0
        for rw in self._row_widgets:
            var = rw.get(field)
            if var:
                var.set(value)
                rw["entry"][field] = value
                n += 1
        self._status.configure(
            text=f"{n} entries → {field}={value}",
            text_color=GREEN if value else WARN)

    # ── Save ───────────────────────────────────────────────────────────

    def _save(self):
        if not self._backup_data or not self._file_path:
            self._status.configure(text="No file loaded", text_color=ACCENT)
            return

        # flush any expiration entry still focused
        for rw in self._row_widgets:
            exp_w = rw.get("expiration")
            if exp_w:
                rw["entry"]["expiration"] = exp_w.get().strip()

        changes = 0
        for entry in self._entries:
            node = self._backup_data[entry["idx"]]
            obj = node.get(entry["type"], {})
            if not isinstance(obj, dict):
                continue
            for field in ("isDefault", "expiration",
                          "unlimitedExpiration", "unlimitedLicenses"):
                if field in entry and obj.get(field) != entry[field]:
                    obj[field] = entry[field]
                    changes += 1

        try:
            with open(self._file_path, "w", encoding="utf-8") as f:
                json.dump(self._backup_data, f, indent=2, default=str)
            try:
                os.chmod(self._file_path, 0o600)
            except OSError:
                pass
            self._status.configure(
                text=f"Saved — {changes} change(s) → "
                     f"{os.path.basename(self._file_path)}",
                text_color=GREEN)
            cli_log(f"Edit Backup: saved {changes} change(s) → "
                    f"{os.path.basename(self._file_path)}", "success")
            if self._on_save:
                self._on_save(self._file_path)
        except Exception as e:
            self._status.configure(text=f"Save error: {e}", text_color=ACCENT)


# ═══════════════════════════════════════════════════════════════════════
#  Diff Panel — live side-by-side restore comparison
# ═══════════════════════════════════════════════════════════════════════

class DiffPanel(ctk.CTkFrame):
    """Side-by-side preview of what the loaded backup contains vs what
    the destination console currently has, for the currently-focused
    restore node.

    Left column  = backup file (parsed once when the file is loaded).
    Right column = destination snapshot — re-queried twice per node
                   during restore (before processing and after it
                   finishes) so the operator can watch the change land.
    """

    PHASE_LABELS = {
        "initial":  ("📷 initial",  "#888"),
        "before":   ("📷 pre-restore",  "#f0b248"),
        "after":    ("✅ post-restore", "#6dbf6d"),
    }

    def __init__(self, master, **kw):
        kw.setdefault("fg_color", CARD)
        kw.setdefault("corner_radius", 12)
        super().__init__(master, **kw)
        import tkinter as tk
        self._tk = tk
        self._backup: list = []
        # idx → {"phase": str, "at": str, "summary": list, "identity": dict}
        self._dest_snaps: dict = {}
        self._current_idx: Optional[int] = None

        # ── Header ──
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", padx=8, pady=(8, 2))
        ctk.CTkLabel(hdr, text="🔍  Source vs Destination",
                     font=(UI_FONT, 13, "bold")).pack(side="left")
        self._refresh_lbl = ctk.CTkLabel(
            hdr, text="", font=(UI_FONT, 10), text_color=TEXT_MUTED)
        self._refresh_lbl.pack(side="right", padx=(4, 0))

        # ── Node selector ──
        self._node_var = ctk.StringVar(value="(no backup loaded)")
        self._node_menu = ctk.CTkOptionMenu(
            self, variable=self._node_var, values=["(no backup loaded)"],
            command=self._on_select_node, height=28,
            font=(MONO_FONT, 11))
        self._node_menu.pack(fill="x", padx=8, pady=(2, 4))

        # ── Column headers ──
        col_hdr = ctk.CTkFrame(self, fg_color="transparent")
        col_hdr.pack(fill="x", padx=8, pady=(0, 2))
        col_hdr.grid_columnconfigure(0, weight=1, uniform="c")
        col_hdr.grid_columnconfigure(1, weight=1, uniform="c")
        ctk.CTkLabel(col_hdr, text="📦  BACKUP",
                     font=(UI_FONT, 11, "bold"),
                     text_color=GREEN, anchor="w").grid(
            row=0, column=0, sticky="ew", padx=4)
        ctk.CTkLabel(col_hdr, text="🌐  DESTINATION (live)",
                     font=(UI_FONT, 11, "bold"),
                     text_color=ACCENT, anchor="w").grid(
            row=0, column=1, sticky="ew", padx=4)

        # ── Text widgets ──
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=4, pady=(0, 4))
        body.grid_columnconfigure(0, weight=1, uniform="c")
        body.grid_columnconfigure(1, weight=1, uniform="c")
        body.grid_rowconfigure(0, weight=1)

        self._left = tk.Text(
            body, font=(MONO_FONT, 10), relief="flat", borderwidth=0,
            wrap="none", height=18)
        self._left.grid(row=0, column=0, sticky="nsew", padx=(4, 2))
        self._right = tk.Text(
            body, font=(MONO_FONT, 10), relief="flat", borderwidth=0,
            wrap="none", height=18)
        self._right.grid(row=0, column=1, sticky="nsew", padx=(2, 4))

        def _theme_diff(w):
            w.configure(bg=theme.tkcolor(("#FFFFFF", "#15171c")),
                        fg=theme.tkcolor(TEXT),
                        insertbackground=theme.tkcolor(TEXT))
            w.tag_configure("hdr",
                            foreground=theme.tkcolor(("#5A6270", "#9eaab8")),
                            font=(MONO_FONT, 10, "bold"))
            w.tag_configure("same",
                            foreground=theme.tkcolor(("#15803D", "#6dbf6d")))
            w.tag_configure("diff",
                            foreground=theme.tkcolor(("#B45309", "#f0b248")),
                            font=(MONO_FONT, 10, "bold"))
            w.tag_configure("missing",
                            foreground=theme.tkcolor(("#9AA0AC", "#666")),
                            font=(MONO_FONT, 10, "italic"))
            w.tag_configure("identity_diff",
                            foreground=theme.tkcolor(("#BE123C", "#e94560")),
                            font=(MONO_FONT, 10, "bold"))

        for w in (self._left, self._right):
            theme.tk_track(w, _theme_diff)
            w.configure(state="disabled")

        self._status = ctk.CTkLabel(
            self, text="Load a backup file and start a restore to see "
                       "side-by-side changes.",
            font=(UI_FONT, 10), text_color=TEXT_MUTED, anchor="w")
        self._status.pack(fill="x", padx=8, pady=(0, 6))

    # ── Public API ─────────────────────────────────────────────────────

    # A CTkOptionMenu builds one Tk menu entry per value, so a backup with
    # hundreds of nodes froze the UI for seconds just populating the dropdown.
    # Cap what the dropdown holds; `_backup` still carries every node so the
    # restore loop's programmatic focus() reaches all of them.
    _MENU_CAP = 200

    def set_backup(self, backup: list):
        """Called once when a backup file is loaded into RestorePage."""
        self._backup = backup or []
        self._dest_snaps.clear()
        labels = [self._label_for(i, n)
                  for i, n in enumerate(self._backup[:self._MENU_CAP])]
        if len(self._backup) > self._MENU_CAP:
            labels.append(
                f"… (+{len(self._backup) - self._MENU_CAP} more — "
                f"navigated automatically during restore)")
        if not labels:
            labels = ["(empty backup)"]
            self._current_idx = None
        else:
            self._current_idx = 0
        self._node_menu.configure(values=labels)
        self._node_var.set(labels[0])
        self._render()

    def focus(self, idx: int):
        """Programmatic focus — used by the restore loop to follow the
        currently-processing node."""
        if not (0 <= idx < len(self._backup)):
            return
        self._current_idx = idx
        self._node_var.set(self._label_for(idx, self._backup[idx]))
        self._render()

    def record_dest_snapshot(self, idx: int, ntype: str, snap_data: dict,
                             phase: str):
        """Store the destination snapshot for node `idx`. Safe to call
        from a worker thread — UI redraw is marshalled to the main thread.
        """
        self._dest_snaps[idx] = {
            "ntype": ntype,
            "phase": phase,
            "at": datetime.now().strftime("%H:%M:%S"),
            "summary": _summarize_node_payload(snap_data),
            "identity": _dest_identity_from_data(ntype, snap_data),
        }
        # Marshal UI redraw if we're showing this node right now.
        if self._current_idx == idx:
            self.after(0, self._render)

    # ── Internals ──────────────────────────────────────────────────────

    @staticmethod
    def _label_for(i: int, node: dict) -> str:
        icon = {"global": "●", "account": "▸", "site": "  ▹",
                "group": "    ◦"}.get(node.get("type", ""), "")
        return f"{i+1:>3}. {icon} [{node.get('type','?'):<7}] {node.get('path','?')}"

    def _on_select_node(self, choice: str):
        for i, n in enumerate(self._backup):
            if self._label_for(i, n) == choice:
                self._current_idx = i
                break
        self._render()

    def _render(self):
        L, R = self._left, self._right
        L.configure(state="normal"); R.configure(state="normal")
        L.delete("1.0", "end"); R.delete("1.0", "end")

        if self._current_idx is None or not self._backup:
            L.insert("end", "(load a backup file)\n", "missing")
            R.insert("end", "(no node selected)\n", "missing")
            L.configure(state="disabled"); R.configure(state="disabled")
            return

        idx = self._current_idx
        node = self._backup[idx]
        ntype = node.get("type", "?")
        src_id = _node_identity(node)
        src_sum = _summarize_node_payload(node.get("data") or {})

        snap = self._dest_snaps.get(idx)
        dst_id = (snap or {}).get("identity") or {"type": ntype}
        dst_sum = (snap or {}).get("summary") or []

        # — Identity block —
        L.insert("end", f"━━━ Identity ━━━\n", "hdr")
        R.insert("end", f"━━━ Identity ━━━\n", "hdr")
        keys = ["path", "name", "group_type", "filterName", "filterId",
                "inherits", "state", "siteType"]
        for k in keys:
            sv = src_id.get(k)
            dv = dst_id.get(k)
            if sv is None and dv is None:
                continue
            sv_s = "" if sv is None else str(sv)
            dv_s = "" if dv is None else str(dv)
            same = (sv_s == dv_s)
            tag_l = "same" if same else "identity_diff"
            tag_r = "same" if same else "identity_diff"
            if not dv_s:
                tag_r = "missing"
            L.insert("end", f"  {k:<12}: {sv_s or '—'}\n", tag_l)
            R.insert("end", f"  {k:<12}: {dv_s or '—'}\n", tag_r)

        # — Elements block —
        L.insert("end", "\n━━━ Elements ━━━\n", "hdr")
        R.insert("end", "\n━━━ Elements ━━━\n", "hdr")
        # Build dest lookup by category for fast pairing.
        dst_by_cat = {cat: (cnt, names) for cat, cnt, names in dst_sum}
        for cat, scnt, snames in src_sum:
            dcnt, dnames = dst_by_cat.get(cat, (0, []))
            same = (scnt == dcnt)
            tag = "same" if same else "diff"
            L.insert("end",
                     f"  {cat:<16} = {scnt:>5}\n",
                     tag)
            R.insert("end",
                     f"  {cat:<16} = {dcnt:>5}"
                     f"{'   (Δ '+ ('+' if dcnt>scnt else '') + str(dcnt-scnt) +')' if not same else ''}\n",
                     tag)
            # Sample of names — first 5 per side, indented
            for name in snames[:5]:
                L.insert("end", f"      · {name}\n", "same")
            for name in dnames[:5]:
                in_src = name in snames
                t = "same" if in_src else "diff"
                R.insert("end", f"      · {name}\n", t)
            if len(snames) > 5:
                L.insert("end", f"      … {len(snames)-5} more\n", "missing")
            if len(dnames) > 5:
                R.insert("end", f"      … {len(dnames)-5} more\n", "missing")

        if snap:
            phase_label, color = self.PHASE_LABELS.get(
                snap["phase"], ("📷", "#888"))
            self._refresh_lbl.configure(
                text=f"{phase_label} @ {snap['at']}", text_color=color)
            self._status.configure(
                text=f"Destination snapshot taken at {snap['at']} "
                     f"({snap['phase']}).")
        else:
            self._refresh_lbl.configure(text="(not yet queried)",
                                         text_color=TEXT_FAINT)
            self._status.configure(
                text="Destination not queried yet — start a restore "
                     "to capture before/after snapshots.")

        L.configure(state="disabled"); R.configure(state="disabled")


# ═══════════════════════════════════════════════════════════════════════
#  Restore Page
# ═══════════════════════════════════════════════════════════════════════

class RestorePage(ctk.CTkFrame):
    def __init__(self, master, app, **kw):
        super().__init__(master, fg_color="transparent", **kw)
        self.app = app
        self.backup_data = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(4, weight=1)
        self._load_state = "empty"
        self._nsec = 0
        self._scope_ok = False
        self._scope_count = 0
        self._summary_job = None
        self._advanced_open = False
        self._mangle_collapsed = True
        self._run_mode = "idle"
        self._run_failed = False
        self._badges, self._badge_state = {}, {}
        self._comparing = False
        self._compare_sig = None

        self._build_header()
        self._build_backup_card()
        self._build_scope_card()
        self._build_run_card()
        self._build_results()
        # Fill the space we are given instead of asking for more: a taller
        # request (More options open, the Compare tab) would push the app's
        # status bar below the window. The results row absorbs the slack.
        self.grid_propagate(False)

        self.log = _ConsoleProxy(self.app)
        self._timer_running = False
        self._timer_start = 0.0
        self._operation_log = []
        self._item_ledger = []  # flat per-ITEM outcome ledger (Gap Report)
        self._cancelled = False
        self._skip_element = False
        self._acct_id = ""  # set by JiraPage._load_ticket for ID-based validation
        self._update_scope_summary()

    # ── layout: three numbered steps, then the results ─────────────────

    def _step_card(self, row, key, num, title, caption):
        card = ctk.CTkFrame(self, fg_color=CARD, corner_radius=theme.RADIUS_LG,
                            border_width=1, border_color=BORDER)
        card.grid(row=row, column=0, sticky="ew", padx=20, pady=(0, 10))
        card.grid_columnconfigure(0, minsize=196)
        card.grid_columnconfigure(1, weight=1)
        rail = ctk.CTkFrame(card, fg_color="transparent")
        rail.grid(row=0, column=0, sticky="nw", padx=(16, 8), pady=14)
        # A label pads its text by the corner radius and turns into a pill;
        # a fixed-size frame with the glyph placed inside stays a circle.
        badge = ctk.CTkFrame(rail, width=28, height=28, corner_radius=14,
                             fg_color=CARD_ELEVATED)
        badge.grid(row=0, column=0, rowspan=2, sticky="n", padx=(0, 10))
        glyph = ctk.CTkLabel(badge, text=str(num), width=20, height=20,
                             fg_color="transparent", text_color=TEXT_MUTED,
                             font=(UI_FONT, 13, "bold"))
        glyph.place(relx=0.5, rely=0.5, anchor="center")
        ctk.CTkLabel(rail, text=title, anchor="w", height=20,
                     font=(UI_FONT, 14, "bold")).grid(
            row=0, column=1, sticky="w")
        ctk.CTkLabel(rail, text=caption, anchor="w", height=16,
                     font=(UI_FONT, 11), text_color=TEXT_FAINT).grid(
            row=1, column=1, sticky="w")
        body = ctk.CTkFrame(card, fg_color="transparent")
        body.grid(row=0, column=1, sticky="ew", padx=(0, 16), pady=12)
        body.grid_columnconfigure(0, weight=1)
        self._badges[key] = (badge, glyph, card, num)
        return card, body

    def _wrap_label(self, frame, label):
        """Keep `label` wrapped to the width of `frame` as the window
        resizes, so a long reason never runs off the card."""
        def resize(event):
            try:
                scale = ctk.ScalingTracker.get_widget_scaling(label)
            except Exception:
                scale = 1.0
            width = max(240, int(event.width / scale) - 8)
            if getattr(label, "_wrap_px", None) != width:
                label._wrap_px = width
                label.configure(wraplength=width)
        frame.bind("<Configure>", resize, add="+")

    def _build_header(self):
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=20, pady=(18, 12))
        hdr.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(hdr, text="Restore", anchor="w",
                     font=(UI_FONT, 22, "bold")).grid(
            row=0, column=0, sticky="w")
        ctk.CTkLabel(hdr, text="Put a backup's settings onto a console: pick "
                               "the file, choose what to restore, restore it.",
                     anchor="w", font=(UI_FONT, 12),
                     text_color=TEXT_MUTED).grid(row=1, column=0, sticky="w")
        target = ctk.CTkFrame(hdr, fg_color="transparent")
        target.grid(row=0, column=1, rowspan=2, sticky="e")
        ctk.CTkLabel(target, text="Restore into", font=(UI_FONT, 12),
                     text_color=TEXT_MUTED).grid(row=0, column=0, padx=(0, 8))
        self._console_var = ctk.StringVar(value="DESTINATION")
        self._console_menu = ctk.CTkOptionMenu(
            target, values=["DESTINATION", "SOURCE"],
            variable=self._console_var, width=150, height=30,
            font=(UI_FONT, 13, "bold"),
            command=lambda _: self._update_indicator())
        self._console_menu.grid(row=0, column=1)
        self._indicator = ctk.CTkLabel(target, text="", anchor="e", height=18,
                                       font=(UI_FONT, 11), text_color=ACCENT)
        self._indicator.grid(row=1, column=0, columnspan=2, sticky="e",
                             pady=(4, 0))

    def _build_backup_card(self):
        _card, body = self._step_card(1, "backup", 1, "Backup file",
                                      "What to restore from")
        pick = ctk.CTkFrame(body, fg_color="transparent")
        pick.grid(row=0, column=0, sticky="ew")
        pick.grid_columnconfigure(0, weight=1)
        self.file_entry = ctk.CTkEntry(
            pick, height=34,
            placeholder_text="s1-backup-….json — Browse, or paste a path "
                             "and press Enter")
        self.file_entry.grid(row=0, column=0, sticky="ew")
        self.file_entry.bind("<Return>", lambda _e: self._load_typed_path())
        self._browse_btn = _ghost_button(
            pick, "Browse…", command=self._browse, width=104, height=34,
            font=(UI_FONT, 13, "bold"))
        self._browse_btn.grid(row=0, column=1, padx=(8, 0))
        self._rollback_btn = _ghost_button(
            pick, "↩  Rollback", command=self._load_last_snapshot,
            width=112, height=34)
        self._rollback_btn.grid(row=0, column=2, padx=(8, 0))
        _ToolTip(self._rollback_btn,
                 "Undo a restore: loads the snapshot of the destination taken "
                 "just before the last restore (when 'Snapshot first' was "
                 "ticked). Then click Restore to put the destination back the "
                 "way it was.")
        self.info_lbl = ctk.CTkLabel(body, text=_NO_BACKUP_TEXT, anchor="w",
                                     justify="left", height=20,
                                     font=(UI_FONT, 12), text_color=TEXT_MUTED)
        self.info_lbl.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        self._wrap_label(body, self.info_lbl)
        self._secret_row = ctk.CTkFrame(body, fg_color="transparent")
        self._secret_row.grid(row=2, column=0, sticky="w", pady=(6, 0))
        self._secret_lbl = ctk.CTkLabel(self._secret_row, text="", height=20,
                                        font=(UI_FONT, 12), text_color=WARN)
        self._secret_lbl.grid(row=0, column=0, sticky="w")
        self._redact_btn = _ghost_button(
            self._secret_row, "🛡  Save a redacted copy",
            command=self._export_redacted, width=180, height=28)
        self._redact_btn.grid(row=0, column=1, padx=(10, 0))
        _ToolTip(self._redact_btn,
                 "Save a copy of the loaded backup with its secrets "
                 "(SMTP/AD/SSO/syslog passwords, tokens, keys) masked. Only "
                 "secrets are masked: names, email addresses and every other "
                 "value stay as they are, for every scope in the backup — "
                 "including the whole parent account if the backup has one. "
                 "Check it for other customers' data before sharing it. The "
                 "original is left untouched.")
        self._secret_row.grid_remove()

    def _build_scope_card(self):
        card, body = self._step_card(2, "scope", 2, "What to restore",
                                     "Blank fields = everything")
        names = ctk.CTkFrame(body, fg_color="transparent")
        names.grid(row=0, column=0, sticky="ew")
        names.grid_columnconfigure(1, weight=1)
        self._choose_btns = {}
        for row, (label, attr, hint, kind, pick) in enumerate((
                ("Account", "restore_acct", "all accounts", "account",
                 self._choose_restore_accounts),
                ("Site", "restore_site", "all sites", "site",
                 self._choose_restore_sites),
                ("Group", "restore_group", "all groups", "group",
                 self._choose_restore_groups))):
            gap = (0 if row == 0 else 6, 0)
            ctk.CTkLabel(names, text=label, font=(UI_FONT, 12),
                         text_color=TEXT_MUTED).grid(
                row=row, column=0, sticky="w", padx=(0, 12), pady=gap)
            entry = ctk.CTkEntry(names, height=32, placeholder_text=hint)
            entry.grid(row=row, column=1, sticky="ew", pady=gap)
            for seq in ("<KeyRelease>", "<FocusOut>"):
                entry.bind(seq, self._schedule_scope_summary)
            setattr(self, attr, entry)
            btn = _ghost_button(names, "Choose…", command=pick,
                                width=84, height=32)
            btn.grid(row=row, column=2, padx=(6, 0), pady=gap)
            _ToolTip(btn, f"Tick the {kind}s to restore from the list in this "
                          f"backup — or type several names, comma-separated.")
            self._choose_btns[kind] = btn
        self._choose_btn = self._choose_btns["site"]
        self._global_note = ctk.CTkLabel(
            body, text="Global settings is ticked: the console-wide settings "
                       "are restored too, and the Account / Site / Group "
                       "fields don't apply.",
            anchor="w", justify="left", height=32, font=(UI_FONT, 12),
            text_color=WARN)
        self._global_note.grid(row=0, column=0, sticky="ew")
        self._global_note.grid_remove()
        self._restore_scope_widgets = [names]

        levels = ctk.CTkFrame(body, fg_color="transparent")
        levels.grid(row=1, column=0, sticky="w", pady=(10, 0))
        ctk.CTkLabel(levels, text="Levels", font=(UI_FONT, 12),
                     text_color=TEXT_MUTED).pack(side="left", padx=(0, 12))
        self.restore_level_vars = {
            lv: ctk.BooleanVar(value=(lv != "global"))
            for lv in ("global", "accounts", "sites", "groups")}
        for lv, text in (("accounts", "Accounts"), ("sites", "Sites"),
                         ("groups", "Groups"), ("global", "Global settings")):
            ctk.CTkCheckBox(levels, text=text,
                            variable=self.restore_level_vars[lv],
                            font=(UI_FONT, 12), width=20, checkbox_width=18,
                            checkbox_height=18, border_width=2).pack(
                side="left", padx=(0, 18))
        _help_btn(levels,
                  "Which kinds of backup node to restore. Accounts, Sites and "
                  "Groups restore the settings saved at that level. Naming a "
                  "site with Accounts ticked also restores that site's own "
                  "account — no other. Global settings restores the "
                  "console-wide settings; it is rarely needed and ignores the "
                  "name fields.").pack(side="left")
        for var in self.restore_level_vars.values():
            var.trace_add("write", self._schedule_scope_summary)
        self.restore_level_vars["global"].trace_add(
            "write", lambda *a: self._toggle_restore_global())

        self._scope_summary = ctk.CTkLabel(
            body, text="", anchor="w", justify="left",
            font=(UI_FONT, 12, "bold"), text_color=TEXT_MUTED)
        self._scope_summary.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        self._wrap_label(body, self._scope_summary)

        row = self._compare_row = ctk.CTkFrame(body, fg_color="transparent")
        row.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        row.grid_columnconfigure(1, weight=1)
        self._compare_btn = _ghost_button(
            row, "⇄  Compare with destination…",
            command=self._compare_with_destination, width=236)
        self._compare_btn.grid(row=0, column=0, sticky="nw")
        _ToolTip(self._compare_btn,
                 "See every account, site and group this restore touches "
                 "beside what the destination already has — what is restored "
                 "into an existing scope and what is created from the backup "
                 "file — and rename backup scopes to match before you "
                 "restore. Read-only: renames change the loaded backup only.")
        self._compare_lbl = ctk.CTkLabel(
            row, text="", anchor="w", justify="left", font=(UI_FONT, 12),
            text_color=TEXT_MUTED)
        self._compare_lbl.grid(row=0, column=1, sticky="ew", padx=(10, 0))

        def wrap(event, label=self._compare_lbl, btn=self._compare_btn):
            try:
                scale = ctk.ScalingTracker.get_widget_scaling(label)
            except Exception:
                scale = 1.0
            width = max(200, int((event.width - btn.winfo_width()) / scale)
                        - 20)
            if getattr(label, "_wrap_px", None) != width:
                label._wrap_px = width
                label.configure(wraplength=width)
        row.bind("<Configure>", wrap, add="+")

        self._adv_btn = ctk.CTkButton(
            body, text="", anchor="w", width=10, height=26,
            fg_color="transparent", hover_color=theme.GHOST_HOVER,
            text_color=theme.BRAND_LIGHT, font=(UI_FONT, 12, "bold"),
            command=self._toggle_advanced)
        self._adv_btn.grid(row=4, column=0, sticky="w", pady=(6, 0))
        self._build_advanced(card)

    def _build_advanced(self, card):
        # Spans the whole card: the element grid needs the width.
        adv = ctk.CTkFrame(card, fg_color=CARD_ELEVATED,
                           corner_radius=theme.RADIUS_MD)
        adv.grid(row=1, column=0, columnspan=2, sticky="ew", padx=16,
                 pady=(0, 14))
        adv.grid_columnconfigure(0, weight=1)
        self._adv_frame = adv

        el = ctk.CTkFrame(adv, fg_color="transparent")
        el.grid(row=0, column=0, sticky="ew", padx=4, pady=(6, 0))
        el.grid_columnconfigure(0, weight=1)
        _, self.restore_vars = _build_elements_section(
            el, row=0, title="Elements to restore")
        for var in self.restore_vars.values():
            var.trace_add("write", self._schedule_scope_summary)
        self._restore_el_frame = el

        ren = ctk.CTkFrame(adv, fg_color="transparent")
        ren.grid(row=1, column=0, sticky="ew", padx=16, pady=(8, 0))
        ren.grid_columnconfigure((1, 3), weight=1)
        head = ctk.CTkFrame(ren, fg_color="transparent")
        head.grid(row=0, column=0, columnspan=6, sticky="w", pady=(0, 6))
        ctk.CTkLabel(head, text="Rename in the backup",
                     font=(UI_FONT, 13, "bold")).pack(side="left")
        ctk.CTkLabel(head, text="  —  when the destination uses another "
                                "name: Account, Account/Site or "
                                "Account/Site/Group.",
                     font=(UI_FONT, 11), text_color=TEXT_MUTED).pack(
            side="left")
        self.mangle_status = ctk.CTkLabel(head, text="",
                                          font=(UI_FONT, 11, "bold"),
                                          text_color=TEXT_MUTED)
        self.mangle_status.pack(side="left", padx=(12, 0))
        ctk.CTkLabel(ren, text="From", font=(UI_FONT, 12),
                     text_color=TEXT_MUTED).grid(
            row=1, column=0, sticky="w", padx=(0, 8))
        self.mangle_src = ctk.CTkEntry(
            ren, height=32, placeholder_text="e.g. Old Account/Old Site")
        self.mangle_src.grid(row=1, column=1, sticky="ew")
        ctk.CTkLabel(ren, text="to", font=(UI_FONT, 12),
                     text_color=TEXT_MUTED).grid(row=1, column=2, padx=8)
        self.mangle_dst = ctk.CTkEntry(
            ren, height=32, placeholder_text="e.g. New Account/New Site")
        self.mangle_dst.grid(row=1, column=3, sticky="ew")
        _ghost_button(ren, "Rename", command=self._mangle_rename,
                      width=90).grid(row=1, column=4, padx=(10, 0))
        _ghost_button(ren, "Set target context",
                      command=self._set_target_context,
                      width=140).grid(row=1, column=5, padx=(8, 0))

        dfl = ctk.CTkFrame(adv, fg_color="transparent")
        dfl.grid(row=2, column=0, sticky="ew", padx=16, pady=(10, 12))
        _ghost_button(dfl, "⚙  Defaults & licenses…",
                      command=self._open_set_defaults, width=190).grid(
            row=0, column=0, sticky="w")
        ctk.CTkLabel(dfl, text="Change the default site, expiry dates and "
                               "license limits saved in the backup file.",
                     anchor="w", font=(UI_FONT, 11),
                     text_color=TEXT_MUTED).grid(
            row=0, column=1, sticky="w", padx=(10, 0))
        adv.grid_remove()

    def _build_run_card(self):
        card, body = self._step_card(3, "run", 3, "Restore",
                                     "Writes to the chosen console")
        acts = ctk.CTkFrame(body, fg_color="transparent")
        acts.grid(row=0, column=0, sticky="w")
        big = dict(height=40, corner_radius=theme.RADIUS_MD,
                   font=(UI_FONT, 14, "bold"))
        self._start_btn = ctk.CTkButton(
            acts, text="▶  Restore", width=200, border_color=BORDER,
            text_color_disabled=TEXT_FAINT,
            command=lambda: self._start_restore(
                auto=self._auto_var.get(), confirm=True),
            **_GO_STYLE, **big)
        self._start_btn.grid(row=0, column=0, padx=(0, 8))
        self._stop_btn = ctk.CTkButton(
            acts, text="■  Stop", width=110, fg_color=ACCENT,
            hover_color=ACCENT_HOVER, command=self._stop, state="disabled",
            **big)
        self._stop_btn.grid(row=0, column=1, padx=(0, 8))
        self._skip_btn = ctk.CTkButton(
            acts, text=_SKIP_DEFAULT, width=190, fg_color=WARN_HOVER,
            hover_color=WARN_HOVER, command=self._skip_current_element,
            state="disabled", **big)
        self._skip_btn.grid(row=0, column=2, padx=(0, 8))
        self._resume_btn = ctk.CTkButton(
            acts, text="↻  Resume", width=150, fg_color=WARN,
            hover_color=WARN_HOVER, command=self._resume_restore,
            state="disabled", **big)
        self._resume_btn.grid(row=0, column=3, padx=(0, 8))
        _ToolTip(self._resume_btn,
                 "Carry on where the last restore stopped: finished nodes are "
                 "skipped, cancelled or failed ones are tried again.")
        self._preflight_btn = _ghost_button(
            acts, "✈  Pre-flight", command=self._preflight, width=124,
            height=40)
        self._preflight_btn.grid(row=0, column=4, padx=(0, 8))
        _ToolTip(self._preflight_btn,
                 "Readiness check before you restore — destination "
                 "reachable, token valid/not-expiring and scoped wide "
                 "enough, and whether the target scope already exists. "
                 "Read-only.")
        self._preview_btn = _ghost_button(
            acts, "🔍  Preview changes", command=self._preview_changes,
            width=164, height=40)
        self._preview_btn.grid(row=0, column=5)
        _ToolTip(self._preview_btn,
                 "Dry run — compares the backup against the LIVE destination "
                 "without writing anything: how many items per element would "
                 "be created vs already exist. Also fills in the 'Backup vs "
                 "destination' tab below.")

        # Options on the left (hidden while running), live status on the
        # right (always) — kept off the button row so it fits narrow windows.
        meta = ctk.CTkFrame(body, fg_color="transparent")
        meta.grid(row=1, column=0, sticky="ew", pady=(10, 0))
        meta.grid_columnconfigure(1, weight=1)
        opts = ctk.CTkFrame(meta, fg_color="transparent")
        opts.grid(row=0, column=0, sticky="w")
        stat = ctk.CTkFrame(meta, fg_color="transparent")
        stat.grid(row=0, column=2, sticky="e", padx=(12, 0))
        self._status_lbl = ctk.CTkLabel(stat, text="",
                                        font=(UI_FONT, 12, "bold"),
                                        text_color=TEXT_MUTED)
        self._status_lbl.pack(side="left")
        self._timer_lbl = ctk.CTkLabel(stat, text="", font=(MONO_FONT, 12),
                                       text_color=TEXT_MUTED)
        self._timer_lbl.pack(side="left", padx=(10, 0))
        self._snapshot_var = ctk.BooleanVar(
            value=bool(self.app.settings.get("restore_snapshot_default", True)))
        snap = ctk.CTkCheckBox(
            opts, text="📸  Snapshot first", variable=self._snapshot_var,
            font=(UI_FONT, 12), width=20, checkbox_width=18,
            checkbox_height=18, border_width=2)
        snap.pack(side="left")
        _ToolTip(snap,
                 "Before writing, save the destination's current settings for "
                 "the chosen scope and elements. If the restore goes wrong, "
                 "↩ Rollback (step 1) loads that snapshot so you can restore "
                 "it back.")
        self._auto_var = ctk.BooleanVar(value=False)
        self._auto_switch = ctk.CTkSwitch(
            opts, text="⚡  Unattended", variable=self._auto_var,
            font=(UI_FONT, 12), width=20, switch_width=34, switch_height=18,
            command=self._apply_state)
        self._auto_switch.pack(side="left", padx=(24, 0))
        _ToolTip(self._auto_switch,
                 "Run without stopping to ask: missing accounts are created "
                 "and every question is answered automatically. You still "
                 "confirm once before it starts.")
        self._options_row = opts

        self.progress = ctk.CTkProgressBar(body, height=8, corner_radius=4,
                                           progress_color=GREEN)
        self.progress.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        self.progress.set(0)

        after = ctk.CTkFrame(card, fg_color="transparent")
        after.grid(row=1, column=0, columnspan=2, sticky="w", padx=16,
                   pady=(0, 12))
        ctk.CTkLabel(after, text="Results", font=(UI_FONT, 12, "bold"),
                     text_color=TEXT_MUTED).grid(row=0, column=0,
                                                 padx=(0, 10))
        self._full_report_btn = _ghost_button(
            after, "📊  Full report", command=self._export_full_report,
            width=118, state="disabled")
        self._full_report_btn.grid(row=0, column=1, padx=(0, 6))
        _ToolTip(self._full_report_btn,
                 "One interactive HTML file with the whole migration in tabs: "
                 "how the backup went, how the restore went, every failure "
                 "with the fix, what landed, what is still missing, and the "
                 "next steps.")
        self._export_btn = _ghost_button(
            after, "📋  Restore report", command=self._export, width=140,
            state="disabled")
        self._export_btn.grid(row=0, column=2, padx=(0, 6))
        _ToolTip(self._export_btn,
                 "Save the full HTML report of the last restore: every node, "
                 "every element, every error.")
        self._explain_btn = _ghost_button(
            after, "🛟  Explain errors", command=self._show_errors_dialog,
            width=140, state="disabled")
        self._explain_btn.grid(row=0, column=3, padx=(0, 6))
        _ToolTip(self._explain_btn,
                 "Plain-English explanations of every failure — what it "
                 "means, why it happened, what to do, and how to copy the "
                 "error to send to support.")
        self._gap_btn = _ghost_button(
            after, "🧩  Gap report", command=self._export_gap_report,
            width=124, state="disabled")
        self._gap_btn.grid(row=0, column=4, padx=(0, 6))
        _ToolTip(self._gap_btn,
                 "Item-by-item reconciliation of the last restore, one tab "
                 "per element (Exclusions, Blocklist, Firewall Rules, …). "
                 "Each tab lists every item that WAS restored and every item "
                 "that was NOT — by name, with the reason. Export as Excel "
                 "(one worksheet per element), tabbed HTML or JSON.")
        self._gap_csv_btn = _ghost_button(
            after, "⬇  CSV", command=self._export_gap_csv, width=76,
            state="disabled")
        self._gap_csv_btn.grid(row=0, column=5)
        _ToolTip(self._gap_csv_btn,
                 "The gap report as one flat, filterable CSV row per item.")
        self._after_row = after

    def _build_results(self):
        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.grid(row=4, column=0, sticky="nsew", padx=20, pady=(2, 14))
        wrap.grid_columnconfigure(0, weight=1)
        wrap.grid_rowconfigure(1, weight=1)
        self._results_wrap = wrap
        bar = ctk.CTkFrame(wrap, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self._result_tabs = {}
        for key, text, width in (("progress", "Progress", 100),
                                 ("compare", "Backup vs destination", 180)):
            tab = ctk.CTkButton(bar, text=text, width=width, height=30,
                                corner_radius=theme.RADIUS_MD, border_width=1,
                                font=(UI_FONT, 12, "bold"),
                                command=lambda k=key: self._show_results(k))
            # Switching tabs must keep working while a restore runs.
            tab._busy_exempt = True
            tab.pack(side="left", padx=(0, 6))
            self._result_tabs[key] = tab
        self._results_hint = ctk.CTkLabel(bar, text="", font=(UI_FONT, 11),
                                          text_color=TEXT_FAINT)
        self._results_hint.pack(side="left", padx=(8, 0))
        host = ctk.CTkFrame(wrap, fg_color="transparent")
        host.grid(row=1, column=0, sticky="nsew")
        host.grid_columnconfigure(0, weight=1)
        host.grid_rowconfigure(0, weight=1)
        self.ptable = ProgressTable(
            host, height=220,
            empty_text="Nothing restored yet — progress shows here, site by "
                       "site, once you click Restore.")
        self.ptable.grid(row=0, column=0, sticky="nsew")
        self.diff_panel = DiffPanel(host)
        self.diff_panel.grid(row=0, column=0, sticky="nsew")
        self._results_tab = None
        self._show_results("progress")

    def _show_results(self, key):
        if self._advanced_open:
            self._set_advanced(False)
        if key == self._results_tab:
            return
        self._results_tab = key
        for name, pane in (("progress", self.ptable),
                           ("compare", self.diff_panel)):
            _grid_visible(pane, name == key)
        for name, tab in self._result_tabs.items():
            on = name == key
            _configure_changed(
                tab, fg_color=BRAND if on else theme.GHOST,
                hover_color=BRAND_HOVER if on else theme.GHOST_HOVER,
                text_color="#FFFFFF" if on else TEXT_MUTED,
                border_color=BRAND if on else BORDER)
        _configure_changed(self._results_hint, text=_RESULT_HINTS[key])

    # ── screen state ───────────────────────────────────────────────────

    def _toggle_advanced(self):
        self._set_advanced(not self._advanced_open)

    def _set_advanced(self, open_):
        self._advanced_open = bool(open_)
        self._mangle_collapsed = not self._advanced_open
        _grid_visible(self._adv_frame, self._advanced_open)
        # The options need the room; the results come back with Fewer options.
        _grid_visible(self._results_wrap, not self._advanced_open)
        self._paint_advanced_toggle()

    def _paint_advanced_toggle(self):
        if self._advanced_open:
            text = "▾  Fewer options"
        else:
            picked = sum(1 for v in self.restore_vars.values() if v.get())
            text = (f"▸  More options  ·  elements {picked}/"
                    f"{len(self.restore_vars)}  ·  rename  ·  defaults & "
                    "licenses")
        _configure_changed(self._adv_btn, text=text)

    def _set_step(self, key, state):
        if self._badge_state.get(key) == state:
            return
        self._badge_state[key] = state
        badge, glyph, card, num = self._badges[key]
        fill, mark, ink, edge = _STEP_LOOK[state]
        badge.configure(fg_color=fill)
        glyph.configure(text=mark or str(num), text_color=ink)
        card.configure(border_color=edge)

    def _schedule_scope_summary(self, *_):
        if self._summary_job is not None:
            try:
                self.after_cancel(self._summary_job)
            except Exception:
                pass
        self._summary_job = self.after(150, self._update_scope_summary)

    def _update_scope_summary(self):
        """Recompute the 'what will be restored' line from the fields, levels
        and elements — the same scope the restore itself will use — and arm
        or disarm Restore to match."""
        self._summary_job = None
        ok, count, color = False, 0, TEXT_MUTED
        if self._load_state == "loading":
            text = "Reading the backup…"
        elif not self.backup_data:
            text = _SCOPE_IDLE_TEXT
        else:
            levels = {k: v.get() for k, v in self.restore_level_vars.items()}
            scope = _restore_scope(self.backup_data, levels,
                                   self._scope_filters(levels))
            problem = _restore_scope_problem(self.backup_data, scope)
            now = (self._console_var.get(), tuple(scope["indices"]))
            if self._compare_sig not in (None, now):
                self._compare_sig = None
                self._show_compare("The scope changed since the last "
                                   "comparison — compare again to see it "
                                   "against the destination.")
            if problem:
                text, color = "✕  " + problem.replace("\n\n", "\n"), ACCENT
            else:
                ok, count, color = True, len(scope["indices"]), TEXT
                what = _describe_restore_scope(scope, len(self.backup_data))
                if levels.get("global"):
                    what = "Global settings · " + what
                picked = sum(1 for v in self.restore_vars.values() if v.get())
                if picked < len(self.restore_vars):
                    what += f" · {picked} of {len(self.restore_vars)} elements"
                text = "➜  " + what[:1].upper() + what[1:]
        self._scope_ok, self._scope_count = ok, count
        _configure_changed(self._scope_summary, text=text, text_color=color)
        self._paint_advanced_toggle()
        self._apply_state()

    def _apply_state(self):
        """Show, enable and label every control for where the operator is:
        no backup → load one; loaded → Restore; running → Stop / Skip only;
        finished → the results buttons."""
        running = self._run_mode == "running"
        finished = self._run_mode == "done"
        ready = self._load_state == "ready" and bool(self.backup_data)
        checkpoint = getattr(self, "_checkpoint", None) or {}
        remaining = sum(1 for v in checkpoint.values()
                        if v in ("cancelled", "error"))
        failures = any(n.get("failed_items")
                       for n in getattr(self, "_report_nodes", None) or [])
        ledger = bool(getattr(self, "_item_ledger", None))

        _configure_changed(self._browse_btn,
                           **(_GHOST_STYLE if ready else _PRIMARY_STYLE))
        self._set_step("backup", {"ready": "done", "error": "error"}.get(
            self._load_state, "active"))
        _grid_visible(self._secret_row, ready and self._nsec > 0)
        self._set_step("scope", "todo" if not ready
                       else "done" if self._scope_ok else "error")

        can_start = ready and self._scope_ok and not running
        can_resume = finished and remaining > 0
        glyph = "⚡" if self._auto_var.get() else "▶"
        n = self._scope_count
        # Filled green only when Restore is the next step; disabled, or with
        # Resume on offer, it steps back to an outline.
        _configure_changed(
            self._start_btn,
            text=(f"{glyph}  Restore {n:,} node{'' if n == 1 else 's'}"
                  if can_start else f"{glyph}  Restore"),
            state="normal" if can_start else "disabled",
            **(_GO_STYLE if can_start and not can_resume
               else _GHOST_STYLE))
        _grid_visible(self._start_btn, not running)
        _grid_visible(self._stop_btn, running)
        _grid_visible(self._skip_btn, running)
        _grid_visible(self._resume_btn, can_resume)
        if can_resume:
            _configure_changed(self._resume_btn, state="normal",
                               text=f"↻  Resume ({remaining} left)")
        checks = ready and not running and not can_resume
        _grid_visible(self._preflight_btn, checks)
        _grid_visible(self._preview_btn, checks)
        _grid_visible(self._compare_row, ready and not running)
        _configure_changed(
            self._compare_btn,
            state=("normal" if ready and self._scope_ok and not running
                   and not self._comparing else "disabled"),
            text=("⇄  Reading the destination…" if self._comparing
                  else "⇄  Compare with destination…"))
        _grid_visible(self._options_row, not running)
        _grid_visible(self.progress, running or finished)
        _grid_visible(self._after_row, finished)
        if finished:
            _configure_changed(self._full_report_btn, state="normal")
            _configure_changed(self._export_btn, state="normal")
            _grid_visible(self._explain_btn, failures)
            _configure_changed(self._explain_btn,
                               state="normal" if failures else "disabled")
            for btn in (self._gap_btn, self._gap_csv_btn):
                _grid_visible(btn, ledger)
                _configure_changed(btn,
                                   state="normal" if ledger else "disabled")
        _configure_changed(self._console_menu,
                           state="disabled" if running else "normal")

        if running:
            step = "active"
        elif finished and self._run_failed:
            step = "error"
        elif finished and (remaining or failures
                           or getattr(self, "_cancelled", False)):
            step = "warn"
        elif finished:
            step = "done"
        else:
            step = "active" if can_start else "todo"
        self._set_step("run", step)

    def reset_view(self):
        """Back to the first-open look, after Reset All emptied the fields."""
        self._load_state = "ready" if self.backup_data else "empty"
        if not self.backup_data:
            self._nsec = 0
            _configure_changed(self.info_lbl, text=_NO_BACKUP_TEXT,
                               text_color=TEXT_MUTED)
        self._run_mode = "idle"
        self._run_failed = False
        self._run_history = []
        self._item_ledger = []
        self._last_preflight = None
        self._last_preview = None
        self.progress.set(0)
        self._update_scope_summary()

    def _load_typed_path(self):
        path = self.file_entry.get().strip().strip("\"'")
        if path and self._run_mode != "running":
            self._load_file(os.path.expanduser(path))

    def _tick_timer(self):
        if not self._timer_running:
            return
        import time
        elapsed = time.time() - self._timer_start
        m, s = divmod(int(elapsed), 60)
        self._timer_lbl.configure(text=f"{m:02d}:{s:02d}")
        self.after(500, self._tick_timer)

    def _toggle_restore_global(self):
        """When Global is checked, hide scope filters."""
        is_global = self.restore_level_vars["global"].get()
        for w in self._restore_scope_widgets:
            if is_global:
                w.grid_remove()
            else:
                w.grid()
        _grid_visible(self._global_note, is_global)
        self._schedule_scope_summary()

    def _tick_from_backup(self, entry, rows, title, noun, note):
        def fetch(query, limit):
            q = _norm_name(query)
            return [r for r in rows if not q or q in _norm_name(r[1])
                    or q in _norm_name(r[2])][:limit]

        current = entry.get()
        chosen = []
        if _split_scope_names(current):
            hit, _missing = _match_scope_names([r[0] for r in rows], current)
            chosen = [rows[i][0] for i in hit]
        from agent_migrator import _ChoiceDialog
        picked = _ChoiceDialog(self, title, fetch, chosen=chosen, noun=noun,
                               source="this backup", note=note).ask()
        if picked is None:
            return None
        picked = set(picked)
        return [r[0] for r in rows if r[0] in picked]

    def _choose_restore_accounts(self):
        if not self.backup_data:
            messagebox.showinfo("No backup loaded",
                                "Load a backup file first — the list of "
                                "accounts comes from it.")
            return
        accounts = _backup_accounts(self.backup_data)
        if not accounts:
            messagebox.showinfo("No accounts in this backup",
                                "This backup holds no account, site or "
                                "group nodes.")
            return
        rows = [(a["name"], a["name"],
                 f"{a['sites']} site(s) · {a['groups']} group(s)")
                for a in accounts]
        names = self._tick_from_backup(
            self.restore_acct, rows, "Accounts to restore", "account",
            "Only the ticked accounts are restored, with their sites and "
            "groups — no other account is touched. Tick none to restore "
            "every account.")
        if names is None:
            return
        self.restore_acct.delete(0, "end")
        if names:
            self.restore_acct.insert(0, _join_scope_names(names))
        self._update_scope_summary()

    def _choose_restore_sites(self):
        """Tick the site(s) to restore from the loaded backup file; the picks
        go into the Site field, comma-separated, in backup order."""
        if not self.backup_data:
            messagebox.showinfo("No backup loaded",
                                "Load a backup file first — the list of "
                                "sites comes from it.")
            return
        sites = _backup_sites(self.backup_data, self.restore_acct.get())
        if not sites:
            messagebox.showinfo("No sites in this backup",
                                "This backup holds no site or group nodes.")
            return
        rows = [(s["name"], s["name"],
                 f"{', '.join(s['accounts'])} · {s['groups']} group(s)")
                for s in sites]
        names = self._tick_from_backup(
            self.restore_site, rows, "Sites to restore", "site",
            "Only the ticked sites and their groups are restored (plus "
            "their account, if Accounts is ticked) — no other site or "
            "account is touched. Tick none to restore every site.")
        if names is None:
            return
        self.restore_site.delete(0, "end")
        if names:
            self.restore_site.insert(0, _join_scope_names(names))
        self._update_scope_summary()

    def _choose_restore_groups(self):
        if not self.backup_data:
            messagebox.showinfo("No backup loaded",
                                "Load a backup file first — the list of "
                                "groups comes from it.")
            return
        groups = _backup_groups(self.backup_data, self.restore_acct.get(),
                                self.restore_site.get())
        if not groups:
            messagebox.showinfo("No groups in this backup",
                                "This backup holds no group nodes.")
            return
        rows = [(g["name"], g["name"], g["where"]) for g in groups]
        names = self._tick_from_backup(
            self.restore_group, rows, "Groups to restore", "group",
            "Only the ticked groups are restored (plus their site and "
            "account, if those levels are ticked). One name stands for that "
            "group in every chosen site. Tick none to restore every group.")
        if names is None:
            return
        self.restore_group.delete(0, "end")
        if names:
            self.restore_group.insert(0, _join_scope_names(names))
        self._update_scope_summary()

    def _update_indicator(self):
        choice = self._console_var.get()
        if choice == "DESTINATION":
            ctx = self.app.cfg.get_by_role("destination")
            color = ACCENT
            self.app.set_active_console("destination")
        else:
            ctx = self.app.cfg.get_by_role("source")
            color = GREEN
            self.app.set_active_console("source")
        if ctx:
            self._indicator.configure(
                text=f"▶ {ctx.name}  ({ctx.display_url})", text_color=color)
        else:
            self._indicator.configure(
                text=f"▶ {choice} — not connected", text_color=TEXT_MUTED)

    def on_show(self):
        self._update_indicator()
        self._auto_load_latest()
        self._update_scope_summary()

    def _open_set_defaults(self):
        path = self.file_entry.get().strip() or getattr(self.app, "_last_backup_path", None)
        SetDefaultsDialog(self, path, on_save=lambda p: self._load_file(p))

    def _toggle_mangle(self):
        self._set_advanced(self._mangle_collapsed)

    def _auto_load_latest(self):
        """Auto-load the most recent backup JSON. Checks:
        1. Last backup created in this session (from Backup page)
        2. Most recent s1-backup/s1*.json in common directories
        """
        import glob

        # 1) Check if backup page just created a file
        last_path = getattr(self.app, "_last_backup_path", None)
        if last_path and os.path.isfile(last_path):
            current = self.file_entry.get().strip()
            if current == last_path and self.backup_data:
                return
            self._load_file(last_path)
            cli_log(f"Loaded backup from current session: "
                    f"{os.path.basename(last_path)}", "info")
            return

        # 2) Don't re-search if we already have data loaded
        if self.backup_data:
            return

        # 3) Search common directories + subdirectories
        search_dirs = set()
        for d in [
            os.path.expanduser("~"),
            os.path.expanduser("~/Desktop"),
            os.path.expanduser("~/Downloads"),
            os.path.expanduser("~/Documents"),
            os.getcwd(),
            os.path.dirname(os.path.abspath(__file__)),
        ]:
            if os.path.isdir(d):
                search_dirs.add(d)
                # also add parent dir (e.g. if running from s1-gui/)
                parent = os.path.dirname(d)
                if os.path.isdir(parent):
                    search_dirs.add(parent)

        candidates = []
        for d in search_dirs:
            candidates.extend(glob.glob(os.path.join(d, "s1-backup-*.json")))
            candidates.extend(glob.glob(os.path.join(d, "*backup*.json")))
            candidates.extend(glob.glob(os.path.join(d, "s1*.json")))
            # also check one level of subdirs
            candidates.extend(glob.glob(os.path.join(d, "*", "s1-backup-*.json")))
            candidates.extend(glob.glob(os.path.join(d, "*", "*backup*.json")))

        latest = _latest_backup_file(
            f for f in candidates if os.path.isfile(f) and f.endswith(".json"))
        if not latest:
            return
        self._load_file(latest)
        cli_log(f"Auto-loaded: {latest}", "info")

    def _load_file(self, fp):
        """Load a backup JSON file and update the UI.

        A big backup froze the app for seconds because the parse, secret
        scan and integrity walk all ran on the UI thread. The heavy work now
        runs in a worker thread; only the widget updates happen on the main
        thread once it's done."""
        self.file_entry.delete(0, "end")
        self.file_entry.insert(0, fp)
        self._load_seq = getattr(self, "_load_seq", 0) + 1
        seq = self._load_seq
        self._load_state = "loading"
        _configure_changed(self.info_lbl,
                           text=f"Reading {os.path.basename(fp)}…",
                           text_color=INFO)
        self._update_scope_summary()

        def do():
            with open(fp, "r", encoding="utf-8") as f:
                data = json.load(f)
            problem = _backup_file_problem(data)
            if problem:
                raise ValueError(problem)
            nsec = 0
            try:
                from export_utils import count_backup_secrets
                nsec = count_backup_secrets(data)
            except Exception:
                pass
            rep = None
            try:
                from migtools import check_backup_integrity
                rep = check_backup_integrity(data)
            except Exception:
                pass
            return {"data": data, "nsec": nsec, "rep": rep}

        def done(res):
            if seq != self._load_seq:
                return
            self.backup_data = res["data"]
            self._load_state = "ready"
            self._loaded_backup_path = fp
            self._backup_integrity = res["rep"]
            self._renames = []
            self._compare_sig = None
            self._show_compare("")
            # Populate the diff panel so the operator can browse the
            # backup contents *before* clicking restore.
            if hasattr(self, "diff_panel"):
                try:
                    self.diff_panel.set_backup(self.backup_data)
                except Exception:
                    pass
            note, color = "", TEXT
            self._nsec = nsec = res["nsec"]
            if nsec:
                _configure_changed(
                    self._secret_lbl,
                    text=f"⚠  Holds {nsec} secret value"
                         f"{'' if nsec == 1 else 's'} (passwords, tokens, "
                         f"keys)")
            rep = res["rep"]
            if rep is not None:
                for w in rep["warnings"]:
                    cli_log(f"backup integrity: {w}", "warning")
                for e in rep["errors"]:
                    cli_log(f"backup integrity ERROR: {e}", "error")
                if not rep["ok"]:
                    note, color = "   ❌ integrity errors — see the log", WARN
                elif rep["warnings"]:
                    note = (f"   ⚠ {len(rep['warnings'])} integrity "
                            f"warning(s) — see the log")
            _configure_changed(
                self.info_lbl,
                text=f"✓  {_backup_overview(self.backup_data)}{note}",
                text_color=color)
            self._update_scope_summary()

        def fail(e):
            if seq != self._load_seq:
                return
            self.backup_data = None
            self._load_state = "error"
            self._nsec = 0
            _configure_changed(self.info_lbl,
                               text=f"✕  {_load_error_text(e)}",
                               text_color=ACCENT)
            self._update_scope_summary()

        run_async(self, do, done, fail)

    def _export_redacted(self):
        """Save a sanitised copy of the loaded backup (secrets masked), safe
        to share. The in-memory/working backup is not modified."""
        if not self.backup_data:
            messagebox.showwarning("No backup", "Load a backup file first.")
            return
        from export_utils import redact_backup
        redacted, count = redact_backup(self.backup_data)
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        path = filedialog.asksaveasfilename(
            title="Export Redacted Backup Copy",
            initialfile=f"backup-redacted-{ts}",
            defaultextension=".json",
            filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(redacted, f, indent=2, default=str)
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
        except Exception as e:
            cli_log(f"Redacted export error: {e}", "error")
            messagebox.showerror("Export Error", str(e))
            return
        cli_log(f"Redacted copy saved → {os.path.basename(path)} "
                f"({count} secret(s) masked)", "success")
        messagebox.showinfo(
            "Redacted Copy Saved",
            f"Saved a copy with {count} secret value(s) masked:\n{path}\n\n"
            f"Only secrets are masked. Names, email addresses and every "
            f"other value are unchanged, for every scope in the backup — "
            f"including the whole parent account if the backup has one. "
            f"Check it for other customers' data before sharing it.\n\n"
            f"This copy cannot be used to restore those secrets.")

    # ── Snapshot / rollback ───────────────────────────────────────────────
    def _snapshots_dir(self):
        d = os.path.join(os.path.expanduser("~"), ".s1-command-center",
                         "snapshots")
        os.makedirs(d, exist_ok=True)
        try:
            os.chmod(d, 0o700)  # holds full config dumps — owner-only
        except OSError:
            pass
        return d

    def _take_dest_snapshot(self, api, levels, filters, elements):
        """Back up the destination's CURRENT state (same scope + elements the
        restore will touch) to a snapshot file, so a bad restore can be rolled
        back. Reuses the exact backup reader (BackupPage._read_node) so the
        snapshot is byte-compatible with the normal restore loader. Returns the
        saved path, or None if nothing was captured.

        Runs on the restore worker thread (before _run_restore)."""
        bp = self.app.pages.get("Backup Source")
        if bp is None:
            raise RuntimeError("Backup engine unavailable for snapshot")

        nodes = _enumerate_tree(api, filters or {}, levels or {})
        total = len(nodes)
        out_nodes = []
        for idx, n in enumerate(nodes, 1):
            # Honor the Skip button ("⏭ Skip snapshot") — stop capturing and
            # let the restore proceed. Whatever was captured so far is kept.
            if self._skip_element or self._cancelled:
                break
            ntype, sid = n["type"], n["id"]
            scope = (_scope(ntype, sid) if ntype != "global"
                     else {"tenant": "true"})
            # Per-node progress so the snapshot never looks frozen: a full
            # destination backup can take a while, and a single static
            # "Snapshotting…" label reads as a hang. Show which node of how
            # many we're on (and hint that Skip works).
            self.after(0, lambda i=idx, t=total, p=n["path"]:
                       self._status_lbl.configure(
                           text=f"📸 Snapshot {i}/{t}: {p} "
                                f"(Skip to stop)…",
                           text_color=INFO))
            try:
                data = bp._read_node(api, ntype, sid, scope, elements, self.log)
            except Exception as exc:
                cli_log(f"Snapshot: could not read {n['path']}: {exc}",
                        "warning")
                continue
            node = {"path": n["path"], "type": ntype, "data": data}
            # Identity object under the key restore's _resolve_dest_id reads,
            # so the snapshot resolves back onto the SAME destination scopes.
            if ntype == "account":
                node["account"] = {"name": n["account_name"], "id": sid}
            elif ntype == "site":
                node["site"] = {"name": n["site_name"], "id": sid}
                node["account"] = {"name": n["account_name"]}
            elif ntype == "group":
                node["group"] = {"name": n["name"], "id": sid}
                node["site"] = {"name": n["site_name"]}
                node["account"] = {"name": n["account_name"]}
            node["backupMetadata"] = {
                "backupVersion": "gui-snapshot-1",
                "url": getattr(api, "base_url", ""),
                "snapshot": True,
                "start": datetime.now(timezone.utc).isoformat(),
            }
            out_nodes.append(node)

        if not out_nodes:
            return None
        host = (getattr(api, "base_url", "dest") or "dest")
        host = host.replace("https://", "").replace("http://", "").split("/")[0]
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        path = os.path.join(self._snapshots_dir(),
                            f"snapshot-{host}-{ts}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(out_nodes, f, indent=2, default=str)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return path

    def _latest_snapshot(self):
        d = self._snapshots_dir()
        snaps = [os.path.join(d, f) for f in os.listdir(d)
                 if f.startswith("snapshot-") and f.endswith(".json")]
        if not snaps:
            return None
        return max(snaps, key=os.path.getmtime)

    def _load_last_snapshot(self):
        """Load the most recent pre-restore snapshot into the restore loader so
        the operator can review it and restore it to revert the destination."""
        snap = self._latest_snapshot()
        if not snap:
            messagebox.showinfo(
                "No Snapshot",
                "No pre-restore snapshot found. Snapshots are created "
                "automatically before a restore when 'Snapshot first' is "
                "ticked.")
            return
        if not messagebox.askyesno(
                "↩ Rollback",
                f"Load this snapshot of the destination's PREVIOUS state?\n\n"
                f"{os.path.basename(snap)}\n\n"
                "It will become the loaded backup. Review it, make sure the "
                "DESTINATION console is selected, then click Restore to revert "
                "the destination to its pre-restore state."):
            return
        self._load_file(snap)
        cli_log(f"Rollback snapshot loaded → {os.path.basename(snap)}. "
                "Select DESTINATION and click Restore to revert.", "success")

    # ── Pre-flight readiness check (read-only) ────────────────────────────
    def _preflight(self):
        api = self._get_restore_api()
        if not api:
            return
        if not self.backup_data:
            messagebox.showwarning("No backup", "Load a backup file first.")
            return
        if getattr(self, "_preflighting", False):
            return
        self._preflighting = True
        self._preflight_btn.configure(state="disabled")
        self._status_lbl.configure(text="Pre-flight…", text_color=INFO)
        src_api = self.app.source_api
        backup = self.backup_data

        def do():
            from migtools import evaluate_preflight, preflight_verdict
            facts = {}
            try:
                api.get_my_user(); facts["dst_reachable"] = True
            except Exception:
                facts["dst_reachable"] = False
            if src_api is not None:
                try:
                    src_api.get_my_user(); facts["src_reachable"] = True
                except Exception:
                    facts["src_reachable"] = False
            # Destination token expiry / scope (best-effort; field names vary).
            try:
                td = api.get_token_details(api.api_token)
                d = td.get("data", td) if isinstance(td, dict) else {}
                facts["token_expires"] = (
                    d.get("expiresAt") or d.get("expiration")
                    or d.get("expiresAtUtc"))
                scope = (d.get("scope") or d.get("scopeLevel")
                         or d.get("scopeLevels"))
                if isinstance(scope, list):
                    scope = scope[0] if scope else None
                facts["token_scope"] = str(scope).lower() if scope else None
                facts["now"] = datetime.now(timezone.utc).isoformat()
            except Exception:
                pass
            # Deepest target level present in the backup.
            order = ["global", "account", "site", "group"]
            types = [n.get("type") for n in backup if n.get("type") in order]
            if types:
                facts["target_type"] = max(types, key=lambda t: order.index(t))
            # Does the first concrete target scope already exist?
            concrete = next((n for n in backup
                             if n.get("type") != "global"), None)
            if concrete is not None:
                try:
                    _id, found = self._resolve_dest_id_readonly(api, concrete)
                    facts["dest_scope_exists"] = found
                except Exception:
                    pass
            # Which of the backup's accounts are missing on the destination,
            # and will this console even create them? POST /accounts needs
            # Global perms AND an MSSP deployment, so this can fail on a
            # perfectly valid global token.
            try:
                want = {(n.get("account") or {}).get("name")
                        for n in backup if n.get("type") != "global"}
                want.discard(None)
                want.discard("")
                have = {a.get("name") for a in api.get_accounts()}
                missing = sorted(want - have)
                facts["accounts_to_create"] = len(missing)
                if missing:
                    avail, detail = api.account_name_available(missing[0])
                    if avail is None:
                        facts["can_create_accounts"] = (
                            False if "403" in (detail or "") else None)
                        facts["account_create_reason"] = detail
                    else:
                        # name-available answered, so the token can at least
                        # read the accounts admin surface. Whether it may
                        # WRITE is a separate RBAC bit we cannot see, so
                        # leave it unknown rather than guessing.
                        facts["can_create_accounts"] = None
                        facts["account_create_reason"] = (
                            "token can query account names; Accounts.create "
                            "cannot be verified without attempting a write")
            except Exception:
                pass
            checks = evaluate_preflight(facts)
            return checks, preflight_verdict(checks)

        def done(result):
            checks, verdict = result
            self._preflighting = False
            self._preflight_btn.configure(state="normal")
            icon = {"pass": "✅", "warn": "⚠️", "fail": "❌",
                    "info": "ℹ️"}.get(verdict, "")
            self._status_lbl.configure(
                text=f"Pre-flight: {verdict}",
                text_color={"pass": GREEN, "warn": WARN,
                            "fail": ACCENT}.get(verdict, TEXT_MUTED))
            sym = {"pass": "✓", "warn": "⚠", "fail": "✗", "info": "•"}
            lines = [f"{sym.get(c.status, '•')} {c.name}: {c.detail}"
                     for c in checks]
            self._last_preflight = {
                "at": datetime.now(timezone.utc).isoformat(),
                "verdict": verdict, "dest": getattr(api, "base_url", ""),
                "checks": [{"name": c.name, "status": c.status,
                            "detail": c.detail} for c in checks]}
            self._operation_log.append("— Pre-flight —")
            self._operation_log.extend(lines)
            for c in checks:
                cli_log(f"pre-flight {c.status}: {c.name} — {c.detail}",
                        "error" if c.status == "fail"
                        else "warning" if c.status == "warn" else "info")
            messagebox.showinfo(
                f"{icon} Pre-flight: {verdict.upper()}",
                "\n".join(lines) + (
                    "\n\n❌ Resolve the failures before restoring."
                    if verdict == "fail" else ""))

        def fail(e):
            self._preflighting = False
            self._preflight_btn.configure(state="normal")
            self._status_lbl.configure(text=f"Pre-flight error: {str(e)[:40]}",
                                        text_color=ACCENT)
            cli_log(f"Pre-flight failed: {e}", "error")

        run_async(self, do, done, fail)

    # ── Dry-run preview (read-only) ───────────────────────────────────────
    def _resolve_dest_id_readonly(self, api, node):
        """Resolve a backup node to a destination scope id WITHOUT creating
        anything (unlike _resolve_dest_id). Returns (id_or_empty, found_bool).
        Global → ("", True). Missing scope → ("", False)."""
        ntype = node.get("type")
        if ntype == "global":
            return "", True
        a_name = (node.get("account") or {}).get("name")
        s_name = (node.get("site") or {}).get("name")
        g_name = (node.get("group") or {}).get("name")
        try:
            accts = api.get_accounts()
        except Exception:
            return "", False
        acct = next((a for a in accts if a.get("name") == a_name), None)
        if ntype == "account":
            return (str(acct["id"]), True) if acct else ("", False)
        if not acct:
            return "", False
        try:
            sites = api.get_sites(params={"accountIds": acct["id"]})
        except Exception:
            return "", False
        site = next((s for s in sites if s.get("name") == s_name), None)
        if ntype == "site":
            return (str(site["id"]), True) if site else ("", False)
        if not site:
            return "", False
        try:
            groups = api.get_groups(params={"siteIds": site["id"]})
        except Exception:
            return "", False
        grp = next((g for g in groups if g.get("name") == g_name), None)
        return (str(grp["id"]), True) if grp else ("", False)

    def _preview_changes(self):
        """Dry run: compare the loaded backup against the live destination and
        report per-element create/exists counts, writing nothing."""
        api = self._get_restore_api()
        if not api:
            return
        if not self.backup_data:
            messagebox.showwarning("No backup", "Load a backup file first.")
            return
        if getattr(self, "_previewing", False):
            return
        levels = {k: v.get() for k, v in self.restore_level_vars.items()}
        scope = _restore_scope(self.backup_data, levels,
                               self._scope_filters(levels))
        problem = _restore_scope_problem(self.backup_data, scope)
        if problem:
            messagebox.showwarning("Check the restore scope", problem)
            return
        self._previewing = True
        self._preview_btn.configure(state="disabled")
        self._status_lbl.configure(text="Previewing…", text_color=INFO)
        bp = self.app.pages.get("Backup Source")
        reader = bp._read_node if bp is not None else None

        def ui(fn):
            self.after(0, fn)

        def do():
            total_create = total_exists = 0
            missing_scopes = 0
            per_element = {}  # cat -> [create, exists]
            for idx in scope["indices"]:
                node = self.backup_data[idx]
                ntype = node.get("type", "?")
                dest_id, found = self._resolve_dest_id_readonly(api, node)
                bk_sum = _summarize_node_payload(node.get("data") or {})
                if not found:
                    missing_scopes += 1
                    # Whole scope absent → every backed-up item is "new".
                    for cat, cnt, _names in bk_sum:
                        if cnt:
                            per_element.setdefault(cat, [0, 0])[0] += cnt
                            total_create += cnt
                    continue
                dest_data = _fetch_dest_snapshot(api, ntype, dest_id,
                                                 reader=reader)
                if hasattr(self, "diff_panel"):
                    ui(lambda ii=idx, t=ntype, d=dest_data:
                       self.diff_panel.record_dest_snapshot(
                           ii, t, d, "initial"))
                dest_map = {c: (n, names) for c, n, names in
                            _summarize_node_payload(dest_data)}
                for cat, cnt, names in bk_sum:
                    if not cnt:
                        continue
                    dest_cnt, dnames = dest_map.get(cat, (0, []))
                    if names:
                        # Collection: compare item names as a multiset.
                        bc, dc = Counter(names), Counter(dnames)
                        create = sum((bc - dc).values())
                    else:
                        # Presence/config category (no item names): missing on
                        # the destination → would be created.
                        create = max(cnt - dest_cnt, 0)
                    exists = max(cnt - create, 0)
                    slot = per_element.setdefault(cat, [0, 0])
                    slot[0] += create
                    slot[1] += exists
                    total_create += create
                    total_exists += exists
            return {"create": total_create, "exists": total_exists,
                    "missing": missing_scopes, "per_element": per_element,
                    "nodes": len(scope["indices"])}

        def done(res):
            self._previewing = False
            self._preview_btn.configure(state="normal")
            self._status_lbl.configure(
                text=f"Preview: {res['create']} new, {res['exists']} exist",
                text_color=GREEN)
            lines = [
                f"Dry run vs {api.base_url}",
                f"{res['nodes']} node(s) · {res['missing']} scope(s) missing "
                f"on destination (would be created).",
                "",
                f"Items that would be NEWLY created: {res['create']}",
                f"Items that already exist (skipped/overwritten): "
                f"{res['exists']}",
                "",
                "Per element (new / exists):",
            ]
            for cat in sorted(res["per_element"]):
                c, e = res["per_element"][cat]
                if c or e:
                    lines.append(f"  • {_cat_label(cat)}: {c} new / {e} exist")
            self._last_preview = {
                "at": datetime.now(timezone.utc).isoformat(),
                "dest": getattr(api, "base_url", ""),
                "create": res["create"], "exists": res["exists"],
                "missing": res["missing"], "nodes": res["nodes"],
                "per_element": [
                    {"label": _cat_label(cat), "create": c, "exists": e}
                    for cat, (c, e) in sorted(res["per_element"].items())
                    if c or e]}
            self._operation_log.append("— Dry-run preview —")
            self._operation_log.extend(lines)
            cli_log("Dry-run preview complete (nothing was written).",
                    "success")
            self._show_results("compare")
            messagebox.showinfo("Preview — Dry Run (no changes made)",
                                "\n".join(lines))

        def fail(e):
            self._previewing = False
            self._preview_btn.configure(state="normal")
            self._status_lbl.configure(text=f"Preview error: {str(e)[:40]}",
                                        text_color=ACCENT)
            cli_log(f"Preview failed: {e}", "error")

        run_async(self, do, done, fail)

    def _mangle_rename(self):
        """Rename accounts/sites/groups in the loaded backup data.
        Matches the CLI tool's mangle rename logic exactly:
          "Old Account/Old Site" → "New Account/New Site"
          "Old Account" → "New Account"
          "Old Account/Old Site/Old Group" → "New Account/New Site/New Group"
        Source and target must have the same number of path components.
        """
        if not self.backup_data:
            cli_log("No backup loaded. Browse for a file first.", "error")
            return
        source = self.mangle_src.get().strip()
        target = self.mangle_dst.get().strip()
        if not source or not target:
            cli_log("Fill both Source Name and New Name fields.", "error")
            return

        src_parts = source.split("/")
        tgt_parts = target.split("/")

        if len(src_parts) != len(tgt_parts):
            cli_log(f"Source has {len(src_parts)} parts, target has "
                    f"{len(tgt_parts)} — must be the same depth.\n"
                    f"Examples:\n"
                    f"  Account only: 'OldAcct' → 'NewAcct'\n"
                    f"  Account+Site: 'OldAcct/OldSite' → 'NewAcct/NewSite'\n"
                    f"  Keep account: 'Acct/OldSite' → 'Acct/NewSite'",
                    "error")
            return

        if len(src_parts) == 0 or len(src_parts) > 3:
            cli_log("Path must have 1-3 components (account, site, group).",
                    "error")
            return

        src_acct = src_parts[0] if len(src_parts) >= 1 else ""
        src_site = src_parts[1] if len(src_parts) >= 2 else ""
        src_group = src_parts[2] if len(src_parts) >= 3 else ""
        to_acct = tgt_parts[0] if len(tgt_parts) >= 1 else ""
        to_site = tgt_parts[1] if len(tgt_parts) >= 2 else ""
        to_group = tgt_parts[2] if len(tgt_parts) >= 3 else ""

        count = 0
        for node in self.backup_data:
            ntype = node.get("type", "")
            orig_path = node.get("path", "")
            path_parts = orig_path.rstrip("/").split("/")
            in_acct = path_parts[0] if len(path_parts) >= 1 else ""
            in_site = path_parts[1] if len(path_parts) >= 2 else ""
            in_group = path_parts[2] if len(path_parts) >= 3 else ""
            out_acct, out_site, out_group = in_acct, in_site, in_group

            if ntype == "global":
                continue

            if ntype == "account":
                if in_acct == src_acct:
                    out_acct = to_acct
                    node.get("account", {})["name"] = out_acct
                    new_path = f"{out_acct}/"
                else:
                    continue

            elif ntype == "site":
                if in_acct == src_acct:
                    out_acct = to_acct
                    if src_site and in_site == src_site:
                        out_site = to_site
                        node.get("site", {})["name"] = out_site
                    new_path = f"{out_acct}/{out_site}"
                else:
                    continue

            elif ntype == "group":
                if in_acct == src_acct:
                    out_acct = to_acct
                    if src_site and in_site == src_site:
                        out_site = to_site
                        if src_group and in_group == src_group:
                            out_group = to_group
                            node.get("group", {})["name"] = out_group
                    new_path = f"{out_acct}/{out_site}/{out_group}"
                else:
                    continue
            else:
                continue

            if node.get("path") != new_path:
                cli_log(f"  {ntype}: {orig_path} → {new_path}", "info")
                node["path"] = new_path
                count += 1

        if not hasattr(self, "_renames"):
            self._renames = []
        self._renames.append({"from": source, "to": target, "count": count,
                              "at": datetime.now(timezone.utc).isoformat()})
        self.mangle_status.configure(
            text=f"Renamed {count} node(s)", text_color=GREEN)
        cli_log(f"Mangle rename: '{source}' → '{target}' — "
                f"{count} nodes updated", "success")
        self._update_scope_summary()

    # ── Compare with the destination (read-only until a rename) ───────────
    def _show_compare(self, text, color=TEXT_MUTED):
        _configure_changed(self._compare_lbl, text=text, text_color=color)

    def _compare_with_destination(self, api=None):
        """Read the destination and open the backup-vs-destination window:
        every account, site and group this restore touches beside what the
        destination has, what each is restored into or created as — and
        renames that make a backup scope match. Nothing is written: renames
        change the loaded backup, and only when they are applied."""
        if not self.backup_data or self._comparing:
            return
        levels = {k: v.get() for k, v in self.restore_level_vars.items()}
        scope = _restore_scope(self.backup_data, levels,
                               self._scope_filters(levels))
        problem = _restore_scope_problem(self.backup_data, scope)
        if problem:
            messagebox.showwarning("Check the restore scope", problem)
            return
        from restore_compare import (RestoreComparison, RestoreCompareDialog,
                                     backup_accounts, describe, read_account,
                                     read_destination)
        names = backup_accounts(self.backup_data, scope["indices"])
        if not names:
            self._show_compare("Only global settings are in this restore — "
                               "there is no account, site or group to "
                               "compare.")
            return
        api = api or self._get_restore_api()
        if not api:
            return
        console = self._console_var.get()
        ticket = (getattr(self, "_acct_id", "") or "").strip()
        backup, indices = self.backup_data, list(scope["indices"])
        self._comparing = True
        self._show_compare(f"Reading the {console} console…", INFO)
        self._apply_state()

        def done(dest):
            self._comparing = False
            self._apply_state()
            if self.backup_data is not backup:
                self._show_compare("")
                return
            cmp = RestoreComparison(backup, indices, dest, account_id=ticket,
                                    items=_node_item_count)
            line, tone = describe(cmp, console)
            self._compare_sig = (console, tuple(indices))
            self._show_compare(line, {"info": INFO, "warn": WARN}.get(tone,
                                                                    GREEN))
            cli_log(f"Restore compare — {line}", "info")
            RestoreCompareDialog(self, cmp, self._after_compare,
                                 loader=lambda acct: read_account(api, acct),
                                 console=console)

        def fail(exc):
            self._comparing = False
            self._apply_state()
            detail = str(getattr(exc, "detail", "") or exc)
            self._show_compare(f"✕  Couldn't read the {console} console, so "
                               f"nothing was compared: {detail[:200]}", ACCENT)

        run_async(self, lambda: read_destination(api, names,
                                                 account_id=ticket),
                  done, fail)

    def _after_compare(self, renames):
        """Apply the comparison's renames to the loaded backup — the edit
        Rename in the backup makes — and keep the Account / Site / Group
        fields on the renamed scopes."""
        if not self.backup_data or not renames:
            return
        from restore_compare import rename_in_backup
        done = rename_in_backup(self.backup_data, renames)
        when = datetime.now(timezone.utc).isoformat()
        if not hasattr(self, "_renames"):
            self._renames = []
        for r in done:
            self._renames.append({"from": r["from"], "to": r["to"],
                                  "count": r["count"], "at": when})
            cli_log(f"  {r['kind']}: {r['from']} → {r['to']} "
                    f"({r['count']} node(s))", "info")
        self._follow_renames(done)
        nodes = sum(r["count"] for r in done)
        cli_log(f"Compare renames: {len(done)} scope(s) renamed in the backup "
                f"— {nodes} node(s) updated", "success")
        self._compare_sig = None
        self._show_compare(
            f"✓  Renamed {len(done)} scope{'' if len(done) == 1 else 's'} in "
            f"the backup ({nodes} node{'' if nodes == 1 else 's'}). Compare "
            f"again to check, then restore.", GREEN)
        self._update_scope_summary()

    def _follow_renames(self, done):
        """Point the Account / Site / Group fields at the new names of the
        scopes they named, so the restore still picks them."""
        fields = {"account": self.restore_acct, "site": self.restore_site,
                  "group": self.restore_group}
        for r in done:
            entry = fields[r["kind"]]
            old, new = r["from"].split("/")[-1], r["to"].split("/")[-1]
            text = entry.get().strip()
            if not text:
                continue
            if _norm_name(text) == _norm_name(old):
                names = [new]
            else:
                parts = _split_scope_names(text)
                if not any(_norm_name(n) == _norm_name(old) for n in parts):
                    continue
                names = [new if _norm_name(n) == _norm_name(old) else n
                         for n in parts]
            value = _join_scope_names(names)
            if value != text:
                entry.delete(0, "end")
                entry.insert(0, value)

    def _set_target_context(self):
        """Set restoreToContext in all backup nodes to the selected console."""
        if not self.backup_data:
            cli_log("No backup loaded. Browse for a file first.", "error")
            return
        choice = self._console_var.get().lower()
        ctx = self.app.cfg.get_by_role(
            "destination" if choice == "destination" else "source")
        if not ctx:
            cli_log(f"No {choice.upper()} console connected.", "error")
            return

        count = 0
        for node in self.backup_data:
            meta = node.get("backupMetadata")
            if meta is None:
                node["backupMetadata"] = {}
                meta = node["backupMetadata"]
            meta["restoreToContext"] = ctx.name
            meta["restoreToUrl"] = ctx.url
            count += 1

        self.mangle_status.configure(
            text=f"Target set → {ctx.name} ({count} nodes)", text_color=GREEN)
        cli_log(f"Set target context: {ctx.name} ({ctx.display_url}) — "
                f"{count} nodes updated", "success")

    def _browse(self):
        fp = filedialog.askopenfilename(
            filetypes=[("JSON", "*.json")], title="Select backup file")
        if not fp:
            return
        self._load_file(fp)

    def _get_restore_api(self):
        """Return the API for the selected console, with a warning if non-default."""
        choice = self._console_var.get()
        if choice == "DESTINATION":
            api = self.app.dest_api
            if not api:
                cli_log("No DESTINATION console connected.", "error")
                return None
            return api
        else:
            api = self.app.source_api
            if not api:
                cli_log("No SOURCE console connected.", "error")
                return None
            if not messagebox.askyesno(
                    "Non-standard direction",
                    "You are about to RESTORE to the SOURCE console.\n"
                    "Normally restores go to DESTINATION.\n\n"
                    "Are you sure you want to continue?"):
                return None
            return api

    def _skip_current_element(self):
        self._skip_element = True
        self._skip_btn.configure(state="disabled")
        cli_log("Skip requested — jumping to next element…", "warning")

    def _set_skip_label(self, label: str):
        """Rename the Skip button so it names the element/phase currently
        running (e.g. '⏭ Skip policy'), giving the operator a clear picture
        of what a Skip click will jump past. Safe to call from the restore
        worker thread — the widget update is marshalled to the UI thread."""
        text = _skip_button_text(label)
        self.after(0, lambda: self._skip_btn.configure(text=text))

    def _stop(self):
        self._cancelled = True
        self._stop_btn.configure(state="disabled")
        self._skip_btn.configure(state="disabled")
        self._status_lbl.configure(text="Stopping…", text_color=WARN)
        cli_log("Restore stop requested — finishing current node…", "warning")

    def _set_ui_running(self, running: bool):
        # Lock the rest of the app while a restore runs — only Stop, Skip
        # Element (and the OUTPUT drawer) stay clickable. The buttons this page
        # owns are exempted here and managed explicitly just below.
        self.app.set_busy(running, allow=(
            self._start_btn, self._resume_btn,
            self._stop_btn, self._skip_btn, self._export_btn,
            self._explain_btn, self._gap_btn, self._gap_csv_btn,
            self._full_report_btn))
        if running:
            self._run_mode = "running"
            self._run_failed = False
            self._stop_btn.configure(state="normal")
            self._skip_btn.configure(state="normal", text=_SKIP_DEFAULT)
            self._status_lbl.configure(text="Restore running…",
                                        text_color=INFO)
            self._show_results("progress")
        else:
            self._run_mode = "done"
            self._stop_btn.configure(state="disabled")
            self._skip_btn.configure(state="disabled", text=_SKIP_DEFAULT)
        self._apply_state()

    def _open_structure_ops_for_rename(self, src_name, dst_name=""):
        """Expand Structure Operations and prefill the Mangle Rename fields so
        the operator can rename the backup's account to the destination's."""
        if getattr(self, "_mangle_collapsed", False):
            self._toggle_mangle()
        try:
            self.mangle_src.delete(0, "end")
            self.mangle_src.insert(0, src_name or "")
            if dst_name:
                self.mangle_dst.delete(0, "end")
                self.mangle_dst.insert(0, dst_name)
            self.mangle_status.configure(
                text="Rename the account to match the destination, then Restore.",
                text_color=WARN)
            (self.mangle_dst if dst_name else self.mangle_src).focus_set()
        except Exception:
            pass

    def _check_account_name_match(self, api):
        """Before restoring, warn if NONE of the backup's account names exist on
        the destination console — that usually means the operator forgot to
        Mangle Rename the source account to the destination account name, and a
        restore would create a brand-new account instead of landing on the
        intended one. Returns "abort" if the restore should stop, else "ok"."""
        self._dest_empty = False
        # Distinct account names referenced by non-global nodes in the backup.
        backup_accts = []
        for n in self.backup_data:
            if n.get("type") == "global":
                continue
            nm = (n.get("account") or {}).get("name")
            if nm and nm not in backup_accts:
                backup_accts.append(nm)
        if not backup_accts:
            return "ok"
        try:
            dest = api.get_accounts()
        except Exception:
            return "ok"   # network hiccup — don't block the restore
        dest_names = [a.get("name") for a in dest if a.get("name")]
        self._dest_empty = not dest_names
        if not dest_names:
            return "ok"   # nothing to rename into; the account will be created
        # If ANY backup account already exists on the destination, assume the
        # mapping is intentional and don't nag.
        if any(nm in dest_names for nm in backup_accts):
            return "ok"

        src = backup_accts[0]
        dst_preview = dest_names[0] if len(dest_names) == 1 else ""
        dest_list = ", ".join(f'"{d}"' for d in dest_names[:5])
        if len(dest_names) > 5:
            dest_list += ", …"
        msg = (
            f'The backup\'s account "{src}" doesn\'t exist on the '
            f"{self._console_var.get()} console.\n\n"
            f"Destination account(s): {dest_list}\n\n"
            "If you meant to restore INTO an existing account, rename it in "
            "the backup first so the names match — otherwise a NEW account "
            f'named "{src}" will be created.\n\n'
            "Compare the backup with the destination now?\n\n"
            "  • Yes — compare, and rename before restoring\n"
            "  • No — continue and create it as-is\n"
            "  • Cancel — stop")
        ans = messagebox.askyesnocancel("Account name mismatch", msg)
        if ans is None:
            return "abort"                      # Cancel
        if ans:                                 # Yes → redirect to rename
            self._compare_with_destination(api)
            cli_log(
                f'Restore paused — account "{src}" isn\'t on the destination '
                f'(closest: "{dst_preview or dest_names[0]}"). Compare, rename '
                "it to the destination's account, then Restore again.",
                "warning")
            return "abort"
        return "ok"                             # No → continue as-is

    def _scope_filters(self, levels):
        """The Account / Site / Group fields as restore filters, for Restore,
        Auto Restore, Resume and Preview alike. The fields are hidden while
        Global is ticked, and a hidden field must not narrow the run."""
        if levels.get("global"):
            return {"account": "", "site": "", "group": ""}
        return {"account": self.restore_acct.get().strip(),
                "site": self.restore_site.get().strip(),
                "group": self.restore_group.get().strip()}

    def _start_restore(self, auto=False, confirm=None):
        api = self._get_restore_api()
        if not api:
            return
        if not self.backup_data:
            messagebox.showwarning("No backup", "Load a backup file first.")
            return

        # auto-set target context to match the selected console
        choice = self._console_var.get().lower()
        ctx = self.app.cfg.get_by_role(
            "destination" if choice == "destination" else "source")
        if ctx:
            for node in self.backup_data:
                meta = node.get("backupMetadata")
                if meta is None:
                    node["backupMetadata"] = {}
                    meta = node["backupMetadata"]
                meta["restoreToContext"] = choice
                meta["restoreToUrl"] = ctx.url
            cli_log(f"Auto-set target context → {ctx.name} ({choice})", "info")

        levels = {k: v.get() for k, v in self.restore_level_vars.items()}
        scope_filters = self._scope_filters(levels)
        scope = _restore_scope(self.backup_data, levels, scope_filters)
        problem = _restore_scope_problem(self.backup_data, scope)
        if problem:
            self._is_resuming = False
            cli_log(f"Restore not started — {problem.splitlines()[0]}",
                    "error")
            messagebox.showwarning("Check the restore scope", problem)
            return
        scope_line = _describe_restore_scope(scope, len(self.backup_data))
        account_note = _restore_account_warning(self.backup_data, scope,
                                                scope_filters)
        target = self._console_var.get()
        if confirm is None:
            confirm = not auto
        if confirm:
            guide = getattr(self.app, "guide", None)
            if (guide is not None and not auto and target == "DESTINATION"
                    and not guide.allow("restore")):
                return
            # Guard: if none of the backup's account names exist on the
            # destination, the operator probably forgot to Mangle Rename the
            # account (Structure Operations). Offer to jump there.
            if self._check_account_name_match(api) == "abort":
                return
            if levels.get("global"):
                if not messagebox.askyesno(
                        "⚠️ Global Restore",
                        "Global is checked — this will restore the ENTIRE console's "
                        "global-level configuration.\n\n"
                        "Are you sure you want to include Global?"):
                    return

            unattended = (
                "Unattended: it won't stop to ask — missing accounts are "
                "created and every prompt is answered for you.\n\n"
                if auto else "")
            lead = (f"The {target} console has no accounts yet — this "
                    f"restore will create everything from the backup file"
                    + (" and overwrite its global settings"
                       if levels.get("global") else "") + "."
                    if getattr(self, "_dest_empty", False) else
                    f"This will OVERWRITE settings on the {target} console.")
            note = f"⚠ {account_note}\n\n" if account_note else ""
            if not messagebox.askyesno(
                    "⚠️ Confirm Restore",
                    f"{lead}\n\n"
                    f"Restoring: {scope_line}\n\n{note}{unattended}"
                    "This is potentially destructive. Only do this on a target "
                    "you intend to configure.\n\nProceed?"):
                return
        if auto:
            cli_log(f"⚡ Auto Restore — no prompts, on {target}. "
                    f"Restoring: {scope_line}", "cmd")
            if account_note:
                cli_log(f"⚠ {account_note}", "warning")

        elements = [k for k, v in self.restore_vars.items() if v.get()]
        import time as _time
        if getattr(self, "_is_resuming", False) and \
                getattr(self, "_report_meta", None):
            self._run_history = list(getattr(self, "_run_history", [])) + [{
                "meta": dict(self._report_meta),
                "nodes": list(getattr(self, "_report_nodes", [])),
                "ledger": list(getattr(self, "_item_ledger", [])),
                "log": list(getattr(self, "_operation_log", []))}]
        else:
            self._run_history = []
        self.ptable.clear()
        self._operation_log = []
        self._skip_make_default_ids: set = set()  # sites created as Scenario B (no default override)
        self._auto_create_accounts = auto  # auto mode creates all accounts without asking
        self._auto_mode = auto  # suppresses all interactive prompts
        # _resume_checkpoint is set by _resume_restore() before calling
        # _start_restore(). For fresh starts, clear it so nothing is skipped.
        _was_resuming = getattr(self, "_is_resuming", False)
        if not hasattr(self, "_resume_checkpoint") or not _was_resuming:
            self._resume_checkpoint = {}
        self._is_resuming = False
        # Maps a resolved site's backup path -> destination site id. Groups
        # use this to find their parent site by the SAME identity that was
        # actually resolved/created — instead of re-looking-up by source name,
        # which breaks when the site was mapped onto (or renamed from) the
        # destination's existing "Default site".
        self._resolved_site_ids: dict = {}
        # Maps a backup node path -> list of failed_item dicts raised during
        # destination resolution (e.g. a default-site rename that the API
        # rejected). Merged into the node's failed_items so they show up in
        # the "Explain Errors" issues report instead of only the verbose log.
        self._resolve_issues: dict = {}
        self._report_nodes = []   # structured per-node report data
        # One row per ITEM the restore touched — the counts in the results
        # table ('43 new') can't answer "which 2 of my 45 exclusions are
        # missing?". The Gap Report groups these into per-element tabs.
        self._item_ledger = []
        self._report_meta = {     # report metadata
            "source_url": "",
            "dest_url": api.base_url,
            "dest_console": target,
            "customer": (ctx.name if ctx else target),
            "total_nodes": len(scope["indices"]),
            "backup_nodes": len(self.backup_data),
            "scope": scope_line,
            "elements": elements,
            "filters": scope_filters,
            "levels": levels,
            "start_time": datetime.now(timezone.utc).isoformat(),
            "unattended": bool(auto),
            "resumed": bool(_was_resuming),
            "snapshot_requested": bool(
                getattr(self, "_snapshot_var", None) is not None
                and self._snapshot_var.get() and not _was_resuming),
            "app_version": APP_VERSION,
        }
        # get source URL from backup metadata
        for n in self.backup_data:
            m = n.get("backupMetadata", {})
            if m.get("url"):
                self._report_meta["source_url"] = m["url"]
                break
        self._cancelled = False
        self._skip_element = False
        self._acct_create_error = None
        self.progress.set(0)
        self._timer_start = _time.time()
        self._timer_running = True
        self._tick_timer()
        self._set_ui_running(True)
        cli_log(f"Starting restore to {target} console "
                f"({len(scope['indices'])} of {len(self.backup_data)} "
                f"nodes)…", "cmd")

        # Snapshot the destination's current state before overwriting it, so
        # a bad restore can be rolled back. Skipped on resume (the snapshot was
        # already taken on the original run) and when the operator unticks it.
        take_snapshot = (getattr(self, "_snapshot_var", None) is not None
                         and self._snapshot_var.get()
                         and not _was_resuming)

        def do():
            if take_snapshot:
                self._set_skip_label("snapshot")
                self.after(0, lambda: self._status_lbl.configure(
                    text="📸 Snapshot: backing up destination "
                         "(for rollback)…", text_color=INFO))
                try:
                    snap = self._take_dest_snapshot(
                        api, levels, scope_filters, elements)
                    if snap:
                        self._report_meta["snapshot_path"] = snap
                        self._operation_log.append(
                            f"📸 Destination snapshot saved → {snap}")
                        cli_log(f"Destination snapshot saved → "
                                f"{os.path.basename(snap)} "
                                f"(use Rollback to revert)", "success")
                    else:
                        self._operation_log.append(
                            "📸 Snapshot captured no nodes (nothing to roll "
                            "back to).")
                except Exception as exc:
                    # Best-effort insurance — don't abort the restore, but make
                    # the failure loud so the operator knows rollback is off.
                    self._operation_log.append(
                        f"⚠ Destination snapshot FAILED: {exc} — "
                        f"rollback will not be available.")
                    cli_log(f"Destination snapshot failed: {exc}", "error")
                    self._report_meta["snapshot_error"] = str(exc)[:300]
                # A Skip clicked during the (potentially long) snapshot phase
                # leaves _skip_element set and the button disabled. Clear both
                # so the restore itself stays fully skippable; the partial
                # snapshot that was captured is still saved.
                if self._skip_element:
                    self._skip_element = False
                    self._operation_log.append(
                        "    ⏭ snapshot: skipped remaining by user request "
                        "(partial snapshot saved)")
                self.after(0, lambda: self._skip_btn.configure(
                    state="normal", text=_SKIP_DEFAULT))
                # Snapshot phase is done — clear its status text so the
                # lingering "📸 Snapshot…" label doesn't make the actual
                # restore look like it's still snapshotting.
                self.after(0, lambda: self._status_lbl.configure(
                    text="Restoring…", text_color=INFO))
            # Cache accounts/sites/groups listings for the whole run — the
            # resolver checks them against every node and the raw lists
            # barely change (only when WE create a scope, which invalidates
            # the matching kind). Disabled again in done()/fail().
            api.enable_scope_cache()
            return self._run_restore(api, self.backup_data, elements,
                                     levels, scope_filters)

        def done(count):
            import time as _t
            api.disable_scope_cache()
            self._timer_running = False
            self._set_ui_running(False)
            elapsed = _t.time() - self._timer_start
            m, s = divmod(int(elapsed), 60)
            if self._cancelled:
                self._timer_lbl.configure(
                    text=f"⊘ {m:02d}:{s:02d}", text_color=WARN)
                self._status_lbl.configure(
                    text=f"Stopped — {count} nodes restored",
                    text_color=WARN)
            else:
                self._timer_lbl.configure(
                    text=f"✓ {m:02d}:{s:02d}", text_color=GREEN)
                self._status_lbl.configure(
                    text=f"Done — {count} nodes",
                    text_color=GREEN)
            self._report_meta["end_time"] = datetime.now(timezone.utc).isoformat()
            self._report_meta["elapsed"] = f"{m}m {s}s"
            self._report_meta["restored_count"] = count
            self._report_meta["cancelled"] = self._cancelled
            self._operation_log.append(
                f"Restore: {count} nodes in {m}m {s}s")
            self.progress.set(1)
            self.app.set_status("Restore complete")
            cli_log(f"Restore: {count} nodes in {m}m {s}s", "success")
            self.app.log_audit(
                "restore", console=target,
                url=self._report_meta.get("dest_url", ""), nodes=count,
                elements=len(elements),
                snapshot=os.path.basename(
                    self._report_meta.get("snapshot_path", "")) or None,
                cancelled=self._cancelled)
            if not self._cancelled:
                try:
                    self._show_completion_popup()
                except Exception as _e:
                    cli_log(f"Completion popup error: {_e}", "warning")

        def fail(e):
            api.disable_scope_cache()
            self._timer_running = False
            self._run_failed = True
            self._report_meta["end_time"] = \
                datetime.now(timezone.utc).isoformat()
            self._report_meta["run_failed"] = True
            self._report_meta["error"] = str(e)[:500]
            self._set_ui_running(False)
            self._timer_lbl.configure(text="✗ failed", text_color=ACCENT)
            self._status_lbl.configure(text=f"Error: {str(e)[:40]}",
                                        text_color=ACCENT)
            cli_log(f"Restore failed: {e}", "error")

        run_async(self, do, done, fail)

    def _resume_restore(self):
        """Resume a previously stopped/failed restore from where it left off.
        Nodes marked 'done' in the checkpoint are skipped; everything else
        (cancelled, error, skipped) is retried."""
        cp = getattr(self, "_checkpoint", {})
        if not cp:
            messagebox.showinfo("Nothing to Resume",
                                "No previous restore run to resume from.")
            return
        done_count = sum(1 for v in cp.values() if v == "done")
        remaining = sum(1 for v in cp.values() if v in ("cancelled", "error"))
        if remaining == 0:
            messagebox.showinfo("Nothing to Resume",
                                "All nodes completed — nothing to resume.")
            return
        if not messagebox.askyesno(
                "↻ Resume Restore",
                f"Previous run: {done_count} done, {remaining} remaining "
                f"(cancelled/error).\n\n"
                f"Resume will skip already-completed nodes and retry "
                f"the rest.\n\nContinue?"):
            return
        # Store checkpoint as resume source and re-launch with auto mode
        self._resume_checkpoint = dict(cp)
        self._is_resuming = True
        self._start_restore(auto=True)

    def _show_completion_popup(self):
        """Show a celebratory 'Migration Completed' dialog summarising the
        run for the destination customer. Triggered automatically when a
        restore finishes (not cancelled)."""
        meta = getattr(self, "_report_meta", {}) or {}
        nodes = getattr(self, "_report_nodes", []) or []
        total_failed, error_nodes = _failure_counts(nodes)
        restored = meta.get("restored_count", 0)
        total = meta.get("total_nodes", 0)
        customer = (meta.get("customer") or meta.get("dest_console")
                    or "the destination")
        elements = meta.get("elements", []) or []
        elapsed = meta.get("elapsed", "?")
        clean = total_failed == 0
        # Everything the run touched but did NOT put on the destination —
        # failures, scope skips, inventory-only and un-migratable settings.
        gap = self._build_gap_report()
        not_migrated = gap.get("totals", {}).get("missing", 0)

        def _fmt_ts(iso: str) -> str:
            if not iso:
                return "?"
            try:
                return (datetime.fromisoformat(iso.replace("Z", "+00:00"))
                        .astimezone()
                        .strftime("%Y-%m-%d %H:%M:%S"))
            except Exception:
                return iso

        win = ctk.CTkToplevel(self)
        win.title("Migration Complete")
        win.configure(fg_color=CARD_ELEVATED)
        win.resizable(False, False)
        w, h = 560, 650

        # ── Header banner ──
        accent = GREEN if clean else WARN
        banner = ctk.CTkFrame(win, fg_color=CARD, corner_radius=0)
        banner.pack(fill="x")
        ctk.CTkLabel(
            banner,
            text="✓  Migration Completed Successfully" if clean
            else "✓  Migration Completed — with warnings",
            font=(UI_FONT, 19, "bold"), text_color=accent).pack(
            anchor="w", padx=24, pady=(18, 0))
        ctk.CTkLabel(
            banner, text=f"for  {customer}",
            font=(UI_FONT, 15), text_color=TEXT).pack(
            anchor="w", padx=24, pady=(2, 18))

        rows = [
            ("Destination", meta.get("dest_console", "?")),
            ("Destination URL", meta.get("dest_url", "?")),
            ("Source", meta.get("source_url", "?") or "—"),
            ("Nodes restored", f"{restored} of {total}"),
            ("Elements migrated", f"{len(elements)} type(s)"),
            ("Duration", elapsed),
            ("Failures",
             "None 🎉" if clean
             else f"{total_failed} item(s) across {error_nodes} node(s)"),
            ("Not migrated",
             "Nothing — everything landed" if not not_migrated
             else f"{not_migrated} item(s) — open the Gap Report for the "
                  f"exact list"),
            ("Started", _fmt_ts(meta.get("start_time", ""))),
            ("Finished", _fmt_ts(meta.get("end_time", ""))),
        ]

        # Plain-text version of the whole report for one-click copy.
        # First line = Jira mention placeholder for the migration team (edit
        # after pasting so Jira resolves the @-mentions), followed by the
        # standard completion sentence with the tool version + scope name.
        scope_name = customer
        report_text = "\n".join(
            ["cc: @migration-team",
             f"Migration was completed with S1 Command Center v{APP_VERSION} "
             f"for the {scope_name}",
             ""]
            + [f"Migration {'Completed Successfully' if clean else 'Completed — with warnings'}",
               f"for {customer}", ""]
            + [f"{k}: {v}" for k, v in rows]
            + (["", "Elements: " + ", ".join(elements)] if elements else []))

        # ── Buttons (packed at the bottom FIRST so they are always
        #    visible — the expanding card below takes the remaining space) ──
        btns = ctk.CTkFrame(win, fg_color="transparent")
        btns.pack(side="bottom", fill="x", padx=20, pady=(0, 16))

        copy_status = ctk.CTkLabel(btns, text="", font=(UI_FONT, 11),
                                   text_color=GREEN)
        copy_status.pack(side="left", padx=(2, 0))

        def _copy_report():
            try:
                win.clipboard_clear()
                win.clipboard_append(report_text)
                copy_status.configure(text="Copied ✓")
                win.after(2000, lambda: copy_status.configure(text=""))
            except Exception as _e:
                copy_status.configure(text=f"Copy failed: {_e}",
                                      text_color=ACCENT)

        ctk.CTkButton(
            btns, text="Close", width=90, height=38,
            fg_color=NEUTRAL, hover_color=NEUTRAL_HOVER,
            command=win.destroy).pack(side="right", padx=(8, 0))
        ctk.CTkButton(
            btns, text="📋  Copy All", width=130, height=38,
            fg_color=GREEN, hover_color=GREEN_HOVER,
            command=_copy_report).pack(side="right", padx=(8, 0))
        ctk.CTkButton(
            btns, text="📄  Export Log", width=130, height=38,
            fg_color=BRAND, hover_color=BRAND_HOVER,
            command=self._export).pack(side="right", padx=(8, 0))
        if getattr(self, "_item_ledger", []):
            ctk.CTkButton(
                btns, text="⬇ CSV", width=80, height=38,
                fg_color=NEUTRAL, hover_color=NEUTRAL_HOVER,
                command=self._export_gap_csv).pack(side="right", padx=(8, 0))
            ctk.CTkButton(
                btns, text="🧩  Gap Report", width=140, height=38,
                fg_color=WARN if not_migrated else NEUTRAL,
                hover_color=WARN_HOVER if not_migrated else NEUTRAL_HOVER,
                command=self._export_gap_report).pack(
                side="right", padx=(8, 0))
        if total_failed:
            ctk.CTkButton(
                btns, text="🛟  Explain Errors", width=150, height=38,
                fg_color=WARN, hover_color=WARN_HOVER,
                command=self._show_errors_dialog).pack(
                side="right", padx=(8, 0))
        ctk.CTkButton(
            win, text="📊  Open the full migration report", height=40,
            font=(UI_FONT, 13, "bold"), fg_color=BRAND,
            hover_color=BRAND_HOVER,
            command=self._export_full_report).pack(
            side="bottom", fill="x", padx=20, pady=(0, 10))

        # ── Detail card (fills the space between banner and buttons) ──
        card = ctk.CTkFrame(win, fg_color=CARD, corner_radius=12)
        card.pack(fill="both", expand=True, padx=20, pady=(16, 8))
        card.grid_columnconfigure(1, weight=1)

        for r, (k, v) in enumerate(rows):
            ctk.CTkLabel(card, text=k, font=(UI_FONT, 12, "bold"),
                         text_color=TEXT_MUTED, anchor="w").grid(
                row=r, column=0, sticky="w", padx=(16, 10),
                pady=5)
            val_color = (WARN if k == "Failures" and not clean
                         else GREEN if k == "Failures" else "white")
            ctk.CTkLabel(card, text=str(v), font=(UI_FONT, 12),
                         text_color=val_color, anchor="w",
                         wraplength=320, justify="left").grid(
                row=r, column=1, sticky="w", pady=5)

        if elements:
            ctk.CTkLabel(
                card, text="• " + ", ".join(elements),
                font=(UI_FONT, 10), text_color=TEXT_FAINT,
                wraplength=500, justify="left").grid(
                row=len(rows), column=0, columnspan=2,
                sticky="w", padx=16, pady=(8, 12))

        # center over the main window
        win.update_idletasks()
        try:
            root = self.winfo_toplevel()
            rx, ry = root.winfo_rootx(), root.winfo_rooty()
            rw, rh = root.winfo_width(), root.winfo_height()
            x = rx + max(0, (rw - w) // 2)
            y = ry + max(0, (rh - h) // 2)
        except Exception:
            x = y = 100
        win.geometry(f"{w}x{h}+{x}+{y}")
        win.transient(self.winfo_toplevel())
        win.after(120, win.lift)
        win.after(150, win.grab_set)

    def _run_restore(self, api, backup, elements,
                     levels=None, scope_filters=None):
        pt = self.ptable

        def ui(fn):
            self.after(0, fn)

        def log(msg):
            self.after(0, lambda: self.log.log(msg))

        run_scope = _restore_scope(backup, levels, scope_filters)
        in_scope = run_scope["indices"]
        total = len(in_scope)
        if total < len(backup):
            self._operation_log.append(
                f"Scope: {_describe_restore_scope(run_scope, len(backup))} — "
                f"the other {len(backup) - total} node(s) are outside it "
                f"and were not touched.")

        # ── Build a source-side saved-filter id→name map ──
        # Group payloads sometimes carry `filterId` but not `filterName`
        # (older S1 API versions, or backups produced before filterName
        # enrichment was added). Without a name we can't resolve the filter
        # on the destination and dynamic groups silently fall back to
        # static. Walk every node's saved-filters blob once and cache.
        # Also build the dest-side cache lazily (keyed by site id).
        src_filter_names: dict[str, str] = {}
        for _n in backup:
            _d = _n.get("data") or {}
            for _f in ((_d.get("deepVisibility") or {}).get("filters") or []):
                fid, fname = _f.get("id"), _f.get("name")
                if fid and fname:
                    src_filter_names[str(fid)] = fname
            for _f in (_d.get("saved_filters") or []):
                fid, fname = _f.get("id"), _f.get("name")
                if fid and fname:
                    src_filter_names[str(fid)] = fname
        self._src_filter_id_to_name = src_filter_names
        self._dest_filter_cache: dict[str, dict] = {}

        # ── add the in-scope nodes as pending rows ──
        for i in in_scope:
            node = backup[i]
            ntype = node.get("type", "?")
            npath = node.get("path", "?")
            nid = f"r-{i}"
            ui(lambda n=nid, p=npath, t=ntype, k=i + 1:
               pt.add_node(n, p, t, num=k))

        import time as _time
        _time.sleep(0.1)  # let UI render

        # Checkpoint: maps node index → status. Populated during the run
        # and reused by Resume to skip already-completed nodes.
        checkpoint = getattr(self, "_resume_checkpoint", {})
        self._checkpoint = {}  # fresh checkpoint for this run

        restored = 0
        skipped = 0
        for pos, i in enumerate(in_scope):
            node = backup[i]
            nid = f"r-{i}"
            ntype = node.get("type", "?")
            npath = node.get("path", "?")
            data = node.get("data", {})
            node_t0 = _time.time()

            # cancellation
            if self._cancelled:
                for j in in_scope[pos:]:
                    ui(lambda n=f"r-{j}": pt.set_skipped(n, "cancelled"))
                    self._checkpoint[j] = "cancelled"
                self._operation_log.append(
                    f"— Restore cancelled after {restored} nodes —")
                break

            # ── Resume: skip nodes already completed in a previous run ──
            prev = checkpoint.get(i)
            if prev == "done":
                ui(lambda n=nid: pt.set_done(n, "done in the previous run"))
                skipped += 1
                self._checkpoint[i] = "done"
                continue

            ui(lambda v=(pos + 1) / total: self.progress.set(v * 0.95))

            # ── skip expired/deleted ──
            obj = node.get(ntype, {}) if ntype in ("account", "site") else {}
            state = obj.get("state", "active").lower()
            if state in ("expired", "deleted", "disabled"):
                ui(lambda n=nid, s=state: pt.set_skipped(n, s))
                skipped += 1
                self._checkpoint[i] = "skipped"
                self._ledger_add(
                    npath, ntype, "(node)", npath, "skipped",
                    f"source {ntype} is {state} — nothing from this scope "
                    f"was restored")
                continue

            # ── resolve destination (auto-create if needed) ──
            ui(lambda n=nid: pt.set_running(n))
            # Keep the status label in sync with the real phase so it never
            # shows a stale "📸 Snapshot…" while the restore is running.
            ui(lambda n=nid: self._status_lbl.configure(
                text=f"Restoring {pt.position_text(n)}"[:90] + "…",
                text_color=INFO))
            ui(lambda n=nid: pt.set_detail(n, "resolving…"))
            # Follow the active node in the diff panel so the operator
            # always sees source-vs-dest for whatever is currently being
            # processed.
            ui(lambda ii=i: getattr(self, "diff_panel", None)
               and self.diff_panel.focus(ii))
            dest_id = self._resolve_dest_id(
                api, node, log,
                progress=lambda msg, n=nid: ui(
                    lambda m=msg, nn=n: pt.set_detail(nn, m)))
            if dest_id is None and ntype != "global":
                # show the last logged error from _resolve_dest_id
                errs = [l for l in self._operation_log if "✗" in l or "not found" in l]
                reason = errs[-1].strip() if errs else "resolve failed"
                ui(lambda n=nid, r=reason: pt.set_error(n, r))
                skipped += 1
                self._checkpoint[i] = "error"
                self._ledger_add(
                    npath, ntype, "(node)", npath, "failed",
                    f"destination {ntype} could not be resolved/created "
                    f"({reason}) — NOTHING from this scope was restored")
                self._report_nodes.append({
                    "path": npath, "type": ntype, "status": "error",
                    "summary": reason, "elements": {},
                    "failed_items": [{"element": "(node)", "name": npath,
                                      "error": reason[:500]}],
                    "index": i, "dest_id": None, "started_at": node_t0,
                    "seconds": round(_time.time() - node_t0, 2),
                })
                # An account that cannot be created is fatal: every site and
                # group below it would fail too, producing hundreds of
                # meaningless errors that bury the real cause. Stop here and
                # show the console's actual reason.
                if ntype == "account":
                    info = getattr(self, "_acct_create_error", None) or {}
                    detail = info.get("error") or reason
                    notes = info.get("notes") or []
                    msg_lines = [
                        f"Could not create account '{info.get('name') or npath}'"
                        f" on the destination.",
                        "",
                        f"Console said: {detail}",
                    ]
                    if notes:
                        msg_lines += ["", "Diagnosis:"] + \
                            [f"  • {n}" for n in notes]
                    msg_lines += [
                        "",
                        "'Accounts.create' is an RBAC permission that is not "
                        "visible on the token. If the console UI can create "
                        "accounts but this token cannot, the token's user "
                        "(see 'token identity' above) lacks that permission.",
                        "",
                        "Restore stopped — no further nodes were processed.",
                    ]
                    full = "\n".join(msg_lines)
                    for line in full.splitlines():
                        if line.strip():
                            self._operation_log.append(f"  {line}")
                    cli_log(f"RESTORE STOPPED — account '{info.get('name')}' "
                            f"could not be created: {detail}", "error")
                    self._cancelled = True
                    ui(lambda m=full: messagebox.showerror(
                        "Account creation failed — restore stopped", m))
                    break
                continue

            # ── Diff-panel: snapshot destination BEFORE we write to it ──
            # Network calls — runs in this worker thread.
            try:
                snap_before = _fetch_dest_snapshot(
                    api, ntype, dest_id or "", light=True)
                if hasattr(self, "diff_panel"):
                    ui(lambda ii=i, t=ntype, d=snap_before:
                       self.diff_panel.record_dest_snapshot(
                           ii, t, d, "before"))
            except Exception as _e:
                pass

            # ── override default site if needed ──
            if ntype == "site" and dest_id:
                site_obj = node.get("site", {})
                # Skip default promotion for sites the user chose to create fresh (Scenario B)
                if str(dest_id) in self._skip_make_default_ids:
                    log(f"  Site '{site_obj.get('name')}' restored as non-default "
                        f"(user kept existing default site unchanged)")
                    self._operation_log.append(
                        f"  ℹ '{site_obj.get('name')}' created as new non-default site "
                        f"(Scenario B — existing default site preserved)")
                elif site_obj.get("isDefault"):
                    ui(lambda n=nid: pt.set_detail(n, "checking default site…"))
                    path_parts = npath.strip("/").split("/")
                    acct_name = path_parts[0] if path_parts else ""
                    try:
                        accts = api.get_accounts()
                        # Use ticket account ID to pick the right account when names are duplicate
                        dest_acct_id = getattr(self, "_acct_id", "").strip()
                        if dest_acct_id:
                            acct_match = [a for a in accts
                                          if str(a.get("id", "")) == dest_acct_id]
                            if not acct_match:
                                acct_match = [a for a in accts
                                              if a.get("name") == acct_name]
                        else:
                            acct_match = [a for a in accts
                                          if a.get("name") == acct_name]
                        if acct_match:
                            acct_id = acct_match[0]["id"]
                            all_sites = api.get_sites(
                                params={"accountIds": acct_id})
                            existing_default = [
                                s for s in all_sites
                                if s.get("isDefault")
                                and str(s.get("id")) != str(dest_id)]
                            if existing_default:
                                cur = existing_default[0]
                                cur_name = cur.get("name", "?")
                                new_name = site_obj.get("name", "?")
                                import threading as _thr
                                answer = [None]
                                evt = _thr.Event()
                                def _ask():
                                    answer[0] = messagebox.askyesno(
                                        "Default Site Exists",
                                        f"Account '{acct_name}' already has a "
                                        f"default site:\n\n"
                                        f"  Current default:  {cur_name}\n"
                                        f"  New default:        {new_name}\n\n"
                                        f"Override '{cur_name}' and set "
                                        f"'{new_name}' as the default?")
                                    evt.set()
                                ui(lambda: _ask())
                                ui(lambda n=nid: pt.set_detail(
                                    n, f"⏸ waiting — default site "
                                       f"'{cur_name}' exists…"))
                                evt.wait()
                                if not answer[0]:
                                    log(f"  Skipped default override for "
                                        f"'{new_name}' (user declined)")
                                    self._operation_log.append(
                                        f"  ⊘ Skipped default override: "
                                        f"'{new_name}' (user declined)")
                                    ui(lambda n=nid: pt.set_detail(
                                        n, "default override skipped"))
                                else:
                                    ui(lambda n=nid: pt.set_detail(
                                        n, "overriding default site…"))
                                    for s in existing_default:
                                        api.update_site(s["id"],
                                                        {"isDefault": False})
                                        log(f"  Unset default on site "
                                            f"'{s.get('name')}'")
                                        self._operation_log.append(
                                            f"  ↻ Unset default: "
                                            f"'{s.get('name')}' "
                                            f"(id={s['id']})")
                                    api.update_site(dest_id,
                                                    {"isDefault": True, "name": new_name})
                                    api.invalidate_scope_cache("sites")
                                    log(f"  Set default + rename → '{new_name}'")
                                    self._operation_log.append(
                                        f"  ✓ Set default + renamed: "
                                        f"'{new_name}' (id={dest_id})")
                            else:
                                # no conflict — set default + rename
                                sname = site_obj.get("name", "")
                                update = {"isDefault": True}
                                if sname:
                                    update["name"] = sname
                                api.update_site(dest_id, update)
                                api.invalidate_scope_cache("sites")
                                log(f"  Set default + rename → '{sname}'")
                                self._operation_log.append(
                                    f"  ✓ Set default + renamed: "
                                    f"'{sname}' (id={dest_id})")
                    except Exception as exc:
                        detail = str(getattr(exc, "detail", "") or exc)
                        log(f"  ⚠ Default override failed: {detail[:80]}")
                        self._operation_log.append(
                            f"  ⚠ Default override failed: {detail[:80]}")
                        self._resolve_issues.setdefault(npath, []).append({
                            "element": "site-rename",
                            "name": f"{site_obj.get('name', '?')} "
                                    f"(default site)",
                            "error": (f"default-site set/rename: "
                                      f"{detail[:300]}"),
                        })

            # Remember which destination site this backup path resolved to so
            # child groups can anchor to the SAME site even if it was mapped
            # onto (or renamed from) the destination's existing default site.
            if ntype == "site" and dest_id:
                self._resolved_site_ids[npath.strip("/")] = str(dest_id)

            scope = _scope(ntype, dest_id or "")
            restored += 1
            results = []
            failed_items = []  # collect per-item failures for report
            # Surface any failures raised during resolution (e.g. a default-
            # site rename the API rejected) in the issues report.
            failed_items.extend(self._resolve_issues.pop(npath, []))

            def _rec(element, item, status, reason="", kind="", name=None):
                """Record ONE item's outcome for the Migration Gap Report.

                Counts alone ('43 new') never told the operator WHICH two of
                45 exclusions are missing, so every create/skip path writes a
                named row here. `status` is one of the export_utils
                GAP_STATUSES: created / exists / failed / skipped / manual /
                not attempted."""
                if name is None:
                    name = (_item_id(item, element)
                            if isinstance(item, dict)
                            else str(item or element))
                self._ledger_add(npath, ntype, element, name, status,
                                 reason, kind)

            # _is_exists_error / _err_detail / _item_id are now module-level
            # helpers (defined near _scope) — hoisted out of this 3k-line
            # method so they can be unit-tested in isolation.

            def _r(label, fn, *a, **kw):
                """Restore helper: call fn, track ok/skip/fail."""
                self._set_skip_label(label)
                ui(lambda n=nid, l=label: pt.set_detail(n, f"restoring {l}…"))
                try:
                    fn(*a, **kw)
                    results.append((label, "ok"))
                    _rec(label, None, "created", name=label)
                except Exception as exc:
                    if _is_exists_error(exc):
                        results.append((label, "exists"))
                        _rec(label, None, "exists",
                             "already present on the destination", name=label)
                    else:
                        detail = _err_detail(exc)
                        results.append((label, f"ERR: {detail}"))
                        failed_items.append({
                            "element": label,
                            "name": label,
                            "error": str(detail)[:120],
                        })
                        _rec(label, None, "failed", detail, name=label)
                        self._operation_log.append(
                            f"    ✗ {label}: {exc}")
                # A single API call can't be interrupted mid-flight, so a Skip
                # clicked during this step lands too late to stop it. Absorb the
                # flag here (and re-enable the button) so it doesn't leak into —
                # and wrongly skip — the NEXT element. Cancel (Stop) is left set.
                if self._skip_element:
                    self._skip_element = False
                    ui(lambda: self._skip_btn.configure(state="normal"))
                    self._operation_log.append(
                        f"    ⏭ {label}: Skip clicked but step already "
                        f"completed (single-shot, not interruptible)")

            def _r_bulk(label, items, fn):
                """Bulk restore: create items one by one, skip existing."""
                item_list = items or []
                total_items = len(item_list)
                self._set_skip_label(label)
                ui(lambda n=nid, l=label, c=total_items:
                   pt.set_detail(n, f"restoring {l} (0/{c})…"))
                ok = skip = fail = 0
                last_err_msg = ""
                for idx, item in enumerate(item_list, 1):
                    if self._skip_element or self._cancelled:
                        skipped_remaining = total_items - idx + 1
                        skip += skipped_remaining
                        self._operation_log.append(
                            f"    ⏭ {label}: skipped {skipped_remaining} "
                            f"remaining item(s) by user request")
                        why = ("run cancelled before this item"
                               if self._cancelled
                               else "element skipped by operator")
                        for left in item_list[idx - 1:]:
                            _rec(label, left, "skipped", why)
                        self._skip_element = False
                        ui(lambda: self._skip_btn.configure(state="normal"))
                        break
                    if idx % 5 == 1 or idx == total_items:
                        ui(lambda n=nid, l=label, x=idx, t=total_items:
                           pt.set_detail(n, f"restoring {l} ({x}/{t})…"))
                    try:
                        fn(item)
                        ok += 1
                        _rec(label, item, "created")
                    except Exception as exc:
                        if _is_exists_error(exc):
                            skip += 1
                            _rec(label, item, "exists",
                                 "already present on the destination")
                        else:
                            fail += 1
                            # Persist the full error so the classifier sees
                            # the actual S1 reason; the console log gets the
                            # short version.
                            full_err = _err_detail(exc)
                            last_err_msg = full_err[:120]
                            failed_items.append({
                                "element": label,
                                "name": _item_id(item, label),
                                "error": full_err[:500],
                            })
                            _rec(label, item, "failed", full_err)
                total = ok + skip + fail
                if total:
                    parts = []
                    if ok: parts.append(f"{ok} new")
                    if skip: parts.append(f"{skip} exist")
                    if fail: parts.append(f"{fail} err")
                    results.append((label, ", ".join(parts)))
                if last_err_msg:
                    self._operation_log.append(
                        f"    ✗ {label} last error: {last_err_msg}")
                    cli_log(f"{npath} {label}: {last_err_msg}", "error")

            def _skip_reset(label):
                """After a custom (non-_r_bulk) loop breaks on a Skip click,
                clear the flag and re-enable the button so the NEXT element is
                skippable again, and record it in the operation log. Cancel
                (Stop) is intentionally left set so the outer node loop halts
                too."""
                if self._skip_element:
                    self._skip_element = False
                    ui(lambda: self._skip_btn.configure(state="normal"))
                    self._operation_log.append(
                        f"    ⏭ {label}: skipped remaining by user request")

            def _summarize(result_key, ok, skip, fail, last_err, extra=""):
                """Shared 'N new, N exist, N err' summary row + last-error log
                for the custom bulk blocks (exclusions / unified exclusions /
                firewall rules) that build their own payloads and so can't go
                through _r_bulk directly."""
                parts = []
                if ok: parts.append(f"{ok} new")
                if skip: parts.append(f"{skip} exist")
                if fail: parts.append(f"{fail} err")
                if extra: parts.append(extra)
                if parts:
                    results.append((result_key, ", ".join(parts)))
                if last_err:
                    self._operation_log.append(
                        f"    ✗ {result_key} last error: {last_err}")
                    cli_log(f"{npath} {result_key}: {last_err}", "error")

            def _set_cfg_decoupled(setter, cfg_data):
                """Apply a module (Firewall / Device Control / Network
                Quarantine) configuration, auto-decoupling the scope first if
                needed.

                When the destination scope still inherits from its parent, S1
                rejects the write with "...while inheriting settings from
                parent (code 4000010)". This helper is only reached when the
                SOURCE had a genuine override (the inherited-source case is
                skipped earlier), so we retry with inheritance explicitly
                broken to land the override. If decoupling can't be done, the
                ORIGINAL error is re-raised so the operator still gets the
                actionable 'decouple manually' guidance."""
                try:
                    return setter(scope, cfg_data)
                except Exception as exc:
                    msg = (str(exc) + " "
                           + str(getattr(exc, "detail", ""))).lower()
                    inheriting = any(w in msg for w in (
                        "inheriting settings from parent",
                        "while inheriting", "marking scope", "decoupled"))
                    if not inheriting:
                        raise
                    # Firewall / NQ express "has its own settings" as
                    # inheritSettings=false; Device Control as
                    # inherits=false. Try both, and the pair.
                    for breaker in ({"inheritedFrom": None},
                                    {"inherits": False},
                                    {"inheritSettings": False},
                                    {"inheritedFrom": None,
                                     "inherits": False,
                                     "inheritSettings": False}):
                        try:
                            resp = setter(scope, {**cfg_data, **breaker})
                            self._operation_log.append(
                                f"    ↳ decoupled scope from parent and "
                                f"applied source override "
                                f"(via {'+'.join(breaker)})")
                            return resp
                        except Exception:
                            continue
                    raise exc  # decouple failed — surface the original reason

            def _nothing(label, captured=True):
                """Record a row for a selected element that wrote nothing.

                A silently skipped element is indistinguishable from a
                successful one in the report: that is how the missing tags
                went unnoticed (Joshua Tooley, 2026-08), and then again how
                auto-upgrade policies / log-collection rules / webhooks /
                scheduled reports appeared to "not migrate" when in fact the
                backup never captured them. Always leave a row, and say
                whether the backup even holds the data."""
                results.append((label, "0" if captured else "0 (not in backup)"))
                _rec(label, None, "empty" if captured else "not attempted",
                     "the backup holds no items of this type for this scope"
                     if captured else
                     "NOT CAPTURED by the backup — nothing to restore "
                     "(re-run the backup with a build that supports it)",
                     name=f"({label} — nothing restored)")

            # ── Policy ──
            if "policy" in elements and data.get("policy"):
                def _restore_policy(pol):
                    try:
                        return api.set_policy(ntype, dest_id or "", pol)
                    except Exception as exc:
                        msg = (str(exc) + " "
                               + str(getattr(exc, "detail", ""))).lower()
                        # The source policy's forensics auto-triggering
                        # references RemoteOps forensic-script profiles by
                        # ID; those profiles don't exist on the destination,
                        # so S1 rejects the policy with "Bad auto-triggering
                        # policy information provided (code 4000010)". Drop
                        # that block and retry so the rest of the policy
                        # still lands.
                        if "auto-triggering" in msg or "triggering" in msg:
                            self._operation_log.append(
                                "    ↳ dropped forensicsAutoTriggering "
                                "(source RemoteOps forensic profile not on "
                                "destination) and retried policy")
                            return api.set_policy(
                                ntype, dest_id or "",
                                _drop_forensics_triggering(pol))
                        raise
                _r("policy", _restore_policy, data["policy"])

            # ── Unified Exclusions ──
            # This MUST stay ahead of the legacy /exclusions pass below.
            # The two resources return the SAME exclusions — on the Beijer
            # Ref backup, 1525 legacy and 1526 unified, and every single
            # legacy item matched a unified one on type+osType+value — but
            # only the unified object carries `exclusionName`, a field the
            # legacy create schema does not have at all. Restoring legacy
            # first therefore puts a NAMELESS copy on the destination, the
            # unified create that follows is answered "already exists", and
            # the name is lost: 513 of those 1525 had one. DGS S.p.A.
            # reported precisely that (case #01714638, 2026-09-11) — "the
            # number of exclusions in the target console is correct,
            # however for some of the migrated ones we do not see the
            # Exclusion Name".
            _ue_handled = set()
            if "unified_exclusions" in elements and data.get("unified_exclusions"):
                self._set_skip_label("unified-excl")
                u_ok = u_skip = u_fail = 0
                u_last_err = ""
                # Build the unified-exclusion filter with scopeLevel
                _ue_scope_map = {
                    "global": ("global", ""),
                    "account": ("account", dest_id or ""),
                    "site": ("site", dest_id or ""),
                    "group": ("group", dest_id or ""),
                }
                _ue_sl, _ue_slid = _ue_scope_map.get(ntype, ("site", dest_id or ""))
                ue_filter = dict(scope)
                ue_filter["scopeLevel"] = _ue_sl
                if _ue_slid:
                    ue_filter["scopeLevelId"] = _ue_slid

                _ue_dest_index = {}
                _ue_dest_read = False
                _ue_renamed = 0

                def _ue_apply_name(src_item):
                    """Name an exclusion the destination already holds.

                    A create is answered "already exists" and changes
                    nothing, so an exclusion that reached the destination
                    nameless — through the legacy API, an earlier
                    migration, or by hand — would stay nameless forever.
                    Only an empty name is ever filled in, so an operator's
                    own naming on the destination is never overwritten.
                    """
                    nonlocal _ue_dest_read, _ue_renamed
                    src_name = str(
                        src_item.get("exclusionName") or "").strip()
                    if not src_name:
                        return False
                    if not _ue_dest_read:
                        _ue_dest_read = True
                        try:
                            for _d in (api.get_unified_exclusions(scope)
                                       or []):
                                _ue_dest_index.setdefault(_excl_key(_d), _d)
                        except Exception as _exc:
                            self._operation_log.append(
                                f"    ⚠ unified-excl: could not read the "
                                f"destination's exclusions to restore "
                                f"names ({_err_detail(_exc)[:80]})")
                    dest_item = _ue_dest_index.get(_excl_key(src_item))
                    if not dest_item or str(
                            dest_item.get("exclusionName") or "").strip():
                        return False
                    payload = _ue_rename_payload(
                        dest_item,
                        _strip_non_printable(
                            src_name)[:_EXCL_NAME_MAX_LEN],
                        src_item)
                    if not payload:
                        return False
                    try:
                        api.update_unified_exclusion(ue_filter, payload)
                    except Exception as _exc:
                        self._operation_log.append(
                            f"    ⚠ unified-excl: '{src_name[:40]}' is on "
                            f"the destination without its name and the "
                            f"rename was refused "
                            f"({_err_detail(_exc)[:80]})")
                        return False
                    _ue_renamed += 1
                    return True

                for item in data["unified_exclusions"]:
                    if self._skip_element or self._cancelled:
                        break
                    try:
                        payload = _whitelist(item, _UNIFIED_EXCL_FIELDS)
                        # Map common field-name variants
                        if not payload.get("exclusionName"):
                            payload["exclusionName"] = (
                                item.get("name")
                                or item.get("exclusionName")
                                or item.get("value", "Migrated exclusion")
                            )
                        for f in ("value", "description", "exclusionName", "note"):
                            if isinstance(payload.get(f), str):
                                payload[f] = _strip_non_printable(payload[f])
                        # Truncate exclusion name to API limit (255 chars)
                        if isinstance(payload.get("exclusionName"), str) \
                                and len(payload["exclusionName"]) > _EXCL_NAME_MAX_LEN:
                            payload["exclusionName"] = \
                                payload["exclusionName"][:_EXCL_NAME_MAX_LEN]
                        # Supply required defaults the API mandates
                        if not payload.get("reason"):
                            payload["reason"] = item.get("reason") or "other"
                        if not payload.get("recommendation"):
                            payload["recommendation"] = item.get("recommendation") or "NONE"
                        if not payload.get("modeType") and item.get("modeType"):
                            payload["modeType"] = item["modeType"]
                        api.create_unified_exclusion(ue_filter, payload)
                        u_ok += 1
                        _ue_handled.add(_excl_key(item))
                        _rec("unified-excl", item, "created")
                    except Exception as exc:
                        if _is_exists_error(exc):
                            u_skip += 1
                            _ue_handled.add(_excl_key(item))
                            _rec("unified-excl", item, "exists",
                                 "already present on the destination"
                                 + (" — its exclusion name was missing and "
                                    "has been applied"
                                    if _ue_apply_name(item) else ""))
                        else:
                            u_fail += 1
                            full_err = _err_detail(exc)
                            u_last_err = full_err[:80]
                            failed_items.append({
                                "element": "unified_excl",
                                "name": (item.get("exclusionName")
                                         or item.get("name")
                                         or item.get("value", "?"))[:80],
                                "error": full_err[:500],
                            })
                            _rec("unified-excl", item, "failed", full_err)
                if self._skip_element or self._cancelled:
                    _u_done = u_ok + u_skip + u_fail
                    for _left in data["unified_exclusions"][_u_done:]:
                        _rec("unified-excl", _left, "skipped",
                             "run cancelled before this item"
                             if self._cancelled
                             else "element skipped by operator")
                if _ue_renamed:
                    self._operation_log.append(
                        f"  ✎ unified-excl: named {_ue_renamed} exclusion(s) "
                        f"that were already on the destination without a "
                        f"name")
                _skip_reset("unified-excl")
                _summarize("unified-excl", u_ok, u_skip, u_fail, u_last_err,
                           extra=(f"{_ue_renamed} named"
                                  if _ue_renamed else ""))

            # ── Exclusions (legacy) ──
            # Only the items the unified pass above did NOT land are
            # created here: a legacy create cannot carry the name, so it
            # is the fallback for consoles/backups without unified
            # exclusions, never a second write on top of a named one.
            if "exclusions" in elements and data.get("exclusions"):
                self._set_skip_label("excl")
                e_ok = e_skip = e_fail = e_unified = 0
                e_last_err = ""
                # Flattened (type, item) so an interrupted run can name every
                # exclusion it never got to, instead of only counting them.
                _excl_queue = [(etype, item)
                               for etype, items in data["exclusions"].items()
                               for item in (items or [])]
                for _e_idx, (etype, item) in enumerate(_excl_queue):
                    if self._skip_element or self._cancelled:
                        _why = ("run cancelled before this item"
                                if self._cancelled
                                else "element skipped by operator")
                        for _et, _left in _excl_queue[_e_idx:]:
                            _rec("excl", _left, "skipped", _why, kind=_et)
                        break
                    if _excl_key(item) in _ue_handled:
                        e_unified += 1
                        continue
                    try:
                        payload = _whitelist(item, _EXCL_FIELDS)
                        # Scrub invisible bidi/zero-width chars that
                        # the destination validator rejects. Apply
                        # to free-text fields only — the type-enum
                        # fields are already controlled.
                        for f in ("value", "description"):
                            if isinstance(payload.get(f), str):
                                payload[f] = _strip_non_printable(
                                    payload[f])
                        api.create_exclusion(scope, payload)
                        e_ok += 1
                        _rec("excl", item, "created", kind=etype)
                    except Exception as exc:
                        if _is_exists_error(exc):
                            e_skip += 1
                            _rec("excl", item, "exists",
                                 "already present on the destination",
                                 kind=etype)
                        else:
                            e_fail += 1
                            # Keep full detail in the failure record so
                            # the error-classifier can match on it; the
                            # console line gets the short version.
                            full_err = _err_detail(exc)
                            e_last_err = full_err[:80]
                            failed_items.append({
                                "element": f"excl/{etype}",
                                "name": str(item.get("value", "?"))[:80],
                                "error": full_err[:500],
                            })
                            _rec("excl", item, "failed", full_err,
                                 kind=etype)
                if e_unified:
                    self._operation_log.append(
                        f"  ↻ excl: {e_unified} exclusion(s) already "
                        f"restored as Unified Exclusions, which carry the "
                        f"exclusion name — not re-created through the "
                        f"legacy API, which has no name field")
                    _rec("excl", None, "inherited",
                         "restored through the Unified Exclusions API on "
                         "this node — the legacy /exclusions API has no "
                         "exclusion-name field, so creating them there "
                         "too would leave them unnamed",
                         name=f"({e_unified} restored as Unified Exclusions)")
                _skip_reset("excl")
                _summarize("excl", e_ok, e_skip, e_fail, e_last_err,
                           extra=(f"{e_unified} via unified"
                                  if e_unified else ""))

            # ── Blocklist ──
            bl = data.get("restrictions") or data.get("blocklist") or []
            if "blocklist" in elements and bl:
                _r_bulk("blocklist", bl,
                        lambda item: api.create_restriction(scope, _whitelist(item, _BLOCKLIST_FIELDS)))
            elif "blocklist" in elements:
                _nothing("blocklist",
                         "restrictions" in data or "blocklist" in data)

            # ── Firewall ──
            fw = data.get("firewall", {})
            if "firewall_config" in elements and (fw.get("config") or data.get("firewall_config")):
                fw_cfg = fw.get("config") or data.get("firewall_config")
                if ntype != "global" and _scope_inherits_config(node, fw_cfg):
                    self._operation_log.append(
                        f"  ↻ fw-config skipped at {ntype} scope — source "
                        f"{ntype} inherits its firewall settings from its "
                        f"parent (destination inherits them too)")
                    results.append(("fw-cfg", "inherited"))
                    _rec("fw-cfg", None, "inherited",
                         f"source {ntype} inherits its firewall settings "
                         f"from the parent scope — the destination inherits "
                         f"them too, so nothing needed writing",
                         name="fw-cfg")
                else:
                    _r("fw-cfg", _set_cfg_decoupled,
                       api.set_firewall_config, fw_cfg)
            fw_r = fw.get("rules") or data.get("firewall_rules") or []
            if "firewall_rules" in elements and fw_r:
                # Only restore rules that belong to THIS node's scope. The
                # API returns inherited rules at every level, so without
                # this filter account-scoped rules leak into site/group
                # restores (e.g. the Account level is unchecked, yet the
                # inherited account firewall rules still get re-created at
                # the site). Mirrors the Device Control scope filter below.
                _fw_all = fw_r
                _fw_inherited = len(fw_r)
                fw_r = _rules_for_scope(fw_r, ntype)
                _fw_kept = {id(r) for r in fw_r}
                for _r_drop in _fw_all:
                    if id(_r_drop) not in _fw_kept:
                        _rec("fw-rules", _r_drop, "inherited",
                             f"rule belongs to "
                             f"'{_r_drop.get('scope', '?')}' scope, not this "
                             f"{ntype} — it is inherited here and is "
                             f"restored with its own scope")
                if not fw_r:
                    log(f"  fw-rules: 0 rules at {ntype} scope "
                        f"({_fw_inherited} inherited rules skipped)")
            if "firewall_rules" in elements and fw_r:
                self._set_skip_label("fw-rules")
                sorted_fw = sorted(fw_r,
                    key=lambda r: r.get("order", 9999))
                new_fw_ids = []
                fw_ok = fw_skip = fw_fail = 0
                fw_last_err = ""
                fw_loc_stripped = 0
                for rule in sorted_fw:
                    if self._skip_element or self._cancelled:
                        break
                    cleaned = _whitelist(rule, _FW_RULE_FIELDS)
                    # avoid conflict: use os_types if present, drop osType
                    if "os_types" in cleaned and "osType" in cleaned:
                        del cleaned["osType"]
                    if "osTypes" in cleaned and "osType" in cleaned:
                        del cleaned["osType"]
                    # Multi-IP rules live in the plural host arrays; the
                    # singular localHost/remoteHost only holds the first
                    # host. When the plural form is present, drop the
                    # singular so it can't clobber the rule down to one IP.
                    if cleaned.get("remoteHosts") and "remoteHost" in cleaned:
                        del cleaned["remoteHost"]
                    if cleaned.get("localHosts") and "localHost" in cleaned:
                        del cleaned["localHost"]
                    try:
                        resp = api.create_firewall_rule(scope, cleaned)
                        new_id = (resp.get("data", {}).get("id")
                                  if isinstance(resp, dict) else None)
                        if new_id:
                            new_fw_ids.append(new_id)
                        fw_ok += 1
                        _rec("fw-rules", rule, "created")
                    except Exception as exc:
                        if _is_exists_error(exc):
                            fw_skip += 1
                            _rec("fw-rules", rule, "exists",
                                 "already present on the destination")
                            continue
                        # Cross-console location IDs never match. When
                        # S1 says `Invalid locations for this scope`,
                        # drop the location binding and retry once so
                        # the rule lands as a location-agnostic rule.
                        err_low = _err_detail(exc).lower()
                        had_locations = any(
                            cleaned.get(k) for k in
                            ("locationIds", "location_ids",
                             "location", "locationType",
                             "location_type"))
                        if "invalid locations" in err_low and had_locations:
                            for k in ("locationIds", "location_ids",
                                      "location", "locationType",
                                      "location_type"):
                                cleaned.pop(k, None)
                            try:
                                resp = api.create_firewall_rule(
                                    scope, cleaned)
                                new_id = (resp.get("data", {}).get("id")
                                          if isinstance(resp, dict)
                                          else None)
                                if new_id:
                                    new_fw_ids.append(new_id)
                                fw_ok += 1
                                fw_loc_stripped += 1
                                _rec("fw-rules", rule, "created",
                                     "created WITHOUT its original location "
                                     "binding (source location IDs do not "
                                     "exist on this destination) — re-attach "
                                     "the location manually")
                                continue
                            except Exception as exc2:
                                exc = exc2  # fall through to fail branch
                        fw_fail += 1
                        full_err = _err_detail(exc)
                        fw_last_err = full_err[:80]
                        failed_items.append({
                            "element": "fw-rule",
                            "name": rule.get("name", "?")[:80],
                            "error": full_err[:500],
                        })
                        _rec("fw-rules", rule, "failed", full_err)
                if self._skip_element or self._cancelled:
                    for _left in sorted_fw[fw_ok + fw_skip + fw_fail:]:
                        _rec("fw-rules", _left, "skipped",
                             "run cancelled before this rule"
                             if self._cancelled
                             else "element skipped by operator")
                if fw_loc_stripped:
                    self._operation_log.append(
                        f"    ⚠ fw-rules: {fw_loc_stripped} rule(s) "
                        f"created without their original location "
                        f"binding (source location IDs don't exist on "
                        f"this destination — re-attach manually).")
                _skip_reset("fw-rules")
                _summarize("fw-rules", fw_ok, fw_skip, fw_fail, fw_last_err)
                if len(new_fw_ids) > 1:
                    try:
                        api.reorder_firewall_rules(scope, new_fw_ids)
                    except Exception:
                        pass

            # ── NQ ──
            nq = data.get("networkQuarantine", {})
            if "nq_config" in elements and nq.get("config"):
                if ntype != "global" and _scope_inherits_config(node, nq["config"]):
                    self._operation_log.append(
                        f"  ↻ nq-config skipped at {ntype} scope — source "
                        f"{ntype} inherits its network-quarantine settings "
                        f"from its parent (destination inherits them too)")
                    results.append(("nq-cfg", "inherited"))
                    _rec("nq-cfg", None, "inherited",
                         f"source {ntype} inherits its network-quarantine "
                         f"settings from the parent scope — the destination "
                         f"inherits them too", name="nq-cfg")
                else:
                    _r("nq-cfg", _set_cfg_decoupled,
                       api.set_nq_config, nq["config"])
            if "nq_rules" in elements and nq.get("rules"):
                # Same inherited-rule trap as firewall rules: the API hands
                # back the parent scopes' rules at every level.
                _nq_all = nq["rules"]
                _nq_own = _nq_rules_for_scope(_nq_all, ntype)
                _nq_kept = {id(r) for r in _nq_own}
                for _nq_drop in _nq_all:
                    if id(_nq_drop) not in _nq_kept:
                        _rec("nq-rules", _nq_drop, "inherited",
                             f"rule belongs to "
                             f"'{_nq_drop.get('scope', '?')}' scope, not "
                             f"this {ntype} — it is inherited here and is "
                             f"restored with its own scope")
                if _nq_own:
                    _r_bulk("nq-rules", _nq_own,
                            lambda rule: api.create_nq_rule(
                                scope, _clean_for_restore(rule)))
                else:
                    _nothing("nq-rules")
            elif "nq_rules" in elements:
                _nothing("nq-rules", "rules" in nq)

            # ── Device Control ──
            dc = data.get("deviceControl", {})
            if "device_control_config" in elements and (dc.get("config") or data.get("device_control_config")):
                dc_cfg = dc.get("config") or data.get("device_control_config")
                if ntype != "global" and _scope_inherits_config(node, dc_cfg):
                    self._operation_log.append(
                        f"  ↻ dc-config skipped at {ntype} scope — source "
                        f"{ntype} inherits its device-control settings from "
                        f"its parent (destination inherits them too)")
                    results.append(("dc-cfg", "inherited"))
                    _rec("dc-cfg", None, "inherited",
                         f"source {ntype} inherits its device-control "
                         f"settings from the parent scope — the destination "
                         f"inherits them too", name="dc-cfg")
                else:
                    _r("dc-cfg", _set_cfg_decoupled,
                       api.set_device_control_config, dc_cfg)
            dc_r = dc.get("rules") or data.get("device_control_rules") or []
            if "device_control_rules" in elements and dc_r:
                # Only restore rules that actually belong to this node's scope.
                # The API returns inherited rules at every level, so without this
                # filter account-scoped rules appear inside site/group nodes and
                # would be incorrectly re-created (or silently fail) at the wrong scope.
                dc_r_scoped = _rules_for_scope(dc_r, ntype)
                _dc_kept = {id(r) for r in dc_r_scoped}
                for _r_drop in dc_r:
                    if id(_r_drop) not in _dc_kept:
                        _rec("dc-rules", _r_drop, "inherited",
                             f"rule belongs to "
                             f"'{_r_drop.get('scope', '?')}' scope, not this "
                             f"{ntype} — it is inherited here and is "
                             f"restored with its own scope")
                if not dc_r_scoped:
                    log(f"  dc-rules: 0 rules at {ntype} scope "
                        f"({len(dc_r)} inherited rules skipped)")
                else:
                    self._set_skip_label("dc-rules")
                    sorted_dc = sorted(dc_r_scoped,
                                       key=lambda r: r.get("order", 9999))
                    new_dc_ids = []
                    dc_ok = dc_skip = dc_fail = 0
                    for rule in sorted_dc:
                        if self._skip_element or self._cancelled:
                            break
                        rname = rule.get("ruleName", "?")
                        try:
                            resp = api.create_device_control_rule(
                                scope, _whitelist(rule, _DC_RULE_FIELDS))
                            new_id = (resp.get("data", {}).get("id")
                                      if isinstance(resp, dict) else None)
                            if new_id:
                                new_dc_ids.append(new_id)
                            dc_ok += 1
                            _rec("dc-rules", rule, "created")
                        except Exception as exc:
                            if _is_exists_error(exc):
                                dc_skip += 1
                                _rec("dc-rules", rule, "exists",
                                     "already present on the destination")
                            else:
                                dc_fail += 1
                                full_err = _err_detail(exc)
                                detail = full_err[:120]
                                log(f"  ✗ dc-rule '{rname}': {detail}")
                                self._operation_log.append(
                                    f"  ✗ DC rule '{rname}' failed: {detail}")
                                failed_items.append({
                                    "element": "dc-rule",
                                    "name": str(rname)[:80],
                                    "error": full_err[:500],
                                })
                                _rec("dc-rules", rule, "failed", full_err)
                    if self._skip_element or self._cancelled:
                        for _left in sorted_dc[dc_ok + dc_skip + dc_fail:]:
                            _rec("dc-rules", _left, "skipped",
                                 "run cancelled before this rule"
                                 if self._cancelled
                                 else "element skipped by operator")
                    _skip_reset("dc-rules")
                    parts = []
                    if dc_ok:   parts.append(f"{dc_ok} new")
                    if dc_skip: parts.append(f"{dc_skip} exist")
                    if dc_fail: parts.append(f"{dc_fail} err")
                    results.append(("dc-rules", ", ".join(parts) or "0"))
                    if len(new_dc_ids) > 1:
                        try:
                            api.reorder_device_control_rules(scope, new_dc_ids)
                        except Exception:
                            pass

            # ── Tags ──
            cfg = data.get("config", {}) or {}
            tags = cfg.get("tags", {}) or {}

            def _create_tag(tag, tag_type):
                """POST /tags for one backed-up tag. `scope` is sent so the tag
                lands at this node's level (matching the reference CLI); if a
                console rejects it, retry without it — the {filter} envelope
                already targets the scope."""
                body = _tag_payload(tag, tag_type, ntype)
                try:
                    return api.create_tag(scope, body)
                except Exception as exc:
                    if _is_exists_error(exc) or "scope" not in body:
                        raise
                    if "scope" not in _err_detail(exc).lower():
                        raise
                    body.pop("scope", None)
                    return api.create_tag(scope, body)

            def _restore_tags(label, items, tag_type):
                """Restore one tag group. GET /tags returns inherited tags at
                every level, so keep only the ones this node owns. Always
                records a row — a silent no-op is how endpoint tags went
                missing without any error (Joshua Tooley, 2026-08)."""
                items = items or []
                own = _tags_for_scope(items, ntype)
                _own_ids = {id(t) for t in own}
                for _t in items:
                    if id(_t) not in _own_ids:
                        _rec(label, _t, "inherited",
                             f"tag is owned by another scope and only "
                             f"inherited at this {ntype} — it is restored "
                             f"with the scope that owns it")
                if not own:
                    if items:
                        log(f"  {label}: 0 tags at {ntype} scope "
                            f"({len(items)} inherited skipped)")
                    else:
                        _rec(label, None, "empty",
                             "no tags of this type in the backup for this "
                             "scope", name=f"({label} — nothing restored)")
                    results.append((label, "0"))
                    return
                _r_bulk(label, own, lambda t: _create_tag(t, tag_type))

            if "tags_firewall" in elements:
                _restore_tags("tags-fw",
                              tags.get("firewall") or data.get("tags_firewall"),
                              "firewall")
            if "tags_network_quarantine" in elements:
                _restore_tags("tags-nq",
                              tags.get("networkQuarantine")
                              or data.get("tags_nq"),
                              "network-quarantine")
            if "tags_endpoint" in elements:
                # Device-inventory (Ranger) tags are named /tags objects…
                _restore_tags("tags-ep",
                              tags.get("deviceInventory")
                              or data.get("tags_endpoint"),
                              "device-inventory")
                # …while unified endpoint tags are key/value pairs created
                # through the Tag Manager API.
                ep_tags = cfg.get("endpointTags") or []
                own_ep = _endpoint_tags_for_scope(ep_tags, ntype)
                _own_ep_ids = {id(t) for t in own_ep}
                for _t in ep_tags:
                    if id(_t) not in _own_ep_ids:
                        _rec("ep-tags", _t, "inherited",
                             f"endpoint tag is owned by another scope and "
                             f"only inherited at this {ntype}")
                if own_ep:
                    _r_bulk("ep-tags", own_ep,
                            lambda t: api.create_endpoint_tag(
                                _endpoint_tag_payload(t), scope))
                else:
                    if ep_tags:
                        log(f"  ep-tags: 0 tags at {ntype} scope "
                            f"({len(ep_tags)} inherited skipped)")
                    else:
                        _rec("ep-tags", None, "empty",
                             "no key/value endpoint tags in the backup for "
                             "this scope",
                             name="(ep-tags — nothing restored)")
                    results.append(("ep-tags", "0"))

            # ── STAR ──
            star = data.get("star") or data.get("star_rules") or []
            if "star_rules" in elements and star:
                # Only restore rules that belong to THIS node's own scope. The
                # /cloud-detection/rules API returns inherited rules at every
                # level, so without this an account rule gets re-created at
                # every child site (reported by DJ Wilhelm, 2026-07). Mirrors
                # the firewall/device-control scope filters above, and also
                # repairs OLD backups that captured the inherited rules.
                _star_all = star
                _star_inherited = len(star)
                star = _star_rules_for_scope(star, ntype)
                _star_kept = {id(r) for r in star}
                for _s_drop in _star_all:
                    if id(_s_drop) not in _star_kept:
                        _rec("star", _s_drop, "inherited",
                             f"rule is owned by another scope and only "
                             f"inherited at this {ntype} — restoring it here "
                             f"would duplicate it at every child scope")
                if not star:
                    log(f"  star: 0 rules at {ntype} scope "
                        f"({_star_inherited} inherited rules skipped)")
            if "star_rules" in elements and star:
                def _create_star(rule):
                    api.create_star_rule(
                        scope,
                        migtools.prepare_star_rule(
                            rule, datetime.now(timezone.utc)))
                _r_bulk("star", star, _create_star)
            elif "star_rules" in elements:
                _nothing("star", "star" in data or "star_rules" in data)

            # ── Saved filters ──
            dv = data.get("deepVisibility", {})
            flt = (dv.get("filters") if dv else data.get("saved_filters")) or []
            if "saved_filters" in elements and flt:
                _r_bulk("dv-filters", flt,
                        lambda f: api.create_saved_filter(scope, _clean_for_restore(f)))
            elif "saved_filters" in elements:
                _nothing("dv-filters",
                         "filters" in (data.get("deepVisibility") or {})
                         or "saved_filters" in data)

            # ── Config overrides ──
            ovr = data.get("config", {}).get("overrides") or []
            if "config_overrides" in elements and ovr:
                # Repair OLD backups, which captured the descendant overrides
                # the API returns at every level. Without this an account
                # restore re-creates its groups' overrides at account scope.
                _ovr_all = ovr
                _ovr_seen = len(ovr)
                ovr = _overrides_for_scope(ovr, ntype)
                _ovr_kept = {id(o) for o in ovr}
                for _o_drop in _ovr_all:
                    if id(_o_drop) not in _ovr_kept:
                        _rec("overrides", _o_drop, "inherited",
                             f"override belongs to "
                             f"'{_o_drop.get('scope', '?')}' scope, not this "
                             f"{ntype} — it is restored with the node that "
                             f"owns it (if that scope is part of this "
                             f"migration)")
                _ovr_skipped = _ovr_seen - len(ovr)
                if _ovr_skipped:
                    # Log partial skips too, not just the all-dropped case:
                    # an override whose own scope isn't in this migration has
                    # no destination node and would otherwise disappear
                    # without a trace.
                    log(f"  overrides: {len(ovr)} at {ntype} scope "
                        f"({_ovr_skipped} belonging to another scope "
                        f"skipped)")
            if "config_overrides" in elements and ovr:
                # NOTE: this create takes NO scope filter — `data` carries
                # both `scope` (which `_clean_for_restore` strips, so
                # `_override_payload` re-injects the override's OWN scope)
                # and the nested destination scope reference that binds the
                # override to this site/group. See `_override_payload` and
                # `S1API.create_config_override`.
                def _build_override(o):
                    return _override_payload(o, ntype, dest_id or "")

                def _create_override(o):
                    body = _build_override(o)
                    try:
                        return api.create_config_override(body)
                    except Exception as exc:
                        msg = (str(exc) + " "
                               + str(getattr(exc, "detail", ""))).lower()
                        # Single-account consoles have no global scope and
                        # reject scope="global". Map the override onto the
                        # destination account and retry once.
                        if ("global" in msg
                                and "not a valid choice" in msg):
                            acct_id = getattr(self, "_acct_id", "").strip()
                            body["scope"] = "account"
                            if acct_id:
                                body["account"] = {"id": acct_id}
                            self._operation_log.append(
                                f"    ↳ retrying override at account scope "
                                f"(destination has no global scope)")
                            return api.create_config_override(body)
                        raise
                _r_bulk("overrides", ovr, _create_override)
            elif "config_overrides" in elements:
                _nothing("overrides",
                         "overrides" in (data.get("config") or {}))

            # ── Settings ──
            stg = data.get("settings", {})
            for skey, setter in [
                ("notifications", api.set_notification_settings),
                ("syslog", api.set_syslog_settings),
                ("activeDirectory", api.set_ad_settings),
            ]:
                if stg.get(skey):
                    _r(f"set-{skey[:4]}", setter, scope,
                       _clean_for_restore(stg[skey]))
            # SMTP: the API never returns passwords, so the PUT always
            # fails with "Password is missing". Show a gentle skip
            # instead of a scary error.
            if stg.get("smtp"):
                self._set_skip_label("set-smtp")
                ui(lambda n=nid: pt.set_detail(n, "restoring set-smtp…"))
                try:
                    api.set_smtp_settings(scope,
                                          _clean_for_restore(stg["smtp"]))
                    results.append(("set-smtp", "ok"))
                    _rec("set-smtp", None, "created", name="SMTP settings")
                except Exception as exc:
                    detail = _err_detail(exc).lower()
                    if "password" in detail and "missing" in detail:
                        results.append(("set-smtp",
                                        "skipped (password is write-only"
                                        " — re-enter manually)"))
                        _rec("set-smtp", None, "manual",
                             "the API never returns the SMTP password, so the "
                             "destination rejects the write — re-enter the "
                             "relay password in Settings → SMTP",
                             name="SMTP settings")
                        self._operation_log.append(
                            "    ℹ SMTP: password not migrated (API "
                            "never returns it). Re-enter in destination "
                            "console → Settings → SMTP.")
                    else:
                        results.append(("set-smtp",
                                        f"ERR: {_err_detail(exc)}"))
                        failed_items.append({
                            "element": "set-smtp",
                            "name": "set-smtp",
                            "error": _err_detail(exc)[:500],
                        })
                        _rec("set-smtp", None, "failed", _err_detail(exc),
                             name="SMTP settings")

            # ── SSO (handled separately) ──
            # SSO is tenant-specific and the most failure-prone setting: the
            # destination often returns a 5xx when fed the source tenant's
            # SP/console-bound values. Try the full payload first, then retry
            # without the source-bound SP fields so the portable IdP-side
            # config (certificate, login URL, issuer) still lands.
            if stg.get("sso"):
                def _set_sso(cfg):
                    cleaned = _clean_sso_for_restore(cfg)
                    try:
                        return api.set_sso_settings(scope, cleaned)
                    except Exception:
                        stripped = {k: v for k, v in cleaned.items()
                                    if k not in _SSO_SP_BOUND}
                        if stripped != cleaned:
                            dropped = sorted(set(cleaned) & _SSO_SP_BOUND)
                            self._operation_log.append(
                                "    ↳ retrying SSO without source-tenant-"
                                f"bound field(s): {', '.join(dropped)}")
                            return api.set_sso_settings(scope, stripped)
                        raise
                # SSO is tenant-specific and frequently un-migratable (the
                # destination returns a 5xx because the SAML cert/URLs are
                # bound to the source tenant). Per operator request: try it
                # (with the SP-field retry above), but if it still fails just
                # SKIP it — keep the destination's own SSO config and do NOT
                # pollute the run with an SSO failure. The destination's
                # existing SSO is left untouched.
                try:
                    _set_sso(stg["sso"])
                    results.append(("set-sso", "ok"))
                    _rec("set-sso", None, "created", name="SSO/SAML settings")
                except Exception as exc:
                    detail = _err_detail(exc)
                    results.append(("set-sso", "skipped"))
                    _rec("set-sso", None, "manual",
                         f"destination rejected the source tenant's SAML "
                         f"config ({detail[:200]}); the destination's own SSO "
                         f"was left untouched — configure SSO manually",
                         name="SSO/SAML settings")
                    self._operation_log.append(
                        f"  ⊘ SSO not migrated — destination rejected it "
                        f"({detail[:100]}). Keeping the destination's own "
                        f"SSO config; configure SSO manually if needed.")
                    cli_log(f"{npath} set-sso skipped (not migratable): "
                            f"{detail[:120]}", "warning")
            if stg.get("recipients"):
                _r("recipients", api.set_notification_recipients,
                   scope, stg["recipients"])

            # ── Threat Intel ──
            ti = data.get("threatIntel") or []
            if "threat_intel" in elements and ti:
                self._set_skip_label("threat-intel")
                ok = fail = 0
                batch = []
                for ioc in ti:
                    if self._skip_element or self._cancelled:
                        break
                    batch.append(ioc)
                    if len(batch) >= 100:
                        try:
                            api.upsert_threat_intel(scope, batch)
                            ok += len(batch)
                            _rec("threat-intel", None, "created",
                                 name=f"{len(batch)} indicator(s) — batch "
                                      f"ending {_item_id(batch[-1], 'ioc')}")
                        except Exception as _ti_exc:
                            fail += len(batch)
                            for _ioc in batch:
                                _rec("threat-intel", _ioc, "failed",
                                     _err_detail(_ti_exc))
                        batch = []
                # Flush the final partial batch only if we weren't asked to
                # skip/stop mid-stream (an interrupted run leaves it unsent).
                if batch and not (self._skip_element or self._cancelled):
                    try:
                        api.upsert_threat_intel(scope, batch)
                        ok += len(batch)
                        _rec("threat-intel", None, "created",
                             name=f"{len(batch)} indicator(s) — final batch")
                    except Exception as _ti_exc:
                        fail += len(batch)
                        for _ioc in batch:
                            _rec("threat-intel", _ioc, "failed",
                                 _err_detail(_ti_exc))
                elif batch:
                    for _ioc in batch:
                        _rec("threat-intel", _ioc, "skipped",
                             "run cancelled/skipped before this batch was "
                             "sent")
                _skip_reset("threat-intel")
                results.append(("threat-intel", f"{ok}/{ok+fail}"))

            # ── Log collection rules ──
            lcr = data.get("logCollectionRules") or []
            if "log_collection_rules" in elements and lcr:
                _r_bulk("log-rules", lcr,
                        lambda r: api.create_log_collection_rule(_clean_for_restore(r)))
            elif "log_collection_rules" in elements:
                _nothing("log-rules", "logCollectionRules" in data)

            # ── Auto-upgrade policies ──
            aup = data.get("autoUpgradePolicies") or []
            if "auto_upgrade_policies" in elements and aup:
                _r_bulk("upgrade-pol", aup,
                        lambda p: api.create_auto_upgrade_policy(_clean_for_restore(p)))
            elif "auto_upgrade_policies" in elements:
                _nothing("upgrade-pol", "autoUpgradePolicies" in data)

            # ── Locations ──
            # S1 only accepts location filters with accountIds / siteIds —
            # passing groupIds returns "Unknown field". Also the per-site
            # "Fallback" location is auto-created by S1 and has no
            # identifiers, so re-posting it returns "At least one identifier
            # must be defined". Skip both.
            locs = data.get("locations") or []

            def _skip_group_locations(items):
                self._operation_log.append(
                    "  ↻ Locations skipped at group scope "
                    "(S1 locations are site/account-only)")
                for loc in items:
                    _rec("locations", loc, "inherited",
                         "SentinelOne locations exist only at site/account "
                         "scope — this group's locations are restored with "
                         "its parent site")

            if "locations" in elements and locs and ntype != "group":
                def _has_identifier(loc: dict) -> bool:
                    # S1 location identifiers: IP / range, MAC, DNS suffix,
                    # gateway, AD site, registry. Tolerate any non-empty
                    # identifier list.
                    for k in ("identifiers", "ipAddresses", "macAddresses",
                              "dnsSuffixes", "gatewayIps", "gatewayMacs",
                              "adSiteNames", "registryKeys", "subnets"):
                        v = loc.get(k)
                        if isinstance(v, list) and v:
                            return True
                    return False

                real_locs = [l for l in locs if _has_identifier(l)]
                for _l in locs:
                    if not _has_identifier(_l):
                        _rec("locations", _l, "skipped",
                             "auto-created location with no identifiers "
                             "(e.g. 'Fallback') — SentinelOne creates it on "
                             "the destination by itself")
                skipped = len(locs) - len(real_locs)
                if skipped:
                    self._operation_log.append(
                        f"  ↻ Skipped {skipped} auto-created location(s) "
                        f"with no identifiers (e.g. Fallback)")
                if real_locs:
                    _r_bulk("locations", real_locs,
                            lambda l: api.create_location(
                                scope, _clean_for_restore(l)))
            elif "locations" in elements and locs and ntype == "group":
                # Quiet skip — locations are site/account-only on S1.
                _skip_group_locations(locs)
            elif "locations" in elements and ntype != "group":
                _nothing("locations", "locations" in data)

            # ── Webhooks ──
            # Not migratable — the v2.1 API exposes no webhook endpoint, so
            # these have to be recreated by hand on the destination.
            if "webhooks" in elements:
                results.append(("webhooks", "manual"))
            if "webhooks" in elements and ntype != "group":
                _rec("webhooks", None, "manual",
                     "the SentinelOne v2.1 API exposes no webhook endpoint — "
                     "webhooks cannot be read or written by any tool and must "
                     "be re-created by hand on the destination",
                     name="(all webhooks at this scope)")

            # ── Scheduled reports ──
            sched = data.get("scheduledReports") or []
            if "scheduled_reports" in elements and sched:
                def _create_sched_report(rep):
                    payload, filled = _sched_report_payload(rep)
                    if filled:
                        self._operation_log.append(
                            f"    ↳ sched-rep '{rep.get('name', '?')}': "
                            f"{', '.join(filled)} null on the source but "
                            f"rejected as null by the create API — sent as "
                            f"{', '.join(f'{k}={_SCHED_REPORT_DEFAULTS[k]!r}' for k in filled)}")
                    return api.create_scheduled_report(scope, payload)

                _r_bulk("sched-rep", sched, _create_sched_report)
            elif "scheduled_reports" in elements:
                _nothing("sched-rep", "scheduledReports" in data)

            # ── Marketplace inventory (read-only, log only) ──
            mkt = data.get("marketplaceApps") or []
            if "marketplace_apps" in elements and mkt:
                names = ", ".join(
                    (a.get("name") or a.get("applicationName") or "?")
                    for a in mkt[:20])
                more = f" (+{len(mkt) - 20} more)" if len(mkt) > 20 else ""
                self._operation_log.append(
                    f"  ℹ Marketplace apps to re-install manually "
                    f"({len(mkt)}): {names}{more}")
                results.append(("mkt-apps", f"{len(mkt)} listed"))
                for _app in mkt:
                    _rec("mkt-apps", _app, "manual",
                         "marketplace applications carry per-tenant "
                         "credentials and cannot be created through the API — "
                         "re-install and re-authorise on the destination",
                         name=(_app.get("name")
                               or _app.get("applicationName") or "?"))

            # ── Remote Scripts library (inventory, log only) ──
            # The script body lives in per-tenant cloud storage and is not in
            # the backup payload, so scripts can't be re-created via the API.
            # List them so the operator can re-upload manually on the dest.
            scripts = data.get("scripts") or []
            if "scripts" in elements and scripts:
                names = ", ".join(
                    (s.get("scriptName") or s.get("name") or "?")
                    for s in scripts[:20])
                more = f" (+{len(scripts) - 20} more)" if len(scripts) > 20 else ""
                self._operation_log.append(
                    f"  ℹ Remote scripts to re-upload manually "
                    f"({len(scripts)}): {names}{more}")
                results.append(("scripts", f"{len(scripts)} listed"))
                for _sc in scripts:
                    _rec("scripts", _sc, "manual",
                         "the script body lives in per-tenant cloud storage "
                         "and is not part of the backup — re-upload the "
                         "script on the destination",
                         name=(_sc.get("scriptName")
                               or _sc.get("name") or "?"))

            roles = data.get("roles") or []
            if "roles" in elements and roles and ntype == "account":
                r_acct = dest_id or ""
                try:
                    existing_roles = {
                        (r.get("name") or "").strip().lower()
                        for r in (api.get_roles(
                            params={"accountIds": r_acct}) or [])}
                except Exception:
                    existing_roles = set()
                creatable_roles = []
                skipped_predef = 0
                for r in roles:
                    if not isinstance(r, dict):
                        continue
                    # Predefined roles exist on every console; the list/detail
                    # endpoints flag them via `predefined` OR `predefinedRole`.
                    if r.get("predefined") is True or r.get("predefinedRole") is True:
                        skipped_predef += 1
                        _rec("roles", r, "inherited",
                             "predefined SentinelOne role — already exists on "
                             "every console, nothing to create")
                        continue
                    nm = (r.get("name") or "").strip().lower()
                    if not nm:
                        _rec("roles", r, "skipped",
                             "role has no name in the backup")
                        continue
                    if nm in existing_roles:
                        _rec("roles", r, "exists",
                             "a role with this name already exists on the "
                             "destination account — left untouched")
                        continue
                    creatable_roles.append(r)
                if skipped_predef:
                    self._operation_log.append(
                        f"  ℹ Skipped {skipped_predef} predefined role(s) — "
                        f"they exist on every console")
                if creatable_roles:
                    # Fetch the destination's create-ready role template once so
                    # every new role starts from the dest schema + licensed
                    # permission set (see _build_role_payload). Best-effort:
                    # fall back to a name/description-only payload if it fails.
                    scope_filter = _role_scope_filter(r_acct)
                    try:
                        role_template = api.get_role_template(
                            params={"accountIds": r_acct})
                    except Exception as e:
                        role_template = None
                        self._operation_log.append(
                            f"  ⚠ Role template unavailable ({e}); creating "
                            f"roles with name/description only")

                    def _create_role(r):
                        payload = _build_role_payload(r, role_template)
                        # S1 refuses a role that grants nothing ("You must
                        # have at least one permission configured", code
                        # 4000010). Without the destination template there
                        # is no permission tree to send, so posting it is a
                        # guaranteed failure with a misleading error — say
                        # what actually went wrong instead.
                        if not _find_permission_list(payload):
                            raise RuntimeError(
                                "no permission tree to send — the "
                                "destination's role template could not be "
                                "fetched, and S1 rejects a role with no "
                                "permissions. Create this role by hand on "
                                "the destination, or re-run once "
                                "GET /rbac/role works for this account.")
                        try:
                            return api.create_role(payload, scope_filter)
                        except Exception as exc:
                            trimmed, dropped = _strip_unknown_fields(
                                payload, _err_detail(exc))
                            if not dropped:
                                raise
                            # Dropping the permission tree to satisfy an
                            # "Unknown field" rejection leaves a role that
                            # grants nothing, which S1 refuses outright —
                            # the retry cannot succeed, so don't pretend.
                            if not _find_permission_list(trimmed):
                                raise RuntimeError(
                                    f"destination rejected "
                                    f"{', '.join(dropped)} as an unknown "
                                    f"field, and removing it leaves the "
                                    f"role with no permissions, which S1 "
                                    f"also refuses. The destination's role "
                                    f"schema differs from this backup — "
                                    f"create the role by hand. Original "
                                    f"error: {_err_detail(exc)[:200]}")
                            resp = api.create_role(trimmed, scope_filter)
                            self._operation_log.append(
                                f"    ↳ role '{r.get('name', '?')}': the "
                                f"destination rejected "
                                f"{', '.join(dropped)} as an unknown "
                                f"field, so the role was created WITHOUT "
                                f"it — set its permissions by hand on the "
                                f"destination")
                            cli_log(
                                f"role '{r.get('name', '?')}' created "
                                f"without {', '.join(dropped)} — its "
                                f"permissions need setting by hand",
                                "warning")
                            return resp

                    _r_bulk("roles", creatable_roles, _create_role)
            elif "roles" in elements and ntype == "account":
                # Every other element reports when it has nothing to do;
                # roles did not, so an account node with no captured roles
                # produced no log line at all and looked like the restore
                # had silently skipped RBAC entirely (DJ Wilhelm, 2.3.2).
                _nothing("roles", "roles" in data)

            # ── Service users (API users) ──
            # These used to be captured for audit only, so a migration that
            # ticked `service_users` reported nothing and created nothing
            # (Landeshauptstadt München, 2026-09). The API token itself is
            # genuinely un-migratable — S1 shows a token once, at creation —
            # but the service user IS creatable, so re-create it with the
            # source's name/description/scope and tell the operator to issue
            # a fresh token on the destination.
            svc_users = data.get("serviceUsers") or []
            if "service_users" in elements and svc_users and ntype == "account":
                su_acct = dest_id or ""
                try:
                    existing_svc = {
                        (s.get("name") or "").strip().lower()
                        for s in (api.get_service_users(
                            params={"accountIds": su_acct}) or [])}
                except Exception:
                    existing_svc = set()
                # Destination sites and roles by NAME — source IDs never
                # match across consoles, names do.
                try:
                    dest_sites = {
                        (s.get("name") or "").strip().lower(): s.get("id")
                        for s in (api.get_sites(
                            params={"accountIds": su_acct}) or [])}
                except Exception:
                    dest_sites = {}
                try:
                    dest_su_roles = {
                        (r.get("name") or "").strip().lower(): r.get("id")
                        for r in ((api.get_roles() or [])
                                  + (api.get_roles(
                                      params={"accountIds": su_acct}) or []))}
                except Exception:
                    dest_su_roles = {}

                creatable_svc = []
                already = 0
                for s in svc_users:
                    if not isinstance(s, dict):
                        continue
                    nm = (s.get("name") or "").strip()
                    if not nm:
                        _rec("svc-users", s, "skipped",
                             "service user has no name in the backup")
                        continue
                    if nm.lower() in existing_svc:
                        already += 1
                        _rec("svc-users", s, "exists",
                             "a service user with this name already exists "
                             "on the destination — left untouched")
                        continue
                    creatable_svc.append(s)

                if creatable_svc:
                    self._operation_log.append(
                        f"  🔑 Creating {len(creatable_svc)} service user(s). "
                        f"API tokens are NOT migrated — SentinelOne reveals a "
                        f"token only once, at creation. Issue a new token for "
                        f"each in the destination console → Settings → Users "
                        f"→ Service Users, and update whatever integration "
                        f"used the old one.")
                    for s in creatable_svc:
                        gaps = _unresolved_service_user_scopes(
                            s, dest_sites, dest_su_roles)
                        if gaps:
                            self._operation_log.append(
                                f"    ⚠ '{s.get('name')}': scope(s) "
                                f"{', '.join(gaps)} don't exist on the "
                                f"destination — creating the user at account "
                                f"scope; re-grant its access manually")
                    _r_bulk("svc-users", creatable_svc,
                            lambda s: api.create_service_user(
                                _build_service_user_payload(
                                    s, su_acct, dest_sites, dest_su_roles)))
                elif already:
                    results.append(("svc-users", f"{already} exist"))
            elif "service_users" in elements and ntype == "account":
                _nothing("svc-users", "serviceUsers" in data)

            # ── Console (human) users ──
            # Only locally-created users can be provisioned via API. SSO/SCIM
            # users auto-provision on first login, so re-creating them here is
            # wrong (and the destination rejects it). Creating a user makes S1
            # send an invitation email — the operator opted in by ticking the
            # 'console_users' element.
            cusers = data.get("consoleUsers") or []
            if "console_users" in elements and cusers and ntype == "account":
                acct_id = dest_id or ""
                # Existing destination users (by email) so we skip duplicates.
                try:
                    existing = api.get_users(
                        params={"accountIds": acct_id}, max_items=500)
                    existing_emails = {
                        (u.get("email") or "").strip().lower()
                        for u in existing}
                except Exception:
                    existing_emails = set()
                # Destination roles by name → id, for role remapping (role IDs
                # never match across consoles, but built-in names do).
                try:
                    dest_roles = {
                        (r.get("name") or "").strip().lower(): r.get("id")
                        for r in ((api.get_roles() or [])
                                  + (api.get_roles(
                                      params={"accountIds": acct_id}) or []))}
                except Exception:
                    dest_roles = {}

                migratable = []
                skipped_remote = 0
                for u in cusers:
                    src = str(u.get("source") or u.get("origin") or "").lower()
                    if src and src != "local":
                        skipped_remote += 1  # sso / scim — auto-provisioned
                        _rec("users", u, "skipped",
                             f"{src.upper()} user — auto-provisions on first "
                             f"login once SSO/SCIM works on the destination; "
                             f"creating it by API is rejected")
                        continue
                    email = (u.get("email") or "").strip()
                    if not email:
                        _rec("users", u, "skipped",
                             "user has no email address in the backup")
                        continue
                    if email.lower() in existing_emails:
                        _rec("users", u, "exists",
                             "a user with this email already exists on the "
                             "destination account — left untouched")
                        continue
                    migratable.append(u)

                if skipped_remote:
                    self._operation_log.append(
                        f"  ℹ Skipped {skipped_remote} SSO/SCIM user(s) — "
                        f"they auto-provision on first login once SSO works")
                if migratable:
                    self._operation_log.append(
                        f"  ✉ Creating {len(migratable)} console user(s) — "
                        f"SentinelOne emails each one an invitation to log in")

                    def _create_user(u):
                        payload = {
                            "email": (u.get("email") or "").strip(),
                            "fullName": (u.get("fullName")
                                         or u.get("email") or ""),
                            "accountId": acct_id,
                        }
                        role_name = u.get("role")
                        if isinstance(role_name, str) and role_name.strip():
                            rid = dest_roles.get(role_name.strip().lower())
                            payload["role"] = rid or role_name
                        return api.create_user(payload)

                    _r_bulk("users", migratable, _create_user)

            # ── Build summary and update table ──
            ok_parts = []
            skip_parts = []
            err_parts = []
            for name, val in results:
                if val == "ok":
                    ok_parts.append(name)
                elif val == "exists":
                    skip_parts.append(name)
                elif isinstance(val, str) and val.startswith("ERR:"):
                    err_parts.append(f"{name}[{val[5:].strip()[:50]}]")
                elif val == "ERR":
                    err_parts.append(name)
                elif isinstance(val, str):
                    if "new" in val or "exist" in val or "err" in val:
                        ok_parts.append(f"{name}({val})")
                    else:
                        ok_parts.append(f"{name}:{val}")
            summary = ", ".join(ok_parts) if ok_parts else ""
            if skip_parts:
                summary += f"  ≡ {','.join(skip_parts)}" if summary else f"all exist: {','.join(skip_parts)}"
            if err_parts:
                summary += f"  ✗ {','.join(err_parts)}"
            if not summary:
                summary = "no data"

            if err_parts and not ok_parts:
                ui(lambda n=nid, s=summary: pt.set_error(n, s))
                self._checkpoint[i] = "error"
            else:
                ui(lambda n=nid, s=summary: pt.set_done(n, s))
                self._checkpoint[i] = "done"

            # ── Diff-panel: snapshot destination AFTER the writes land ──
            # This is the "after" state the operator wants to compare to
            # the backup. Same network cost as the "before" snapshot.
            try:
                snap_after = _fetch_dest_snapshot(
                    api, ntype, dest_id or "", light=True)
                if hasattr(self, "diff_panel"):
                    ui(lambda ii=i, t=ntype, d=snap_after:
                       self.diff_panel.record_dest_snapshot(
                           ii, t, d, "after"))
            except Exception:
                pass

            # detailed log + structured report
            self._operation_log.append(
                f"[{ntype.upper()}] {npath} — {summary}")
            node_report = {
                "path": npath, "type": ntype, "status": "done",
                "summary": summary, "elements": {},
                "failed_items": failed_items,
                "index": i, "dest_id": dest_id, "started_at": node_t0,
                "seconds": round(_time.time() - node_t0, 2),
            }
            for rname, rval in results:
                self._operation_log.append(f"  {rname}: {rval}")
                node_report["elements"][rname] = rval
            if err_parts and not ok_parts:
                node_report["status"] = "error"
            self._report_nodes.append(node_report)

        # ── Group ranking (must run after every group exists) ──
        self._rerank_groups(api, run_scope["rank_nodes"])

        self._operation_log.append(
            f"Total: {restored} restored, {skipped} skipped (of {total})")
        return restored

    def _ledger_add(self, node, scope, element, item, status, reason="",
                    kind=""):
        """Append one row to the per-item restore ledger.

        The restore results table only ever carried counts, so "45 backed
        up, 43 restored" gave the operator no way to find the missing two.
        Every create/skip path records a NAMED row here and the Migration
        Gap Report groups them into one tab per element. `status` must be
        one of export_utils.GAP_STATUSES."""
        if not hasattr(self, "_item_ledger"):
            self._item_ledger = []
        self._item_ledger.append({
            "node": str(node or ""),
            "scope": str(scope or ""),
            "element": str(element or "other"),
            "kind": str(kind or ""),
            "item": str(item or "")[:200],
            "status": str(status or ""),
            "reason": str(reason or "")[:500],
        })

    def _record_site_element(self, site_path, label, value):
        """Fold a post-pass result into the site's already-emitted report row."""

        # The group-ranking pass can only run once every group exists, i.e.
        # after each node has been reported. Without this the outcome lived
        # in the operation log only and never reached the restore report —
        # which is precisely how a 500 on /groups/ranks looked like a clean
        # run (Landeshauptstadt München, 2026-09).
        sval = str(value)
        self._ledger_add(
            site_path, "site", label, label,
            "failed" if sval.startswith("ERR:") else "created",
            sval if sval.startswith("ERR:") else "")
        want = (site_path or "").rstrip("/")
        for report in reversed(self._report_nodes):
            if report.get("type") != "site":
                continue
            if (report.get("path") or "").rstrip("/") != want:
                continue
            report.setdefault("elements", {})[label] = value
            if str(value).startswith("ERR:"):
                report["status"] = "error"
            summary = report.get("summary") or ""
            if summary in ("", "no data"):
                report["summary"] = f"{label}: {value}"
            else:
                report["summary"] = f"{summary}, {label}: {value}"
            return True
        return False

    def _rerank_groups(self, api, backup):
        """Re-apply the source's dynamic-group ranking, per site.

        Rank decides which dynamic group wins an agent when several match,
        so what has to survive the migration is the ORDER, not the numbers.
        Two things the previous implementation got wrong:

        * It pushed every backed-up rank through PUT /groups/{id} inside the
          per-group node loop, i.e. in backup order. S1 renumbers the
          neighbours on each of those calls, so every PUT returned 200 while
          the final order came out scrambled.
        * Its bulk fallback sent whatever group IDs it had matched by name,
          and a partial list of a site's dynamic groups makes /groups/ranks
          return 500 — which was then swallowed into the operation log.

        This pass runs once per site, after every group exists: it takes the
        site's FULL set of destination dynamic groups, orders them by the
        source rank, applies the order, then re-reads the site to verify.
        """
        # {(account_name, site_name): {group_name: source_rank}}
        wanted = {}
        for node in backup or []:
            if node.get("type") != "group":
                continue
            grp = node.get("group") or {}
            rank, name = grp.get("rank"), grp.get("name")
            # Only dynamic groups carry a rank; static/pinned come back None.
            if rank is None or not name:
                continue
            parts = (node.get("path") or "").rstrip("/").split("/")
            if len(parts) < 2:
                continue
            wanted.setdefault((parts[0], parts[1]), {})[name] = rank
        if not wanted:
            return

        try:
            accounts = {a.get("name"): a.get("id")
                        for a in (api.get_accounts() or [])}
        except Exception as e:
            self._operation_log.append(
                f"  ⚠ Group ranking skipped — could not list destination "
                f"accounts ({_err_detail(e)[:100]})")
            return

        sites_by_account = {}
        for (acct_name, site_name), ranks in sorted(wanted.items()):
            acct_id = accounts.get(acct_name)
            if not acct_id:
                continue
            if acct_id not in sites_by_account:
                try:
                    sites_by_account[acct_id] = api.get_sites(
                        params={"accountIds": acct_id}) or []
                except Exception:
                    sites_by_account[acct_id] = []
            site_id = next((s.get("id")
                            for s in sites_by_account[acct_id]
                            if s.get("name") == site_name), None)
            if not site_id:
                continue
            self._apply_group_ranks(
                api, f"{acct_name}/{site_name}", site_id, ranks)

    def _apply_group_ranks(self, api, site_path, site_id, wanted_ranks):
        """Order one site's dynamic groups and verify the result landed."""
        def _dynamic():
            return [g for g in (api.get_groups(
                        params={"siteIds": site_id}) or [])
                    if g.get("type") == "dynamic" and g.get("id")]

        try:
            groups = _dynamic()
        except Exception as e:
            detail = _err_detail(e)
            self._operation_log.append(
                f"  ✗ Group ranking for {site_path}: could not list "
                f"destination groups ({detail[:100]})")
            self._record_site_element(site_path, "group-ranks",
                                      f"ERR: {detail[:80]}")
            return

        # Groups the source ranked come first, in source order. Anything the
        # destination has on top of that keeps its current relative order at
        # the end, so /groups/ranks always receives the site's complete
        # dynamic set instead of a partial list.
        ranked = sorted((g for g in groups if g.get("name") in wanted_ranks),
                        key=lambda g: (wanted_ranks[g["name"]],
                                       g.get("name") or ""))
        extra = sorted((g for g in groups if g.get("name") not in wanted_ranks),
                       key=lambda g: (g.get("rank") if g.get("rank") is not None
                                      else 10 ** 6, g.get("name") or ""))
        ordered = ranked + extra
        if len(ordered) < 2:
            return
        ids = [str(g["id"]) for g in ordered]
        names = {str(g["id"]): g.get("name") or str(g["id"]) for g in ordered}
        target = {gid: pos for pos, gid in enumerate(ids, start=1)}

        def _out_of_order():
            """IDs whose destination rank isn't the one we asked for, or
            None when the destination can't be re-read."""
            try:
                live = {str(g["id"]): g.get("rank") for g in _dynamic()}
            except Exception:
                return None
            return [gid for gid in ids if live.get(gid) != target[gid]]

        bulk_err = ""
        try:
            api.reorder_groups(site_id, ids)
        except Exception as e:
            bulk_err = _err_detail(e)

        drift = _out_of_order()
        if drift:
            # Deterministic fallback: set the ranks one group at a time,
            # best rank FIRST. Applied in ascending order each write either
            # lands on its final rank or pushes only the not-yet-placed
            # groups down, so the sequence converges on the source order.
            if bulk_err:
                self._operation_log.append(
                    f"    ↳ {site_path}: PUT /groups/ranks rejected "
                    f"({bulk_err[:80]}) — falling back to per-group rank "
                    f"updates")
            for gid in ids:
                try:
                    api.update_group(gid, {"name": names[gid],
                                           "rank": target[gid]})
                except Exception as e:
                    self._operation_log.append(
                        f"    ✗ rank {target[gid]} for group "
                        f"'{names[gid]}': {_err_detail(e)[:80]}")
            drift = _out_of_order()

        if drift is None:
            self._operation_log.append(
                f"  ⚠ Group ranking for {site_path}: applied to "
                f"{len(ids)} dynamic group(s) but the destination could "
                f"not be re-read to verify it")
            self._record_site_element(site_path, "group-ranks",
                                      f"{len(ids)} applied (unverified)")
        elif drift:
            worst = ", ".join(names[g] for g in drift[:5])
            more = f" (+{len(drift) - 5} more)" if len(drift) > 5 else ""
            self._operation_log.append(
                f"  ✗ Group ranking for {site_path}: {len(drift)} of "
                f"{len(ids)} dynamic group(s) are still out of order "
                f"({worst}{more}) — set their rank by hand in the "
                f"destination console")
            cli_log(f"{site_path}: group ranking incomplete "
                    f"({len(drift)}/{len(ids)} out of order)", "error")
            self._record_site_element(
                site_path, "group-ranks",
                f"ERR: {len(drift)}/{len(ids)} still out of order")
        else:
            self._operation_log.append(
                f"  ✓ Group ranking for {site_path}: ordered "
                f"{len(ids)} dynamic group(s)")
            self._record_site_element(site_path, "group-ranks",
                                      f"{len(ids)} ordered")

    def _confirm_account_created(self, api, new_id, name, progress=None):
        """Return True only if an account with `new_id` (or `name`) is really
        on the destination after a create. POST /accounts can answer 200 and
        persist nothing; without this check the run reports a phantom account
        and every site/group under it then fails to find its parent.

        Reads bypass the scope cache (get_account_by_id / a forced refetch)
        and are polled a few times because creation can take a moment to
        become visible.
        """
        _p = progress or (lambda msg: None)
        import time as _t
        # Check immediately, then one short retry to cover the case where the
        # console needs a moment to surface a genuinely-created account. Kept
        # brief so a token that CAN'T create accounts fails fast (dozens of
        # 6s waits in a row is exactly what made the run look frozen).
        for attempt in range(2):
            try:
                if api.get_account_by_id(new_id):
                    return True
            except Exception:
                pass
            try:
                api.invalidate_scope_cache("accounts")
                if _account_in_list(api.get_accounts(), new_id, name):
                    return True
            except Exception:
                pass
            if attempt == 0:
                _p(f"verifying account '{name}' exists…")
                _t.sleep(1.0)
        return False

    def _resolve_dest_id(self, api, node, log, progress=None):
        """Resolve destination ID, auto-creating sites/groups if missing."""
        ntype = node.get("type")
        npath = node.get("path", "")
        _p = progress or (lambda msg: None)

        if ntype == "global":
            return None

        if ntype == "account":
            name = node.get("account", {}).get("name", "")
            _p(f"resolving account '{name}'…")
            accts = api.get_accounts()
            dest_acct_id = getattr(self, "_acct_id", "").strip()
            if dest_acct_id:
                # Prefer exact ID match — guarantees the right account even if name differs
                id_match = [a for a in accts if str(a.get("id", "")) == dest_acct_id]
                if id_match:
                    found = id_match[0]
                    _p(f"found account by ID → '{found['name']}' (id={dest_acct_id})")
                    if found.get("name") != name:
                        self._operation_log.append(
                            f"  ℹ Account name differs: backup has '{name}', "
                            f"destination has '{found['name']}' — matched by ID")
                    return found["id"]
                # ID not found — fall back to name match with a warning
                self._operation_log.append(
                    f"  ⚠ Target account ID {dest_acct_id} not found in destination "
                    f"— falling back to name match for '{name}'")
            match = [a for a in accts if a.get("name") == name]
            if match:
                found = match[0]
                if dest_acct_id and str(found.get("id", "")) != dest_acct_id:
                    self._operation_log.append(
                        f"  ⚠ Name-matched account '{name}' has ID {found['id']}, "
                        f"expected {dest_acct_id} — verify this is the correct account!")
                _p(f"found account → id={found['id']}")
                return found["id"]

            # Not among ACTIVE accounts — but `get_accounts()` filters
            # states=active, so an expired/deleted account still holding this
            # name is invisible above. Creating would then be rejected for a
            # name clash the operator can't see, so surface it explicitly.
            try:
                stale = [a for a in api.get_accounts_any_state(name=name)
                         if a.get("name") == name]
            except Exception:
                stale = []
            if stale:
                st = stale[0]
                self._operation_log.append(
                    f"  ⚠ Account '{name}' already exists in state="
                    f"{st.get('state')} (id={st.get('id')}) — it is not "
                    f"active, so it cannot be restored onto and its name "
                    f"cannot be reused. Reactivate it on the destination, "
                    f"or rename the backup's account.")
                cli_log(f"Account '{name}' exists but state="
                        f"{st.get('state')} — cannot create or restore onto "
                        f"it", "error")
                self._acct_create_error = {
                    "name": name,
                    "error": (f"an account named '{name}' already exists in "
                              f"state={st.get('state')} (id={st.get('id')}), "
                              f"so the name cannot be reused"),
                    "notes": ["Reactivate that account on the destination, "
                              "or use Structure Operations → Mangle Rename "
                              "to give the backup's account a free name."],
                }
                return None

            # ── Account not found — offer to create it ──
            if not self._auto_create_accounts:
                import threading as _thr
                # "create" | "create_all" | "skip"
                answer = [None]
                evt = _thr.Event()
                def _ask_create_acct(n=name):
                    dlg = ctk.CTkToplevel(self)
                    dlg.title("Account Not Found")
                    dlg.geometry("420x200")
                    dlg.resizable(False, False)
                    dlg.transient(self.winfo_toplevel())
                    try:
                        dlg.grab_set()
                    except Exception:
                        pass
                    ctk.CTkLabel(
                        dlg, text=f"Account '{n}' does not exist\n"
                        f"on the destination.",
                        font=(UI_FONT, 14, "bold"),
                        justify="center").pack(pady=(18, 12))
                    bf = ctk.CTkFrame(dlg, fg_color="transparent")
                    bf.pack(pady=8)
                    def _pick(v):
                        answer[0] = v
                        dlg.destroy()
                        evt.set()
                    ctk.CTkButton(
                        bf, text="Create", width=110, height=36,
                        fg_color=GREEN, hover_color=GREEN_HOVER,
                        font=(UI_FONT, 13, "bold"),
                        command=lambda: _pick("create")).pack(
                            side="left", padx=6)
                    ctk.CTkButton(
                        bf, text="Create All", width=110, height=36,
                        fg_color=BRAND, hover_color=BRAND_HOVER,
                        font=(UI_FONT, 13, "bold"),
                        command=lambda: _pick("create_all")).pack(
                            side="left", padx=6)
                    ctk.CTkButton(
                        bf, text="Skip", width=110, height=36,
                        fg_color=NEUTRAL, hover_color=NEUTRAL_HOVER,
                        font=(UI_FONT, 13, "bold"),
                        command=lambda: _pick("skip")).pack(
                            side="left", padx=6)
                    dlg.protocol("WM_DELETE_WINDOW",
                                 lambda: _pick("skip"))
                _p(f"⏸ account '{name}' not found — waiting for user…")
                self.after(0, _ask_create_acct)
                evt.wait()
                if answer[0] == "create_all":
                    self._auto_create_accounts = True
                    self._operation_log.append(
                        "  ✓ Auto-create enabled for all remaining accounts")
                    cli_log("Auto-creating all missing accounts from now on.",
                            "info")
                elif answer[0] == "skip":
                    self._operation_log.append(
                        f"  ⊘ Skipped account '{name}' (user declined create)")
                    _p(f"account '{name}' skipped")
                    return None
            # Build create payload. POST /accounts needs a full licences
            # block — every bundle must carry `surfaces`. Start from the
            # SOURCE account (that is what is being migrated) and fall
            # back to the destination's own SKU if those licences aren't
            # available on this tenant.
            src_acct = node.get("account", {}) or {}
            # Primary bundle (core SKU) of an existing destination
            # account — add-on bundles may not be assignable to new
            # accounts and cause "not available in your scope" errors.
            dest_bundle = None
            try:
                for a in (api.get_accounts() or []):
                    d_bundles = (a.get("licenses") or {}).get("bundles") or []
                    if d_bundles:
                        dest_bundle = d_bundles[0]
                        break
            except Exception:
                pass

            attempts = _account_create_attempts(src_acct, name, dest_bundle)
            sku_label = ", ".join(
                b.get("name", "?")
                for b in attempts[0]["licenses"].get("bundles", [])) or "?"

            _p(f"creating account '{name}' (bundle={sku_label})…")
            last_err = ""
            for create_data in attempts:
                try:
                    resp = api.create_account(create_data)
                    d = resp.get("data", {})
                    new_id = (d.get("id")
                              or (d.get("account", {}).get("id")
                                  if isinstance(d, dict) else None))
                    # A 2xx is NOT proof the account exists — some tenants
                    # answer 200 to POST /accounts and persist nothing (the
                    # console has no matching account afterwards). Confirm it
                    # is really there before reporting success, and log the
                    # raw response so a silent no-op is diagnosable.
                    if new_id:
                        try:
                            api.invalidate_scope_cache("accounts")
                        except Exception:
                            pass
                        confirmed = self._confirm_account_created(
                            api, str(new_id), name, _p)
                        if confirmed:
                            self._operation_log.append(
                                f"  ✓ AUTO-CREATED account '{name}' → "
                                f"id={new_id} (bundle={sku_label})")
                            _p(f"created account '{name}' → id={new_id}")
                            return new_id
                        last_err = (f"POST /accounts returned id={new_id} but "
                                    f"no such account exists afterwards "
                                    f"(response={str(resp)[:200]})")
                        self._operation_log.append(
                            f"    ↳ create reported id={new_id} but the "
                            f"account is NOT on the destination — "
                            f"treating as failed. Raw: {str(resp)[:200]}")
                    else:
                        last_err = (f"POST /accounts returned no id "
                                    f"(response={str(resp)[:200]})")
                        self._operation_log.append(
                            f"    ↳ attempt returned no account id. "
                            f"Raw: {str(resp)[:200]}")
                except Exception as exc:
                    # Full detail — this is the console's own explanation
                    # (e.g. "Insufficient permissions", "requires MSSP").
                    # Truncating it was hiding the actual cause.
                    last_err = getattr(exc, "detail", "") or str(exc)
                    status = getattr(exc, "status_code", "")
                    stamp = f"HTTP {status}: " if status else ""
                    self._operation_log.append(
                        f"    ↳ attempt with "
                        f"licenses={create_data.get('licenses')} failed: "
                        f"{stamp}{last_err}")
                    cli_log(f"create account '{name}' attempt failed: "
                            f"{stamp}{last_err}", "error")
                    last_err = f"{stamp}{last_err}"
            self._operation_log.append(
                f"  ✗ Account '{name}' create failed: {last_err}")
            cli_log(f"Account '{name}' create error: {last_err}", "error")
            # Explain WHY. POST /accounts needs Global perms AND an MSSP
            # deployment, and the name must be free in ANY state — an
            # expired/deleted account still holds its name but is hidden by
            # the states=active listing the resolver uses.
            notes = []
            try:
                notes = api.diagnose_account_creation(name)
            except Exception as dexc:
                notes = [f"diagnosis itself failed: {dexc}"]
            for note in notes:
                self._operation_log.append(
                    f"    ⓘ account-create diagnosis: {note}")
                cli_log(f"account-create diagnosis: {note}", "warning")
            self._acct_create_error = {
                "name": name,
                "error": str(last_err),
                "notes": notes,
            }
            return None

        if ntype == "site":
            sname = node.get("site", {}).get("name", "")
            src_site_is_default = node.get("site", {}).get("isDefault", False)
            path_parts = npath.strip("/").split("/")
            acct_name = path_parts[0] if path_parts else ""
            _p(f"finding account '{acct_name}'…")
            accts = api.get_accounts()

            # ── Account identity: prefer ticket account ID to avoid duplicate-name ambiguity ──
            dest_acct_id = getattr(self, "_acct_id", "").strip()
            if dest_acct_id:
                acct_match = [a for a in accts
                              if str(a.get("id", "")) == dest_acct_id]
                if acct_match:
                    _p(f"account matched by ID → '{acct_match[0]['name']}' "
                       f"(id={dest_acct_id})")
                    if acct_match[0].get("name") != acct_name:
                        self._operation_log.append(
                            f"  ℹ Account name in backup ('{acct_name}') differs from "
                            f"destination ('{acct_match[0]['name']}') — matched by ID {dest_acct_id}")
                else:
                    self._operation_log.append(
                        f"  ⚠ Account ID {dest_acct_id} not found — falling back to name match")
                    acct_match = [a for a in accts if a.get("name") == acct_name]
            else:
                acct_match = [a for a in accts if a.get("name") == acct_name]

            if not acct_match:
                self._operation_log.append(
                    f"  Site '{sname}': parent account '{acct_name}' not found")
                return None
            acct_id = acct_match[0]["id"]
            _p(f"looking up site '{sname}'…")
            all_sites = api.get_sites(params={"accountIds": acct_id})
            # only consider active sites
            active_sites = [s for s in all_sites
                            if s.get("state", "active").lower()
                            not in ("expired", "deleted", "disabled")]
            match = [s for s in active_sites if s.get("name") == sname]
            if match:
                mid = match[0]["id"]
                # verify site is actually writable
                try:
                    api.update_site(mid, {})
                    _p(f"found site → id={mid}")
                    return mid
                except Exception as ve:
                    sc = getattr(ve, "status_code", 0)
                    if sc == 404:
                        _p(f"site '{sname}' (id={mid}) returns 404 "
                           f"— skipping it")
                        self._operation_log.append(
                            f"  ⚠ Site '{sname}' (id={mid}) exists "
                            f"but returns 404 — treating as not found")
                        active_sites = [s for s in active_sites
                                        if s.get("id") != mid]
                    else:
                        # other error (e.g. 400) means the site exists
                        _p(f"found site → id={mid}")
                        return mid

            # ── Site not found in destination ───────────────────────────────
            import threading as _thr

            if active_sites:
                # ── Check for "default site" named conflict (Scenario A / B) ──
                # Conflict: source site is the default AND destination has a
                # placeholder named "default site".
                default_named = [s for s in active_sites
                                 if s.get("name", "").lower() == "default site"]
                if src_site_is_default and default_named:
                    placeholder = default_named[0]
                    ph_name = placeholder.get("name", "default site")
                    site_list = ", ".join(s.get("name", "?") for s in all_sites[:6])
                    # Auto mode: always overwrite the default site
                    if getattr(self, "_auto_mode", False):
                        answer = [True]
                    else:
                        answer = [None]
                        evt = _thr.Event()
                        def _ask_default_conflict(pn=ph_name, sn=sname,
                                                  an=acct_match[0].get("name", acct_name),
                                                  sl=site_list):
                            answer[0] = messagebox.askyesno(
                                "Default Site Conflict",
                                f"Source site  '{sn}'  is marked isDefault.\n"
                                f"Destination account  '{an}'  has a placeholder "
                                f"site named  '{pn}'.\n\n"
                                f"Destination sites: {sl}\n\n"
                                f"YES — Overwrite '{pn}' with source settings "
                                f"and rename it to '{sn}'.\n\n"
                                f"NO — Restore '{sn}' as a brand-new separate "
                                f"site ('{pn}' is left unchanged).")
                            evt.set()
                        _p(f"⏸ default-site conflict with '{ph_name}' — waiting for user…")
                        self.after(0, _ask_default_conflict)
                        evt.wait()
                    if answer[0]:
                        # Scenario A: overwrite placeholder
                        _p(f"Scenario A — overwriting '{ph_name}' → "
                           f"id={placeholder['id']}")
                        self._operation_log.append(
                            f"  ↻ Scenario A: overwriting '{ph_name}' "
                            f"with source default site '{sname}'")
                        return placeholder["id"]
                    else:
                        # Scenario B: create brand-new site; suppress default promotion
                        _p(f"Scenario B — creating '{sname}' as new site…")
                        self._operation_log.append(
                            f"  ➕ Scenario B: creating '{sname}' as new "
                            f"non-default site ('{ph_name}' left unchanged)")
                        # fall through to creation below — do NOT return None

                else:
                    # Generic: offer to map to the existing default / only site
                    existing_default = [s for s in active_sites if s.get("isDefault")]
                    candidate = (existing_default[0] if existing_default
                                 else active_sites[0] if len(active_sites) == 1
                                 else None)
                    if candidate:
                        ed_name = candidate.get("name", "?")
                        # Auto mode: always create new site
                        if getattr(self, "_auto_mode", False):
                            answer = [False]
                            _p(f"auto: creating '{sname}' as new site…")
                            self._operation_log.append(
                                f"  ➕ Auto: creating '{sname}' as a new site "
                                f"('{ed_name}' left unchanged)")
                        else:
                            _p(f"no match — asking what to do with '{sname}'…")
                            answer = [None]
                            evt = _thr.Event()
                            site_list = ", ".join(
                                s.get("name", "?") for s in all_sites[:6])
                            def _ask_map(en=ed_name, sn=sname,
                                         an=acct_match[0].get("name", acct_name),
                                         sl=site_list):
                                answer[0] = messagebox.askyesnocancel(
                                    "Site Not Found",
                                    f"Site '{sn}' was not found in account '{an}'.\n\n"
                                    f"Existing sites: {sl}\n\n"
                                    f"YES    — Map to '{en}' (rename it to '{sn}' and "
                                    f"restore settings onto it).\n\n"
                                    f"NO     — Create '{sn}' as a brand-new site in "
                                    f"this account.\n\n"
                                    f"Cancel — Skip '{sn}' entirely.")
                                evt.set()
                            self.after(0, _ask_map)
                            evt.wait()
                        if answer[0] is True:
                            # YES: map onto the existing site AND rename it to
                            # the source site name. The post-resolve default
                            # block only renames when the SOURCE site is the
                            # default, so a non-default mapping must be renamed
                            # here — otherwise the destination keeps its old
                            # name (e.g. stays 'Default site') even though the
                            # dialog promised to rename it.
                            cand_id = candidate["id"]
                            cand_name = candidate.get("name", "")
                            _p(f"mapping to '{ed_name}' → id={cand_id}")
                            if sname and sname != cand_name:
                                try:
                                    api.update_site(cand_id, {"name": sname})
                                    api.invalidate_scope_cache("sites")
                                    self._operation_log.append(
                                        f"  ↻ Mapped + renamed '{cand_name}' "
                                        f"→ '{sname}' (id={cand_id})")
                                except Exception as exc:
                                    detail = getattr(exc, "detail", str(exc))
                                    self._operation_log.append(
                                        f"  ⚠ Mapped '{sname}' onto "
                                        f"'{cand_name}' (id={cand_id}) but "
                                        f"RENAME FAILED: {str(detail)[:120]}")
                                    cli_log(f"Site rename '{cand_name}' → "
                                            f"'{sname}' failed: {detail}",
                                            "error")
                                    self._resolve_issues.setdefault(
                                        npath, []).append({
                                            "element": "site-rename",
                                            "name": f"{cand_name} → {sname}",
                                            "error": (f"PUT /sites/{cand_id} "
                                                      f"name rename: "
                                                      f"{str(detail)[:300]}"),
                                        })
                            else:
                                self._operation_log.append(
                                    f"  ↻ Mapped '{sname}' → existing "
                                    f"'{ed_name}' (id={cand_id})")
                            return cand_id
                        elif answer[0] is False:
                            # NO: create a new site — fall through to creation below
                            _p(f"creating '{sname}' as new site…")
                            self._operation_log.append(
                                f"  ➕ Creating '{sname}' as a new site "
                                f"('{ed_name}' left unchanged)")
                            # fall through — do NOT return
                        else:
                            # Cancel: skip
                            self._operation_log.append(
                                f"  ⊘ Skipped site '{sname}' (user cancelled)")
                            return None

            _p(f"creating site '{sname}'…")
            create_data = {"name": sname}
            site_obj = node.get("site", {})
            is_scenario_b = src_site_is_default  # new site created instead of overwriting default
            site_type = _dest_site_type(site_obj.get("siteType"),
                                        acct_match[0])
            if site_type:
                create_data["siteType"] = site_type
                if site_type != site_obj.get("siteType"):
                    self._operation_log.append(
                        f"  ℹ Destination account is {site_type} — creating "
                        f"'{sname}' as a {site_type} site (source site: "
                        f"{site_obj.get('siteType') or '—'})")
            if site_obj.get("suite"):
                create_data["suite"] = site_obj["suite"]
            elif site_obj.get("sku"):
                create_data["suite"] = site_obj["sku"]

            for attempt in range(2):
                try:
                    resp = api.create_site(acct_id, create_data)
                    d = resp.get("data", {})
                    new_id = (d.get("id")
                              or (d.get("site", {}).get("id")
                                  if isinstance(d, dict) else None))
                    if new_id:
                        try:
                            api.invalidate_scope_cache("sites")
                        except Exception:
                            pass
                        self._operation_log.append(
                            f"  ✓ AUTO-CREATED site '{sname}' → id={new_id}")
                        if is_scenario_b:
                            # Mark this site so the main loop does NOT promote it to default
                            self._skip_make_default_ids.add(str(new_id))
                        return new_id
                    break
                except Exception as e:
                    detail = getattr(e, "detail", str(e))
                    # detect SKU/bundle mismatch
                    if attempt == 0 and "not available" in detail.lower() and "bundle" in detail.lower():
                        dest_sku = self._detect_dest_sku(api, acct_id)
                        if dest_sku and (getattr(self, "_auto_mode", False)
                                        or self._ask_sku_fix(detail, dest_sku)):
                            self._fix_sku_in_backup(dest_sku)
                            create_data["suite"] = dest_sku
                            continue  # retry with fixed SKU
                    self._operation_log.append(
                        f"  ✗ Site '{sname}' create failed: {detail}")
                    cli_log(f"Site '{sname}' create error: {detail}", "error")
                    break
            return None

        if ntype == "group":
            gname = node.get("group", {}).get("name", "")
            path_parts = npath.strip("/").split("/")
            acct_name = path_parts[0] if len(path_parts) > 0 else ""
            site_name = path_parts[1] if len(path_parts) > 1 else ""
            _p(f"finding account '{acct_name}'…")
            accts = api.get_accounts()
            acct_match = [a for a in accts if a.get("name") == acct_name]
            if not acct_match:
                self._operation_log.append(
                    f"  Group '{gname}': parent account '{acct_name}' not found")
                return None
            acct_id = acct_match[0]["id"]
            _p(f"finding site '{site_name}'…")
            all_sites = api.get_sites(params={"accountIds": acct_id})
            # Prefer the destination site this group's parent path already
            # resolved to during the site phase. This correctly follows a
            # site that was mapped onto (or renamed from) the destination's
            # existing "Default site", where a name lookup would fail.
            parent_site_path = "/".join(path_parts[:2])
            cached_site_id = self._resolved_site_ids.get(parent_site_path)
            site_id = None
            if cached_site_id and any(
                    str(s.get("id")) == str(cached_site_id) for s in all_sites):
                site_id = cached_site_id
                _p(f"using parent site resolved earlier → id={site_id}")
                self._operation_log.append(
                    f"  ↳ Group '{gname}': anchored to parent site "
                    f"'{site_name}' (id={site_id}, resolved during site phase)")
            if site_id is None:
                site_match = [s for s in all_sites if s.get("name") == site_name]
                if not site_match:
                    self._operation_log.append(
                        f"  Group '{gname}': parent site '{site_name}' not found")
                    return None
                site_id = site_match[0]["id"]

            # ── Inspect the source group from the backup ──
            src_grp = node.get("group", {}) or {}
            src_type = src_grp.get("type")
            src_filter_id = src_grp.get("filterId") \
                or (src_grp.get("filter") or {}).get("id")
            # Resolve the filter's NAME from (a) the group payload itself,
            # then (b) the per-restore source filter-id→name map built from
            # other nodes' saved-filter backups. This covers both new
            # backups (filterName populated) and older ones (only filterId).
            src_filter_name = (src_grp.get("filterName")
                               or (src_grp.get("filter") or {}).get("name"))
            if not src_filter_name and src_filter_id:
                src_filter_name = (getattr(self, "_src_filter_id_to_name", {})
                                   .get(str(src_filter_id)))

            is_dynamic_source = (src_type == "dynamic"
                                 or bool(src_filter_id)
                                 or bool(src_filter_name))

            # ── Look up matching destination saved filter by NAME ──
            # Cache per site so repeated group lookups don't re-hit /filters.
            dest_filter_id = None
            if is_dynamic_source and src_filter_name:
                cache = getattr(self, "_dest_filter_cache", {})
                site_cache = cache.get(site_id)
                if site_cache is None:
                    try:
                        site_cache = {
                            f.get("name"): f.get("id")
                            for f in api.get_saved_filters(
                                {"siteIds": site_id})
                            if f.get("name") and f.get("id")
                        }
                    except Exception as e:
                        site_cache = {}
                        self._operation_log.append(
                            f"  ⚠ Group '{gname}': could not list dest "
                            f"filters ({e})")
                    cache[site_id] = site_cache
                dest_filter_id = site_cache.get(src_filter_name)

            # ── Build the desired payload (no stale source IDs) ──
            allowed = {"name", "rank", "description"}
            desired = {k: v for k, v in src_grp.items()
                       if k in allowed and v is not None}
            desired["name"] = gname
            # IMPORTANT: always create with inherits=True. S1 rejects
            # `inherits=False` on group create unless a full `policy` body
            # is supplied in the same call (error code 4000010:
            # "Policy should be delivered if it is not inherited"). The
            # per-node policy-restore step that runs right after this
            # decouples + pushes the real policy when the source had a
            # custom policy, so the final state still matches the source.
            desired["inherits"] = True
            if is_dynamic_source and dest_filter_id:
                desired["type"] = "dynamic"
                desired["filterId"] = dest_filter_id
            elif src_type == "pinned":
                # Preserve the Pinned group type from the source. S1 POST
                # /groups accepts `type=pinned` directly; the group is
                # created without any pinned agents (agents don't migrate),
                # but the group itself carries the Pinned label so the
                # destination matches the source's classification.
                desired["type"] = "pinned"

            _p(f"looking up group '{gname}'…")
            all_groups = api.get_groups(params={"siteIds": site_id})
            grp_match = [g for g in all_groups if g.get("name") == gname]

            # ── Existing group: overwrite when source differs ──
            if grp_match:
                existing = grp_match[0]
                existing_id = existing["id"]
                existing_type = existing.get("type")
                existing_filter_id = existing.get("filterId") \
                    or (existing.get("filter") or {}).get("id")

                # Diagnostic — without this it's impossible to tell why a
                # particular static group isn't being flipped to dynamic.
                self._operation_log.append(
                    f"  · Group '{gname}' (id={existing_id}) compare: "
                    f"src[type={src_type!r}, filterId={src_filter_id!r}, "
                    f"filterName={src_filter_name!r}, "
                    f"dynamic={is_dynamic_source}] "
                    f"vs dest[type={existing_type!r}, "
                    f"filterId={existing_filter_id!r}] "
                    f"resolved dest_filter_id={dest_filter_id!r}")

                drift = {}
                # IMPORTANT: PUT /groups/{id} on this S1 version does NOT
                # accept a `type` field — sending it returns:
                #   "data: type: Unknown field (code 4000010)"
                # S1 infers `type=dynamic` from the *presence* of filterId,
                # and `type=static` from its absence. So we only send the
                # filterId on the conversion.
                if is_dynamic_source and dest_filter_id:
                    if existing_type != "dynamic" \
                            or existing_filter_id != dest_filter_id:
                        drift["filterId"] = dest_filter_id
                elif src_type == "pinned" and existing_type != "pinned":
                    # Source is a Pinned group but destination is static
                    # (or dynamic). Try the dedicated convert endpoint
                    # chain in S1API.move_group_to_pinned. Verify by
                    # re-reading the group after the call — some S1
                    # versions return 200 but silently no-op the change.
                    try:
                        api.move_group_to_pinned(existing_id)
                        # Verify
                        verify = api.get_groups(
                            params={"siteIds": site_id})
                        after = next((g for g in verify
                                      if g.get("id") == existing_id), {})
                        after_type = after.get("type")
                        if after_type == "pinned":
                            self._operation_log.append(
                                f"  📌 Converted group '{gname}' "
                                f"(id={existing_id}) → pinned "
                                f"(matched source type)")
                        else:
                            self._operation_log.append(
                                f"  ⚠ move-to-pinned returned 200 for "
                                f"'{gname}' but the group is still "
                                f"type={after_type!r}. S1 may not "
                                f"support converting an empty group to "
                                f"pinned on this tenant — Pinned groups "
                                f"require at least one pinned agent.")
                    except Exception as e:
                        sc = getattr(e, "status_code", 0)
                        detail = getattr(e, "detail", str(e))
                        self._operation_log.append(
                            f"  ⚠ Could not convert group '{gname}' to "
                            f"pinned (HTTP {sc}): {detail}. "
                            f"The destination group keeps "
                            f"type={existing_type!r}.")
                elif is_dynamic_source and not dest_filter_id:
                    # Source is dynamic but the matching filter doesn't
                    # exist on the destination yet. DO NOT downgrade the
                    # destination group to static — that would discard work
                    # the operator may have already done. Tell them what
                    # to do and skip the update.
                    self._operation_log.append(
                        f"  ⚠ Group '{gname}' is dynamic on source but "
                        f"saved filter '{src_filter_name or src_filter_id}' "
                        f"is missing on destination site — leaving the "
                        f"existing group untouched. Restore "
                        f"`saved_filters` first, then re-run.")
                # Description can be safely synced regardless of
                # dynamic/static — but skip empty-string vs None drift,
                # which is cosmetic noise from S1 returning None for
                # unset fields while the source carries "".
                # `rank` is deliberately NOT synced here: S1 renumbers a
                # site's other groups on every rank write, so applying
                # ranks group-by-group in backup order scrambles the final
                # order. _rerank_groups() does it once per site, in
                # ascending order, after every group exists.
                for k in ("description",):
                    if k not in desired:
                        continue
                    src_val = desired[k]
                    dest_val = existing.get(k)
                    if src_val == dest_val:
                        continue
                    if (src_val in ("", None)) and (dest_val in ("", None)):
                        continue
                    drift[k] = src_val

                if drift:
                    # Send a coherent payload (name + the drifted fields).
                    # Some S1 versions reject partial PUTs to /groups/{id}
                    # when changing `type` without `name` also present.
                    payload = {"name": gname, **drift}
                    _p(f"overwriting group '{gname}' → {list(drift.keys())}")
                    try:
                        api.update_group(existing_id, payload)
                        # Verify the change actually took — S1 occasionally
                        # returns 200 but silently no-ops type conversion
                        # when the group has agents already assigned.
                        try:
                            verify = api.get_groups(
                                params={"siteIds": site_id})
                            after = next((g for g in verify
                                          if g.get("id") == existing_id), {})
                            self._operation_log.append(
                                f"  ↻ Overwrote existing group '{gname}' "
                                f"(id={existing_id}) → "
                                f"{', '.join(f'{k}={v}' for k, v in drift.items())} "
                                f"| post-state: type={after.get('type')!r}, "
                                f"filterId={(after.get('filterId') or (after.get('filter') or {}).get('id'))!r}")
                        except Exception:
                            self._operation_log.append(
                                f"  ↻ Overwrote existing group '{gname}' "
                                f"(id={existing_id}): "
                                f"{', '.join(f'{k}={v}' for k, v in drift.items())}")
                    except Exception as e:
                        detail = getattr(e, "detail", str(e))
                        self._operation_log.append(
                            f"  ✗ Failed to overwrite group '{gname}': "
                            f"{detail}")
                        cli_log(f"Group '{gname}' update error: {detail}",
                                "error")
                else:
                    _p(f"found group → id={existing_id} "
                       f"(already matches source)")
                return existing_id

            # ── No existing group: create ──
            if is_dynamic_source and not dest_filter_id:
                self._operation_log.append(
                    f"  ⚠ Group '{gname}': source is dynamic but saved "
                    f"filter '{src_filter_name or src_filter_id}' is missing "
                    f"on destination — creating as STATIC. Restore "
                    f"`saved_filters` first, then re-run to upgrade it.")
            _p(f"creating group '{gname}'…")
            try:
                resp = api.create_group(site_id, desired)
                d = resp.get("data", {})
                new_id = d.get("id")
                if new_id:
                    try:
                        api.invalidate_scope_cache("groups")
                    except Exception:
                        pass
                    kind = ("dynamic"
                            if (is_dynamic_source and dest_filter_id)
                            else "static")
                    self._operation_log.append(
                        f"  ✓ AUTO-CREATED {kind} group '{gname}' → id={new_id}")
                    return new_id
                self._operation_log.append(
                    f"  Group '{gname}' create returned no ID: {resp}")
            except Exception as e:
                detail = getattr(e, "detail", str(e))
                self._operation_log.append(
                    f"  ✗ Group '{gname}' create failed: {detail}")
                cli_log(f"Group '{gname}' create error: {detail}", "error")
            return None

        return None

    def _detect_dest_sku(self, api, acct_id):
        """Detect the destination account's available SKU/bundle."""
        try:
            accts = api.get_accounts()
            acct = next((a for a in accts if a.get("id") == acct_id), None)
            if not acct:
                return None
            # check licenses.bundles
            bundles = acct.get("licenses", {}).get("bundles", [])
            if bundles:
                return bundles[0].get("name", "").capitalize() or None
            # check legacy skus
            skus = acct.get("skus", [])
            if skus:
                return skus[0].get("type", "").capitalize() or None
        except Exception:
            pass
        return None

    def _ask_sku_fix(self, error_msg, dest_sku):
        """Ask user if they want to fix the SKU mismatch. Runs on main thread."""
        import threading
        result = [False]
        event = threading.Event()

        def _ask():
            r = messagebox.askyesno(
                "⚠️ License Bundle Mismatch",
                f"Site creation failed:\n{error_msg}\n\n"
                f"The destination account uses '{dest_sku}' bundle.\n\n"
                f"Do you want to automatically change all license/SKU "
                f"references in the backup data to '{dest_sku}' and retry?\n\n"
                f"This will update suite, sku, and bundle names in all "
                f"nodes of the loaded backup.")
            result[0] = r
            event.set()

        self.after(0, _ask)
        event.wait(timeout=60)
        return result[0]

    def _fix_sku_in_backup(self, dest_sku):
        """Replace all SKU/suite/bundle references in the loaded backup data."""
        if not self.backup_data:
            return
        count = 0
        sku_lower = dest_sku.lower()
        for node in self.backup_data:
            # fix site object
            site = node.get("site", {})
            if site:
                if site.get("sku") and site["sku"].lower() != sku_lower:
                    site["sku"] = dest_sku
                    count += 1
                if site.get("suite") and site["suite"].lower() != sku_lower:
                    site["suite"] = dest_sku
                    count += 1
                # fix nested licenses.bundles
                for b in site.get("licenses", {}).get("bundles", []):
                    if b.get("name") and b["name"].lower() != sku_lower:
                        b["name"] = sku_lower
                        count += 1
                # fix legacy skus
                for s in site.get("skus", []):
                    if s.get("type") and s["type"].lower() != sku_lower:
                        s["type"] = dest_sku
                        count += 1
            # fix account object
            acct = node.get("account", {})
            if acct:
                for b in acct.get("licenses", {}).get("bundles", []):
                    if b.get("name") and b["name"].lower() != sku_lower:
                        b["name"] = sku_lower
                        count += 1
                for s in acct.get("skus", []):
                    if s.get("type") and s["type"].lower() != sku_lower:
                        s["type"] = dest_sku
                        count += 1
        self._operation_log.append(
            f"  ✓ Fixed {count} SKU references → '{dest_sku}'")
        cli_log(f"Fixed {count} SKU/license references → '{dest_sku}'",
                "success")

    def _export(self):
        if not self._report_nodes and not self._operation_log:
            cli_log("No restore data to export.", "warning")
            return
        self._generate_restore_report()

    def _build_gap_report(self):
        """Per-element reconciliation of the last restore run."""
        from export_utils import build_gap_report
        return build_gap_report(getattr(self, "_item_ledger", []),
                                getattr(self, "_report_meta", {}))

    def _gap_default_name(self):
        cust = (getattr(self, "_report_meta", {}).get("customer")
                or getattr(self, "_report_meta", {}).get("dest_console") or "")
        safe = _re.sub(r"[^A-Za-z0-9._-]+", "-", str(cust)).strip("-")
        ts = datetime.now().strftime("%Y%m%d-%H%M")
        return f"s1-migration-gaps-{safe or 'restore'}-{ts}"

    def _no_ledger(self):
        """True (and warns) when there is nothing to reconcile yet."""
        if getattr(self, "_item_ledger", []):
            return False
        messagebox.showinfo(
            "No Restore Data",
            "Run a restore first — the gap report is built from the "
            "items the last restore actually touched.")
        return True

    def _export_gap_report(self):
        """Save the item-by-item 'what did NOT migrate' document.

        One tab per element (Excel worksheet / HTML tab): every item the
        restore handled, split into what landed on the destination and what
        did not — by name, with the reason. Counts alone could never answer
        "which 2 of my 45 exclusions are missing?"."""
        from export_utils import export_gap_report
        if self._no_ledger():
            return
        export_gap_report(self._build_gap_report(),
                          default_name=self._gap_default_name())

    def _export_gap_csv(self):
        """Same data as the Gap Report, as one flat CSV.

        A CSV has no tabs, so the element becomes a column and every item
        keeps a yes/NO 'Restored' flag — filter that column to get the
        missing items on their own."""
        from export_utils import export_gap_csv
        if self._no_ledger():
            return
        export_gap_csv(self._build_gap_report(),
                       default_name=self._gap_default_name())

    def _full_report_inputs(self, include_validation=False):
        current = {"meta": dict(getattr(self, "_report_meta", {}) or {}),
                   "nodes": list(getattr(self, "_report_nodes", []) or []),
                   "ledger": list(getattr(self, "_item_ledger", []) or []),
                   "log": list(getattr(self, "_operation_log", []) or [])}
        validation = None
        pages_map = getattr(self.app, "pages", None) or {}
        vp = pages_map.get("Migration Validation")
        if (include_validation and vp is not None
                and getattr(vp, "_results", None)):
            validation = {"results": list(vp._results),
                          "meta": dict(getattr(vp, "_meta", {}) or {})}
        try:
            progress = self.ptable.export_rows()
        except Exception:
            progress = []
        backup_path = (getattr(self, "_loaded_backup_path", "")
                       or self.file_entry.get().strip())
        return {
            "runs": list(getattr(self, "_run_history", []) or []) + [current],
            "backup": self.backup_data or [],
            "backup_file": _backup_file_info(backup_path),
            "integrity": getattr(self, "_backup_integrity", None),
            "secret_count": getattr(self, "_nsec", 0) or 0,
            "renames": list(getattr(self, "_renames", []) or []),
            "progress": progress,
            "preflight": getattr(self, "_last_preflight", None),
            "preview": getattr(self, "_last_preview", None),
            "validation": validation,
            "environment": {"app_version": APP_VERSION,
                            "platform": platform.platform(),
                            "python": platform.python_version()},
        }

    def _export_full_report(self):
        from export_utils import _open_path
        from migration_report import (build_migration_report,
                                      render_migration_report_html)
        inputs = self._full_report_inputs()
        if not any(r["nodes"] or r["ledger"] or r["log"]
                   for r in inputs["runs"]):
            messagebox.showinfo(
                "No Restore Data",
                "Run a restore first — the full report is built from the "
                "backup and the restore that used it.")
            return
        vp = (getattr(self.app, "pages", None) or {}).get(
            "Migration Validation")
        if (vp is not None and getattr(vp, "_results", None)
                and messagebox.askyesno(
                    "Include the validation results?",
                    "This session has Migration Validation results. Adding "
                    "them puts a Validation tab in this report that names "
                    "the differing items of every scope the validation "
                    "compared — including the whole parent account if "
                    "Accounts was compared, not only the restored "
                    "site(s).\n\nLeave them out of anything going to a "
                    "customer unless you have checked them for other "
                    "customers' data.\n\nInclude the validation results?",
                    icon="warning", default="no")):
            inputs = self._full_report_inputs(include_validation=True)
        try:
            report = build_migration_report(
                explain=explain_error, summarize=_summarize_node_payload,
                cat_label=_cat_label, **inputs)
            html = render_migration_report_html(report)
        except Exception as exc:
            cli_log(f"Full migration report failed: {exc}", "error")
            messagebox.showerror("Report Error", str(exc))
            return
        path = filedialog.asksaveasfilename(
            title="Save Full Migration Report",
            initialfile=self._gap_default_name().replace("-gaps-", "-report-",
                                                         1),
            defaultextension=".html",
            filetypes=[("HTML Report (tabbed)", "*.html")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(html)
        except OSError as exc:
            cli_log(f"Full migration report export error: {exc}", "error")
            messagebox.showerror("Export Error", str(exc))
            return
        cli_log(f"Full migration report saved → {os.path.basename(path)} "
                f"({report['verdict']['label']})", "success")
        cli_log(f"File saved to: {path}", "info")
        if messagebox.askyesno("Open report?",
                               f"Saved to:\n{path}\n\nOpen it now?"):
            _open_path(path)

    def _show_errors_dialog(self):
        """Open a window that groups every restore failure by error type,
        shows a plain-English explanation, and lets the user copy the
        bundle to clipboard to send to support."""
        import tkinter as tk

        # ── 1. Collect & group failures ──
        groups: dict = {}  # what -> {"items": [...], "first_expl": dict}
        for node in getattr(self, "_report_nodes", []):
            for fi in node.get("failed_items", []):
                detail = fi.get("error", "") or ""
                label = fi.get("element", "?")
                # Try to recover an HTTP code from the message tail
                sc = 0
                m = _re.search(r"→\s*(\d{3})", detail)
                if m:
                    sc = int(m.group(1))
                expl = explain_error(label, detail, sc)
                key = expl["what"]
                grp = groups.setdefault(key, {
                    "items": [], "expl": expl,
                })
                grp["items"].append({
                    "path": node.get("path", "?"),
                    "name": fi.get("name", "?"),
                    "raw":  detail,
                })

        if not groups:
            messagebox.showinfo(
                "No failures",
                "The last restore completed without any element failures. 🎉")
            return

        # ── 2. Build the support-bundle text (always available to copy) ──
        meta = getattr(self, "_report_meta", {})
        bundle_lines = [
            "S1 Command Center — Restore error bundle",
            f"Source console:      {meta.get('source_url', '?')}",
            f"Destination console: {meta.get('dest_url', '?')}",
            f"Started:             {meta.get('start_time', '?')}",
            f"Finished:            {meta.get('end_time', '?')}",
            f"Tool version:        v1.5.0",
            "",
            f"{sum(len(g['items']) for g in groups.values())} item(s) "
            f"failed across {len(groups)} error type(s):",
            "",
        ]
        for what, grp in groups.items():
            expl = grp["expl"]
            bundle_lines.append(f"── {what} ({len(grp['items'])} item"
                                f"{'s' if len(grp['items']) != 1 else ''}) "
                                f"[{expl['severity']}]")
            bundle_lines.append(f"   Why: {expl['why']}")
            bundle_lines.append(f"   Fix: {expl['fix']}")
            for it in grp["items"][:10]:
                bundle_lines.append(
                    f"   - {it['path']} / {it['name']}  →  {it['raw']}")
            if len(grp["items"]) > 10:
                bundle_lines.append(
                    f"   …and {len(grp['items']) - 10} more")
            bundle_lines.append("")
        bundle_text = "\n".join(bundle_lines)

        # ── 3. Build the modal window ──
        win = ctk.CTkToplevel(self)
        win.title("Restore Errors — Explained")
        win.geometry("980x680")
        win.transient(self.winfo_toplevel())
        try:
            win.grab_set()
        except Exception:
            pass

        # header strip
        hdr = ctk.CTkFrame(win, fg_color=CARD_ELEVATED, corner_radius=0)
        hdr.pack(fill="x")
        ctk.CTkLabel(hdr, text="🛟  Restore Errors — Explained",
                     font=(UI_FONT, 18, "bold"),
                     text_color=WARN).pack(side="left", padx=20, pady=14)
        total_items = sum(len(g["items"]) for g in groups.values())
        ctk.CTkLabel(hdr,
                     text=f"{len(groups)} error type(s) · "
                          f"{total_items} item(s) affected",
                     font=(UI_FONT, 12), text_color=TEXT_MUTED
                     ).pack(side="left", padx=8)

        def _copy(text: str, btn=None):
            try:
                self.clipboard_clear()
                self.clipboard_append(text)
                self.update()
                if btn is not None:
                    btn.configure(text="Copied ✓")
                    btn.after(1500,
                              lambda: btn.configure(text="📋 Copy"))
            except Exception as e:
                cli_log(f"Clipboard error: {e}", "error")

        # top action row — copy full bundle
        topbar = ctk.CTkFrame(win, fg_color="transparent")
        topbar.pack(fill="x", padx=16, pady=(10, 0))
        ctk.CTkLabel(topbar,
                     text="Can't fix something yourself? Click below to "
                          "copy a full bundle and send it to SentinelOne "
                          "Support (or the developer).",
                     font=(UI_FONT, 12), text_color=TEXT_MUTED,
                     wraplength=700, justify="left").pack(side="left")
        copy_all_btn = ctk.CTkButton(
            topbar, text="📋 Copy ALL errors", height=34,
            fg_color=WARN, hover_color=WARN_HOVER,
            font=(UI_FONT, 12, "bold"))
        copy_all_btn.configure(
            command=lambda: _copy(bundle_text, copy_all_btn))
        copy_all_btn.pack(side="right", padx=(8, 0))

        # scrollable list of error groups
        body = ctk.CTkScrollableFrame(win, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=12, pady=12)

        sev_colors = {
            "info":    ("#3498db", "ℹ️"),
            "warning": ("#e67e22", "⚠️"),
            "error":   ("#e94560", "✗"),
        }

        for what, grp in groups.items():
            expl = grp["expl"]
            sev_color, sev_icon = sev_colors.get(expl["severity"],
                                                  ("#888", "•"))
            card = ctk.CTkFrame(body, fg_color=CARD_ELEVATED, corner_radius=10)
            card.pack(fill="x", pady=6, padx=2)

            # title row
            trow = ctk.CTkFrame(card, fg_color="transparent")
            trow.pack(fill="x", padx=14, pady=(12, 4))
            ctk.CTkLabel(trow,
                         text=f"{sev_icon}  {what}",
                         font=(UI_FONT, 14, "bold"),
                         text_color=sev_color).pack(side="left")
            ctk.CTkLabel(trow,
                         text=f"{len(grp['items'])} item"
                              f"{'s' if len(grp['items']) != 1 else ''}",
                         font=(UI_FONT, 11),
                         text_color=TEXT_MUTED).pack(side="left", padx=(10, 0))

            grp_text = (
                f"[{what}]\n"
                f"Why: {expl['why']}\n"
                f"Fix: {expl['fix']}\n\n"
                + "\n".join(
                    f"- {it['path']} / {it['name']}  →  {it['raw']}"
                    for it in grp["items"]))
            copy_grp_btn = ctk.CTkButton(
                trow, text="📋 Copy", width=80, height=26,
                fg_color=NEUTRAL, hover_color=NEUTRAL_HOVER,
                font=(UI_FONT, 11))
            copy_grp_btn.configure(
                command=lambda t=grp_text, b=copy_grp_btn: _copy(t, b))
            copy_grp_btn.pack(side="right")

            # explanation body
            for label, text in (
                    ("Why this happens",  expl["why"]),
                    ("What to do",        expl["fix"])):
                ctk.CTkLabel(card, text=label,
                             font=(UI_FONT, 11, "bold"),
                             text_color=TEXT_MUTED
                             ).pack(anchor="w", padx=14, pady=(8, 0))
                ctk.CTkLabel(card, text=text,
                             font=(UI_FONT, 12),
                             text_color=TEXT,
                             wraplength=880, justify="left"
                             ).pack(anchor="w", padx=14, pady=(0, 2))

            # collapsible item list
            sample_count = min(5, len(grp["items"]))
            ctk.CTkLabel(card,
                         text=f"Affected items (showing {sample_count}"
                              f" of {len(grp['items'])}):",
                         font=(UI_FONT, 11, "bold"),
                         text_color=TEXT_MUTED
                         ).pack(anchor="w", padx=14, pady=(10, 0))
            for it in grp["items"][:sample_count]:
                ctk.CTkLabel(card,
                             text=f"• {it['path']}  →  {it['name']}",
                             font=(MONO_FONT, 11),
                             text_color=TEXT_MUTED,
                             wraplength=880, justify="left"
                             ).pack(anchor="w", padx=22, pady=0)
            if len(grp["items"]) > sample_count:
                ctk.CTkLabel(card,
                             text=f"… +{len(grp['items']) - sample_count}"
                                  f" more (use 'Copy' for the full list)",
                             font=(UI_FONT, 11, "italic"),
                             text_color=TEXT_FAINT
                             ).pack(anchor="w", padx=22, pady=(0, 8))
            else:
                ctk.CTkFrame(card, height=8,
                             fg_color="transparent").pack()

        # bottom close button
        btmbar = ctk.CTkFrame(win, fg_color="transparent")
        btmbar.pack(fill="x", padx=16, pady=(0, 12))
        ctk.CTkButton(btmbar, text="Close", height=34, width=100,
                      fg_color=NEUTRAL, hover_color=NEUTRAL_HOVER,
                      command=win.destroy).pack(side="right")

    def _generate_restore_report(self):
        """Generate a comprehensive HTML restore report."""
        meta = getattr(self, "_report_meta", {})
        nodes = getattr(self, "_report_nodes", [])
        log = self._operation_log

        # ── Compute stats ──
        total = meta.get("total_nodes", len(nodes))
        done_n = sum(1 for n in nodes if n["status"] == "done")
        err_n = sum(1 for n in nodes if n["status"] == "error")
        skip_n = total - done_n - err_n

        # count individual element results across all nodes
        elem_new = elem_exist = elem_err = 0
        for n in nodes:
            for k, v in n.get("elements", {}).items():
                sv = str(v)
                if "new" in sv:
                    try: elem_new += int(sv.split("new")[0].strip().split()[-1])
                    except Exception: pass
                if "exist" in sv:
                    try: elem_exist += int(sv.split("exist")[0].strip().split()[-1])
                    except Exception: pass
                if "err" in sv:
                    try: elem_err += int(sv.split("err")[0].strip().split()[-1])
                    except Exception: pass
                if v == "ok": elem_new += 1
                if v == "exists": elem_exist += 1
                if isinstance(v, str) and v.startswith("ERR"): elem_err += 1

        elapsed = meta.get("elapsed", "?")
        src = meta.get("source_url", "?")
        dst = meta.get("dest_url", "?")
        start = meta.get("start_time", "")[:19].replace("T", " ")
        end = meta.get("end_time", "")[:19].replace("T", " ")

        # ── Build HTML ──
        from export_utils import _CSS, _badge, _REPORT_JS, _open_path

        # stat cards
        stats_html = f"""<div class="stats">
          <div class="stat-card"><div class="label">Nodes Restored</div>
            <div class="value">{done_n}</div></div>
          <div class="stat-card"><div class="label">Skipped</div>
            <div class="value warn">{skip_n}</div></div>
          <div class="stat-card"><div class="label">Errors</div>
            <div class="value accent">{err_n}</div></div>
          <div class="stat-card"><div class="label">Elements Created</div>
            <div class="value">{elem_new}</div></div>
          <div class="stat-card"><div class="label">Already Existed</div>
            <div class="value warn">{elem_exist}</div></div>
          <div class="stat-card"><div class="label">Element Errors</div>
            <div class="value accent">{elem_err}</div></div>
          <div class="stat-card"><div class="label">Duration</div>
            <div class="value" style="color:#74b9ff">{elapsed}</div></div>
        </div>"""

        # connection info
        info_html = f"""<div style="background:#1a1a2e; border:1px solid #2d2d44;
          border-radius:12px; padding:20px 28px; margin-bottom:24px;">
          <table style="border:none; background:transparent;">
            <tr><td style="color:#888; padding:4px 16px 4px 0; border:none;">Source Console</td>
                <td style="color:#e0e0e0; border:none;">{src}</td></tr>
            <tr><td style="color:#888; padding:4px 16px 4px 0; border:none;">Destination Console</td>
                <td style="color:#e0e0e0; border:none;">{dst}</td></tr>
            <tr><td style="color:#888; padding:4px 16px 4px 0; border:none;">Started</td>
                <td style="color:#e0e0e0; border:none;">{start} UTC</td></tr>
            <tr><td style="color:#888; padding:4px 16px 4px 0; border:none;">Finished</td>
                <td style="color:#e0e0e0; border:none;">{end} UTC</td></tr>
            <tr><td style="color:#888; padding:4px 16px 4px 0; border:none;">Elements Selected</td>
                <td style="color:#e0e0e0; border:none;">{len(meta.get('elements', []))}</td></tr>
            <tr><td style="color:#888; padding:4px 16px 4px 0; border:none;">Status</td>
                <td style="border:none;">{_badge('cancelled' if meta.get('cancelled') else 'finished')}</td></tr>
          </table>
        </div>"""

        # per-node detail table
        node_rows = ""
        for n in nodes:
            status = n["status"]
            scls = {"done": "badge-green", "error": "badge-red"}.get(
                status, "badge-yellow")
            path = n["path"]
            ntype = n["type"].upper()

            # build element detail cells
            elem_details = []
            for ek, ev in n.get("elements", {}).items():
                sv = str(ev)
                if sv == "ok":
                    elem_details.append(
                        f'<span class="badge badge-green">{ek} ✓</span>')
                elif sv == "exists":
                    elem_details.append(
                        f'<span class="badge badge-yellow">{ek} ≡</span>')
                elif sv.startswith("ERR"):
                    elem_details.append(
                        f'<span class="badge badge-red">{ek} ✗</span>')
                elif "new" in sv or "exist" in sv:
                    elem_details.append(
                        f'<span style="color:#aaa; font-size:12px;">'
                        f'{ek}({sv})</span>')
                else:
                    elem_details.append(
                        f'<span style="color:#888; font-size:12px;">'
                        f'{ek}:{sv}</span>')

            elem_html = " &nbsp;".join(elem_details) if elem_details else \
                '<span style="color:#555">—</span>'

            node_rows += f"""<tr>
              <td style="white-space:nowrap">{ntype}</td>
              <td>{path}</td>
              <td><span class="badge {scls}">{status}</span></td>
              <td style="max-width:500px; white-space:normal">{elem_html}</td>
            </tr>"""

        node_table = f"""<h2 style="color:#fff; margin:28px 0 12px; font-size:18px;">
          Per-Node Details</h2>
        <table class="data-table"><thead><tr>
          <th>Type</th><th>Path</th><th>Status</th><th>Elements</th>
        </tr></thead><tbody>{node_rows}</tbody></table>"""

        # errors section
        errors = [l for l in log if "✗" in l]
        errors_html = ""
        if errors:
            err_rows = "".join(
                f'<tr><td style="color:#e94560; font-family:Consolas,monospace;'
                f'font-size:12px; white-space:normal; border:none; '
                f'padding:6px 12px; border-bottom:1px solid #222238;">'
                f'{e.strip()}</td></tr>'
                for e in errors)
            errors_html = f"""<h2 style="color:#e94560; margin:28px 0 12px;
              font-size:18px;">Errors &amp; Warnings ({len(errors)})</h2>
            <table style="border:1px solid #3b0d1e;">
              <tbody>{err_rows}</tbody></table>"""

        # failed items detail table
        all_failed = []
        for n in nodes:
            for fi in n.get("failed_items", []):
                all_failed.append({
                    "path": n["path"],
                    "element": fi["element"],
                    "name": fi["name"],
                    "error": fi["error"],
                })
        failed_html = ""
        if all_failed:
            # Group failures by explanation 'what' so the operator sees a
            # short, deduplicated triage list instead of one row per item.
            grouped: dict = {}
            for fi in all_failed:
                detail = fi["error"] or ""
                sc = 0
                m = _re.search(r"→\s*(\d{3})", detail)
                if m:
                    sc = int(m.group(1))
                expl = explain_error(fi["element"], detail, sc)
                grouped.setdefault(expl["what"], {
                    "expl": expl, "items": [],
                })["items"].append(fi)

            sev_color = {
                "info": "#3498db", "warning": "#e67e22", "error": "#e94560",
            }
            triage_rows = ""
            for what, grp in grouped.items():
                e = grp["expl"]
                color = sev_color.get(e["severity"], "#888")
                why_html = e["why"].replace("\n", "<br>")
                fix_html = e["fix"].replace("\n", "<br>")
                triage_rows += (
                    f'<tr>'
                    f'<td style="vertical-align:top; color:{color}; '
                    f'font-weight:bold; white-space:nowrap;">{what}</td>'
                    f'<td style="vertical-align:top; color:#888; '
                    f'text-align:center;">{len(grp["items"])}</td>'
                    f'<td style="vertical-align:top; color:#ddd; '
                    f'font-size:13px;">{why_html}</td>'
                    f'<td style="vertical-align:top; color:#ddd; '
                    f'font-size:13px;">{fix_html}</td>'
                    f'</tr>'
                )

            fi_rows = ""
            for fi in all_failed:
                fi_rows += (
                    f'<tr>'
                    f'<td style="color:#aaa">{fi["path"]}</td>'
                    f'<td><span class="badge badge-red">{fi["element"]}</span></td>'
                    f'<td style="color:#fff; font-family:Consolas,monospace; '
                    f'font-size:12px; white-space:normal;">{fi["name"]}</td>'
                    f'<td style="color:#e94560; font-family:Consolas,monospace; '
                    f'font-size:11px; white-space:normal;">{fi["error"]}</td>'
                    f'</tr>')
            failed_html = f"""<h2 style="color:#fdcb6e; margin:28px 0 12px;
              font-size:18px;">🛟 Error Triage — What each error means &amp;
              how to fix it</h2>
            <p style="color:#888; font-size:13px; margin-bottom:12px;">
              Failures are grouped by error type. Open the GUI's
              <b>🛟 Explain Errors</b> button for an interactive copy-to-clipboard
              version of this table.</p>
            <table><thead><tr>
              <th style="width:200px;">Error type</th><th>#</th>
              <th>Why it happens</th><th>What to do</th>
            </tr></thead><tbody>{triage_rows}</tbody></table>

            <h2 style="color:#fdcb6e; margin:28px 0 12px;
              font-size:18px;">⚠ Items Not Restored — Manual Action Required
              ({len(all_failed)} items)</h2>
            <p style="color:#888; font-size:13px; margin-bottom:12px;">
              Raw per-item failures. Cross-reference each row with the
              triage table above for the recommended action.</p>
            <table class="data-table"><thead><tr>
              <th>Node Path</th><th>Element</th>
              <th>Item Name / Value</th><th>Error</th>
            </tr></thead><tbody>{fi_rows}</tbody></table>"""

        # full log
        log_lines = "".join(
            f'<div style="font-family:Consolas,monospace; font-size:11px; '
            f'color:#888; padding:1px 0;">{l}</div>'
            for l in log)
        log_html = f"""<details open style="margin-top:28px;">
          <summary style="color:#888; cursor:pointer; font-size:14px;
            margin-bottom:8px;">Full Operation Log ({len(log)} lines)</summary>
          <div style="background:#111; border-radius:8px; padding:16px;
            max-height:600px; overflow-y:auto;">{log_lines}</div>
        </details>"""

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Restore Report — S1 Command Center</title>
<style>{_CSS}</style></head><body>
<div class="header">
  <h1>🔄 Restore Report</h1>
  <div class="subtitle">S1 Command Center — Configuration Migration Report</div>
  <div class="meta">Generated {now} &bull; {total} nodes in backup
    &bull; {done_n} restored &bull; {elapsed}</div>
</div>
{stats_html}
{info_html}
{node_table}
{errors_html}
{failed_html}
{log_html}
<div class="footer">S1 Command Center &bull; Made by Ran Jacobi &bull; Generated {now}</div>
{_REPORT_JS}
</body></html>"""

        # save
        ts = datetime.now().strftime("%Y%m%d-%H%M")
        path = filedialog.asksaveasfilename(
            title="Export Restore Report",
            initialfile=f"s1-restore-report-{ts}",
            defaultextension=".json",
            filetypes=[
                ("JSON Data", "*.json"),
                ("HTML Report", "*.html"),
            ])
        if not path:
            return
        ext = os.path.splitext(path)[1].lower()
        if ext == ".html":
            with open(path, "w", encoding="utf-8") as f:
                f.write(html)
        else:
            # `items` is the per-ITEM ledger that backs the Gap Report — the
            # only place the exact names of everything that did NOT migrate
            # are recorded. Ship it with the JSON so a support ticket can be
            # triaged without asking for a second file.
            report = {"meta": meta, "nodes": nodes, "log": log,
                      "items": getattr(self, "_item_ledger", [])}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(report, f, indent=2, default=str)
        cli_log(f"Restore report exported → {os.path.basename(path)}",
                "success")
        if messagebox.askyesno("Open report?",
                               f"Saved to:\n{path}\n\nOpen it now?"):
            _open_path(path)


# ═══════════════════════════════════════════════════════════════════════
#  Migration Validation Page
# ═══════════════════════════════════════════════════════════════════════

class ValidationPage(ctk.CTkFrame):
    """Post-migration validation: compares every setting on the SOURCE
    console against the DESTINATION (live ↔ live) and explains, in plain
    English, anything that still differs. Exportable as an HTML report."""

    def __init__(self, master, app, **kw):
        super().__init__(master, fg_color="transparent", **kw)
        self.app = app
        self._cancelled = False
        self._results: list = []
        self._meta: dict = {}
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(6, weight=1)

        ctk.CTkLabel(self, text="Migration Validation",
                     font=(UI_FONT, 22, "bold")).grid(
            row=0, column=0, sticky="w", padx=20, pady=(20, 2))
        ctk.CTkLabel(
            self,
            text="Compare every setting on the SOURCE against the "
                 "DESTINATION to confirm nothing was missed after a "
                 "migration. Any difference is explained in plain English.",
            font=(UI_FONT, 13), text_color=TEXT_MUTED).grid(
            row=1, column=0, sticky="w", padx=20, pady=(0, 12))

        # ── Controls card ──
        card = ctk.CTkFrame(self, fg_color=CARD, corner_radius=12)
        card.grid(row=2, column=0, sticky="ew", padx=20, pady=4)
        card.grid_columnconfigure(0, weight=1, uniform="cols")
        card.grid_columnconfigure(1, weight=1, uniform="cols")

        # Two clearly separated panels: SOURCE (left) and DESTINATION (right)
        def _scope_panel(col, title, tint, accent, url_attr, acct_attr,
                         site_attr, site_ph):
            box = ctk.CTkFrame(card, fg_color=tint, corner_radius=10)
            box.grid(row=0, column=col, sticky="nsew",
                     padx=(12, 6) if col == 0 else (6, 12), pady=12)
            box.grid_columnconfigure(1, weight=1)
            ctk.CTkLabel(box, text=title, font=(UI_FONT, 14, "bold"),
                         text_color=accent).grid(
                row=0, column=0, columnspan=2, sticky="w",
                padx=12, pady=(10, 6))

            ctk.CTkLabel(box, text="URL", font=(UI_FONT, 11),
                         text_color=TEXT_MUTED).grid(
                row=1, column=0, sticky="w", padx=(12, 8), pady=4)
            url_lbl = ctk.CTkLabel(box, text="—", font=(MONO_FONT, 12),
                                   text_color=TEXT, anchor="w")
            url_lbl.grid(row=1, column=1, sticky="ew", padx=(0, 12), pady=4)
            setattr(self, url_attr, url_lbl)

            ctk.CTkLabel(box, text="Account", font=(UI_FONT, 11),
                         text_color=TEXT_MUTED).grid(
                row=2, column=0, sticky="w", padx=(12, 8), pady=4)
            acct_e = ctk.CTkEntry(box, placeholder_text="(blank = all)",
                                  height=32)
            acct_e.grid(row=2, column=1, sticky="ew", padx=(0, 12), pady=4)
            setattr(self, acct_attr, acct_e)

            ctk.CTkLabel(box, text="Site", font=(UI_FONT, 11),
                         text_color=TEXT_MUTED).grid(
                row=3, column=0, sticky="w", padx=(12, 8), pady=(4, 12))
            site_e = ctk.CTkEntry(box, placeholder_text=site_ph, height=32)
            site_e.grid(row=3, column=1, sticky="ew", padx=(0, 12),
                        pady=(4, 12))
            setattr(self, site_attr, site_e)

        _scope_panel(0, "📤  SOURCE", "#16241c", GREEN,
                     "_src_url_lbl", "_src_acct", "_src_site",
                     "(blank = all)")
        _scope_panel(1, "📥  DESTINATION", "#2a141b", ACCENT,
                     "_dst_url_lbl", "_dst_acct", "_dst_site",
                     "(blank = same as source)")
        # Dest account placeholder hint (created above with generic text)
        self._dst_acct.configure(placeholder_text="(blank = same as source)")

        # Shared row: levels + group filter
        shared = ctk.CTkFrame(card, fg_color="transparent")
        shared.grid(row=1, column=0, columnspan=2, sticky="ew",
                    padx=12, pady=(0, 12))
        shared.grid_columnconfigure(3, weight=1)
        ctk.CTkLabel(shared, text="Compare levels:",
                     font=(UI_FONT, 13, "bold"), text_color=TEXT_MUTED).grid(
            row=0, column=0, padx=(0, 8), sticky="w")
        lv_inner = ctk.CTkFrame(shared, fg_color="transparent")
        lv_inner.grid(row=0, column=1, sticky="w")
        self._level_vars = {}
        for lv, default in [("accounts", True), ("sites", True),
                            ("groups", True)]:
            v = ctk.BooleanVar(value=default)
            self._level_vars[lv] = v
            ctk.CTkCheckBox(lv_inner, text=lv.capitalize(), variable=v,
                            font=(UI_FONT, 12)).pack(
                side="left", padx=(0, 12))
        ctk.CTkLabel(shared, text="Group filter:", font=(UI_FONT, 13),
                     text_color=TEXT_MUTED).grid(
            row=0, column=2, padx=(20, 8), sticky="e")
        self._group_f = ctk.CTkEntry(shared, placeholder_text="(blank = all)",
                                     height=32)
        self._group_f.grid(row=0, column=3, sticky="ew")

        # ── Buttons ──
        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.grid(row=3, column=0, sticky="ew", padx=20, pady=8)
        self._run_btn = ctk.CTkButton(
            btn_row, text="▶ Run Validation", height=38,
            fg_color=GREEN, hover_color=GREEN_HOVER,
            font=(UI_FONT, 14, "bold"), command=self._start)
        self._run_btn.pack(side="left")
        self._stop_btn = ctk.CTkButton(
            btn_row, text="■ Stop", height=38, width=80,
            fg_color=ACCENT, hover_color=ACCENT_HOVER, state="disabled",
            font=(UI_FONT, 13, "bold"), command=self._stop)
        self._stop_btn.pack(side="left", padx=6)
        self._export_btn = ctk.CTkButton(
            btn_row, text="📄 Export Report", height=38, width=150,
            fg_color=BRAND, hover_color=BRAND_HOVER, state="disabled",
            font=(UI_FONT, 13, "bold"), command=self._export_report)
        self._export_btn.pack(side="left", padx=6)
        self._manifest_btn = ctk.CTkButton(
            btn_row, text="🧾 Migration Manifest", height=38, width=180,
            fg_color=BRAND, hover_color=BRAND_HOVER, state="disabled",
            font=(UI_FONT, 13, "bold"), command=self._export_manifest)
        self._manifest_btn.pack(side="left", padx=6)
        self._status_lbl = ctk.CTkLabel(btn_row, text="",
                                        font=(UI_FONT, 12),
                                        text_color=TEXT_MUTED)
        self._status_lbl.pack(side="left", padx=12)

        self.progress = ctk.CTkProgressBar(self, height=8)
        self.progress.set(0)
        self.progress.grid(row=4, column=0, sticky="ew", padx=20,
                           pady=(0, 4))

        # ── Summary bar ──
        self._summary = ctk.CTkFrame(self, fg_color=CARD, corner_radius=10)
        self._summary.grid(row=5, column=0, sticky="ew", padx=20, pady=4)
        self._summary_lbl = ctk.CTkLabel(
            self._summary,
            text="Connect both consoles, choose a scope, then run a "
                 "validation. Results appear below.",
            font=(UI_FONT, 12), text_color=TEXT_MUTED, anchor="w",
            justify="left", wraplength=900)
        self._summary_lbl.pack(fill="x", padx=14, pady=10)

        # ── Results ──
        self._results_frame = ctk.CTkScrollableFrame(
            self, fg_color="transparent")
        self._results_frame.grid(row=6, column=0, sticky="nsew",
                                 padx=16, pady=(0, 12))

    # ── Lifecycle ───────────────────────────────────────────────────────
    def on_show(self):
        """Refresh the read-only URL labels from the live connections."""
        src = getattr(self.app.source_api, "base_url", None)
        dst = getattr(self.app.dest_api, "base_url", None)
        self._src_url_lbl.configure(
            text=src or "(not connected)",
            text_color=TEXT if src else "#777")
        self._dst_url_lbl.configure(
            text=dst or "(not connected)",
            text_color=TEXT if dst else "#777")

    # ── UI state ────────────────────────────────────────────────────────
    def _set_running(self, running: bool):
        self._running = running
        self._run_btn.configure(state="disabled" if running else "normal")
        self._stop_btn.configure(state="normal" if running else "disabled")
        if running:
            self._export_btn.configure(state="disabled")
            self._manifest_btn.configure(state="disabled")

    def _stop(self):
        self._cancelled = True
        self._stop_btn.configure(state="disabled")
        self._status_lbl.configure(text="Stopping…", text_color=WARN)

    # ── Run ─────────────────────────────────────────────────────────────
    def _start(self):
        src = self.app.source_api
        dst = self.app.dest_api
        if not src or not dst:
            messagebox.showwarning(
                "Not connected",
                "Connect BOTH the SOURCE and DESTINATION consoles on the "
                "Connections page before validating.")
            return
        levels = {k: v.get() for k, v in self._level_vars.items()}
        if not any(levels.values()):
            messagebox.showwarning(
                "No levels", "Select at least one level to compare.")
            return
        group = self._group_f.get().strip()
        src_acct = self._src_acct.get().strip()
        src_site = self._src_site.get().strip()
        dst_acct = self._dst_acct.get().strip() or src_acct
        dst_site = self._dst_site.get().strip() or src_site
        src_filters = {"account": src_acct, "site": src_site, "group": group}
        dst_filters = {"account": dst_acct, "site": dst_site, "group": group}
        warning = _account_scope_warning(levels, src_filters,
                                         "this validation also compares")
        if warning and not messagebox.askyesno(
                "⚠️ Whole account included",
                f"{warning} Its exported report and manifest name that "
                "account's differing items.\n\nUntick Accounts to compare "
                "only the site(s).\n\nCompare the whole account too?",
                icon="warning"):
            return
        self._cancelled = False
        self._results = []
        self._meta = {}
        self.progress.set(0)
        self._set_running(True)
        for w in self._results_frame.winfo_children():
            w.destroy()
        self._summary_lbl.configure(
            text="Validation running…", text_color=INFO)
        self._status_lbl.configure(text="Starting…", text_color=TEXT_MUTED)
        cli_log("Starting migration validation (source vs destination)…",
                "cmd")

        def do():
            return self._run_validation(src, dst, src_filters, dst_filters,
                                        levels)

        def done(payload):
            self._results = payload["results"]
            self._meta = payload["meta"]
            self.progress.set(1)
            self._set_running(False)
            self._render_results()
            n = len(self._results)
            diffnodes = sum(1 for r in self._results
                            if r["matched"] and r["diffs"] > 0)
            missing = sum(1 for r in self._results if not r["matched"])
            identical = n - diffnodes - missing
            total_diffs = sum(r["diffs"] for r in self._results
                              if r["matched"])
            verdict = ("✓ Destination matches the source — nothing missing."
                       if (diffnodes == 0 and missing == 0)
                       else f"⚠ {total_diffs} difference(s) found across "
                            f"{diffnodes + missing} node(s) — see below.")
            scroll_hint = ("   ↓ scroll the list below for every node"
                           if n > 2 else "")
            capped = self._meta.get("capped") or []
            cap_note = "".join(f"\n⚠ {capped_text(c, _cat_label)}"
                               for c in capped)
            self._summary_lbl.configure(
                text=f"{verdict}\nCompared {n} node(s):  "
                     f"{identical} identical  ·  {diffnodes} with differences "
                     f"·  {missing} missing on destination.{scroll_hint}"
                     f"{cap_note}",
                text_color=(GREEN if (diffnodes == 0 and missing == 0)
                            else WARN))
            self._status_lbl.configure(text="Done", text_color=GREEN)
            self._export_btn.configure(
                state="normal" if self._results else "disabled")
            self._manifest_btn.configure(
                state="normal" if self._results else "disabled")
            cli_log(f"Validation: {identical}/{n} identical, "
                    f"{diffnodes} differ, {missing} missing.", "success")
            for c in capped:
                cli_log(f"⚠ {capped_text(c, _cat_label)}", "warning")
            self.app.log_audit(
                "validate", nodes=n, identical=identical,
                differing=diffnodes, missing=missing)

        def fail(e):
            self._set_running(False)
            self.progress.set(0)
            self._status_lbl.configure(text=f"Error: {str(e)[:50]}",
                                       text_color=ACCENT)
            self._summary_lbl.configure(
                text=f"Validation failed: {e}", text_color=ACCENT)
            cli_log(f"Validation failed: {e}", "error")

        run_async(self, do, done, fail)

    def _run_validation(self, src_api, dst_api, src_filters, dst_filters,
                        levels):
        def ui(fn):
            self.after(0, fn)

        # verify both reachable
        for api, label in [(src_api, "SOURCE"), (dst_api, "DESTINATION")]:
            try:
                api.get_my_user()
            except Exception:
                raise S1APIError(
                    f"Cannot reach the {label} console — check its "
                    f"connection on the Connections page.")

        ui(lambda: self._status_lbl.configure(
            text="Listing source scopes…", text_color=INFO))
        src_nodes = _enumerate_tree(src_api, src_filters, levels)
        ui(lambda: self._status_lbl.configure(
            text="Listing destination scopes…"))
        dst_nodes = _enumerate_tree(dst_api, dst_filters, levels)

        def keyof(t, a, s, n):
            return (t, (a or "").lower(), (s or "").lower(), (n or "").lower())

        dst_index = {
            keyof(n["type"], n["account_name"], n["site_name"], n["name"]):
            n["id"] for n in dst_nodes}

        # Build name remaps so renamed scopes (e.g. mangle rename during
        # migration) still line up. When exactly one distinct account/site
        # exists on each side, map source-name → destination-name.
        def _remap(field):
            sv = list(dict.fromkeys(
                n[field] for n in src_nodes if n.get(field)))
            dv = list(dict.fromkeys(
                n[field] for n in dst_nodes if n.get(field)))
            if len(sv) == 1 and len(dv) == 1 and sv[0] != dv[0]:
                return {sv[0].lower(): dv[0]}
            return {}

        acct_remap = _remap("account_name")
        site_remap = _remap("site_name")

        def lookup(sn):
            a = acct_remap.get((sn["account_name"] or "").lower(),
                               sn["account_name"])
            s = site_remap.get((sn["site_name"] or "").lower(),
                               sn["site_name"])
            nm = sn["name"]
            if sn["type"] == "account":
                nm = a
            elif sn["type"] == "site":
                nm = s
            return dst_index.get(keyof(sn["type"], a, s, nm))

        results = []
        capped = []
        total = len(src_nodes)
        for i, sn in enumerate(src_nodes):
            if self._cancelled:
                break
            ui(lambda i=i, p=sn["path"]: (
                self.progress.set(i / max(total, 1)),
                self._status_lbl.configure(
                    text=f"Comparing {i + 1}/{total}: {p}")))
            dst_id = lookup(sn)
            if dst_id is None:
                results.append({"type": sn["type"], "path": sn["path"],
                                "matched": False, "rows": [], "diffs": 0})
                continue
            # Read both sides through the shared backup reader so validation
            # compares every migrated element (not just the legacy subset).
            bp = self.app.pages.get("Backup Source")
            reader = bp._read_node if bp is not None else None
            src_data = _fetch_dest_snapshot(src_api, sn["type"], sn["id"],
                                            reader=reader)
            dst_data = _fetch_dest_snapshot(dst_api, sn["type"], dst_id,
                                            reader=reader)
            for side, side_data in (("source", src_data),
                                    ("destination", dst_data)):
                if side_data.get("consoleUsersTotal"):
                    capped.append({
                        "path": sn["path"], "element": "console_users",
                        "side": side,
                        "returned": len(side_data.get("consoleUsers") or []),
                        "total": side_data["consoleUsersTotal"]})
            src_sum = _summarize_node_payload(src_data)
            dst_sum = _summarize_node_payload(dst_data)
            dst_by = {c: (cnt, names) for c, cnt, names in dst_sum}
            rows = []
            diffs = 0
            for cat, scnt, snames in src_sum:
                dcnt, dnames = dst_by.get(cat, (0, []))
                if scnt == 0 and dcnt == 0:
                    continue
                # Multiset diff so duplicate names (e.g. firewall rules)
                # surface the exact extra/missing items instead of a vague
                # "count differs".
                sc_ctr, dc_ctr = Counter(snames), Counter(dnames)
                missing = sorted((sc_ctr - dc_ctr).elements())
                extra = sorted((dc_ctr - sc_ctr).elements())
                if scnt == dcnt and not missing and not extra:
                    rows.append({"cat": cat, "src": scnt, "dst": dcnt,
                                 "status": "match"})
                else:
                    what, why, fix = _explain_diff(
                        cat, scnt, dcnt, missing, extra)
                    rows.append({"cat": cat, "src": scnt, "dst": dcnt,
                                 "status": "diff", "missing": missing,
                                 "extra": extra, "what": what, "why": why,
                                 "fix": fix})
                    diffs += 1

            # ── Field-level diff for singleton configs/settings/policy ──
            # These compare as 'present on both' above; upgrade a match to a
            # diff when their actual field values differ.
            from migtools import diff_config_fields
            field_cats = {
                "policy": (src_data.get("policy") or {},
                           dst_data.get("policy") or {}),
                "firewall_config": (
                    (src_data.get("firewall") or {}).get("config") or {},
                    (dst_data.get("firewall") or {}).get("config") or {}),
                "nq_config": (
                    (src_data.get("networkQuarantine") or {}).get("config") or {},
                    (dst_data.get("networkQuarantine") or {}).get("config") or {}),
                "device_control_config": (
                    (src_data.get("deviceControl") or {}).get("config") or {},
                    (dst_data.get("deviceControl") or {}).get("config") or {}),
                "settings_notifications": (
                    (src_data.get("settings") or {}).get("notifications") or {},
                    (dst_data.get("settings") or {}).get("notifications") or {}),
                "settings_sso": (
                    (src_data.get("settings") or {}).get("sso") or {},
                    (dst_data.get("settings") or {}).get("sso") or {}),
                "settings_smtp": (
                    (src_data.get("settings") or {}).get("smtp") or {},
                    (dst_data.get("settings") or {}).get("smtp") or {}),
                "settings_syslog": (
                    (src_data.get("settings") or {}).get("syslog") or {},
                    (dst_data.get("settings") or {}).get("syslog") or {}),
                "settings_ad": (
                    (src_data.get("settings") or {}).get("activeDirectory") or {},
                    (dst_data.get("settings") or {}).get("activeDirectory") or {}),
            }
            row_by_cat = {r["cat"]: r for r in rows}
            for fcat, (s_obj, d_obj) in field_cats.items():
                row = row_by_cat.get(fcat)
                if not row or row.get("status") != "match":
                    continue  # only upgrade 'present on both' rows
                fdiffs = diff_config_fields(s_obj, d_obj)
                if fdiffs:
                    changes = [f"{d['field']}: {d['src']} → {d['dst']}"
                               for d in fdiffs[:50]]
                    row["status"] = "diff"
                    row["missing"] = changes
                    row["extra"] = []
                    row["what"] = f"{len(fdiffs)} field value(s) differ"
                    row["why"] = ("the setting exists on both consoles but "
                                  "some field values differ")
                    row["fix"] = ("review the changed fields; re-restore this "
                                  "element to overwrite the destination values")
                    diffs += 1

            results.append({"type": sn["type"], "path": sn["path"],
                            "matched": True, "rows": rows, "diffs": diffs})

        meta = {
            "src_url": getattr(src_api, "base_url", "?"),
            "dst_url": getattr(dst_api, "base_url", "?"),
            "when": datetime.now(timezone.utc).isoformat(),
            "levels": [k for k, v in levels.items() if v],
            "src_filters": src_filters,
            "dst_filters": dst_filters,
            "cancelled": self._cancelled,
            "capped": capped,
        }
        return {"results": results, "meta": meta}

    # ── Rendering ───────────────────────────────────────────────────────
    def _render_results(self):
        frame = self._results_frame
        for w in frame.winfo_children():
            w.destroy()
        if not self._results:
            ctk.CTkLabel(frame, text="No nodes were compared.",
                         text_color=TEXT_MUTED).pack(pady=16)
            return
        for r in self._results:
            card = ctk.CTkFrame(frame, fg_color=CARD, corner_radius=10)
            card.pack(fill="x", padx=4, pady=6)

            if not r["matched"]:
                badge, color = "✗ MISSING ON DESTINATION", ACCENT
            elif r["diffs"] == 0:
                badge, color = "✓ Identical", GREEN
            else:
                badge, color = f"⚠ {r['diffs']} difference(s)", WARN

            hdr = ctk.CTkFrame(card, fg_color="transparent")
            hdr.pack(fill="x", padx=12, pady=(10, 4))
            ctk.CTkLabel(hdr, text=f"[{r['type'].upper()}]  {r['path']}",
                         font=(UI_FONT, 13, "bold"), anchor="w").pack(
                side="left")
            ctk.CTkLabel(hdr, text=badge, font=(UI_FONT, 12, "bold"),
                         text_color=color).pack(side="right")

            if not r["matched"]:
                ctk.CTkLabel(
                    card,
                    text="No destination scope with this name was found. "
                         "The account/site/group may have been renamed "
                         "during migration, or it was never created. Names "
                         "must match for a comparison.",
                    font=(UI_FONT, 11), text_color=TEXT_MUTED,
                    wraplength=860, justify="left", anchor="w").pack(
                    fill="x", padx=16, pady=(0, 10))
                continue

            diff_rows = [x for x in r["rows"] if x["status"] == "diff"]
            match_rows = [x for x in r["rows"] if x["status"] == "match"]

            if not diff_rows:
                ctk.CTkLabel(
                    card,
                    text=f"All {len(match_rows)} element group(s) match "
                         f"between source and destination.",
                    font=(UI_FONT, 11), text_color=GREEN, anchor="w").pack(
                    fill="x", padx=16, pady=(0, 10))
                continue

            def _names_line(label, names, color):
                shown = ", ".join(names[:6])
                if len(names) > 6:
                    shown += f"  (+{len(names) - 6} more)"
                ctk.CTkLabel(
                    box, text=f"{label} {shown}", font=(MONO_FONT, 11),
                    text_color=color, anchor="w", wraplength=860,
                    justify="left").pack(fill="x", padx=16, pady=(0, 2))

            for x in diff_rows:
                box = ctk.CTkFrame(card, fg_color=CONSOLE_BG, corner_radius=8)
                box.pack(fill="x", padx=12, pady=3)
                ctk.CTkLabel(
                    box,
                    text=f"{_cat_label(x['cat'])}   {x['src']} → {x['dst']}",
                    font=(UI_FONT, 12, "bold"), text_color=WARN,
                    anchor="w").pack(fill="x", padx=12, pady=(6, 2))
                if x.get("missing"):
                    _names_line("− Missing on dest:", x["missing"], "#ff7675")
                if x.get("extra"):
                    _names_line("+ Extra on dest:", x["extra"], "#fdcb6e")
                if not x.get("missing") and not x.get("extra"):
                    ctk.CTkLabel(
                        box, text=f"  {x['what']}", font=(UI_FONT, 11),
                        text_color=TEXT_MUTED, anchor="w").pack(
                        fill="x", padx=16, pady=(0, 2))
                ctk.CTkFrame(box, height=4, fg_color="transparent").pack()
            if match_rows:
                ctk.CTkLabel(
                    card,
                    text=f"✓ {len(match_rows)} other element group(s) match.",
                    font=(UI_FONT, 11), text_color=GREEN,
                    anchor="w").pack(fill="x", padx=16, pady=(2, 10))
            ctk.CTkLabel(
                card,
                text="Full item names & fix steps → Export Report",
                font=(UI_FONT, 10, "italic"), text_color=TEXT_FAINT,
                anchor="w").pack(fill="x", padx=16, pady=(0, 8))

    # ── Export ──────────────────────────────────────────────────────────
    def _confirm_validation_export(self):
        return messagebox.askyesno(
            "⚠️ Operator use only",
            validation_export_prompt(self._results,
                                     self._meta.get("capped"),
                                     cat_label=_cat_label),
            icon="warning", default="no")

    def _export_report(self):
        if not self._results:
            cli_log("Run a validation first.", "warning")
            return
        if not self._confirm_validation_export():
            return
        from export_utils import _CSS, _REPORT_JS, _esc, _open_path

        meta, res = self._meta, self._results
        n = len(res)
        diffnodes = sum(1 for r in res if r["matched"] and r["diffs"] > 0)
        missing = sum(1 for r in res if not r["matched"])
        identical = n - diffnodes - missing
        total_diffs = sum(r["diffs"] for r in res if r["matched"])

        stats_html = f"""<div class="stats">
          <div class="stat-card"><div class="label">Nodes Compared</div>
            <div class="value" style="color:#74b9ff">{n}</div></div>
          <div class="stat-card"><div class="label">Identical</div>
            <div class="value">{identical}</div></div>
          <div class="stat-card"><div class="label">With Differences</div>
            <div class="value warn">{diffnodes}</div></div>
          <div class="stat-card"><div class="label">Missing on Dest</div>
            <div class="value accent">{missing}</div></div>
          <div class="stat-card"><div class="label">Total Differences</div>
            <div class="value warn">{total_diffs}</div></div>
        </div>"""

        when = meta.get("when", "")[:19].replace("T", " ")
        info_html = f"""<div style="background:#1a1a2e; border:1px solid #2d2d44;
          border-radius:12px; padding:20px 28px; margin-bottom:24px;">
          <table style="border:none; background:transparent;">
            <tr><td style="color:#888; padding:4px 16px 4px 0; border:none;">Source Console</td>
                <td style="color:#e0e0e0; border:none;">{meta.get('src_url','?')}</td></tr>
            <tr><td style="color:#888; padding:4px 16px 4px 0; border:none;">Destination Console</td>
                <td style="color:#e0e0e0; border:none;">{meta.get('dst_url','?')}</td></tr>
            <tr><td style="color:#888; padding:4px 16px 4px 0; border:none;">Generated</td>
                <td style="color:#e0e0e0; border:none;">{when} UTC</td></tr>
            <tr><td style="color:#888; padding:4px 16px 4px 0; border:none;">Levels</td>
                <td style="color:#e0e0e0; border:none;">{', '.join(meta.get('levels', [])) or '—'}</td></tr>
            <tr><td style="color:#888; padding:4px 16px 4px 0; border:none;">Source scope</td>
                <td style="color:#e0e0e0; border:none;">account: {meta.get('src_filters',{}).get('account') or 'all'} &bull; site: {meta.get('src_filters',{}).get('site') or 'all'}</td></tr>
            <tr><td style="color:#888; padding:4px 16px 4px 0; border:none;">Destination scope</td>
                <td style="color:#e0e0e0; border:none;">account: {meta.get('dst_filters',{}).get('account') or 'all'} &bull; site: {meta.get('dst_filters',{}).get('site') or 'all'}</td></tr>
          </table>
        </div>"""

        notice_html = (
            '<div style="background:#3b0d1e; border:2px solid #e94560; '
            'border-radius:12px; padding:16px 24px; margin-bottom:24px; '
            'color:#ffd6dc; font-size:15px;">'
            f'<b>⚠ {OPERATOR_ONLY_TITLE}</b> '
            f'{operator_only_detail(compares_an_account(res))}</div>')
        capped_lis = "".join(
            f'<li>{_esc(capped_text(c, _cat_label))}</li>'
            for c in meta.get("capped") or [])
        if capped_lis:
            notice_html += (
                '<div style="background:#3a2a0b; border:1px solid #fdcb6e; '
                'border-radius:12px; padding:14px 24px; margin-bottom:24px; '
                'color:#ffe08a;"><b>⚠ Incomplete comparison</b>'
                f'<ul style="margin:6px 0 0 18px; padding:0;">{capped_lis}'
                '</ul></div>')

        # node status table
        node_rows = ""
        for r in res:
            if not r["matched"]:
                cls, txt = "badge-red", "missing on destination"
            elif r["diffs"] == 0:
                cls, txt = "badge-green", "identical"
            else:
                cls, txt = "badge-yellow", f"{r['diffs']} difference(s)"
            node_rows += (
                f'<tr><td style="white-space:nowrap">{r["type"].upper()}</td>'
                f'<td>{r["path"]}</td>'
                f'<td><span class="badge {cls}">{txt}</span></td></tr>')
        node_table = f"""<h2 style="color:#fff; margin:28px 0 12px; font-size:18px;">
          Node Comparison</h2>
        <table class="data-table"><thead><tr><th>Type</th><th>Path</th><th>Result</th></tr></thead>
        <tbody>{node_rows}</tbody></table>"""

        # differences table
        diff_rows_html = ""
        for r in res:
            if not r["matched"]:
                diff_rows_html += (
                    f'<tr><td style="color:#aaa">{r["path"]}</td>'
                    f'<td><span class="badge badge-red">scope</span></td>'
                    f'<td style="color:#888">—</td><td style="color:#888">—</td>'
                    f'<td style="color:#e94560; font-weight:bold;">Missing on destination</td>'
                    f'<td style="color:#ddd;">No destination scope with this '
                    f'name was found (renamed or not created).</td>'
                    f'<td style="color:#ddd;">Create/rename the scope, then '
                    f're-run the restore.</td></tr>')
                continue
            for x in r["rows"]:
                if x["status"] != "diff":
                    continue
                # Full, explicit item lists — every missing/extra name.
                items_html = ""
                if x.get("missing"):
                    lis = "".join(
                        f'<li style="color:#ff9a9a;">{m}</li>'
                        for m in x["missing"])
                    items_html += (
                        f'<div style="margin-bottom:6px;"><span '
                        f'style="color:#e94560; font-weight:bold;">✗ Missing '
                        f'on destination ({len(x["missing"])}):</span>'
                        f'<ul style="margin:4px 0 0 18px; padding:0;">'
                        f'{lis}</ul></div>')
                if x.get("extra"):
                    lis = "".join(
                        f'<li style="color:#ffe08a;">{e}</li>'
                        for e in x["extra"])
                    items_html += (
                        f'<div><span style="color:#fdcb6e; font-weight:bold;">'
                        f'＋ Extra on destination ({len(x["extra"])}):</span>'
                        f'<ul style="margin:4px 0 0 18px; padding:0;">'
                        f'{lis}</ul></div>')
                if not items_html:
                    items_html = '<span style="color:#888;">—</span>'
                diff_rows_html += (
                    f'<tr><td style="color:#aaa; vertical-align:top;">{r["path"]}</td>'
                    f'<td style="vertical-align:top;"><span class="badge badge-yellow">{_cat_label(x["cat"])}</span></td>'
                    f'<td style="text-align:center; vertical-align:top;">{x["src"]}</td>'
                    f'<td style="text-align:center; vertical-align:top;">{x["dst"]}</td>'
                    f'<td style="vertical-align:top; white-space:normal;">{items_html}</td>'
                    f'<td style="color:#ddd; white-space:normal; vertical-align:top;">{x["why"]}</td>'
                    f'<td style="color:#ddd; white-space:normal; vertical-align:top;">{x["fix"]}</td>'
                    f'</tr>')
        if not diff_rows_html:
            diff_section = """<h2 style="color:#00b894; margin:28px 0 12px;
              font-size:18px;">✓ No differences found</h2>
            <p style="color:#888;">The destination matches the source across
            every compared element. Nothing was missed.</p>"""
        else:
            diff_section = f"""<h2 style="color:#fdcb6e; margin:28px 0 12px;
              font-size:18px;">Differences &amp; What To Do ({total_diffs + missing})</h2>
            <p style="color:#888; font-size:13px; margin-bottom:12px;">
              Every differing item is listed by name below. Red = present on
              the source but missing on the destination; yellow = present on
              the destination but not the source.</p>
            <table class="data-table"><thead><tr>
              <th>Node Path</th><th>Element</th><th>Src</th><th>Dst</th>
              <th style="min-width:260px;">Item names (missing / extra)</th>
              <th>Why</th><th>What to do</th>
            </tr></thead><tbody>{diff_rows_html}</tbody></table>"""

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Migration Validation Report — S1 Command Center</title>
<style>{_CSS}</style></head><body>
<div class="header">
  <h1>✅ Migration Validation Report</h1>
  <div class="subtitle">S1 Command Center — Source vs Destination comparison</div>
  <div class="meta">Generated {now} &bull; {n} nodes compared
    &bull; {identical} identical &bull; {diffnodes + missing} with issues</div>
</div>
{notice_html}
{stats_html}
{info_html}
{node_table}
{diff_section}
<div class="footer">S1 Command Center &bull; Made by Ran Jacobi &bull; Generated {now}</div>
{_REPORT_JS}
</body></html>"""

        ts = datetime.now().strftime("%Y%m%d-%H%M")
        path = filedialog.asksaveasfilename(
            title="Export Validation Report",
            initialfile=f"s1-validation-report-{ts}",
            defaultextension=".html",
            filetypes=[("HTML Report", "*.html"), ("JSON Data", "*.json")])
        if not path:
            return
        ext = os.path.splitext(path)[1].lower()
        if ext == ".json":
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"audience": "operator-only",
                           "notice": operator_only_notice(
                               compares_an_account(res)),
                           "meta": meta, "results": res}, f, indent=2,
                          default=str)
        else:
            with open(path, "w", encoding="utf-8") as f:
                f.write(html)
        cli_log(f"Validation report exported → {os.path.basename(path)}",
                "success")
        if messagebox.askyesno("Open report?",
                               f"Saved to:\n{path}\n\nOpen it now?"):
            _open_path(path)

    def _export_manifest(self):
        """Export a structured migration manifest (JSON) plus a ready-to-post
        PSO ticket comment (Markdown). Feeds the 'done with PSO-XXX'
        ticket-closing workflow with the real validation outcome."""
        if not self._results:
            cli_log("Run a validation first.", "warning")
            return
        if not self._confirm_validation_export():
            return
        from export_utils import build_migration_manifest, manifest_to_pso_comment

        manifest = build_migration_manifest(self._meta, self._results)
        comment = manifest_to_pso_comment(manifest)

        ts = datetime.now().strftime("%Y%m%d-%H%M")
        path = filedialog.asksaveasfilename(
            title="Export Migration Manifest",
            initialfile=f"migration-manifest-{ts}",
            defaultextension=".json",
            filetypes=[("JSON Manifest", "*.json"),
                       ("PSO Comment (Markdown)", "*.md")])
        if not path:
            return
        ext = os.path.splitext(path)[1].lower()
        md_path = path
        try:
            if ext == ".md":
                with open(path, "w", encoding="utf-8") as f:
                    f.write(comment)
            else:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(manifest, f, indent=2, default=str)
                # Also drop the PSO comment alongside the JSON for convenience.
                md_path = os.path.splitext(path)[0] + "-pso-comment.md"
                with open(md_path, "w", encoding="utf-8") as f:
                    f.write(comment)
        except Exception as e:
            cli_log(f"Manifest export error: {e}", "error")
            messagebox.showerror("Export Error", str(e))
            return
        self._manifest_exported = {
            "path": path, "at": datetime.now(timezone.utc).isoformat(),
            "dest": self._meta.get("dst_url", "")}

        saved = (f"PSO ticket comment saved to:\n{path}" if md_path == path
                 else f"Migration manifest saved to:\n{path}\n\nThe PSO "
                      f"ticket comment was saved next to it:\n"
                      f"{os.path.basename(md_path)}")
        cli_log(f"Migration manifest exported → {os.path.basename(path)} "
                f"— {OPERATOR_ONLY_TITLE}", "success")
        messagebox.showinfo(
            "Manifest Exported",
            f"{saved}\n\n{OPERATOR_ONLY_TITLE} Never attach these files to "
            f"the customer case or paste the comment into it.")
