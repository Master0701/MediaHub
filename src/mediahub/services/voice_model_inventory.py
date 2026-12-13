"""Read-only inspection of an explicitly selected local Windows Node runtime.

No network, installation, activation, ownership claim or redistribution approval.
The existing AI-Node installer remains the only writer of managed models.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import os
from pathlib import Path
import stat

from src.mediahub.services.tool_catalog import VOICE_MODEL_PACKAGES

NAMES = {"jarvis-high": "Jarvis High", "jarvis-medium": "Jarvis Medium",
         "hey-jarvis": "Hey Jarvis", "wake-feature-models": "Wake-Word-Hilfsmodelle"}
LICENSE_REFERENCE = "MediaHub-Plugins/ai_node_plugins/voice_assistant/THIRD_PARTY_LICENSES.md"


def _linked(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _inspect(path, spec, *, managed):
    try:
        linked = any(_linked(p) for p in [*reversed(path.parents), path] if os.path.lexists(p))
        if managed and linked:
            return {"status": "linked_managed_refused", "verified": False, "uses_links": True}
        if not path.exists():
            return {"status": "missing", "verified": False, "uses_links": linked}
        resolved = path.resolve(strict=True)
        before = resolved.stat()
        if not stat.S_ISREG(before.st_mode):
            return {"status": "not_regular_file", "verified": False, "uses_links": linked}
        if before.st_size != spec["bytes"]:
            return {"status": "size_mismatch", "verified": False, "uses_links": linked}
        with resolved.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        after = resolved.stat()
        if (before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino) or path.resolve(strict=True) != resolved:
            return {"status": "changed_during_check", "verified": False, "uses_links": linked}
        verified = actual == spec["sha256"]
        return {"status": ("verified_dev_link" if linked else "verified_dev") if verified else "hash_mismatch",
                "verified": verified, "uses_links": linked, "actual_sha256": actual}
    except (OSError, RuntimeError, ValueError):
        return {"status": "unreadable", "verified": False}


def _layout_root(base, spec, layout):
    if layout == "managed":
        return base / "voice_managed_models" / spec["kind"]
    if layout == "reviewed":
        return base / "voice_reviewed_runtime" / spec["kind"] / "plugin_runtimes" / "voice_assistant" / "models"
    return base / "plugin_runtimes" / "voice_assistant" / "models"


def model_packages(runtime_root=None):
    """List metadata or verify files in each fixed DEV store independently.

    Never combine files from different stores into a verified package. Integrity
    does not establish activation, install receipt, inference or legal readiness.
    No remote status is inferred; a missing root means not checked.
    """
    packages = deepcopy(VOICE_MODEL_PACKAGES)
    base = None if runtime_root is None else Path(runtime_root).absolute()
    if base is not None and not base.is_dir():
        raise ValueError("Node-Runtime-Ordner fehlt")
    for pkg in packages:
        pkg["display_name"] = NAMES[pkg["id"]]
        pkg["license_reference"] = LICENSE_REFERENCE
        pkg["installation_enabled"] = False
        pkg["activation_verified"] = False
        pkg["bytes"] = sum(f["bytes"] for f in pkg["files"])
        pkg["stores"] = {}
        if base is not None:
            for layout in ("managed", "reviewed", "legacy"):
                rows = []
                for spec in pkg["files"]:
                    root = _layout_root(base, spec, layout)
                    path = root.joinpath(*spec["path"].split("/"))
                    rows.append({"path": spec["path"], **_inspect(path, spec, managed=layout == "managed")})
                pkg["stores"][layout] = {"files": rows, "verified": all(f["verified"] for f in rows)}
    by_id = {pkg["id"]: pkg for pkg in packages}
    for pkg in packages:
        for layout, store in pkg["stores"].items():
            store["dependencies_verified"] = all(by_id[dep]["stores"][layout]["verified"] for dep in pkg["depends_on"])
            store["package_verified"] = store["verified"] and store["dependencies_verified"]
    return packages
