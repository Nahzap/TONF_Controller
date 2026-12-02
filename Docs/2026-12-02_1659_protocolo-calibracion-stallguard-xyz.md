# Protocolo de calibración StallGuard XYZ

2 de diciembre de 2026, 16:59 (hora local America/Santiago).

Documento único del protocolo automático `TONF_CAL_SG_XYZ`: identidad, secuencia StallGuard, API/CLI y control por USB desde el PC orquestador (que también mueve otros motores). Reemplaza para X/Y/Z el esquema antiguo de `Docs/2026-10-09_1425_autocalibracion.md` (atasco/`M119`).

## Identidad (obligatoria)

| Campo | Valor |
|---|---|
| `PROTOCOL_ID` | `tonf.calibracion.stallguard.xyz` |
| `PROTOCOL_NAME` | `TONF_CAL_SG_XYZ` |
| `PROTOCOL_VERSION` | `1.0.0` |
| `PROTOCOL_ROLE` | `calibracion_ejes_lineales_stallguard` |
| Paquete Python | `tonf.calibracion` |
| CLI | `python -m tonf calibrar` |
| Placa | BTT SKR V1.4 Turbo · Marlin 2.1.2 «TONF SKR» · TMC2209 |
| Ejes de **este** protocolo | X (antorcha L↔R), Y (eleva/baja), Z (cámara) |

Cualquier rutina que abra el USB de la SKR debe comprobar `protocol_id == "tonf.calibracion.stallguard.xyz"` (o el banner `TONF_CAL_SG_XYZ`) **antes** de enviar G-code. Si el id no coincide, no es este sistema.

### Qué no es este protocolo

| Id / comando | Uso | ¿Abrir el COM de la SKR TONF? |
|---|---|---|
| `tonf.calibracion` / `tonf calibrar` | Medir topes StallGuard XYZ y aparcar medios | Sí, exclusivo |
| `tonf.suite` | Secuencia en vacío de canales | Solo a propósito; **no** junto a calibrar |
| `tonf.menu` | Menú serial interactivo | No desde el orquestador |
| `tonf.enviar` | Stream pensado para grbl | **Nunca** a este Marlin |
| `tonf.indicadores` | Medidas de enlace / latencia | No mueve ejes |
| `tonf.manual.calibrate.Calibrator` | Rutina antigua por pasos + `M119` | Obsoleta para XYZ |
| Otros drivers / PLC / otro USB del mismo PC | Sus ejes | **Otro** puerto; no compartir el handle COM de la SKR |

A y B existen en `banco.toml` pero están inactivos: **no** forman parte de `TONF_CAL_SG_XYZ`.

## Qué resuelve

Sin finales mecánicos: el tope es metal + StallGuard4 del TMC2209 (`sg_result` bajo). Al cumplirse la condición: `M410`, corriente de tope y aparcado al punto medio. Los tres ejes quedan sostenidos (`M84 S0`, sin soltar Y).

| Eje | Partida (`banco.toml`) | Búsqueda | Umbral | Piso marcha | Muestras |
|---|---|---|---|---|---|
| X | `minimo` | solo máximo | 99 (`sg` ≤ 99) | 160 | 2 |
| Y | `minimo` (gravedad) | solo máximo | 180 | 200 | 1 |
| Z | `libre` | tope A → sentido contrario → tope B | 170 | 220 | 1 |

Condición de corte (host): `Caida(umbral, fraccion, muestras, piso)` — no corta mientras el pico de marcha libre no haya alcanzado `piso`.

## Regla de oro en un PC con varios motores

1. **Un dueño por puerto.** Mientras corre `TONF_CAL_SG_XYZ`, ningún otro proceso abre el COM de la SKR.
2. **No multiplexar G-code.** No intercales órdenes de otros motores en el mismo stream serial de la SKR.
3. **Separar handles.** El orquestador identifica este cliente con `PROTOCOL_ID`. Los demás motores usan sus propios dispositivos/APIs.
4. **No `M18`/`M84` global** desde otros módulos si Y debe quedar retenida (`M84 S0` + hold lo gestiona este protocolo).
5. Abrir el COM **reinicia** el LPC1769 (DTR en Windows). Esperar `espera_apertura_s` (3 s) antes de la primera orden.

## Hardware y puerto USB

| Pieza | Dato |
|---|---|
| USB | USB-B de la SKR → el PC que corre este protocolo |
| Baud | 115200 |
| Jumpers | 5V SEL en **+5V–VDD**; VMOT 12 V presente |
| Puerto | El que Windows asigne a **esta** SKR (banco de desarrollo: COM6). En el PC orquestador: listar y fijar |

```powershell
python -m tonf puertos
```

```toml
[enlace]
puerto = "COMx"   # SKR TONF en ESTE PC
baud = 115200
espera_apertura_s = 3.0
```

## Instalación (PC orquestador u otro)

```powershell
git clone https://github.com/Nahzap/TONF_Controller.git
cd TONF_Controller
py -3.11 -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"
```

Python ≥ 3.11. Runtime: `pyserial`.

## Secuencia automática

1. Abrir COM (reinicia LPC1769; esperar `espera_apertura_s`).
2. Banner de identidad `TONF_CAL_SG_XYZ` / `PROTOCOL_ID`.
3. `M17`, corriente Y de hold, `M84 S0`, `M17`.
4. Arranque de sesión (`M115`, `M203`, `M92`, `M122`, …) — sin prompt.
5. Por cada eje activo del plan (orden X → Y → Z):
   - `M211 S0`.
   - Corriente de búsqueda, stealthChop, `M914` con umbral del canal.
   - Si `partida=minimo`: `G92` en 0 y un `G1` continuo al máximo; StallGuard en vivo; corte → medio.
   - Si `partida=libre`: StallGuard tope A, separarse, StallGuard tope B en sentido opuesto → medio.
   - Guardar `config/calibracion/{eje}.json` y sostener el medio.
6. Cierre de sesión (mantiene hold / medio).
7. `M114` final y `ProtocolResult` estructurado.

Trazas SG: `config/calibracion/sg_{eje}_*.csv` (locales; no versionar).

## Resolución de paso mínimo

Un paso de Marlin = `1 / pasos_por_mm` (con micropasos del planificador).

| Eje | pasos/mm | mm/paso | µm/paso |
|---|---|---|---|
| X | 80 | 0,0125 | 12,5 |
| Y | 80 | 0,0125 | 12,5 |
| Z | 400 | 0,0025 | 2,5 |

## Referencias de tramo declarado

Orientan la consigna; el tope real es StallGuard. Techo de seguridad: `limites_mm` en `banco.toml`.

| Eje | `inicio`…`fin` declarado | Rol físico |
|---|---|---|
| X | 0…200 mm | antorcha L↔R |
| Y | 0…370 mm | antorcha eleva/baja |
| Z | 0…200 mm | cámara; partida libre mide ambos extremos |

## API

```python
from tonf.calibracion import PROTOCOL_ID, run_from_config

result = run_from_config(clear_json=True, puerto="COMx")  # puerto opcional
assert result.protocol_id == PROTOCOL_ID
if not result.ok:
    raise RuntimeError(result.message)
for axis in result.axes:
    print(axis.eje, axis.longitud_mm, axis.punto_medio_mm, axis.resolucion_um)
```

`ProtocolResult`: `protocol_id`, `protocol_name`, `protocol_version`, `protocol_role`, `protocol_doc`, `ok`, `exit_code`, `message`, `axes`, `m114`.

## CLI

```powershell
python -m tonf calibrar --listar
python -m tonf calibrar --puerto COMx --borrar-json --json
python -m tonf calibrar --eje X --eje Y
```

El orquestador por subprocess debe: capturar stdout → parsear la línea JSON → exigir `protocol_id` → si `ok` es false, no usar medios.

Script de desarrollo (mismo protocolo): `scripts/_recal_xyz.py`.

## Precondiciones físicas

- Fuente 12 V, puente 5V SEL en +5V–VDD.
- X e Y en el **mínimo físico** (Y por gravedad).
- Z en posición libre cualquiera.
- Ningún otro software abriendo el mismo COM.
- No mezclar en ese COM órdenes de `suite` / `menu` / `enviar` mientras corre este protocolo.

## Después de calibrar

Los tres ejes quedan en el **punto medio** con hold. Leer `result.m114` / `axis.m114`. Para mover XYZ después: cliente TONF que respete los json — no el stack de otros motores.

## Checklist anti-mezcla

- [ ] El job se registra como `tonf.calibracion.stallguard.xyz`.
- [ ] El COM es el de la SKR TONF, no el de otro driver.
- [ ] No se llama `tonf enviar` ni `tonf menu` en paralelo.
- [ ] No se abre el mismo COM desde el controlador de los otros motores.
- [ ] Tras la corrida se valida `protocol_id` y `ok`.

## Última corrida de referencia

| Eje | Vector (mm) | Corte SG |
|---|---|---|
| X | `[0 → 193,47 → 386,94]` | 32 (pico 238) |
| Y | `[0 → 115,08 → 230,15]` | 158 (pico 236) |
| Z | `[0 → 202,5 → 405]` | A 140 / B 38 |

`M114` al sostener: `X:-193.47 Y:-115.07 Z:-202.50`.

Nota: Y midió ~230 mm frente a ref 370 mm; el umbral 180 corta al primer `sg` ≤ 180 con pico ≥ 200. Ajustar umbral/piso en `banco.toml` si se exige el recorrido completo.
