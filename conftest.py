"""Stub out kitty-internal imports so toes.py can be imported in tests."""

import sys
import types

# Create a fake kittens.tui.handler module with a no-op result_handler decorator
_handler = types.ModuleType("kittens.tui.handler")
_handler.result_handler = lambda **kw: lambda fn: fn

_tui = types.ModuleType("kittens.tui")
_tui.handler = _handler

_kittens = types.ModuleType("kittens")
_kittens.tui = _tui

sys.modules["kittens"] = _kittens
sys.modules["kittens.tui"] = _tui
sys.modules["kittens.tui.handler"] = _handler
