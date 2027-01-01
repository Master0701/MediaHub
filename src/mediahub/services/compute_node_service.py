"""Connection and configuration helpers for MediaHub Compute Nodes."""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar


class ComputeNodeConnectionError(RuntimeError):
    """A Compute Node could not be reached or returned invalid data."""


@dataclass(frozen=True)
class ComputeNodeConfig:
    """Configuration for one optional Compute Node."""

    node_id: str
    name: str
    node_type: str
    host: str
    api_port: int
    api_token: str
    enabled: bool = True

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
    ) -> ComputeNodeConfig:
        return cls(
            node_id=str(
                data.get("id")
                or ""
            ).strip(),
            name=str(
                data.get("name")
                or ""
            ).strip(),
            node_type=str(
                data.get("type")
                or "windows_compute"
            ).strip(),
            host=str(
                data.get("host")
                or ""
            ).strip(),
            api_port=int(
                data.get("api_port")
                or 8766
            ),
            api_token=str(
                data.get("api_token")
                or ""
            ).strip(),
            enabled=bool(
                data.get("enabled", True)
            ),
        )

    @property
    def base_url(self) -> str:
        host = self.host.strip().rstrip("/")

        if not host:
            return ""

        if not host.startswith(
            ("http://", "https://")
        ):
            host = f"http://{host}"

        parsed = urllib.parse.urlsplit(host)

        if parsed.port is not None:
            return host

        hostname = parsed.hostname or ""

        if ":" in hostname and not hostname.startswith("["):
            hostname = f"[{hostname}]"

        netloc = f"{hostname}:{self.api_port}"

        if parsed.username:
            credentials = parsed.username
            if parsed.password:
                credentials += f":{parsed.password}"
            netloc = f"{credentials}@{netloc}"

        return urllib.parse.urlunsplit(
            (
                parsed.scheme,
                netloc,
                parsed.path.rstrip("/"),
                "",
                "",
            )
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.node_id,
            "name": self.name,
            "type": self.node_type,
            "enabled": self.enabled,
            "host": self.host,
            "api_port": self.api_port,
            "api_token": self.api_token,
        }


@dataclass(frozen=True)
class ComputeNodeHealth:
    """Result of the public Compute-Node health endpoint."""

    online: bool
    status: str
    service: str
    node_id: str
    message: str = ""
    raw: dict[str, Any] | None = None


class ComputeNodeClient:
    """HTTP client for one MediaHub Windows Compute Node."""

    def __init__(
        self,
        config: ComputeNodeConfig,
        *,
        timeout: float = 5.0,
    ) -> None:
        self.config = config
        self.timeout = float(timeout)

    def health(self) -> ComputeNodeHealth:
        if not self.config.enabled:
            return ComputeNodeHealth(
                online=False,
                status="disabled",
                service="",
                node_id=self.config.node_id,
                message="Compute Node ist deaktiviert.",
            )

        if not self.config.base_url:
            return ComputeNodeHealth(
                online=False,
                status="not_configured",
                service="",
                node_id=self.config.node_id,
                message="Keine Compute-Node-Adresse konfiguriert.",
            )

        try:
            data = self._request_json(
                "GET",
                "/health",
                authenticated=False,
            )
        except ComputeNodeConnectionError as error:
            return ComputeNodeHealth(
                online=False,
                status="offline",
                service="",
                node_id=self.config.node_id,
                message=str(error),
            )

        return ComputeNodeHealth(
            online=True,
            status=str(
                data.get("status")
                or "unknown"
            ),
            service=str(
                data.get("service")
                or ""
            ),
            node_id=str(
                data.get("node_id")
                or self.config.node_id
            ),
            message="Compute Node ist erreichbar.",
            raw=data,
        )

    def heartbeat(self) -> dict[str, Any]:
        """Tell the Compute Node that MediaHub is connected."""

        return self._request_json(
            "POST",
            "/activity/heartbeat",
        )

    def identity(self) -> dict[str, Any]:
        return self._request_json(
            "GET",
            "/identity",
        )

    def capabilities(self) -> dict[str, Any]:
        return self._request_json(
            "GET",
            "/capabilities",
        )

    def voice_tools(self, mode: str, voice: str) -> dict[str, Any]:
        """Query exactly the paired Node; never fall back to local inventory."""
        if not self.config.enabled:
            raise ComputeNodeConnectionError("Compute Node ist deaktiviert.")
        if mode not in ("cpu", "cuda") or voice not in ("jarvis-high", "jarvis-medium"):
            raise ValueError("Ungültige Voice-Auswahl.")
        data = self._request_json("GET", f"/voice-tools/v1/{mode}/{voice}", strict_node=True)
        if (type(data.get("schema")) is not int or data["schema"] != 1
                or data.get("node_id") != self.config.node_id
                or data.get("node_type") != "windows_compute"
                or data.get("mode") != mode or data.get("preferred_voice") != voice
                or data.get("remote_mutation_enabled") is not False):
            raise ComputeNodeConnectionError("Voice-Antwort passt nicht zum ausgewählten Node oder zur Anfrage.")
        return data

    def voice_maintenance_request(self, plan: dict[str, Any]) -> dict[str, Any]:
        """Submit an exact locally armed request, not a live installation."""
        if not self.config.enabled:
            raise ComputeNodeConnectionError("Compute Node ist deaktiviert.")
        if (plan.get("state") != "armed" or plan.get("request_enabled") is not True
                or plan.get("action") not in ("activate", "deactivate")
                or plan.get("sha256") != "a6abb78c0bd6c1b967a793910faa4ba204b7bfc4c0fa72d5338e04fcb8103833"
                or not isinstance(plan.get("id"), str) or len(plan["id"]) != 32):
            raise ValueError("Kein lokal freigegebener Voice-Wartungsauftrag.")
        payload = {k: plan[k] for k in ("id", "action", "sha256")}
        payload["confirmed"] = True
        data = self._request_json("POST", "/voice-tools/v1/maintenance", payload=payload, strict_node=True)
        result = data.get("maintenance_request")
        if (type(data.get("schema")) is not int or data["schema"] != 1
                or data.get("node_id") != self.config.node_id or data.get("executed") is not False
                or data.get("public_installation_enabled") is not False or not isinstance(result, dict)
                or result.get("state") != "queued" or any(result.get(k) != payload[k] for k in ("id", "action", "sha256"))):
            raise ComputeNodeConnectionError("Wartungsantwort stimmt nicht mit dem Auftrag überein.")
        return data

    def plugins(self) -> list[dict[str, Any]]:
        data = self._request_json(
            "POST",
            "/plugins",
        )

        plugins = data.get("plugins", [])

        if not isinstance(plugins, list):
            raise ComputeNodeConnectionError(
                "Compute Node hat keine gültige "
                "Plugin-Liste geliefert."
            )

        return [
            item
            for item in plugins
            if isinstance(item, dict)
        ]

    def workers(self) -> list[dict[str, Any]]:
        data = self._request_json(
            "POST",
            "/workers",
        )

        workers = data.get("workers", [])

        if not isinstance(workers, list):
            raise ComputeNodeConnectionError(
                "Compute Node hat keine gültige "
                "Worker-Liste geliefert."
            )

        return [
            item
            for item in workers
            if isinstance(item, dict)
        ]

    def jobs(
        self,
    ) -> list[dict[str, Any]]:
        data = self._request_json(
            "GET",
            "/jobs",
        )

        jobs = data.get(
            "jobs",
            [],
        )

        if not isinstance(
            jobs,
            list,
        ):
            raise ComputeNodeConnectionError(
                "Compute Node hat keine gültige "
                "Job-Liste geliefert."
            )

        return [
            item
            for item in jobs
            if isinstance(item, dict)
        ]

    def job(
        self,
        job_id: str,
    ) -> dict[str, Any]:
        clean_id = str(
            job_id or ""
        ).strip()

        if not clean_id:
            raise ComputeNodeConnectionError(
                "Job-ID fehlt."
            )

        return self._request_json(
            "GET",
            f"/jobs/{clean_id}",
        )

    def create_job(
        self,
        job_type: str,
        *,
        payload: dict[str, Any] | None = None,
        execution: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        clean_type = str(
            job_type or ""
        ).strip()

        if not clean_type:
            raise ComputeNodeConnectionError(
                "Job-Typ fehlt."
            )

        if payload is not None and not isinstance(
            payload,
            dict,
        ):
            raise ComputeNodeConnectionError(
                "Job-Payload muss ein Dictionary sein."
            )

        if (
            execution is not None
            and not isinstance(
                execution,
                dict,
            )
        ):
            raise ComputeNodeConnectionError(
                "Job-Ausführung muss ein "
                "Dictionary sein."
            )

        return self._request_json(
            "POST",
            "/jobs",
            payload={
                "job_type": clean_type,
                "payload": dict(
                    payload or {}
                ),
                "execution": dict(
                    execution or {}
                ),
            },
        )

    def upload_job_input(
        self,
        job_id: str,
        file_path: str | Path,
    ) -> dict[str, Any]:
        clean_id = str(
            job_id or ""
        ).strip()

        if not clean_id:
            raise ComputeNodeConnectionError(
                "Job-ID fehlt."
            )

        source = Path(
            file_path
        )

        if not source.is_file():
            raise ComputeNodeConnectionError(
                "Eingabedatei nicht gefunden: "
                f"{source}"
            )

        parsed = urllib.parse.urlparse(
            self.config.base_url
        )

        if parsed.scheme not in {
            "http",
            "https",
        }:
            raise ComputeNodeConnectionError(
                "Ungültige Compute-Node-Adresse."
            )

        host = parsed.hostname

        if not host:
            raise ComputeNodeConnectionError(
                "Compute-Node-Host fehlt."
            )

        if parsed.port is not None:
            port = parsed.port
        elif parsed.scheme == "https":
            port = 443
        else:
            port = 80

        request_path = (
            parsed.path.rstrip("/")
            + f"/jobs/{clean_id}/input"
        )

        headers = {
            "Content-Type": (
                "application/octet-stream"
            ),
            "Content-Length": str(
                source.stat().st_size
            ),
            "X-Input-Filename": (
                source.name
            ),
        }

        if self.config.api_token:
            headers["Authorization"] = (
                "Bearer "
                + self.config.api_token
            )

        connection_class = (
            http.client.HTTPSConnection
            if parsed.scheme == "https"
            else http.client.HTTPConnection
        )

        connection = connection_class(
            host,
            port,
            timeout=max(
                self.timeout,
                60.0,
            ),
        )

        try:
            connection.putrequest(
                "POST",
                request_path,
            )

            for key, value in headers.items():
                connection.putheader(
                    key,
                    value,
                )

            connection.endheaders()

            with source.open("rb") as handle:
                while True:
                    chunk = handle.read(
                        1024 * 1024
                    )

                    if not chunk:
                        break

                    connection.send(
                        chunk
                    )

            response = connection.getresponse()
            payload = response.read()

            if response.status < 200 or response.status >= 300:
                try:
                    detail = json.loads(
                        payload.decode(
                            "utf-8"
                        )
                    )
                    message = str(
                        detail.get("detail")
                        or detail.get("error")
                        or (
                            f"HTTP {response.status}"
                        )
                    )
                except (
                    UnicodeDecodeError,
                    json.JSONDecodeError,
                    AttributeError,
                ):
                    message = (
                        f"HTTP {response.status}: "
                        f"{response.reason}"
                    )

                raise ComputeNodeConnectionError(
                    message
                )

        except (
            OSError,
            TimeoutError,
            http.client.HTTPException,
        ) as error:
            raise ComputeNodeConnectionError(
                "Eingabedatei konnte nicht "
                "zum Windows Compute Node "
                "übertragen werden: "
                f"{error}"
            ) from error

        finally:
            connection.close()

        if not payload:
            return {}

        try:
            result = json.loads(
                payload.decode("utf-8")
            )
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as error:
            raise ComputeNodeConnectionError(
                "Compute Node hat nach dem "
                "Datei-Upload keine gültige "
                "JSON-Antwort geliefert."
            ) from error

        if not isinstance(
            result,
            dict,
        ):
            raise ComputeNodeConnectionError(
                "Compute Node hat nach dem "
                "Datei-Upload ein ungültiges "
                "Ergebnis geliefert."
            )

        return result


    def execute_job(
        self,
        job_id: str,
    ) -> dict[str, Any]:
        clean_id = str(
            job_id or ""
        ).strip()

        if not clean_id:
            raise ComputeNodeConnectionError(
                "Job-ID fehlt."
            )

        return self._request_json(
            "POST",
            f"/jobs/{clean_id}/execute",
        )

    def execute_job_and_wait(
        self,
        job_id: str,
        *,
        poll_interval: float = 5.0,
        max_wait_seconds: float | None = None,
    ) -> dict[str, Any]:
        """Execute a job and wait for its real terminal status.

        A timeout of the synchronous execute request does not imply that
        the remote job failed. If the job is still reachable on the
        Compute Node, its status is polled until it completes, fails or
        is cancelled.
        """

        import time

        clean_id = str(
            job_id or ""
        ).strip()

        if not clean_id:
            raise ComputeNodeConnectionError(
                "Job-ID fehlt."
            )

        interval = max(
            0.1,
            float(poll_interval),
        )

        started_at = time.monotonic()
        execute_error = None
        current = None

        try:
            current = self.execute_job(
                clean_id
            )
        except ComputeNodeConnectionError as error:
            execute_error = error

        terminal_statuses = {
            "completed",
            "failed",
            "cancelled",
        }

        if isinstance(
            current,
            dict,
        ):
            status = str(
                current.get("status")
                or ""
            ).strip().lower()

            if status in terminal_statuses:
                return current

        while True:
            try:
                current = self.job(
                    clean_id
                )
            except ComputeNodeConnectionError:
                if execute_error is not None:
                    raise execute_error
                raise

            status = str(
                current.get("status")
                or ""
            ).strip().lower()

            if status in terminal_statuses:
                return current

            if max_wait_seconds is not None:
                elapsed = (
                    time.monotonic()
                    - started_at
                )

                if elapsed >= float(
                    max_wait_seconds
                ):
                    raise ComputeNodeConnectionError(
                        "Wartezeit auf Compute-Node-Job "
                        "wurde überschritten. Der Remote-Job "
                        "wurde dadurch nicht abgebrochen."
                    )

            time.sleep(
                interval
            )

    def cancel_job(
        self,
        job_id: str,
    ) -> dict[str, Any]:
        clean_id = str(
            job_id or ""
        ).strip()

        if not clean_id:
            raise ComputeNodeConnectionError(
                "Job-ID fehlt."
            )

        return self._request_json(
            "DELETE",
            f"/jobs/{clean_id}",
        )

    def pairing_status(
        self,
    ) -> dict[str, Any]:
        return self._request_json(
            "GET",
            "/pair/status",
            authenticated=False,
        )

    def pair(
        self,
        code: str,
    ) -> dict[str, Any]:
        pairing_code = str(code).strip()

        if not pairing_code:
            raise ComputeNodeConnectionError(
                "Kein Pairing-Code angegeben."
            )

        data = self._request_json(
            "POST",
            "/pair",
            payload={
                "code": pairing_code,
            },
            authenticated=False,
        )

        token = str(
            data.get("api_token")
            or ""
        ).strip()

        if not token:
            raise ComputeNodeConnectionError(
                "Pairing war erfolgreich, aber "
                "der Compute Node hat kein "
                "API-Token geliefert."
            )

        return data

    def inspect(
        self,
    ) -> dict[str, Any]:
        health = self.health()

        result: dict[str, Any] = {
            "health": health,
            "identity": None,
            "capabilities": None,
            "plugins": [],
            "workers": [],
        }

        if not health.online:
            return result

        if not self.config.api_token:
            return result

        result["identity"] = self.identity()
        result["capabilities"] = (
            self.capabilities()
        )
        result["plugins"] = self.plugins()
        result["workers"] = self.workers()

        return result

    def interaktions_ki_model_options(self) -> dict:
        return self._request_json(
            "GET", "/plugins/interaktions-ki/models",
            strict_node=True, voice_https_required=False,
        )

    def remove_interaktions_model(self, model_id: str) -> dict:
        if model_id not in {"qwen3_1_7b_q8_0", "qwen3_4b_q4_k_m", "qwen3_8b_q4_k_m", "qwen3_14b_q4_k_m"}:
            raise ComputeNodeConnectionError("Unbekanntes KI-Modell.")
        return self._request_json(
            "DELETE", "/plugins/interaktions-ki/models/" + model_id,
            strict_node=True, voice_https_required=False,
        )

    def create_install_plan(
        self,
        package_path: str | Path,
        *,
        sha256: str,
        replace: bool = False,
        speech_profile: str | None = None,
        interaktions_ki_model: str | None = None,
        interaktions_ki_profile: str | None = None,
    ) -> dict:
        """Prueft das Paket und erzeugt einen Installationsplan ohne Installation."""

        package = Path(package_path)

        if not package.is_file():
            raise ComputeNodeConnectionError(
                f"Plugin-Paket nicht gefunden: {package}"
            )

        if package.suffix.lower() != ".mhaiplugin":
            raise ComputeNodeConnectionError(
                "Für Windows Compute Nodes sind nur "
                ".mhaiplugin-Pakete zulässig."
            )

        expected_sha256 = str(
            sha256
        ).strip().lower()

        if len(expected_sha256) != 64:
            raise ComputeNodeConnectionError(
                "Ungültige SHA-256-Prüfsumme."
            )

        if speech_profile is not None and speech_profile not in ("auto", "cpu", "cuda"):
            raise ComputeNodeConnectionError("Ungueltiges Voice-/Speech-Profil.")

        headers = {
            "Content-Type": (
                "application/octet-stream"
            ),
            "X-Plugin-Filename": package.name,
            "X-Plugin-SHA256": expected_sha256,
            "X-Plugin-Replace": (
                "true"
                if replace
                else "false"
            ),
        }

        if speech_profile is not None:
            headers["X-Speech-Install-Profile"] = speech_profile
        if interaktions_ki_model is not None:
            if interaktions_ki_model not in {"qwen3_1_7b_q8_0", "qwen3_4b_q4_k_m", "qwen3_8b_q4_k_m", "qwen3_14b_q4_k_m"}:
                raise ComputeNodeConnectionError("Unbekanntes KI-Modell.")
            headers["X-Interaktions-KI-Model"] = interaktions_ki_model
        if interaktions_ki_profile is not None:
            if interaktions_ki_profile not in ("auto", "cpu", "cuda"):
                raise ComputeNodeConnectionError("Unbekanntes Interaktions-KI-Profil.")
            headers["X-Interaktions-KI-Profile"] = interaktions_ki_profile

        if self.config.api_token:
            headers["Authorization"] = (
                "Bearer "
                + self.config.api_token
            )

        request = urllib.request.Request(
            self.config.base_url
            + "/plugins/plan",
            data=package.read_bytes(),
            headers=headers,
            method="POST",
        )

        try:
            with urllib.request.urlopen(
                request,
                timeout=max(
                    self.timeout,
                    60.0,
                ),
            ) as response:
                payload = response.read()

        except urllib.error.HTTPError as error:
            try:
                detail = json.loads(
                    error.read().decode(
                        "utf-8"
                    )
                )
                message = str(
                    detail.get("detail")
                    or detail.get("error")
                    or error
                )
            except (
                UnicodeDecodeError,
                json.JSONDecodeError,
                AttributeError,
            ):
                message = str(error)

            raise ComputeNodeConnectionError(
                message
            ) from error

        except (
            urllib.error.URLError,
            TimeoutError,
            OSError,
        ) as error:
            raise ComputeNodeConnectionError(
                "Windows Compute Node konnte "
                "das Plugin-Paket nicht empfangen: "
                f"{error}"
            ) from error

        if not payload:
            return {}

        try:
            result = json.loads(
                payload.decode("utf-8")
            )
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as error:
            raise ComputeNodeConnectionError(
                "Windows Compute Node hat eine "
                "ungültige Installationsantwort "
                "zurückgegeben."
            ) from error

        if not isinstance(result, dict):
            raise ComputeNodeConnectionError(
                "Ungültige Installationsantwort "
                "des Windows Compute Nodes."
            )

        return result

    def confirm_install_plan(self, plan_id: str, sha256: str, *, voice_license_ack: str | None = None) -> dict:
        import re
        if not re.fullmatch(r"[0-9a-f]{32}", plan_id):
            raise ComputeNodeConnectionError("Ungueltige Plan-ID.")
        if not re.fullmatch(r"[0-9a-fA-F]{64}", sha256):
            raise ComputeNodeConnectionError("Ungueltige SHA-256-Pruefsumme.")
        headers = {"X-Plugin-SHA256": sha256.lower()}
        if voice_license_ack is not None:
            if voice_license_ack != "voice_model_terms_noncommercial_accepted":
                raise ComputeNodeConnectionError("Ungueltige Voice-Lizenzbestaetigung.")
            headers["X-Voice-License-Ack"] = voice_license_ack
        if self.config.api_token:
            headers["Authorization"] = "Bearer " + self.config.api_token
        request = urllib.request.Request(
            self.config.base_url + f"/plugins/plan/{plan_id}/confirm",
            data=b"", headers=headers, method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=max(self.timeout, 180.0)) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            try:
                detail = json.loads(error.read().decode("utf-8"))
                message = str(detail.get("detail") or detail.get("error") or error)
            except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
                message = str(error)
            raise ComputeNodeConnectionError(message) from error
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
            raise ComputeNodeConnectionError(str(error)) from error
        if not isinstance(result, dict):
            raise ComputeNodeConnectionError("Ungueltige Installationsantwort.")
        return result

    def voice_release_status(self) -> dict[str, Any]:
        """Read the authenticated regular Voice restart receipt, without changing it."""
        data = self._request_json("GET", "/plugins/voice/restart-status")
        if (not isinstance(data.get("node_id"), str) or not data["node_id"]
                or type(data.get("pid")) is not int or data["pid"] <= 0):
            raise ComputeNodeConnectionError("Ungueltige Node-Identitaet im Voice-Neustartstatus.")
        return data

    def wait_voice_release_restart(self, before, response, *, action, sha256=None,
                                   plan_id=None, version=None, timeout=1800.0, progress=None):
        """Only poll an accepted operation; never retry the modifying request."""
        import re
        import time
        receipt = response.get("voice_restart")
        if (action not in ("install", "remove") or response.get("restart_required") is not True
                or response.get("status") != "restart_pending" or not isinstance(receipt, dict)
                or receipt.get("action") != action or receipt.get("state") != "staged"
                or not re.fullmatch(r"[a-f0-9]{32}", str(receipt.get("id", "")))
                or not re.fullmatch(r"[a-f0-9]{64}", str(receipt.get("sha256", "")))
                or (plan_id is not None and receipt["id"] != plan_id)
                or (sha256 is not None and receipt["sha256"] != sha256.lower())):
            raise ComputeNodeConnectionError("Voice-Neustartauftrag ungueltig; nicht automatisch erneut ausfuehren.")
        probe = ComputeNodeClient(self.config, timeout=min(self.timeout, 5.0))
        started = time.monotonic()
        deadline = started + timeout
        while time.monotonic() < deadline:
            if progress is not None:
                progress(int(time.monotonic() - started))
            try:
                current = probe.voice_release_status()
            except ComputeNodeConnectionError:
                # During the real restart the HTTP listener is temporarily absent.
                time.sleep(2.0)
                continue
            if current["node_id"] != before["node_id"]:
                raise ComputeNodeConnectionError("Node-Identitaet hat sich geaendert. Neustart nicht bestaetigt.")
            if (current.get("id") != receipt["id"] or current.get("action") != action
                    or current.get("sha256") != receipt["sha256"]):
                raise ComputeNodeConnectionError("Neustartstatus gehoert nicht zum bestaetigten Auftrag.")
            state = current.get("state")
            if state in ("failed", "expired", "unavailable"):
                raise ComputeNodeConnectionError("Voice-Neustart fehlgeschlagen: " + str(current.get("error") or state))
            if state == "completed" and current["pid"] != before["pid"]:
                try:
                    plugins = [x for x in probe.plugins() if (x.get("plugin_id") or x.get("id")) == "mediahub.voice_assistant"]
                    workers = [x for x in probe.workers() if (x.get("worker_id") or x.get("id")) == "mediahub.voice_assistant.worker"]
                except ComputeNodeConnectionError:
                    time.sleep(2.0)
                    continue
                if action == "install":
                    ready = (len(plugins) == len(workers) == 1 and plugins[0].get("loaded") is True
                             and (version is None or workers[0].get("metadata", {}).get("plugin_version") == version))
                else:
                    ready = not plugins and not workers
                if ready:
                    return {**response, ("installed" if action == "install" else "uninstalled"): True,
                            "status": "completed", "restart_required": False, "restart_verified": True,
                            "old_pid": before["pid"], "new_pid": current["pid"]}
            time.sleep(2.0)
        raise ComputeNodeConnectionError("Voice-Neustart noch nicht bestaetigt. Status pruefen; Auftrag nicht erneut senden.")

    def cancel_install_plan(self, plan_id: str) -> dict:
        import re
        if not re.fullmatch(r"[0-9a-f]{32}", plan_id):
            raise ComputeNodeConnectionError("Ungueltige Plan-ID.")
        headers = {}
        if self.config.api_token:
            headers["Authorization"] = "Bearer " + self.config.api_token
        request = urllib.request.Request(
            self.config.base_url + f"/plugins/plan/{plan_id}",
            headers=headers, method="DELETE",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
            raise ComputeNodeConnectionError(str(error)) from error

    def uninstall_plugin(
        self,
        plugin_id: str,
    ) -> dict[str, Any]:
        """Deinstalliert ein Plugin vom Windows Compute Node."""

        plugin_id = str(plugin_id).strip()

        if not plugin_id:
            raise ComputeNodeConnectionError(
                "Plugin-ID fehlt."
            )

        return self._request_json(
            "POST",
            "/plugins/uninstall",
            payload=None,
            extra_headers={
                "X-Plugin-ID": plugin_id,
            },
        )

    def _request_json(
        self,
        method: str,
        endpoint: str,
        *,
        payload: dict[str, Any] | None = None,
        authenticated: bool = True,
        extra_headers: dict[str, str] | None = None,
        strict_node: bool = False,
        voice_https_required: bool = True,
    ) -> dict[str, Any]:
        base_url = self.config.base_url

        if not base_url:
            raise ComputeNodeConnectionError(
                "Keine Compute-Node-Adresse konfiguriert."
            )

        body: bytes | None = None

        headers = {
            "Accept": "application/json",
            "User-Agent": (
                "MediaHub/Compute-Node-Client"
            ),
        }

        if payload is not None:
            body = json.dumps(
                payload,
                ensure_ascii=False,
            ).encode("utf-8")

            headers["Content-Type"] = (
                "application/json; charset=utf-8"
            )

        if extra_headers:
            headers.update(extra_headers)

        if authenticated:
            token = self.config.api_token.strip()

            if not token:
                raise ComputeNodeConnectionError(
                    "Für diesen Compute-Node-Endpunkt "
                    "wird ein API-Token benötigt."
                )

            headers["Authorization"] = (
                f"Bearer {token}"
            )

        request = urllib.request.Request(
            base_url + endpoint,
            data=body,
            headers=headers,
            method=method,
        )

        try:
            if strict_node:
                target = urllib.parse.urlsplit(base_url)
                if (target.username or target.password or target.query or target.fragment
                        or target.scheme not in ("http", "https")
                        or not target.hostname):
                    raise ComputeNodeConnectionError("Ungültige Node-Adresse.")
                if (voice_https_required and target.scheme != "https"
                        and target.hostname not in ("127.0.0.1", "::1", "localhost")):
                    raise ComputeNodeConnectionError("Voice-Remote benötigt HTTPS; HTTP nur auf Loopback.")

                class NoRedirect(urllib.request.HTTPRedirectHandler):
                    def redirect_request(self, *args, **kwargs):
                        return None

                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
                with opener.open(request, timeout=self.timeout) as response:
                    body = response.read(1024 * 1024 + 1)
                    if len(body) > 1024 * 1024:
                        raise ComputeNodeConnectionError("Node-Antwort zu groß.")
                    raw = body.decode("utf-8")
            else:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            if strict_node and voice_https_required:
                message = {401: "Node-Authentifizierung fehlgeschlagen", 404: "Node unterstützt Voice-Verwaltung noch nicht", 409: "Node prüft bereits Voice-Daten", 503: "Voice-Status momentan nicht verfügbar"}.get(error.code, "Voice-Anfrage fehlgeschlagen")
                raise ComputeNodeConnectionError(f"{message} (HTTP {error.code}).") from error
            detail = self._http_error_detail(
                error
            )

            raise ComputeNodeConnectionError(
                "Compute Node antwortet mit "
                f"HTTP {error.code}: {detail}"
            ) from error

        except urllib.error.URLError as error:
            reason = getattr(
                error,
                "reason",
                error,
            )

            raise ComputeNodeConnectionError(
                "Compute Node nicht erreichbar: "
                f"{reason}"
            ) from error

        except TimeoutError as error:
            raise ComputeNodeConnectionError(
                "Zeitüberschreitung beim "
                "Compute Node."
            ) from error

        except OSError as error:
            raise ComputeNodeConnectionError(
                "Verbindungsfehler zum "
                f"Compute Node: {error}"
            ) from error

        try:
            data = json.loads(raw)
        except json.JSONDecodeError as error:
            raise ComputeNodeConnectionError(
                "Compute Node hat ungültiges "
                "JSON geliefert."
            ) from error

        if not isinstance(data, dict):
            raise ComputeNodeConnectionError(
                "Compute-Node-Antwort besitzt "
                "ein ungültiges Format."
            )

        return data

    @staticmethod
    def _http_error_detail(
        error: urllib.error.HTTPError,
    ) -> str:
        try:
            raw = error.read().decode(
                "utf-8"
            )
            payload = json.loads(raw)
        except (
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
        ):
            return str(
                error.reason
                or "Unbekannter Fehler"
            )

        if isinstance(payload, dict):
            return str(
                payload.get("detail")
                or payload.get("error")
                or payload
            )

        return str(payload)


class ComputeNodeService:
    """Read and access optional Compute Nodes from MediaHub settings."""

    SUPPORTED_TYPES: ClassVar[set[str]] = {
        "windows_compute",
    }

    def __init__(
        self,
        settings_service,
    ) -> None:
        self.settings_service = (
            settings_service
        )

    def list_nodes(
        self,
    ) -> list[ComputeNodeConfig]:
        settings = (
            self.settings_service.load()
        )

        if not isinstance(
            settings,
            dict,
        ):
            return []

        ai = settings.get(
            "ai",
            {},
        )

        if not isinstance(ai, dict):
            return []

        raw_nodes = ai.get(
            "compute_nodes",
            [],
        )

        if not isinstance(
            raw_nodes,
            list,
        ):
            return []

        result: list[
            ComputeNodeConfig
        ] = []

        for raw in raw_nodes:
            if not isinstance(
                raw,
                dict,
            ):
                continue

            node = (
                ComputeNodeConfig.from_dict(
                    raw
                )
            )

            if not node.node_id:
                continue

            if (
                node.node_type
                not in self.SUPPORTED_TYPES
            ):
                continue

            result.append(node)

        return result

    def enabled_nodes(
        self,
    ) -> list[ComputeNodeConfig]:
        return [
            node
            for node in self.list_nodes()
            if node.enabled
        ]

    def find_node(
        self,
        node_id: str,
    ) -> ComputeNodeConfig | None:
        wanted = str(
            node_id
        ).strip()

        for node in self.list_nodes():
            if node.node_id == wanted:
                return node

        return None

    def client_for(
        self,
        node: ComputeNodeConfig,
        *,
        timeout: float = 5.0,
    ) -> ComputeNodeClient:
        return ComputeNodeClient(
            node,
            timeout=timeout,
        )

    def client_for_id(
        self,
        node_id: str,
        *,
        timeout: float = 5.0,
    ) -> ComputeNodeClient:
        node = self.find_node(
            node_id
        )

        if node is None:
            raise ComputeNodeConnectionError(
                "Compute Node wurde in "
                "MediaHub nicht gefunden: "
                f"{node_id}"
            )

        return self.client_for(
            node,
            timeout=timeout,
        )
