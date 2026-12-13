import unittest
from unittest.mock import Mock, patch
from src.mediahub.services.compute_node_service import ComputeNodeClient, ComputeNodeConfig, ComputeNodeConnectionError
from src.mediahub.services.voice_remote import query


class VoiceRemoteTest(unittest.TestCase):
    def node(self, host="https://node.test", enabled=True):
        return ComputeNodeConfig("a","Node A","windows_compute",host,8766,"token",enabled)

    def response(self):
        return {"schema":1,"node_id":"a","node_type":"windows_compute","mode":"cpu","preferred_voice":"jarvis-high","remote_mutation_enabled":False}

    def test_selected_identity(self):
        client=ComputeNodeClient(self.node())
        with patch.object(client,"_request_json",return_value=self.response()) as req:
            self.assertEqual(client.voice_tools("cpu","jarvis-high"),self.response())
            req.assert_called_once_with("GET","/voice-tools/v1/cpu/jarvis-high",strict_node=True)

    def test_mismatch_refused(self):
        client=ComputeNodeClient(self.node())
        for key,val in (("node_id","b"),("mode","cuda"),("schema",True),("remote_mutation_enabled",True)):
            with patch.object(client,"_request_json",return_value={**self.response(),key:val}):
                with self.assertRaises(ComputeNodeConnectionError):client.voice_tools("cpu","jarvis-high")

    def test_disabled(self):
        with self.assertRaises(ComputeNodeConnectionError):ComputeNodeClient(self.node(enabled=False)).voice_tools("cpu","jarvis-high")

    def test_http_remote_refused_before_network(self):
        with patch("urllib.request.build_opener") as opener:
            with self.assertRaises(ComputeNodeConnectionError):ComputeNodeClient(self.node("http://node.test")).voice_tools("cpu","jarvis-high")
            opener.assert_not_called()

    def test_no_fallback(self):
        service=Mock();service.find_node.return_value=self.node();service.client_for.return_value.voice_tools.side_effect=ComputeNodeConnectionError("offline")
        with self.assertRaises(ComputeNodeConnectionError):query(service,"a","cpu","jarvis-high")
        service.client_for.assert_called_once_with(self.node(),timeout=30.0)

    def test_changed_settings(self):
        service=Mock();service.find_node.side_effect=[self.node(),self.node("https://other.test")]
        with self.assertRaises(ComputeNodeConnectionError):query(service,"a","cpu","jarvis-high")

    def test_real_loopback_and_redirect(self):
        import json
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from threading import Thread
        received=[]
        payload=json.dumps(self.response()).encode()
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                received.append((self.path,self.headers.get("Authorization")))
                if self.path.startswith("/redirect/"):
                    self.send_response(302);self.send_header("Location","/target");self.end_headers();return
                self.send_response(200);self.send_header("Content-Length",str(len(payload)));self.end_headers();self.wfile.write(payload)
        with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
            thread=Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                url=f"http://127.0.0.1:{server.server_port}"
                self.assertEqual(ComputeNodeClient(self.node(url)).voice_tools("cpu","jarvis-high"),self.response())
                with self.assertRaises(ComputeNodeConnectionError):
                    ComputeNodeClient(self.node(url+"/redirect")).voice_tools("cpu","jarvis-high")
                self.assertEqual(len(received),2)
                self.assertEqual(received[0],("/voice-tools/v1/cpu/jarvis-high","Bearer token"))
                self.assertTrue(received[1][0].startswith("/redirect/"))
            finally:server.shutdown();thread.join()

    def test_absent_node(self):
        service=Mock();service.find_node.return_value=None
        with self.assertRaises(ComputeNodeConnectionError):query(service,"a","cpu","jarvis-high")
        service.client_for.assert_not_called()
