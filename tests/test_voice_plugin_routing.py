import ast
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1] / "src/mediahub/gui"

def source(name):
    return ast.parse((ROOT / name).read_bytes())

def method(tree, cls, name):
    klass = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls)
    return next(n for n in klass.body if isinstance(n, ast.FunctionDef) and n.name == name)

class VoicePluginRoutingTests(unittest.TestCase):
    def test_tool_center_no_voice_management(self):
        self.assertNotIn("VoiceModelDetails", (ROOT / "tool_center.py").read_text(encoding="utf-8-sig"))
        self.assertNotIn("btn_voice_models", (ROOT / "tool_center.py").read_text(encoding="utf-8-sig"))

    def test_existing_compute_tab_wires_button(self):
        node = method(source("plugin_store_panel.py"), "PluginStorePanel", "_build_compute_tab")
        code = ast.unparse(node)
        self.assertIn("self.btn_compute_voice.clicked.connect(self.open_compute_voice_details)", code)
        self.assertIn("buttons.addWidget(self.btn_compute_voice)", code)
        self.assertIn("self.btn_compute_install.clicked.connect(self.install_selected_compute_plugin)", code)
        self.assertIn("self.btn_compute_uninstall.clicked.connect(self.uninstall_selected_compute_plugin)", code)

    def test_no_node_or_token_refuses_dialog(self):
        fn, warning, dialog, service = self.route()
        for node in (None, types.SimpleNamespace(enabled=False), types.SimpleNamespace(enabled=True, api_token="")):
            panel = Mock(); panel._selected_compute_node.return_value = node
            fn(panel)
        self.assertEqual(warning.call_count, 3)
        dialog.assert_not_called(); service.assert_not_called()

    def test_selected_node_passed_to_dialog(self):
        fn, warning, dialog, service = self.route()
        panel = Mock(); panel._selected_compute_node.return_value = types.SimpleNamespace(enabled=True, api_token="fixture", node_id="node-B")
        with patch.dict(sys.modules, self.modules(dialog, service)):
            fn(panel)
        service.assert_called_once_with(panel.base_dir)
        dialog.assert_called_once_with(service.return_value, panel, node_id="node-B")
        dialog.return_value.exec.assert_called_once_with(); warning.assert_not_called()

    def test_dialog_only_selected_remote_node(self):
        code = ast.unparse(method(source("voice_model_details.py"), "VoiceModelDetails", "__init__"))
        self.assertIn("self.nodes.find_node(node_id)", code)
        self.assertNotIn("self.nodes.enabled_nodes()", code)
        self.assertIn("self.target.setCurrentIndex(1)", code)
        self.assertIn("self.install.setEnabled(False)", code)
        self.assertIn("self.remove.setEnabled(False)", code)

    def test_request_refuses_local_target(self):
        node = method(source("voice_model_details.py"), "VoiceModelDetails", "_send_maintenance")
        ns = {}; exec(compile(ast.Module(body=[node],type_ignores=[]),"<fixture>","exec"),ns)
        dialog = Mock();dialog._future=None;dialog._maintenance={"action":"activate"};dialog.target.currentData.return_value=None
        ns["_send_maintenance"](dialog)
        dialog._pool.submit.assert_not_called()

    @staticmethod
    def route():
        node = method(source("plugin_store_panel.py"), "PluginStorePanel", "open_compute_voice_details")
        warning=Mock();dialog=Mock();service=Mock()
        ns={"QMessageBox":types.SimpleNamespace(warning=warning)}
        exec(compile(ast.Module(body=[node],type_ignores=[]),"<fixture>","exec"),ns)
        return ns["open_compute_voice_details"],warning,dialog,service

    @staticmethod
    def modules(dialog,service):
        return {"src.mediahub.gui.voice_model_details":types.SimpleNamespace(VoiceModelDetails=dialog),
                "src.mediahub.services.tool_service":types.SimpleNamespace(ToolService=service)}
