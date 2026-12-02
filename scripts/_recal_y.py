from tonf.banco import load_path, open_port, transact
from tonf.manual.runner import serve
from tonf.manual.session import MenuSession
from tonf.manual.store import load_record, record_path
from tonf.manual.drivers import parse_m114

bench = load_path()
answers = iter(["Y! 800 0 370", "CERRAR"])
print("Recal Y: 800 mA, F1800, umbral 110, medio a F1500", flush=True)
port = open_port(bench.puerto, bench.baud, bench.espera_apertura_s)
last_m114 = {}


def send(command, timeout):
    print(f"===== {command} =====", flush=True)
    body = transact(port, command, timeout, 0.05)
    if command == "M114" or command.startswith("M114"):
        print(body, flush=True)
        last_m114.update(parse_m114(body))
    return body


def vigilar(command, timeout, vigia):
    print(f"===== {command} =====", flush=True)
    return transact(port, command, timeout, 0.05, vigia)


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
        send("M410", bench.consulta_s)
        send("M84", bench.consulta_s)
        body = send("M114", bench.consulta_s)
        last_m114.update(parse_m114(body))
    except Exception:
        pass
    port.close()

rec = load_record(record_path(bench.path, "Y"))
if rec is None:
    print("Y SIN JSON", flush=True)
else:
    print(
        f"Y: medido={rec.longitud_mm} esperado=370 delta={abs(rec.longitud_mm - 370):.2f} "
        f"medio={rec.punto_medio_mm} m114={last_m114.get('Y')}",
        flush=True,
    )
print("exit", code, flush=True)
