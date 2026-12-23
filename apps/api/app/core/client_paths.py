"""Path rules for paths that belong to the user's device, not to this server.

The API may run on Linux (Docker) while the local agent runs on Windows.
"""
import ntpath
import os
import re

_WINDOWS_PATH = re.compile(r"^([A-Za-z]:|\\\\)")


def path_rules(root: str):
    """`ntpath` for Windows-style paths, otherwise the server's `os.path`."""
    return ntpath if _WINDOWS_PATH.match(root or "") else os.path
