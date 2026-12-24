import json
import subprocess
import sys
from pathlib import Path
from typing import Optional

import asyncio
import websockets
from fastapi import WebSocket, WebSocketDisconnect
from nicegui import app, ui


ROOT = Path(__file__).resolve().parent
GAME_ROOT = ROOT / "1.0"
SERVER_ROOT = GAME_ROOT / "server"
SERVER_SCRIPT = SERVER_ROOT / "server.py"
SETUP = json.loads((SERVER_ROOT / "mapdata" / "setup.json").read_text(encoding="utf-8"))
VERSION = (GAME_ROOT / "version.txt").read_text(encoding="utf-8").strip()
CHARACTER_DATA = json.loads((GAME_ROOT / "characters.json").read_text(encoding="utf-8"))
CHARACTERS = CHARACTER_DATA["characters"]

local_servers: set[subprocess.Popen] = set()
shared_server_process: Optional[subprocess.Popen] = None


def stop_local_servers() -> None:
    global shared_server_process
    for process in tuple(local_servers):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        local_servers.discard(process)
    if shared_server_process and shared_server_process.poll() is None:
        shared_server_process.terminate()
        try:
                shared_server_process.wait(timeout=2)
        except subprocess.TimeoutExpired:
                shared_server_process.kill()
                shared_server_process.wait()
    shared_server_process = None


def ensure_shared_server() -> subprocess.Popen:
    global shared_server_process
    if shared_server_process and shared_server_process.poll() is None:
        return shared_server_process
    shared_server_process = subprocess.Popen(
        [sys.executable, str(SERVER_SCRIPT)],
        cwd=str(SERVER_ROOT),
    )
    return shared_server_process


@app.websocket("/game-ws")
async def game_websocket_proxy(websocket: WebSocket) -> None:
    await websocket.accept()
    process = ensure_shared_server()
    port = int(SETUP.get("port", 8765))
    deadline = asyncio.get_running_loop().time() + 12

    while True:
        if process.poll() is not None:
            await websocket.close(code=1011)
            return
        try:
            upstream = await websockets.connect(
                f"ws://127.0.0.1:{port}",
                open_timeout=1,
            )
            break
        except Exception:
            if asyncio.get_running_loop().time() >= deadline:
                await websocket.close(code=1011)
                return
            await asyncio.sleep(0.25)

    try:
        async with upstream:
            async def browser_to_server() -> None:
                while True:
                    try:
                        message = await websocket.receive_text()
                    except WebSocketDisconnect:
                        return
                    await upstream.send(message)

            async def server_to_browser() -> None:
                try:
                    async for message in upstream:
                        await websocket.send_text(message)
                except websockets.exceptions.ConnectionClosed:
                    return

            browser_task = asyncio.create_task(browser_to_server())
            server_task = asyncio.create_task(server_to_browser())
            done, pending = await asyncio.wait(
                (browser_task, server_task),
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
    except WebSocketDisconnect:
        pass
    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        try:
            await websocket.close()
        except RuntimeError:
            pass


app.add_static_files("/assets", str(GAME_ROOT))

ui.add_head_html("""
<style>
:root { --chicken-gold: #d4ad47; --chicken-panel: #e7bf4c; --chicken-ink: #302208; }
body { background: #cda434; }
.q-page { background: linear-gradient(135deg, #cda434 0%, #deb84f 100%) !important; }
.chicken-card { width: min(520px, calc(100vw - 32px)); border: 2px solid #a87b2a; border-radius: 22px; background: #e7bf4c; box-shadow: 0 10px 0 #92701f; }
.chicken-title { color: #302208; font-weight: 800; letter-spacing: -0.02em; }
.chicken-button { background: #fff693 !important; color: #302208 !important; border: 1px solid #b98b35; border-radius: 10px; font-weight: 700; }
.chicken-button:hover { background: #fffcc6 !important; }
.chicken-muted { color: #74541b; }
.game-canvas { width: min(800px, calc(100vw - 32px), calc((100vh - 150px) * 1.3333)); height: auto; image-rendering: pixelated; border: 3px solid #302208; border-radius: 10px; background: #171710; }
.q-page { overflow: hidden; }
.server-row { border: 1px solid #b98b35; border-radius: 12px; background: rgba(255, 246, 143, 0.55); }
</style>
""", shared=True)


@ui.page("/")
def launcher_page() -> None:
    storage = app.storage.user
    storage.setdefault("name", "")
    storage.setdefault("character", "Gerold")
    storage.setdefault("server_address", "localhost")
    storage.setdefault("server_port", str(SETUP.get("port", 8765)))
    storage.setdefault("saved_servers", [])

    screen = {"name": "home"}
    pending_game_config = {"value": None}
    local_server: dict[str, Optional[subprocess.Popen]] = {"process": None}
    content = ui.column().classes("w-full min-h-screen items-center justify-center p-4")
    character_label = None
    name_input = None
    address_input = None
    port_input = None

    def rebuild() -> None:
        content.clear()
        with content:
            if screen["name"] == "home":
                build_home()
            elif screen["name"] == "single":
                build_singleplayer()
            elif screen["name"] == "multi":
                build_multiplayer()
            elif screen["name"] == "game":
                build_game()

    def build_home() -> None:
        with ui.card().classes("chicken-card p-8 items-center"):
            ui.label("CHICKEN ESCAPES").classes("text-sm font-black chicken-muted")
            ui.label("Dein Abenteuer").classes("chicken-title text-4xl mt-2")
            ui.label(f"VERSION {VERSION}").classes("chicken-muted text-xs font-bold mt-2")
            ui.button("Spiel erstellen", on_click=lambda: (screen.update(name="single"), rebuild())).classes(
                "chicken-button w-72 h-14 mt-8"
            )
            ui.button("Spiel beitreten", on_click=lambda: (screen.update(name="multi"), rebuild())).classes(
                "chicken-button w-72 h-14 mt-3"
            )
            ui.button("Spiel beenden", on_click=lambda: ui.run_javascript("window.close()")).classes(
                "chicken-button w-72 h-14 mt-3"
            )

    def go_home() -> None:
        stop_game()
        screen["name"] = "home"
        rebuild()

    def character_selector(container) -> None:
        nonlocal character_label
        with container:
            ui.label("CHARAKTER").classes("chicken-muted text-xs font-bold")
            with ui.row().classes("items-center justify-center w-full"):
                ui.button("<", on_click=previous_character).classes("chicken-button w-12")
                character_label = ui.label(storage["character"]).classes("chicken-title text-xl w-32 text-center")
                ui.button(">", on_click=next_character).classes("chicken-button w-12")

    def previous_character() -> None:
        index = CHARACTERS.index(storage["character"]) if storage["character"] in CHARACTERS else 0
        storage["character"] = CHARACTERS[(index - 1) % len(CHARACTERS)]
        rebuild()

    def next_character() -> None:
        index = CHARACTERS.index(storage["character"]) if storage["character"] in CHARACTERS else 0
        storage["character"] = CHARACTERS[(index + 1) % len(CHARACTERS)]
        rebuild()

    def build_singleplayer() -> None:
        nonlocal name_input
        with ui.card().classes("chicken-card p-8"):
            ui.button("Zurück", on_click=go_home).classes("chicken-button")
            ui.label("Spiel erstellen").classes("chicken-title text-3xl text-center w-full")
            ui.label("Lokaler Server").classes("chicken-muted text-xs font-bold text-center w-full")
            name_input = ui.input("Dein Name", value=storage["name"]).props("outlined").classes("w-full mt-6")
            character_selector(ui.column().classes("w-full items-center mt-4"))
            ui.button("Spiel erstellen!", on_click=create_local_game).classes("chicken-button w-full h-14 mt-6")

    def build_multiplayer() -> None:
        nonlocal name_input, address_input, port_input
        with ui.card().classes("chicken-card p-6"):
            ui.button("Zurück", on_click=go_home).classes("chicken-button")
            ui.label("Spiel beitreten").classes("chicken-title text-3xl text-center w-full")
            ui.label("SERVER").classes("chicken-muted text-xs font-bold text-center w-full")

            address_input = ui.input("Serveradresse", value=storage["server_address"]).props("outlined").classes("w-full mt-4")
            port_input = ui.input("Serverport", value=storage["server_port"]).props("outlined inputmode=numeric").classes("w-full mt-2")
            name_input = ui.input("Dein Name", value=storage["name"]).props("outlined").classes("w-full mt-2")
            ui.label("Das Spiel läuft über Port 8080. Eine zusätzliche WebSocket-Portfreigabe ist nicht nötig.").classes(
                "text-sm chicken-muted mt-2"
            )

            character_selector(ui.column().classes("w-full items-center mt-3"))

            with ui.row().classes("w-full mt-4"):
                ui.button("Server speichern", on_click=open_save_server_dialog).classes("chicken-button flex-1")
                ui.button("Beitreten", on_click=join_remote_game).classes("chicken-button flex-1")

            ui.label("GESPEICHERTE SERVER").classes("chicken-muted text-xs font-bold mt-5")
            saved = storage["saved_servers"]
            if not saved:
                ui.label("Noch keine Server gespeichert").classes("chicken-muted text-sm")
            for index, server in enumerate(saved):
                with ui.row().classes("server-row w-full items-center px-3 py-2 mt-2"):
                    with ui.column().classes("flex-1 gap-0"):
                        ui.label(server["name"]).classes("font-bold chicken-title")
                        ui.label(f'{server["address"]}:{server["port"]}').classes("text-sm chicken-muted")
                    ui.button("Beitreten", on_click=lambda i=index: join_saved_server(i)).classes("chicken-button")
                    ui.button(icon="delete", on_click=lambda i=index: delete_saved_server(i)).props("flat").classes("text-red-900")

    def validate_name() -> bool:
        if not name_input.value.strip():
            ui.notify("Bitte gib deinen Namen ein.", type="negative")
            return False
        storage["name"] = name_input.value.strip()
        storage["character"] = character_label.text
        return True

    def open_save_server_dialog() -> None:
        address = address_input.value.strip()
        port_text = port_input.value.strip()
        if not address or not port_text:
            ui.notify("Serveradresse und Port sind erforderlich.", type="negative")
            return
        try:
            port = int(port_text)
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            ui.notify("Der Serverport muss zwischen 1 und 65535 liegen.", type="negative")
            return

        with ui.dialog() as dialog, ui.card().classes("p-5"):
            ui.label("Server speichern").classes("chicken-title text-2xl")
            server_name = ui.input("Servername", value=f"{address}:{port}").props("outlined").classes("w-80")
            with ui.row().classes("w-full justify-end"):
                ui.button("Abbrechen", on_click=dialog.close).props("flat")
                ui.button("Speichern", on_click=lambda: save_current_server(server_name.value, address, port, dialog)).classes("chicken-button")
        dialog.open()

    def save_current_server(server_name: str, address: str, port: int, dialog) -> None:
        name = server_name.strip()
        if not name:
            ui.notify("Bitte gib dem Server einen Namen.", type="negative")
            return
        saved = storage["saved_servers"]
        saved = [server for server in saved if not (server["address"] == address and server["port"] == port)]
        saved.insert(0, {"name": name, "address": address, "port": port})
        storage["saved_servers"] = saved[:20]
        storage["server_address"] = address
        storage["server_port"] = str(port)
        dialog.close()
        ui.notify("Server gespeichert.", type="positive")
        rebuild()

    def delete_saved_server(index: int) -> None:
        saved = list(storage["saved_servers"])
        if 0 <= index < len(saved):
            saved.pop(index)
            storage["saved_servers"] = saved
        rebuild()

    def join_saved_server(index: int) -> None:
        saved = storage["saved_servers"]
        if not 0 <= index < len(saved):
            return
        server = saved[index]
        storage["server_address"] = server["address"]
        storage["server_port"] = str(server["port"])
        rebuild()
        if validate_name():
            start_remote_game(server["address"], int(server["port"]), local=False)

    def join_remote_game() -> None:
        if not validate_name():
            return
        address = address_input.value.strip()
        port_text = port_input.value.strip()
        try:
            port = int(port_text)
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            ui.notify("Der Serverport muss zwischen 1 und 65535 liegen.", type="negative")
            return
        storage["server_address"] = address
        storage["server_port"] = str(port)
        start_remote_game(address, port, local=False)

    def stop_game() -> None:
        ui.run_javascript("if (window.closeChickenGame) window.closeChickenGame();")
        local_server["process"] = None

    def create_local_game() -> None:
        if not validate_name():
            return
        port = int(SETUP.get("port", 8765))
        stop_game()
        try:
            process = ensure_shared_server()
        except OSError as error:
            ui.notify(f"Lokaler Server konnte nicht gestartet werden: {error}", type="negative")
            return
        local_server["process"] = process
        storage["server_address"] = "localhost"
        storage["server_port"] = str(port)
        start_remote_game("localhost", port, local=True)

    def start_remote_game(address: str, port: int, local: bool) -> None:
        pending_game_config["value"] = {
            "address": address,
            "port": port,
            "name": storage["name"],
            "character": storage["character"],
            "version": VERSION,
            "retry": local,
            "character_sizes": CHARACTER_DATA.get("sizes", {}),
        }
        screen["name"] = "game"
        rebuild()

    def build_game() -> None:
        with ui.column().classes("w-full h-screen items-center justify-center p-2 gap-1"):
            ui.label("CHICKEN ESCAPES").classes("text-xs font-black chicken-muted leading-none")
            ui.element("canvas").props('id="chicken-canvas" width="800" height="600"').classes("game-canvas")
            with ui.row().classes("items-center justify-between").style(
                "width: min(800px, calc(100vw - 32px), calc((100vh - 150px) * 1.3333));"
            ):
                ui.label("A/D bewegen · W springen · Leertaste angreifen · Esc Pause").classes("text-sm chicken-muted")
                ui.button("Pause", on_click=lambda: ui.run_javascript("window.toggleChickenPause();")).classes("chicken-button")
                ui.button("Verlassen", on_click=go_home).classes("chicken-button")
            ui.label("Verbinde ...").props('id="chicken-status"').classes("chicken-muted")

        if pending_game_config["value"]:
            config = pending_game_config["value"]
            pending_game_config["value"] = None
            ui.timer(
                0.1,
                lambda: ui.run_javascript("window.startChickenGame(" + json.dumps(config) + ");"),
                once=True,
            )

    ui.add_head_html("""
<script>
window.closeChickenGame = function () {
  if (window.chickenSocket) window.chickenSocket.close();
  window.chickenSocket = null;
  window.chickenRunning = false;
};

window.toggleChickenPause = function () {
  window.chickenPaused = !window.chickenPaused;
  const status = document.getElementById('chicken-status');
  if (status) status.textContent = window.chickenPaused ? 'Spiel pausiert' : 'Spiel läuft';
};

window.startChickenGame = function (config) {
  window.closeChickenGame();
  window.chickenPaused = false;
  window.chickenRunning = true;
  window.chickenKeys = {};
  window.chickenMap = null;
  window.chickenPlayers = {};
  window.chickenEnemies = {};
  window.chickenWave = 1;
  window.chickenPlayerId = null;
  window.chickenPendingJump = false;
  window.chickenPendingAttack = false;

  const canvas = document.getElementById('chicken-canvas');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  const status = document.getElementById('chicken-status');
  const images = {};
  const image = (path) => {
    if (!images[path]) { const img = new Image(); img.src = path; images[path] = img; }
    return images[path];
  };
  const characterSprites = {};
  const characterSprite = (characterDir) => {
    if (characterSprites[characterDir]) return characterSprites[characterDir];
    const source = image('/assets/textures/' + characterDir + '/idle.png');
    if (!source.complete) return null;
    const cropCanvas = document.createElement('canvas');
    cropCanvas.width = source.naturalWidth;
    cropCanvas.height = source.naturalHeight;
    const cropContext = cropCanvas.getContext('2d');
    cropContext.drawImage(source, 0, 0);
    const pixels = cropContext.getImageData(0, 0, cropCanvas.width, cropCanvas.height);
    const data = pixels.data;
    let left = cropCanvas.width;
    let top = cropCanvas.height;
    let right = 0;
    let bottom = 0;
    for (let y = 0; y < cropCanvas.height; y++) {
      for (let x = 0; x < cropCanvas.width; x++) {
        const index = (y * cropCanvas.width + x) * 4;
        const red = data[index];
        const green = data[index + 1];
        const blue = data[index + 2];
        if (characterDir !== 'gerold' && green > red * 1.3 && green > blue * 1.3) {
          data[index + 3] = 0;
          continue;
        }
        if (data[index + 3] > 0) {
          left = Math.min(left, x);
          top = Math.min(top, y);
          right = Math.max(right, x + 1);
          bottom = Math.max(bottom, y + 1);
        }
      }
    }
    cropContext.putImageData(pixels, 0, 0);
    if (right <= left || bottom <= top) return null;
    const output = document.createElement('canvas');
    output.width = right - left;
    output.height = bottom - top;
    output.getContext('2d').drawImage(cropCanvas, left, top, right - left, bottom - top, 0, 0, right - left, bottom - top);
    characterSprites[characterDir] = output;
    return output;
  };

  const keydown = (event) => {
    if (['ArrowLeft','ArrowRight','ArrowUp',' ','w','W','a','A','d','D','Escape'].includes(event.key)) event.preventDefault();
    if (event.key === 'Escape') { window.toggleChickenPause(); return; }
    window.chickenKeys[event.key.toLowerCase()] = true;
    if (event.key === 'w' || event.key === 'W' || event.key === 'ArrowUp') window.chickenPendingJump = true;
    if (event.key === ' ') window.chickenPendingAttack = true;
  };
  const keyup = (event) => { window.chickenKeys[event.key.toLowerCase()] = false; };
  window.addEventListener('keydown', keydown);
  window.addEventListener('keyup', keyup);
  window.closeChickenGame = function () {
    window.removeEventListener('keydown', keydown);
    window.removeEventListener('keyup', keyup);
    if (window.chickenInputInterval) clearInterval(window.chickenInputInterval);
    window.chickenInputInterval = null;
    if (window.chickenSocket) window.chickenSocket.close();
    window.chickenSocket = null;
    window.chickenRunning = false;
  };

  let retryDeadline = Date.now() + (config.retry ? 12000 : 3000);
  const connect = () => {
    if (!window.chickenRunning) return;
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const socket = new WebSocket(`${protocol}//${window.location.host}/game-ws`);
    window.chickenSocket = socket;
    socket.onopen = () => {
      socket.send(JSON.stringify({
        type: 'join_req',
        version: config.version,
        gameplay_protocol: 2,
        name: config.name,
        character: config.character
      }));
    };
    socket.onmessage = (event) => {
      const message = JSON.parse(event.data);
      if (message.type === 'join') {
        if (message.status === 'accept') {
          window.chickenPlayerId = message.player_id;
          if (status) status.textContent = 'Verbunden';
        } else {
          if (status) status.textContent = message.explain || 'Verbindung abgelehnt';
        }
      } else if (message.type === 'map') {
        window.chickenMap = message.map;
      } else if (message.type === 'frame') {
        window.chickenPlayers = message.entities?.players || {};
        window.chickenEnemies = message.entities?.chickens || {};
        window.chickenWave = message.wave || 1;
      } else if (message.type === 'player_left') {
        delete window.chickenPlayers[message.player_id];
      }
    };
    socket.onerror = () => {
      if (status) status.textContent = 'Verbindungsfehler';
    };
    socket.onclose = () => {
      if (window.chickenRunning && Date.now() < retryDeadline) {
        setTimeout(connect, 250);
      } else if (window.chickenRunning && status) {
        status.textContent = 'Server nicht erreichbar';
      }
    };

    window.chickenInputInterval = setInterval(() => {
      if (!window.chickenRunning || socket.readyState !== WebSocket.OPEN) return;
      const direction = (window.chickenKeys['d'] || window.chickenKeys['arrowright'] ? 1 : 0)
        - (window.chickenKeys['a'] || window.chickenKeys['arrowleft'] ? 1 : 0);
      socket.send(JSON.stringify({
        type: 'input',
        direction: window.chickenPaused ? 0 : direction,
        jump: window.chickenPaused ? false : window.chickenPendingJump,
        attack: window.chickenPaused ? false : window.chickenPendingAttack
      }));
      window.chickenPendingJump = false;
      window.chickenPendingAttack = false;
    }, 40);
  };
  connect();

  const draw = () => {
    if (!window.chickenRunning) return;
    ctx.clearRect(0, 0, 800, 600);
    const map = window.chickenMap;
    if (!map) {
      ctx.fillStyle = '#cda434';
      ctx.fillRect(0, 0, 800, 600);
      ctx.fillStyle = '#302208';
      ctx.font = '24px sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('Lade Karte ...', 400, 300);
    } else {
      const background = image('/assets/textures/map/' + map.background);
      if (background.complete) ctx.drawImage(background, 0, 0, 800, 600);
      else { ctx.fillStyle = '#cda434'; ctx.fillRect(0, 0, 800, 600); }
      Object.keys(map).filter(k => /^\\d+$/.test(k)).forEach(k => {
        const platform = map[k];
        const x1 = Math.min(platform.size[0], platform.size[2]);
        const x2 = Math.max(platform.size[0], platform.size[2]);
        const y1 = Math.min(platform.size[1], platform.size[3]);
        const y2 = Math.max(platform.size[1], platform.size[3]);
        const texture = image('/assets/textures/map/' + platform.texture);
        if (texture.complete) ctx.drawImage(texture, x1, 600 - y2, x2 - x1, platform.texture_height || y2 - y1);
      });
      Object.entries(window.chickenPlayers).forEach(([id, player]) => {
        const dir = player.character === 'Gerold' ? 'gerold' : 'normal_chicken';
        const sprite = characterSprite(dir);
        const x = Number(player.x || 0);
        const y = Number(player.y || 0);
        const configuredHeight = config.character_sizes?.[player.character];
        const targetHeight = Number.isFinite(configuredHeight) ? configuredHeight : 112;
        let spriteWidth = targetHeight;
        let spriteHeight = targetHeight;
        if (sprite) spriteWidth = targetHeight * sprite.width / sprite.height;
        ctx.save();
        ctx.translate(x, 600 - y);
        if (!player.facing_left) ctx.scale(-1, 1);
        if (sprite) ctx.drawImage(sprite, -spriteWidth / 2, -spriteHeight, spriteWidth, spriteHeight);
        ctx.restore();
        ctx.fillStyle = 'white';
        ctx.font = '16px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText(player.name || 'Player', x, 600 - y - spriteHeight - 6);
        const health = Math.max(0, Number(player.health || 0));
        const maxHealth = Math.max(1, Number(player.max_health || 100));
        const barWidth = 78;
        ctx.fillStyle = 'rgba(20,20,20,.85)';
        ctx.fillRect(x - barWidth / 2, 600 - y - spriteHeight - 24, barWidth, 8);
        ctx.fillStyle = health / maxHealth > 0.35 ? '#78c850' : '#d64b42';
        ctx.fillRect(x - barWidth / 2 + 2, 600 - y - spriteHeight - 22, (barWidth - 4) * health / maxHealth, 4);
      });
      Object.entries(window.chickenEnemies).forEach(([id, chicken]) => {
        const sprite = characterSprite('normal_chicken');
        const x = Number(chicken.x || 0);
        const y = Number(chicken.y || 102);
        const targetHeight = 76;
        let spriteWidth = targetHeight;
        if (sprite) spriteWidth = targetHeight * sprite.width / sprite.height;
        ctx.save();
        ctx.translate(x, 600 - y);
        if (!chicken.facing_left) ctx.scale(-1, 1);
        if (sprite) ctx.drawImage(sprite, -spriteWidth / 2, -targetHeight, spriteWidth, targetHeight);
        ctx.restore();
        const health = Math.max(0, Number(chicken.health || 0));
        const maxHealth = Math.max(1, Number(chicken.max_health || 50));
        const barWidth = 62;
        ctx.fillStyle = 'rgba(20,20,20,.85)';
        ctx.fillRect(x - barWidth / 2, 600 - y - targetHeight - 10, barWidth, 7);
        ctx.fillStyle = chicken.hit ? '#fff7a8' : '#dc5a47';
        ctx.fillRect(x - barWidth / 2 + 2, 600 - y - targetHeight - 8, (barWidth - 4) * health / maxHealth, 3);
      });
      ctx.fillStyle = 'rgba(28,22,16,.78)';
      ctx.fillRect(0, 0, 800, 45);
      ctx.fillStyle = 'white';
      ctx.textAlign = 'left';
      ctx.font = '18px sans-serif';
      ctx.fillText(map.name || 'Chicken Escapes', 15, 29);
      ctx.textAlign = 'right';
      ctx.fillText(`Welle ${window.chickenWave}`, 785, 29);
    }
    if (window.chickenPaused) {
      ctx.fillStyle = 'rgba(40,28,10,.68)';
      ctx.fillRect(0, 0, 800, 600);
      ctx.fillStyle = 'white';
      ctx.font = 'bold 38px sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('PAUSE', 400, 300);
    }
    requestAnimationFrame(draw);
  };
  requestAnimationFrame(draw);
};
</script>
""")

    rebuild()


app.on_startup(ensure_shared_server)
app.on_shutdown(stop_local_servers)


if __name__ in {"__main__", "__mp_main__"}:
    ui.run(
        host="127.0.0.1",
        port=8080,
        title="Chicken Escapes",
        reload=False,
        storage_secret="chicken-escapes-local-storage",
        favicon=str(GAME_ROOT / "textures" / "ui" / "icon.png"),
    )