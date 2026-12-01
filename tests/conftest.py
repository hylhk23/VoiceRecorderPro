import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    """Every test gets its own settings/log folder."""
    cfg = tmp_path / "config"
    cfg.mkdir()
    monkeypatch.setenv("VRP_CONFIG_DIR", str(cfg))
    yield cfg


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QApplication
    app = QCoreApplication.instance() or QApplication([])
    yield app
    _delete_leftover_windows(app)


def _delete_leftover_windows(app) -> None:
    """Delete the windows the tests left behind while Python and Qt are still running (1.1.6).

    The tests close each controller with quit() but leave its windows to the end of the process. Left to interpreter
    shutdown, dozens of them were destroyed in no fixed order, and the test process sometimes ended with a crash
    ("malloc_consolidate(): unaligned fastbin chunk detected" or a segmentation fault) after every test had passed.
    """
    import gc
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication
    for w in QApplication.topLevelWidgets():
        w.hide()
        w.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    gc.collect()


def pump(app, seconds: float) -> None:
    import time
    t0 = time.time()
    while time.time() - t0 < seconds:
        app.processEvents()
        time.sleep(0.005)


def wait_for(app, pred, timeout: float = 5.0) -> bool:
    import time
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.01)
    return pred()
