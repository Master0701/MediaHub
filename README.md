# MediaHub v1.0.28

MediaHub ist ein lokales PySide6-Programm zum Verwalten von YouTube-Kanälen, Playlists, Video-Downloads, Plex-Importen und separat installierbaren Erweiterungen.

## Neu und verbessert in v1.0.28

## Korrekturen

- Modellauswahl und gezielte Modellentfernung der Interaktions-KI funktionieren wieder über die reguläre authentifizierte Windows-Node-LAN-API.
- Der Plugin-Assistent zeigt die automatische Installation fehlender Abhängigkeiten und die geplante Installationsreihenfolge korrekt an.
- Die private Voice-Verwaltung benötigt weiterhin HTTPS außerhalb des Loopbacks.
- Für die automatische Auflösung fehlender Plugin-Abhängigkeiten ist Windows Compute Node 0.2.6 erforderlich.

## Teststand

- Gezielte Regressionstests und Online-Planprüfung durchgeführt. Die vollständige Windows-GUI-Installation ist separat abzunehmen.

Die vollständige Versionshistorie steht in [`CHANGELOG.md`](CHANGELOG.md).

## Start aus dem Quellcode

```powershell
python -m pip install -r requirements.txt
python main.py
```

## Integrationsstand 13.12.2026

- Reguläre Voice-Installation im Plugin-Assistenten mit CPU-/CUDA-Auswahl und ausdrücklicher Modelllizenzbestätigung. HTTP 202 wird als laufender Neustart behandelt; derselbe Node mit geänderter PID und passender Plugin-/Worker-Registrierung muss den Abschluss bestätigen. Keine automatische Wiederholung des Installationsauftrags. Client-Logik simuliert geprüft, GUI-/Windows-Abnahme offen.
