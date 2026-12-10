"""Logging configuration. Logs to stderr so the systemd journal captures them.

An opt-in VERBOSE broker trace can additionally be written to a SEPARATE rotating
file (never the journal): pass ``broker_trace_file`` plus the ``trace_loggers`` to
raise to DEBUG. The stderr handler stays pinned at ``level`` so the journal is
unchanged; only the file handler (attached at DEBUG) captures the raised loggers.
Fully idempotent — safe to call again on a SIGHUP reload to turn tracing on, off, or
re-scope it without duplicating handlers.

Package-agnostic: the set of loggers to raise is supplied by the caller (each package's
config.TRACE_LOGGERS), so nothing here names a package. Lives in ``shared/`` (like
``shared/contracts``) and is vendored into each service by deploy/vendor-contracts.sh,
so both the manager and the node run the one source of truth.
"""
from __future__ import annotations

import logging
import os
import sys
import time
from logging.handlers import RotatingFileHandler
from typing import Iterable, Optional

_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
# The trace file gets sub-second UTC timestamps + pid/tid so two hosts' traces can be
# lined up and interleaved async work told apart.
_TRACE_FORMAT = ("%(asctime)s.%(msecs)03d %(levelname)-7s %(process)d/%(thread)d "
                 "%(name)s: %(message)s")
_TRACE_DATEFMT = "%Y-%m-%dT%H:%M:%S"
_STDERR_NAME = "vpsfleet-stderr"
_TRACE_NAME = "vpsfleet-broker-trace"
_TRACE_MAX_BYTES = 50 * 1024 * 1024
_TRACE_BACKUPS = 5

# Loggers this module last raised to DEBUG for the trace file. Tracked so a later call
# can reset exactly those (toggle tracing off, or re-scope) without a hardcoded list.
_raised: list = []


def _find(root: logging.Logger, name: str) -> Optional[logging.Handler]:
    return next((h for h in root.handlers if getattr(h, "name", None) == name), None)


def setup_logging(level: str = "INFO", broker_trace_file: Optional[str] = None,
                  trace_loggers: Iterable[str] = ()) -> None:
    """Configure root logging; optionally add a verbose broker trace FILE.

    Idempotent / SIGHUP-safe: keeps exactly one stderr handler pinned at ``level`` (so
    the journal stays at ``level``); when ``broker_trace_file`` is set, adds a rotating
    DEBUG file handler and raises every name in ``trace_loggers`` to DEBUG so their
    records reach the file but NOT the INFO-pinned stderr handler. Calling again
    reconciles both (add/remove the file, re-apply logger levels). A trace file that
    can't be opened logs one WARNING and is skipped — tracing never blocks startup.
    """
    global _raised
    lvl = getattr(logging, str(level).upper(), logging.INFO)
    root = logging.getLogger()
    root.setLevel(lvl)

    # (1) Exactly one stderr handler, pinned at lvl. Pinning is mandatory: once the
    # trace loggers are raised to DEBUG, an unleveled stderr handler would dump their
    # DEBUG into the journal. Root stays at lvl so unrelated loggers are unaffected.
    sh = _find(root, _STDERR_NAME)
    if sh is None:
        sh = logging.StreamHandler(stream=sys.stderr)
        sh.setFormatter(logging.Formatter(_FORMAT))
        sh.set_name(_STDERR_NAME)
        root.addHandler(sh)
    sh.setLevel(lvl)

    # (2) Reset whatever we last raised, so toggling off / re-scoping is clean. They
    # fall back to their effective (root) level unless (3) raises them again.
    for name in _raised:
        logging.getLogger(name).setLevel(logging.NOTSET)
    _raised = []

    # (3) Reconcile the rotating trace file handler + raise the requested loggers.
    th = _find(root, _TRACE_NAME)
    if broker_trace_file:
        want = os.path.abspath(broker_trace_file)
        if th is not None and getattr(th, "baseFilename", None) != want:
            root.removeHandler(th)
            th.close()
            th = None
        if th is None:
            try:
                fh = RotatingFileHandler(want, maxBytes=_TRACE_MAX_BYTES,
                                         backupCount=_TRACE_BACKUPS, encoding="utf-8")
                fmt = logging.Formatter(_TRACE_FORMAT, datefmt=_TRACE_DATEFMT)
                fmt.converter = time.gmtime  # UTC in the trace file ONLY (instance attr)
                fh.setFormatter(fmt)
                fh.setLevel(logging.DEBUG)
                fh.set_name(_TRACE_NAME)
                root.addHandler(fh)
            except Exception as exc:  # noqa: BLE001 - tracing must never block startup
                logging.getLogger(__name__).warning(
                    "broker trace file %r unavailable (%r); continuing without it",
                    want, exc)
                broker_trace_file = None
        if broker_trace_file:
            for name in trace_loggers:
                logging.getLogger(name).setLevel(logging.DEBUG)
                _raised.append(name)

    if not broker_trace_file and th is not None:
        root.removeHandler(th)
        th.close()
