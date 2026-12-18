# SPDX-License-Identifier: AGPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Anki Plus fork
#
# fork feature: per-user autostart entry in the Windows registry.
# Mirrors quire's approach (quire-platform/src/autostart.rs): the entry is
# self-repairing - every ordinary launch rewrites it when the setting is on
# and removes it when off, so a moved install or renamed executable heals
# itself without user action.

from __future__ import annotations

import os
import sys

from anki.utils import is_win

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "Anki"


def _launch_command() -> str:
    "The command line the Run entry should contain for this launch."
    executable = os.path.abspath(sys.executable)
    if getattr(sys, "frozen", False):
        return f'"{executable}"'
    # running from source: the entry must reproduce the same interpreter +
    # entry script (e.g. out\pyenv python tools\run.py)
    entry = os.path.abspath(sys.argv[0])
    return f'"{executable}" "{entry}"'


def _read_current(key: object) -> str | None:
    import winreg

    try:
        value, _type = winreg.QueryValueEx(key, VALUE_NAME)  # type: ignore[attr-defined]
        return str(value)
    except OSError:
        return None


def update_autostart(enabled: bool) -> None:
    """Create, repair or remove the HKCU Run entry according to [enabled].

    No-op on non-Windows platforms and when registry access fails; a failed
    autostart registration must never block startup.
    """
    if not is_win:
        return

    import winreg

    desired = _launch_command()
    try:
        with winreg.OpenKeyEx(  # type: ignore[attr-defined]
            winreg.HKEY_CURRENT_USER,
            RUN_KEY,
            0,
            winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE,  # type: ignore[attr-defined]
        ) as key:
            current = _read_current(key)
            if enabled:
                if current != desired:
                    winreg.SetValueEx(  # type: ignore[attr-defined]
                        key, VALUE_NAME, 0, winreg.REG_SZ, desired  # type: ignore[attr-defined]
                    )
            elif current is not None:
                winreg.DeleteValue(key, VALUE_NAME)  # type: ignore[attr-defined]
    except OSError:
        # registry may be unavailable (restricted account); stay silent
        pass


def is_registered() -> bool:
    "Whether the Run entry currently exists (best-effort; non-Windows → False)."
    if not is_win:
        return False

    import winreg

    try:
        with winreg.OpenKeyEx(  # type: ignore[attr-defined]
            winreg.HKEY_CURRENT_USER,
            RUN_KEY,
            0,
            winreg.KEY_QUERY_VALUE,  # type: ignore[attr-defined]
        ) as key:
            return _read_current(key) is not None
    except OSError:
        return False
