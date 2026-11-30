import inspect
import json
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import migration_guide as mg
import pages
from export_utils import (OPERATOR_ONLY_TITLE, account_wide_counts,
                          build_migration_manifest, capped_text,
                          manifest_to_pso_comment, operator_only_notice,
                          validation_export_prompt)

_META = {"src_url": "https://src.example.net",
         "dst_url": "https://dst.example.net",
         "when": "2026-11-24T18:28:00+00:00",
         "levels": ["accounts", "sites", "groups"],
         "src_filters": {"account": "Shared", "site": "Tenant-A", "group": ""},
         "dst_filters": {"account": "Tenant-A", "site": "Tenant-A",
                         "group": ""}}
_CAPPED = [{"path": "Shared/", "element": "console_users", "side": "source",
            "returned": 500, "total": 1234}]
_LEVELS = {"global": False, "accounts": True, "sites": True, "groups": True}


def _diff(cat, src, dst, missing, extra=()):
    what, why, fix = pages._explain_diff(cat, src, dst, list(missing),
                                         list(extra))
    return {"cat": cat, "src": src, "dst": dst, "status": "diff",
            "missing": list(missing), "extra": list(extra),
            "what": what, "why": why, "fix": fix}


def _results():
    return [
        {"type": "account", "path": "Shared/", "matched": True, "diffs": 3,
         "rows": [
             _diff("console_users", 500, 2,
                   [f"user{i}@other-{i}.example" for i in range(500)],
                   ["admin@tenant-a.example"]),
             _diff("scheduled_reports", 864, 0,
                   [f"Report {i}" for i in range(864)]),
             _diff("service_users", 397, 0,
                   [f"svc-{i}" for i in range(397)]),
             {"cat": "policy", "src": 1, "dst": 1, "status": "match"}]},
        {"type": "site", "path": "Shared/Tenant-A", "matched": True,
         "diffs": 1,
         "rows": [_diff("star_rules", 2, 1, ["Detect-X"])]},
    ]


def _site_only():
    return [r for r in _results() if r["type"] == "site"]


class _Var:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value


class _Sink:
    def __getattr__(self, _name):
        return lambda *a, **kw: None


def test_the_manifest_is_marked_operator_only():
    m = build_migration_manifest(_META, _results())
    assert m["audience"] == "operator-only"
    assert m["notice"] == operator_only_notice(True)
    assert "entire parent account" in m["notice"]


def test_the_notice_drops_the_account_clause_when_no_account_was_compared():
    notice = build_migration_manifest(_META, _site_only())["notice"]
    assert notice.startswith(OPERATOR_ONLY_TITLE)
    assert "parent account" not in notice


def test_the_manifest_keeps_the_full_lists_for_the_operator():
    m = build_migration_manifest(_META, _results())
    acct = next(n for n in m["nodes"] if n["path"] == "Shared/")
    users = next(d for d in acct["differences"]
                 if d["element"] == "console_users")
    assert len(users["missing"]) == 500


def test_the_pso_comment_shows_counts_and_never_names():
    c = manifest_to_pso_comment(build_migration_manifest(_META, _results()))
    for name in ("@other-", "admin@tenant-a.example", "Report 1", "svc-1",
                 "Detect-X"):
        assert name not in c
    assert ("console_users: 500 → 2 (500 missing on dest; 1 extra on dest)"
            in c)
    assert "scheduled_reports: 864 → 0 (864 missing on dest)" in c


def test_the_pso_comment_opens_with_the_notice():
    lines = manifest_to_pso_comment(
        build_migration_manifest(_META, _results())).splitlines()
    assert lines[0] == "Migration completed — review needed ⚠️"
    assert lines[2].startswith(f"**{OPERATOR_ONLY_TITLE}**")
    assert "entire parent account" in lines[2]


def test_an_older_manifest_still_gets_the_notice():
    m = build_migration_manifest(_META, _results())
    del m["notice"]
    assert f"**{OPERATOR_ONLY_TITLE}**" in manifest_to_pso_comment(m)


def test_a_capped_read_is_reported_as_500_of_n():
    m = build_migration_manifest(dict(_META, capped=_CAPPED), _results())
    assert m["capped"] == _CAPPED
    c = manifest_to_pso_comment(m)
    assert "**Incomplete comparisons**" in c
    assert "- `Shared/` / console_users (source): 500 of 1,234, capped" in c
    assert capped_text(_CAPPED[0], pages._cat_label).startswith(
        "Shared/ · Console users (source): 500 of 1,234, capped")


def test_account_wide_counts_cover_account_nodes_only():
    assert account_wide_counts(_results()) == [
        ("Shared/", [("scheduled_reports", 864), ("console_users", 501),
                     ("service_users", 397)])]
    assert account_wide_counts(_site_only()) == []


def test_the_export_prompt_shows_what_reaches_past_the_site():
    text = validation_export_prompt(_results(), _CAPPED,
                                    cat_label=pages._cat_label)
    assert text.startswith(operator_only_notice(True))
    assert "(1 account, 1 site)" in text
    assert ("• Shared/  Scheduled reports: 864, Console users: 501, "
            "Service users: 397") in text
    assert "500 of 1,234, capped" in text
    assert text.endswith("Save it anyway?")


def test_a_site_only_export_prompt_has_no_account_section():
    text = validation_export_prompt(_site_only())
    assert text.startswith(OPERATOR_ONLY_TITLE)
    assert "whole account" not in text and "parent account" not in text


def test_capped_total_reads_the_consoles_total():
    assert pages._capped_total([{}] * 500, 1234) == 1234
    assert pages._capped_total([{}] * 500, "1234") == 1234
    assert pages._capped_total([{}] * 500, 500) == 0
    assert pages._capped_total([{}] * 500, None) == 0
    assert pages._capped_total([{}] * 500, "n/a") == 0
    assert pages._capped_total(None, 1234) == 0


class _UsersAPI:
    def __init__(self, returned, total):
        self.returned, self.total = returned, total

    def get_users(self, params=None, max_items=0, progress_cb=None):
        users = [{"email": f"u{i}@x.example"} for i in range(self.returned)]
        if progress_cb:
            progress_cb(len(users), self.total)
        return users[:max_items] if max_items else users

    def __getattr__(self, _name):
        return lambda *a, **kw: []


def _read_users(monkeypatch, returned, total):
    logged = []
    monkeypatch.setattr(pages, "cli_log",
                        lambda msg, *a, **k: logged.append(msg))
    data = pages.BackupPage._read_node(
        types.SimpleNamespace(), _UsersAPI(returned, total), "account", "A1",
        {"accountIds": "A1"}, ["console_users"], None)
    return data, logged


def test_the_reader_keeps_the_total_behind_the_500_cap(monkeypatch):
    data, logged = _read_users(monkeypatch, 500, 1234)
    assert len(data["consoleUsers"]) == 500
    assert data["consoleUsersTotal"] == 1234
    assert any("500 of 1,234, capped" in m for m in logged)


def test_an_uncapped_read_adds_no_total(monkeypatch):
    data, logged = _read_users(monkeypatch, 42, 42)
    assert len(data["consoleUsers"]) == 42
    assert "consoleUsersTotal" not in data and not logged


def test_accounts_with_a_site_or_group_filter_names_the_whole_account():
    text = pages._account_scope_warning(_LEVELS, {"site": "Tenant-A"},
                                        "this backup also reads")
    assert text.startswith("Accounts is ticked, so this backup also reads "
                           "the whole parent account")
    assert pages._account_scope_warning(_LEVELS, {"group": "Servers"}, "x")
    assert pages._account_scope_warning(_LEVELS, {"site": "  "}, "x") == ""
    assert pages._account_scope_warning(
        dict(_LEVELS, accounts=False), {"site": "Tenant-A"}, "x") == ""


def _shared_backup():
    return [
        {"type": "account", "path": "Shared/", "account": {"name": "Shared"},
         "data": {"consoleUsers": [{"email": "a@x.example"}] * 500,
                  "serviceUsers": [{"name": "svc"}] * 397,
                  "scheduledReports": [{"name": "r"}] * 864}},
        {"type": "site", "path": "Shared/Tenant-A",
         "site": {"name": "Tenant-A"}, "data": {}},
        {"type": "site", "path": "Shared/Tenant-B",
         "site": {"name": "Tenant-B"}, "data": {}},
    ]


def test_a_site_restore_with_accounts_ticked_names_the_account():
    backup = _shared_backup()
    filters = {"account": "", "site": "Tenant-A", "group": ""}
    scope = pages._restore_scope(backup, _LEVELS, filters)
    text = pages._restore_account_warning(backup, scope, filters)
    assert ("the whole account 'Shared' (500 console users, 397 service "
            "users, 864 scheduled reports)") in text
    assert text.endswith("Untick Accounts to restore only the site(s).")


def test_no_restore_warning_without_the_account_or_a_site_filter():
    backup = _shared_backup()
    filters = {"account": "", "site": "Tenant-A", "group": ""}
    scope = pages._restore_scope(backup, dict(_LEVELS, accounts=False),
                                 filters)
    assert pages._restore_account_warning(backup, scope, filters) == ""
    everything = {"account": "", "site": "", "group": ""}
    scope = pages._restore_scope(backup, _LEVELS, everything)
    assert pages._restore_account_warning(backup, scope, everything) == ""


class _BackupStarter:
    _start = pages.BackupPage._start

    def __init__(self, accounts=True):
        self.level_vars = {"global": _Var(False), "accounts": _Var(accounts),
                           "sites": _Var(True), "groups": _Var(True)}
        self.acct_filter = _Var("Shared")
        self.site_filter = _Var("Tenant-A")
        self.group_filter = _Var("")

    def _get_backup_api(self):
        return object()


def test_a_site_backup_with_accounts_ticked_asks_first(monkeypatch):
    asked = []
    monkeypatch.setattr(pages.messagebox, "askyesno",
                        lambda _t, msg, **_k: asked.append(msg) or False)
    monkeypatch.setattr(pages.filedialog, "asksaveasfilename",
                        lambda **k: pytest.fail("asked where to save"))
    _BackupStarter()._start()
    assert len(asked) == 1
    assert "this backup also reads the whole parent account" in asked[0]


def test_a_site_backup_without_accounts_goes_straight_to_saving(monkeypatch):
    saving = []
    monkeypatch.setattr(pages.messagebox, "askyesno",
                        lambda *a, **k: pytest.fail("asked"))
    monkeypatch.setattr(pages.filedialog, "asksaveasfilename",
                        lambda **k: saving.append(k) or "")
    _BackupStarter(accounts=False)._start()
    assert saving


class _ValidationStarter:
    _start = pages.ValidationPage._start

    def __init__(self, accounts=True):
        self.app = types.SimpleNamespace(source_api=object(),
                                         dest_api=object())
        self._level_vars = {"accounts": _Var(accounts), "sites": _Var(True),
                            "groups": _Var(True)}
        self._group_f = _Var("")
        self._src_acct, self._src_site = _Var("Shared"), _Var("Tenant-A")
        self._dst_acct, self._dst_site = _Var(""), _Var("")
        self._results_frame = types.SimpleNamespace(winfo_children=lambda: [])
        self.progress = self._summary_lbl = self._status_lbl = _Sink()
        self.started = False

    def _set_running(self, running):
        self.started = running


def test_validation_asks_before_comparing_the_whole_account(monkeypatch):
    asked = []
    monkeypatch.setattr(pages.messagebox, "askyesno",
                        lambda _t, msg, **_k: asked.append(msg) or False)
    monkeypatch.setattr(pages, "run_async",
                        lambda *a, **k: pytest.fail("validation started"))
    page = _ValidationStarter()
    page._start()
    assert len(asked) == 1 and not page.started
    assert "this validation also compares the whole parent account" in asked[0]


def test_validation_starts_without_asking_once_accounts_is_unticked(
        monkeypatch):
    started = []
    monkeypatch.setattr(pages.messagebox, "askyesno",
                        lambda *a, **k: pytest.fail("asked"))
    monkeypatch.setattr(pages, "run_async", lambda *a, **k: started.append(a))
    monkeypatch.setattr(pages, "cli_log", lambda *a, **k: None)
    page = _ValidationStarter(accounts=False)
    page._start()
    assert started and page.started


def test_every_way_into_a_whole_account_run_warns():
    for fn in (pages.BackupPage._start, pages.BackupPage._run_scheduled_backup,
               pages.ValidationPage._start):
        assert "_account_scope_warning(" in inspect.getsource(fn)
    assert "_restore_account_warning(" in inspect.getsource(
        pages.RestorePage._start_restore)


class _ValidationExports:
    _export_report = pages.ValidationPage._export_report
    _export_manifest = pages.ValidationPage._export_manifest
    _confirm_validation_export = \
        pages.ValidationPage._confirm_validation_export

    def __init__(self):
        self._results = _results()
        self._meta = dict(_META, capped=_CAPPED)


def _answer(monkeypatch, prompts, confirm=True):
    def askyesno(title, message, **_kw):
        prompts.append((title, message))
        return confirm if title == "⚠️ Operator use only" else False

    monkeypatch.setattr(pages.messagebox, "askyesno", askyesno)
    monkeypatch.setattr(pages, "cli_log", lambda *a, **k: None)


def test_the_validation_report_carries_the_banner_and_the_cap(monkeypatch,
                                                               tmp_path):
    prompts, out = [], tmp_path / "v.html"
    _answer(monkeypatch, prompts)
    monkeypatch.setattr(pages.filedialog, "asksaveasfilename",
                        lambda **k: str(out))
    _ValidationExports()._export_report()
    assert prompts[0][0] == "⚠️ Operator use only"
    assert "Scheduled reports: 864" in prompts[0][1]
    html = out.read_text(encoding="utf-8")
    assert f"<b>⚠ {OPERATOR_ONLY_TITLE}</b>" in html
    assert "entire parent account" in html
    assert "500 of 1,234, capped" in html


def test_the_validation_json_carries_the_notice(monkeypatch, tmp_path):
    out = tmp_path / "v.json"
    _answer(monkeypatch, [])
    monkeypatch.setattr(pages.filedialog, "asksaveasfilename",
                        lambda **k: str(out))
    _ValidationExports()._export_report()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["audience"] == "operator-only"
    assert data["notice"] == operator_only_notice(True)
    assert data["meta"]["capped"] == _CAPPED


def test_declining_the_prompt_saves_nothing(monkeypatch):
    _answer(monkeypatch, [], confirm=False)
    monkeypatch.setattr(pages.filedialog, "asksaveasfilename",
                        lambda **k: pytest.fail("asked where to save"))
    page = _ValidationExports()
    page._export_report()
    page._export_manifest()
    assert not hasattr(page, "_manifest_exported")


def test_the_manifest_export_writes_both_files_and_skips_the_clipboard(
        monkeypatch, tmp_path):
    out, shown = tmp_path / "migration-manifest.json", []
    _answer(monkeypatch, [])
    monkeypatch.setattr(pages.messagebox, "showinfo",
                        lambda _t, msg, **_k: shown.append(msg))
    monkeypatch.setattr(pages.filedialog, "asksaveasfilename",
                        lambda **k: str(out))
    page = _ValidationExports()
    page._export_manifest()
    manifest = json.loads(out.read_text(encoding="utf-8"))
    assert manifest["audience"] == "operator-only"
    comment = (tmp_path / "migration-manifest-pso-comment.md").read_text(
        encoding="utf-8")
    assert comment.splitlines()[2].startswith(f"**{OPERATOR_ONLY_TITLE}**")
    assert "@other-" not in comment
    assert "migration-manifest-pso-comment.md" in shown[0]
    assert "Never attach these files to the customer case" in shown[0]
    assert page._manifest_exported["path"] == str(out)


def test_exports_ask_first_and_never_touch_the_clipboard():
    report = inspect.getsource(pages.ValidationPage._export_report)
    manifest = inspect.getsource(pages.ValidationPage._export_manifest)
    assert "self._confirm_validation_export()" in report
    assert "self._confirm_validation_export()" in manifest
    assert "clipboard" not in manifest


class _ReportPage:
    _full_report_inputs = pages.RestorePage._full_report_inputs
    _export_full_report = pages.RestorePage._export_full_report
    _gap_default_name = pages.RestorePage._gap_default_name

    def __init__(self):
        validation = types.SimpleNamespace(
            _results=_results(), _meta={"when": "2026-11-24T18:28:00+00:00"})
        self.app = types.SimpleNamespace(
            pages={"Migration Validation": validation})
        self._report_meta = {"start_time": "2026-11-24T17:00:00+00:00",
                             "end_time": "2026-11-24T17:05:00+00:00",
                             "customer": "Tenant-A"}
        self._report_nodes = [{"path": "Shared/Tenant-A", "type": "site",
                               "status": "done", "failed_items": []}]
        self._item_ledger = []
        self._operation_log = ["✓ Tenant-A done"]
        self.ptable = types.SimpleNamespace(export_rows=lambda: [])
        self._loaded_backup_path = ""
        self.file_entry = _Var("")
        self.backup_data = []


def test_the_full_report_leaves_validation_out_unless_asked():
    page = _ReportPage()
    assert page._full_report_inputs()["validation"] is None
    included = page._full_report_inputs(include_validation=True)
    assert included["validation"]["results"] == _results()


@pytest.mark.parametrize("include", [False, True])
def test_the_full_report_asks_before_adding_validation(monkeypatch, tmp_path,
                                                       include):
    asked, out = [], tmp_path / "report.html"

    def askyesno(title, _message, **_kw):
        asked.append(title)
        return include and title == "Include the validation results?"

    monkeypatch.setattr(pages.messagebox, "askyesno", askyesno)
    monkeypatch.setattr(pages.messagebox, "showerror",
                        lambda *a, **k: pytest.fail(f"export failed: {a}"))
    monkeypatch.setattr(pages.filedialog, "asksaveasfilename",
                        lambda **k: str(out))
    monkeypatch.setattr(pages, "cli_log", lambda *a, **k: None)
    _ReportPage()._export_full_report()
    html = out.read_text(encoding="utf-8")
    assert asked[0] == "Include the validation results?"
    assert ('data-tab="validation"' in html) is include
    assert ("user1@other-1.example" in html) is include
    assert ("Check before sharing." in html) is include


def test_the_redacted_copy_is_not_sold_as_safe_to_share():
    src = inspect.getsource(pages.RestorePage)
    assert "a shareable copy" not in src
    assert "safe to attach to a ticket or share" not in src
    assert "Names, email addresses and every" in inspect.getsource(
        pages.RestorePage._export_redacted)


def test_the_guide_calls_the_manifest_internal():
    step = next(s for s in mg.STEPS if s.key == "manifest")
    assert "clipboard" not in step.hint
    assert "operator use only" in step.hint and "customer case" in step.hint
