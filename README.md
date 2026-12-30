# Cliente WebSocket de Impresión para Windows

Aplicación en Python para Windows que se ejecuta en segundo plano desde la bandeja del sistema (*system tray*), mantiene una conexión WebSocket con reconexión automática y permite imprimir de forma remota en **impresoras térmicas POS (ESC/POS)** y en **impresoras normales (A4/Carta)**, incluyendo la descarga e impresión silenciosa de **PDFs desde una URL** (por ejemplo, generados con FPDF en PHP).

## Características

- **Ejecución en segundo plano** con ícono en la bandeja del sistema y notificaciones de Windows.
- **Reconexión automática** ante caídas de red o del servidor WebSocket.
- **Impresión de PDFs desde URL (`pdf_url`)**: descarga e imprime directamente sin abrir ventanas (compatible con PDFs de ticket 58mm/80mm y hoja A4/Carta).
- **Impresora POS térmica (`pos` / `pos_texto`)**: impresión RAW con comandos ESC/POS (alineación, negrita, tamaños, líneas, filas izquierda/derecha, código QR, código de barras, corte de papel y apertura de cajón monedero).
- **Impresora normal (`normal_texto`)**: impresión multipágina de texto plano.
- **Multiequipo con ID automático**: si `"id"` en `config.json` está vacío o en `"auto"`, genera y guarda un UUID único por PC al iniciar.
- **Consulta de impresoras**: responde por WebSocket con la lista de impresoras instaladas en Windows.

## Estructura del proyecto

- `impresora.py` — Aplicación principal (WebSocket + bandeja del sistema).
- `printer_service.py` — Motor de impresión (ESC/POS RAW, texto normal y PDF desde URL).
- `soket.py` — Script ligero de pruebas por consola.
- `config.json` — Configuración del servidor WebSocket, impresoras por defecto e ID del equipo.
- `comandos_ejemplo.json` — Ejemplos de payloads JSON soportados.
- `INSTRUCCIONES_IMPRESION.md` — Documentación completa del protocolo de comandos.
- `requirements.txt` — Dependencias de Python.
- `crear exe.txt` — Comando de PyInstaller para generar el ejecutable portable.

## Requisitos

- Windows 10 / 11 (64 bits)
- Python 3.12+ (probado en Python 3.12.7)

## Instalación y uso (desarrollo)

1. Clona el repositorio e instala las dependencias:

```powershell
py -m pip install -r requirements.txt
```

2. Configura `config.json` con la URL de tu servidor WebSocket:

```json
{
  "soket": "wss://ws.mi-servidor-ejemplo.com:2000",
  "impresora_pos": "",
  "impresora_normal": "",
  "conexion": {
    "type": "utf8",
    "utf8Data": {
      "type": "appwindows",
      "app": "mi_app_ejemplo",
      "data": "prueba de envio",
      "id": "auto"
    }
  }
}
```

> Si dejas `"impresora_pos"` o `"impresora_normal"` vacíos, se usará la impresora predeterminada de Windows (o la que se indique en cada comando).

3. Ejecuta la aplicación:

```powershell
py impresora.py
```

Para pruebas rápidas solo por consola:

```powershell
py soket.py
```

## Protocolo de comandos

Consulta [INSTRUCCIONES_IMPRESION.md](INSTRUCCIONES_IMPRESION.md) y [comandos_ejemplo.json](comandos_ejemplo.json) para ver todos los formatos soportados.

### Ejemplo rápido: imprimir un PDF desde URL (FPDF / PHP)

```json
{
  "accion": "imprimir",
  "tipo": "pdf_url",
  "impresora": "POS-80",
  "copias": 1,
  "url": "https://panel.mi-negocio-ejemplo.com/ticket_pos.php?venta_id=502",
  "opciones": {
    "ajuste": "noscale",
    "abrir_cajon": false
  }
}
```

### Ejemplo rápido: listar impresoras instaladas

```json
{
  "accion": "listar_impresoras",
  "request_id": "req-001"
}
```

## Compilar ejecutable portable (`.exe`)

Para generar un único `impresora.exe` que no requiere Python instalado en los equipos destino:

```powershell
py -m PyInstaller --noconfirm --clean --onefile --noconsole --name impresora --icon=icon.png --add-data "icon.png;." --hidden-import=plyer.platforms.win.notification --hidden-import=pystray._win32 --collect-all pypdfium2 --collect-all pypdfium2_raw impresora.py
```

### Despliegue en varios equipos

1. Copia en cada PC una carpeta con `impresora.exe` y `config.json` (y opcionalmente `agregar_inicio.bat` / `eliminar_inicio.bat`).
2. Deja `"id": "auto"` en `config.json` para que cada PC genere su propio ID único al abrirse por primera vez, o asigna un ID manual.
3. Ejecuta `agregar_inicio.bat` para que inicie automáticamente con Windows (o `eliminar_inicio.bat` para quitarlo del inicio).
