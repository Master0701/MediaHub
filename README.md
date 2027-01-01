# MediaHub v1.0.27

MediaHub ist ein lokales PySide6-Programm zum Verwalten von YouTube-Kanälen, Playlists, Video-Downloads, Plex-Importen und separat installierbaren Erweiterungen.

## Neu und verbessert in v1.0.27

## Neu

- Modellauswahl für die Interaktions-KI im vorhandenen Plugin-Assistenten: Qwen3 1.7B, 4B, 8B und 14B sowie CPU-/CUDA-/Automatikprofil.
- Anzeige der installierten Modelle und gezieltes Entfernen eines inaktiven KI-Modells mit Sicherheitsabfrage.

## Verbessert

- Gewählte Modelle werden beim bestätigten Installationsplan an den Windows Compute Node übergeben.
- Modellstatus und aktive Modelle werden bei der Auswahl berücksichtigt. Ein Modellwechsel oder eine Entfernung wird über die dafür vorgesehenen Node-Schnittstellen ausgeführt.
- Bestehende Plugin- und Sprachfunktionen bleiben erhalten.

## Voraussetzungen und Teststand

- Für diese Funktionen sind die passenden Interaktions-KI-, Windows-Compute-Node- und V2-Tools-Pakete erforderlich.
- Der integrierte Entwicklungsstand wurde unter Windows regressionsgeprüft, einschließlich Modellauswahl, Löschschutz und isolierter CPU-/CUDA-Modellprobe. Die gemeinsame Online-Neuinstallation des veröffentlichten Stands steht noch aus.

Die vollständige Versionshistorie steht in [`CHANGELOG.md`](CHANGELOG.md).

## Start aus dem Quellcode

```powershell
python -m pip install -r requirements.txt
python main.py
```

## Integrationsstand 13.12.2026

- Reguläre Voice-Installation im Plugin-Assistenten mit CPU-/CUDA-Auswahl und ausdrücklicher Modelllizenzbestätigung. HTTP 202 wird als laufender Neustart behandelt; derselbe Node mit geänderter PID und passender Plugin-/Worker-Registrierung muss den Abschluss bestätigen. Keine automatische Wiederholung des Installationsauftrags. Client-Logik simuliert geprüft, GUI-/Windows-Abnahme offen.
