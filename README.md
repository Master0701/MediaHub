# MediaHub v1.0.26

MediaHub ist ein lokales PySide6-Programm zum Verwalten von YouTube-Kanälen, Playlists, Video-Downloads, Plex-Importen und separat installierbaren Erweiterungen.

## Neu und verbessert in v1.0.26

# MediaHub v1.0.26 – Plugin-Assistent und Windows Compute Node

## Neu und verbessert

- Voice Assistant in den bestehenden Plugin-Assistenten für den Windows Compute Node integriert. Die Verwaltung erfolgt gemeinsam mit den übrigen Node-Plugins, nicht über einen separaten Eintrag im Tool-Center.
- Auswahl des CPU- oder CUDA-Installationsprofils für den Voice Assistant und Anzeige der benötigten Runtime-, Modell- und Plugin-Abhängigkeiten im Installationsplan.
- Bestätigung der Originalbedingungen der Sprachmodelle und der geplanten Installation im bestehenden Plugin-Assistenten.
- Erweiterte Installations- und Deinstallationssteuerung für Voice Assistant mit automatischem Node-Neustart. Ein angenommener Neustartauftrag wird über den authentifizierten Status verfolgt, ohne den Installationsauftrag automatisch erneut auszulösen.
- Überprüfung des erfolgreichen Neustarts anhand der unveränderten Node-Identität, der neuen Prozess-ID sowie der erwarteten Plugin- und Worker-Registrierung.
- Vorhandene Installationsplan-, SHA256-, Bestätigungs- und Authentifizierungslogik bleibt erhalten.
- Node-Plugins und KI-Runtimes bleiben separat installierbar und werden nicht im MediaHub-Hauptprogramm-Installer gebündelt. Der Raspberry-Pi-Online-Installer bleibt unverändert.

## Zusammengehörige veröffentlichte Komponenten

| Komponente | Version |
| --- | --- |
| MediaHub Plugins | 0.5.35 |
| MediaHub-AI-Node (gemeinsames GitHub-Release) | 0.9.2 |
| Raspberry-Pi-/Linux-AI-Node | 0.8.27 |
| Windows Compute Node | 0.2.2 |
| Python Runtime Plugin | 0.1.4 |
| Speech-to-Text Plugin | 0.1.4 |
| Interaktions-KI Plugin | 0.1.16 |
| Voice Assistant Plugin | 0.1.0 |
| Speech- und Voice-Runtime-Archive | 0.1.0 |
| Gemeinsamer Plugin-Nulltest | 1.0.29 |

## Paketquellen

- [MediaHub Plugins v0.5.35](https://github.com/Master0701/MediaHub_Plugins/releases/tag/v0.5.35)
- [MediaHub-AI-Node v0.9.2](https://github.com/Master0701/MediaHub-AI-Node/releases/tag/v0.9.2)
- [MediaHub Tools](https://github.com/Master0701/MediaHub_Tools/releases/tag/mediahub-tools)

## Test- und Freigabestand

- Die zugehörigen Plugin- und AI-Node-Releases wurden am 13.12.2026 veröffentlicht. Ihre Build- und Test-Workflows waren erfolgreich; die vorgesehenen Release-Pakete und SHA256-Dateien sind vorhanden.
- Die Client-Logik zur Voice-Installation und zur Neustartüberwachung wurde in simulierten Abläufen geprüft. Lokale Sprach- und Neustarttests waren am 12.12.2026 erfolgreich.
- Die vollständige Online-Nullinstallation mit den veröffentlichten Paketen sowie die abschließende GUI- und Windows-Abnahme stehen noch aus. Die dokumentierten offenen Fragen zu den Weitergaberechten einzelner Sprachruntime-Komponenten bleiben davon getrennt.

Die vollständige Versionshistorie steht in [`CHANGELOG.md`](CHANGELOG.md).

## Start aus dem Quellcode

```powershell
python -m pip install -r requirements.txt
python main.py
```

## Integrationsstand 13.12.2026

- Reguläre Voice-Installation im Plugin-Assistenten mit CPU-/CUDA-Auswahl und ausdrücklicher Modelllizenzbestätigung. HTTP 202 wird als laufender Neustart behandelt; derselbe Node mit geänderter PID und passender Plugin-/Worker-Registrierung muss den Abschluss bestätigen. Keine automatische Wiederholung des Installationsauftrags. Client-Logik simuliert geprüft, GUI-/Windows-Abnahme offen.
