# ctrl + b para ejecutar el codigo
import asyncio
import json
import os
import sys
import threading
import uuid
from urllib.parse import urlparse

import pystray
import setproctitle
import websockets
from PIL import Image
from plyer import notification

import printer_service

setproctitle.setproctitle("Impresora")

RECONNECT_DELAY = 5


def get_base_dir() -> str:
    """Carpeta del ejecutable (donde vive config.json editable por equipo)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def get_resource_path(filename: str) -> str:
    """Ruta de recursos embebidos dentro del .exe (como icon.png)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        bundled = os.path.join(sys._MEIPASS, filename)
        if os.path.exists(bundled):
            return bundled
    return os.path.join(get_base_dir(), filename)


def load_config() -> dict:
    config_path = os.path.join(get_base_dir(), "config.json")
    with open(config_path, "r", encoding="utf-8") as file:
        config = json.load(file)

    # Si conexion.utf8Data.id está vacío o es "auto", genera un UUID único para este equipo y lo guarda
    utf8_data = config.get("conexion", {}).get("utf8Data")
    if isinstance(utf8_data, dict):
        current_id = str(utf8_data.get("id", "")).strip()
        if not current_id or current_id.lower() == "auto":
            utf8_data["id"] = str(uuid.uuid4())
            with open(config_path, "w", encoding="utf-8") as file:
                json.dump(config, file, indent=2, ensure_ascii=False)

    return config


def get_origin(ws_url: str, config: dict) -> str:
    if config.get("origin"):
        return config["origin"]
    parsed = urlparse(ws_url)
    scheme = "https" if parsed.scheme == "wss" else "http"
    return f"{scheme}://{parsed.hostname}"


def notify(title: str, message: str) -> None:
    try:
        # plyer en Windows tiene un límite de 256 caracteres en el mensaje
        safe_message = message if len(message) <= 250 else f"{message[:247]}..."
        notification.notify(
            title=title,
            message=safe_message,
            app_name="Impresora",
        )
    except Exception as ex:
        print(f"Error al mostrar notificación: {ex}")


async def handle_message(websocket, raw_message: str, config: dict) -> None:
    print("Respuesta recibida:", raw_message)
    try:
        parsed = json.loads(raw_message)
    except json.JSONDecodeError:
        notify("Datos recibidos", f"Se recibieron datos: {raw_message}")
        return

    resultado = await asyncio.to_thread(
        printer_service.procesar_comando,
        parsed,
        config,
        get_base_dir(),
    )

    if resultado is None:
        notify("Datos recibidos", f"Se recibieron datos: {raw_message}")
        return

    accion_resp = resultado.get("accion")
    if accion_resp == "notificacion":
        notify(resultado.get("titulo", "Impresora"), resultado.get("mensaje", ""))
        return

    # Responder al servidor WebSocket con el resultado (impresión o lista de impresoras)
    try:
        await websocket.send(json.dumps(resultado, ensure_ascii=False))
    except Exception as ex:
        print(f"No se pudo enviar respuesta al WebSocket: {ex}")

    if accion_resp == "respuesta_impresion":
        if resultado.get("ok"):
            notify("Impresión completada", resultado.get("mensaje", "Trabajo enviado"))
        else:
            notify("Error de impresión", resultado.get("error", "Error desconocido"))


async def connect_to_websocket(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            config = load_config()
            ws_url = config["soket"]
            payload = config["conexion"]
        except (OSError, json.JSONDecodeError, KeyError) as ex:
            print(f"Error al leer config.json: {ex}")
            await _wait_or_stop(stop_event, RECONNECT_DELAY)
            continue

        origin = get_origin(ws_url, config)
        print(f"Intentando conectar al WebSocket: {ws_url}")
        try:
            async with websockets.connect(ws_url, origin=origin) as websocket:
                print("Conexión exitosa al WebSocket.")
                await websocket.send(json.dumps(payload))

                while not stop_event.is_set():
                    recv_task = asyncio.create_task(websocket.recv())
                    stop_task = asyncio.create_task(stop_event.wait())
                    done, pending = await asyncio.wait(
                        {recv_task, stop_task},
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    for task in pending:
                        task.cancel()

                    if stop_task in done:
                        break

                    response = recv_task.result()
                    await handle_message(websocket, response, config)

        except (websockets.exceptions.WebSocketException, OSError) as ex:
            print(f"Error de conexión al WebSocket: {ex}")
        except asyncio.CancelledError:
            break
        except Exception as ex:
            print(f"Otro error: {ex}")

        if not stop_event.is_set():
            print(f"Reintentando conexión en {RECONNECT_DELAY} segundos...")
            await _wait_or_stop(stop_event, RECONNECT_DELAY)


async def _wait_or_stop(stop_event: asyncio.Event, delay: float) -> None:
    try:
        await asyncio.wait_for(stop_event.wait(), timeout=delay)
    except asyncio.TimeoutError:
        pass


def main() -> None:
    loop = asyncio.new_event_loop()
    stop_event = asyncio.Event()

    def run_async_loop() -> None:
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(connect_to_websocket(stop_event))
        finally:
            loop.close()

    ws_thread = threading.Thread(target=run_async_loop, daemon=True)
    ws_thread.start()

    def on_show_printers(icon, item) -> None:
        info = printer_service.listar_impresoras()
        pred = info.get("predeterminada") or "Ninguna"
        total = len(info.get("impresoras", []))
        notify("Impresoras disponibles", f"Predeterminada: {pred} ({total} instaladas)")

    def on_quit(icon, item) -> None:
        if not loop.is_closed():
            loop.call_soon_threadsafe(stop_event.set)
        icon.stop()

    icon_path = get_resource_path("icon.png")
    image = Image.open(icon_path)
    menu = (
        pystray.MenuItem("Impresoras", on_show_printers),
        pystray.MenuItem("Salir", on_quit),
    )
    icon = pystray.Icon("Impresora", image, "Impresora", menu)

    try:
        icon.run()
    except KeyboardInterrupt:
        on_quit(icon, None)
    finally:
        ws_thread.join(timeout=3)


if __name__ == "__main__":
    main()
