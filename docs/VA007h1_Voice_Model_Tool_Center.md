# VA-007h.1 – DEV-Sprachmodelle im bestehenden Tool-Center

Vier optionale Modellpakete, sieben festgeschriebene Originaldateien. Die Modelldefinitionen sind getrennt von ausführbaren Tools und den automatischen Installations-/Updatepfaden. Das Tool-Center zeigt Metadaten und eine explizit gewählte lokale Node-Runtime. Die SHA256-Prüfung läuft in einem Worker, nicht im GUI-Thread.

Die drei festen Layouts (managed/reviewed/legacy) werden einzeln geprüft; eine Kombination verschiedener Layouts ist keine vollständige Paketprüfung. Legacy-Verknüpfungen werden lesend aufgelöst und markiert. Managed-Verknüpfungen werden abgelehnt. Die Prüfung bestätigt Dateiintegrität, keine aktive Installation, Inferenz, Besitznachweise oder Rechte. Entfernte Nodes bleiben ungeprüft. Keine Netzwerkanfragen.

Der vorhandene AI-Node-Installer (`voice_models.prepare_dev`, `voice_lifecycle.prepare`) bleibt der einzige Installationsweg; sein vollständiger Sieben-Dateien-Receipt bleibt unverändert. Einzelpaket-Installation, Fernstatus, Umstellung der DEV-Speicherorte sowie öffentliche Bereitstellung sind nicht Teil dieser Stufe. Die bekannten Modell-/Trainingsrechte bleiben offen. Keine Lizenzanfragen versenden.
