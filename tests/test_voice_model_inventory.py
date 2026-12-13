from copy import deepcopy
import hashlib
from pathlib import Path

import pytest
from src.mediahub.services import voice_model_inventory as inv
from src.mediahub.services.tool_service import ToolService


def test_catalog_is_separate(tmp_path):
    service = ToolService(tmp_path)
    packages = service.get_voice_model_packages()
    assert len(packages) == 4
    assert sum(len(p["files"]) for p in packages) == 7
    assert all(not p["installation_enabled"] and not p["allow_public_direct_download"] and not p["stores"] for p in packages)
    assert service.get_tool_manager_data(include_versions=False)["summary"]["total"] == 8
    assert not set(p["id"] for p in packages) & set(service.all_tool_definitions())
    assert not list(tmp_path.iterdir())


@pytest.fixture
def fake(monkeypatch, tmp_path):
    packages = deepcopy(inv.VOICE_MODEL_PACKAGES)
    for pkg in packages:
        for f in pkg["files"]:
            data = (f["kind"] + f["path"]).encode()
            f["bytes"] = len(data)
            f["sha256"] = hashlib.sha256(data).hexdigest()
    monkeypatch.setattr(inv, "VOICE_MODEL_PACKAGES", packages)
    def write(layout, ids=None):
        for pkg in packages:
            if ids is not None and pkg["id"] not in ids:
                continue
            for f in pkg["files"]:
                path = inv._layout_root(tmp_path, f, layout) / f["path"]
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((f["kind"] + f["path"]).encode())
    return write


def test_all_verified(fake, tmp_path):
    fake("reviewed")
    packages = inv.model_packages(tmp_path)
    assert all(p["stores"]["reviewed"]["package_verified"] for p in packages)
    assert all(not p["stores"]["managed"]["package_verified"] and not p["activation_verified"] for p in packages)


def test_dependency_not_mixed(fake, tmp_path):
    fake("managed", {"hey-jarvis"})
    fake("reviewed", {"wake-feature-models"})
    wake = next(p for p in inv.model_packages(tmp_path) if p["id"] == "hey-jarvis")
    assert wake["stores"]["managed"]["verified"]
    assert not wake["stores"]["managed"]["package_verified"]


def test_wrong_hash_and_missing(fake, tmp_path):
    fake("legacy", {"jarvis-high"})
    root = tmp_path / "plugin_runtimes/voice_assistant/models/tts/jarvis-high"
    path = root / "model.onnx"
    path.write_bytes(b"x" * path.stat().st_size)
    (root / "config.json").unlink()
    high = next(p for p in inv.model_packages(tmp_path) if p["id"] == "jarvis-high")
    assert {f["status"] for f in high["stores"]["legacy"]["files"]} == {"hash_mismatch", "missing"}
    assert not high["stores"]["legacy"]["package_verified"]


def test_links_are_distinguished(fake, tmp_path):
    fake("reviewed", {"jarvis-high"})
    root = tmp_path / "voice_reviewed_runtime/piper/plugin_runtimes/voice_assistant/models"
    target = tmp_path / "external"
    root.rename(target)
    try:
        root.symlink_to(target, target_is_directory=True)
        managed = tmp_path / "voice_managed_models"
        managed.mkdir()
        (managed / "piper").symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("Symlinks not available")
    high = next(p for p in inv.model_packages(tmp_path) if p["id"] == "jarvis-high")
    assert high["stores"]["reviewed"]["package_verified"]
    assert all(f["status"] == "verified_dev_link" for f in high["stores"]["reviewed"]["files"])
    assert not high["stores"]["managed"]["package_verified"]
    assert all(f["status"] == "linked_managed_refused" for f in high["stores"]["managed"]["files"])


def test_missing_runtime_root(tmp_path):
    with pytest.raises(ValueError):
        inv.model_packages(tmp_path / "missing")


def test_metadata_copy():
    packages = inv.model_packages()
    packages[0]["files"][0]["sha256"] = "bad"
    assert inv.model_packages()[0]["files"][0]["sha256"] != "bad"
