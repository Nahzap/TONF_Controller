# Protocolo de calibración StallGuard XYZ

2 de diciembre de 2026, 11:49 (hora local America/Santiago).

## Identidad (obligatoria para el orquestador)

| Campo | Valor |
|---|---|
| `PROTOCOL_ID` | `tonf.calibracion.stallguard.xyz` |
| `PROTOCOL_NAME` | `TONF_CAL_SG_XYZ` |
| `PROTOCOL_VERSION` | `1.0.0` |
| `PROTOCOL_ROLE` | `calibracion_ejes_lineales_stallguard` |
| Paquete Python | `tonf.calibracion` |
| CLI | `tonf calibrar` |

Este protocolo **no** es ninguno de estos otros controles del mismo repositorio:

| Sistema | Qué hace |
|---|---|
| `tonf.suite` | Secuencia en vacío de canales activos |
| `tonf.menu` | Menú serial interactivo (`tonf>`) |
| `tonf.enviar` | Stream de G-code con protocolo grbl |
| `tonf.indicadores` | Medidas de enlace / latencia |
| `tonf.manual.calibrate.Calibrator` | Rutina antigua por pasos + `M119` (obsoleta para XYZ) |

El orquestador del sistema completo debe invocar **solo** `tonf.calibracion` (o `tonf calibrar`) cuando necesite medir topes y aparcar medios. Antes de mezclar órdenes, filtrar por `PROTOCOL_ID`.

Control desde **otro PC** (USB exclusivo, conviviendo con otros motores): `Docs/2026-12-02_1657_control-usb-pc-orquestador.md`.

La documentación anterior de octubre de 2026 (`Docs/2026-10-09_1425_autocalibracion.md`) describe el esquema por atasco/`M119`. **Este documento lo reemplaza para X, Y y Z.**

## Qué resuelve

Sin finales mecánicos: el tope es metal + StallGuard4 del TMC2209 (`sg_result` bajo). Al cumplirse la condición: `M410`, corriente de tope y aparcado al punto medio. Los tres ejes quedan sostenidos (`M84 S0`, sin soltar Y).

| Eje | Partida (`banco.toml`) | Búsqueda | Umbral | Piso marcha | Muestras |
|---|---|---|---|---|---|
| X | `minimo` | solo máximo | 99 (`sg` ≤ 99) | 160 | 2 |
| Y | `minimo` (gravedad) | solo máximo | 180 | 200 | 1 |
| Z | `libre` | tope A → sentido contrario → tope B | 170 | 220 | 1 |

Condición de corte (host): `Caida(umbral, fraccion, muestras, piso)` — no corta mientras el pico de marcha libre no haya alcanzado `piso`.

## Secuencia automática

1. Abrir COM (reinicia LPC1769; esperar `espera_apertura_s`).
2. Banner de identidad `TONF_CAL_SG_XYZ` / `PROTOCOL_ID`.
3. `M17`, corriente Y de hold, `M84 S0`, `M17`.
4. Arranque de sesión (`M115`, `M203`, `M92`, `M122`, …) — mismo startup que el menú, sin prompt.
5. Por cada eje activo del plan (orden X → Y → Z):
   - `M211 S0` (límites blandos off para medir metal).
   - Corriente de búsqueda, stealthChop, `M914` con umbral del canal.
   - Si `partida=minimo`: `G92` en 0 y un `G1` continuo hacia el máximo; StallGuard en vivo; corte → medio.
   - Si `partida=libre`: StallGuard tope A, separarse, StallGuard tope B en sentido opuesto → medio.
   - Guardar `config/calibracion/{eje}.json` y sostener el medio.
6. `CERRAR` de sesión (mantiene hold / medio).
7. `M114` final y `ProtocolResult` estructurado.

Las trazas SG se escriben en `config/calibracion/sg_{eje}_*.csv` (y `*_ultimo.csv`).

## Resolución de paso mínimo

Un paso de Marlin = `1 / pasos_por_mm` (ya con micropasos del planificador).

| Eje | pasos/mm | mm/paso | µm/paso |
|---|---|---|---|
| X | 80 | 0,0125 | 12,5 |
| Y | 80 | 0,0125 | 12,5 |
| Z | 400 | 0,0025 | 2,5 |

## Referencias de tramo declarado

No son el metal medido. Orientan la consigna al arrancar la búsqueda:

| Eje | `inicio`…`fin` declarado | Rol físico |
|---|---|---|
| X | 0…200 mm | antorcha L↔R |
| Y | 0…370 mm | antorcha eleva/baja |
| Z | 0…200 mm | cámara; con partida libre mide ambos extremos |

El techo de seguridad del G1 es la caja `limites_mm` de `banco.toml`. El corte real es StallGuard.

## API para el controlador orquestador

```python
from tonf.calibracion import PROTOCOL_ID, run_from_config

result = run_from_config(clear_json=True)  # o run_protocol(bench, ...)
assert result.protocol_id == PROTOCOL_ID
if not result.ok:
    raise RuntimeError(result.message)
for axis in result.axes:
    print(axis.eje, axis.longitud_mm, axis.punto_medio_mm, axis.resolucion_um)
```

Campos de `ProtocolResult`:

- `protocol_id`, `protocol_name`, `protocol_version`, `protocol_role`, `protocol_doc`
- `ok`, `exit_code`, `message`
- `axes`: lista de `AxisResult` (longitud, medio, resolución, umbral, M114, path json)
- `m114`: dict de posiciones reportadas al cierre

## CLI

```powershell
.\.venv\Scripts\python.exe -m tonf calibrar
.\.venv\Scripts\python.exe -m tonf calibrar --listar
.\.venv\Scripts\python.exe -m tonf calibrar --borrar-json
.\.venv\Scripts\python.exe -m tonf calibrar --eje X --eje Y
```

`--listar` imprime identidad y plan sin abrir el puerto (seguro para el orquestador en dry-run).

Script de desarrollo que llama al mismo protocolo:

```powershell
.\.venv\Scripts\python.exe .\scripts\_recal_xyz.py
```

## Precondiciones físicas

- Fuente 12 V, puente 5V SEL en +5V–VDD, USB en COM del `banco.toml`.
- X e Y en el **mínimo físico** antes de arrancar (Y por gravedad).
- Z en posición libre cualquiera (no hace falta mínimo).
- No mezclar en el mismo COM órdenes de `suite` / `menu` / `enviar` mientras corre este protocolo.

## Última corrida de referencia (esta sesión)

| Eje | Vector (mm) | Corte SG |
|---|---|---|
| X | `[0 → 193,47 → 386,94]` | 32 (pico 238) |
| Y | `[0 → 115,08 → 230,15]` | 158 (pico 236) |
| Z | `[0 → 202,5 → 405]` | A 140 / B 38 |

`M114` al sostener: `X:-193.47 Y:-115.07 Z:-202.50`.

Nota: Y midió ~230 mm frente a ref 370 mm; el umbral 180 corta al primer `sg` ≤ 180 con pico ≥ 200. Ajustar umbral/piso en `banco.toml` si se exige el recorrido completo.
