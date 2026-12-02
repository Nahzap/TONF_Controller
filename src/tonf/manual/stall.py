"""Lee el tope en M119 y la carga StallGuard en M122.

En el TMC2209 el pin DIAG solo se activa en stealthChop, y Marlin además
deja ese camino apagado fuera de un G28. Por eso un M119 durante un G1
puede seguir en open con el carro ya contra el metal. La señal de tope es
sg_result bajo (carga al límite físico). sg_result 0 es reposo vacío; un
sg bajo con tstep en max sigue siendo metal — M122 suele llegar tarde.
"""

from __future__ import annotations

import re

from tonf.parse import parse_m119

# Columnas de M122 en el Marlin TONF (Oct 2026): X Y Z E E1.
_ORDER = ("X", "Y", "Z", "E", "E1")


def axis_stalled(body: str, axis: str) -> bool | None:
    found = parse_m119(body.splitlines())
    names = {f"{axis.lower()}_min", f"{axis.lower()}_max"}
    values = [found[name] for name in found if name.lower() in names]
    if not values:
        return None
    return any(value.lower() == "triggered" for value in values)


def espera_entre_muestras(feed: float, paso_mm: float | None, travel_s: float) -> float:
    """Sin paso, la carga se lee seguido. Con paso, el eje corre ese tramo antes de cada lectura.

    El tramo es el que ya movió el husillo sin interrogar al driver en medio.
    """
    if paso_mm is None or feed <= 0:
        return 0.02
    return min(paso_mm / feed * 60.0, max(travel_s, 0.02))


def frena_si_sigue_en_marcha(caida: Caida, sg: int | None, moving: bool | None = None) -> bool:
    """StallGuard al límite físico. sg 0 / None es reposo vacío; sg bajo es el tope.

    M122 es lento: a menudo el sg del metal llega con tstep ya en max. Eso sigue
    siendo tope. `moving` se ignora a propósito.
    """
    del moving
    return caida.toma(sg)


def stalled_load(sg: int | None, umbral: int) -> bool:
    """True si la carga está entre 1 y el umbral. El 0 es el reposo, no el tope."""
    return sg is not None and 0 < sg <= umbral


class Caida:
    """Tope en vivo por StallGuard (sg_result bajo = carga al metal).

    1) Acumula el pico de marcha libre.
    2) Cuando sg cae del umbral o de fraccion*pico, cuenta muestras seguidas.
    Sin pico libre aún, solo acepta sg muy bajo (ya clavado al arrancar).
    """

    def __init__(self, umbral: int, fraccion: float, muestras: int, piso: int | None = None) -> None:
        self.umbral = umbral
        self.fraccion = fraccion
        self.muestras = max(1, muestras)
        self.piso = max(umbral + 1, umbral if piso is None else piso)
        self.pico = 0
        self.seguidas = 0

    def toma(self, sg: int | None) -> bool:
        if sg is None or sg <= 0:
            return False
        if sg > self.pico:
            self.pico = sg
            self.seguidas = 0
            return False
        if self.pico < self.piso:
            # Sin marcha libre (pico < piso) no hay tope: evita cortar al salir de un extremo.
            self.seguidas = 0
            return False
        if sg > self.umbral and sg > self.pico * self.fraccion:
            self.seguidas = 0
            return False
        self.seguidas += 1
        return self.seguidas >= self.muestras


def load_sample(body: str, axis: str) -> tuple[int | None, bool | None]:
    """sg_result del eje, y si tstep lo muestra en marcha.

    moving es False en reposo (tstep max), True si hay un tiempo de paso,
    None si el M122 no trajo la fila.
    """
    sg_text = _cell(body, "sg_result", axis)
    step_text = _cell(body, "tstep", axis)
    sg = int(sg_text) if sg_text is not None and sg_text.isdigit() else None
    if step_text is None:
        return sg, None
    token = step_text.strip().lower()
    if token == "max":
        return sg, False
    return sg, bool(re.fullmatch(r"\d+", token))


def axis_standstill(body: str, axis: str) -> bool:
    """True si M122 marca stst (*) en el eje: rotor parado contra el metal."""
    cell = _cell(body, "stst", axis)
    return cell is not None and "*" in cell


def _cell(body: str, label: str, axis: str) -> str | None:
    if axis not in _ORDER:
        return None
    index = _ORDER.index(axis)
    prefix = label.lower()
    for raw in body.splitlines():
        text = raw.strip()
        if not text.lower().startswith(prefix):
            continue
        parts = [part for part in re.split(r"\t+|\s{2,}", text) if part]
        if not parts or parts[0].lower() != prefix:
            continue
        values = parts[1:]
        # M122 X (un eje): una sola columna. M122 completo: X Y Z I J.
        if len(values) == 1:
            return values[0]
        if index < len(values):
            return values[index]
    return None
