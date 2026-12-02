"""Z por StallGuard (partida libre, dos topes) → medio sostenido. No suelta Y."""

from tonf.banco import load_path, open_port, transact
from tonf.manual.runner import serve
from tonf.manual.session import MenuSession
from tonf.manual.store import load_record, record_path
from tonf.manual.drivers import parse_m114

bench = load_path()
answers = iter(["Z! 600 0 200", "CERRAR"])
print("Recal Z: StallGuard en vivo → medio sostenido", flush=True)
port = open_port(bench.puerto, bench.baud, bench.espera_apertura_s)
last_m114 = {}


def send(command, timeout):
    print(f"===== {command} =====", flush=True)
    body = transact(port, command, timeout, 0.05)
    if command.startswith("M114"):
        print(body, flush=True)
        last_m114.update(parse_m114(body))
    return body


def vigilar(command, timeout, vigia):
    return transact(port, command, timeout, 0.0, vigia)


send.vigilar = vigilar
send.puerto = port


def write(text):
    print(text, flush=True)


def read(prompt):
    try:
        ans = next(answers)
    except StopIteration:
        return "CERRAR"
    print(f"{prompt}{ans}", flush=True)
    return ans


try:
    # Y vertical: mantener tomada
    send("M17", 3)
    send("M906 Y1268", 3)
    send("M84 S0", 3)
    send("M17", 3)
    code = serve(MenuSession(bench), send, read, write)
finally:
    try:
        last_m114.update(parse_m114(send("M114", bench.consulta_s)))
    except Exception:
        pass
    port.close()

rec = load_record(record_path(bench.path, "Z"))
print("==== JSON ====", flush=True)
if rec is None:
    print("Z SIN JSON", flush=True)
else:
    print(
        f"Z: medido={rec.longitud_mm} esperado=200.0 "
        f"delta={abs(rec.longitud_mm - 200.0):.2f} medio={rec.punto_medio_mm} "
        f"m114={last_m114.get('Z')}",
        flush=True,
    )
print("exit", code, flush=True)
