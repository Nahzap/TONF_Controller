# TONF Controller

Banco de cinco ejes lineales sobre una BigTreeTech SKR V1.4 Turbo. El programa habla con la placa por USB, escribe las señales de cada canal y calibra por StallGuard, sin finales mecánicos. No es un host de impresora 3D.

La placa corre Marlin 2.1.2, máquina «TONF SKR», compilado el 24 de noviembre de 2026 a las 11:50:04. Los cinco zócalos llevan un TMC2209 en UART. Los canales son X, Y, Z, A y B (sin extrusores).

| Canal | Rol |
|---|---|
| X | Antorcha izquierda ↔ derecha |
| Y | Antorcha eleva ↔ baja |
| Z | Cámara acerca ↔ aleja |
| A / B | Ejes lineales adicionales (zócalos que eran E0/E1); inactivos hasta asignar rol |

El archivo que se edita para cambiar corrientes, avances, sentidos, umbral StallGuard y recorridos es `config/banco.toml`. La pasada de los canales activos es `scripts/suite.py`. Cada canal también tiene su programa en `scripts/`, y `BKP/` guarda la copia vigente de esos programas.

Repositorio: https://github.com/Nahzap/TONF_Controller.git

Este README es el documento de operación. Las notas con fecha y hora viven en `Docs/`.

## Qué hay que tener conectado

| Pieza | Dato de este banco |
|---|---|
| Placa | BTT SKR V1.4 Turbo, MCU NXP LPC1769 a 120 MHz |
| Drivers | Cinco TMC2209 BTT, uno por zócalo, UART de un hilo, dirección 0 |
| Fuente de motores | 12 V en el bornero DCIN. La placa admite 12–24 V |
| Lógica | Puente 5V SEL entre +5V y VDD. El USB solo lleva datos |
| Enlace | USB-B, puerto COM6, 115200 baudios, salto de línea |
| Motores | X, Y, Z, A y B |

ZBM, el segundo bornero de Z, va en paralelo con el driver Z. No es un sexto eje. El header de seis pines que hay junto a cada eje (STEP, DIR, EN, 3,3 V, GND, VBB) es para un driver externo de lazo cerrado.

No se inserta ni se retira un módulo TMC2209 con la fuente puesta. La orientación del módulo sigue el serigrafiado: EN y VMOT hacia los bornes del motor, DIR y GND hacia el MCU. Un módulo al revés quema el driver.

El orden del plug del motor, del lado del zócalo, es `1B 1A 2A 2B`.

### Puente 5V SEL

El jumper J15 tiene tres pines, de izquierda a derecha: USB, +5V, VDD.

- USB unido a +5V: la lógica sale del PC. Sirve para hablar con el MCU. VMOT sigue apagado y los drivers no contestan por UART.
- +5V unido a VDD: la lógica sale de la fuente de 12 V. Es la posición para mover motores. El USB queda solo en datos.
- USB puesto, puente en +5V–VDD y fuente apagada: el MCU no arranca.

FAN1, FAN2 y FAN3 quedan a la tensión de la fuente en cuanto hay 12 V. El firmware no los apaga.

### Jumpers de cada TMC2209

Un solo puente por zócalo, en el par UART / MS3 (el recuadro que queda junto a los bornes del motor). MS1, MS2 y los cuatro puentes SPI van sin jumper. MS1 o MS2 cambian la dirección UART y el módulo deja de contestar en la dirección 0.

En los módulos BTT el pin PDN ya está unido al header. DIAG del módulo entra en el zócalo y es el mismo pin que el final de carrera de ese eje. Un final mecánico exigiría sacar DIAG. Esta suite no usa finales mecánicos ni hace home.

ENABLE es activo en bajo. Un nivel alto en ENN apaga el puente del driver.

Abrir COM6 reinicia el LPC1769, porque Windows afirma DTR. La suite espera tres segundos antes de la primera orden. VMOT tiene que estar presente para que el UART del TMC2209 conteste.

## Árbol

```text
README.md                  este documento
pyproject.toml             paquete Python tonf-controller 0.1.0
config/banco.toml          señales de los cinco canales
scripts/suite.py           prueba unificada; hoy mueve X Y Z (A y B inactivos)
scripts/prueba_motor_*.py  prueba de un canal. Son los programas base
BKP/                       copia vigente de esos cinco programas
src/tonf/                  enlace, medidas y la suite
tests/                     pruebas del programa, sin abrir la placa
Docs/                      notas con fecha y hora
reports/                   informes medidos en la placa
config/calibracion/        json de X, Y y Z
firmware/Marlin            fuente de Marlin 2.1.2 y el firmware.bin grabado
```

No entran al repositorio `.venv/`, la caché de pytest ni `firmware/Marlin/.pio/`. Esa carpeta la vuelve a crear PlatformIO al compilar.

## Motores y corrientes

`corriente_ma` es la corriente RMS que Marlin escribe con `M906`. El techo del banco es 800 mA. La suite no arranca si algún canal lo pasa.

| Canal | Rol en la máquina | Cómo se mueve | Corriente | Pasos/mm |
|---|---|---|---|---|
| X | Antorcha izquierda ↔ derecha | `G1 X`, `M906 X`, `M914 X` | 800 mA | 80 |
| Y | Antorcha eleva ↔ baja | `G1 Y`, `M906 Y`, `M914 Y` | 800 mA | 80 |
| Z | Cámara acerca ↔ aleja | `G1 Z`, `M906 Z`, `M914 Z` | 600 mA | 400 |

Los nombres X, Y y Z son los del firmware. En M122 los zócalos 4 y 5 aparecen como I y J; el G-code los mueve con A y B. No es un cartesian de impresora: cada letra es el canal asignado arriba. XYZ son aptos para StallGuard; no hay finales mecánicos. A y B quedan inactivos hasta asignarles rol.

### Resistencia de sensado

El módulo BTT mide 0,11 Ω. El firmware compilado no usa ese valor en todos los canales, y la suite no puede cambiarlo por el puerto. Mientras no coincidan, el número de `M906` no es la corriente real de la bobina. La suite lo avisa en cada corrida.

| Canal | Rsense compilada | Rsense del módulo | Con la consigna de la suite, M906 reportó |
|---|---|---|---|
| X | 0,11 Ω | 0,11 Ω | coincide |
| Y | 0,11 Ω | 0,11 Ω | coincide |
| Z | 0,11 Ω | 0,11 Ω | coincide |
| A | 0,11 Ω | 0,11 Ω | coincide |
| B | 0,11 Ω | 0,11 Ω | coincide |

Corregir la Rsense es editar los `*_RSENSE` en `Configuration_adv.h` del fuente local y grabar otro `firmware.bin`.

La corriente de reposo es la mitad de la de marcha (`HOLD_MULTIPLIER` 0,5).

### Pines

| Canal | STEP | DIR | ENABLE | UART | DIAG |
|---|---|---|---|---|---|
| X | P2.02 | P2.06 | P2.01 | P1.10 | P1.29, X-STOP |
| Y | P0.19 | P0.20 | P2.08 | P1.09 | P1.28, Y-STOP |
| Z | P0.22 | P2.11 | P0.21 | P1.08 | P1.27, Z-STOP |
| A | P2.13 | P0.11 | P2.12 | P1.04 | P1.26, E0DET |
| B | P1.15 | P1.14 | P1.16 | P1.01 | P1.25, E1DET |

Esos nombres también están en cada canal de `config/banco.toml`. Cambiarlos ahí no recoloca un pin: el mapa está compilado en Marlin.

## Firmware que corre la placa

Marlin 2.1.2, `MACHINE_TYPE` «TONF SKR», sin extrusores (`EXTRUDER_COUNT` 0, `AXIS_COUNT` 5), USB a 115200. Identidad con `M115`. Compilación leída en la placa: `Nov 24 2026 11:50:04`.

| Parámetro | Valor |
|---|---|
| Drivers | TMC2209 en X, Y, Z, I/J (G-code A/B) |
| Micropasos | 16, con interpolación a 256 |
| Chopper | stealthChop en los cinco |
| Pasos/mm | X 80, Y 80, Z 400, A 80, B 80 |
| Avance que guarda la suite | X/Y/A/B 100 mm/s, Z 20 mm/s |
| Caja de software (M211) | X 4…600, Y 2…306, Z 0…400, A/B 0…400 mm |
| StallGuard | Umbral 100. `M914 X/Y/Z/A/B` (en el driver, I/J) |
| Extrusión / filamento | No compilados. La suite no manda `M302` ni `M412` |
| Retención | `HOLD_MULTIPLIER` 0,5 |

`M569` elige stealthChop (`S1`) o spreadCycle (`S0`). La dirección de una prueba se cambia con `sentido` en el TOML.

No mandar `M104`, `M109`, `M140` ni `M190`. Los termistores son ficticios.

### Grabar otro firmware.bin

El fuente está en `firmware/Marlin`, entorno PlatformIO `LPC1769`. El binario grabado el 5 de octubre de 2026, de 206024 bytes, está en `firmware/Marlin/firmware.bin`. Para compilar otro, desde esa carpeta:

```powershell
pio run -e LPC1769
```

El binario nuevo sale en `firmware/Marlin/.pio/build/LPC1769/firmware.bin`.

La grabación que funcionó en esta placa:

1. Puente 5V SEL en +5V–VDD y fuente de 12 V puesta.
2. USB conectado. La tarjeta aparece como volumen FAT32 de Marlin (en esta máquina, `E:`).
3. Copiar `firmware.bin` a la raíz de ese volumen.
4. Desmontar el volumen.
5. Enviar `M997` por COM6. El cargador renombra el archivo a `FIRMWARE.CUR` y arranca el binario nuevo.
6. Abrir el puerto otra vez y leer `M115`. La fecha de compilación tiene que coincidir con el binario recién copiado.

No hay botón BOOT. El pin que en otras SKR entra a DFU está usado como ENABLE de A (zócalo E0), y el DFU por USB está fuera de este bootloader. Copiar el archivo a una letra de unidad que no sea el volumen de la SKR no graba la placa.

## Entorno

Hace falta Python 3.11 o superior. Desde la carpeta del proyecto:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

`scripts/suite.py` también arranca sin esa instalación: agrega `src/` al camino de módulos. Los cinco `scripts/prueba_motor_*.py` usan pyserial y no leen `config/banco.toml`.

Las pruebas del programa, sin abrir la placa, son 24:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

## Cómo correr las pruebas

Con la fuente en 12 V, el puente en +5V–VDD, el USB conectado y los motores en vacío:

```powershell
.\.venv\Scripts\python.exe .\scripts\suite.py --listar
.\.venv\Scripts\python.exe .\scripts\suite.py --comandos
.\.venv\Scripts\python.exe .\scripts\suite.py --canal X
.\.venv\Scripts\python.exe .\scripts\suite.py
```

| Comando | Qué hace |
|---|---|
| `--listar` | Muestra cada canal: corriente, sentido, StallGuard, pasos, pines y vueltas de cada tramo. No abre el puerto |
| `--comandos` | Muestra el G-code que se enviaría. No abre el puerto |
| `--canal X` | Escribe las corrientes de todos y mueve solo ese. Vale `X`, `Y`, `Z`, `A` o `B` |
| sin argumentos | Mueve los canales activos en el orden del archivo |

`--listar` se mira después de cada edición. Si una corriente pasa el techo o si un canal activo se saldría de la caja, la suite se detiene antes de abrir el puerto y dice por qué.

Un canal con `activo = false` no se mueve. Su corriente igual se escribe, para que la placa quede como dice el archivo.

La terminal es la evidencia de la corrida. Al abrir la suite aparecen el puerto, los avisos de Rsense o de avance recortado, y la línea de que el puerto reinicia la placa. Después, cada grupo y cada orden se imprimen antes de mandarlos, y la respuesta entra en la misma ventana en cuanto la placa la envía. Durante un `M400` largo se ven líneas `echo:busy: processing`: el eje se está moviendo.

Los programas base siguen siendo ejecutables uno por uno. La suite no los reemplaza:

```powershell
.\.venv\Scripts\python.exe .\scripts\prueba_motor_x.py
.\.venv\Scripts\python.exe .\scripts\prueba_motor_y.py
.\.venv\Scripts\python.exe .\scripts\prueba_motor_z.py
.\.venv\Scripts\python.exe .\scripts\prueba_motor_e0.py
.\.venv\Scripts\python.exe .\scripts\prueba_motor_e1.py
```

Cada uno anuncia el canal, abre COM3 y va imprimiendo la orden y la respuesta. E0 selecciona `T0` y mueve con E. E1 selecciona `T1`, mueve con E y al final vuelve a `T0`. Esos archivos tienen el puerto, la corriente y la secuencia escritos dentro. `BKP/` es la copia de esos cinco archivos tal como quedaron cuando los tests del programa pasaron. `BKP/` no se ejecuta. Si se edita un número de la pasada conjunta, se edita el TOML.

Otros comandos del paquete, sin mover motores:

```powershell
.\.venv\Scripts\python.exe -m tonf puertos
.\.venv\Scripts\python.exe -m tonf firmware
.\.venv\Scripts\python.exe -m tonf indicadores
```

`tonf enviar` espera un banner Grbl y no manda un archivo a este Marlin. Los motores se mueven con la suite o con el programa base del canal.

## Calibración StallGuard XYZ (orquestador)

Protocolo automático identificado: **`tonf.calibracion.stallguard.xyz`** (`TONF_CAL_SG_XYZ`). No es la suite, no es el menú y no es `tonf enviar`.

```powershell
.\.venv\Scripts\python.exe -m tonf calibrar --listar
.\.venv\Scripts\python.exe -m tonf calibrar --borrar-json --json
```

| Documento | Para qué |
|---|---|
| `Docs/2026-12-02_1149_protocolo-calibracion-stallguard-xyz.md` | Secuencia, umbrales, API, resolución de paso |
| `Docs/2026-12-02_1657_control-usb-pc-orquestador.md` | PC que orquesta **otros** motores: USB exclusivo y anti-mezcla |

API: `from tonf.calibracion import PROTOCOL_ID, run_from_config`. El orquestador debe validar `protocol_id` antes de usar el resultado.

## Qué hace la suite, en orden

1. Lee `config/banco.toml` y rechaza el archivo si el techo, la caja, el home o el calentamiento no se pueden cumplir.
2. Escribe en la terminal el puerto y los avisos. Abre COM6. Eso reinicia la placa.
3. Ajuste bajo el grupo `ajuste`: `M203`, `M906`/`M569`/`M914` de cada canal, `M92` y, si está pedido, `M500`. No manda `M302` ni `M412`.
4. Recorre los canales activos (hoy X Y Z). Cada grupo hace `G90`, `G92` al origen, `G91`, los tramos y `M400`.
5. Después de cada canal lee `M114`, `M122`, `M914` y `M119`.
6. Cierra en absoluto y suelta los motores con `M18`.

Si la placa contesta `Error` o `Unknown command`, la suite imprime `DETENIDO`, manda `M18` y no sigue.

No hay `G28` en la suite. La calibración de topes es por StallGuard en el menú. `seguridad.home` y `seguridad.calentar` tienen que quedarse en `false`.

## El archivo config/banco.toml

Hay dos clases de campos. «En vivo» significa que la próxima corrida de la suite lo manda por el puerto. El resto queda escrito para quien hereda el banco, y cambiarlo en el TOML no reprograma la placa.

| Campo | En vivo | Efecto |
|---|---|---|
| `enlace.puerto`, `baud`, `espera_apertura_s` | sí | Puerto, velocidad y pausa después del reset por DTR. Hoy COM6, 115200, 3 s |
| `alimentacion.techo_ma` | no | Si alguna `corriente_ma` lo supera, la suite no arranca. Hoy 800 |
| `alimentacion.vmot_v`, `logica` | no | Registro. Hoy 12 V y puente +5V–VDD |
| `seguridad.home`, `seguridad.calentar` | no | Tienen que seguir en `false` |
| `maquina.origen_mm` | sí | `G92` antes de cada canal. Hoy 150 mm |
| `maquina.extrusion_*` / `sensor_filamento` | no | Sin extrusores; la suite no manda `M302` ni `M412` |
| `maquina.guardar_eeprom` | sí | `true` hace `M500` después del ajuste |
| `maquina.herramienta_al_final` | sí | `-1` no manda `T` |
| `maquina.soltar_al_final` | sí | `true` manda `M18` |
| `avances_maximos_mm_s` | sí | `M203` de X, Y, Z y E. La unidad es mm/s. Hoy 100, 100, 20 y 25 |
| `limites_mm` | no | La suite no arranca si X, Y o Z fueran a salir de ese intervalo |
| `secuencia.*.movimientos` | sí | Los tramos `G1` y las esperas |
| `canales.*.corriente_ma` | sí | `M906`, en mA RMS |
| `canales.*.sentido` | sí | `1` o `-1`. Multiplica el signo de cada tramo |
| `canales.*.sigilo` | sí | `true` es stealthChop (`M569 S1`). `false` es spreadCycle (`M569 S0`) |
| `canales.*.pasos_por_mm` | sí | `M92` |
| `canales.*.sensibilidad_stall` | sí | `M914`, de 0 a 255. Hoy 100 |
| `canales.*.letra` | sí | X, Y, Z, A o B |
| `canales.*.activo`, `orden`, `secuencia` | sí | Qué canales entran y en qué orden |
| `canales.*.origen_mm` | sí | Si está, reemplaza el origen general solo en ese canal |
| `canales.*.dir_invertido_compilado` | no | Copia de `INVERT_*_DIR`. No mueve el pin |
| `canales.*.micropasos`, `interpolar` | no | Compilados en 16 con interpolación. La suite no manda `M350` |
| `canales.*.rsense_*` | no | Registro. Ver la tabla de sensado |
| `canales.*.step`, `dir`, `enable`, `uart`, `diag` | no | Pines. No se cambian desde aquí |
| `maquina.retencion`, `chopper`, `plug`, `enable_activo_bajo` | no | Retención 0,5, chopper de 12 V, orden del plug y ENABLE activo en bajo |
| `calibracion.paso_mm`, `avance_mm_min`, `margen_mm` | menú | Paso, avance y margen de la autocalibración. La suite en vacío no los manda |
| `calibracion.sonda_mm`, `sin_topes_mm` | menú | Tope de la orden `P` y tope de cada `M` si el tramo no se midió en el metal |

`avance_mm_min` de cada tramo es la letra F de Marlin, en mm/min. `avances_maximos_mm_s` es `M203`, en mm/s. 1800 mm/min son 30 mm/s.

### La secuencia en vacío

`[secuencia.vacio]` es el protocolo de cada motor, ida y vuelta, sin home. `distancia_mm` es el tramo antes de aplicar `sentido`.

| Tramo | Avance F | En mm/s | Espera del comando | Espera del `M400` |
|---|---|---|---|---|
| +10 mm | 300 mm/min | 5 | 5 s | 20 s |
| −10 mm | 300 mm/min | 5 | 5 s | 20 s |
| +40 mm | 600 mm/min | 10 | 5 s | 25 s |
| −40 mm | 600 mm/min | 10 | 5 s | 25 s |
| +40 mm | 1800 mm/min | 30 | 5 s | 20 s |
| −40 mm | 1800 mm/min | 30 | 5 s | 20 s |

`espera_comando_s` es el tiempo máximo para que la placa acepte la línea. `espera_fin_s` es el tiempo máximo de `M400`.

El tramo rápido pide 30 mm/s. El tope guardado de Z es 20 mm/s y el de E es 25 mm/s, así que Marlin recorta ese avance en Z, E0 y E1. `--listar` lo avisa y la suite igual corre. X e Y tienen tope de 100 mm/s y ese tramo no se recorta.

Un tramo de distancia 0 se rechaza. En X, Y y Z la posición, partiendo de `origen_mm`, tiene que quedarse dentro de `limites_mm` después de cada tramo con su signo. En E0 y E1 un tramo no puede pasar 435 mm.

Para darle a un canal otro recorrido se agrega una secuencia y se apunta desde el canal:

```toml
[canales.Z]
secuencia = "corta"

[[secuencia.corta.movimientos]]
distancia_mm = 2
avance_mm_min = 300
espera_comando_s = 5
espera_fin_s = 15

[[secuencia.corta.movimientos]]
distancia_mm = -2
avance_mm_min = 300
espera_comando_s = 5
espera_fin_s = 15
```

### Ediciones habituales

Bajar la corriente de Z a 600 mA:

```toml
[canales.Z]
corriente_ma = 600
```

Invertir el sentido de la prueba de Y, sin tocar cables ni el pin DIR:

```toml
[canales.Y]
sentido = -1
```

Sacar E1 de la pasada completa:

```toml
[canales.E1]
activo = false
```

Subir el umbral StallGuard de E0:

```toml
[canales.E0]
sensibilidad_stall = 140
```

Eso manda `M914 T0 E140`. El canal sigue llamándose E0.

Cambiar el orden, por ejemplo para que Z salga antes que Y: se editan los números `orden`. No pueden repetirse.

Pasar stealthChop a spreadCycle en un canal:

```toml
[canales.X]
sigilo = false
```

Eso manda `M569 X S0`. En E1 el mismo campo manda `M569 T1 E S0`. Volver a stealthChop es `sigilo = true`.

### Vueltas del eje

`--listar` las calcula así:

```text
vueltas = |distancia_mm| × pasos_por_mm / (360 / grados_por_paso × micropasos)
```

Con 1,8 ° y 16 micropasos hay 3200 pulsos por vuelta. Con los pasos de hoy:

| Canal | 10 mm | 40 mm |
|---|---|---|
| X y Y, 80 pasos/mm | 0,25 vueltas | 1,00 vuelta |
| Z, 400 pasos/mm | 1,25 vueltas | 5,00 vueltas |
| E0 y E1, 95 pasos/mm | 0,30 vueltas | 1,19 vueltas |

`grados_por_paso` solo entra en esa cuenta. Los pulsos los mandan `pasos_por_mm` y la distancia. Si un motor no es de 1,8 °, el número de vueltas de `--listar` no va a coincidir con el eje hasta corregir ese campo, y los pulsos seguirán siendo los de `pasos_por_mm`.

`M114` al final de un canal que fue y volvió tiene que mostrar otra vez el origen, 150 mm. En E0 y E1 esa posición es la E lógica. El contador de pasos de X, Y y Z no cambia cuando el neto del movimiento es cero. Es lo esperado: `G92` cambia la posición lógica, no el contador. Que `M400` haya estado ocupado indica que el tramo se ejecutó.

## Cómo leer una corrida

El arranque y un tramo de X se ven así. La respuesta aparece debajo de la orden, en el momento en que llega:

```text
Suite en COM3 a 115200 baudios.
Aviso: X: el firmware tiene Rsense 0 Ω y el módulo es 0.11 Ω. ...
Abriendo COM3. El puerto reinicia la placa.

----- X -----
===== G1 X10 F300 =====
ok P15 B3
===== M400 =====
echo:busy: processing
ok P14 B3
```

En E0 el grupo se llama E0 y el movimiento usa T0 y la letra E:

```text
----- E0 -----
===== T0 =====
ok
===== M83 =====
ok
===== G92 E150 =====
ok
===== G1 E10 F300 =====
ok
===== M400 =====
echo:busy: processing
ok
```

E1 es el mismo esquema con el grupo `E1`, `T1` y `G1 E`.

`ok` es una línea aceptada, también cuando viene como `ok P14 B3` o `ok P15 B3`. `P14` aparece mientras el planificador aún tiene movimiento. `P15` aparece con la cola vacía.

`M122` confirma el driver. Para dar el canal por comunicado tienen que verse:

- `Testing … connection... OK` en X, Y, Z, E y E1
- la corriente pedida en `Set current`
- `stealthChop true`
- `msteps 16`
- `Stallguard thrs` en 100 en las cinco columnas
- sin `s2ga`, `s2gb` ni `ot`

`M914` sin argumentos tiene que listar:

```text
X homing sensitivity: 100
Y homing sensitivity: 100
Z homing sensitivity: 100
E homing sensitivity: 100
E1 homing sensitivity: 100
```

`ola` es carga abierta en la bobina A. `olb` es carga abierta en la bobina B. `sg_result` es la lectura de StallGuard, no un encoder. `M114` es la posición que Marlin cree haber mandado, no una medida del eje. El TMC2209 de este banco no tiene encoder.

En la pasada conjunta del 5 de octubre de 2026 los cinco canales aceptaron los seis tramos y volvieron a 150 mm. Los cinco drivers contestaron y el umbral StallGuard quedó en 100. Quedó una marca de carga abierta en la bobina B de Y y en la bobina A de E1. X, Z y E0 no marcaron carga abierta, cortocircuito ni sobretemperatura. Si Y o E1 no giran parejos en los dos sentidos, se revisa el plug de ese zócalo y la continuidad de las dos bobinas antes de subir la corriente. A las 18:25 de ese día la corrida ya mostraba la evidencia en la terminal y los cinco motores se movían, con E0 y E1 por su nombre.

`M119` en reposo, con DIAG colocado y sin home, lee `x_min`, `y_min` y `z_min` en open. `filament` puede leer TRIGGERED; con `M412 S0` eso no frena E0 ni E1.

Al cierre la suite deja `G90`, `T0` y `M18`: coordenadas absolutas, E0 seleccionado y motores sueltos.

## Qué no hace este programa

- No homea y no calibra un final de carrera. No manda `G28`.
- No enciende hotend, cama ni ventiladores por software.
- No sube una corriente por encima de `techo_ma`.
- No graba firmware ni cambia pines, micropasos, Rsense ni la inversión de DIR compilada.
- No renombra E0 ni E1. Esos zócalos se siguen llamando así.
- No mueve un sexto eje. ZBM no cuenta.
- `tonf enviar` no transmite G-code a este Marlin.

La precisión de un paso, con 80 pasos/mm y 16 micropasos, es 12,5 µm en la cuenta del comando. Eso no es la precisión del eje: no hay encoder, el home sensorless no se usa en estas pruebas, y `M114` no mide la posición real.
