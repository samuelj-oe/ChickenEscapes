# ChickenEscapes

ChickenEscapes ist ein kleines Multiplayer-Spiel für den Browser. Verteidige dich gegen ausgebrochene, verrückte Hühner und spiele zusammen mit anderen Spielern. Du kannst das Spiel direkt über eine Website spielen, ohne separate Downloads oder eine Installation.

Die Benutzeroberfläche und das Launcher-Menü laufen mit NiceGUI.

## Direkt im Browser spielen

Wenn ChickenEscapes auf einer Website bereitgestellt wurde, öffne einfach die Website in deinem Browser und starte das Spiel über das Menü. Eine Python-Installation ist für das Spielen nicht erforderlich.

## Features

- Multiplayer-Spiele im Browser
- Öffentliche oder selbst gehostete Server
- Gespeicherte Server wie in Minecraft
- Lokale Spiele direkt aus dem Multiplayer-Menü erstellen
- NiceGUI-Oberfläche

## Steuerung

- **A / D**: nach links oder rechts bewegen
- **W**: springen
- **Leertaste**: angreifen
- **Esc**: Pausemenü öffnen

## Im Browser spielen

Nach dem Start wird der Launcher unter folgender Adresse im Browser bereitgestellt:

```text
http://127.0.0.1:8080
```

Wähle **Spiel erstellen**, um einen lokalen Server zu starten, oder **Spiel beitreten**, um dich mit einer Serveradresse zu verbinden. Gespeicherte Server kannst du im Multiplayer-Menü dauerhaft auf deinem Gerät speichern.

## Selbsthosting

Folgende Anleitung startet die Website und den Game-Server auf deinem eigenen Computer oder Server.

### Voraussetzungen

- Python 3.12 oder neuer
- `pip`
- Eine Internetverbindung zum Herunterladen der Module

### Projekt herunterladen

```bash
git clone https://github.com/samuelj-oe/ChickenEscapes.git
cd ChickenEscapes
```

Alternativ kannst du das Repository als ZIP-Datei herunterladen und den entpackten Projektordner in deinem Terminal öffnen.

### Virtuelle Umgebung erstellen

Erstelle zuerst eine virtuelle Umgebung, damit die Python-Module getrennt von deinen anderen Python-Projekten installiert werden.

#### Windows (PowerShell)

```powershell
py -3.12 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

#### Linux oder macOS

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Die Datei `requirements.txt` installiert die benötigten Module, darunter NiceGUI und websockets.

### Launcher starten

Windows:

```powershell
python launcher.py
```

Linux oder macOS:

```bash
python launcher.py
```

Danach die Website im Browser unter `http://127.0.0.1:8080` öffnen.

Die virtuelle Umgebung kannst du mit `deactivate` wieder verlassen.

### Zugriff über das lokale Netzwerk

Standardmäßig ist der Launcher nur auf dem eigenen Computer erreichbar. Zum Veröffentlichen über das lokale Netzwerk musst du in `launcher.py` den Host-Wert in `ui.run(...)` von `127.0.0.1` zu `0.0.0.0` ändern. Prüfe danach die Firewall-Einstellungen des Computers und verwende die lokale IP-Adresse des Servers, zum Beispiel `http://192.168.1.10:8080`.

Beim Hosting im Internet sollte die Website hinter HTTPS und einem Reverse Proxy, zum Beispiel Caddy oder Nginx, betrieben werden.

## Charaktergröße

Die Anzeigehöhe der Charaktere kann in `1.0/characters.json` unter `sizes` angepasst werden. Der Wert ist die Höhe in Pixeln, zum Beispiel `"Gerold": 112` oder `"Toni": 112`.

## Lizenz

Dieses Projekt steht unter der [MIT-Lizenz](LICENSE).
