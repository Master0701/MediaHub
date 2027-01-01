# Änderungen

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

## Commit-Nachricht

Jarvis V2: KI-Modellwahl und gezielte Modellentfernung im Plugin-Assistenten
