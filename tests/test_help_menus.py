"""The help describes every menu command, the tray menu, the transcript buttons, the schedule and the other windows
(1.1.6).

Up to 1.1.5 no test compared the help with the program. Together with test_help_options.py (every Options setting),
these tests open the real main window and check that every menu and tray command is named in the help's Menus
section with the keys the program gives it, and that the schedule fields, the buttons of the transcript panel and
caption bar and the buttons of the other windows are named.
"""
import html
import re
from pathlib import Path

import pytest

from conftest import pump

HELP = (Path(__file__).resolve().parents[1] / "docs" / "HELP.html").read_text(encoding="utf-8")


def _text(s: str) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return re.sub(r"\s+", " ", s.replace("μ", "µ")).strip()


def _norm(s: str) -> str:
    """For comparing labels: no accelerator '&', no tab part, no trailing '…' or ':'."""
    s = s.split("\t")[0].replace("&", "").replace("…", "").replace("μ", "µ").replace("−", "-")
    return re.sub(r"\s+", " ", s).strip().rstrip(":").strip()


def _section(anchor: str) -> str:
    i = HELP.index(f'<h2 id="{anchor}">')
    j = HELP.find("<h2 ", i + 5)
    return HELP[i:j if j > 0 else len(HELP)]


def _rows(section_html: str) -> list[tuple[str, str]]:
    """(names, keys) of each three-column row of a section's tables."""
    out = []
    for body in re.findall(r"<tr>(.*?)</tr>", section_html, re.S):
        cells = re.findall(r"<td>(.*?)</td>", body, re.S)
        if len(cells) == 3:
            out.append((_norm(_text(cells[0])), _text(cells[1]).replace(" ", "")))
    return out


@pytest.fixture
def window(qapp, tmp_path):
    import vrp.app as A
    from vrp.settings import Settings
    Settings().update({"rec.folder": str(tmp_path / "rec"), "general.first_run_done": True})
    c = A.AppController(qapp, A._gui_args(["--fake-audio"]))
    c.window.show()
    pump(qapp, 0.3)
    yield c
    c.quit()


def test_every_menu_and_tray_command_is_named_with_its_keys(window):
    from PySide6.QtGui import QKeySequence
    w = window.window
    menus = _norm(_text(_section("menus")))
    rows = _rows(_section("menus"))
    missing, wrong_keys = [], []

    def walk(menu, path):
        for a in menu.actions():
            if a.isSeparator():
                continue
            name = _norm(a.text())
            if a.menu() is not None:
                if name not in ("Open Recent",) and name not in menus:
                    missing.append(path + name)
                if name not in ("Open Recent", "Playback Speed"):
                    walk(a.menu(), path + name + " > ")
                continue
            if path.endswith("Playback Speed > "):
                assert name.rstrip("%") in menus, name               # "50%, 75%, …" in the Playback Speed row
                continue
            if not name or name not in menus:
                missing.append(path + name)
                continue
            keys = a.shortcut().toString(QKeySequence.PortableText)
            keys = keys.replace("Return", "Enter").replace("PgDown", "PgDn")    # as printed on keyboards
            if keys:
                row = [k for n, k in rows if name in n]
                if not row or not any(keys.replace(" ", "") in k for k in row):
                    wrong_keys.append(f"{path}{name}: {keys} not in {row}")
    for a in w.menuBar().actions():
        walk(a.menu(), _norm(a.text()) + " > ")
    assert not missing, f"menu commands not in the help's Menus section: {missing}"
    assert not wrong_keys, wrong_keys
    tray = _norm(_text(HELP.split('<h3 id="tray">')[1].split("</p>")[0]))
    for a in w.tray.contextMenu().actions():
        if not a.isSeparator():
            assert _norm(a.text()) in tray, a.text()


def test_schedule_and_other_windows_are_described():
    from vrp.core import naming, scheduler
    sched = _norm(_text(_section("schedule")))
    fields = ["Name", "Start", "Duration", "End time", "Repeat", "Vox", "Input device", "Format", "File names",
              "Take over: finish a manual recording and start this one", "Enabled", "Use current setting",
              "Off (record continuously)", "Use current input device", "Use current format", "Add", "Edit",
              "Duplicate", "Enable / Disable", "Delete", "Record for (h:mm:ss)", "Start"]
    fields += list(scheduler.REPEATS.values()) + scheduler.DAY_NAMES[:1] + scheduler.DAY_NAMES[-1:]
    assert not [f for f in fields if _norm(f) not in sched]
    flat = _text(HELP)
    assert not [t for t in naming.TOKENS if t not in flat]
    other = _norm(_text(_section("windows")))
    for b in ("Add", "Remove", "Up", "Down", "Save as", "Browse", "Join", "Recover selected", "Leave as is",
              "Ask me later", "Heard as", "Write as"):
        assert b in other, b
    lic = _text(_section("licence"))
    assert "Open Program Folder" in lic and "Check Again" in lic
    opts = _text(_section("options"))
    for b in ("Export", "Import", "Restore defaults", "OK", "Apply", "Cancel"):
        assert b in opts, b


def test_transcript_panel_and_caption_bar_buttons_are_described(window):
    from vrp.ui.transcript_panel import PAUSE_TEXT, RESUME_TEXT
    tr = _norm(_text(_section("transcript")))
    p = window.window.transcript_panel
    for b in (p.bookmark_btn, p.off_btn, p.sot_btn, p.on_btn):
        assert _norm(b.text()) in tr, b.text()
    assert PAUSE_TEXT in tr and RESUME_TEXT in tr
    for label in ("A-", "A+", "Keep on top"):
        assert _norm(label) in tr, label
