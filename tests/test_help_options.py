"""The help explains every setting (1.1.6).

Until 1.1.5 the help described features topic by topic and had no settings reference: of the 119 settings in
Options, 23 were fully explained and 48 were not mentioned at all, and Sound devices and External devices had one
line and one paragraph. Nothing checked the help against the dialog, so it could not notice. These tests open the
real Options dialog and check its fields against the Options reference in the help: every setting has a row; every
choice of every drop-down list, every number range and every default is in that row; every row says what the
setting does; the pedal columns, actions and hot-key defaults match the program; and every link in the help leads
somewhere. (The same method as Secure Offline Transcriber's help test.)
"""
import html
import json
import os
import re

import pytest

from vrp import __version__
from vrp.settings import HOTKEY_ACTIONS, SCHEMA

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HELP = open(os.path.join(ROOT, "docs", "HELP.html"), encoding="utf-8").read()


def text(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s))).strip()


ROWS = {}
for _m in re.finditer(r'<tr id="set-([^"]+)">(.*?)</tr>', HELP, re.S):
    _cells = re.findall(r"<td[^>]*>(.*?)</td>", _m.group(2), re.S)
    ROWS[_m.group(1)] = {"label": text(_cells[0]), "values": text(_cells[1]), "effect": text(_cells[2]),
                         "bold": [text(b) for b in re.findall(r"<strong>(.*?)</strong>", _cells[1], re.S)]}

ALIASES = {"fmt.layout": "fmt.channels", "rec.src_system": "rec.src_mic"}   # two settings, one field
DYNAMIC_LISTS = {"dev.host_api", "dev.input", "dev.output", "dev.input_channels"}   # the PC's own devices


@pytest.fixture(scope="module")
def dialog(qapp):
    from vrp.core.audio_backend import FakeBackend
    from vrp.core.engine import Engine
    from vrp.inputs.external import ExternalManager
    from vrp.inputs.hotkeys import HotkeyManager
    from vrp.settings import Settings
    from vrp.ui.options_dialog import OptionsDialog
    e = Engine(Settings(), FakeBackend())
    d = OptionsDialog(e.settings, e, HotkeyManager(), ExternalManager(), e.backend, None, None)
    yield d
    d.close()
    e.shutdown()


def _snapshot(d) -> dict:
    return {k: json.dumps(v, sort_keys=True, default=str) for k, v in d.values().items()}


def _fields(d) -> list:
    """Every field of the dialog with the settings it writes, found by changing the field."""
    from PySide6.QtWidgets import QAbstractSpinBox, QCheckBox, QComboBox, QDoubleSpinBox, QLineEdit, QSlider, \
        QSpinBox, QWidget
    out = []
    for i in range(d.tabs.count()):
        for w in d.tabs.widget(i).findChildren(QWidget):
            base = _snapshot(d)
            if isinstance(w, QComboBox) and w.count() > 1:
                j = w.currentIndex()
                w.setCurrentIndex((j + 1) % w.count())
                after = _snapshot(d)
                w.setCurrentIndex(j)
                kind, info = "list", [w.itemText(k) for k in range(w.count())]
            elif isinstance(w, (QSpinBox, QDoubleSpinBox, QSlider)):
                v = w.value()
                w.setValue(w.maximum() if v != w.maximum() else w.minimum())
                after = _snapshot(d)
                w.setValue(v)
                special = w.specialValueText() if isinstance(w, QAbstractSpinBox) else ""
                kind, info = "number", (w.minimum(), w.maximum(), special, w.singleStep())
            elif isinstance(w, QCheckBox):
                w.setChecked(not w.isChecked())
                after = _snapshot(d)
                w.setChecked(not w.isChecked())
                kind, info = "tick", w.text()
            elif isinstance(w, QLineEdit) and not isinstance(w.parentWidget(), QAbstractSpinBox):
                t = w.text()
                w.setText(t + "x")
                after = _snapshot(d)
                w.setText(t)
                kind, info = "text", None
            else:
                continue
            for key in (k for k in after if after[k] != base.get(k)):
                out.append((ALIASES.get(key, key), kind, info))
    return out


def _num(s: str) -> list[float]:
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", s.replace("−", "-").replace(",", ""))]


def _covered(item: str, values: str) -> bool:
    core = re.sub(r"\s*\(.*?\)\s*", " ", item).strip()
    flat = re.sub(r"\s*\(.*?\)\s*", " ", values).lower()
    if core.lower() in flat or item.lower() in values.lower():
        return True
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(kbit/s|kHz|ms|s|%)?", core)
    if m:                          # "64 kbit/s" is covered by "8–160 kbit/s", "11.025 kHz" by "8, 11.025, 12 kHz"
        n = float(m.group(1))
        if any(abs(n - x) < 1e-9 for x in _num(values)):
            return True
        for lo, hi in re.findall(r"(\d+(?:\.\d+)?)\s*[–-]\s*(\d+(?:\.\d+)?)", values.replace(",", "")):
            if float(lo) <= n <= float(hi):
                return True
    return False


def test_every_setting_has_a_help_row(dialog):
    keys = {ALIASES.get(k, k) for k in dialog.values()}
    missing = sorted(k for k in keys if k not in ROWS)
    assert len(keys) > 90 and not missing, missing


def test_every_choice_range_and_default_is_in_the_help(dialog):
    fields = _fields(dialog)
    problems = []
    for key, kind, info in fields:
        row = ROWS.get(key)
        if row is None:
            problems.append(f"{key}: no help row")
            continue
        values = row["values"]
        if kind == "list" and key not in DYNAMIC_LISTS and key != "hotkeys.bindings":
            for item in info:
                if not _covered(item, values):
                    problems.append(f"{key}: choice {item!r} not in {values!r}")
        if kind == "list" and key == "hotkeys.bindings":
            for item in info:                                   # the Scope list of each action
                if item not in values:
                    problems.append(f"{key}: scope {item!r} not in {values!r}")
        if kind == "number":
            lo, hi, special, step = info
            nums = _num(values)
            want_lo = lo if not special else lo + step
            if not any(abs(n - hi) < 1e-9 for n in nums):
                problems.append(f"{key}: maximum {hi} not in {values!r}")
            if not any(abs(n - want_lo) < 1e-9 for n in nums):
                problems.append(f"{key}: minimum {want_lo} not in {values!r}")
            if special and special not in values:
                problems.append(f"{key}: {special!r} not in {values!r}")
        spec = SCHEMA.get(key)
        if spec is None or not row["bold"]:
            continue
        d, bold = spec.default, row["bold"][0]
        if isinstance(d, bool) and kind == "tick":
            if bold.lower() != ("on" if d else "off"):
                problems.append(f"{key}: default {d} but help says {bold!r}")
        elif isinstance(d, (int, float)) and not isinstance(d, bool) and kind == "number":
            n = _num(bold)
            if (n and abs(n[0] - float(d)) > 1e-9) or (not n and d != 0):
                problems.append(f"{key}: default {d} but help says {bold!r}")
    assert len(fields) > 100 and not problems, problems


def test_list_defaults_are_marked(dialog):
    """The bold choice of every drop-down list is the one a new installation has."""
    from PySide6.QtWidgets import QComboBox
    from vrp.settings import Settings
    fresh = Settings()
    problems = []
    for key, getter in dialog.getters.items():
        row = ROWS.get(ALIASES.get(key, key))
        if row is None or not row["bold"] or key in DYNAMIC_LISTS:
            continue
        spec = SCHEMA.get(key)
        if spec is None or not getattr(spec, "choices", None):
            continue
        d = fresh.get(key)
        for w in dialog.findChildren(QComboBox):
            if w.findData(d) >= 0 and dialog.getters.get(key) and w.currentData() == getter():
                label = re.sub(r"\s*\(.*?\)\s*", " ", w.itemText(w.findData(d))).strip().lower()
                if all(label not in re.sub(r"\s*\(.*?\)\s*", " ", b).lower() for b in row["bold"]):
                    problems.append(f"{key}: default {label!r} not bold in {row['values']!r}")
                break
    assert not problems, problems


def test_pedal_columns_actions_and_outputs_are_in_the_help():
    from vrp.inputs import external
    from vrp.ui.options_dialog import ACTION_CHOICES
    flat = text(HELP)
    for label in external.TRIGGERS.values():
        assert label in flat, label
    for label in external.OUTPUT_STATES.values():
        assert label in ROWS["ext.outputs"]["values"], label
    for line in external.SERIAL_OUTPUTS + list(external.SERIAL_INPUTS):
        assert line in flat, line
    for name in external.BUILTIN_PROFILES:
        assert name in ROWS["ext.profiles"]["effect"], name
    hotkey_labels = {label for _a, label, _k in HOTKEY_ACTIONS}
    for _a, label in ACTION_CHOICES:
        if label not in hotkey_labels:                     # the two that only pedals have
            assert label in flat, label
    for gone in ("Show / hide main window", "Suspend / resume all hot-keys"):
        assert gone not in {lab for _a, lab in ACTION_CHOICES}
        assert f"except {gone}" in flat or gone in flat


def test_hotkey_actions_table_matches_the_defaults():
    table = HELP[HELP.index("The actions, with their default keys"):]
    table = table[:table.index("</table>")]
    cells = [text(c) for c in re.findall(r"<td>(.*?)</td>", table, re.S)]
    pairs = dict(zip(cells[0::2], cells[1::2]))
    assert len(pairs) == len(HOTKEY_ACTIONS)
    for _a, label, keys in HOTKEY_ACTIONS:
        assert pairs.get(label) == (keys or "—"), (label, pairs.get(label), keys)


def test_every_row_says_what_the_setting_does():
    short = {k: r["effect"] for k, r in ROWS.items() if len(r["effect"].split()) < 8}
    assert len(ROWS) > 100 and not short, short


def test_complex_settings_have_examples():
    """Hardware, files written or deleted, privacy, and settings that work together get a worked example."""
    for start, end in (("opt-recording", "opt-format"), ("opt-format", "opt-vox"), ("opt-vox", "opt-playback"),
                       ("opt-hotkeys", "opt-external"), ("opt-external", "opt-devices"),
                       ("opt-devices", "opt-transcript"), ("opt-transcript", "opt-advanced")):
        part = HELP[HELP.index(f'id="{start}"'):HELP.index(f'id="{end}"')]
        assert part.count('class="case"') >= 1, start
    assert HELP[HELP.index('id="opt-external"'):HELP.index('id="opt-devices"')].count('class="case"') >= 3
    assert HELP[HELP.index('id="opt-devices"'):HELP.index('id="opt-transcript"')].count('class="case"') >= 3


def test_help_names_the_current_version_and_the_tabs_as_named():
    assert f"<h1>Voice Recorder Pro {__version__}</h1>" in HELP
    assert not re.search(r"Voice Recorder Pro \(\d+\.\d+\.\d+\)", HELP)       # a title-bar example goes stale
    for wrong in ("Options &gt; External Devices", "Options &gt; Sound Devices"):   # the tabs say "devices"
        assert wrong not in HELP, wrong                                    # (menu commands keep Title Case)
    assert "vrp.exe" not in HELP and "VoiceRecorderPro.exe" not in HELP      # the portable package has vrp.bat


def test_program_messages_name_the_tabs_as_named():
    root = os.path.join(ROOT, "vrp")
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            if f.endswith(".py"):
                src = open(os.path.join(dirpath, f), encoding="utf-8").read()
                for wrong in ("Options > External Devices", "Options > Sound Devices"):
                    assert wrong not in src, (f, wrong)


def test_every_link_in_the_help_leads_somewhere():
    ids = set(re.findall(r'id="([^"]+)"', HELP))
    links = set(re.findall(r'href="#([^"]+)"', HELP))
    assert links and not (links - ids), sorted(links - ids)


def test_the_run_after_example_works_as_shown(dialog):
    """The example in Options is the one the help explains: copy is built into the command prompt."""
    from PySide6.QtWidgets import QLineEdit
    shown = [w.placeholderText() for w in dialog.findChildren(QLineEdit) if "{path}" in w.placeholderText()]
    assert shown and shown[0].startswith("e.g. cmd /c copy {path}")
    assert 'cmd /c copy {path} "D:\\Archive"' in text(HELP)
