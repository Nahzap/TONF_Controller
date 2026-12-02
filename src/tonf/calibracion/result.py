"""Resultado estructurado del protocolo TONF_CAL_SG_XYZ."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from tonf.calibracion.identity import (
    PROTOCOL_DOC,
    PROTOCOL_ID,
    PROTOCOL_NAME,
    PROTOCOL_ROLE,
    PROTOCOL_VERSION,
)
from tonf.manual.store import Record


@dataclass(frozen=True)
class AxisResult:
    eje: str
    partida: str
    longitud_mm: float
    punto_medio_mm: float
    pasos_por_mm: float
    resolucion_mm: float
    resolucion_um: float
    umbral_stall: int
    m114: float | None
    path: str

    @classmethod
    def from_record(cls, record: Record, partida: str, m114: float | None, path: str) -> AxisResult:
        pasos = float(record.pasos_por_mm)
        return cls(
            eje=record.eje,
            partida=partida,
            longitud_mm=float(record.longitud_mm),
            punto_medio_mm=float(record.punto_medio_mm),
            pasos_por_mm=pasos,
            resolucion_mm=1.0 / pasos,
            resolucion_um=1000.0 / pasos,
            umbral_stall=int(record.umbral_stall),
            m114=m114,
            path=path,
        )


@dataclass
class ProtocolResult:
    """Salida del protocolo. El orquestador debe leer protocol_id primero."""

    protocol_id: str = PROTOCOL_ID
    protocol_name: str = PROTOCOL_NAME
    protocol_version: str = PROTOCOL_VERSION
    protocol_role: str = PROTOCOL_ROLE
    protocol_doc: str = PROTOCOL_DOC
    ok: bool = False
    exit_code: int = 1
    axes: list[AxisResult] = field(default_factory=list)
    m114: dict[str, float] = field(default_factory=dict)
    message: str = ""

    def to_dict(self) -> dict:
        data = asdict(self)
        return data
