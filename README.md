# ChickenEscapes

ChickenEscapes ist ein kleines Multiplayer-Spiel: Verteidige dich gegen die ausgebrochenen, verrückten Hühner und spiele gemeinsam mit anderen. Die Benutzeroberfläche und das Launcher-Menü laufen mit NiceGUI im Browser.

## Features

- Multiplayer über öffentliche oder selbst gehostete Server
- Moderne NiceGUI-Benutzeroberfläche
- Gespeicherte Server wie in Minecraft
- Lokale Spiele direkt aus dem Multiplayer-Menü erstellen
- Windows- und Linux-Installation

## Installation

### Windows

Führe `installer.py` im Projektordner aus. Der Installer erstellt die virtuelle Umgebung `WinVenv` und installiert die benötigten Pakete.

```powershell
python installer.py
```

Starte den Launcher anschließend aus dem Projektordner:

```powershell
.\WinVenv\Scripts\python.exe launcher.py
```

Danach öffnet NiceGUI die Oberfläche automatisch unter `http://127.0.0.1:8080`.

### Linux

Installiere Python 3.12 oder neuer. Öffne ein Terminal im Projektordner und führe den Installer aus:

```bash
python3 installer.py
```

Der Installer erstellt die virtuelle Umgebung `LxVenv` und installiert die benötigten Pakete. Starte den Launcher danach mit:

```bash
./LxVenv/bin/python launcher.py
```

Der Launcher verwendet dieselbe virtuelle Umgebung und die Abhängigkeiten werden vom Installer anhand der `requirements.txt` eingerichtet.

## Spielen

Starte `launcher.py`. Wähle „Spiel erstellen“ für einen lokalen Server oder „Spiel beitreten“, um dich mit einer Serveradresse zu verbinden. Im Multiplayer-Menü kannst du Server unter „Server speichern“ dauerhaft auf diesem Gerät speichern.

Die Anzeigehöhe der Charaktere kann in `1.0/characters.json` unter `sizes` angepasst werden. Der Wert ist die Höhe in Pixeln, zum Beispiel `"Gerold": 112` oder `"Toni": 112`.

Steuerung im Spiel:

- **A / D**: nach links / rechts bewegen
- **W**: springen
- **Leertaste**: angreifen
- **Esc**: Pausemenü öffnen

## Lizenz

Dieses Projekt steht unter der [MIT-Lizenz](LICENSE).
