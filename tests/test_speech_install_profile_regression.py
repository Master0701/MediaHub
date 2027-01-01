"""The actual MediaHub install handler forwards auto and checks the Node receipt.

Qt dialog and network boundaries are mocked so these tests also run headless.
"""
from __future__ import annotations

import ast
import hashlib
import io
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from src.mediahub.services.compute_node_service import (
    ComputeNodeClient,
    ComputeNodeConfig,
    ComputeNodeConnectionError,
)

ROOT = Path(__file__).resolve().parents[1]
SPEECH = "mediahub.speech_to_text"
DIGEST = "a" * 64


def make_client():
    return ComputeNodeClient(ComputeNodeConfig(
        node_id="node", name="Node", node_type="windows_compute", host="127.0.0.1",
        api_port=8766, api_token="fixture", enabled=True,
    ))


@pytest.mark.parametrize("profile", [None, "auto", "cpu", "cuda"])
def test_plan_profile_header(tmp_path, profile):
    package = tmp_path / "Speech.mhaiplugin"
    package.write_bytes(b"fixture")
    with patch("urllib.request.urlopen", return_value=io.BytesIO(b'{"plan_id":"fixture"}')) as send:
        make_client().create_install_plan(
            package, sha256=hashlib.sha256(package.read_bytes()).hexdigest(),
            speech_profile=profile,
        )
    headers = dict(send.call_args.args[0].header_items())
    normalized = {key.lower(): value for key, value in headers.items()}
    assert normalized.get("x-speech-install-profile") == profile


def handler():
    tree = ast.parse((ROOT / "src/mediahub/gui/plugin_store_panel.py").read_bytes())
    klass = next(n for n in tree.body
                 if isinstance(n, ast.ClassDef) and n.name == "PluginStorePanel")
    method = next(n for n in klass.body if isinstance(n, ast.FunctionDef)
                  and n.name == "install_selected_compute_plugin")
    dialogs = Mock()
    dialogs.StandardButton = SimpleNamespace(Yes=1, No=2)
    dialogs.question.return_value = 1
    profile_dialog = Mock(side_effect=AssertionError("Speech: kein neuer Profildialog"))
    ns = {"Path": Path, "tempfile": tempfile, "QMessageBox": dialogs,
          "QInputDialog": SimpleNamespace(getItem=profile_dialog),
          "ComputeNodeConnectionError": ComputeNodeConnectionError}
    exec(compile(ast.Module(body=[method], type_ignores=[]), "<gui-handler>", "exec"), ns)
    return ns[method.name], dialogs, profile_dialog


def prepare_panel(plugin_id=SPEECH, *, profile="cuda", ready=True, loaded=True):
    panel = Mock()
    panel._filtered_compute_plugins = [SimpleNamespace(
        plugin_id=plugin_id, name="Speech", version="0.1.4", package_asset="Speech.mhaiplugin",
    )]
    panel.compute_list.currentRow.return_value = 0
    panel._selected_compute_node.return_value = SimpleNamespace(name="Home Server", node_id="node")
    panel.compute_installed_plugins = [{"plugin_id": plugin_id, "version": "0.1.4"}]
    panel._compute_plugin_action.return_value = ("Neu installieren", "neu installieren", True)
    panel.ai_catalog_service.download_compute_package.return_value = ("fixture.mhaiplugin", DIGEST)
    client = panel._compute_service.return_value.client_for.return_value
    client.create_install_plan.return_value = {
        "plan_id": "1" * 32,
        "package": {"plugin_id": plugin_id, "sha256": DIGEST, "version": "0.1.4"},
        "plan": {"speech_install_profile": profile, "speech_cuda_packages": (
            ["nvidia-cublas-cu12==12.6.4.1"] if profile == "cuda" else []),
            "speech_runtime_asset": "Speech_GPU.zip" if profile == "cuda" else "Speech_CPU.zip"},
    }
    client.confirm_install_plan.return_value = {
        "installed": True,
        "plugins": [{"plugin_id": plugin_id, "loaded": loaded}],
        "installation_steps": [{"plugin": {"plugin_id": plugin_id, "python_runtime": {
            "ready": True, "install_profile": profile, "cuda": {"ready": ready},
        }}}],
    }
    return panel, client


@pytest.mark.parametrize("profile", ["cpu", "cuda"])
def test_automatic_install_uses_existing_dialog(profile):
    run, dialogs, selector = handler()
    panel, client = prepare_panel(profile=profile)
    run(panel)
    client.create_install_plan.assert_called_once_with("fixture.mhaiplugin", sha256=DIGEST,
                                                       replace=True, speech_profile="auto")
    client.confirm_install_plan.assert_called_once_with("1" * 32, DIGEST)
    assert ("Automatische Hardwareauswahl des Compute Nodes: " + profile
            in dialogs.question.call_args.args[2])
    assert dialogs.question.call_count == 2  # both existing confirmation dialogs, no new one
    selector.assert_not_called()
    dialogs.warning.assert_not_called()
    dialogs.information.assert_called_once()
    assert panel._compute_service.return_value.client_for.call_args.kwargs["timeout"] == 3600.0


@pytest.mark.parametrize(("ready", "loaded"), [(False, True), (True, False)])
def test_failed_cuda_or_plugin_reload_is_not_green(ready, loaded):
    run, dialogs, _ = handler()
    panel, _ = prepare_panel(ready=ready, loaded=loaded)
    run(panel)
    dialogs.information.assert_not_called()
    dialogs.warning.assert_called_once()
    assert "nicht als betriebsbereit" in dialogs.warning.call_args.args[2]


def test_old_node_plan_without_runtime_metadata_is_rejected():
    run, dialogs, _ = handler()
    panel, client = prepare_panel()
    client.create_install_plan.return_value["plan"].pop("speech_runtime_asset")
    run(panel)
    client.confirm_install_plan.assert_not_called()
    client.cancel_install_plan.assert_called_once_with("1" * 32)
    dialogs.warning.assert_called_once()


def test_other_plugin_install_unchanged():
    run, dialogs, selector = handler()
    panel, client = prepare_panel("mediahub.gliner")
    run(panel)
    client.create_install_plan.assert_called_once_with("fixture.mhaiplugin", sha256=DIGEST,
                                                       replace=True)
    dialogs.information.assert_called_once()
    selector.assert_not_called()
    assert panel._compute_service.return_value.client_for.call_args.kwargs["timeout"] == 60.0


def test_jarvis_plan_selects_model_and_cpu():
    run, dialogs, selector = handler()
    panel, client = prepare_panel("mediahub.interaktions_ki")
    model_id = "qwen3_14b_q4_k_m"
    client.interaktions_ki_model_options.return_value = {"configured_model": None,
        "models": [{"id": model_id, "name": "Qwen3-14B-Q4_K_M", "present": False}]}
    selector.side_effect = [("Qwen3-14B-Q4_K_M – nicht vorhanden", True), ("cpu", True)]
    client.create_install_plan.return_value["plan"]["interaktions_ki_tools"] = {
        "model_id": model_id, "profile_selected": "cpu",
        "packages": {"model": {"size": 9_001_752_960}}}
    run(panel)
    client.create_install_plan.assert_called_once_with("fixture.mhaiplugin", sha256=DIGEST,
        replace=True, interaktions_ki_model=model_id, interaktions_ki_profile="cpu")
    client.confirm_install_plan.assert_called_once_with("1" * 32, DIGEST)
    assert "9.00 GB" in dialogs.question.call_args.args[2]
    dialogs.warning.assert_not_called()


def test_jarvis_client_sends_model_and_backend(tmp_path):
    package = tmp_path / "Interaktions.mhaiplugin"
    package.write_bytes(b"fixture")
    with patch("urllib.request.urlopen", return_value=io.BytesIO(b'{"plan_id":"fixture"}')) as send:
        make_client().create_install_plan(package, sha256=hashlib.sha256(package.read_bytes()).hexdigest(),
            interaktions_ki_model="qwen3_14b_q4_k_m", interaktions_ki_profile="cpu")
    headers = {k.lower(): v for k, v in send.call_args.args[0].header_items()}
    assert headers["x-interaktions-ki-model"] == "qwen3_14b_q4_k_m"
    assert headers["x-interaktions-ki-profile"] == "cpu"
