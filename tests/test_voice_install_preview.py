import unittest
from src.mediahub.services.voice_install_preview import build_preview
from src.mediahub.services.voice_model_inventory import model_packages
from src.mediahub.services.tool_catalog import VOICE_RUNTIME_PACKAGES

class PreviewTests(unittest.TestCase):
    def plan(self, mode='cpu', voice='jarvis-high', tools=None):
        return build_preview(VOICE_RUNTIME_PACKAGES if tools is None else tools,
                             model_packages(), mode=mode, voice=voice)
    def test_cpu(self):
        p=self.plan()
        self.assertEqual(p['package_bytes'],146910120)
        self.assertFalse(p['installation_enabled'])
        self.assertFalse(p['removal_enabled'])
    def test_cuda(self):
        p=self.plan('cuda','jarvis-medium')
        self.assertEqual(p['package_bytes'],1972068518)
        self.assertEqual(p['voice'],'jarvis-medium')
    def test_bundle(self):
        p=self.plan()
        self.assertEqual(sum(len(x['files']) for x in p['model_packages']),7)
        self.assertFalse(p['individual_model_install'])
    def test_missing_tool(self):
        with self.assertRaises(ValueError): self.plan(tools=[])
    def test_invalid_voice(self):
        with self.assertRaises(ValueError): self.plan(voice='unknown')
