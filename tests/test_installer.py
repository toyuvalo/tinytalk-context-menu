"""Unit tests for TinyTalk installer registry error handling and subprocess timeouts."""
import ast
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

import installer
import tinytalk

ROOT = Path(__file__).resolve().parent.parent


def _make_bare_installer(tmp_path):
    """Build an Installer instance without initializing Tk."""
    inst = installer.Installer.__new__(installer.Installer)
    inst._vbs_path = str(tmp_path / "launch.vbs")
    icon_file = tmp_path / "icon.ico"
    icon_file.write_bytes(b"ico")
    inst._dst_icon = str(icon_file)
    inst.after = lambda delay, fn, *args: None
    inst._set_status = lambda msg, color: None
    return inst


def test_register_menu_succeeds_and_passes_timeout(monkeypatch, tmp_path):
    inst = _make_bare_installer(tmp_path)
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return SimpleNamespace(returncode=0, stdout="The operation completed successfully.", stderr="")

    monkeypatch.setattr(installer.subprocess, "run", fake_run)
    ok, msg = inst._step_register_menu()

    assert ok is True
    assert "registered for" in msg
    # 2 perceived types + 15 video + 10 audio = 27 targets x 3 reg add calls each = 81 calls
    assert len(calls) == 27 * 3
    for cmd, kwargs in calls:
        assert cmd[:2] == ["reg", "add"]
        assert isinstance(kwargs.get("timeout"), (int, float))
        assert kwargs["timeout"] > 0


def test_register_menu_reports_failure_on_reg_add_error(monkeypatch, tmp_path):
    inst = _make_bare_installer(tmp_path)

    def failing_run(cmd, **kwargs):
        return SimpleNamespace(returncode=1, stdout="", stderr="ERROR: Access is denied.")

    monkeypatch.setattr(installer.subprocess, "run", failing_run)
    ok, msg = inst._step_register_menu()

    assert ok is False
    assert "exit 1" in msg
    assert "Access is denied" in msg


def test_register_menu_reports_failure_when_command_subkey_fails(monkeypatch, tmp_path):
    inst = _make_bare_installer(tmp_path)

    def fail_on_command(cmd, **kwargs):
        if len(cmd) > 2 and cmd[2].endswith("\\command"):
            return SimpleNamespace(returncode=1, stdout="", stderr="ERROR: Registry write blocked.")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(installer.subprocess, "run", fail_on_command)
    ok, msg = inst._step_register_menu()

    assert ok is False
    assert "Registry write blocked" in msg


def test_register_menu_reports_failure_on_timeout(monkeypatch, tmp_path):
    inst = _make_bare_installer(tmp_path)

    def timeout_run(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=kwargs.get("timeout", 30))

    monkeypatch.setattr(installer.subprocess, "run", timeout_run)
    ok, msg = inst._step_register_menu()

    assert ok is False
    assert "timed out" in msg.lower()


def test_run_reg_raises_on_reg_delete_failure(monkeypatch):
    def failing_delete(cmd, **kwargs):
        return SimpleNamespace(returncode=1, stdout="", stderr="ERROR: Key cannot be deleted.")

    monkeypatch.setattr(installer.subprocess, "run", failing_delete)
    with pytest.raises(RuntimeError, match="reg delete .* failed \\(exit 1\\): ERROR: Key cannot be deleted."):
        installer._run_reg(["reg", "delete", r"HKCU\Software\Classes\foo", "/f"])


def test_all_subprocess_run_calls_in_installer_have_explicit_timeout():
    tree = ast.parse((ROOT / "installer.py").read_text(encoding="utf-8"))
    run_calls = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == "run" and isinstance(node.func.value, ast.Name) and node.func.value.id == "subprocess":
                run_calls.append(node)

    assert len(run_calls) >= 5
    for call in run_calls:
        kw_names = {kw.arg for kw in call.keywords}
        assert "timeout" in kw_names, f"subprocess.run at line {call.lineno} missing timeout="


def test_version_consistent_between_installer_and_tinytalk():
    assert installer.VERSION == tinytalk.VERSION
