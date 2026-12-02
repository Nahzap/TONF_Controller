"""Ejecuta el protocolo TONF_CAL_SG_XYZ de forma automática (sin menú)."""

from __future__ import annotations

from dataclasses import replace
from typing import Callable

from tonf.banco import Bench, open_port, transact
from tonf.calibracion.identity import (
    AXES,
    ORCHESTRATOR_DOC,
    OTHER_CONTROL_SYSTEMS,
    PROTOCOL_DOC,
    PROTOCOL_ID,
    PROTOCOL_NAME,
    PROTOCOL_ROLE,
    PROTOCOL_VERSION,
)
from tonf.calibracion.plan import default_choices
from tonf.calibracion.result import AxisResult, ProtocolResult
from tonf.manual.boot import Choice, run_choices
from tonf.manual.drivers import parse_m114
from tonf.manual.runner import execute_plan
from tonf.manual.session import MenuSession
from tonf.manual.store import load_record, record_path


def describe_protocol() -> str:
    others = ", ".join(OTHER_CONTROL_SYSTEMS)
    return (
        f"{PROTOCOL_NAME} id={PROTOCOL_ID} v={PROTOCOL_VERSION} role={PROTOCOL_ROLE}\n"
        f"doc={PROTOCOL_DOC}\n"
        f"orquestador_usb={ORCHESTRATOR_DOC}\n"
        f"NO mezclar con: {others}"
    )


def run_protocol(
    bench: Bench,
    *,
    axes: tuple[str, ...] = AXES,
    force: bool = True,
    refs_mm: dict[str, float] | None = None,
    clear_json: bool = False,
    hold_y: bool = True,
    log: Callable[[str], None] | None = None,
    choices: list[Choice] | None = None,
) -> ProtocolResult:
    """Calibración StallGuard XYZ automática para el orquestador.

    Identidad: siempre rellena protocol_id = tonf.calibracion.stallguard.xyz.
    No abre el menú interactivo ni corre la suite de vacío.
    """
    write = log or (lambda text: print(text, flush=True))
    write(describe_protocol())
    write(f"PUERTO {bench.puerto} @ {bench.baud}")

    plan = choices if choices is not None else default_choices(
        bench, axes=axes, force=force, refs_mm=refs_mm
    )
    if clear_json:
        for choice in plan:
            path = record_path(bench.path, choice.axis)
            if path.is_file():
                path.unlink()
                write(f"BORRADO {path}")

    result = ProtocolResult(message="arranque")
    port = None
    last_m114: dict[str, float] = {}
    try:
        port = open_port(bench.puerto, bench.baud, bench.espera_apertura_s)

        def send(command: str, timeout: float) -> str:
            write(f"===== {command} =====")
            body = transact(port, command, timeout, 0.05)
            if command.startswith("M114"):
                write(body)
                last_m114.update(parse_m114(body))
            return body

        def vigilar(command: str, timeout: float, vigia) -> str:
            return transact(port, command, timeout, 0.0, vigia)

        send.vigilar = vigilar
        send.puerto = port

        # Y no se suelta: hold permanente de inactividad desactivado.
        send("M17", bench.consulta_s)
        if hold_y:
            y = next((c for c in bench.channels if c.id == "Y"), None)
            if y is not None:
                from tonf.banco import corriente_m906

                send(f"M906 Y{corriente_m906(y)}", bench.consulta_s)
        send("M84 S0", bench.consulta_s)
        send("M17", bench.consulta_s)

        session = MenuSession(bench)
        for line in execute_plan(session, session.startup_plan(), send):
            write(line)
        if not session.identity_ok:
            result.message = "firmware/UART no OK en arranque"
            result.exit_code = 1
            return result

        for line in session.banner_lines():
            write(line)

        code = run_choices(session, send, write, plan, close=True)
        try:
            last_m114.update(parse_m114(send("M114", bench.consulta_s)))
        except Exception:
            pass

        partida_by = {c.id: c.partida for c in bench.channels}
        axes_out: list[AxisResult] = []
        for choice in plan:
            rec = load_record(record_path(bench.path, choice.axis))
            if rec is None:
                result.message = f"falta json de {choice.axis}"
                result.exit_code = code if code else 1
                result.ok = False
                result.m114 = dict(last_m114)
                return result
            axes_out.append(
                AxisResult.from_record(
                    rec,
                    partida_by.get(choice.axis, "?"),
                    last_m114.get(choice.axis),
                    str(record_path(bench.path, choice.axis)),
                )
            )

        result.axes = axes_out
        result.m114 = dict(last_m114)
        result.exit_code = int(code)
        result.ok = code == 0
        result.message = "ok" if result.ok else f"exit {code}"
        return result
    except OSError as exc:
        result.message = f"puerto: {exc}"
        result.exit_code = 1
        return result
    finally:
        if port is not None:
            port.close()


def run_from_config(
    config=None,
    *,
    puerto: str | None = None,
    baud: int | None = None,
    **kwargs,
) -> ProtocolResult:
    """Carga banco.toml (u otro) y corre el protocolo."""
    from tonf.banco import load_path

    bench = load_path(config)
    if puerto:
        bench = replace(bench, puerto=puerto)
    if baud:
        bench = replace(bench, baud=baud)
    return run_protocol(bench, **kwargs)
