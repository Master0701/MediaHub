"""Regression: ordinary paired LAN API is not the private Voice API."""
import io
import unittest
from unittest.mock import patch

from src.mediahub.services.compute_node_service import (
    ComputeNodeClient,
    ComputeNodeConfig,
    ComputeNodeConnectionError,
)


class LanModelApiTests(unittest.TestCase):
    def setUp(self):
        self.client = ComputeNodeClient(
            ComputeNodeConfig("node", "Test", "windows_compute", "192.168.1.101", 8766, "token")
        )

    def test_model_operations_use_regular_lan_api(self):
        with patch("urllib.request.build_opener") as build:
            build.return_value.open.side_effect = lambda *a, **k: io.BytesIO(b'{"ok":true}')
            self.assertEqual(self.client.interaktions_ki_model_options(), {"ok": True})
            self.assertEqual(self.client.remove_interaktions_model("qwen3_4b_q4_k_m"), {"ok": True})
            calls = build.return_value.open.call_args_list
            self.assertEqual([c.args[0].method for c in calls], ["GET", "DELETE"])
            self.assertEqual(calls[0].args[0].full_url, "http://192.168.1.101:8766/plugins/interaktions-ki/models")
            self.assertEqual(calls[0].args[0].get_header("Authorization"), "Bearer token")
            handlers = build.call_args.args
            self.assertEqual(handlers[0].proxies, {})
            self.assertIsNone(handlers[1].redirect_request(None, None, 302, "", {}, "http://elsewhere"))

    def test_private_voice_still_requires_https(self):
        with patch("urllib.request.build_opener") as build:
            with self.assertRaisesRegex(ComputeNodeConnectionError, "HTTPS"):
                self.client.voice_tools("cpu", "jarvis-high")
            build.assert_not_called()

    def test_invalid_model_never_sent(self):
        with patch("urllib.request.build_opener") as build:
            with self.assertRaises(ComputeNodeConnectionError):
                self.client.remove_interaktions_model("../other")
            build.assert_not_called()
