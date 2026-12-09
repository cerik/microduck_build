# -*- coding: utf-8 -*-
"""Always run these tools on the *system* Python, never inside a virtualenv.

Problem this solves: the terminal may have a virtualenv activated (for instance
microduck_rl\\.venv, which uv built and which has no pip and no uvicorn), and
then `python server.py` - or the editor's Run button, which uses that venv's
interpreter - fails with ModuleNotFoundError. Nothing is wrong with the tools.

Policy here, by request: the bench tools run on the system Python and their
dependencies are installed there. So each tool calls `ensure(...)` before its own
imports:

  * the running interpreter is the system one and has the modules -> nothing happens
  * the running interpreter is a virtualenv, or lacks a module -> the script is
    re-run with py -3 (the Windows launcher, which resolves the installed Python)
    or the system "python", whichever can import everything
  * nothing usable is found -> one message saying how to install, not a traceback

A re-run sets SERVO_TOOLS_REEXEC=1 in the child so a hopeless machine prints the
message instead of looping.
"""
import importlib.util
import os
import shutil
import subprocess
import sys

MARK = "SERVO_TOOLS_REEXEC"


def _is_venv():
    return sys.prefix != sys.base_prefix


def _has(module):
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def _candidates():
    """System interpreters to try, as (executable, leading args).

    py -3 first: it is the launcher for the installed Python, not for whatever
    virtualenv happens to be active.
    """
    me = os.path.normcase(os.path.abspath(sys.executable))
    out, seen = [], set()

    def add(exe, prefix):
        key = os.path.normcase(os.path.abspath(exe))
        if key == me or key in seen:
            return
        seen.add(key)
        out.append((exe, prefix))

    py = shutil.which("py")
    if py:
        add(py, ["-3"])
    for name in ("python3", "python"):
        exe = shutil.which(name)
        if exe:
            add(exe, [])
    return out


def _usable(exe, prefix, modules):
    """True when that interpreter is the system one and can import everything."""
    probe = (
        "import sys\n"
        "if sys.prefix != sys.base_prefix: sys.exit(3)\n"
        "import %s\n" % ", ".join(modules)
    )
    try:
        return subprocess.run([exe] + prefix + ["-c", probe],
                              capture_output=True).returncode == 0
    except OSError:
        return False


def ensure(*modules):
    """Re-run this script on the system Python if that is not where we are."""
    missing = [m for m in modules if not _has(m)]
    if not missing and not _is_venv():
        return

    script = os.path.abspath(sys.argv[0])
    here = os.path.dirname(script)
    requirements = os.path.join(here, "requirements.txt")

    if os.environ.get(MARK):
        sys.exit(
            "The system Python is missing: %s\n"
            "Install them into the system Python (not a virtualenv):\n"
            "    py -3 -m pip install -r \"%s\"\n" % (", ".join(missing) or "(none)", requirements)
        )

    for exe, prefix in _candidates():
        if not _usable(exe, prefix, modules):
            continue
        why = "this is a virtualenv" if _is_venv() else "missing %s" % ", ".join(missing)
        print("(%s - re-running on the system Python: %s)" % (why, exe), flush=True)
        env = dict(os.environ)
        env[MARK] = "1"
        sys.exit(subprocess.call([exe] + prefix + [script] + sys.argv[1:], env=env))

    sys.exit(
        "No system Python has these modules: %s\n"
        "Install them into the system Python (not a virtualenv):\n"
        "    py -3 -m pip install -r \"%s\"\n"
        % (", ".join(modules), requirements)
    )
