# ctrl + b para ejecutar el codigo
import asyncio
import json
import os
from urllib.parse import urlparse
import websockets


def load_config() -> dict:
    base_dir = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(base_dir, "config.json"), "r", encoding="utf-8") as file:
        return json.load(file)


def get_origin(ws_url: str, config: dict) -> str:
    if config.get("origin"):
        return config["origin"]
    parsed = urlparse(ws_url)
    scheme = "https" if parsed.scheme == "wss" else "http"
    return f"{scheme}://{parsed.hostname}"


async def connect_to_websocket() -> None:
    config = load_config()
    ws_url = config["soket"]
    payload = config["conexion"]
    origin = get_origin(ws_url, config)

    print(f"Intentando conectar al WebSocket: {ws_url}")
    async with websockets.connect(ws_url, origin=origin) as websocket:
        print("Conexión exitosa al WebSocket.")
        await websocket.send(json.dumps(payload))
        async for response in websocket:
            print("Respuesta recibida:", response)


async def main() -> None:
    await connect_to_websocket()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Conexión cerrada por el usuario.")
