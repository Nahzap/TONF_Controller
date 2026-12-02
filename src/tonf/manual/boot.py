"""Pregunta el eje al abrir el monitor y carga o corre la calibración."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from tonf.banco import corriente_m906
from tonf.manual.calibrate import Calibrator, Sample
from tonf.manual.drivers import parse_m114
from tonf.manual.frame import to_logical, to_marlin
from tonf.manual.model import Call, Plan, num
from tonf.manual.pace import move_timeout, sequence_wait, tramos_mm
from tonf.manual.runner import execute_detail, execute_plan
from tonf.manual.stall import (
    Caida,
    axis_stalled,
    espera_entre_muestras,
    frena_si_sigue_en_marcha,
    load_sample,
    stalled_load,
)
from tonf.manual.steps import legal_steps
from tonf.manual.store import Record, load_record, record_path, save_record
from tonf.manual.travel import current_calls, locked_calls

_RAIL = frozenset({"X", "Y", "Z"})


@dataclass(frozen=True)
class Choice:
    axis: str
    force: bool
    corriente_ma: int | None = None
    inicio_mm: float | None = None
    fin_mm: float | None = None

    @property
    def declared(self) -> bool:
        return self.corriente_ma is not None and self.inicio_mm is not None and self.fin_mm is not None


def ask_axis(read, write) -> Choice | None:
    while True:
        try:
            raw = read("Eje, corriente mA, inicio mm y fin mm (X 800 0 300). CERRAR sale. X! repite: ")
        except EOFError:
            return None
        if raw is None:
            return None
        text = raw.strip().upper().replace(",", ".")
        if not text:
            continue
        if text in {"CERRAR", "Q", "SALIR"}:
            return None
        parsed = _parse_choice(text)
        if isinstance(parsed, str):
            write(parsed)
            continue
        return parsed


def _parse_choice(text: str) -> Choice | str:
    parts = text.split()
    token = parts[0]
    force = token.endswith("!")
    name = token[:-1] if force else token
    if name not in _RAIL:
        return "RECHAZADO use X, Y o Z."
    if len(parts) == 1:
        return Choice(name, force)
    if len(parts) != 4:
        return "RECHAZADO indique eje, corriente mA, inicio mm y fin mm. Ejemplo: X 800 0 300"
    current = _int_token(parts[1])
    inicio = _float_token(parts[2])
    fin = _float_token(parts[3])
    if current is None or inicio is None or fin is None:
        return "RECHAZADO corriente, inicio y fin tienen que ser números. Ejemplo: X 800 0 300"
    if current < 1:
        return "RECHAZADO la corriente tiene que ser mayor que 0."
    if fin <= inicio:
        return "RECHAZADO el fin tiene que ser mayor que el inicio."
    return Choice(name, force, current, inicio, fin)


def _int_token(token: str) -> int | None:
    try:
        value = float(token)
    except ValueError:
        return None
    if abs(value - round(value)) > 1e-9:
        return None
    return int(round(value))


def _float_token(token: str) -> float | None:
    try:
        return float(token)
    except ValueError:
        return None


def _refuse_choice(session, choice: Choice, write) -> bool | None:
    """None acepta la línea. False vuelve a preguntar. True cierra con error."""
    state = session.axes[choice.axis]
    if state.compiled_min is None or state.compiled_max is None:
        write(f"RECHAZADO {choice.axis} no tiene riel.")
        return True
    if state.uart_ok is not True:
        detail = "sin ID" if state.uart_ok is None else state.uart_detail
        write(f"RECHAZADO {choice.axis} no contestó por UART ({detail}).")
        return True
    if state.short or state.ot:
        write(f"RECHAZADO {choice.axis} tiene cortocircuito o sobretemperatura.")
        return True
    if (state.ola or state.olb) and not state.forced:
        write(f"RECHAZADO {choice.axis} marca carga abierta. Revise el plug antes de calibrar.")
        return True
    if not choice.declared:
        if choice.force:
            write("RECHAZADO X! pide corriente mA, inicio mm y fin mm. Ejemplo: X! 800 0 300")
            return False
        return None
    if choice.corriente_ma > session.bench.techo_ma:
        write(
            f"RECHAZADO la corriente {choice.corriente_ma} mA pasa el techo "
            f"{session.bench.techo_ma} mA."
        )
        return False
    length = choice.fin_mm - choice.inicio_mm
    if length <= session.bench.margen_mm * 2:
        write("RECHAZADO el tramo no deja sitio para el margen a los dos lados del punto medio.")
        return False
    return None


def hold_plan(session, record: Record) -> Plan:
    """Fija el marco en el punto medio. No sustituye una búsqueda de topes: solo sostiene."""
    state = session.axes[record.eje]
    pause = session.bench.consulta_s
    calls = current_calls(session, state)
    calls.extend(
        (
            Call("M211 S0", pause),
            Call("G90", pause),
            Call(
                f"G92 {state.letra}{num(to_marlin(record.punto_medio_mm, record.sentido))}",
                pause,
                "ref",
                record.eje,
                record.punto_medio_mm,
            ),
            *locked_calls(state.letra, state.herramienta, pause),
        )
    )
    return Plan(
        [
            f"OK {record.eje} leído de calibración ({record.fecha}).",
            f"OK riel {num(record.minimo_mecanico_mm)}…{num(record.maximo_mecanico_mm)} mm, "
            f"punto medio {num(record.punto_medio_mm)} mm, "
            f"sentido {record.sentido:+d}.",
            "El marco queda en el punto medio. Si el carro no está ahí en físico, repita con X! / Y! / Z!.",
            "Una carga no lo suelta: el DIAG de reposo queda en 0 y la placa no lo apaga por inactividad.",
        ],
        calls,
    )


def install(session, record: Record) -> None:
    state = session.axes[record.eje]
    state.permitted = True
    state.signo = record.sentido
    state.position_mm = record.punto_medio_mm
    state.referenced = True
    state.uncertain = False
    state.mechanical_min = record.minimo_mecanico_mm
    state.mechanical_max = record.maximo_mecanico_mm
    state.soft_min = record.minimo_trabajo_mm
    state.soft_max = record.maximo_trabajo_mm
    state.confirmed_without_probe = False
    state.proposed = None
    state.current_set = True
    session.selected = record.eje
    session.margin_mm = record.margen_mm


def _partida_banner(session) -> str:
    partes = []
    for eje in ("X", "Y", "Z"):
        channel = next((c for c in session.bench.channels if c.id == eje), None)
        if channel is None:
            continue
        if channel.partida == "minimo":
            partes.append(f"{eje}=mínimo→solo máximo")
        elif channel.partida == "libre":
            partes.append(f"{eje}=libre→dos topes")
        else:
            partes.append(f"{eje}={channel.partida}")
    return " · ".join(partes) if partes else "partida según banco.toml"


def apply_choice(session, choice: Choice, send, write) -> int | None:
    """Una elección de eje. None = seguir. 0/1 = código de salida."""
    refused = _refuse_choice(session, choice, write)
    if refused is not None:
        return 1 if refused else None
    state = session.axes[choice.axis]
    state.permitted = True
    session.selected = choice.axis
    path = record_path(session.bench.path, choice.axis)
    if not choice.declared:
        existing = load_record(path)
        if existing is not None and abs(existing.pasos_por_mm - state.pasos_por_mm) > 1e-6:
            write("AVISO el json no coincide con los pasos/mm de ahora. Indique corriente, inicio y fin.")
            return None
        if existing is None:
            write("RECHAZADO indique corriente mA, inicio mm y fin mm. Ejemplo: X 800 0 300")
            return None
        held = _finish_saved(session, existing, send, write)
        if held is not None:
            return held
        write(f"Sigue {choice.axis}. Indique el siguiente eje, o CERRAR.")
        return None
    if choice.force and path.is_file():
        write(f"AVISO se repite la calibración de {choice.axis}.")
    record = _place_declared(session, choice, send, write)
    if record is None:
        return 1
    save_record(path, record)
    write(f"OK calibración guardada en {path}.")
    held = _finish_saved(session, record, send, write)
    if held is not None:
        return held
    write(f"Sigue {choice.axis}. Indique el siguiente eje, o CERRAR.")
    return None


def run_choices(session, send, write, choices: list[Choice], *, close: bool = True) -> int:
    """Calibración no interactiva: aplica cada Choice y opcionalmente CERRAR."""
    session.margin_mm = session.bench.margen_mm
    write("Calibración: StallGuard en vivo (se imprime cada sg_result). Condición de tope → M410. Medio sostenido.")
    write(_partida_banner(session))
    for choice in choices:
        code = apply_choice(session, choice, send, write)
        if code is not None:
            return code
    if close:
        for line in execute_plan(session, session.plan("CERRAR"), send):
            write(line)
    return 0


def prepare(session, send, read, write) -> int | None:
    session.margin_mm = session.bench.margen_mm
    write("Calibración: StallGuard en vivo (se imprime cada sg_result). Condición de tope → M410. Medio sostenido.")
    write(_partida_banner(session))
    while True:
        choice = ask_axis(read, write)
        if choice is None:
            for line in execute_plan(session, session.plan("CERRAR"), send):
                write(line)
            return 0
        code = apply_choice(session, choice, send, write)
        if code is not None:
            return code


def _finish_saved(session, record: Record, send, write) -> int | None:
    detail = execute_detail(session, hold_plan(session, record), send)
    for line in detail.replies:
        write(line)
    if detail.halted:
        return 1
    install(session, record)
    return None


def _place_declared(session, choice: Choice, send, write) -> Record | None:
    state = session.axes[choice.axis]
    channel = next(item for item in session.bench.channels if item.id == choice.axis)
    adjusted = replace(channel, corriente_ma=choice.corriente_ma)
    state.corriente_ma = choice.corriente_ma
    state.m906_ma = corriente_m906(adjusted)
    _armar_freno(send, state, channel)
    state.current_set = False
    pause = session.bench.consulta_s
    preparar = []
    if channel.arranque_mm_s2 is not None:
        preparar.append(Call(f"M201 {state.letra}{num(channel.arranque_mm_s2)}", pause))
    inicio = choice.inicio_mm
    fin = choice.fin_mm
    medio = (inicio + fin) / 2.0
    margen = session.bench.margen_mm
    techo_avance = session.bench.avances_mm_s[state.letra] * 60.0
    feed = min(session.bench.avance_busqueda_mm_min, techo_avance)
    if channel.avance_mm_min is not None:
        feed = min(feed, channel.avance_mm_min)
    elif state.pasos_por_mm >= 400:
        feed = min(feed, session.bench.avance_mm_min)
    write(
        f"{choice.axis}: corriente {choice.corriente_ma} mA, "
        f"tramo declarado {num(inicio)}…{num(fin)} mm."
    )
    soft = execute_detail(session, Plan(["Límites blandos apagados para poder medir el metal."], [Call("M211 S0", pause)]), send)
    for line in soft.replies:
        write(line)
    if soft.halted:
        return None
    if channel.partida == "libre":
        return _place_libre(session, choice, state, fin - inicio, feed, pause, margen, preparar, send, write)
    if channel.partida == "minimo":
        return _place_desde_minimo(
            session, choice, state, fin - inicio, feed, pause, margen, preparar, send, write
        )
    write(f"Punto medio declarado {num(medio)} mm.")
    if not _travel_to(
        session,
        state,
        fin,
        fin - inicio,
        feed,
        [
            *preparar,
            *current_calls(session, state),
            Call("G90", pause),
            Call(f"G92 {state.letra}{num(to_marlin(inicio, state.signo))}", pause),
        ],
        f"Se recorre hasta el fin {num(fin)} mm. Después se vuelve al punto medio {num(medio)} mm.",
        "no llegó al fin declarado",
        send,
        write,
    ):
        return None
    if not _travel_to(
        session,
        state,
        medio,
        fin - medio,
        feed,
        [Call("G90", pause)],
        f"Fin en {num(fin)} mm. Se va al punto medio {num(medio)} mm.",
        "el regreso al punto medio se frenó",
        send,
        write,
    ):
        write(f"AVISO {choice.axis} ya recorrió hasta el fin. Se sigue con el siguiente eje.")
    length = fin - inicio
    return Record(
        eje=choice.axis,
        fecha=datetime.now().astimezone().isoformat(timespec="seconds"),
        pasos_por_mm=state.pasos_por_mm,
        sentido=state.signo,
        corriente_ma=choice.corriente_ma,
        margen_mm=margen,
        minimo_mecanico_mm=inicio,
        maximo_mecanico_mm=fin,
        minimo_trabajo_mm=inicio + margen,
        maximo_trabajo_mm=fin - margen,
        longitud_mm=length,
        punto_medio_mm=medio,
        pasos_entre_topes=legal_steps(length, state.pasos_por_mm),
        umbral_stall=state.sensibilidad_stall,
        bloqueado=True,
    )


def _setup_busqueda(session, choice, state, channel, feed, alcance, pause, preparar, send, write, nota: str) -> tuple[int, int] | None:
    """Una sola vez: M906/M569/M914 + G92 0. Devuelve (busqueda_ma, marcha_m906)."""
    busqueda_ma = (
        channel.corriente_busqueda_ma
        or channel.corriente_tope_ma
        or min(350, max(200, choice.corriente_ma // 2))
    )
    tope_ma = channel.corriente_tope_ma or min(250, busqueda_ma)
    marcha_m906 = state.m906_ma
    state.m906_ma = corriente_m906(replace(channel, corriente_ma=busqueda_ma))
    state.current_set = False
    _armar_freno(send, state, replace(channel, corriente_tope_ma=tope_ma))
    write(f"{choice.axis}: {nota} {busqueda_ma} mA F{num(feed)} (ref {num(alcance)} mm).")
    detail = execute_detail(
        session,
        Plan(
            [],
            [
                *preparar,
                *current_calls(session, state),
                Call("G90", pause),
                Call(f"G92 {state.letra}0", pause),
            ],
        ),
        send,
    )
    for line in detail.replies:
        write(line)
    if detail.halted:
        return None
    state.current_set = True
    return busqueda_ma, marcha_m906


def _record_riel(choice, state, largo: float, margen: float) -> Record:
    medio = largo / 2.0
    return Record(
        eje=choice.axis,
        fecha=datetime.now().astimezone().isoformat(timespec="seconds"),
        pasos_por_mm=state.pasos_por_mm,
        sentido=state.signo,
        corriente_ma=choice.corriente_ma,
        margen_mm=margen,
        minimo_mecanico_mm=0.0,
        maximo_mecanico_mm=largo,
        minimo_trabajo_mm=margen,
        maximo_trabajo_mm=largo - margen,
        longitud_mm=largo,
        punto_medio_mm=medio,
        pasos_entre_topes=legal_steps(largo, state.pasos_por_mm),
        umbral_stall=state.sensibilidad_stall,
        bloqueado=True,
    )


def _sostener(session, state, pause: float, send, write) -> None:
    """Deja el eje tomado en el medio: corriente de marcha, sin DIAG, sin apagado."""
    detail = execute_detail(
        session,
        Plan(
            [],
            [
                Call(f"M906 {state.letra}{state.m906_ma}", pause),
                *locked_calls(state.letra, state.herramienta, pause),
            ],
        ),
        send,
    )
    for line in detail.replies:
        write(line)


def _aparcar_medio(
    session, state, pos: float, minimo: float, maximo: float, marcha_m906: int, feed: float, pause: float, send, write
) -> float | None:
    """Medio = punto medio entre las dos posiciones donde hubo StallGuard.

    G91 por la mitad del tramo desde el tope actual → G92 medio → sostener.
    """
    largo = maximo - minimo
    medio_abs = (minimo + maximo) / 2.0
    delta = medio_abs - pos
    state.m906_ma = marcha_m906
    state.current_set = False
    feed_medio = min(max(feed, 900), 1800)
    write(f"SG topes en {num(minimo)}…{num(maximo)} mm → medio {num(largo / 2.0)} mm.")
    marlin_delta = to_marlin(delta, state.signo)
    timeout = move_timeout(abs(delta), feed_medio, pause, sequence_wait(session.bench, state.axis_id))
    detail = execute_detail(
        session,
        Plan(
            [],
            [
                Call(f"M906 {state.letra}{state.m906_ma}", pause),
                Call("G91", pause),
                Call(f"G1 {state.letra}{num(marlin_delta)} F{num(feed_medio)}", timeout),
                Call("M400", timeout),
                Call("G90", pause),
                Call(f"G92 {state.letra}{num(to_marlin(largo / 2.0, state.signo))}", pause),
            ],
        ),
        send,
    )
    for line in detail.replies:
        write(line)
    if detail.halted:
        write("RECHAZADO no llegó al medio; se sostiene la corriente.")
        _sostener(session, state, pause, send, write)
        return None
    _sostener(session, state, pause, send, write)
    return largo


def _place_desde_minimo(
    session, choice: Choice, state, alcance: float, feed: float, pause: float, margen: float, preparar: list, send, write
) -> Record | None:
    """Ya en mínimo. Un G1 + StallGuard en vivo al máximo → medio → sostener."""
    channel = next(item for item in session.bench.channels if item.id == choice.axis)
    setup = _setup_busqueda(
        session, choice, state, channel, feed, alcance, pause, preparar, send, write, "SG máximo,"
    )
    if setup is None:
        return None
    _busqueda_ma, marcha_m906 = setup
    if not _buscar_hasta_senal(session, state, 1, feed, [], "", send, write):
        state.m906_ma = marcha_m906
        write("RECHAZADO sin StallGuard al máximo.")
        _sostener(session, state, pause, send, write)
        return None
    maximo = _leer_logico(session, state, send, write)
    if maximo is None or maximo <= margen * 2:
        state.m906_ma = marcha_m906
        write(f"RECHAZADO máximo inválido ({maximo}).")
        _sostener(session, state, pause, send, write)
        return None
    # El StallGuard marcó el metal: se confía y se aparca. No soltar en el tope.
    largo = _aparcar_medio(session, state, maximo, 0.0, maximo, marcha_m906, feed, pause, send, write)
    if largo is None:
        return None
    return _record_riel(choice, state, largo, margen)


def _place_libre(session, choice: Choice, state, alcance: float, feed: float, pause: float, margen: float, preparar: list, send, write) -> Record | None:
    """Tope A (SG) → tope B (SG) en el sentido OPUESTO → medio → sostener."""
    channel = next(item for item in session.bench.channels if item.id == choice.axis)
    setup = _setup_busqueda(
        session, choice, state, channel, feed, alcance, pause, preparar, send, write, "SG dos topes,"
    )
    if setup is None:
        return None
    busqueda_ma, marcha_m906 = setup
    sentido_a = None
    for candidato in (1, -1):
        if _buscar_hasta_senal(session, state, candidato, feed, [], "", send, write):
            sentido_a = candidato
            break
    if sentido_a is None:
        state.m906_ma = marcha_m906
        write("RECHAZADO sin StallGuard en el primer tope.")
        _sostener(session, state, pause, send, write)
        return None
    if _leer_logico(session, state, send, write) is None:
        state.m906_ma = marcha_m906
        write("RECHAZADO primer tope inválido.")
        _sostener(session, state, pause, send, write)
        return None
    # Tope A = 0. Separarse en el sentido CONTRARIO al que pegó, luego buscar B ahí.
    sentido_b = -sentido_a
    aparte = max(margen, 5.0)
    state.m906_ma = marcha_m906
    state.current_set = False
    timeout = move_timeout(aparte, feed, pause, sequence_wait(session.bench, state.axis_id))
    detail = execute_detail(
        session,
        Plan(
            [],
            [
                Call(f"M906 {state.letra}{state.m906_ma}", pause),
                Call(f"G92 {state.letra}0", pause),
                Call("G91", pause),
                Call(
                    f"G1 {state.letra}{num(to_marlin(sentido_b * aparte, state.signo))} F{num(feed)}",
                    timeout,
                ),
                Call("M400", timeout),
                Call("G90", pause),
            ],
        ),
        send,
    )
    for line in detail.replies:
        write(line)
    if detail.halted:
        write("RECHAZADO no se separó del tope A.")
        _sostener(session, state, pause, send, write)
        return None
    write(
        f"{choice.axis}: tope A asentado (sentido {sentido_a:+d}). "
        f"Ahora sentido CONTRARIO {sentido_b:+d} hasta el otro extremo — no parar a media carrera."
    )
    state.m906_ma = corriente_m906(replace(channel, corriente_ma=busqueda_ma))
    state.current_set = False
    detail = execute_detail(session, Plan([], [Call(f"M906 {state.letra}{state.m906_ma}", pause)]), send)
    for line in detail.replies:
        write(line)
    if detail.halted:
        return None
    state.current_set = True
    # Ignorar SG al salir del tope A; seguir girando al otro extremo.
    armar_b = max(40.0, aparte * 8, min(alcance * 0.25, 80.0))
    if not _buscar_hasta_senal(
        session, state, sentido_b, feed, [], "", send, write, armar_mm=armar_b
    ):
        state.m906_ma = marcha_m906
        write("RECHAZADO sin StallGuard en el tope B (otro extremo).")
        _sostener(session, state, pause, send, write)
        return None
    segundo = _leer_logico(session, state, send, write)
    if segundo is None:
        state.m906_ma = marcha_m906
        write("RECHAZADO tope B inválido.")
        _sostener(session, state, pause, send, write)
        return None
    minimo = min(0.0, segundo)
    maximo = max(0.0, segundo)
    largo_med = maximo - minimo
    if largo_med <= margen * 2:
        state.m906_ma = marcha_m906
        write(f"RECHAZADO longitud {num(largo_med)} mm.")
        _sostener(session, state, pause, send, write)
        return None
    if alcance >= 50 and (largo_med > alcance * 1.6 or largo_med < alcance * 0.5):
        write(
            f"AVISO longitud SG {num(largo_med)} mm vs ref {num(alcance)} mm "
            "(ambos extremos por SG)."
        )
    write(f"{choice.axis}: riel SG {num(minimo)}…{num(maximo)} mm (ref {num(alcance)} mm).")
    largo = _aparcar_medio(session, state, segundo, minimo, maximo, marcha_m906, feed, pause, send, write)
    if largo is None:
        return None
    return _record_riel(choice, state, largo, margen)


def _paso_sondeo(session, state) -> float | None:
    for channel in session.bench.channels:
        if channel.id == state.axis_id:
            return channel.paso_sondeo_mm
    return None


def _techo_eje_mm(session, state) -> float:
    """Solo techo de seguridad de la caja; no es el criterio de tope."""
    caja = session.bench.limites_mm.get(state.letra)
    if caja is None:
        return 800.0
    return max(abs(caja[1] - caja[0]), 50.0)


def _buscar_hasta_senal(
    session,
    state,
    sentido: int,
    feed: float,
    prefix: list,
    message: str,
    send,
    write,
    armar_mm: float = 0.0,
) -> bool:
    """Un solo G1 continuo; StallGuard al metal corta. El techo solo evita correr sin fin.

    El prefix (G92, corriente) se aplica ANTES de leer la posición; si no, el G1
    apunta al destino viejo y se pasa del metal.
    armar_mm: ignora sg bajo al arrancar (salida de un tope) hasta recorrer eso.
    """
    pause = session.bench.consulta_s
    if prefix:
        detail = execute_detail(session, Plan([message] if message else [], list(prefix)), send)
        for line in detail.replies:
            write(line)
        if detail.halted:
            return False
        message = ""
    state.current_set = True
    pos = _leer_logico(session, state, send, write)
    if pos is None:
        return False
    techo = _techo_eje_mm(session, state)
    destino = pos + sentido * techo
    return _buscar_tope(
        session,
        state,
        destino,
        techo,
        feed,
        [Call("G90", pause)],
        message,
        send,
        write,
        armar_mm=armar_mm,
    )


def _buscar_tope(
    session,
    state,
    mm: float,
    distance: float,
    feed: float,
    prefix: list,
    message: str,
    send,
    write,
    armar_mm: float = 0.0,
) -> bool:
    """G1 continuo: imprime cada sg_result; corta solo por condición StallGuard (M410)."""
    pause = session.bench.consulta_s
    timeout = move_timeout(distance, feed, pause, sequence_wait(session.bench, state.axis_id))
    notes = [message] if message else []
    plan = Plan(
        notes,
        [
            *prefix,
            Call(f"M914 {state.letra}{state.sensibilidad_stall}", pause),
            Call("M121", pause),
            Call(f"G1 {state.letra}{num(to_marlin(mm, state.signo))} F{num(feed)}", timeout),
        ],
    )
    detail = execute_detail(session, plan, send)
    for line in detail.replies:
        write(line)
    if detail.halted:
        _desarmar_diag(session, state, send)
        return False
    write(f"{state.axis_id}: registrando StallGuard (sg_result) en vivo…")
    hit = _vigilar_sg(session, state, distance, feed, send, write, armar_mm=armar_mm)
    _desarmar_diag(session, state, send)
    if hit:
        _frenar(session, send, write, f"{state.axis_id}: condición StallGuard")
        return True
    return False


def _desarmar_diag(session, state, send) -> None:
    pause = session.bench.consulta_s
    try:
        send(f"M914 {state.letra}0", pause)
        send("M121", pause)
    except Exception:
        pass


def _vigilar_sg(
    session, state, distance_mm: float, feed: float, send, write, armar_mm: float = 0.0
) -> bool:
    """Lee M122 sin parar: imprime y registra cada sg; corta al cumplirse la condición."""
    caida = _caida_de(session, state)
    travel = 0.0 if feed <= 0 else abs(distance_mm) / feed * 60.0
    armar_s = 0.0 if feed <= 0 or armar_mm <= 0 else armar_mm / feed * 60.0
    deadline = time.monotonic() + travel + 1.0
    t0 = time.monotonic()
    traza: list[tuple[int, float, int, int]] = []
    eje = state.axis_id
    if armar_s > 0:
        write(f"{eje}: arma SG tras {num(armar_mm)} mm (no re-cortar el mismo tope)")

    def decidir(sg: int | None, moving: bool | None = None) -> bool:
        armando = (time.monotonic() - t0) < armar_s
        if armando:
            # Solo acumula pico/traza; no dispara (salida del extremo anterior).
            if sg is not None and sg > 0:
                if sg > caida.pico:
                    caida.pico = sg
                caida.seguidas = 0
                traza.append((len(traza), time.monotonic() - t0, sg, caida.pico))
                write(
                    f"SG {eje}[{len(traza)}] t={traza[-1][1]:.2f}s  sg={sg}  "
                    f"pico={caida.pico}  (armando)"
                )
            return False
        hit = frena_si_sigue_en_marcha(caida, sg, moving)
        if sg is not None and sg > 0:
            traza.append((len(traza), time.monotonic() - t0, sg, caida.pico))
            write(
                f"SG {eje}[{len(traza)}] t={traza[-1][1]:.2f}s  sg={sg}  "
                f"pico={caida.pico}  umbral={caida.umbral}  piso={caida.piso}"
            )
        return hit

    hit = False
    while time.monotonic() < deadline:
        try:
            hit = _leer_carga(send, eje, decidir, write)
        except Exception:
            if getattr(send, "frenado", False):
                hit = True
                break
            _guardar_traza_sg(session, state, traza, caida, False, write)
            return _frenar(session, send, write, f"{eje}: puerto perdido")
        if hit or getattr(send, "frenado", False):
            hit = True
            break
    path = _guardar_traza_sg(session, state, traza, caida, hit, write)
    if hit:
        ultimo = traza[-1][2] if traza else "—"
        write(f"{eje}: TOPE sg={ultimo}  pico={caida.pico}  n={len(traza)}  archivo={path}")
        return True
    write(f"{eje}: sin tope  n={len(traza)}  archivo={path}")
    return False


def _guardar_traza_sg(session, state, traza: list[tuple[int, float, int, int]], caida, tope: bool, write) -> str:
    """Guarda TODOS los sg_result de la pasada (CSV + JSON)."""
    from datetime import datetime as _dt

    carpeta = Path(session.bench.path).resolve().parent / "calibracion"
    carpeta.mkdir(parents=True, exist_ok=True)
    stamp = _dt.now().strftime("%Y%m%d_%H%M%S")
    base = carpeta / f"sg_{state.axis_id}_{stamp}"
    csv_path = base.with_suffix(".csv")
    json_path = base.with_suffix(".json")
    ultimo = carpeta / f"sg_{state.axis_id}_ultimo.csv"
    meta = {
        "eje": state.axis_id,
        "umbral": caida.umbral,
        "piso": caida.piso,
        "fraccion": caida.fraccion,
        "pico": caida.pico,
        "tope": tope,
        "n": len(traza),
        "sg": [row[2] for row in traza],
        "t_s": [row[1] for row in traza],
    }
    lines = ["i,t_s,sg,pico,umbral,piso,tope"]
    for i, t_s, sg, pico in traza:
        lines.append(f"{i},{t_s:.3f},{sg},{pico},{caida.umbral},{caida.piso},{int(tope)}")
    texto = "\n".join(lines) + "\n"
    csv_path.write_text(texto, encoding="utf-8")
    ultimo.write_text(texto, encoding="utf-8")
    json_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (carpeta / f"sg_{state.axis_id}_ultimo.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    write(f"{state.axis_id}: traza SG guardada ({len(traza)} muestras) → {csv_path.name}")
    return str(csv_path.name)


def _caida_de(session, state) -> Caida:
    """umbral = sensibilidad (spike al metal). piso = libre mínimo antes de confiar fracción."""
    fraccion = session.bench.fraccion_caida
    muestras = session.bench.muestras_caida
    piso = state.sensibilidad_stall
    for channel in session.bench.channels:
        if channel.id != state.axis_id:
            continue
        if channel.fraccion_caida is not None:
            fraccion = channel.fraccion_caida
        if channel.muestras_caida is not None:
            muestras = channel.muestras_caida
        if channel.piso_marcha is not None:
            piso = channel.piso_marcha
    return Caida(state.sensibilidad_stall, fraccion, muestras, piso)


def _buscar_por_pasos(session, state, mm: float, distance: float, feed: float, prefix: list, message: str, paso: float, send, write) -> bool:
    """Busca el metal de a un tramo. El reposo al acabar la orden no cuenta como tope."""
    pause = session.bench.consulta_s
    detail = execute_detail(session, Plan([message], list(prefix)), send)
    for line in detail.replies:
        write(line)
    if detail.halted:
        return False
    origen = _leer_logico(session, state, send, write)
    if origen is None:
        return False
    sentido = 1 if mm >= origen else -1
    caida = _caida_de(session, state)
    recorrido = 0.0
    while recorrido + 1e-6 < distance:
        tramo = min(paso, distance - recorrido)
        destino = origen + sentido * (recorrido + tramo)
        timeout = move_timeout(tramo, feed, pause, sequence_wait(session.bench, state.axis_id))
        detail = execute_detail(
            session,
            Plan(
                [],
                [
                    Call("G90", pause),
                    Call(f"M906 {state.letra}{state.m906_ma}", pause),
                    Call(f"G1 {state.letra}{num(to_marlin(destino, state.signo))} F{num(feed)}", timeout),
                ],
            ),
            send,
        )
        for line in detail.replies:
            write(line)
        if detail.halted:
            return False
        if feed > 0:
            time.sleep(min(tramo / feed * 60.0 * 0.2, 0.4))

        def decidir(sg: int | None, moving: bool | None = None) -> bool:
            return frena_si_sigue_en_marcha(caida, sg, moving)

        try:
            if _leer_carga(send, state.axis_id, decidir, write) or getattr(send, "frenado", False):
                write(f"{state.axis_id}: SG tope (pico {caida.pico})")
                return True
        except Exception:
            if getattr(send, "frenado", False):
                return True
            return _frenar(session, send, write, f"{state.axis_id}: puerto perdido")
        try:
            send("M400", timeout)
            _corriente_de_reposo(session, send)
        except Exception:
            return _frenar(session, send, write, f"{state.axis_id}: puerto al cerrar tramo")
        recorrido += tramo
    _corriente_de_reposo(session, send)
    return False


def _leer_logico(session, state, send, write) -> float | None:
    _drenar_puerto(send, 0.05)
    try:
        body = send("M114", 1.0)
    except Exception:
        write("RECHAZADO no se pudo leer la posición del tope.")
        return None
    marlin = parse_m114(str(body)).get(state.letra)
    if marlin is not None:
        return to_logical(marlin, state.signo)
    write(f"RECHAZADO M114 no trajo {state.letra}.")
    return None


def _volver_sin_lectura(session, state, distancia_mm: float, feed: float, paso: float, send, write) -> bool:
    """Regreso al medio sin M122. Leer el driver en ese tramo deja el husillo en el extremo."""
    pause = session.bench.consulta_s
    marlin = to_marlin(distancia_mm, state.signo)
    write(
        f"Vuelve {num(abs(distancia_mm))} mm al punto medio, "
        f"en tramos de {num(paso)} mm, sin leer el driver."
    )
    calls = [Call(f"M906 {state.letra}{state.m906_ma}", pause), Call("G91", pause)]
    for tramo in tramos_mm(marlin, paso):
        timeout = move_timeout(abs(tramo), feed, pause, sequence_wait(session.bench, state.axis_id))
        calls.append(Call(f"G1 {state.letra}{num(tramo)} F{num(feed)}", timeout))
        calls.append(Call("M400", timeout))
    calls.append(Call("G90", pause))
    detail = execute_detail(session, Plan([], calls), send)
    for line in detail.replies:
        write(line)
    if detail.halted:
        write("RECHAZADO no llegó al punto medio. La corriente sigue aplicada.")
        return False
    _corriente_de_reposo(session, send)
    return True


def _ir_sin_vigilancia(
    session,
    state,
    mm: float,
    distance: float,
    feed: float,
    pause: float,
    message: str,
    send,
    write,
) -> bool:
    """Desplaza sin leer StallGuard: para aparcar tras haber medido los topes."""
    timeout = move_timeout(distance, feed, pause, sequence_wait(session.bench, state.axis_id))
    detail = execute_detail(
        session,
        Plan(
            [message],
            [
                *current_calls(session, state),
                Call("G90", pause),
                Call(f"G1 {state.letra}{num(to_marlin(mm, state.signo))} F{num(feed)}", timeout),
                Call("M400", timeout),
            ],
        ),
        send,
    )
    for line in detail.replies:
        write(line)
    if detail.halted:
        write("RECHAZADO no llegó al punto medio. La corriente sigue aplicada.")
        return False
    return True


def _travel_to(session, state, mm: float, distance: float, feed: float, prefix: list, message: str, failure: str, send, write) -> bool:
    pause = session.bench.consulta_s
    timeout = move_timeout(distance, feed, pause, sequence_wait(session.bench, state.axis_id))
    plan = Plan(
        [message],
        [
            *prefix,
            Call(f"G1 {state.letra}{num(to_marlin(mm, state.signo))} F{num(feed)}", timeout),
        ],
    )
    detail = execute_detail(session, plan, send)
    stalled = False
    if not detail.halted:
        stalled = _watch_travel(session, state, distance, feed, send, write, buscar=False)
    for line in detail.replies:
        write(line)
    if detail.halted or stalled:
        write(f"RECHAZADO {failure}. La corriente sigue aplicada.")
        return False
    return True


def _orden_tope(state, channel) -> str | None:
    if channel.corriente_tope_ma is None:
        return None
    ma = corriente_m906(replace(channel, corriente_ma=channel.corriente_tope_ma))
    return f"M906 {state.letra}{ma}\n"


def _armar_freno(send, state, channel) -> None:
    orden = _orden_tope(state, channel)
    puerto = getattr(send, "puerto", None)
    if orden is None or puerto is None:
        return
    puerto.al_frenar = orden.encode("ascii")


def _corriente_de_reposo(session, send) -> None:
    """Parado no se queda en la corriente de marcha."""
    puerto = getattr(send, "puerto", None)
    orden = getattr(puerto, "al_frenar", None) if puerto is not None else None
    if not orden:
        return
    texto = orden.decode("ascii").strip() if isinstance(orden, bytes) else str(orden).strip()
    send(texto, session.bench.consulta_s)


def _drenar_puerto(send, espera_s: float = 0.0) -> None:
    """Vacía el puerto tras un sondeo/M410. Sin sleep: el ciclo SG debe ser ≤250 ms."""
    puerto = getattr(send, "puerto", None)
    if puerto is None:
        return
    if espera_s > 0:
        time.sleep(espera_s)
    try:
        old = puerto.timeout
        puerto.timeout = 0.01
        try:
            while puerto.read(4096):
                pass
        finally:
            puerto.timeout = old
        puerto.reset_input_buffer()
    except Exception:
        pass


def _frenar(session, send, write, motivo: str) -> bool:
    try:
        send("M410", 0.5)
        puerto = getattr(send, "puerto", None)
        orden = getattr(puerto, "al_frenar", None) if puerto is not None else None
        if orden:
            send(orden.decode("ascii").strip(), 0.5)
        send("M17", 0.5)
        _drenar_puerto(send)
        write(motivo)
    except Exception:
        write(f"{motivo} (puerto cortado)")
    return True


# Tope de espera por muestra: al ver sg_result vuelve ya ("listo"). Ciclo ≤250 ms.
_SG_POLL_S = 0.25


def _leer_carga(send, axis: str, decidir, write):
    """Un M122 {eje} rápido: al llegar sg_result decide y sigue (o M410)."""
    vigilar = getattr(send, "vigilar", None)
    if vigilar is None:
        body = send(f"M122 {axis}", _SG_POLL_S)
        sg, moving = load_sample(body if isinstance(body, str) else str(body), axis)
        return decidir(sg, moving)
    acum: list[str] = []

    def vigia(line: str):
        acum.append(line)
        if "sg_result" not in line.lower():
            return False
        sg, moving = load_sample("\n".join(acum), axis)
        if decidir(sg, moving):
            return True
        return "listo"

    vigilar(f"M122 {axis}", _SG_POLL_S, vigia)
    puerto = getattr(send, "puerto", None)
    send.frenado = bool(getattr(puerto, "frenado", False))
    _drenar_puerto(send, 0.0)
    return bool(send.frenado)


def _watch_travel(session, state, distance_mm: float, feed: float, send, write, buscar: bool) -> bool:
    """Misma vigilancia con impresión de sg (movimientos que no son búsqueda de tope)."""
    if buscar:
        return _vigilar_sg(session, state, distance_mm, feed, send, write)
    caida = _caida_de(session, state)
    travel = 0.0 if feed <= 0 else abs(distance_mm) / feed * 60.0
    deadline = time.monotonic() + travel + 0.5

    def decidir(sg: int | None, moving: bool | None = None) -> bool:
        if sg is not None and sg > 0:
            write(f"SG {state.axis_id}={sg}")
        return stalled_load(sg, state.sensibilidad_stall)

    while time.monotonic() < deadline:
        try:
            hit = _leer_carga(send, state.axis_id, decidir, write)
        except Exception:
            if getattr(send, "frenado", False):
                return True
            return _frenar(session, send, write, f"{state.axis_id}: puerto perdido")
        if hit or getattr(send, "frenado", False):
            write(f"{state.axis_id}: SG tope (pico {caida.pico})")
            return True
    return False


def _run(session, routine: Calibrator, send, write) -> bool:
    plan = routine.begin()
    while True:
        detail = execute_detail(session, plan, send)
        moving = bool(plan.calls) and plan.calls[-1].command.startswith("G1")
        sample = None
        if moving and not detail.halted:
            sample = _while_moving(session, routine, send, write)
        for line in detail.replies:
            write(line)
        if detail.halted:
            return False
        if routine.phase in {"fail", "done"}:
            return routine.phase == "done"
        if sample is None:
            sample = Sample(True, axis_stalled(detail.last_body, routine.axis))
        plan = routine.advance(sample)


def _while_moving(session, routine: Calibrator, send, write) -> Sample:
    """Lee la carga mientras el paso sigue en marcha. En reposo sg_result es 0."""
    travel = routine.step_mm / routine.feed * 60.0
    deadline = time.monotonic() + travel + 0.25
    caida = Caida(routine.umbral_stall, session.bench.fraccion_caida, session.bench.muestras_caida)
    time.sleep(travel * 0.25)
    while time.monotonic() < deadline:
        body = send("M122", session.bench.consulta_s)
        text = body if isinstance(body, str) else str(body)
        sg, _moving = load_sample(text, routine.axis)
        if sg is not None:
            write(f"{routine.axis} sg {sg}")
        if caida.toma(sg):
            send("M410", session.bench.consulta_s)
            send("M17", session.bench.consulta_s)
            write(
                f"StallGuard {routine.axis} {sg}, pico {caida.pico}. "
                "Se frena y se sostiene la corriente."
            )
            return Sample(True, True)
        time.sleep(0.02)
    body = send("M119", session.bench.consulta_s)
    text = body if isinstance(body, str) else str(body)
    stalled = axis_stalled(text, routine.axis)
    if stalled:
        send("M410", session.bench.consulta_s)
        send("M17", session.bench.consulta_s)
        write(f"M119 {routine.axis} TRIGGERED. Se frena y se sostiene la corriente.")
        return Sample(True, True)
    send("M400", session.bench.consulta_s)
    return Sample(True, stalled)
