"""Identidad fija del protocolo de calibración StallGuard XYZ.

Este módulo NO es la suite de vacío, NO es el menú serial interactivo y
NO es el envío de G-code/grbl. Un orquestador externo debe filtrar por
PROTOCOL_ID antes de mezclar órdenes con otros subsistemas.
"""

from __future__ import annotations

# Identificador estable para APIs y logs del controlador orquestador.
PROTOCOL_ID = "tonf.calibracion.stallguard.xyz"
PROTOCOL_NAME = "TONF_CAL_SG_XYZ"
PROTOCOL_VERSION = "1.0.0"
PROTOCOL_ROLE = "calibracion_ejes_lineales_stallguard"

# Documentación canónica de este protocolo (fecha/hora en el nombre).
PROTOCOL_DOC = "Docs/2026-12-02_1149_protocolo-calibracion-stallguard-xyz.md"
# Guía del PC orquestador (USB exclusivo; no mezclar con otros motores).
ORCHESTRATOR_DOC = "Docs/2026-12-02_1657_control-usb-pc-orquestador.md"

# Subsistemas del mismo paquete que NO son este protocolo.
OTHER_CONTROL_SYSTEMS = (
    "tonf.suite",  # secuencia en vacío de canales activos
    "tonf.menu",  # menú serial interactivo (tonf>)
    "tonf.enviar",  # stream G-code con protocolo grbl
    "tonf.indicadores",  # medidas de enlace/latencia
    "tonf.manual.calibrate.Calibrator",  # rutina antigua por pasos/M119 (obsoleta para XYZ)
)

AXES = ("X", "Y", "Z")

# Referencias de tramo declarado (mm). El tope real lo marca StallGuard;
# estos números solo orientan avisos y la consigna de corriente/tramo.
DEFAULT_REF_MM = {
    "X": 200.0,
    "Y": 370.0,
    "Z": 200.0,
}
