"""Protocolo automático de calibración StallGuard XYZ (TONF_CAL_SG_XYZ).

Identidad estable para el orquestador: PROTOCOL_ID.
No confundir con tonf suite, tonf menu ni tonf enviar.
"""

from tonf.calibracion.identity import (
    AXES,
    DEFAULT_REF_MM,
    ORCHESTRATOR_DOC,
    OTHER_CONTROL_SYSTEMS,
    PROTOCOL_DOC,
    PROTOCOL_ID,
    PROTOCOL_NAME,
    PROTOCOL_ROLE,
    PROTOCOL_VERSION,
)
from tonf.calibracion.plan import default_choices
from tonf.calibracion.protocol import describe_protocol, run_from_config, run_protocol
from tonf.calibracion.result import AxisResult, ProtocolResult

__all__ = [
    "AXES",
    "AxisResult",
    "DEFAULT_REF_MM",
    "ORCHESTRATOR_DOC",
    "OTHER_CONTROL_SYSTEMS",
    "PROTOCOL_DOC",
    "PROTOCOL_ID",
    "PROTOCOL_NAME",
    "PROTOCOL_ROLE",
    "PROTOCOL_VERSION",
    "ProtocolResult",
    "default_choices",
    "describe_protocol",
    "run_from_config",
    "run_protocol",
]
