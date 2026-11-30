"""Every menu command and every button of the main window, in every state, with every dialog answered both ways.

Regression for 1.1.4: Control > Timed Recording, then Cancel, showed "Something went wrong: 'TimedDialog' object has
no attribute 'Accepted'". The tests opened dialogs directly, but no test ran a menu command that opens a dialog and
then answered that dialog, so the code after the dialog never ran.

This sweep triggers each enabled menu command (menu bar, sub-menus and the tray menu) and each enabled button of the
main window in six states: no file, a file open with a selection, a file just edited (Undo available), playing,
recording, and a file open with the live transcript turned on. Every dialog a command opens is answered first with Cancel (or No, or Close) and then with OK (or Yes,
Start, Join, Append), and the test fails on any unhandled exception. Commands that would leave the test machine
(the file manager, the web browser, another program, the Windows start-up list) and Exit are replaced by recorders.

With VRP_MENU_REPORT=<file> it also writes the coverage table: which command ran in which state, which dialogs it
opened, and which commands were never enabled.
"""
import json
import os
import subprocess
import sys
import time
import types

import pytest

from conftest import pump, wait_for

STATES = ("no file", "file open", "file edited", "playing", "recording", "transcript on", "recording, transcript on")


@pytest.fixture
def ctl(qapp, tmp_path, monkeypatch):
    """The real window with a fake sound card and, for the live transcript, the tests' stand-in speech engine."""
    import vrp.app as A
    from fake_speech import InProcWorker
    from vrp.core.engine import Engine
    from vrp.settings import Settings
    from vrp.transcribe.pack import PackStatus
    ok_pack = PackStatus(True, "", "/pack", "m", "t", "v", "1.1.0", "SenseVoiceSmall int8", [])
    monkeypatch.setattr(Engine, "lt_pack_status", lambda self, refresh=False: ok_pack)
    s = Settings()
    s.update({"rec.folder": str(tmp_path / "rec"), "general.first_run_done": True, "vox.enabled": False})
    args = A._gui_args(["--fake-audio"])
    c = A.AppController(qapp, args)
    c.engine.transcriber.worker_factory = InProcWorker
    c.backend.realtime = 8.0
    c.window.show()
    real_quit = c.quit
    yield c
    c.quit = real_quit
    c.quit()


def _wav(path, seconds=2.0, freq=440.0):
    import numpy as np
    import soundfile as sf
    t = np.arange(int(48000 * seconds)) / 48000.0
    sf.write(path, (0.3 * np.sin(2 * np.pi * freq * t)).astype("float32"), 48000, subtype="PCM_16")
    return path


class Answerer:
    """Answers whatever dialog is open, as a person would: Cancel in one pass, OK in the other."""

    def __init__(self, qapp):
        from PySide6.QtCore import QTimer
        self.qapp = qapp
        self.mode = "cancel"
        self.seen = []                      # (dialog class, title, answer)
        self._ok_tries = {}
        self._busy = {}
        self.timer = QTimer()
        self.timer.setInterval(15)
        self.timer.timeout.connect(self.answer)
        self.timer.start()

    def stop(self):
        self.timer.stop()

    def answer(self):
        from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QMessageBox, QProgressDialog
        w = QApplication.activeModalWidget()
        if w is None or not w.isVisible() or isinstance(w, QProgressDialog):
            return
        if id(w) in self._busy:
            return                              # its answer is already on the way
        name = type(w).__name__
        if isinstance(w, QMessageBox):
            btn = self._box_button(w)
            self.seen.append((name, w.windowTitle(), btn.text().replace("&", "")))
            self._later(w, btn.click)
            return
        if not isinstance(w, QDialog):
            return
        ok = None
        for bb in w.findChildren(QDialogButtonBox):
            for b in bb.buttons():
                if bb.buttonRole(b) in (QDialogButtonBox.AcceptRole, QDialogButtonBox.YesRole) and b.isEnabled():
                    ok = ok or b
        tries = self._ok_tries.get(id(w), 0)
        if self.mode == "ok" and ok is not None and tries < 2:
            self._fill(w)
            self._ok_tries[id(w)] = tries + 1
            self.seen.append((name, w.windowTitle(), ok.text().replace("&", "")))
            self._later(w, ok.click)
        else:
            self.seen.append((name, w.windowTitle(), "Cancel/Close"))
            self._later(w, w.reject)

    def _later(self, dialog, fn):
        """Answer after this timer call returns: a dialog that opens another one (OK in Options, then a message)
        runs a nested event loop, and Qt does not call a timer's slot again while that slot is still running.
        The dialog counts as answered until the answer has finished, so it is never answered twice."""
        from PySide6.QtCore import QTimer
        self._busy[id(dialog)] = dialog

        def go():
            try:
                fn()
            except RuntimeError:                # the dialog closed itself meanwhile
                pass
            finally:
                self._busy.pop(id(dialog), None)
        QTimer.singleShot(0, go)

    def _box_button(self, box):
        from PySide6.QtWidgets import QMessageBox
        role = box.buttonRole
        buttons = box.buttons()
        if self.mode == "ok":
            for want in (QMessageBox.YesRole, QMessageBox.AcceptRole):
                for b in buttons:
                    if role(b) == want:
                        return b
        else:
            for want in (QMessageBox.RejectRole, QMessageBox.NoRole):
                for b in buttons:
                    if role(b) == want:
                        return b
            if box.escapeButton() is not None:
                return box.escapeButton()
        return box.defaultButton() or buttons[0]

    @staticmethod
    def _fill(dialog):
        """Valid input where OK needs it, entered the way a person would."""
        from PySide6.QtWidgets import QPushButton
        if type(dialog).__name__ == "JoinDialog" and dialog.list.count() < 2:
            next(b for b in dialog.findChildren(QPushButton) if b.text() == "Add…").click()


class Sweep:
    def __init__(self, qapp, ctl, tmp_path, monkeypatch):
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtWidgets import QFileDialog, QInputDialog

        from vrp import winutil
        from vrp.ui import main_window
        self.qapp, self.c, self.w, self.e = qapp, ctl, ctl.window, ctl.engine
        self.tmp = tmp_path
        self.src = [_wav(str(tmp_path / f"source{i}.wav"), 2.0, 330.0 + 110 * i) for i in (1, 2)]
        self.errors = []
        self.left_machine = []
        self.n = 0
        self.answers = Answerer(qapp)
        ans = self.answers
        self.last = "(start)"
        self.settings0 = ctl.settings.snapshot()        # put back before each command: toggles must not pile up

        def hook(t, v, tb):
            self.errors.append(f"{t.__name__}: {v}")
        monkeypatch.setattr(sys, "excepthook", hook)

        def outside(what):
            return lambda *a, **k: self.left_machine.append(what) or True
        monkeypatch.setattr(QDesktopServices, "openUrl", outside("web browser"))
        monkeypatch.setattr(winutil, "open_folder", outside("file manager"))
        monkeypatch.setattr(winutil, "set_run_at_login", outside("start-up list"))
        # Only the main window's own launches (Open in Secure Offline Transcriber); other code keeps the real
        # subprocess module.
        fake_sub = types.SimpleNamespace(Popen=outside("another program"), DEVNULL=subprocess.DEVNULL)
        monkeypatch.setattr(main_window, "subprocess", fake_sub)
        self.quit_calls = 0

        def quit_():
            self.quit_calls += 1
        ctl.quit = quit_

        def new_path(ext):
            self.n += 1
            return str(tmp_path / "out" / f"out{self.n}{ext}")
        os.makedirs(tmp_path / "out", exist_ok=True)
        ok = lambda: ans.mode == "ok"                                                  # noqa: E731
        def open_one(*a, **k):
            if not ok():
                return "", ""
            self.n += 1
            return _wav(str(tmp_path / f"opened{self.n}.wav"), 2.0), ""      # a fresh file: Delete File may
        monkeypatch.setattr(QFileDialog, "getOpenFileName", open_one)       # have removed the last one
        monkeypatch.setattr(QFileDialog, "getOpenFileNames",
                            lambda *a, **k: (list(self.src), "") if ok() else ([], ""))
        # A different format from the recording, so Save Copy As and Extract both ask for the new format.
        monkeypatch.setattr(QFileDialog, "getSaveFileName",
                            lambda *a, **k: (new_path(".flac"), "FLAC (*.flac)") if ok() else ("", ""))

        def folder(*a, **k):
            if not ok():
                return ""
            d = new_path("")
            os.makedirs(d, exist_ok=True)
            return d
        monkeypatch.setattr(QFileDialog, "getExistingDirectory", folder)
        monkeypatch.setattr(QInputDialog, "getText",
                            lambda *a, **k: (f"renamed{self.n + 1}", True) if ok() else ("", False))

    # ------------------------------------------------------------------ states
    def settle(self, timeout=15.0):
        from PySide6.QtWidgets import QApplication
        pump(self.qapp, 0.03)
        assert wait_for(self.qapp, lambda: not self.e.busy and QApplication.activeModalWidget() is None, timeout), \
            "still busy or a dialog is still open"

    def close_extra_windows(self):
        from PySide6.QtWidgets import QApplication, QDialog
        for top in QApplication.topLevelWidgets():
            if isinstance(top, QDialog) and top.isVisible():
                top.reject()
        self.w.exiting = False
        if not self.w.isVisible():
            self.w.show_window()
        self.settle()

    def to_state(self, state):
        from vrp.core.engine import CAPTURE, PLAYBACK, State
        e = self.e
        self.answers.mode = "cancel"
        if e.state in CAPTURE or e.state in PLAYBACK:
            e.stop()
            assert wait_for(self.qapp, lambda: e.state in (State.STOPPED, State.IDLE), 10), \
                f"could not stop ({e.state.value}) after {self.last}"
        self.settle()
        self.c.settings.update(self.settings0)
        lt = state.endswith("transcript on")
        if lt:                                # the View layouts and the caption bar need the live transcript on
            self.c.settings.set("lt.enabled", True)
        self.settle()
        if state == "transcript on":
            # A recording made with the live transcript: its transcript exists and its audio is kept for checking.
            f = e.file
            if f is None or not os.path.exists(os.path.splitext(f.path)[0] + ".txt") or \
                    not e.kept_for_checking(f.path):
                e.close_file()
                self.settle()
                e.record()
                assert wait_for(self.qapp, lambda: e.state == State.RECORDING and e.lt_active, 10), \
                    f"could not start recording with the transcript after {self.last}"
                assert wait_for(self.qapp, lambda: any(x.kind == "text" for x in e.transcriber.entries), 10)
                e.stop()
                assert wait_for(self.qapp, lambda: e.state == State.STOPPED and e.file is not None and
                                os.path.exists(os.path.splitext(e.file.path)[0] + ".txt"), 10)
                self.settle()
            pump(self.qapp, 0.05)
            return
        if state == "no file":
            if e.file is not None:
                e.close_file()
            self.settle()
            return
        if state.startswith("recording"):
            e.close_file()
            self.settle()
            e.record()
            assert wait_for(self.qapp, lambda: e.state == State.RECORDING and (e.lt_active or not lt), 10), \
                f"could not start recording ({e.state.value}) after {self.last}"
            pump(self.qapp, 0.2)
            return
        # Edits shorten the file; the fake sound card plays 8 times faster than real time, so playing needs a
        # longer file to still be playing when the command runs.
        need = 10 if state == "playing" else 1
        if e.file is None or not os.path.exists(e.file.path) or e.file.frames < need * e.file.rate:
            e.open_file(_wav(str(self.tmp / f"take{self.n}.wav"), 20.0 if state == "playing" else 3.0))
            self.n += 1
            self.settle()
            assert e.file is not None
        if state == "file edited" and not e.can_undo():
            e.set_selection(0, e.file.frames // 10)
            e.edit_delete()
            self.settle()
        f = e.file
        e.set_selection(f.frames // 5, f.frames // 2)
        e.seek(f.frames // 3)
        if state == "playing":
            e.play_pause()
            assert wait_for(self.qapp, lambda: e.state == State.PLAYING, 10), \
                f"could not play ({e.state.value}) after {self.last}"
        pump(self.qapp, 0.05)

    # ------------------------------------------------------------------ commands
    def commands(self):
        """(where, label, QAction or QAbstractButton) for every menu command and main-window button."""
        from PySide6.QtWidgets import QAbstractButton, QMenu
        out = []

        def walk(menu, where):
            menu.aboutToShow.emit()                       # Open Recent fills itself here
            for a in menu.actions():
                if a.isSeparator():
                    continue
                if a.menu() is not None:
                    walk(a.menu(), where + " > " + a.text().replace("&", ""))
                else:
                    out.append((where, a.text().replace("&", "").split("\t")[0], a))
        for a in self.w.menuBar().actions():
            if a.menu() is not None:
                walk(a.menu(), a.text().replace("&", ""))
        walk(self.w.tray.contextMenu(), "Tray")
        seen = set()
        for b in self.w.findChildren(QAbstractButton):
            if b.isVisible() and id(b) not in seen and not isinstance(b.parent(), QMenu) and \
                    type(b).__name__ != "QCheckBox":
                seen.add(id(b))
                label = b.text().replace("&", "") or b.accessibleName() or b.toolTip().split("(")[0].strip() \
                    or b.objectName()
                out.append(("Button", label, b))
        return out

    def run(self, item, mode):
        from PySide6.QtWidgets import QAbstractButton
        where, label, obj = item
        self.answers.mode = mode
        self.last = f"{where} > {label} ({mode})"
        progress = os.environ.get("VRP_MENU_PROGRESS")
        if progress:
            with open(progress, "a", encoding="utf-8") as fh:
                fh.write(f"{time.strftime('%H:%M:%S')} [{self.e.state.value}] {self.last}\n")
        before = len(self.answers.seen)
        errors = len(self.errors)
        if isinstance(obj, QAbstractButton):
            obj.click()
        else:
            obj.trigger()
        self.settle()
        self.close_extra_windows()
        dialogs = self.answers.seen[before:]
        return self.errors[errors:], dialogs


def test_every_command_in_every_state_with_every_answer(qapp, ctl, tmp_path, monkeypatch):
    sw = Sweep(qapp, ctl, tmp_path, monkeypatch)
    table = {}                       # "where > label" -> {state: "disabled" | "ran" | "ran, dialogs"}
    failures = []
    try:
        for state in STATES:
            sw.to_state(state)
            for item in sw.commands():
                where, label, obj = item
                key = f"{where} > {label}"
                only = os.environ.get("VRP_MENU_ONLY")          # for a quick run of some commands only
                if only and only not in key:
                    continue
                row = table.setdefault(key, {})
                sw.to_state(state)
                # The command list is read again in each state: Open Recent and the button labels change.
                if not obj.isEnabled():
                    row.setdefault(state, "disabled")
                    continue
                cell = []
                for mode in ("cancel", "ok"):
                    if mode == "ok":
                        sw.to_state(state)
                        if not obj.isEnabled():
                            break
                    errs, dialogs = sw.run(item, mode)
                    if errs:
                        failures.append(f"{key} [{state}, {mode}]: {'; '.join(errs)}")
                    cell += [f"{d[1] or d[0]}: {d[2]}" for d in dialogs]
                row[state] = "ran" + (" (" + "; ".join(dict.fromkeys(cell)) + ")" if cell else "")
    finally:
        sw.answers.stop()
    report = os.environ.get("VRP_MENU_REPORT")
    if report:
        with open(report, "w", encoding="utf-8") as fh:
            json.dump({"states": STATES, "table": table, "left_machine": sorted(set(sw.left_machine)),
                       "exit_calls": sw.quit_calls}, fh, indent=1, ensure_ascii=False)
    assert not failures, "\n".join(failures)
    if os.environ.get("VRP_MENU_ONLY"):
        return
    never = [k for k, row in table.items() if not any(v.startswith("ran") for v in row.values())]
    # Commands that need something the sweep does not set up, with the test that covers them instead.
    expected_never = {
        "File > Open Recent > (none)",                            # a placeholder, never enabled
    }
    assert set(never) <= expected_never, f"never enabled in any state: {sorted(set(never) - expected_never)}"
    assert sw.quit_calls >= 1                                     # Exit was reached and answered


def test_timed_recording_cancel_does_nothing_and_start_records(qapp, ctl, tmp_path, monkeypatch):
    """The 1.1.4 report itself: Cancel must close quietly; Start must record for the time set."""
    from vrp.core.engine import State
    sw = Sweep(qapp, ctl, tmp_path, monkeypatch)
    try:
        timed = sw.w.actions_by_key["timed"]
        sw.to_state("no file")
        errs, dialogs = sw.run(("Control", "Timed Recording", timed), "cancel")
        assert errs == [] and dialogs == [("TimedDialog", "Timed Recording", "Cancel/Close")]
        assert ctl.engine.state != State.RECORDING
        called = []
        monkeypatch.setattr(ctl.engine, "timed_record", lambda s: called.append(s))
        errs, dialogs = sw.run(("Control", "Timed Recording", timed), "ok")
        assert errs == [] and dialogs == [("TimedDialog", "Timed Recording", "Start")]
        assert called == [3600]
    finally:
        sw.answers.stop()


@pytest.mark.parametrize("key,state", [("savecopy", "file open"), ("extract", "file open"), ("join", "no file")])
def test_dialog_commands_cancel_quietly_and_ok_writes_the_file(qapp, ctl, tmp_path, monkeypatch, key, state):
    """The three other commands that checked the dialog's answer the same way as Timed Recording."""
    sw = Sweep(qapp, ctl, tmp_path, monkeypatch)
    try:
        act = sw.w.actions_by_key[key]
        sw.to_state(state)
        errs, _ = sw.run(("menu", key, act), "cancel")
        assert errs == [] and not os.listdir(tmp_path / "out")
        sw.to_state(state)
        errs, dialogs = sw.run(("menu", key, act), "ok")
        assert errs == [], errs
        # Join saves next to the first file (its suggested name); the others save where the file dialog said.
        folder = tmp_path if key == "join" else tmp_path / "out"
        written = [f for f in os.listdir(folder) if (key != "join" or "_joined" in f) and
                   os.path.getsize(folder / f) > 0]
        assert written, dialogs
    finally:
        sw.answers.stop()


def _instance_enum_reads(source: str) -> list[tuple[int, str]]:
    """(line, "d.Accepted") wherever a capitalised name is read from a variable that holds a Qt object or one of
    our dialogs made in the same function (d = TimedDialog(self) ... d.Accepted)."""
    import ast
    out = []
    for fn in ast.walk(ast.parse(source)):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        made = set()
        for node in ast.walk(fn):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                f = node.value.func
                name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
                if name.startswith("Q") or name.endswith(("Dialog", "Box")):
                    made |= {t.id for t in node.targets if isinstance(t, ast.Name)}
        out += [(node.lineno, f"{node.value.id}.{node.attr}") for node in ast.walk(fn)
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in made
                and node.attr[:1].isupper()]
    return out


def test_no_dialog_result_is_read_from_the_dialog_object():
    """PySide6 6.12 has QDialog.Accepted on the class but not on a dialog object: d.Accepted raises AttributeError.
    Read such names from the class instead (QDialog.DialogCode.Accepted)."""
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    bad = [f"{p.relative_to(root)}:{line} {what}" for p in (root / "vrp").rglob("*.py")
           for line, what in _instance_enum_reads(p.read_text(encoding="utf-8"))]
    assert not bad, bad
    # The check itself finds the 1.1.4 mistake.
    assert _instance_enum_reads("def f(self):\n    d = TimedDialog(self)\n    if d.exec() == d.Accepted:\n"
                                "        pass\n") == [(3, "d.Accepted")]


@pytest.mark.parametrize("recording", [False, True])
def test_options_ok_without_changes_changes_nothing(qapp, ctl, monkeypatch, recording):
    """Found by the sweep (1.1.5): OK in Options while recording always said "The device change applies when the
    recording stops", because the default driver ("" in the settings) was read back as its name."""
    from PySide6.QtWidgets import QMessageBox

    from vrp.core.engine import State
    from vrp.ui.options_dialog import OptionsDialog
    said = []
    for name in ("information", "warning", "question"):
        monkeypatch.setattr(QMessageBox, name, lambda *a, **k: said.append(a[1:3]) or QMessageBox.Ok)
    pump(qapp, 0.2)                        # the start-up checks run first, as in the app
    if recording:
        ctl.engine.record()
        assert wait_for(qapp, lambda: ctl.engine.state == State.RECORDING, 10)
    before = ctl.settings.snapshot()
    d = OptionsDialog(ctl.settings, ctl.engine, ctl.hotkeys, ctl.ext, ctl.backend, None, ctl.window)
    changed = {k: (v, before.get(k)) for k, v in d.values().items() if v != ctl.settings.get(k)}
    assert d.apply()
    d.done(0)
    after = ctl.settings.snapshot()
    if recording:
        ctl.engine.stop()
        wait_for(qapp, lambda: not ctl.engine.capturing, 10)
    assert changed == {} and said == []
    assert {k for k in after if after[k] != before.get(k)} == set()


def test_split_and_stop_follow_the_position_while_stopped(qapp, ctl, tmp_path):
    """Found by the sweep (1.1.5): after clicking the position bar of a stopped file, Split at Position and the Stop
    button stayed greyed out, because they were set only when the state, file or selection changed."""
    e, w = ctl.engine, ctl.window
    pump(qapp, 0.2)
    e.open_file(_wav(str(tmp_path / "a.wav"), 3.0))
    pump(qapp, 0.2)
    assert not w.actions_by_key["split"].isEnabled() and not w.buttons["stop"].isEnabled()    # at the start
    e.seek(e.file.frames // 2)
    pump(qapp, 0.2)
    assert w.actions_by_key["split"].isEnabled() and w.buttons["stop"].isEnabled()
    e.seek(0)
    pump(qapp, 0.2)
    assert not w.actions_by_key["split"].isEnabled() and not w.buttons["stop"].isEnabled()
