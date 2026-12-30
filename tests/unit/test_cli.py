"""Testes para a CLI do lothyr (--help, --version, run, gui)."""

import builtins
import sys
import types

import pytest

from lothyr_ai import __main__ as cli


def test_version_prints_package_name_and_version(capsys):
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["--version"])

    assert exc_info.value.code == 0
    assert capsys.readouterr().out.strip() == "lothyr-ai 0.1.0"


def test_help_prints_usage_and_exits_successfully(capsys):
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["--help"])

    assert exc_info.value.code == 0
    assert "usage: lothyr" in capsys.readouterr().out


def test_run_loads_xdg_settings_and_initializes(monkeypatch):
    """`run` carrega configuração do XDG e chama initialize_application."""
    loaded = []

    def fake_load_settings(xdg=None):
        from lothyr_ai.config import AppSettings, LoadResult

        loaded.append(True)
        return LoadResult(
            settings=AppSettings(app_name="test-app", version="1.2.3"),
            loaded_from_file=True,
            fallback_reason=None,
        )

    monkeypatch.setattr(cli, "load_settings", fake_load_settings)
    calls = []
    monkeypatch.setattr(cli, "initialize_application", calls.append)

    assert cli.main(["run"]) == 0
    assert loaded == [True]
    assert len(calls) == 1
    assert calls[0].app_name == "test-app"
    assert calls[0].version == "1.2.3"


def test_run_uses_default_settings_when_file_missing(monkeypatch):
    """`run` funciona com configurações padrão quando não há arquivo XDG."""
    from lothyr_ai.config import AppSettings, LoadResult

    monkeypatch.setattr(
        cli,
        "load_settings",
        lambda xdg=None: LoadResult(
            settings=AppSettings(),
            loaded_from_file=False,
            fallback_reason="arquivo não encontrado",
        ),
    )
    calls = []
    monkeypatch.setattr(cli, "initialize_application", calls.append)

    assert cli.main(["run"]) == 0
    assert len(calls) == 1
    assert calls[0].app_name == "lothyr-ai"
    assert calls[0].version == "0.1.0"


def test_no_arguments_launches_chat_tui(monkeypatch):
    called = []

    def fake_run_chat(options):
        called.append(options)
        return 0

    monkeypatch.setattr(cli, "_run_chat", fake_run_chat)
    assert cli.main([]) == 0
    assert len(called) == 1
    assert called[0].command == "chat"
    assert called[0].plain is False
    assert called[0].theme is None


def test_gui_without_pyside6_returns_error(monkeypatch, capsys):
    """`gui` retorna código 1 e mensagem clara quando PySide6 não está instalado."""
    # Remove módulos PySide6 se estiverem carregados
    for mod in list(sys.modules.keys()):
        if mod == "PySide6" or mod.startswith("PySide6."):
            monkeypatch.delitem(sys.modules, mod, raising=False)

    original_import = __import__

    def mock_import(name, *args, **kwargs):
        if name == "PySide6" or name.startswith("PySide6."):
            raise ImportError("No module named 'PySide6'")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", mock_import)

    result = cli.main(["gui"])
    assert result == 1
    captured = capsys.readouterr()
    assert "PySide6" in captured.err
    assert "pip install PySide6" in captured.err


def test_gui_with_pyside6_mock(monkeypatch):
    """`gui` inicializa quando PySide6 está disponível (mock)."""
    class FakeQApplication:
        _inst = None

        def __init__(self, args=None):
            self.args = args
            FakeQApplication._inst = self

        @staticmethod
        def instance():
            return FakeQApplication._inst

        def exec(self):
            return 0

    class FakeWindow:
        def __init__(self):
            self.shown = False

        def show(self):
            self.shown = True

    pyside6_module = types.ModuleType("PySide6")
    qtwidgets_module = types.ModuleType("PySide6.QtWidgets")
    qtwidgets_module.QApplication = FakeQApplication
    pyside6_module.QtWidgets = qtwidgets_module

    fake_mw_module = types.ModuleType("lothyr_ai.ui.desktop.main_window")
    fake_mw_module.LothyrMainWindow = FakeWindow

    monkeypatch.setitem(sys.modules, "PySide6", pyside6_module)
    monkeypatch.setitem(sys.modules, "PySide6.QtWidgets", qtwidgets_module)
    monkeypatch.setitem(sys.modules, "lothyr_ai.ui.desktop.main_window", fake_mw_module)

    original_import = __import__

    def mock_import(name, *args, **kwargs):
        if name == "PySide6":
            return pyside6_module
        if name == "PySide6.QtWidgets":
            return qtwidgets_module
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", mock_import)

    result = cli.main(["gui"])
    assert result == 0
