"""Nuitka user plugin: request UTF-8 from vswhere without changing its install."""

from nuitka.plugins.PluginBase import NuitkaPluginBase

from tools.nuitka_command import utf8_vswhere


class NuitkaPluginMiHomeUtf8(NuitkaPluginBase):
    plugin_name = "mihome-vswhere-utf8"
    plugin_desc = "Use UTF-8 for vswhere paths on Windows."

    def __init__(self):
        super().__init__()
        import nuitka.freezer.DllDependenciesWin32 as dependencies
        original = dependencies.executeToolChecked

        def execute(*args, **kwargs):
            if "command" in kwargs:
                kwargs["command"] = utf8_vswhere(kwargs["command"])
            elif len(args) > 1:
                args = (args[0], utf8_vswhere(args[1]), *args[2:])
            return original(*args, **kwargs)

        dependencies.executeToolChecked = execute
