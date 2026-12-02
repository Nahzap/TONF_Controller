"""X e Y por StallGuard en vivo → ambos en el punto medio, sostenidos."""

from tonf.banco import load_path, open_port, transact
from tonf.manual.runner import serve
from tonf.manual.session import MenuSession
from tonf.manual.store import load_record, record_path
from tonf.manual.drivers import parse_m114

bench = load_path()
answers = iter(["X! 800 0 200", "Y! 800 0 370", "CERRAR"])
print("Recal X+Y: StallGuard en vivo → medio sostenido (Y no se suelta)", flush=True)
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
    # Sin volcar el M122 entero: solo sg / M410 (transact silencioso con vigia).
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
    code = serve(MenuSession(bench), send, read, write)
finally:
    try:
        # No M84: Y vertical se cae. Solo lectura final.
        last_m114.update(parse_m114(send("M114", bench.consulta_s)))
    except Exception:
        pass
    port.close()

print("==== JSON ====", flush=True)
for eje, esperado in (("X", 200.0), ("Y", 370.0)):
    rec = load_record(record_path(bench.path, eje))
    if rec is None:
        print(eje, "SIN JSON", flush=True)
        continue
    print(
        f"{eje}: medido={rec.longitud_mm} esperado={esperado} "
        f"delta={abs(rec.longitud_mm - esperado):.2f} medio={rec.punto_medio_mm} "
        f"m114={last_m114.get(eje)}",
        flush=True,
    )
print("exit", code, flush=True)
