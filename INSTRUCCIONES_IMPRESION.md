# Protocolo de Comandos WebSocket para `impresora.py`

Este documento define los mensajes JSON que tu panel web (PHP / JS) puede enviar a través del WebSocket para controlar la impresión en Windows (impresora POS térmica, impresora normal A4/Carta y PDFs generados con **FPDF** desde una URL).

---

## 1. Estructura general de un comando

Todos los mensajes llevan `"accion"`. Si no se envía `"impresora"`, el cliente usará la impresora predeterminada configurada en `config.json` o la predeterminada de Windows.

| Campo | Obligatorio | Descripción |
|---|---|---|
| `accion` | Sí | `"imprimir"`, `"listar_impresoras"` o `"notificacion"`. |
| `tipo` | Si `accion = "imprimir"` | `"pdf_url"`, `"pos"`, `"pos_texto"` o `"normal_texto"`. |
| `impresora` | No | Nombre exacto de la impresora en Windows (ej. `"POS-80"`, `"HP LaserJet"`). |
| `copias` | No | Número de copias (por defecto `1`). |

---

## 2. Imprimir un PDF desde una URL (FPDF en PHP)

Ideal para tu panel actual: PHP genera el PDF con **FPDF** al consultar la URL (por ejemplo `factura_pdf.php?id=1045` o `ticket_pos.php?venta_id=502`), y el cliente Python descarga ese PDF temporalmente y lo envía directo a la impresora sin abrir ventanas.

### JSON a enviar

```json
{
  "accion": "imprimir",
  "tipo": "pdf_url",
  "impresora": "HP LaserJet Pro",
  "copias": 1,
  "url": "https://panel.mi-negocio-ejemplo.com/factura_pdf.php?id=1045",
  "headers": {
    "Authorization": "Bearer TU_TOKEN_OPCIONAL"
  },
  "opciones": {
    "ajuste": "noscale",
    "orientacion": "portrait",
    "abrir_cajon": false
  }
}
```

### Parámetros de `pdf_url`

| Campo | Obligatorio | Valores / Descripción |
|---|---|---|
| `url` | Sí | URL completa del script PHP (FPDF) que devuelve `Content-Type: application/pdf`. |
| `impresora` | No | Sirve tanto para impresora normal (A4/Carta) como para impresora térmica POS si el PDF de FPDF ya tiene tamaño 80mm/58mm. |
| `copias` | No | Cantidad de copias (ej. `2` para original y copia). |
| `headers` | No | Encabezados HTTP opcionales (`Authorization`, `X-API-Key`, `Cookie`) si tu endpoint PHP requiere autenticación. |
| `opciones.ajuste` | No | `"noscale"` (respeta el tamaño exacto de FPDF, recomendado para tickets POS), `"fit"` (ajusta a la hoja) o `"shrink"` (solo reduce si se sale). |
| `opciones.orientacion` | No | `"portrait"` (vertical) o `"landscape"` (horizontal). |
| `opciones.abrir_cajon` | No | `true` / `false` (envía pulso ESC/POS al cajón después de imprimir en una POS). |

### Cómo funciona por dentro en Windows
1. Python descarga el PDF usando `requests` / `urllib` hacia una carpeta temporal (`%TEMP%`).
2. Verifica que el archivo descargado empiece por `%PDF` (evita imprimir páginas de error HTML de PHP).
3. Lo imprime en segundo plano (sin diálogo de impresión):
   - **Método recomendado:** `SumatraPDF.exe` (un solo binario portable de ~7 MB que puedes poner junto a `impresora.exe`):
     `SumatraPDF.exe -print-to "NombreImpresora" -print-settings "noscale,1x" -silent archivo.pdf`
   - **Alternativa sin externos:** convertir cada página a imagen y enviarla por `win32ui`, o `ShellExecute(..., "printto", ...)` (menos recomendable porque abre el visor predeterminado).
4. Borra el PDF temporal al terminar y responde por WebSocket con éxito o error.

### Recomendación en tu PHP (FPDF)
Asegúrate de que el script devuelva el PDF directamente en la respuesta HTTP:
```php
header('Content-Type: application/pdf');
$pdf->Output('I', 'documento.pdf'); // 'I' lo envía inline al cuerpo de la respuesta
```

---

## 3. Impresora POS / Térmica por comandos ESC/POS (`tipo: "pos"`)

Útil cuando quieres velocidad instantánea (sin generar PDF) o control total de negritas, tamaño, QR, corte de papel y cajón monedero.

### Tipos de `bloques` soportados

| `tipo` de bloque | Campos | Efecto |
|---|---|---|
| `"texto"` | `valor`, `alineacion` (`"izquierda"`, `"centro"`, `"derecha"`), `negrita` (`bool`), `tamano` (`"normal"`, `"alto"`, `"ancho"`, `"doble"`) | Imprime texto con formato ESC/POS. |
| `"linea"` | `caracter` (`"-"`, `"="`, `"*"`) | Dibuja una línea separadora del ancho del papel. |
| `"fila"` | `izquierda`, `derecha`, `negrita`, `tamano` | Alinea un texto a la izquierda y otro a la derecha (ideal para `producto` y `precio`). |
| `"qr"` | `valor`, `tamano` (`1` a `16`) | Genera e imprime un código QR nativo en la impresora térmica. |
| `"barcode"` | `valor`, `formato` (`"CODE128"`, `"EAN13"`) | Imprime código de barras. |
| `"salto"` | `lineas` (ej. `3`) | Avanza papel antes del corte. |

### Opciones globales de `pos`
- `ancho_papel`: `58` (32 caracteres aprox.) u `80` (42–48 caracteres aprox.).
- `cortar`: `true` envía comando de corte (`GS V`).
- `abrir_cajon`: `true` envía pulso al puerto RJ11 del cajón (`ESC p`).

---

## 4. Impresora POS con texto plano rápido (`tipo: "pos_texto"`)

Si ya armaste todo el ticket como texto preformateado en PHP y solo quieres enviarlo tal cual con corte de papel:

```json
{
  "accion": "imprimir",
  "tipo": "pos_texto",
  "impresora": "POS-80",
  "contenido": "COMANDA #14\n------------------------\n1x Hamburguesa\n",
  "cortar": true,
  "abrir_cajon": false
}
```

---

## 5. Impresora normal con texto plano (`tipo: "normal_texto"`)

Para imprimir reportes simples en hoja A4/Carta sin generar PDF:

```json
{
  "accion": "imprimir",
  "tipo": "normal_texto",
  "impresora": "HP LaserJet Pro",
  "copias": 1,
  "fuente": "Consolas",
  "tamano_fuente": 10,
  "contenido": "CIERRE DE CAJA\nTotal: $430.00"
}
```

---

## 6. Comandos auxiliares

### Listar impresoras instaladas en la PC
Envías:
```json
{ "accion": "listar_impresoras", "request_id": "req-001" }
```
El cliente puede responder por WebSocket con la lista real de Windows para llenar un `<select>` en tu panel:
```json
{
  "accion": "respuesta_impresoras",
  "request_id": "req-001",
  "predeterminada": "POS-80",
  "impresoras": ["POS-80", "HP LaserJet Pro", "Microsoft Print to PDF"]
}
```

### Notificación simple
```json
{
  "accion": "notificacion",
  "titulo": "Nuevo pedido",
  "mensaje": "Pedido #1045 recibido"
}
```
