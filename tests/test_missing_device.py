"""A recording whose device is not connected (1.1.6).

Regression for a defect found while checking the help against every setting: Options > Sound devices > "If the
device is missing, wait for it" was read by nothing, and a recording whose chosen device was not connected did not
start at all ("No input device"), also when Windows had another microphone. A scheduled recording from a USB
microphone that was plugged in late was lost. Now, as the specification asks: the chosen device missing and waiting
off -> record from the system default and say so; waiting on -> look for the device every 10 s and start when it is
connected, with Stop to cancel and a schedule's end still kept. Also here: exclusive mode refused (the shared-mode
fallback is now reported) and a "Run after each file" command that cannot start (now reported, not only logged).

Why the tests missed them: the fake sound backend had one device that was always there, so no test could take a
device away at the start, and no test read dev.wait or rec.after_command.
"""
import os
import types
from datetime import datetime, timedelta

import pytest

from conftest import pump, wait_for
from vrp.core import scheduler
from vrp.core.audio_backend import DeviceInfo, FakeBackend, SoundDeviceBackend, tone_bursts
from vrp.core.engine import Engine, State

IDLE = (State.IDLE, State.STOPPED)     # not recording (no file open, or a file open)
from vrp.settings import Settings

USB = "USB Dictation Microphone"


@pytest.fixture
def make_engine(qapp, tmp_path):
    made = []

    def make(**settings):
        s = Settings()
        s.update({"rec.folder": str(tmp_path / "rec"), "rec.fallback_folder": str(tmp_path / "fb"),
                  "vox.enabled": False, "fmt.codec": "wav", **settings}, save=False)
        be = FakeBackend(tone_bursts(), realtime=8.0)
        e = Engine(s, be)
        e.WAIT_RETRY_S = 0.3                     # 10 s in the program
        e.start()
        e.notes, e.msgs = [], []
        e.notify.connect(lambda t, m: e.notes.append((t, m)))
        e.message.connect(lambda lvl, t, m: e.msgs.append((lvl, t, m)))
        made.append(e)
        return e, be
    yield make
    for e in made:
        e.shutdown()


def _titles(e):
    return [t for t, _m in e.notes]


def _stop(qapp, e):
    pump(qapp, 0.3)                          # some audio, so the file is kept
    e.stop()
    assert wait_for(qapp, lambda: e.state == State.STOPPED)


def test_missing_device_records_from_the_system_default_and_says_so(qapp, make_engine):
    e, _be = make_engine(**{"dev.input": USB})
    e.record()
    assert e.state == State.RECORDING
    assert e.recorder.device.name == "Fake Microphone"
    assert "Recording device not found" in _titles(e)
    assert any(USB in m and "system default" in m for _t, m in e.notes)
    assert e.waiting_for is None
    pump(qapp, 0.3)
    _stop(qapp, e)
    assert e.file.frames > 0


def test_wait_for_the_device_and_start_when_it_is_plugged_in(qapp, make_engine):
    e, be = make_engine(**{"dev.input": USB, "dev.wait": True})
    e.record()
    assert e.state in IDLE and e.waiting_for == USB
    assert "Waiting for the recording device" in _titles(e)
    assert not e.msgs                                          # no error box: the recorder waits
    pump(qapp, 0.8)
    assert e.state in IDLE                                     # still not there
    be.extra_inputs.append(USB)                                # plugged in
    assert wait_for(qapp, lambda: e.state == State.RECORDING, 3)
    assert e.recorder.device.name == USB and e.waiting_for is None
    assert "Recording started" in _titles(e)
    pump(qapp, 0.3)
    _stop(qapp, e)


def test_record_while_waiting_looks_again_at_once(qapp, make_engine):
    e, be = make_engine(**{"dev.input": USB, "dev.wait": True})
    e.WAIT_RETRY_S = 60
    e.record()
    assert e.waiting_for == USB
    be.extra_inputs.append(USB)
    e.record()                                                 # does not wait for the next 60 s look
    assert e.state == State.RECORDING and e.recorder.device.name == USB
    _stop(qapp, e)


def test_stop_cancels_the_wait(qapp, make_engine):
    e, be = make_engine(**{"dev.input": USB, "dev.wait": True})
    e.record()
    assert e.waiting_for == USB
    e.stop()
    assert e.waiting_for is None
    be.extra_inputs.append(USB)
    pump(qapp, 1.0)
    assert e.state in IDLE


def test_stop_while_playing_stops_the_playback_first(qapp, make_engine):
    e, be = make_engine()
    e.record()
    _stop(qapp, e)                                            # a file to play
    e.settings.set("dev.input", USB, save=False)
    e.settings.set("dev.wait", True, save=False)
    e.WAIT_RETRY_S = 60
    e.play_pause()
    assert e.state == State.PLAYING
    e.record()                                                # stops the playback, then waits
    assert e.waiting_for == USB
    e.play_pause()
    assert e.state == State.PLAYING
    e.stop()                                                  # the first Stop is for the playback
    assert e.state == State.STOPPED and e.waiting_for == USB
    e.stop()                                                  # the second cancels the wait
    assert e.waiting_for is None


def test_waiting_also_when_there_is_no_device_at_all(qapp, make_engine):
    e, be = make_engine(**{"dev.wait": True})                 # System default
    be.no_inputs = True
    e.record()
    assert e.waiting_for == ""
    be.no_inputs = False
    assert wait_for(qapp, lambda: e.state == State.RECORDING, 3)
    assert e.recorder.device.name == "Fake Microphone"
    _stop(qapp, e)


def test_no_device_and_no_waiting_is_an_error_as_before(qapp, make_engine):
    e, be = make_engine()
    be.no_inputs = True
    e.record()
    assert e.state in IDLE and e.waiting_for is None
    assert e.msgs and e.msgs[0][1] == "No input device" and "Options > Sound devices" in e.msgs[0][2]


def _due(minutes_left: float, late_s: float = 0.0) -> scheduler.Due:
    now = datetime.now()
    return scheduler.Due(scheduler.Entry(name="Board meeting"), "k1", now - timedelta(seconds=late_s),
                         now + timedelta(minutes=minutes_left), late_s)


def test_a_schedule_waits_for_its_device_and_keeps_its_end(qapp, make_engine):
    e, be = make_engine(**{"dev.input": USB, "dev.wait": True})
    d = _due(minutes_left=30)
    e._start_schedule(d)
    assert e.waiting_for == USB and e._active_schedule is None
    be.extra_inputs.append(USB)
    assert wait_for(qapp, lambda: e.state == State.RECORDING, 3)
    assert e._active_schedule is d
    left = e.timed_remaining
    assert left is not None and 29 * 60 < left <= 30 * 60     # the schedule still ends at its own time
    _stop(qapp, e)


def test_a_schedule_stops_waiting_at_its_end(qapp, make_engine):
    e, _be = make_engine(**{"dev.input": USB, "dev.wait": True})
    e._start_schedule(_due(minutes_left=0.01))                # ends in under a second
    assert e.waiting_for == USB
    assert wait_for(qapp, lambda: e.waiting_for is None, 3)
    assert e.state in IDLE
    assert "Scheduled recording missed" in _titles(e)


def test_opening_the_device_before_a_schedule_is_quiet(qapp, make_engine):
    e, be = make_engine()
    be.no_inputs = True
    e.monitor(True, quiet=True)                               # 10 s before a schedule
    e.monitoring = False
    assert not e.msgs and not e.recorder.input_open


def test_exclusive_mode_refused_is_reported(qapp, make_engine):
    e, be = make_engine(**{"dev.exclusive": True})
    be.refuse_exclusive = True
    e.record()
    assert wait_for(qapp, lambda: any("refused exclusive mode" in m for _t, m in e.notes), 3)
    assert e.state == State.RECORDING                          # it records, in shared mode
    _stop(qapp, e)


def test_exclusive_mode_accepted_says_nothing(qapp, make_engine):
    e, _be = make_engine(**{"dev.exclusive": True})
    e.record()
    pump(qapp, 0.4)
    assert not any("exclusive" in m for _t, m in e.notes)
    _stop(qapp, e)


def test_real_backend_falls_back_to_shared_mode_and_flags_it():
    """The sounddevice backend: an exclusive stream that fails is opened again in shared mode."""
    opened = []

    class Stream:
        def __init__(self, **kw):
            if kw["extra_settings"].exclusive:
                raise RuntimeError("Device unavailable [PaErrorCode -9985]")
            opened.append(kw)

        def start(self):
            pass

    sd = types.SimpleNamespace(InputStream=Stream,
                               WasapiSettings=lambda exclusive, auto_convert=False:
                               types.SimpleNamespace(exclusive=exclusive))
    be = SoundDeviceBackend.__new__(SoundDeviceBackend)
    be.sd = sd
    dev = DeviceInfo(3, "Interface", "Windows WASAPI", 2, 0, 48000.0, False, False)
    be.open_input(dev, 48000, 1, 1024, "high", lambda *a: None, exclusive=True)
    assert be.exclusive_refused and len(opened) == 1
    be.open_input(dev, 48000, 1, 1024, "high", lambda *a: None, exclusive=False)
    assert not be.exclusive_refused


def test_a_command_that_cannot_start_is_reported(qapp, make_engine):
    e, _be = make_engine(**{"rec.after_command": "no-such-program-vrp-test {path}"})
    e.record()
    pump(qapp, 0.3)
    _stop(qapp, e)
    assert wait_for(qapp, lambda: any("could not start" in m and "cmd /c" in m for _t, m in e.notes), 5)


def test_a_command_that_fails_is_reported(qapp, make_engine, tmp_path):
    script = tmp_path / "fail.sh"
    script.write_text("#!/bin/sh\nexit 3\n")
    os.chmod(script, 0o755)
    e, _be = make_engine(**{"rec.after_command": f"{script} {{path}}"})
    e.record()
    pump(qapp, 0.3)
    _stop(qapp, e)
    assert wait_for(qapp, lambda: any("error code 3" in m for _t, m in e.notes), 5)


def test_the_window_shows_the_wait(qapp, tmp_path, monkeypatch):
    """What the window draws: the line under the buttons says what the recorder waits for."""
    import vrp.app as A
    from vrp.core.engine import Engine as E
    from vrp.transcribe.pack import PackStatus
    ok_pack = PackStatus(True, "", "/pack", "m", "t", "v", "1.1.0", "SenseVoiceSmall int8", [])
    monkeypatch.setattr(E, "lt_pack_status", lambda self, refresh=False: ok_pack)
    s = Settings()
    s.update({"rec.folder": str(tmp_path / "rec"), "general.first_run_done": True, "vox.enabled": False,
              "dev.input": USB, "dev.wait": True})
    c = A.AppController(qapp, A._gui_args(["--fake-audio"]))
    try:
        c.window.show()
        pump(qapp, 0.2)
        c.engine.record()
        pump(qapp, 0.3)
        assert c.window.disk.text() == f"Waiting for {USB} (Stop cancels)"
        c.engine.stop()
        pump(qapp, 0.3)
        assert "Waiting" not in c.window.disk.text()
    finally:
        c.quit()
