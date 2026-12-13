"""Voice Assistant configuration and private maintenance in the Windows plugin tab."""
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QComboBox, QDialog, QFileDialog, QLabel, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout

from src.mediahub.services.voice_install_preview import build_preview
from src.mediahub.services.compute_node_service import ComputeNodeService
from src.mediahub.services.settings_service import SettingsService
from src.mediahub.services.voice_remote import query, format_status, request_maintenance


class VoiceModelDetails(QDialog):
    def __init__(self, tool_service, parent=None, *, node_id):
        super().__init__(parent)
        self.service = tool_service
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._future = None
        self._remote = False
        self._maintenance = None
        self._sending_request = False
        self.nodes = ComputeNodeService(SettingsService(self.service.base_dir))
        self.setWindowTitle("Plugin-Assistent – Voice Assistant (DEV)")
        self.resize(820, 650)
        layout = QVBoxLayout(self)
        info = QLabel("DEV: Lokale Prüfung oder authentifizierte Abfrage eines ausgewählten Compute-Nodes. "
                      "Kein lokaler Ersatz bei Remote-Fehlern. Installation und Entfernung bleiben gesperrt.")
        info.setWordWrap(True)
        layout.addWidget(info)
        layout.addWidget(QLabel("Ziel-Node"))
        self.target = QComboBox()
        self.target.addItem("Lokal – Ordner explizit auswählen", None)
        # Only the node selected in the plugin assistant is a remote target.
        # Local folder inspection is read-only and cannot send a request.
        node = self.nodes.find_node(node_id)
        if node is not None and node.enabled and node.api_token:
            self.target.addItem(f"{node.name} ({node.node_id})", node.node_id)
            self.target.setCurrentIndex(1)
        layout.addWidget(self.target)
        layout.addWidget(QLabel("Gewünschtes Installationsprofil (Vorschau)"))
        self.mode = QComboBox()
        self.mode.addItem("CPU", "cpu")
        self.mode.addItem("CUDA (NVIDIA, Verfügbarkeit nicht geprüft)", "cuda")
        layout.addWidget(self.mode)
        self.voice = QComboBox()
        self.voice.addItem("Jarvis High", "jarvis-high")
        self.voice.addItem("Jarvis Medium", "jarvis-medium")
        layout.addWidget(self.voice)
        self.preview = QPushButton("Installationsvorschau anzeigen")
        self.preview.clicked.connect(self._preview)
        layout.addWidget(self.preview)
        self.install = QPushButton("Installieren – noch gesperrt")
        self.install.setEnabled(False)
        layout.addWidget(self.install)
        self.remove = QPushButton("Entfernen – noch keine Node-Anbindung")
        self.remove.setEnabled(False)
        layout.addWidget(self.remove)
        self.request = QPushButton("Lokal freigegebenen Wartungsauftrag senden (DEV)")
        self.request.setEnabled(False)
        self.request.clicked.connect(self._send_maintenance)
        layout.addWidget(self.request)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        layout.addWidget(self.output)
        self.check = QPushButton("Remote-Status und Vorschau abfragen" if self.target.currentData() else "Lokalen Node-Runtime-Ordner prüfen …")
        self.check.clicked.connect(self._select)
        layout.addWidget(self.check)
        close = QPushButton("Schließen")
        close.clicked.connect(self.reject)
        layout.addWidget(close)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll)
        self.finished.connect(self._cleanup)
        self.target.currentIndexChanged.connect(self._selection_changed)
        self.mode.currentIndexChanged.connect(self._selection_changed)
        self.voice.currentIndexChanged.connect(self._selection_changed)
        self._show_packages(self.service.get_voice_model_packages())

    def _selection_changed(self, *_):
        self._maintenance = None
        self.request.setEnabled(False)
        self.output.setPlainText("Auswahl geändert – bitte Status oder Vorschau erneut abfragen.")
        self.check.setText("Remote-Status und Vorschau abfragen" if self.target.currentData() else "Lokalen Node-Runtime-Ordner prüfen …")

    def _set_busy(self, busy):
        for widget in (self.check, self.preview, self.target, self.mode, self.voice):
            widget.setEnabled(not busy)
        self.request.setEnabled(not busy and self._maintenance is not None)

    def _send_maintenance(self):
        if self._future is not None or not self._maintenance or not self.target.currentData():
            return
        node_id = self.target.currentData()
        plan = dict(self._maintenance)
        action = "aktivieren" if plan["action"] == "activate" else "entfernen"
        automatic = plan.get("auto_restart_approved") is True
        detail = ("Der Node hat diesen privaten Auftrag lokal für einen kontrollierten Neustart freigegeben. "
                  "Die Wartung erfolgt vor dem Laden der Worker; den Endstatus anschließend erneut abfragen."
                  if automatic else "Nur Wartungsauftrag übermitteln. Node wird nicht angehalten. "
                  "Lokal muss der Node beendet und der Auftrag erneut bestätigt werden.")
        message = f"Voice Assistant auf {node_id} {action}?\n" + detail
        if QMessageBox.question(self, "Privater Wartungsauftrag", message,
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self._maintenance = None
        self._remote = True
        self._sending_request = True
        self._set_busy(True)
        self.output.setPlainText("Wartungsauftrag wird gesendet …")
        self._future = self._pool.submit(request_maintenance, self.nodes, node_id, plan)
        self.timer.start(100)

    def _start_remote(self):
        self._maintenance = None
        self._sending_request = False
        self._remote = True
        self._set_busy(True)
        self.output.setPlainText("Remote-Abfrage läuft … " + str(self.target.currentData()))
        self._future = self._pool.submit(query, self.nodes, self.target.currentData(),
                                         self.mode.currentData(), self.voice.currentData())
        self.timer.start(100)

    def _show_packages(self, packages):
        lines = ["Node-Runtime-Pakete (DEV-Katalog; Installationsstatus nicht geprueft)", ""]
        for tool in self.service.get_voice_runtime_packages():
            lines.extend([tool["display_name"] + " | " + tool["acceleration"],
                          "Paket: " + tool["package_name"],
                          "Groesse: " + str(tool["package_bytes"]) + " Bytes",
                          "SHA256: " + tool["package_sha256"],
                          "Abhaengigkeiten: " + ", ".join(tool["depends_on"]),
                          "Download/Installation: gesperrt; " + tool["rights_review"], ""])
        lines.append("Sprachmodelle (lokale Dateipruefung)")
        for p in packages:
            lines.extend([p["display_name"] + " – optional / DEV", p["publisher"], p["source_page"],
                          "Lizenzprüfung: " + p["rights_review"] + " | Download / Installation gesperrt",
                          "Abhängigkeiten: " + (", ".join(p["depends_on"]) or "keine"),
                          "Größe: " + str(p["bytes"]) + " Bytes", "Lizenzverweis: " + p["license_reference"]])
            for f in p["files"]:
                lines.extend(["  " + f["path"] + " | " + f["license_declaration"],
                              "  SHA256: " + f["sha256"], "  " + f["source"]])
            if not p["stores"]:
                lines.append("Lokaler Status: nicht geprüft")
            for name, store in p["stores"].items():
                lines.append(name + ": " + ("Dateien und Abhängigkeiten verifiziert" if store["package_verified"] else "nicht vollständig verifiziert"))
                for row in store["files"]:
                    lines.append("  " + row["path"] + ": " + row["status"])
            lines.append("")
        self.output.setPlainText("\n".join(lines))

    def _preview(self):
        if self.target.currentData():
            self._start_remote()
            return
        try:
            plan = build_preview(self.service.get_voice_runtime_packages(),
                                 self.service.get_voice_model_packages(),
                                 mode=self.mode.currentData(), voice=self.voice.currentData())
            lines = ["Profil: " + plan["mode"].upper(), "Gewünschte Stimme: " + plan["voice"],
                     "Die Auswahl aktiviert keine Stimme. Das bestehende Bundle benötigt alle sieben Modelldateien.",
                     "Voraussetzung: gemeinsame Python Runtime (zusätzlich, falls noch nicht vorhanden).", ""]
            for p in plan["runtime_packages"]:
                lines.append(p["display_name"] + ": " + str(p["package_bytes"]) + " Bytes")
            for p in plan["model_packages"]:
                lines.append(p["display_name"] + ": " + str(p["bytes"]) + " Bytes")
            total = plan["package_bytes"] + plan["model_bytes"]
            lines += ["", f"Paket- und Modellvolumen ohne Python: {total / 1000000:.2f} MB",
                      "Kein Download gestartet; Cache und freier Speicher nicht geprüft.",
                      "Installation gesperrt: Rechteprüfung und produktive Node-Anbindung offen.",
                      "Entfernen nur über den vorhandenen Lifecycle nach Verbraucher- und Integritätsprüfung."]
            QMessageBox.information(self, "Installationsvorschau (DEV)", "\n".join(lines))
        except Exception as exc:
            QMessageBox.warning(self, "Vorschau fehlgeschlagen", str(exc))

    def _select(self):
        if self.target.currentData():
            self._start_remote()
            return
        folder = QFileDialog.getExistingDirectory(self, "Lokalen Node-Runtime-Stammordner wählen")
        if not folder:
            return
        self._remote = False
        self._maintenance = None
        self._sending_request = False
        self._set_busy(True)
        self.output.setPlainText("SHA256-Prüfung läuft …\n" + folder)
        self._future = self._pool.submit(self.service.get_voice_model_packages, folder)
        self.timer.start(100)

    def _poll(self):
        if self._future is None or not self._future.done():
            return
        self.timer.stop()
        try:
            data = self._future.result()
            if self._sending_request:
                receipt = data["maintenance_request"]
                detail = ("\nNoch nicht ausgeführt. Automatischer Neustart lokal freigegeben; Status nach Wiederverbindung abfragen."
                          if receipt.get("auto_restart_approved") is True else
                          "\nNicht ausgeführt. Node lokal beenden und Auftrag bestätigen.")
                self.output.setPlainText("Wartungsauftrag übermittelt: " + receipt["id"] + detail)
            elif self._remote:
                self.output.setPlainText(format_status(data))
                plan = data.get("maintenance_request", {})
                if (isinstance(plan, dict) and plan.get("state") == "armed"
                        and plan.get("request_enabled") is True and plan.get("action") in ("activate", "deactivate")):
                    self._maintenance = plan
            else:
                self._show_packages(data)
        except Exception as exc:
            self.output.setPlainText("Prüfung fehlgeschlagen: " + str(exc))
        self._future = None
        self._sending_request = False
        self._set_busy(False)

    def _cleanup(self, _result):
        self.timer.stop()
        self._pool.shutdown(wait=False, cancel_futures=True)
