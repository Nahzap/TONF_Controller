"""Captura StallGuard en ambos topes de X, guarda CSV/JSON y deja listo el gráfico."""

from __future__ import annotations

from pathlib import Path

from tonf.banco import corriente_m906, load_path, open_port, transact
from tonf.manual.boot import _desarmar_diag, _vigilar_sg
from tonf.manual.session import MenuSession

bench = load_path()
port = open_port(bench.puerto, bench.baud, bench.espera_apertura_s)


def send(command, timeout):
    print(f"===== {command} =====", flush=True)
    return transact(port, command, timeout, 0.05)


def vigilar(command, timeout, vigia):
    return transact(port, command, timeout, 0.0, vigia)


send.vigilar = vigilar
send.puerto = port


def write(text):
    print(text, flush=True)


try:
    session = MenuSession(bench)
    send("M115", 3)
    send("M211 S0", 3)
    send("M17", 3)
    state = session.axes["X"]
    state.permitted = True
    ch = next(c for c in bench.channels if c.id == "X")
    state.m906_ma = corriente_m906(ch)
    state.sensibilidad_stall = ch.sensibilidad_stall
    feed = min(1800, bench.avances_mm_s["X"] * 60)
    if ch.avance_mm_min:
        feed = min(feed, ch.avance_mm_min)

    send(f"M906 X{state.m906_ma}", 3)
    send("M569 X S1", 3)
    send("M914 X0", 3)
    send("M121", 3)
    send("G91", 3)
    # Separarse un poco si ya está en un extremo
    send("G1 X15 F1200", 15)
    send("M400", 10)

    print("=== TOPE A (sentido −) ===", flush=True)
    send(f"M914 X{state.sensibilidad_stall}", 3)
    send("M121", 3)
    send("G1 X-600 F{0}".format(int(feed)), 40)
    hit_a = _vigilar_sg(session, state, 600, feed, send, write)
    _desarmar_diag(session, state, send)
    send("M410", 1)
    send("M906 X300", 3)
    path_a = Path(bench.path).resolve().parent / "calibracion" / "sg_X_ultimo.json"
    if path_a.is_file():
        path_a.replace(path_a.with_name("sg_X_tope_A.json"))
        (path_a.with_name("sg_X_ultimo.csv")).replace(path_a.with_name("sg_X_tope_A.csv"))

    send(f"M906 X{state.m906_ma}", 3)
    send("G1 X5 F1200", 10)
    send("M400", 10)

    print("=== TOPE B (sentido +) ===", flush=True)
    send(f"M914 X{state.sensibilidad_stall}", 3)
    send("M121", 3)
    send("G1 X600 F{0}".format(int(feed)), 40)
    hit_b = _vigilar_sg(session, state, 600, feed, send, write)
    _desarmar_diag(session, state, send)
    send("M410", 1)
    send("M906 X300", 3)
    if path_a.with_name("sg_X_ultimo.json").is_file():
        path_a.with_name("sg_X_ultimo.json").replace(path_a.with_name("sg_X_tope_B.json"))
        path_a.with_name("sg_X_ultimo.csv").replace(path_a.with_name("sg_X_tope_B.csv"))

    send("M84 S0", 3)
    send("M17", 3)
    print(f"HIT_A={hit_a} HIT_B={hit_b}", flush=True)
    cal = Path(bench.path).resolve().parent / "calibracion"
    for name in ("sg_X_tope_A.json", "sg_X_tope_B.json", "sg_X_tope_A.csv", "sg_X_tope_B.csv"):
        p = cal / name
        print(f"{name}: {'OK' if p.is_file() else 'FALTA'} {p.stat().st_size if p.is_file() else 0} B", flush=True)
finally:
    port.close()
