import asyncio
import json
import os
import time
import uuid

import websockets


ROOT = os.path.dirname(os.path.abspath(__file__))
MAP_DATA_PATH = os.path.join(ROOT, "mapdata")
VERSION = open(os.path.join(ROOT, "version.txt"), encoding="utf-8").read().strip()
GAMEPLAY_PROTOCOL = 2
WIDTH, HEIGHT = 800, 600
PLAYER_HALF_WIDTH = 18
PLAYER_HEIGHT = 76
settings = json.load(open(os.path.join(ROOT, "settings.json"), encoding="utf-8"))


class Server:
    def __init__(self):
        print("[Server] Lade Servereinstellungen ...")
        self.port = settings["port"]
        self.hostname = settings["host"]
        self.host = None if self.hostname == "0.0.0.0" else self.hostname
        self.clients = set()
        self.player_states = {}
        self.chicken_states = {}
        self.current_wave = 1
        self.wave_cleared_at = None
        self.wave_started = False
        self.load_game_data()
        print("[Server] Servereinstellungen geladen!")
        print(f"[Server] Initialisiere Server auf version v{VERSION}...")
        print("[Server] Spieldaten geladen und Server bereit.")

    def load_game_data(self):
        print("[Server] Lade Spieldaten ...")
        with open(os.path.join(MAP_DATA_PATH, "setup.json"), encoding="utf-8") as game_data_file:
            game_data = json.load(game_data_file)
        self.spawn = (float(game_data["spawnx"]), float(game_data["spawny"]))
        map_file = game_data.get("map_file")
        if map_file:
            map_path = os.path.join(MAP_DATA_PATH, map_file)
            with open(map_path, encoding="utf-8") as map_file_handle:
                self.map = json.load(map_file_handle)
        else:
            self.map = game_data["map"]
        self.gravity_param = max(0.1, float(game_data["gravity"]))
        self.speed_param = max(0.1, float(game_data["speed"]))
        self.damage_param = game_data["damage"]
        self.player_max_health = int(game_data.get("player_health", 100))
        self.player_contact_damage = max(
            1,
            int(
                int(game_data.get("chicken_damage", 10))
                * max(0.1, float(game_data["damage"]))
            ),
        )
        self.chicken_max_health = int(game_data.get("chicken_health", 50))
        self.wave_delay = max(1.0, float(game_data.get("wave_delay", 3.0)))
        self.chicken_jump_velocity = max(
            440.0,
            float(game_data.get("chicken_jump_velocity", 520.0)),
        )
        self.chicken_jump_height = (
            self.chicken_jump_velocity * self.chicken_jump_velocity
            / (2 * 780 * self.gravity_param)
        )
        self.chicken_speed = max(
            70.0,
            float(game_data.get("chicken_speed", 105.0)),
        )
        print("[Server] Spieldaten geladen!")

        print("[Server] Lade Animationen ...")
        animations_path = os.path.join(ROOT, "animations.json")
        if os.path.exists(animations_path):
            with open(animations_path, encoding="utf-8") as animations_file:
                self.animations = json.load(animations_file)
        else:
            self.animations = {}
            print("[Server] Keine animations.json gefunden; fahre ohne Serveranimationen fort.")
        print("[Server] Animationen geladen!")

        self.join_data = {
            "type": "join",
            "status": "accept",
            "gameplay_protocol": GAMEPLAY_PROTOCOL,
            "welcome_msg": game_data["welcome_message"],
        }
        self.map_data = {
            "type": "map",
            "map": self.map,
        }

    async def handler(self, websocket):
        player_id = None
        print("[Join] jmd hat sich verbunden, warte auf Beitrittsanfrage...")

        async def send(data):
            await websocket.send(json.dumps(data))

        try:
            async for message in websocket:
                recv = json.loads(message)
                if not isinstance(recv, dict):
                    continue

                if recv.get("type") == "join_req" and player_id is None:
                    if (
                        recv.get("version") == VERSION
                        and recv.get("gameplay_protocol") == GAMEPLAY_PROTOCOL
                    ):
                        player_id = uuid.uuid4().hex
                        name = recv.get("name")
                        if not isinstance(name, str) or not name.strip():
                            name = "Player"
                        character = recv.get("character")
                        if not isinstance(character, str):
                            character = "Toni"
                        self.player_states[player_id] = {
                            "name": name.strip()[:32],
                            "x": self.spawn[0],
                            "y": self.spawn[1],
                            "velocity_y": 0.0,
                            "direction": 0,
                            "on_ground": True,
                            "attack_until": 0.0,
                            "attack_cooldown_until": 0.0,
                            "character": character[:32],
                            "facing_left": False,
                            "action": "idle",
                            "health": self.player_max_health,
                            "max_health": self.player_max_health,
                            "attack_hit_ids": set(),
                            "respawn_at": 0.0,
                        }
                        self.clients.add(websocket)
                        await send({**self.join_data, "player_id": player_id})
                        print(f"[Join] {player_id} ist beigetreten")
                        await send(self.map_data)
                        print(f"[Join] Karte an {player_id} gesendet")
                    else:
                        reason = (
                            "[Version] Host has another Game version"
                            if recv.get("version") != VERSION
                            else "Client and server need an update for authoritative gameplay."
                        )
                        await send({
                            "type": "join",
                            "status": "decline",
                            "explain": reason,
                        })
                elif recv.get("type") == "input" and player_id in self.player_states:
                    self.process_player_input(player_id, recv)
        except Exception as error:
            print(f"[Error] Verbindung beendet {player_id}: {error}")
        finally:
            self.clients.discard(websocket)
            if player_id and player_id in self.player_states:
                del self.player_states[player_id]
                departure = json.dumps({"type": "player_left", "player_id": player_id})
                for client in tuple(self.clients):
                    try:
                        await client.send(departure)
                    except websockets.exceptions.ConnectionClosed:
                        self.clients.discard(client)
                print(f"[Disconnect] {player_id} hat die Verbindung beendet")

    def process_player_input(self, player_id, data):
        player = self.player_states[player_id]
        direction = data.get("direction")
        if type(direction) is int and direction in (-1, 0, 1):
            player["direction"] = direction
            if direction:
                player["facing_left"] = direction < 0

        if data.get("jump") is True and player["on_ground"]:
            player["velocity_y"] = 440.0
            player["on_ground"] = False

        now = time.monotonic()
        if data.get("attack") is True and now >= player["attack_cooldown_until"]:
            player["attack_until"] = now + 0.48
            player["attack_cooldown_until"] = player["attack_until"]
            player["attack_hit_ids"] = set()

    def spawn_wave(self):
        chicken_count = min(20, 2 * self.current_wave - 1)
        health_multiplier = 1.0 + (self.current_wave - 1) * 0.20
        speed_multiplier = 1.0 + (self.current_wave - 1) * 0.08
        damage_multiplier = 1.0 + (self.current_wave - 1) * 0.12
        chicken_health = max(1, int(round(self.chicken_max_health * health_multiplier)))
        chicken_speed = self.chicken_speed * speed_multiplier
        chicken_damage = max(1, int(round(self.player_contact_damage * damage_multiplier)))
        for index in range(chicken_count):
            chicken_id = uuid.uuid4().hex
            x = 720.0 - (index % 8) * 42.0
            self.chicken_states[chicken_id] = {
                "x": x,
                "y": 102.0,
                "velocity_y": 0.0,
                "direction": 0,
                "on_ground": True,
                "health": chicken_health,
                "max_health": chicken_health,
                "speed": chicken_speed,
                "damage": chicken_damage,
                "facing_left": False,
                "action": "idle",
                "attack_cooldown_until": 0.0,
                "hit_flash_until": 0.0,
                "jump_cooldown_until": 0.0,
            }
        self.wave_started = True

    def update_wave(self, now):
        if not self.wave_started:
            self.spawn_wave()

        if not self.chicken_states:
            if self.wave_cleared_at is None:
                self.wave_cleared_at = now
            elif now >= self.wave_cleared_at + self.wave_delay:
                self.current_wave += 1
                self.wave_cleared_at = None
                self.wave_started = False
                self.spawn_wave()

    def get_nearest_player(self, chicken):
        alive_players = [
            player for player in self.player_states.values()
            if player["health"] > 0
        ]
        if not alive_players:
            return None
        return min(
            alive_players,
            key=lambda player: (
                (player["x"] - chicken["x"]) ** 2
                + (player["y"] - chicken["y"]) ** 2
            ) ** 0.5,
        )

    def platform_data(self):
        platforms = []
        for key, platform in self.map.items():
            if not key.isdigit():
                continue
            x1, y1, x2, y2 = platform["size"]
            platforms.append({
                "left": min(float(x1), float(x2)),
                "right": max(float(x1), float(x2)),
                "surface": max(float(y1), float(y2)),
            })
        return platforms

    def surface_at(self, x, y):
        candidates = []
        for platform in self.platform_data():
            if platform["left"] - 18 <= x <= platform["right"] + 18:
                difference = abs(platform["surface"] - y)
                if difference <= 25:
                    candidates.append((difference, platform["surface"]))
        return min(candidates)[1] if candidates else 102.0

    def target_platform(self, target):
        platforms = self.platform_data()
        candidates = [
            platform for platform in platforms
            if platform["left"] - 18 <= target["x"] <= platform["right"] + 18
            and abs(platform["surface"] - target["y"]) <= 25
        ]
        if not candidates:
            return None
        return min(
            candidates,
            key=lambda platform: abs(platform["surface"] - target["y"]),
        )

    def next_platform_towards(self, chicken, target):
        target_platform = self.target_platform(target)
        current_surface = self.surface_at(chicken["x"], chicken["y"])
        platforms = [
            platform for platform in self.platform_data()
            if 0 < platform["surface"] - current_surface + 5 <= self.chicken_jump_height
            and platform["surface"] <= (
                target_platform["surface"] + 5
                if target_platform is not None
                else target["y"] + 5
            )
        ]
        if not platforms:
            return None

        target_x = target["x"]
        return min(
            platforms,
            key=lambda platform: (
                0 if platform["left"] <= target_x <= platform["right"] else 1,
                abs(((platform["left"] + platform["right"]) / 2) - target_x),
                -platform["surface"],
            ),
        )

    def chicken_lands(self, chicken, old_y, next_y):
        landed_y = None
        if chicken["velocity_y"] <= 0:
            for key, platform in self.map.items():
                if not key.isdigit():
                    continue
                x1, y1, x2, y2 = platform["size"]
                left, right = sorted((float(x1), float(x2)))
                surface = max(float(y1), float(y2))
                overlaps = (
                    chicken["x"] + 18 > left
                    and chicken["x"] - 18 < right
                )
                if overlaps and old_y >= surface >= next_y:
                    landed_y = max(landed_y or surface, surface)
        return landed_y

    def update_chicken(self, chicken_id, chicken, delta_time, now):
        target = self.get_nearest_player(chicken)
        if target is None:
            chicken["direction"] = 0
        else:
            dx = target["x"] - chicken["x"]
            next_platform = self.next_platform_towards(chicken, target)
            if next_platform is not None:
                if chicken["x"] + 18 < next_platform["left"]:
                    chicken["direction"] = 1
                elif chicken["x"] - 18 > next_platform["right"]:
                    chicken["direction"] = -1
                else:
                    chicken["direction"] = 1 if target["x"] >= chicken["x"] else -1
                    if (
                        chicken["on_ground"]
                        and now >= chicken["jump_cooldown_until"]
                        and next_platform["surface"] - chicken["y"] > 20
                    ):
                        chicken["velocity_y"] = self.chicken_jump_velocity
                        chicken["on_ground"] = False
                        chicken["jump_cooldown_until"] = now + 0.45
            elif abs(dx) > 24:
                chicken["direction"] = 1 if dx > 0 else -1
            else:
                chicken["direction"] = 0
            if chicken["direction"]:
                chicken["facing_left"] = chicken["direction"] < 0

        chicken["x"] = max(
            18,
            min(WIDTH - 18, chicken["x"] + chicken["direction"] * chicken["speed"] * delta_time),
        )

        old_y = chicken["y"]
        chicken["velocity_y"] -= 780 * self.gravity_param * delta_time
        next_y = old_y + chicken["velocity_y"] * delta_time
        landed_y = self.chicken_lands(chicken, old_y, next_y)
        if landed_y is not None:
            chicken["y"] = landed_y
            chicken["velocity_y"] = 0.0
            chicken["on_ground"] = True
        else:
            chicken["y"] = next_y
            chicken["on_ground"] = False

        if chicken["y"] < -40:
            chicken["x"] = 720.0
            chicken["y"] = 102.0
            chicken["velocity_y"] = 0.0
            chicken["on_ground"] = True

        if target is not None:
            distance_x = abs(target["x"] - chicken["x"])
            distance_y = abs(target["y"] - chicken["y"])
            if distance_x < 38 and distance_y < 58:
                chicken["action"] = "attack"
                if now >= chicken["attack_cooldown_until"]:
                    attack_interval = max(0.35, 1.0 - (self.current_wave - 1) * 0.04)
                    chicken["attack_cooldown_until"] = now + attack_interval
                    if target["health"] > 0:
                        target["health"] = max(0, target["health"] - chicken["damage"])
                        if target["health"] == 0:
                            target["respawn_at"] = now + 3.0
            elif not chicken["on_ground"]:
                chicken["action"] = "jump"
            elif chicken["direction"]:
                chicken["action"] = "walk"
            else:
                chicken["action"] = "idle"
        else:
            chicken["action"] = "idle"

    def update_player_attacks(self, now):
        for player in self.player_states.values():
            if now >= player["attack_until"]:
                continue
            if player["health"] <= 0:
                continue
            for chicken_id, chicken in tuple(self.chicken_states.items()):
                if chicken_id in player["attack_hit_ids"]:
                    continue
                distance_x = chicken["x"] - player["x"]
                if player["facing_left"]:
                    in_front = -72 <= distance_x <= 10
                else:
                    in_front = -10 <= distance_x <= 72
                if in_front and abs(chicken["y"] - player["y"]) < 70:
                    chicken["health"] -= 25
                    chicken["hit_flash_until"] = now + 0.12
                    player["attack_hit_ids"].add(chicken_id)
                    if chicken["health"] <= 0:
                        del self.chicken_states[chicken_id]

    def update_players(self, delta_time, now):
        for player in tuple(self.player_states.values()):
            if player["health"] <= 0:
                if now >= player["respawn_at"]:
                    player["health"] = player["max_health"]
                    player["x"], player["y"] = self.spawn
                    player["velocity_y"] = 0.0
                    player["on_ground"] = True
                    player["direction"] = 0
                    player["action"] = "idle"
                else:
                    continue
            self.update_player(player, delta_time, now)

    def update_player(self, player, delta_time, now):
        player["x"] = max(
            PLAYER_HALF_WIDTH,
            min(WIDTH - PLAYER_HALF_WIDTH,
                player["x"] + player["direction"] * 230 * self.speed_param * delta_time),
        )

        old_y = player["y"]
        player["velocity_y"] -= 780 * self.gravity_param * delta_time
        next_y = old_y + player["velocity_y"] * delta_time
        landed_y = None
        if player["velocity_y"] <= 0:
            for key, platform in self.map.items():
                if not key.isdigit():
                    continue
                x1, y1, x2, y2 = platform["size"]
                left, right = sorted((float(x1), float(x2)))
                surface = max(float(y1), float(y2))
                overlaps = (
                    player["x"] + PLAYER_HALF_WIDTH > left
                    and player["x"] - PLAYER_HALF_WIDTH < right
                )
                if overlaps and old_y >= surface >= next_y:
                    landed_y = max(landed_y or surface, surface)

        if landed_y is not None:
            player["y"] = landed_y
            player["velocity_y"] = 0.0
            player["on_ground"] = True
        else:
            player["y"] = next_y
            player["on_ground"] = False

        if player["y"] < -40:
            player["x"], player["y"] = self.spawn
            player["velocity_y"] = 0.0
            player["direction"] = 0
            player["on_ground"] = True

        if now < player["attack_until"]:
            player["action"] = "attack"
        elif not player["on_ground"]:
            player["action"] = "jump"
        elif player["direction"]:
            player["action"] = "walk"
        else:
            player["action"] = "idle"

    async def gameloop(self):
        print("[Server] Gameloop gestartet!")
        previous_update = time.monotonic()
        while True:
            now = time.monotonic()
            delta_time = min(max(now - previous_update, 0.0), 0.05)
            previous_update = now
            self.update_wave(now)
            self.update_players(delta_time, now)
            for chicken_id, chicken in tuple(self.chicken_states.items()):
                self.update_chicken(chicken_id, chicken, delta_time, now)
            self.update_player_attacks(now)

            frame_update = {
                "type": "frame",
                "map": self.map,
                "wave": self.current_wave,
                "entities": {
                    "players": {
                        player_id: {
                            "name": state["name"],
                            "x": state["x"],
                            "y": state["y"],
                            "character": state["character"],
                            "facing_left": state["facing_left"],
                            "action": state["action"],
                            "health": state["health"],
                            "max_health": state["max_health"],
                        }
                        for player_id, state in self.player_states.items()
                    },
                    "chickens": {
                        chicken_id: {
                            "x": state["x"],
                            "y": state["y"],
                            "facing_left": state["facing_left"],
                            "action": state["action"],
                            "health": state["health"],
                            "max_health": state["max_health"],
                            "hit": now < state["hit_flash_until"],
                        }
                        for chicken_id, state in self.chicken_states.items()
                    },
                },
            }

            for client in tuple(self.clients):
                try:
                    await client.send(json.dumps(frame_update))
                except websockets.exceptions.ConnectionClosed:
                    self.clients.discard(client)

            await asyncio.sleep(0.016)

    async def main(self):
        async with websockets.serve(self.handler, self.host, self.port):
            print(f"[Server] laufe auf {self.hostname}:{self.port}")
            await self.gameloop()

    def start(self):
        print("[Server] Starte ...")
        asyncio.run(self.main())


if __name__ == "__main__":
    Server().start()
