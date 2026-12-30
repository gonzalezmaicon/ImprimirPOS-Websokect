import json
import os
import shutil
import subprocess
import tempfile
from typing import Any

import pypdfium2 as pdfium
import requests
import win32con
import win32print
import win32ui
from PIL import Image, ImageWin

# Comandos ESC/POS estándar
ESC_INIT = b"\x1b@"
ESC_CP850 = b"\x1bt\x02"
ESC_ALIGN_LEFT = b"\x1ba\x00"
ESC_ALIGN_CENTER = b"\x1ba\x01"
ESC_ALIGN_RIGHT = b"\x1ba\x02"
ESC_BOLD_ON = b"\x1bE\x01"
ESC_BOLD_OFF = b"\x1bE\x00"
GS_SIZE_NORMAL = b"\x1d!\x00"
GS_SIZE_TALL = b"\x1d!\x01"
GS_SIZE_WIDE = b"\x1d!\x10"
GS_SIZE_DOUBLE = b"\x1d!\x11"
GS_CUT_PARTIAL = b"\n\n\n\x1dV\x41\x03"
ESC_OPEN_DRAWER = b"\x1bp\x00\x19\xfa"

ALIGN_MAP = {
    "izquierda": ESC_ALIGN_LEFT,
    "left": ESC_ALIGN_LEFT,
    "centro": ESC_ALIGN_CENTER,
    "center": ESC_ALIGN_CENTER,
    "derecha": ESC_ALIGN_RIGHT,
    "right": ESC_ALIGN_RIGHT,
}

SIZE_MAP = {
    "normal": GS_SIZE_NORMAL,
    "alto": GS_SIZE_TALL,
    "tall": GS_SIZE_TALL,
    "ancho": GS_SIZE_WIDE,
    "wide": GS_SIZE_WIDE,
    "doble": GS_SIZE_DOUBLE,
    "double": GS_SIZE_DOUBLE,
}


def listar_impresoras() -> dict[str, Any]:
    flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
    printers = [p[2] for p in win32print.EnumPrinters(flags)]
    try:
        default_printer = win32print.GetDefaultPrinter()
    except Exception:
        default_printer = printers[0] if printers else ""
    return {
        "predeterminada": default_printer,
        "impresoras": printers,
    }


def resolver_impresora(
    nombre: str | None = None,
    config: dict[str, Any] | None = None,
    tipo: str = "normal",
) -> str:
    if nombre and str(nombre).strip():
        return str(nombre).strip()

    if config:
        if tipo in ("pos", "pos_texto") and config.get("impresora_pos"):
            return str(config["impresora_pos"]).strip()
        if tipo in ("normal", "normal_texto", "pdf_url") and config.get("impresora_normal"):
            return str(config["impresora_normal"]).strip()
        if config.get("impresora"):
            return str(config["impresora"]).strip()

    return win32print.GetDefaultPrinter()


def enviar_raw(impresora: str, data: bytes, job_name: str = "Trabajo POS") -> None:
    handle = win32print.OpenPrinter(impresora)
    try:
        win32print.StartDocPrinter(handle, 1, (job_name, None, "RAW"))
        try:
            win32print.StartPagePrinter(handle)
            win32print.WritePrinter(handle, data)
            win32print.EndPagePrinter(handle)
        finally:
            win32print.EndDocPrinter(handle)
    finally:
        win32print.ClosePrinter(handle)


def abrir_cajon(impresora: str) -> None:
    enviar_raw(impresora, ESC_OPEN_DRAWER, job_name="Abrir Cajon")


def _encode_pos(text: str) -> bytes:
    return text.encode("cp850", errors="replace")


def _escpos_qr(valor: str, tamano: int = 6) -> bytes:
    qr_bytes = valor.encode("utf-8")
    size = max(1, min(16, int(tamano)))
    store_len = len(qr_bytes) + 3
    p_l = store_len & 0xFF
    p_h = (store_len >> 8) & 0xFF

    return b"".join(
        [
            ESC_ALIGN_CENTER,
            b"\x1d(k\x04\x00\x31\x41\x32\x00",  # Modelo 2
            bytes([0x1D, 0x28, 0x6B, 0x03, 0x00, 0x31, 0x43, size]),  # Tamaño módulo
            b"\x1d(k\x03\x00\x31\x45\x31",  # Corrección de error M
            bytes([0x1D, 0x28, 0x6B, p_l, p_h, 0x31, 0x50, 0x30]) + qr_bytes,  # Guardar datos
            b"\x1d(k\x03\x00\x31\x51\x30",  # Imprimir QR
            b"\n",
            ESC_ALIGN_LEFT,
        ]
    )


def _escpos_barcode(valor: str, formato: str = "CODE128") -> bytes:
    fmt = formato.upper()
    data = valor.encode("ascii", errors="ignore")
    parts = [
        ESC_ALIGN_CENTER,
        b"\x1dh\x50",  # Altura 80
        b"\x1dw\x02",  # Ancho 2
        b"\x1dH\x02",  # Texto debajo
    ]
    if fmt == "EAN13":
        parts.append(b"\x1dk\x43" + bytes([len(data)]) + data)
    else:
        # CODE128 (subconjunto B por defecto)
        code128_data = b"{B" + data
        parts.append(b"\x1dk\x49" + bytes([len(code128_data)]) + code128_data)
    parts.extend([b"\n", ESC_ALIGN_LEFT])
    return b"".join(parts)


def construir_escpos_bloques(payload: dict[str, Any]) -> bytes:
    ancho_papel = int(payload.get("ancho_papel", 80))
    columnas = int(payload.get("columnas", 32 if ancho_papel <= 58 else 48))

    buf = bytearray()
    buf.extend(ESC_INIT)
    buf.extend(ESC_CP850)

    for bloque in payload.get("bloques", []):
        if not isinstance(bloque, dict):
            continue
        tipo = str(bloque.get("tipo", "texto")).lower()

        if tipo == "texto":
            align = ALIGN_MAP.get(str(bloque.get("alineacion", "izquierda")).lower(), ESC_ALIGN_LEFT)
            size = SIZE_MAP.get(str(bloque.get("tamano", "normal")).lower(), GS_SIZE_NORMAL)
            bold = ESC_BOLD_ON if bloque.get("negrita") else ESC_BOLD_OFF
            valor = str(bloque.get("valor", ""))

            buf.extend(align)
            buf.extend(size)
            buf.extend(bold)
            buf.extend(_encode_pos(valor + "\n"))
            buf.extend(ESC_BOLD_OFF)
            buf.extend(GS_SIZE_NORMAL)
            buf.extend(ESC_ALIGN_LEFT)

        elif tipo == "linea":
            caracter = str(bloque.get("caracter", "-"))[:1] or "-"
            buf.extend(ESC_ALIGN_LEFT)
            buf.extend(_encode_pos((caracter * columnas) + "\n"))

        elif tipo == "fila":
            izq = str(bloque.get("izquierda", ""))
            der = str(bloque.get("derecha", ""))
            size_key = str(bloque.get("tamano", "normal")).lower()
            size = SIZE_MAP.get(size_key, GS_SIZE_NORMAL)
            bold = ESC_BOLD_ON if bloque.get("negrita") else ESC_BOLD_OFF
            eff_cols = columnas // 2 if size_key in ("ancho", "wide", "doble", "double") else columnas

            espacio = eff_cols - len(izq) - len(der)
            if espacio >= 1:
                linea = f"{izq}{' ' * espacio}{der}"
            else:
                max_izq = max(1, eff_cols - len(der) - 1)
                linea = f"{izq[:max_izq]} {der}"

            buf.extend(ESC_ALIGN_LEFT)
            buf.extend(size)
            buf.extend(bold)
            buf.extend(_encode_pos(linea + "\n"))
            buf.extend(ESC_BOLD_OFF)
            buf.extend(GS_SIZE_NORMAL)

        elif tipo == "qr":
            valor = str(bloque.get("valor", ""))
            if valor:
                buf.extend(_escpos_qr(valor, int(bloque.get("tamano", 6))))

        elif tipo == "barcode":
            valor = str(bloque.get("valor", ""))
            if valor:
                buf.extend(_escpos_barcode(valor, str(bloque.get("formato", "CODE128"))))

        elif tipo == "salto":
            lineas = max(1, int(bloque.get("lineas", 1)))
            buf.extend(b"\n" * lineas)

    if payload.get("cortar", True):
        buf.extend(GS_CUT_PARTIAL)

    if payload.get("abrir_cajon", False):
        buf.extend(ESC_OPEN_DRAWER)

    return bytes(buf)


def imprimir_pos_bloques(payload: dict[str, Any], config: dict[str, Any] | None = None) -> str:
    impresora = resolver_impresora(payload.get("impresora"), config, tipo="pos")
    copias = max(1, int(payload.get("copias", 1)))
    raw = construir_escpos_bloques(payload)
    for i in range(copias):
        enviar_raw(impresora, raw, job_name=f"Ticket POS ({i + 1}/{copias})")
    return f"Ticket POS enviado a '{impresora}' ({copias} copia/s)"


def imprimir_pos_texto(payload: dict[str, Any], config: dict[str, Any] | None = None) -> str:
    impresora = resolver_impresora(payload.get("impresora"), config, tipo="pos_texto")
    copias = max(1, int(payload.get("copias", 1)))
    contenido = str(payload.get("contenido", ""))

    buf = bytearray()
    buf.extend(ESC_INIT)
    buf.extend(ESC_CP850)
    buf.extend(_encode_pos(contenido))
    if not contenido.endswith("\n"):
        buf.extend(b"\n")
    if payload.get("cortar", True):
        buf.extend(GS_CUT_PARTIAL)
    if payload.get("abrir_cajon", False):
        buf.extend(ESC_OPEN_DRAWER)

    raw = bytes(buf)
    for i in range(copias):
        enviar_raw(impresora, raw, job_name=f"Ticket POS Texto ({i + 1}/{copias})")
    return f"Texto POS enviado a '{impresora}' ({copias} copia/s)"


def imprimir_normal_texto(payload: dict[str, Any], config: dict[str, Any] | None = None) -> str:
    impresora = resolver_impresora(payload.get("impresora"), config, tipo="normal_texto")
    copias = max(1, int(payload.get("copias", 1)))
    titulo = str(payload.get("titulo", "Documento"))
    fuente_nombre = str(payload.get("fuente", "Consolas"))
    tamano_pt = max(6, int(payload.get("tamano_fuente", 10)))
    contenido = str(payload.get("contenido", ""))
    archivo_salida = payload.get("archivo_salida")

    for _ in range(copias):
        hdc = win32ui.CreateDC()
        hdc.CreatePrinterDC(impresora)
        try:
            dpi_y = hdc.GetDeviceCaps(win32con.LOGPIXELSY)
            page_width = hdc.GetDeviceCaps(win32con.HORZRES)
            page_height = hdc.GetDeviceCaps(win32con.VERTRES)

            margin_x = int(dpi_y * 0.4)
            margin_y = int(dpi_y * 0.4)
            font_height = -int(tamano_pt * dpi_y / 72.0)

            font = win32ui.CreateFont(
                {
                    "name": fuente_nombre,
                    "height": font_height,
                    "weight": 400,
                }
            )
            hdc.SelectObject(font)
            line_height = int(abs(font_height) * 1.35)

            if archivo_salida:
                hdc.StartDoc(titulo, str(archivo_salida))
            else:
                hdc.StartDoc(titulo)
            hdc.StartPage()
            y = margin_y

            for raw_line in contenido.splitlines():
                if y + line_height > page_height - margin_y:
                    hdc.EndPage()
                    hdc.StartPage()
                    y = margin_y
                hdc.TextOut(margin_x, y, raw_line[: max(1, (page_width - 2 * margin_x) // max(1, abs(font_height) // 2))])
                y += line_height

            hdc.EndPage()
            hdc.EndDoc()
        finally:
            hdc.DeleteDC()

    return f"Texto enviado a '{impresora}' ({copias} copia/s)"


def _find_sumatra_pdf(base_dir: str | None = None) -> str | None:
    candidates = []
    if base_dir:
        candidates.append(os.path.join(base_dir, "SumatraPDF.exe"))
    in_path = shutil.which("SumatraPDF.exe")
    if in_path:
        candidates.append(in_path)
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def _print_pdf_with_sumatra(
    sumatra_path: str,
    pdf_path: str,
    impresora: str,
    copias: int,
    opciones: dict[str, Any],
) -> None:
    ajuste = str(opciones.get("ajuste", "noscale")).lower()
    if ajuste not in ("noscale", "fit", "shrink"):
        ajuste = "noscale"
    settings = [ajuste, f"{copias}x"]
    orientacion = str(opciones.get("orientacion", "")).lower()
    if orientacion in ("portrait", "landscape"):
        settings.append(orientacion)

    cmd = [
        sumatra_path,
        "-print-to",
        impresora,
        "-print-settings",
        ",".join(settings),
        "-silent",
        pdf_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(f"SumatraPDF error ({result.returncode}): {result.stderr.strip()}")


def _print_pdf_with_pypdfium(
    pdf_bytes: bytes,
    impresora: str,
    copias: int,
    opciones: dict[str, Any],
    job_name: str = "Documento PDF",
) -> None:
    ajuste = str(opciones.get("ajuste", "noscale")).lower()
    orientacion = str(opciones.get("orientacion", "")).lower()
    archivo_salida = opciones.get("archivo_salida")

    pdf = pdfium.PdfDocument(pdf_bytes)
    try:
        for _ in range(copias):
            hdc = win32ui.CreateDC()
            hdc.CreatePrinterDC(impresora)
            try:
                dpi_x = hdc.GetDeviceCaps(win32con.LOGPIXELSX)
                dpi_y = hdc.GetDeviceCaps(win32con.LOGPIXELSY)
                printable_w = hdc.GetDeviceCaps(win32con.HORZRES)
                printable_h = hdc.GetDeviceCaps(win32con.VERTRES)

                # Renderizamos a máx 300 DPI para nitidez sin exceso de memoria
                render_dpi = min(max(dpi_x, dpi_y), 300)
                scale = render_dpi / 72.0

                if archivo_salida:
                    hdc.StartDoc(job_name, str(archivo_salida))
                else:
                    hdc.StartDoc(job_name)
                for page_idx in range(len(pdf)):
                    page = pdf[page_idx]
                    page_w_pt, page_h_pt = page.get_size()
                    bitmap = page.render(scale=scale)
                    pil_img = bitmap.to_pil()
                    if pil_img.mode != "RGB":
                        pil_img = pil_img.convert("RGB")

                    if orientacion == "landscape" and pil_img.height > pil_img.width:
                        pil_img = pil_img.rotate(90, expand=True)
                        page_w_pt, page_h_pt = page_h_pt, page_w_pt
                    elif orientacion == "portrait" and pil_img.width > pil_img.height:
                        pil_img = pil_img.rotate(90, expand=True)
                        page_w_pt, page_h_pt = page_h_pt, page_w_pt

                    target_w = int(page_w_pt * dpi_x / 72.0)
                    target_h = int(page_h_pt * dpi_y / 72.0)

                    if ajuste == "fit":
                        ratio = min(printable_w / target_w, printable_h / target_h)
                        draw_w = int(target_w * ratio)
                        draw_h = int(target_h * ratio)
                    elif ajuste == "shrink":
                        ratio = min(1.0, printable_w / target_w, printable_h / target_h)
                        draw_w = int(target_w * ratio)
                        draw_h = int(target_h * ratio)
                    else:  # noscale
                        draw_w = target_w
                        draw_h = target_h

                    hdc.StartPage()
                    dib = ImageWin.Dib(pil_img)
                    dib.draw(hdc.GetHandleOutput(), (0, 0, draw_w, draw_h))
                    hdc.EndPage()

                hdc.EndDoc()
            finally:
                hdc.DeleteDC()
    finally:
        pdf.close()


def descargar_pdf(url: str, headers: dict[str, Any] | None = None, timeout: int = 30) -> bytes:
    req_headers = {"User-Agent": "ImpresoraClient/1.0"}
    if isinstance(headers, dict):
        req_headers.update({str(k): str(v) for k, v in headers.items()})

    response = requests.get(url, headers=req_headers, timeout=timeout)
    response.raise_for_status()

    content = response.content
    if not content.startswith(b"%PDF"):
        content_type = response.headers.get("Content-Type", "desconocido")
        raise ValueError(
            f"La URL no devolvió un PDF válido (Content-Type: {content_type})"
        )
    return content


def imprimir_pdf_url(
    payload: dict[str, Any],
    config: dict[str, Any] | None = None,
    base_dir: str | None = None,
) -> str:
    url = str(payload.get("url", "")).strip()
    if not url:
        raise ValueError("Falta el campo 'url' para imprimir PDF.")

    impresora = resolver_impresora(payload.get("impresora"), config, tipo="pdf_url")
    copias = max(1, int(payload.get("copias", 1)))
    headers = payload.get("headers")
    opciones = payload.get("opciones") or {}

    pdf_bytes = descargar_pdf(url, headers=headers)

    sumatra_path = _find_sumatra_pdf(base_dir)
    if sumatra_path:
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
                tmp.write(pdf_bytes)
                temp_path = tmp.name
            _print_pdf_with_sumatra(sumatra_path, temp_path, impresora, copias, opciones)
        finally:
            if temp_path and os.path.exists(temp_path) and opciones.get("eliminar_temporal", True):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
    else:
        _print_pdf_with_pypdfium(pdf_bytes, impresora, copias, opciones, job_name=url)

    if opciones.get("abrir_cajon", False):
        abrir_cajon(impresora)

    return f"PDF impreso en '{impresora}' ({copias} copia/s)"


def _extraer_comando(data: Any) -> dict[str, Any] | None:
    """Extrae el diccionario de comando aunque venga envuelto en utf8Data o data."""
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError:
            return None
    if not isinstance(data, dict):
        return None
    if "accion" in data:
        return data
    for key in ("utf8Data", "data", "payload"):
        nested = data.get(key)
        if isinstance(nested, str):
            try:
                nested = json.loads(nested)
            except json.JSONDecodeError:
                continue
        if isinstance(nested, dict) and "accion" in nested:
            return nested
    return None


def procesar_comando(
    raw_data: Any,
    config: dict[str, Any] | None = None,
    base_dir: str | None = None,
) -> dict[str, Any] | None:
    comando = _extraer_comando(raw_data)
    if not comando:
        return None

    accion = str(comando.get("accion", "")).lower()
    request_id = comando.get("request_id")

    if accion == "listar_impresoras":
        info = listar_impresoras()
        return {
            "accion": "respuesta_impresoras",
            "request_id": request_id,
            "ok": True,
            **info,
        }

    if accion == "notificacion":
        return {
            "accion": "notificacion",
            "titulo": str(comando.get("titulo", "Impresora")),
            "mensaje": str(comando.get("mensaje", "")),
        }

    if accion == "imprimir":
        tipo = str(comando.get("tipo", "")).lower()
        try:
            if tipo == "pdf_url":
                detalle = imprimir_pdf_url(comando, config=config, base_dir=base_dir)
            elif tipo == "pos":
                detalle = imprimir_pos_bloques(comando, config=config)
            elif tipo == "pos_texto":
                detalle = imprimir_pos_texto(comando, config=config)
            elif tipo == "normal_texto":
                detalle = imprimir_normal_texto(comando, config=config)
            else:
                raise ValueError(f"Tipo de impresión no soportado: '{tipo}'")

            return {
                "accion": "respuesta_impresion",
                "request_id": request_id,
                "ok": True,
                "tipo": tipo,
                "mensaje": detalle,
            }
        except Exception as ex:
            return {
                "accion": "respuesta_impresion",
                "request_id": request_id,
                "ok": False,
                "tipo": tipo,
                "error": str(ex),
            }

    return None
