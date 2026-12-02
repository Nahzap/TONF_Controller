# Control USB desde el PC orquestador

2 de diciembre de 2026, 16:57 (hora local America/Santiago).

Guía para el computador que **orquesta el sistema completo** y ya mueve **otros motores** por sus propios controladores. Este documento dice cómo hablar **solo** con la placa TONF (SKR + Marlin) por USB, sin mezclar ese enlace con el resto de ejes.

Documento hermano del protocolo de calibración: `Docs/2026-12-02_1149_protocolo-calibracion-stallguard-xyz.md`.

## Identidad — filtrar antes de tocar el COM

| Campo | Valor |
|---|---|
| `PROTOCOL_ID` | `tonf.calibracion.stallguard.xyz` |
| `PROTOCOL_NAME` | `TONF_CAL_SG_XYZ` |
| `PROTOCOL_VERSION` | `1.0.0` |
| `PROTOCOL_ROLE` | `calibracion_ejes_lineales_stallguard` |
| Paquete | `tonf.calibracion` |
| CLI | `python -m tonf calibrar` |
| Placa | BTT SKR V1.4 Turbo · Marlin 2.1.2 «TONF SKR» · TMC2209 |
| Ejes de **este** protocolo | X (antorcha L↔R), Y (eleva/baja), Z (cámara) |

Cualquier rutina del orquestador que abra el USB de la SKR debe comprobar `protocol_id == "tonf.calibracion.stallguard.xyz"` (o el banner `TONF_CAL_SG_XYZ`) **antes** de enviar G-code. Si el id no coincide, no es este sistema: no usar este puerto ni este paquete.

### Qué no es este control

| Id / comando | Uso | ¿Abrir el COM de la SKR TONF? |
|---|---|---|
| `tonf.calibracion` / `tonf calibrar` | Medir topes StallGuard XYZ y aparcar medios | Sí, exclusivo |
| `tonf.suite` | Secuencia en vacío de canales | Solo si el orquestador lo pide a propósito; **no** junto a calibrar |
| `tonf.menu` | Menú serial interactivo | No desde el orquestador |
| `tonf.enviar` | Stream pensado para grbl | **Nunca** a este Marlin |
| Otros drivers / PLC / otro USB de motores del mismo PC | Sus ejes | **Otro** puerto; no compartir el handle COM de la SKR |

A y B existen en `banco.toml` pero están inactivos: **no** forman parte de `TONF_CAL_SG_XYZ`.

## Regla de oro en un PC con varios motores

1. **Un dueño por puerto.** Mientras corre `TONF_CAL_SG_XYZ`, ningún otro proceso abre el COM de la SKR (ni Putty, ni otro script, ni otro controlador).
2. **No multiplexar G-code.** No intercales órdenes de otros motores en el mismo stream serial de la SKR.
3. **Separar handles.** El orquestador mantiene el USB de la SKR en un cliente identificado (`PROTOCOL_ID`). Los demás motores usan sus propios dispositivos/APIs.
4. **No `M18`/`M84` global** desde otros módulos si Y debe quedar retenida tras calibrar (`M84 S0` + hold lo gestiona este protocolo).
5. Abrir el COM **reinicia** el LPC1769 (DTR en Windows). Esperar `espera_apertura_s` (3 s en `banco.toml`) antes de la primera orden.

## Hardware y puerto en el PC orquestador

| Pieza | Dato |
|---|---|
| USB | USB-B de la SKR → este PC |
| Baud | 115200 |
| Jumpers | 5V SEL en **+5V–VDD**; VMOT 12 V presente |
| Puerto | El que asigne Windows a **esta** SKR (hoy en el banco de desarrollo: COM6). En el PC orquestador será otro número: listarlo y fijarlo |

Listar puertos (sin mover nada):

```powershell
python -m tonf puertos
```

Fijar el COM en `config/banco.toml`:

```toml
[enlace]
puerto = "COMx"   # el de la SKR TONF en ESTE PC
baud = 115200
espera_apertura_s = 3.0
```

O bien por CLI, sin editar el archivo:

```powershell
python -m tonf calibrar --puerto COMx --listar
python -m tonf calibrar --puerto COMx --borrar-json --json
```

## Instalación en el PC orquestador

```powershell
git clone https://github.com/Nahzap/TONF_Controller.git
cd TONF_Controller
py -3.11 -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"
```

Python ≥ 3.11. Dependencia de runtime: `pyserial`.

## Cómo invocar la calibración (automática)

### CLI (recomendado para subprocess del orquestador)

```powershell
# Dry-run: identidad + plan, sin abrir el puerto
python -m tonf calibrar --listar

# Corrida completa; JSON de resultado en una línea (machine-readable)
python -m tonf calibrar --borrar-json --json
```

El orquestador debe:

1. Lanzar el proceso y capturar stdout.
2. Parsear la línea JSON (`ProtocolResult.to_dict()`).
3. Exigir `protocol_id == "tonf.calibracion.stallguard.xyz"`.
4. Si `ok` es false, no asumir medios válidos; no seguir con trayectorias XYZ.

### API Python (mismo intérprete)

```python
from tonf.calibracion import PROTOCOL_ID, run_from_config

result = run_from_config(clear_json=True, puerto="COMx")  # puerto opcional
assert result.protocol_id == PROTOCOL_ID
if not result.ok:
    raise RuntimeError(result.message)

for axis in result.axes:
    # longitud_mm, punto_medio_mm, resolucion_um, m114, path
    ...
```

Salida útil: `config/calibracion/{X,Y,Z}.json` y trazas `config/calibracion/sg_*` (locales; no hace falta versionarlas).

## Precondiciones físicas (ejes TONF)

- X e Y en el **mínimo físico** (Y suele caer por gravedad).
- Z en cualquier posición libre.
- Fuente 12 V y puente de lógica como arriba.
- Ningún otro software abriendo el mismo COM.

## Después de calibrar

Los tres ejes quedan en el **punto medio** con hold (`M84 S0`). El orquestador lee `result.m114` / `axis.m114` como marco lógico (valores negativos respecto al máximo medido, según el sentido del banco).

Para mover esos ejes **después**, usar las órdenes del menú/suite TONF o un cliente propio que respete los json de calibración — no reutilizar stacks de otros motores.

## Checklist anti-mezcla

- [ ] El job del orquestador se llama / registra `tonf.calibracion.stallguard.xyz`.
- [ ] El COM es el de la SKR TONF, no el de otro driver.
- [ ] No se llama `tonf enviar`, ni se abre `tonf menu` en paralelo.
- [ ] No se abre el mismo COM desde el controlador de los otros motores.
- [ ] Tras la corrida se valida `protocol_id` y `ok` antes de usar longitudes/medios.

## Referencias

| Documento | Contenido |
|---|---|
| `Docs/2026-12-02_1149_protocolo-calibracion-stallguard-xyz.md` | Protocolo StallGuard, umbrales, secuencia, resolución |
| `README.md` | Operación del banco |
| `config/banco.toml` | Puerto, corrientes, partida, umbrales |
| `src/tonf/calibracion/` | Implementación automática |
