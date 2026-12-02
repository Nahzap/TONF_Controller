"""Recalibración XYZ vía protocolo automático TONF_CAL_SG_XYZ.

No usa el menú interactivo. Identidad: tonf.calibracion.stallguard.xyz
"""

from tonf.calibracion import PROTOCOL_ID, run_from_config

print(f"Recal XYZ → {PROTOCOL_ID}", flush=True)
result = run_from_config(clear_json=True)
print("==== RESULT ====", flush=True)
print(
    f"id={result.protocol_id} ok={result.ok} exit={result.exit_code} msg={result.message}",
    flush=True,
)
for axis in result.axes:
    print(
        f"{axis.eje}: medido={axis.longitud_mm} medio={axis.punto_medio_mm} "
        f"res_um={axis.resolucion_um} m114={axis.m114} partida={axis.partida}",
        flush=True,
    )
raise SystemExit(0 if result.ok else result.exit_code)
