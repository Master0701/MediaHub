from __future__ import annotations

import tempfile
import webbrowser
from pathlib import Path
from datetime import datetime, timezone

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from src.mediahub.gui.ui_standards import (
    PANEL_MARGIN,
    PANEL_SPACING,
    configure_button,
    make_title,
)
from src.mediahub.services.ai_node_provisioning_service import (
    AINodeProvisioningError,
    AINodeProvisioningService,
)
from src.mediahub.services.ai_node_service import AINodeConnectionError, AINodeService
from src.mediahub.services.ai_plugin_catalog_service import (
    AIPluginCatalogEntry,
    AIPluginCatalogService,
)
from src.mediahub.services.compute_node_service import (
    ComputeNodeConnectionError,
    ComputeNodeService,
)
from src.mediahub.services.plugin_catalog_service import (
    CatalogPlugin,
    PluginCatalogService,
)
from src.mediahub.services.settings_service import SettingsService


class PluginStorePanel(QWidget):
    """Eingebetteter Plugin-Store für MediaHub- und AI-Plugins."""

    def __init__(
        self,
        base_dir: Path,
        plugin_loader,
        parent=None,
    ):
        super().__init__(parent)
        self.base_dir = Path(base_dir)
        self.plugin_loader = plugin_loader
        self.catalog_service = PluginCatalogService()
        self.ai_catalog_service = AIPluginCatalogService()
        self.settings_service = SettingsService(self.base_dir)

        self.mediahub_plugins: list[CatalogPlugin] = []
        self.ai_plugins: list[dict] = []
        self.compute_catalog_plugins: list[
            AIPluginCatalogEntry
        ] = []
        self.compute_installed_plugins: list[
            dict
        ] = []
        self.compute_capabilities: dict = {}

        self._build_ui()
        self.refresh()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            PANEL_MARGIN,
            PANEL_MARGIN,
            PANEL_MARGIN,
            PANEL_MARGIN,
        )
        layout.setSpacing(PANEL_SPACING)

        layout.addWidget(make_title("🛒 Plugin-Store"))

        info = QLabel(
            "MediaHub-Plugins laufen direkt in MediaHub. "
            "AI-Plugins können auf dem Raspberry-Pi-AI-Node oder "
            "auf verbundenen Windows Compute Nodes laufen. "
            "Der Store zeigt für jedes Ziel nur kompatible Plugins an. "
            "Installations- und Updatezustände werden beim Öffnen "
            "des Stores neu geprüft."
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        self.tabs = QTabWidget()
        self.mediahub_tab = QWidget()
        self.ai_tab = QWidget()
        self.compute_tab = QWidget()
        self.backups_tab = QWidget()

        self.tabs.addTab(
            self.mediahub_tab,
            "MediaHub-Plugins",
        )
        self.tabs.addTab(
            self.ai_tab,
            "AI-Plugins",
        )
        self.tabs.addTab(
            self.compute_tab,
            "Windows Compute Node",
        )

        self.tabs.addTab(
            self.backups_tab,
            "Backups & Wiederherstellung",
        )

        layout.addWidget(
            self.tabs,
            1,
        )

        self._build_mediahub_tab()
        self._build_ai_tab()
        self._build_compute_tab()
        self._build_backups_tab()

        self.tabs.currentChanged.connect(
            self._tab_changed
        )

    def _build_backups_tab(self):
        layout = QVBoxLayout(self.backups_tab)

        self.backup_status = QLabel(
            "Raspberry-Pi-AI-Node: Backups werden beim Öffnen geladen. "
            "Windows Compute Node wird später ergänzt."
        )
        self.backup_status.setWordWrap(True)
        layout.addWidget(self.backup_status)

        selector_row = QHBoxLayout()
        selector_row.addWidget(QLabel("Plugin:"))
        self.backup_plugin_selector = QComboBox()
        self.backup_plugin_selector.currentIndexChanged.connect(
            self.load_selected_plugin_backups
        )
        selector_row.addWidget(self.backup_plugin_selector, 1)
        layout.addLayout(selector_row)

        self.backup_list = QListWidget()
        self.backup_list.currentRowChanged.connect(
            self._update_backup_buttons
        )
        layout.addWidget(self.backup_list, 2)

        self.backup_details = QTextEdit()
        self.backup_details.setReadOnly(True)
        self.backup_list.currentRowChanged.connect(
            self._show_backup_details
        )
        layout.addWidget(self.backup_details, 1)

        buttons = QHBoxLayout()
        self.btn_backup_refresh = configure_button(
            QPushButton("Aktualisieren"),
            "Lädt Plugins und Backups erneut vom Raspberry-Pi-AI-Node.",
        )
        self.btn_backup_restore = configure_button(
            QPushButton("Wiederherstellen"),
            "Ersetzt nach Bestätigung das Plugin durch die Sicherung.",
        )
        self.btn_backup_delete = configure_button(
            QPushButton("Backup löschen"),
            "Löscht nach Bestätigung die ausgewählte Sicherung endgültig.",
        )
        self.btn_backup_restore.setEnabled(False)
        self.btn_backup_delete.setEnabled(False)
        self.btn_backup_refresh.clicked.connect(self.load_backup_plugins)
        self.btn_backup_restore.clicked.connect(self.restore_selected_backup)
        self.btn_backup_delete.clicked.connect(self.delete_selected_backup)
        buttons.addWidget(self.btn_backup_refresh)
        buttons.addStretch(1)
        buttons.addWidget(self.btn_backup_restore)
        buttons.addWidget(self.btn_backup_delete)
        layout.addLayout(buttons)

    def load_backup_plugins(self, *_):
        previous_id = self.backup_plugin_selector.currentData()
        self.backup_plugin_selector.blockSignals(True)
        self.backup_plugin_selector.clear()
        self.backup_list.clear()
        self.backup_details.clear()
        self._update_backup_buttons()

        try:
            service = self._ai_service()
            health = service.health()
            if not health.online:
                raise AINodeConnectionError(health.message)

            plugins = service.list_plugins()
            if not isinstance(plugins, list):
                raise ValueError("Ungültige Plugin-Liste vom AI-Node.")

            backup_ids = service.list_backup_plugin_ids()
        except (AINodeConnectionError, RuntimeError, OSError, ValueError) as error:
            self.backup_status.setText(f"Backup-Auswahl nicht verfügbar: {error}")
            self.backup_plugin_selector.blockSignals(False)
            return

        installed_ids = set()

        for plugin in plugins:
            if not isinstance(plugin, dict):
                continue
            plugin_id = str(
                plugin.get("id") or plugin.get("plugin_id") or ""
            ).strip()
            if not plugin_id or plugin_id in installed_ids:
                continue

            installed_ids.add(plugin_id)
            name = str(plugin.get("name") or plugin_id)
            self.backup_plugin_selector.addItem(
                f"{name} ({plugin_id})", plugin_id
            )

        for plugin_id in backup_ids:
            plugin_id = plugin_id.strip()
            if not plugin_id or plugin_id in installed_ids:
                continue

            self.backup_plugin_selector.addItem(
                f"{plugin_id} (nicht installiert)", plugin_id
            )

        if previous_id:
            for index in range(self.backup_plugin_selector.count()):
                if self.backup_plugin_selector.itemData(index) == previous_id:
                    self.backup_plugin_selector.setCurrentIndex(index)
                    break

        self.backup_plugin_selector.blockSignals(False)

        if self.backup_plugin_selector.count():
            self.load_selected_plugin_backups()
        else:
            self.backup_status.setText(
                "Keine installierten AI-Plugins oder vorhandenen Backups gefunden."
            )

    @staticmethod
    def _format_backup_date(backup: dict) -> str:
        """Zeigt den tatsächlichen Backup-Zeitpunkt in lokaler Zeit."""
        backup_id = str(backup.get("name") or "").strip()

        try:
            created = datetime.strptime(
                backup_id, "%Y%m%dT%H%M%S%fZ"
            ).replace(tzinfo=timezone.utc)
        except ValueError:
            raw_date = str(backup.get("created_at") or "").strip()
            if not raw_date:
                return "unbekannt"
            try:
                created = datetime.fromisoformat(
                    raw_date.replace("Z", "+00:00")
                )
                if created.tzinfo is None:
                    created = created.replace(tzinfo=timezone.utc)
            except ValueError:
                return raw_date

        return created.astimezone().strftime("%d.%m.%Y, %H:%M:%S Uhr")

    def load_selected_plugin_backups(self, *_):
        self.backup_list.clear()
        self.backup_details.clear()
        self._update_backup_buttons()
        plugin_id = self.backup_plugin_selector.currentData()
        if not plugin_id:
            return
        try:
            response = self._ai_service().list_plugin_backups(str(plugin_id))
            if not isinstance(response, dict):
                raise ValueError("Ungültige Backup-Antwort vom AI-Node.")
            backups = response.get("backups")
            if not isinstance(backups, list):
                raise ValueError("Ungültige Backup-Liste vom AI-Node.")
        except (AINodeConnectionError, RuntimeError, OSError, ValueError) as error:
            self.backup_status.setText(f"Backups nicht verfügbar: {error}")
            return

        for backup in backups:
            if not isinstance(backup, dict):
                continue
            name = str(backup.get("name") or "").strip()
            if not name:
                continue
            version = str(backup.get("version") or "unbekannt")
            date = self._format_backup_date(backup)
            size = backup.get("size_bytes")
            try:
                size_label = f"{int(size) / 1048576:.2f} MiB"
            except (TypeError, ValueError, OverflowError):
                size_label = "unbekannt"
            item = QListWidgetItem(
                f"Version {version}  |  {date}  |  {size_label}"
            )
            item.setData(Qt.ItemDataRole.UserRole, dict(backup))
            self.backup_list.addItem(item)

        self.backup_status.setText(
            f"{self.backup_list.count()} Backup(s) für {plugin_id}."
        )
        if self.backup_list.count():
            self.backup_list.setCurrentRow(0)
        else:
            self.backup_details.setPlainText(
                "Für dieses Plugin sind keine Backups vorhanden."
            )

    def _selected_backup(self):
        item = self.backup_list.currentItem()
        if item is None:
            return None
        backup = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(backup, dict) or not backup.get("name"):
            return None
        return backup

    def _update_backup_buttons(self, *_):
        selected = self._selected_backup() is not None
        self.btn_backup_restore.setEnabled(selected)
        self.btn_backup_delete.setEnabled(selected)

    def _show_backup_details(self, *_):
        backup = self._selected_backup()
        if backup is None:
            self.backup_details.clear()
            return
        size = backup.get("size_bytes")
        try:
            size_text = f"{int(size):,} Bytes"
        except (TypeError, ValueError, OverflowError):
            size_text = "unbekannt"
        self.backup_details.setPlainText("\n".join([
            f"Backup: {backup.get('name', '-')}",
            f"Version: {backup.get('version') or 'unbekannt'}",
            f"Erstellt: {self._format_backup_date(backup)}",
            f"Größe: {size_text}",
            f"Speicherort auf dem AI-Node: {backup.get('path') or '-'}",
        ]))

    def restore_selected_backup(self, *_):
        plugin_id = self.backup_plugin_selector.currentData()
        backup = self._selected_backup()
        if not plugin_id or backup is None:
            return
        name = str(backup["name"])
        answer = QMessageBox.question(
            self,
            "Plugin wiederherstellen",
            f"Plugin: {plugin_id}\nBackup: {name}\n"
            f"Version: {backup.get('version') or 'unbekannt'}\n\n"
            "Die derzeit installierte Plugin-Version wird ersetzt. "
            "Wiederherstellung wirklich starten?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            result = self._ai_service().rollback_plugin(str(plugin_id), name)
            if not isinstance(result, dict):
                raise ValueError("Ungültige Rückmeldung des AI-Nodes.")
        except (AINodeConnectionError, RuntimeError, OSError, ValueError) as error:
            QMessageBox.warning(self, "Wiederherstellung fehlgeschlagen", str(error))
            return
        QMessageBox.information(
            self, "Wiederherstellung", "AI-Node hat die Wiederherstellung beantwortet."
        )
        self.load_selected_plugin_backups()
        self.load_ai_plugins()

    def delete_selected_backup(self, *_):
        plugin_id = self.backup_plugin_selector.currentData()
        backup = self._selected_backup()
        if not plugin_id or backup is None:
            return
        name = str(backup["name"])
        answer = QMessageBox.question(
            self,
            "Backup endgültig löschen",
            f"Plugin: {plugin_id}\nBackup: {name}\n"
            f"Version: {backup.get('version') or 'unbekannt'}\n\n"
            "Dieses Backup wird unwiderruflich gelöscht. Fortfahren?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            result = self._ai_service().delete_plugin_backup(str(plugin_id), name)
            if not isinstance(result, dict) or result.get("status") != "deleted":
                raise ValueError("AI-Node hat das Löschen nicht bestätigt.")
        except (AINodeConnectionError, RuntimeError, OSError, ValueError) as error:
            QMessageBox.warning(self, "Backup löschen fehlgeschlagen", str(error))
            return
        self.load_selected_plugin_backups()

    def _build_mediahub_tab(self):
        layout = QVBoxLayout(self.mediahub_tab)

        self.mediahub_status = QLabel("Katalog wird geladen …")
        self.mediahub_status.setWordWrap(True)
        layout.addWidget(self.mediahub_status)

        filters = QHBoxLayout()

        self.mediahub_search = QLineEdit()
        self.mediahub_search.setPlaceholderText(
            "Plugins durchsuchen …"
        )

        self.mediahub_category_filter = QComboBox()
        self.mediahub_category_filter.addItem("Alle Kategorien")

        self.mediahub_state_filter = QComboBox()
        self.mediahub_state_filter.addItems(
            [
                "Alle Status",
                "Nicht installiert",
                "Installiert",
                "Update verfügbar",
                "Manuelle Installation",
                "Noch nicht installierbar",
            ]
        )

        self.mediahub_updates_only = QCheckBox(
            "Nur Updates"
        )

        filters.addWidget(self.mediahub_search, 2)
        filters.addWidget(self.mediahub_category_filter, 1)
        filters.addWidget(self.mediahub_state_filter, 1)
        filters.addWidget(self.mediahub_updates_only)

        layout.addLayout(filters)

        self.mediahub_list = QListWidget()
        self.mediahub_list.currentRowChanged.connect(
            self._show_mediahub_plugin
        )
        layout.addWidget(self.mediahub_list, 2)

        self.mediahub_details = QTextEdit()
        self.mediahub_details.setReadOnly(True)
        layout.addWidget(self.mediahub_details, 1)

        buttons = QHBoxLayout()
        self.btn_mediahub_refresh = configure_button(
            QPushButton("Katalog neu laden"),
            "Lädt den aktuellen MediaHub-Plugin-Katalog.",
        )
        self.btn_mediahub_project = configure_button(
            QPushButton("GitHub-Seite öffnen"),
            "Öffnet die Projektseite des ausgewählten Plugins.",
        )
        self.btn_mediahub_changelog = configure_button(
            QPushButton("Changelog öffnen"),
            "Öffnet die Änderungsübersicht des ausgewählten Plugins.",
        )
        self.btn_mediahub_install = configure_button(
            QPushButton("Installieren"),
            "Installiert das ausgewählte Plugin oder zeigt die manuelle Anleitung.",
        )

        self.mediahub_search.textChanged.connect(
            self.apply_mediahub_filters
        )
        self.mediahub_category_filter.currentTextChanged.connect(
            self.apply_mediahub_filters
        )
        self.mediahub_state_filter.currentTextChanged.connect(
            self.apply_mediahub_filters
        )
        self.mediahub_updates_only.stateChanged.connect(
            self.apply_mediahub_filters
        )

        self.btn_mediahub_refresh.clicked.connect(
            self.load_mediahub_catalog
        )
        self.btn_mediahub_project.clicked.connect(
            self.open_selected_project
        )
        self.btn_mediahub_changelog.clicked.connect(
            self.open_selected_changelog
        )
        self.btn_mediahub_install.clicked.connect(
            self.install_selected_mediahub_plugin
        )

        buttons.addWidget(self.btn_mediahub_refresh)
        buttons.addStretch(1)
        buttons.addWidget(self.btn_mediahub_project)
        buttons.addWidget(self.btn_mediahub_changelog)
        buttons.addWidget(self.btn_mediahub_install)
        layout.addLayout(buttons)

    def _build_ai_tab(self):
        layout = QVBoxLayout(self.ai_tab)

        self.ai_status = QLabel("AI-Node wird geprüft …")
        self.ai_status.setWordWrap(True)
        layout.addWidget(self.ai_status)

        note = QLabel(
            "Hier werden installierte AI-Plugins des Raspberry-Pi-AI-Nodes "
            "und künftig veröffentlichte AI-Plugins aus dem GitHub-Katalog angezeigt."
        )
        note.setWordWrap(True)
        layout.addWidget(note)

        self.ai_catalog_status = QLabel("AI-Plugin-Store: Katalog noch nicht geladen.")
        self.ai_catalog_status.setWordWrap(True)
        layout.addWidget(self.ai_catalog_status)

        ai_filters = QHBoxLayout()

        self.ai_search = QLineEdit()
        self.ai_search.setPlaceholderText(
            "AI-Plugins durchsuchen …"
        )

        self.ai_state_filter = QComboBox()
        self.ai_state_filter.addItems(
            [
                "Alle Status",
                "Aktiviert",
                "Deaktiviert",
                "Geladen",
                "Nicht geladen",
                "Nicht installiert",
                "Fehler",
            ]
        )

        ai_filters.addWidget(self.ai_search, 2)
        ai_filters.addWidget(self.ai_state_filter, 1)
        layout.addLayout(ai_filters)

        self.ai_list = QListWidget()
        self.ai_list.currentRowChanged.connect(
            self._show_ai_plugin
        )
        layout.addWidget(self.ai_list, 2)

        self.ai_details = QTextEdit()
        self.ai_details.setReadOnly(True)
        layout.addWidget(self.ai_details, 1)

        buttons = QHBoxLayout()
        self.btn_ai_catalog_refresh = configure_button(
            QPushButton("AI-Katalog aktualisieren"),
            "Lädt den AI-Plugin-Katalog aus GitHub.",
        )
        self.btn_ai_install = configure_button(
            QPushButton("AI-Plugin installieren"),
            "Wählt ein AI-Plugin-ZIP aus und erstellt auf dem Pi einen Installationsplan.",
        )
        self.btn_ai_refresh = configure_button(
            QPushButton("AI-Plugins neu laden"),
            "Lädt den aktuellen Plugin-Status vom AI-Node.",
        )
        self.btn_ai_enable = configure_button(
            QPushButton("Aktivieren"),
            "Aktiviert das ausgewählte AI-Plugin auf dem Pi.",
        )
        self.btn_ai_disable = configure_button(
            QPushButton("Deaktivieren"),
            "Deaktiviert das ausgewählte AI-Plugin auf dem Pi.",
        )
        self.btn_ai_remove = configure_button(
            QPushButton("Entfernen"),
            "Entfernt das ausgewählte AI-Plugin mit Sicherung.",
        )

        self.ai_search.textChanged.connect(
            self.apply_ai_filters
        )
        self.btn_ai_catalog_refresh.clicked.connect(self.load_ai_catalog)
        self.ai_state_filter.currentTextChanged.connect(
            self.apply_ai_filters
        )

        self.btn_ai_install.clicked.connect(
            self.install_selected_ai_plugin
        )
        self.btn_ai_refresh.clicked.connect(self.load_ai_plugins)
        self.btn_ai_enable.clicked.connect(self.enable_selected_ai_plugin)
        self.btn_ai_disable.clicked.connect(self.disable_selected_ai_plugin)
        self.btn_ai_remove.clicked.connect(self.remove_selected_ai_plugin)

        buttons.addWidget(self.btn_ai_catalog_refresh)
        buttons.addWidget(self.btn_ai_install)
        buttons.addWidget(self.btn_ai_refresh)
        buttons.addStretch(1)
        buttons.addWidget(self.btn_ai_enable)
        buttons.addWidget(self.btn_ai_disable)
        buttons.addWidget(self.btn_ai_remove)
        layout.addLayout(buttons)

        self._set_ai_action_buttons(False)

    def _build_compute_tab(self):
        layout = QVBoxLayout(
            self.compute_tab
        )

        self.compute_store_status = QLabel(
            "Windows Compute Node wird geprüft …"
        )
        self.compute_store_status.setWordWrap(
            True
        )
        layout.addWidget(
            self.compute_store_status
        )

        node_row = QHBoxLayout()

        node_row.addWidget(
            QLabel("Zielknoten:")
        )

        self.compute_node_selector = (
            QComboBox()
        )

        self.compute_node_selector.currentIndexChanged.connect(
            self.load_compute_plugins
        )

        node_row.addWidget(
            self.compute_node_selector,
            1,
        )

        self.btn_compute_refresh = (
            configure_button(
                QPushButton(
                    "Neu laden"
                ),
                (
                    "Lädt Node-Status, "
                    "Capabilities und "
                    "passende Plugins neu."
                ),
            )
        )

        self.btn_compute_refresh.clicked.connect(
            self.load_compute_plugins
        )

        node_row.addWidget(
            self.btn_compute_refresh
        )

        layout.addLayout(
            node_row
        )

        self.compute_catalog_status = QLabel(
            "Windows-Plugin-Katalog "
            "noch nicht geladen."
        )
        self.compute_catalog_status.setWordWrap(
            True
        )

        layout.addWidget(
            self.compute_catalog_status
        )

        self.compute_search = QLineEdit()
        self.compute_search.setPlaceholderText(
            "Windows-Node-Plugins durchsuchen …"
        )
        self.compute_search.textChanged.connect(
            self.apply_compute_filters
        )

        layout.addWidget(
            self.compute_search
        )

        self.compute_list = QListWidget()
        self.compute_list.currentRowChanged.connect(
            self._show_compute_plugin
        )

        layout.addWidget(
            self.compute_list,
            2,
        )

        self.compute_details = QTextEdit()
        self.compute_details.setReadOnly(
            True
        )

        layout.addWidget(
            self.compute_details,
            1,
        )

        buttons = QHBoxLayout()

        self.btn_compute_install = (
            configure_button(
                QPushButton(
                    "Installieren"
                ),
                (
                    "Installiert das ausgewählte "
                    "Plugin auf dem Windows "
                    "Compute Node."
                ),
            )
        )

        # Wird im nächsten Schritt freigeschaltet,
        # sobald die Node-API Paket-Upload und
        # Installation unterstützt.
        self.btn_compute_install.setEnabled(
            False
        )

        buttons.addWidget(
            self.btn_compute_install
        )
        self.btn_compute_install.clicked.connect(
            self.install_selected_compute_plugin
        )
        self.btn_compute_uninstall = (
            configure_button(
                QPushButton(
                    "Deinstallieren"
                ),
                (
                    "Deinstalliert das ausgewählte "
                    "Plugin vom Windows Compute Node."
                ),
            )
        )

        self.btn_compute_uninstall.setEnabled(
            False
        )

        self.btn_compute_uninstall.clicked.connect(
            self.uninstall_selected_compute_plugin
        )

        buttons.addWidget(
            self.btn_compute_uninstall
        )

        model_button = configure_button(
            QPushButton("KI-Modell entfernen"),
            "Entfernt ein inaktives KI-Modell nach Sicherheitsabfrage vom ausgewählten Windows Compute Node.",
        )
        model_button.clicked.connect(self.remove_compute_model)
        buttons.addWidget(model_button)

        # Private Voice candidate is not in the public catalog yet. Keep its
        # configuration and maintenance inside the existing Windows plugin tab.
        self.btn_compute_voice = configure_button(
            QPushButton("Voice Assistant (DEV)"),
            "Sprachmodelle, CPU/CUDA, Status und privater Wartungsauftrag "
            "für den ausgewählten Windows Compute Node. Keine öffentliche Installation.",
        )
        self.btn_compute_voice.setEnabled(False)
        self.btn_compute_voice.clicked.connect(self.open_compute_voice_details)
        buttons.addWidget(self.btn_compute_voice)

        buttons.addStretch(1)

        layout.addLayout(
            buttons
        )

        note = QLabel(
            "Dieser Reiter verwendet denselben "
            "GitHub-AI-Plugin-Katalog wie der "
            "Raspberry-Pi-AI-Node. Angezeigt "
            "werden ausschließlich Plugins, "
            "deren Zielplattform und benötigte "
            "Capabilities zum ausgewählten "
            "Windows Compute Node passen."
        )
        note.setWordWrap(True)

        layout.addWidget(
            note
        )

    def open_compute_voice_details(self):
        node = self._selected_compute_node()
        if node is None or not node.enabled or not node.api_token:
            QMessageBox.warning(self, "Voice Assistant", "Bitte einen gekoppelten Windows Compute Node auswählen.")
            return
        from src.mediahub.gui.voice_model_details import VoiceModelDetails
        from src.mediahub.services.tool_service import ToolService

        # ToolService supplies the existing read-only runtime/model catalog;
        # plugin actions belong to this plugin interface, not the Tool-Center.
        VoiceModelDetails(ToolService(self.base_dir), self, node_id=node.node_id).exec()

    def _compute_service(
        self,
    ) -> ComputeNodeService:
        return ComputeNodeService(
            self.settings_service
        )

    def _reload_compute_nodes(
        self,
    ) -> None:
        current_id = (
            self.compute_node_selector
            .currentData()
        )

        service = self._compute_service()

        nodes = service.enabled_nodes()

        self.compute_node_selector.blockSignals(
            True
        )

        self.compute_node_selector.clear()

        wanted_index = -1

        for index, node in enumerate(
            nodes
        ):
            label = (
                node.name
                or node.node_id
                or node.host
            )

            if node.host:
                label += (
                    f" – {node.host}:"
                    f"{node.api_port}"
                )

            self.compute_node_selector.addItem(
                label,
                node.node_id,
            )

            if (
                current_id
                and node.node_id
                == current_id
            ):
                wanted_index = index

        if wanted_index >= 0:
            self.compute_node_selector.setCurrentIndex(
                wanted_index
            )

        self.compute_node_selector.blockSignals(
            False
        )

    def _selected_compute_node(
        self,
    ):
        node_id = str(
            self.compute_node_selector
            .currentData()
            or ""
        ).strip()

        if not node_id:
            return None

        return (
            self._compute_service()
            .find_node(node_id)
        )

    @staticmethod
    def _compute_capability_tags(
        capabilities: dict,
    ) -> set[str]:
        tags: set[str] = {
            "windows",
            "windows_compute",
            "cpu",
        }

        machine = str(
            capabilities.get(
                "machine"
            )
            or ""
        ).strip().lower()

        if machine:
            tags.add(machine)

        modes = capabilities.get(
            "execution_modes",
            [],
        )

        if isinstance(modes, list):
            tags.update(
                str(item).strip().lower()
                for item in modes
                if str(item).strip()
            )

        accelerators = capabilities.get(
            "accelerators",
            [],
        )

        if isinstance(
            accelerators,
            list,
        ):
            for device in accelerators:
                if not isinstance(
                    device,
                    dict,
                ):
                    continue

                tags.add("gpu")

                kind = str(
                    device.get("kind")
                    or ""
                ).strip().lower()

                vendor = str(
                    device.get("vendor")
                    or ""
                ).strip().lower()

                if kind:
                    tags.add(kind)

                if vendor:
                    tags.add(vendor)

                backends = device.get(
                    "backends",
                    [],
                )

                if isinstance(
                    backends,
                    list,
                ):
                    tags.update(
                        str(item)
                        .strip()
                        .lower()
                        for item in backends
                        if str(item).strip()
                    )

        return tags

    def _compute_platform_name(
        self,
        capabilities: dict,
    ) -> str:
        machine = str(
            capabilities.get(
                "machine"
            )
            or ""
        ).strip().lower()

        if machine in {
            "amd64",
            "x86_64",
        }:
            return "windows-amd64"

        if machine in {
            "arm64",
            "aarch64",
        }:
            return "windows-arm64"

        if machine:
            return (
                "windows-"
                + machine
            )

        return "windows"

    def load_compute_plugins(self):
        if not hasattr(
            self,
            "compute_node_selector",
        ):
            return

        self.compute_list.clear()
        self.compute_details.clear()

        self._reload_compute_nodes()

        node = self._selected_compute_node()
        self.btn_compute_voice.setEnabled(False)

        if node is None:
            self.compute_catalog_plugins = []
            self.compute_installed_plugins = []
            self.compute_store_status.setText(
                "Kein aktivierter Windows "
                "Compute Node konfiguriert."
            )
            self.compute_catalog_status.setText(
                "Verbinde zuerst einen Windows "
                "Compute Node unter "
                "Globale Einstellungen → "
                "KI-Verbindungen."
            )
            return

        client = (
            self._compute_service()
            .client_for(
                node,
                timeout=3.0,
            )
        )

        health = client.health()

        if not health.online:
            self.compute_catalog_plugins = []
            self.compute_installed_plugins = []
            self.compute_store_status.setText(
                "Windows Compute Node offline: "
                + health.message
            )
            return

        if not node.api_token:
            self.compute_catalog_plugins = []
            self.compute_installed_plugins = []
            self.compute_store_status.setText(
                "Windows Compute Node ist online, "
                "aber noch nicht gekoppelt."
            )
            return

        try:
            identity = client.identity()
            capabilities = (
                client.capabilities()
            )
            installed = client.plugins()
        except ComputeNodeConnectionError as error:
            self.compute_catalog_plugins = []
            self.compute_installed_plugins = []
            self.compute_store_status.setText(
                "Compute-Node-Daten konnten "
                f"nicht geladen werden: {error}"
            )
            return

        self.compute_capabilities = (
            capabilities
            if isinstance(
                capabilities,
                dict,
            )
            else {}
        )

        self.compute_installed_plugins = (
            installed
        )
        # Private plugin access remains possible when the public catalog is
        # unavailable or has no Voice entry. Authentication was checked above.
        self.btn_compute_voice.setEnabled(True)

        node_name = str(
            identity.get(
                "node_name"
            )
            or node.name
            or node.node_id
        )

        platform_name = (
            self._compute_platform_name(
                self.compute_capabilities
            )
        )

        tags = (
            self._compute_capability_tags(
                self.compute_capabilities
            )
        )

        try:
            full_catalog = (
                self.ai_catalog_service
                .fetch_catalog()
            )
        except (
            OSError,
            RuntimeError,
            ValueError,
        ) as error:
            self.compute_catalog_plugins = []
            self.compute_store_status.setText(
                f"● Online – {node_name}"
            )
            self.compute_catalog_status.setText(
                "AI-Plugin-Katalog konnte "
                f"nicht geladen werden: {error}"
            )
            return

        self.compute_catalog_plugins = [
            plugin
            for plugin in full_catalog
            if (
                plugin.supports_target(
                    "windows_compute"
                )
                and plugin.supports_platform(
                    platform_name
                )
                and plugin.capabilities_match(
                    tags
                )
            )
        ]

        self.compute_store_status.setText(
            f"● Online – {node_name} | "
            f"{platform_name} | "
            f"{len(installed)} installierte "
            "Node-Plugins"
        )

        self.compute_catalog_status.setText(
            f"{len(self.compute_catalog_plugins)} "
            "passende Windows-Node-Plugins "
            "im GitHub-Katalog."
        )

        self.apply_compute_filters()

    def apply_compute_filters(self):
        if not hasattr(
            self,
            "compute_list",
        ):
            return

        query = (
            self.compute_search
            .text()
            .strip()
            .lower()
        )

        plugins = [
            plugin
            for plugin
            in self.compute_catalog_plugins
            if (
                not query
                or query
                in plugin.name.lower()
                or query
                in plugin.plugin_id.lower()
                or query
                in plugin.description.lower()
            )
        ]

        self._filtered_compute_plugins = (
            plugins
        )

        self.compute_list.clear()

        installed_by_id = {
            str(
                item.get(
                    "plugin_id"
                )
                or item.get("id")
                or ""
            ): item
            for item
            in self.compute_installed_plugins
            if isinstance(
                item,
                dict,
            )
        }

        for plugin in plugins:
            installed = installed_by_id.get(
                plugin.plugin_id
            )

            if installed is None:
                state = (
                    "Nicht installiert"
                )
            else:
                installed_version = str(
                    installed.get(
                        "version"
                    )
                    or "?"
                )

                loaded = bool(
                    installed.get(
                        "loaded",
                        False,
                    )
                )
                load_error = installed.get(
                    "error"
                )

                if (
                    not loaded
                    and load_error
                ):
                    state = (
                        "Installiert – Ladefehler: "
                        f"v{installed_version}"
                    )

                    if (
                        self._version_parts(
                            plugin.version
                        )
                        > self._version_parts(
                            installed_version
                        )
                    ):
                        state += (
                            " · Update verfügbar: "
                            f"v{plugin.version}"
                        )

                elif (
                    self._version_parts(
                        plugin.version
                    )
                    > self._version_parts(
                        installed_version
                    )
                ):
                    state = (
                        "Update verfügbar: "
                        f"v{installed_version} "
                        f"→ v{plugin.version}"
                    )
                else:
                    state = (
                        "Installiert: "
                        f"v{installed_version}"
                    )

            item = QListWidgetItem(
                f"{plugin.name}  "
                f"v{plugin.version} – "
                f"{state}"
            )

            item.setData(
                Qt.ItemDataRole.UserRole,
                plugin.plugin_id,
            )

            self.compute_list.addItem(
                item
            )

        if plugins:
            self.compute_list.setCurrentRow(
                0
            )
        else:
            self.compute_details.setPlainText(
                "Für diesen Windows Compute "
                "Node passen aktuell keine "
                "veröffentlichten Plugins."
            )

    @staticmethod
    def _compute_plugin_action(
        plugin,
        installed,
    ) -> tuple[str, str, bool]:
        if installed is None:
            return (
                "Installieren",
                "installieren",
                False,
            )

        installed_version = str(
            installed.get("version")
            or ""
        ).strip()

        catalog_version = str(
            plugin.version
            or ""
        ).strip()

        if (
            installed_version
            and catalog_version
            and installed_version
            == catalog_version
        ):
            return (
                "Neu installieren",
                "neu installieren",
                True,
            )

        return (
            "Aktualisieren",
            "aktualisieren",
            True,
        )

    def _show_compute_plugin(
        self,
        row: int,
    ):
        plugins = getattr(
            self,
            "_filtered_compute_plugins",
            [],
        )

        if not 0 <= row < len(
            plugins
        ):
            self.compute_details.clear()
            self.btn_compute_install.setEnabled(
                False
            )
            self.btn_compute_uninstall.setEnabled(
                False
            )
            return

        plugin = plugins[row]

        installed = next(
            (
                item
                for item
                in self.compute_installed_plugins
                if isinstance(
                    item,
                    dict,
                )
                and str(
                    item.get(
                        "plugin_id"
                    )
                    or item.get("id")
                    or ""
                )
                == plugin.plugin_id
            ),
            None,
        )

        lines = [
            plugin.name,
            f"Version: {plugin.version}",
            "",
            plugin.description,
            "",
            "Ziele: "
            + ", ".join(
                plugin.targets
            ),
            "Plattformen: "
            + (
                ", ".join(
                    plugin.platforms
                )
                or "alle"
            ),
            "Benötigte Capabilities: "
            + (
                ", ".join(
                    plugin.required_capabilities
                )
                or "keine"
            ),
            "",
            "GitHub-Asset: "
            + (
                plugin.package_asset
                or "nicht angegeben"
            ),
        ]

        if installed:
            installed_version = str(
                installed.get("version")
                or "unbekannt"
            )
            loaded = bool(
                installed.get(
                    "loaded",
                    False,
                )
            )
            load_error = installed.get(
                "error"
            )

            lines.extend(
                [
                    "",
                    "Auf diesem Node installiert:",
                    installed_version,
                    (
                        "Status: Geladen"
                        if loaded
                        else "Status: Ladefehler"
                    ),
                ]
            )

            if load_error:
                lines.extend(
                    [
                        "",
                        f"Fehler: {load_error}",
                    ]
                )
        else:
            lines.extend(
                [
                    "",
                    (
                        "Auf diesem Node noch "
                        "nicht installiert."
                    ),
                ]
            )

        self.compute_details.setPlainText(
            "\n".join(lines)
        )

        can_install = (
            bool(plugin.package_asset)
            and bool(plugin.sha256_asset)
        )

        (
            action_label,
            _action_text,
            replace,
        ) = self._compute_plugin_action(
            plugin,
            installed,
        )

        self.btn_compute_install.setText(
            action_label
        )
        self.btn_compute_install.setEnabled(
            can_install
        )
        self.btn_compute_uninstall.setEnabled(
            replace
        )

    def _wait_regular_voice_restart(self, client, before, response, **kwargs):
        # The existing modal progress UI prevents a second install/remove request.
        dialog = QProgressDialog("Compute Node startet neu ...", "", 0, 0, self)
        dialog.setWindowTitle("Voice Assistant – Neustart")
        dialog.setCancelButton(None)
        dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
        dialog.setMinimumDuration(0)
        dialog.show()
        def progress(seconds):
            dialog.setLabelText(f"Voice-Ressourcen / Node-Neustart werden geprueft: {seconds} s\nNicht erneut installieren.")
            QApplication.processEvents()
        try:
            return client.wait_voice_release_restart(before, response, progress=progress, **kwargs)
        finally:
            dialog.close()

    def remove_compute_model(self):
        node = self._selected_compute_node()
        if node is None:
            return
        try:
            client = self._compute_service().client_for(node, timeout=60.0)
            options = client.interaktions_ki_model_options()
            current = options.get("configured_model")
            rows = [row for row in options.get("models", []) if current and row.get("present") and row["id"] != current]
            if not rows:
                QMessageBox.information(self, "KI-Modelle", "Keine entfernbaren Modelle vorhanden.")
                return
            labels = [row["name"] for row in rows]
            choice, accepted = QInputDialog.getItem(self, "KI-Modelle", "Nicht aktives Modell entfernen:", labels, 0, False)
            if not accepted:
                return
            if QMessageBox.question(self, "Modell entfernen", f"{choice} wirklich löschen?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            client.remove_interaktions_model(rows[labels.index(choice)]["id"])
            QMessageBox.information(self, "KI-Modelle", "Modell entfernt.")
        except Exception as exc:
            QMessageBox.warning(self, "KI-Modelle", str(exc))

    def uninstall_selected_compute_plugin(self):
        plugins = getattr(
            self,
            "_filtered_compute_plugins",
            [],
        )
        row = self.compute_list.currentRow()

        if not 0 <= row < len(plugins):
            return

        plugin = plugins[row]
        node = self._selected_compute_node()

        if node is None:
            QMessageBox.warning(
                self,
                "Windows-Node-Plugin",
                "Kein Windows Compute Node ausgewählt.",
            )
            return

        installed = next(
            (
                item
                for item
                in self.compute_installed_plugins
                if isinstance(item, dict)
                and str(
                    item.get("plugin_id")
                    or item.get("id")
                    or ""
                )
                == plugin.plugin_id
            ),
            None,
        )

        if installed is None:
            QMessageBox.information(
                self,
                "Windows-Node-Plugin",
                "Das Plugin ist auf diesem Node "
                "nicht installiert.",
            )
            self.load_compute_plugins()
            return

        answer = QMessageBox.question(
            self,
            "Plugin deinstallieren",
            (
                f"{plugin.name}\n\n"
                f"Node: {node.name}\n\n"
                "Soll dieses Plugin wirklich "
                "deinstalliert werden?"
            ),
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            client = (
                self._compute_service()
                .client_for(
                    node,
                    timeout=60.0,
                )
            )

            voice = plugin.plugin_id == "mediahub.voice_assistant"
            before = client.voice_release_status() if voice else None
            result = client.uninstall_plugin(
                plugin.plugin_id
            )
            if voice and result.get("restart_required") is True:
                result = self._wait_regular_voice_restart(client, before, result, action="remove")

        except (
            ComputeNodeConnectionError,
            RuntimeError,
            OSError,
            ValueError,
        ) as exc:
            QMessageBox.critical(
                self,
                "Deinstallation fehlgeschlagen",
                str(exc),
            )
            return

        if not result.get("uninstalled"):
            QMessageBox.critical(
                self,
                "Deinstallation fehlgeschlagen",
                (
                    "Der Windows Compute Node hat "
                    "die Deinstallation nicht bestätigt."
                ),
            )
            return

        QMessageBox.information(
            self,
            "Plugin deinstalliert",
            (
                f"{plugin.name} wurde vom "
                "Windows Compute Node "
                "deinstalliert."
            ),
        )

        self.load_compute_plugins()

    def install_selected_compute_plugin(self):
        plugins = getattr(
            self,
            "_filtered_compute_plugins",
            [],
        )
        row = self.compute_list.currentRow()

        if not 0 <= row < len(plugins):
            return

        plugin = plugins[row]
        node = self._selected_compute_node()

        if node is None:
            QMessageBox.warning(
                self,
                "Windows-Node-Plugin",
                "Kein Windows Compute Node ausgewählt.",
            )
            return

        installed = next(
            (
                item
                for item in self.compute_installed_plugins
                if isinstance(item, dict)
                and str(
                    item.get("plugin_id")
                    or item.get("id")
                    or ""
                )
                == plugin.plugin_id
            ),
            None,
        )

        (
            _action_label,
            action,
            replace,
        ) = self._compute_plugin_action(
            plugin,
            installed,
        )

        if action == "installieren":
            success_action = "installiert"
        elif action == "neu installieren":
            success_action = "neu installiert"
        else:
            success_action = "aktualisiert"


        lines = [
            f"Plugin: {plugin.name}",
            f"Version: {plugin.version}",
            (
                "Windows Compute Node: "
                f"{node.name or node.node_id}"
            ),
        ]

        if installed:
            lines.append(
                "Installierte Version: "
                + str(
                    installed.get("version")
                    or "unbekannt"
                )
            )

        lines.extend(
            [
                "",
                (
                    "MediaHub lädt das Plugin und "
                    "die SHA-256-Prüfsumme aus "
                    "dem Plugin-Katalog."
                ),
                (
                    "Das Paket wird vor der "
                    "Übertragung geprüft."
                ),
                "",
                f"Plugin jetzt {action}?",
            ]
        )

        answer = QMessageBox.question(
            self,
            "Windows-Node-Plugin",
            "\n".join(lines),
            (
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No
            ),
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            with tempfile.TemporaryDirectory(
                prefix="mediahub_compute_plugin_"
            ) as temp_dir:
                filename = (
                    Path(plugin.package_asset).name
                    or (
                        plugin.plugin_id
                        + ".mhaiplugin"
                    )
                )

                if not filename.lower().endswith(
                    ".mhaiplugin"
                ):
                    raise RuntimeError(
                        "Der Katalog verweist nicht "
                        "auf ein .mhaiplugin-Paket."
                    )

                package_path = str(
                    Path(temp_dir) / filename
                )

                (
                    verified_package,
                    sha256,
                ) = (
                    self.ai_catalog_service
                    .download_compute_package(
                        plugin,
                        package_path,
                    )
                )

                client = (
                    self._compute_service()
                    .client_for(
                        node,
                        timeout=(21600.0 if plugin.plugin_id in ("mediahub.interaktions_ki", "mediahub.voice_assistant")
                                 else 3600.0 if plugin.plugin_id == "mediahub.speech_to_text" else 60.0),
                    )
                )

                voice = plugin.plugin_id == "mediahub.voice_assistant"
                speech = plugin.plugin_id == "mediahub.speech_to_text"
                profile = "auto" if speech else "cpu"
                if voice:
                    profile, selected = QInputDialog.getItem(
                        self, "Voice Assistant – Runtime", "Installationsprofil:",
                        ["cpu", "cuda"], 0, False)
                    if not selected:
                        return
                model_id = None
                ki_profile = None
                if plugin.plugin_id == "mediahub.interaktions_ki" or voice:
                    options = client.interaktions_ki_model_options()
                    models = options.get("models")
                    if not isinstance(models, list) or not models:
                        raise RuntimeError("Node liefert keine KI-Modellauswahl.")
                    ids = [row["id"] for row in models]
                    labels = [row["name"] + (" – vorhanden" if row.get("present") is True else " – nicht vorhanden" if row.get("present") is False else "") for row in models]
                    if len(set(labels)) != len(labels):
                        raise RuntimeError("Mehrdeutige KI-Modellauswahl.")
                    current = options.get("configured_model")
                    if voice and current in ids:
                        model_id = current
                    else:
                        choice, accepted = QInputDialog.getItem(
                            self, "Interaktions-KI – Sprachmodell",
                            "LLM auswählen (nicht Whisper):", labels,
                            ids.index(current) if current in ids else 0, False)
                        if not accepted:
                            return
                        model_id = ids[labels.index(choice)]
                    if not voice:
                        ki_profile, accepted = QInputDialog.getItem(
                            self, "Interaktions-KI – Runtime", "Backend (CPU bei zu wenig VRAM auswählen):",
                            ["auto", "cpu", "cuda"], 0, False)
                        if not accepted:
                            return
                response = client.create_install_plan(
                    verified_package,
                    sha256=sha256,
                    replace=replace,
                    **({"speech_profile": profile} if voice or speech else {}),
                    **({"interaktions_ki_model": model_id} if model_id else {}),
                    **({"interaktions_ki_profile": ki_profile} if ki_profile else {}),
                )
                plan_id = str(response.get("plan_id") or "")
                package_info = response.get("package") or {}
                plan = response.get("plan") or {}
                if not plan_id or not isinstance(plan, dict) or not isinstance(package_info, dict):
                    raise RuntimeError("Windows Compute Node hat keinen gueltigen Installationsplan geliefert.")
                if str(package_info.get("sha256") or "").lower() != sha256.lower():
                    raise RuntimeError("Die Pruefsumme des Installationsplans stimmt nicht ueberein.")
                python_packages = plan.get("python_packages") or []
                plugin_dependencies = plan.get("plugin_dependencies") or []
                if not isinstance(python_packages, list) or not isinstance(plugin_dependencies, list):
                    raise RuntimeError("Ungueltige Abhaengigkeiten im Installationsplan.")
                steps = plan.get("installation_steps") or []
                if not isinstance(steps, list) or any(not isinstance(step, dict) for step in steps):
                    raise RuntimeError("Ungueltige Installationsschritte.")
                details = [
                    f"Plugin: {package_info.get('name') or plugin.name}",
                    f"Version: {package_info.get('version') or plugin.version}",
                    f"Windows Compute Node: {node.name or node.node_id}",
                    f"Aktion: {action}",
                    "",
                    "Python-Pakete (werden ggf. im isolierten Runtime-Ordner installiert):",
                    *([f"  - {item}" for item in python_packages] if python_packages else ["  Keine"]),
                    "",
                    "Benoetigte Node-Plugins (fehlende werden nach Freigabe installiert):",
                    *([f"  - {item.get('id', 'unbekannt')}" for item in plugin_dependencies if isinstance(item, dict)]
                      if plugin_dependencies else ["  Keine"]),
                    "",
                    "Geplante Installationsreihenfolge:",
                    *[f"  - {step.get('name') or step.get('plugin_id')} {step.get('version', '')}"
                      for step in steps],
                    "",
                    "Diese Installation und die angezeigten Abhaengigkeiten jetzt freigeben?",
                ]
                voice_ack = None
                try:
                    if speech:
                        selected_profile = plan.get("speech_install_profile")
                        cuda_packages = plan.get("speech_cuda_packages")
                        asset = plan.get("speech_runtime_asset")
                        if (package_info.get("plugin_id") != plugin.plugin_id
                                or selected_profile not in ("cpu", "cuda")
                                or not isinstance(cuda_packages, list)
                                or not isinstance(asset, str) or not asset):
                            raise RuntimeError("Node unterstuetzt den automatischen Speech-Plan nicht.")
                        if selected_profile == "cuda" and not cuda_packages:
                            raise RuntimeError("CUDA-Abhaengigkeiten fehlen im Installationsplan.")
                        details[5:5] = [
                            "Automatische Hardwareauswahl des Compute Nodes: " + selected_profile,
                            "Runtime-Paket: " + asset,
                            *["  - " + str(item) for item in cuda_packages],
                            "",
                        ]
                    ki_plan = plan.get("interaktions_ki_tools")
                    if plugin.plugin_id == "mediahub.interaktions_ki" or ki_plan is not None:
                        if not isinstance(ki_plan, dict) or ki_plan.get("model_id") != model_id:
                            raise RuntimeError("Installationsplan enthält nicht das ausgewählte KI-Modell.")
                        size = ((ki_plan.get("packages") or {}).get("model") or {}).get("size")
                        details[4:4] = [f"KI-Modell: {model_id}",
                            f"KI-Backend: {ki_plan.get('profile_selected', 'unbekannt')}",
                            *([f"Modellarchiv: {size / 1e9:.2f} GB"] if type(size) is int else [])]
                    if voice:
                        voice_plan = plan.get("voice_runtime")
                        if (package_info.get("plugin_id") != "mediahub.voice_assistant"
                                or not isinstance(voice_plan, dict)
                                or voice_plan.get("restart_required") is not True
                                or voice_plan.get("restart_available") is not True
                                or voice_plan.get("confirmation_header") != "X-Voice-License-Ack"
                                or voice_plan.get("confirmation_value") != "voice_model_terms_noncommercial_accepted"):
                            raise RuntimeError("Node unterstuetzt den regulaeren Voice-Installationsplan nicht.")
                        if not (voice_plan.get("public_download_ready") is True or voice_plan.get("local_asset_ready") is True):
                            raise RuntimeError("Voice-Runtime-Pakete sind fuer diese Installationsquelle noch nicht freigegeben.")
                        rows = voice_plan.get("packages")
                        if not isinstance(rows, list) or not rows or any(not isinstance(x, dict) for x in rows):
                            raise RuntimeError("Voice-Paketplan fehlt oder ist ungueltig.")
                        details = [
                            f"Plugin: {plugin.name} {package_info.get('version') or plugin.version}",
                            f"Node: {node.name or node.node_id}", f"Profil: {profile}",
                            "", "Abhaengigkeiten gemaess bestaetigtem Node-Plan:",
                            *[f"  - {x.get('plugin_id', 'unbekannt')}" for x in plan.get("installation_steps", []) if isinstance(x, dict)],
                            "", "Verwaltete Runtime- und Modellpakete:",
                            *[f"  - {x.get('asset', 'unbekannt')}" for x in rows],
                            "", str(voice_plan.get("model_license_notice") or ""),
                            "Die Sprachmodelle unterliegen ihren Originalbedingungen (insbesondere nichtkommerzielle Nutzung).",
                            "Ich akzeptiere diese Bedingungen und bestaetige Installation und automatischen Node-Neustart.",
                        ]
                    if voice and ki_plan is not None:
                        details.insert(3, f"KI-Modell: {model_id}")
                    approval = QMessageBox.question(
                        self, "Windows-Installationsplan", "\n".join(details),
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No,
                    )
                    if approval != QMessageBox.StandardButton.Yes:
                        return
                    if voice:
                        voice_ack = "voice_model_terms_noncommercial_accepted"
                        before = client.voice_release_status()
                        result = client.confirm_install_plan(plan_id, sha256, voice_license_ack=voice_ack)
                        result = self._wait_regular_voice_restart(
                            client, before, result, action="install", sha256=sha256,
                            plan_id=plan_id, version=str(package_info.get("version") or plugin.version))
                    else:
                        result = client.confirm_install_plan(plan_id, sha256)
                        if speech and result.get("installed") is True:
                            steps = result.get("installation_steps") or []
                            receipt = next((step.get("plugin") for step in steps
                                if isinstance(step, dict)
                                and isinstance(step.get("plugin"), dict)
                                and step["plugin"].get("plugin_id") == plugin.plugin_id), None)
                            runtime = (receipt or {}).get("python_runtime") or {}
                            loaded = next((item for item in result.get("plugins", [])
                                if isinstance(item, dict)
                                and item.get("plugin_id") == plugin.plugin_id), {})
                            if (loaded.get("loaded") is not True
                                    or runtime.get("ready") is not True
                                    or runtime.get("install_profile") != selected_profile
                                    or (selected_profile == "cuda"
                                        and (runtime.get("cuda") or {}).get("ready") is not True)):
                                raise RuntimeError(
                                    "Speech-Runtime wurde nicht als betriebsbereit bestaetigt."
                                )
                finally:
                    try:
                        client.cancel_install_plan(plan_id)
                    except ComputeNodeConnectionError:
                        pass

        except (
            ComputeNodeConnectionError,
            RuntimeError,
            OSError,
            ValueError,
        ) as error:
            QMessageBox.warning(
                self,
                "Windows-Node-Plugin",
                (
                    f"{plugin.name} konnte nicht "
                    f"{action} werden:\n{error}"
                ),
            )
            return

        if not bool(
            result.get("installed", False)
        ):
            QMessageBox.warning(
                self,
                "Windows-Node-Plugin",
                (
                    "Der Windows Compute Node hat "
                    "die Installation nicht als "
                    "erfolgreich bestätigt."
                ),
            )
            return

        QMessageBox.information(
            self,
            "Windows-Node-Plugin",
            (
                f"{plugin.name} wurde erfolgreich "
                f"{success_action}."

            ),
        )

        self.load_compute_plugins()

    def refresh(self):
        try:
            self.plugin_loader.discover()
        except Exception:
            pass
        self.load_mediahub_catalog()
        self.load_ai_catalog()
        self.load_ai_plugins()
        self.load_compute_plugins()

    def _tab_changed(self, index: int):
        current = self.tabs.widget(index)

        if current is self.ai_tab:
            self.load_ai_plugins()
        elif current is self.compute_tab:
            self.load_compute_plugins()
        elif current is self.backups_tab:
            self.load_backup_plugins()

    def _installed_mediahub_plugins(self) -> dict[str, object]:
        try:
            discovered = self.plugin_loader.discover()
        except Exception:
            return {}

        result = {}
        for plugin in discovered:
            plugin_id = str(
                getattr(plugin, "plugin_id", "")
                or getattr(plugin, "id", "")
            ).strip()
            if plugin_id:
                result[plugin_id] = plugin
        return result

    @staticmethod
    def _version_parts(value: str) -> tuple[int, ...]:
        parts = []
        for item in str(value).strip().lstrip("vV").split("."):
            digits = ""
            for character in item:
                if character.isdigit():
                    digits += character
                else:
                    break
            parts.append(int(digits or 0))
        return tuple(parts)

    def _mediahub_plugin_state(
        self,
        plugin: CatalogPlugin,
    ) -> tuple[str, str]:
        installed = self._installed_mediahub_plugins().get(
            plugin.plugin_id
        )
        if installed is None:
            return "not_installed", ""

        installed_version = str(
            getattr(installed, "version", "") or ""
        )
        if (
            self._version_parts(plugin.version)
            > self._version_parts(installed_version)
        ):
            return "update_available", installed_version

        return "installed", installed_version

    def _mediahub_state_text(
        self,
        plugin: CatalogPlugin,
    ) -> str:
        state, installed_version = self._mediahub_plugin_state(plugin)

        if state == "installed":
            return f"Installiert: v{installed_version}"
        if state == "update_available":
            return (
                f"Update verfügbar: v{installed_version} → "
                f"v{plugin.version}"
            )
        if plugin.manual_only:
            return "Manuelle Installation erforderlich"
        if not plugin.auto_install:
            return "Noch nicht installierbar"
        return "Nicht installiert"

    def load_mediahub_catalog(self):
        self.mediahub_list.clear()
        self.mediahub_details.clear()

        try:
            self.mediahub_plugins = (
                self.catalog_service.fetch_catalog()
            )
        except Exception as error:
            self.mediahub_plugins = []
            self.mediahub_status.setText(
                f"Plugin-Katalog konnte nicht geladen werden: {error}"
            )
            return

        categories = sorted(
            {
                str(
                    getattr(plugin, "category", "")
                    or "Erweiterung"
                )
                for plugin in self.mediahub_plugins
            }
        )

        current_category = self.mediahub_category_filter.currentText()
        self.mediahub_category_filter.blockSignals(True)
        self.mediahub_category_filter.clear()
        self.mediahub_category_filter.addItem("Alle Kategorien")
        self.mediahub_category_filter.addItems(categories)
        if current_category in categories:
            self.mediahub_category_filter.setCurrentText(
                current_category
            )
        self.mediahub_category_filter.blockSignals(False)

        self.apply_mediahub_filters()

    def apply_mediahub_filters(self):
        search = self.mediahub_search.text().strip().lower()
        category = self.mediahub_category_filter.currentText()
        state_filter = self.mediahub_state_filter.currentText()
        updates_only = self.mediahub_updates_only.isChecked()

        self.mediahub_list.clear()
        visible_plugins = []

        for plugin in self.mediahub_plugins:
            plugin_category = str(
                getattr(plugin, "category", "")
                or "Erweiterung"
            )
            state_text = self._mediahub_state_text(plugin)
            state_code, _ = self._mediahub_plugin_state(plugin)

            searchable = " ".join(
                [
                    plugin.name,
                    plugin.description,
                    plugin.plugin_id,
                    plugin_category,
                ]
            ).lower()

            if search and search not in searchable:
                continue

            if (
                category != "Alle Kategorien"
                and plugin_category != category
            ):
                continue

            if updates_only and state_code != "update_available":
                continue

            if state_filter == "Nicht installiert":
                if state_code != "not_installed" or (
                    plugin.manual_only or not plugin.auto_install
                ):
                    continue
            elif state_filter == "Installiert":
                if state_code != "installed":
                    continue
            elif state_filter == "Update verfügbar":
                if state_code != "update_available":
                    continue
            elif state_filter == "Manuelle Installation":
                if not plugin.manual_only:
                    continue
            elif state_filter == "Noch nicht installierbar":
                if plugin.manual_only or plugin.auto_install:
                    continue

            visible_plugins.append(plugin)

        self._filtered_mediahub_plugins = visible_plugins

        for plugin in visible_plugins:
            suffix = (
                " – manuelle Installation"
                if plugin.manual_only or not plugin.auto_install
                else ""
            )
            state_text = self._mediahub_state_text(plugin)
            item = QListWidgetItem(
                f"{plugin.name}  v{plugin.version}{suffix}\n"
                f"{state_text}"
            )
            item.setData(
                Qt.ItemDataRole.UserRole,
                plugin.plugin_id,
            )
            self.mediahub_list.addItem(item)

        self.mediahub_status.setText(
            f"{len(visible_plugins)} von "
            f"{len(self.mediahub_plugins)} Plugin(s) angezeigt."
        )

        if visible_plugins:
            self.mediahub_list.setCurrentRow(0)
        else:
            self.mediahub_details.setPlainText(
                "Keine Plugins passen zu den aktuellen Filtern."
            )

    def selected_mediahub_plugin(self) -> CatalogPlugin | None:
        row = self.mediahub_list.currentRow()
        plugins = getattr(
            self,
            "_filtered_mediahub_plugins",
            self.mediahub_plugins,
        )
        if 0 <= row < len(plugins):
            return plugins[row]
        return None

    def _show_mediahub_plugin(self, _row: int):
        plugin = self.selected_mediahub_plugin()

        if plugin is None:
            self.mediahub_details.clear()
            self.btn_mediahub_install.setEnabled(False)
            self.btn_mediahub_project.setEnabled(False)
            return

        state, installed_version = self._mediahub_plugin_state(plugin)
        self.btn_mediahub_project.setEnabled(bool(plugin.project_page))

        if state == "installed":
            self.btn_mediahub_install.setText("Bereits installiert")
            self.btn_mediahub_install.setEnabled(False)
        elif state == "update_available":
            self.btn_mediahub_install.setText(
                f"Auf v{plugin.version} aktualisieren"
            )
            self.btn_mediahub_install.setEnabled(
                plugin.auto_install and not plugin.manual_only
            )
        elif plugin.manual_only or not plugin.auto_install:
            self.btn_mediahub_install.setText(
                "Manuelle Installation anzeigen"
                if plugin.manual_only
                else "Noch nicht installierbar"
            )
            self.btn_mediahub_install.setEnabled(True)
        else:
            self.btn_mediahub_install.setText(
                "Herunterladen und installieren"
            )
            self.btn_mediahub_install.setEnabled(True)

        category = str(
            getattr(plugin, "category", "") or "Erweiterung"
        )
        minimum_version = str(
            getattr(plugin, "minimum_mediahub_version", "") or "-"
        )
        author = str(
            getattr(plugin, "author", "") or "MediaHub"
        )
        license_name = str(
            getattr(plugin, "license_name", "") or "-"
        )

        lines = [
            plugin.name,
            "",
            f"Status: {self._mediahub_state_text(plugin)}",
            f"Verfügbare Version: v{plugin.version}",
            (
                f"Installierte Version: v{installed_version}"
                if installed_version
                else "Installierte Version: -"
            ),
            f"Kategorie: {category}",
            f"Autor: {author}",
            f"Lizenz: {license_name}",
            f"Mindestens MediaHub: {minimum_version}",
            "",
            "Beschreibung:",
            plugin.description,
        ]

        note = str(plugin.manual_install_message or "").strip()
        if note:
            lines.extend(["", "Hinweis:", note])

        lines.extend(
            [
                "",
                "Projektseite:",
                plugin.project_page or "-",
            ]
        )

        self.mediahub_details.setPlainText("\n".join(lines))

    def install_selected_mediahub_plugin(self):
        plugin = self.selected_mediahub_plugin()
        if plugin is None:
            return

        if plugin.manual_only or not plugin.auto_install:
            self._show_manual_install(plugin)
            return

        try:
            package = self.catalog_service.download_plugin(plugin)
            ok, message = self.plugin_loader.install_mhplugin(package)
        except Exception as error:
            QMessageBox.warning(
                self,
                "Plugin installieren",
                str(error),
            )
            return

        dialog = (
            QMessageBox.information
            if ok
            else QMessageBox.warning
        )
        dialog(self, "Plugin installieren", message)

        if ok:
            try:
                self.plugin_loader.discover()
            except Exception:
                pass
            self.load_mediahub_catalog()

    def _show_manual_install(self, plugin: CatalogPlugin):
        box = QMessageBox(self)
        box.setWindowTitle(
            f"{plugin.name} manuell installieren"
        )
        box.setIcon(QMessageBox.Icon.Information)
        box.setText(
            f"{plugin.name} kann nicht automatisch über den "
            "Plugin-Store installiert werden."
        )
        box.setInformativeText(
            plugin.manual_install_message
            or (
                "Bitte lade die aktuelle .mhplugin-Datei von der "
                "offiziellen GitHub-Seite herunter und installiere "
                "sie anschließend im Plugin Center."
            )
        )

        github_button = box.addButton(
            "GitHub-Seite öffnen",
            QMessageBox.ButtonRole.ActionRole,
        )
        box.addButton(
            "Schließen",
            QMessageBox.ButtonRole.RejectRole,
        )
        box.exec()

        if box.clickedButton() is github_button:
            webbrowser.open(plugin.project_page)

    def open_selected_project(self):
        plugin = self.selected_mediahub_plugin()
        if plugin and plugin.project_page:
            webbrowser.open(plugin.project_page)

    def open_selected_changelog(self):
        plugin = self.selected_mediahub_plugin()
        if plugin is None or not plugin.project_page:
            return

        url = plugin.project_page.rstrip("/") + "/blob/main/CHANGELOG.md"
        if "/tree/main/" in plugin.project_page:
            url = plugin.project_page.replace(
                "/tree/main/",
                "/blob/main/",
            ).rstrip("/") + "/CHANGELOG.md"

        webbrowser.open(url)

    def load_ai_catalog(self):
        try:
            plugins = self.ai_catalog_service.fetch_catalog()
        except Exception as error:
            self.ai_catalog_plugins = []
            self.ai_catalog_status.setText(
                f"AI-Plugin-Store: Katalog konnte nicht geladen werden: {error}"
            )
            return

        self.ai_catalog_plugins = [
            plugin
            for plugin in plugins
            if plugin.supports_target("raspberry_pi")
        ]

        if not self.ai_catalog_plugins:
            self.ai_catalog_status.setText(
                "AI-Plugin-Store: Noch keine AI-Plugins verfügbar. "
                "Sobald AI-Plugins veröffentlicht werden, erscheinen sie automatisch hier."
            )
        else:
            self.ai_catalog_status.setText(
                f"AI-Plugin-Store: {len(self.ai_catalog_plugins)} Plugin(s) verfügbar."
            )

        self.load_ai_plugins()
    def install_selected_ai_plugin(self):
        row = self.ai_list.currentRow()

        plugins = getattr(
            self,
            "_filtered_ai_plugins",
            self.ai_plugins,
        )

        if 0 <= row < len(plugins):
            plugin = plugins[row]

            if (
                not bool(plugin.get("_installed", True))
                and plugin.get("_catalog_entry") is not None
            ):
                self.install_selected_ai_catalog_plugin()
                return

        self.install_ai_plugin_package()

    def install_selected_ai_catalog_plugin(self):
        row = self.ai_list.currentRow()

        plugins = getattr(
            self,
            "_filtered_ai_plugins",
            self.ai_plugins,
        )

        if not 0 <= row < len(plugins):
            QMessageBox.information(
                self,
                "AI-Plugin installieren",
                "Bitte zuerst ein AI-Plugin aus dem "
                "Katalog auswählen.",
            )
            return

        plugin = plugins[row]

        if bool(plugin.get("_installed", True)):
            QMessageBox.information(
                self,
                "AI-Plugin installieren",
                "Dieses AI-Plugin ist bereits auf dem "
                "AI-Node installiert.",
            )
            return

        catalog_entry = plugin.get("_catalog_entry")

        if catalog_entry is None:
            QMessageBox.warning(
                self,
                "AI-Plugin installieren",
                "Für dieses AI-Plugin ist kein gültiger "
                "Katalogeintrag verfügbar.",
            )
            return

        if not catalog_entry.supports_target(
            "raspberry_pi"
        ):
            QMessageBox.warning(
                self,
                "AI-Plugin installieren",
                "Dieses Plugin ist nicht für den "
                "Raspberry-Pi-AI-Node vorgesehen.",
            )
            return

        package_asset = str(
            catalog_entry.package_asset
        ).strip()

        if not package_asset:
            QMessageBox.warning(
                self,
                "AI-Plugin installieren",
                "Im AI-Plugin-Katalog fehlt das "
                "Paket-Asset.",
            )
            return

        temp_dir = (
            Path(tempfile.gettempdir())
            / "mediahub-ai-plugin-store"
        )
        temp_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        package_path = temp_dir / Path(
            package_asset
        ).name

        try:
            downloaded_path, _ = (
                self.ai_catalog_service
                .download_compute_package(
                    catalog_entry,
                    str(package_path),
                )
            )
        except Exception as error:
            QMessageBox.warning(
                self,
                "AI-Plugin herunterladen",
                "Das AI-Plugin konnte nicht sicher "
                "heruntergeladen werden.\n\n"
                f"{error}",
            )
            return

        self._install_ai_plugin_path(
            downloaded_path
        )

    def install_ai_plugin_package(self):
        package_path, _ = QFileDialog.getOpenFileName(
            self,
            "AI-Plugin-Paket auswählen",
            str(Path.home()),
            "AI-Plugin-Pakete (*.mhaiplugin *.zip)",
        )
        if not package_path:
            return

        self._install_ai_plugin_path(package_path)

    def _install_ai_plugin_path(
        self,
        package_path: str | Path,
    ) -> bool:
        if not self._ensure_ai_node_ready_for_install():
            return False

        service = self._ai_service()

        try:
            response = service.create_install_plan(package_path)
        except Exception as error:
            QMessageBox.warning(
                self,
                "AI-Plugin prüfen",
                str(error),
            )
            return False

        plan_id = str(response.get("plan_id") or "")
        package = response.get("package", {})
        plan = response.get("plan", {})
        sha256 = str(
            package.get("sha256")
            if isinstance(package, dict)
            else ""
        )

        if not plan_id or not sha256:
            QMessageBox.warning(
                self,
                "AI-Plugin prüfen",
                "Der AI-Node hat keinen gültigen "
                "Installationsplan zurückgegeben.",
            )
            return False

        if not self._confirm_plan_dialog(package, plan):
            try:
                service.cancel_install_plan(plan_id)
            except Exception:
                pass
            return False

        actions = (
            plan.get("actions", [])
            if isinstance(plan, dict)
            else []
        )

        if actions:
            execute_answer = QMessageBox.question(
                self,
                "Voraussetzungen installieren",
                "Der Installationsplan enthält noch "
                "Voraussetzungen.\n\n"
                "MediaHub darf jetzt ausschließlich "
                "freigegebene Python-Pakete auf dem "
                "AI-Node installieren. Systemtools und "
                "weitere AI-Plugins werden nicht "
                "automatisch installiert.\n\n"
                "Freigegebene Schritte jetzt ausführen?",
            )

            if (
                execute_answer
                != QMessageBox.StandardButton.Yes
            ):
                try:
                    service.cancel_install_plan(plan_id)
                except Exception:
                    pass
                return False

            try:
                response = service.execute_install_plan(
                    plan_id
                )
            except Exception as error:
                QMessageBox.warning(
                    self,
                    "Voraussetzungen installieren",
                    str(error),
                )
                return False

            plan = response.get("plan", {})

            ready_for_confirmation = (
                response.get("status") == "ready_for_confirmation"
            )

            if not ready_for_confirmation and not self._plan_ready(plan):
                QMessageBox.warning(
                    self,
                    "AI-Plugin noch nicht installierbar",
                    self._format_pending_plan(plan),
                )
                return False

        plugin_id = str(
            package.get("plugin_id") or ""
        ) if isinstance(package, dict) else ""

        if not plugin_id:
            QMessageBox.warning(
                self,
                "AI-Plugin installieren",
                "Die Plugin-ID fehlt im Installationsplan.",
            )
            return False

        confirm_error = None
        try:
            result = service.confirm_install_plan(
                plan_id,
                sha256,
            )
        except Exception as error:
            confirm_error = error
            if "zeitüberschreitung" not in str(error).lower():
                QMessageBox.warning(
                    self,
                    "AI-Plugin installieren",
                    str(error),
                )
                return False
            result = {}

        import time
        from PySide6.QtWidgets import QApplication

        deadline = time.monotonic() + 60.0
        plugin = {}
        last_error = None

        while True:
            try:
                installed = service.list_plugins()
                for candidate in installed:
                    if (
                        isinstance(candidate, dict)
                        and str(candidate.get("id") or candidate.get("plugin_id") or "")
                        == plugin_id
                    ):
                        plugin = candidate
                        break

                if plugin:
                    if plugin.get("error"):
                        last_error = str(plugin["error"])
                        break
                    if (
                        plugin.get("enabled") is True
                        and plugin.get("loaded") is True
                    ):
                        break
            except Exception as error:
                last_error = str(error)

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break

            QApplication.processEvents()
            time.sleep(min(2.0, remaining))
        else:
            pass

        if not (
            plugin.get("enabled") is True
            and plugin.get("loaded") is True
            and not plugin.get("error")
        ):
            details = last_error or str(confirm_error or "Plugin nicht bereit.")
            QMessageBox.warning(
                self,
                "AI-Plugin installieren",
                "Die Installation konnte nicht als abgeschlossen "
                f"bestätigt werden.\n\n{details}",
            )
            return False

        name = (
            str(
                plugin.get("name")
                or plugin.get("id")
                or "AI-Plugin"
            )
            if isinstance(plugin, dict)
            else "AI-Plugin"
        )

        QMessageBox.information(
            self,
            "AI-Plugin installieren",
            f"{name} wurde erfolgreich auf dem "
            "AI-Node installiert.",
        )

        self.load_ai_plugins()
        return True

    def _confirm_plan_dialog(
        self,
        package: object,
        plan: object,
    ) -> bool:
        package_data = package if isinstance(package, dict) else {}
        plan_data = plan if isinstance(plan, dict) else {}

        lines = [
            f"Name: {package_data.get('name', 'unbekannt')}",
            f"Plugin-ID: {package_data.get('plugin_id', 'unbekannt')}",
            f"Version: {package_data.get('version', 'unbekannt')}",
            f"Typ: {package_data.get('type', 'unbekannt')}",
            f"SHA-256: {package_data.get('sha256', 'unbekannt')}",
            "",
            f"Lizenz vorhanden: {'Ja' if plan_data.get('license_present') else 'Nein'}",
        ]

        warnings = plan_data.get("warnings", [])
        if isinstance(warnings, list) and warnings:
            lines.extend(["", "Warnungen:"])
            lines.extend(f"- {warning}" for warning in warnings)

        actions = plan_data.get("actions", [])
        if isinstance(actions, list) and actions:
            lines.extend(["", "Noch erforderliche Schritte:"])
            for action in actions:
                if not isinstance(action, dict):
                    continue
                lines.append(
                    f"- {action.get('type', 'unbekannt')}: "
                    f"{action.get('name', 'unbekannt')} "
                    f"({action.get('reason', 'keine Begründung')})"
                )
        else:
            lines.extend(["", "Keine weiteren Voraussetzungen erforderlich."])

        answer = QMessageBox.question(
            self,
            "AI-Plugin-Installationsplan bestätigen",
            "\n".join(lines)
            + "\n\nSoll dieser Installationsplan verwendet werden?",
        )
        return answer == QMessageBox.StandardButton.Yes

    @staticmethod
    def _plan_ready(plan: object) -> bool:
        if not isinstance(plan, dict):
            return False
        actions = plan.get("actions", [])
        return bool(plan.get("ready_without_changes", False)) or not actions

    @staticmethod
    def _format_pending_plan(plan: object) -> str:
        if not isinstance(plan, dict):
            return "Der aktualisierte Installationsplan ist ungültig."

        actions = plan.get("actions", [])
        lines = [
            "Es sind noch Voraussetzungen offen, die MediaHub "
            "nicht automatisch installieren darf:",
            "",
        ]
        if isinstance(actions, list):
            for action in actions:
                if isinstance(action, dict):
                    lines.append(
                        f"- {action.get('type', 'unbekannt')}: "
                        f"{action.get('name', 'unbekannt')} "
                        f"({action.get('reason', 'keine Begründung')})"
                    )
        return "\n".join(lines)

    def _ensure_ai_node_ready_for_install(self) -> bool:
        """Prüft den AI-Node und installiert oder repariert ihn bei Bedarf."""

        settings = self.settings_service.load()
        if not isinstance(settings, dict):
            settings = {}

        ai = settings.get("ai")
        if not isinstance(ai, dict):
            ai = {}

        try:
            service = AINodeService.from_settings(
                settings,
                timeout=4.0,
            )
            health = service.health()

            if health.online:
                try:
                    service.list_plugins()
                except AINodeConnectionError as error:
                    message = str(error)
                    if "HTTP 401" in message or "HTTP 403" in message:
                        QMessageBox.warning(
                            self,
                            "AI-Node Authentifizierung",
                            "Der Raspberry-Pi-AI-Node ist erreichbar, aber "
                            "die Authentifizierung ist fehlgeschlagen.\n\n"
                            f"{message}\n\n"
                            "Bitte das gespeicherte AI-Node-API-Token in den "
                            "globalen Einstellungen prüfen. Der AI-Node wird "
                            "nicht automatisch neu installiert.",
                        )
                        return False
                    raise

                return True

        except AINodeConnectionError as error:
            message = str(error)
            if "HTTP 401" in message or "HTTP 403" in message:
                QMessageBox.warning(
                    self,
                    "AI-Node Authentifizierung",
                    "Der Raspberry-Pi-AI-Node ist erreichbar, aber "
                    "die Authentifizierung ist fehlgeschlagen.\n\n"
                    f"{message}\n\n"
                    "Bitte das gespeicherte AI-Node-API-Token in den "
                    "globalen Einstellungen prüfen. Der AI-Node wird "
                    "nicht automatisch neu installiert.",
                )
                return False
        except Exception as error:
            QMessageBox.warning(
                self,
                "AI-Node prüfen",
                "Beim Prüfen des Raspberry-Pi-AI-Nodes ist ein "
                f"unerwarteter Fehler aufgetreten:\n{error}",
            )
            return False

        host = str(ai.get("node_host") or "").strip()
        if not host:
            host, accepted = QInputDialog.getText(
                self,
                "AI-Node einrichten",
                "IP-Adresse oder Hostname des Raspberry Pi:",
            )
            host = str(host).strip()
            if not accepted or not host:
                return False

        username = str(
            ai.get("ssh_username") or "mediahub"
        ).strip() or "mediahub"

        username, accepted = QInputDialog.getText(
            self,
            "AI-Node einrichten",
            "SSH-Benutzer:",
            QLineEdit.EchoMode.Normal,
            username,
        )
        username = str(username).strip()
        if not accepted or not username:
            return False

        password, accepted = QInputDialog.getText(
            self,
            "AI-Node einrichten",
            "SSH-Passwort (wird nicht gespeichert):",
            QLineEdit.EchoMode.Password,
        )
        if not accepted or not password:
            return False

        ssh_port = int(ai.get("ssh_port") or 22)
        api_port = int(ai.get("api_port") or 8765)
        install_path = str(
            ai.get("install_path")
            or "/opt/mediahub/ai-node"
        ).strip()

        answer = QMessageBox.question(
            self,
            "AI-Node automatisch einrichten",
            "Der AI-Node ist über die REST-API nicht erreichbar.\n\n"
            "MediaHub prüft den Raspberry Pi jetzt über SSH und wird "
            "den AI-Node bei Bedarf installieren oder reparieren.\n\n"
            "Fortfahren?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return False

        progress = QProgressDialog(
            "Der MediaHub-AI-Node wird auf dem Raspberry Pi eingerichtet.\n\n"
            "Die erste Installation kann je nach Internetverbindung und "
            "Geschwindigkeit des Raspberry Pi mehrere Minuten dauern.\n\n"
            "Bitte MediaHub währenddessen nicht schließen.",
            "",
            0,
            0,
            self,
        )
        progress.setWindowTitle("MediaHub-AI-Node wird eingerichtet")
        progress.setCancelButton(None)
        progress.setMinimumDuration(0)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.setWindowModality(Qt.WindowModality.ApplicationModal)
        progress.show()
        QApplication.processEvents()

        try:
            progress.setLabelText(
                "SSH-Verbindung hergestellt.\n"
                "AI-Node wird geprüft, installiert oder repariert ...\n\n"
                "Dieser Vorgang kann mehrere Minuten dauern."
            )
            QApplication.processEvents()

            provisioner = AINodeProvisioningService(
                host=host,
                ssh_port=ssh_port,
                username=username,
                password=password,
                project_dir=install_path,
                timeout=15.0,
            )
            result = provisioner.ensure_ready()

            progress.setLabelText(
                "AI-Node wurde eingerichtet.\n"
                "API-Token und Verbindung werden geprüft ..."
            )
            QApplication.processEvents()
        except AINodeProvisioningError as error:
            progress.close()
            QMessageBox.warning(
                self,
                "AI-Node einrichten",
                str(error),
            )
            return False
        except Exception as error:
            progress.close()
            QMessageBox.warning(
                self,
                "AI-Node einrichten",
                "Die automatische Einrichtung ist fehlgeschlagen:\n"
                f"{error}",
            )
            return False

        token = str(result.api_token or "").strip()
        if not token:
            progress.close()
            QMessageBox.warning(
                self,
                "AI-Node einrichten",
                "Der AI-Node wurde eingerichtet, aber MediaHub hat "
                "kein API-Token erhalten.",
            )
            return False

        ai.update(
            {
                "node_enabled": True,
                "node_host": host,
                "api_port": api_port,
                "api_token": token,
                "ssh_port": ssh_port,
                "ssh_username": username,
                "install_path": install_path,
            }
        )
        settings["ai"] = ai
        self.settings_service.save(settings)

        try:
            service = AINodeService.from_settings(
                settings,
                timeout=12.0,
            )
            health = service.health()
            if not health.online:
                raise RuntimeError(health.message)
            service.list_plugins()
        except Exception as error:
            progress.close()
            QMessageBox.warning(
                self,
                "AI-Node einrichten",
                "Der AI-Node wurde installiert, aber die abschließende "
                f"Verbindungsprüfung ist fehlgeschlagen:\n{error}",
            )
            return False

        progress.close()

        QMessageBox.information(
            self,
            "AI-Node einrichten",
            "Der AI-Node ist installiert, verbunden und für die "
            "Plugin-Installation bereit.",
        )
        return True

    def _ai_service(self) -> AINodeService:
        return AINodeService.from_settings(
            self.settings_service.load(),
            timeout=8.0,
        )

    def selected_ai_plugin(self) -> dict | None:
        row = self.ai_list.currentRow()
        plugins = getattr(
            self,
            "_filtered_ai_plugins",
            self.ai_plugins,
        )
        if 0 <= row < len(plugins):
            return plugins[row]
        return None

    def _selected_ai_plugin_id(self) -> str:
        plugin = self.selected_ai_plugin()
        if plugin is None:
            return ""
        return str(
            plugin.get("id")
            or plugin.get("plugin_id")
            or ""
        ).strip()

    def _set_ai_action_buttons(self, enabled: bool):
        self.btn_ai_enable.setEnabled(enabled)
        self.btn_ai_disable.setEnabled(enabled)
        self.btn_ai_remove.setEnabled(enabled)

    def enable_selected_ai_plugin(self):
        plugin_id = self._selected_ai_plugin_id()
        if not plugin_id:
            return

        try:
            self._ai_service().enable_plugin(plugin_id)
        except Exception as error:
            QMessageBox.warning(
                self,
                "AI-Plugin aktivieren",
                str(error),
            )
            return

        QMessageBox.information(
            self,
            "AI-Plugin aktivieren",
            f"AI-Plugin aktiviert: {plugin_id}",
        )
        self.load_ai_plugins()

    def disable_selected_ai_plugin(self):
        plugin_id = self._selected_ai_plugin_id()
        if not plugin_id:
            return

        try:
            self._ai_service().disable_plugin(plugin_id)
        except Exception as error:
            QMessageBox.warning(
                self,
                "AI-Plugin deaktivieren",
                str(error),
            )
            return

        QMessageBox.information(
            self,
            "AI-Plugin deaktivieren",
            f"AI-Plugin deaktiviert: {plugin_id}",
        )
        self.load_ai_plugins()

    def remove_selected_ai_plugin(self):
        plugin = self.selected_ai_plugin()
        plugin_id = self._selected_ai_plugin_id()
        if plugin is None or not plugin_id:
            return

        name = str(plugin.get("name") or plugin_id)
        answer = QMessageBox.question(
            self,
            "AI-Plugin entfernen",
            f"{name} wirklich vom Raspberry-Pi-AI-Node entfernen?\n\n"
            "Vor dem Entfernen wird auf dem Pi automatisch eine Sicherung angelegt.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            result = self._ai_service().remove_plugin(
                plugin_id,
                create_backup=True,
            )
        except Exception as error:
            QMessageBox.warning(
                self,
                "AI-Plugin entfernen",
                str(error),
            )
            return

        backup_created = bool(result.get("backup_created", False))
        message = f"AI-Plugin entfernt: {name}"
        if backup_created:
            message += "\nEine Sicherung wurde auf dem Pi angelegt."

        QMessageBox.information(
            self,
            "AI-Plugin entfernen",
            message,
        )
        self.load_ai_plugins()

    def load_ai_plugins(self):
        self.ai_list.clear()
        self.ai_details.clear()
        self._set_ai_action_buttons(False)

        settings = self.settings_service.load()
        service = AINodeService.from_settings(
            settings,
            timeout=5.0,
        )
        health = service.health()

        if not health.online:
            self.ai_plugins = []
            self._filtered_ai_plugins = []
            self.ai_status.setText(
                "AI-Node offline oder nicht eingerichtet: "
                f"{health.message}"
            )
            self.ai_details.setPlainText(
                "Prüfe die Verbindung unter "
                "Globale Einstellungen → KI-Verbindungen."
            )
            return

        self.ai_status.setText(
            f"AI-Node online – Status: {health.status}, "
            f"Version: {health.version}"
        )

        try:
            installed_plugins = service.list_plugins()
        except Exception as error:
            self.ai_plugins = []
            self._filtered_ai_plugins = []
            self.ai_details.setPlainText(
                "AI-Plugin-Liste konnte nicht geladen werden:\n"
                f"{error}"
            )
            return

        installed_by_id = {}

        for plugin in installed_plugins:
            if not isinstance(plugin, dict):
                continue

            plugin_data = dict(plugin)
            plugin_id = str(
                plugin_data.get("id")
                or plugin_data.get("plugin_id")
                or ""
            ).strip()

            if not plugin_id:
                continue

            plugin_data["_installed"] = True
            installed_by_id[plugin_id] = plugin_data

        combined_plugins = list(installed_by_id.values())

        for catalog_plugin in getattr(
            self,
            "ai_catalog_plugins",
            [],
        ):
            plugin_id = str(catalog_plugin.plugin_id).strip()

            if not plugin_id:
                continue

            if plugin_id in installed_by_id:
                installed_by_id[plugin_id]["_catalog_entry"] = catalog_plugin
                continue

            combined_plugins.append(
                {
                    "id": plugin_id,
                    "plugin_id": plugin_id,
                    "name": catalog_plugin.name,
                    "version": catalog_plugin.version,
                    "type": "AI-Node-Plugin",
                    "enabled": False,
                    "loaded": False,
                    "error": None,
                    "description": catalog_plugin.description,
                    "_installed": False,
                    "_catalog_entry": catalog_plugin,
                }
            )

        self.ai_plugins = combined_plugins
        self.apply_ai_filters()
    def apply_ai_filters(self):
        search = self.ai_search.text().strip().lower()
        state_filter = self.ai_state_filter.currentText()

        self.ai_list.clear()
        self.ai_details.clear()
        self._set_ai_action_buttons(False)

        visible_plugins = []

        for plugin in self.ai_plugins:
            plugin_id = str(
                plugin.get("id")
                or plugin.get("plugin_id")
                or "unbekannt"
            )
            name = str(plugin.get("name") or plugin_id)
            version = str(plugin.get("version") or "unbekannt")
            plugin_type = str(
                plugin.get("type")
                or plugin.get("plugin_type")
                or "unbekannt"
            )

            installed = bool(plugin.get("_installed", True))
            enabled = bool(plugin.get("enabled", False))
            loaded = bool(plugin.get("loaded", False))
            error = plugin.get("error")

            searchable = " ".join(
                [
                    plugin_id,
                    name,
                    version,
                    plugin_type,
                    str(plugin.get("description") or ""),
                    str(error or ""),
                ]
            ).lower()

            if search and search not in searchable:
                continue

            if state_filter == "Aktiviert" and (
                not installed or not enabled
            ):
                continue

            if state_filter == "Deaktiviert" and (
                not installed or enabled
            ):
                continue

            if state_filter == "Geladen" and (
                not installed or not loaded
            ):
                continue

            if state_filter == "Nicht geladen" and (
                not installed or loaded
            ):
                continue

            if state_filter == "Nicht installiert" and installed:
                continue

            if state_filter == "Fehler" and (
                not installed or not error
            ):
                continue

            visible_plugins.append(plugin)

        self._filtered_ai_plugins = visible_plugins

        for plugin in visible_plugins:
            plugin_id = str(
                plugin.get("id")
                or plugin.get("plugin_id")
                or "unbekannt"
            )
            name = str(plugin.get("name") or plugin_id)
            version = str(plugin.get("version") or "unbekannt")

            installed = bool(plugin.get("_installed", True))
            enabled = bool(plugin.get("enabled", False))
            loaded = bool(plugin.get("loaded", False))
            error = plugin.get("error")

            if installed:
                states = [
                    "aktiviert" if enabled else "deaktiviert",
                    "geladen" if loaded else "nicht geladen",
                ]

                if error:
                    states.append("Fehler")
            else:
                states = ["nicht installiert"]

            item = QListWidgetItem(
                f"{name}  v{version} – {', '.join(states)}"
            )
            item.setData(
                Qt.ItemDataRole.UserRole,
                plugin_id,
            )
            self.ai_list.addItem(item)

        total = len(self.ai_plugins)
        visible = len(visible_plugins)
        current_status = self.ai_status.text().split(" | ")[0]

        self.ai_status.setText(
            f"{current_status} | "
            f"{visible} von {total} AI-Plugin(s) angezeigt"
        )

        if visible_plugins:
            self.ai_list.setCurrentRow(0)
        elif total:
            self.ai_details.setPlainText(
                "Keine AI-Plugins passen zu den aktuellen Filtern."
            )
        else:
            self.ai_details.setPlainText(
                "Der AI-Node ist online, aber es sind noch "
                "keine AI-Plugins installiert oder im Katalog verfügbar."
            )
    def _show_ai_plugin(self, row: int):
        plugins = getattr(
            self,
            "_filtered_ai_plugins",
            self.ai_plugins,
        )

        if not 0 <= row < len(plugins):
            self.ai_details.clear()
            self._set_ai_action_buttons(False)
            self.btn_ai_install.setText(
                "AI-Plugin installieren"
            )
            self.btn_ai_install.setToolTip(
                "Wählt ein AI-Plugin-Paket aus und erstellt "
                "auf dem Pi einen Installationsplan."
            )
            return

        plugin = plugins[row]

        installed = bool(plugin.get("_installed", True))
        enabled = bool(plugin.get("enabled", False))
        loaded = bool(plugin.get("loaded", False))

        plugin_id = str(
            plugin.get("id")
            or plugin.get("plugin_id")
            or "unbekannt"
        )
        name = str(plugin.get("name") or plugin_id)
        version = str(plugin.get("version") or "unbekannt")
        plugin_type = str(
            plugin.get("type")
            or plugin.get("plugin_type")
            or "unbekannt"
        )

        catalog_entry = plugin.get("_catalog_entry")

        if installed:
            self._set_ai_action_buttons(True)
            self.btn_ai_enable.setEnabled(not enabled)
            self.btn_ai_disable.setEnabled(enabled)

            self.btn_ai_install.setText(
                "AI-Plugin installieren"
            )
            self.btn_ai_install.setToolTip(
                "Wählt ein AI-Plugin-Paket aus und erstellt "
                "auf dem Pi einen Installationsplan."
            )

            lines = [
                name,
                f"Plugin-ID: {plugin_id}",
                f"Version: {version}",
                f"Typ: {plugin_type}",
                "Status: Installiert",
                f"Aktiviert: {'Ja' if enabled else 'Nein'}",
                f"Geladen: {'Ja' if loaded else 'Nein'}",
                "Ziel: Raspberry Pi AI-Node",
            ]
        else:
            self._set_ai_action_buttons(False)

            if catalog_entry is not None:
                self.btn_ai_install.setText(
                    "Aus Katalog installieren"
                )
                self.btn_ai_install.setToolTip(
                    "Lädt das ausgewählte AI-Plugin aus dem "
                    "Katalog, prüft SHA-256 und erstellt "
                    "anschließend auf dem Pi den "
                    "Installationsplan."
                )
            else:
                self.btn_ai_install.setText(
                    "AI-Plugin installieren"
                )
                self.btn_ai_install.setToolTip(
                    "Wählt ein AI-Plugin-Paket aus und erstellt "
                    "auf dem Pi einen Installationsplan."
                )

            lines = [
                name,
                f"Plugin-ID: {plugin_id}",
                f"Version: {version}",
                f"Typ: {plugin_type}",
                "Status: Nicht installiert",
                "Ziel: Raspberry Pi AI-Node",
            ]

            description = str(
                plugin.get("description")
                or ""
            ).strip()

            if description:
                lines.extend(
                    [
                        "",
                        description,
                    ]
                )

        error = plugin.get("error")
        if error:
            lines.extend(
                [
                    "",
                    f"Fehler: {error}",
                ]
            )

        self.ai_details.setPlainText("\n".join(lines))
