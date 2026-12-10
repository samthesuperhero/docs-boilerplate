"""Package-agnostic setup_logging behavior (pure stdlib; no aio_pika needed).

Single home for the SIGHUP-safe setup_logging state machine now that it lives in
shared/logging_setup.py. The package-SPECIFIC composition — which loggers each service
raises (manage_back.config.TRACE_LOGGERS / node_daemon.config.TRACE_LOGGERS) and the
[diagnostics] config plumbing — is tested in each package's own test_logging_setup.py.

Run: python -m pytest shared/tests/test_logging_setup.py
(or: python shared/tests/test_logging_setup.py)
"""
import io
import logging
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from shared import logging_setup  # noqa: E402
from shared.logging_setup import setup_logging  # noqa: E402

_STDERR = "vpsfleet-stderr"
_TRACE = "vpsfleet-broker-trace"
# Arbitrary, non-package logger names: the point is that setup_logging raises exactly what
# the CALLER passes in trace_loggers and names no package itself.
_TRACE_LOGGERS = ("vpsfleet.test.alpha", "vpsfleet.test.beta")


def _find(name):
    root = logging.getLogger()
    return next((h for h in root.handlers if getattr(h, "name", None) == name), None)


def _reset():
    """Return root logging to a pristine state between tests (and release any open
    trace file so a TemporaryDirectory can be removed on Windows)."""
    root = logging.getLogger()
    for h in list(root.handlers):
        if getattr(h, "name", None) in (_STDERR, _TRACE):
            root.removeHandler(h)
            try:
                h.close()
            except Exception:
                pass
    for name in (*_TRACE_LOGGERS, "vpsfleet.test.gamma"):
        logging.getLogger(name).setLevel(logging.NOTSET)
    logging_setup._raised = []
    root.setLevel(logging.WARNING)


def test_off_by_default():
    _reset()
    try:
        setup_logging("INFO")
        assert _find(_STDERR) is not None
        assert _find(_TRACE) is None
        assert logging.getLogger().level == logging.INFO
        for name in _TRACE_LOGGERS:
            assert logging.getLogger(name).level == logging.NOTSET
    finally:
        _reset()


def test_trace_file_added_raises_only_requested():
    _reset()
    d = tempfile.mkdtemp()
    try:
        setup_logging("INFO", os.path.join(d, "trace.txt"), trace_loggers=_TRACE_LOGGERS)
        th = _find(_TRACE)
        assert th is not None and th.level == logging.DEBUG
        assert _find(_STDERR).level == logging.INFO
        assert logging.getLogger().level == logging.INFO
        for name in _TRACE_LOGGERS:
            assert logging.getLogger(name).level == logging.DEBUG
        # Exactly the passed loggers are raised; an unrelated one stays untouched.
        assert logging.getLogger("vpsfleet.test.gamma").level == logging.NOTSET
    finally:
        _reset()
        shutil.rmtree(d, ignore_errors=True)


def test_journal_clean_while_file_gets_debug():
    """The core guarantee: a raised logger's DEBUG lands in the file but NOT the journal."""
    _reset()
    d = tempfile.mkdtemp()
    try:
        path = os.path.join(d, "trace.txt")
        setup_logging("INFO", path, trace_loggers=_TRACE_LOGGERS)
        buf = io.StringIO()
        _find(_STDERR).stream = buf  # capture what would go to the journal
        logging.getLogger(_TRACE_LOGGERS[0]).debug("frame-level detail xyz")
        for h in logging.getLogger().handlers:
            h.flush()
        with open(path, "r", encoding="utf-8") as fh:
            contents = fh.read()
        assert "frame-level detail xyz" in contents
        assert "frame-level detail xyz" not in buf.getvalue()
    finally:
        _reset()
        shutil.rmtree(d, ignore_errors=True)


def test_idempotent_and_path_change():
    _reset()
    d = tempfile.mkdtemp()
    try:
        p1, p2 = os.path.join(d, "a.txt"), os.path.join(d, "b.txt")
        setup_logging("INFO", p1, trace_loggers=_TRACE_LOGGERS)
        setup_logging("INFO", p1, trace_loggers=_TRACE_LOGGERS)
        traces = [h for h in logging.getLogger().handlers
                  if getattr(h, "name", None) == _TRACE]
        assert len(traces) == 1
        assert traces[0].baseFilename == os.path.abspath(p1)
        setup_logging("INFO", p2, trace_loggers=_TRACE_LOGGERS)
        traces = [h for h in logging.getLogger().handlers
                  if getattr(h, "name", None) == _TRACE]
        assert len(traces) == 1
        assert traces[0].baseFilename == os.path.abspath(p2)
    finally:
        _reset()
        shutil.rmtree(d, ignore_errors=True)


def test_toggle_off_restores_levels():
    _reset()
    d = tempfile.mkdtemp()
    try:
        setup_logging("INFO", os.path.join(d, "trace.txt"), trace_loggers=_TRACE_LOGGERS)
        setup_logging("INFO", None, trace_loggers=_TRACE_LOGGERS)  # SIGHUP turns it off
        assert _find(_TRACE) is None
        assert _find(_STDERR) is not None
        for name in _TRACE_LOGGERS:
            assert logging.getLogger(name).level == logging.NOTSET
    finally:
        _reset()
        shutil.rmtree(d, ignore_errors=True)


def test_failsafe_bad_path_does_not_raise():
    _reset()
    d = tempfile.mkdtemp()
    try:
        bad = os.path.join(d, "missing", "trace.txt")  # parent dir does not exist
        setup_logging("INFO", bad, trace_loggers=_TRACE_LOGGERS)  # must not raise
        assert _find(_TRACE) is None          # handler not added
        assert _find(_STDERR) is not None
        for name in _TRACE_LOGGERS:
            assert logging.getLogger(name).level == logging.NOTSET  # not raised
    finally:
        _reset()
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    test_off_by_default()
    test_trace_file_added_raises_only_requested()
    test_journal_clean_while_file_gets_debug()
    test_idempotent_and_path_change()
    test_toggle_off_restores_levels()
    test_failsafe_bad_path_does_not_raise()
    print("OK: setup_logging state machine behaves (package-agnostic).")
