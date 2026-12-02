"""Arma las Choice del protocolo automático desde banco.toml."""

from __future__ import annotations

from tonf.banco import Bench
from tonf.calibracion.identity import AXES, DEFAULT_REF_MM
from tonf.manual.boot import Choice


def default_choices(
    bench: Bench,
    *,
    axes: tuple[str, ...] = AXES,
    force: bool = True,
    refs_mm: dict[str, float] | None = None,
) -> list[Choice]:
    """Una Choice por eje activo del protocolo: fuerza StallGuard → medio.

    Corriente = canales.*.corriente_ma. Tramo declarado = 0…ref_mm.
    La partida (minimo|libre) la decide banco.toml, no este plan.
    """
    refs = dict(DEFAULT_REF_MM)
    if refs_mm:
        refs.update(refs_mm)
    by_id = {channel.id: channel for channel in bench.channels}
    choices: list[Choice] = []
    for eje in axes:
        if eje not in AXES:
            raise ValueError(f"eje fuera del protocolo {AXES}: {eje}")
        channel = by_id.get(eje)
        if channel is None:
            raise ValueError(f"canal {eje} ausente en banco.toml")
        if not channel.activo:
            continue
        ref = float(refs[eje])
        if ref <= 0:
            raise ValueError(f"ref_mm de {eje} tiene que ser > 0")
        choices.append(
            Choice(
                axis=eje,
                force=force,
                corriente_ma=int(channel.corriente_ma),
                inicio_mm=0.0,
                fin_mm=ref,
            )
        )
    if not choices:
        raise ValueError("ningún eje del protocolo está activo en banco.toml")
    return choices
