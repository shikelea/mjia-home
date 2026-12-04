"""Process-local compatibility for Nuitka's vswhere decoding on Chinese Windows.

Never changes site-packages. Keep this adapter covered and remove it once the
pinned compiler requests UTF-8 itself. All other tool invocations pass through.
"""

from pathlib import PureWindowsPath


def utf8_vswhere(command):
    if (isinstance(command, (tuple, list)) and command
            and PureWindowsPath(str(command[0])).name.lower() == "vswhere.exe"
            and "-utf8" not in command):
        return type(command)([command[0], "-utf8", *command[1:]])
    return command
