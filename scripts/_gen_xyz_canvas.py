import json
from pathlib import Path

d = json.loads(Path("config/calibracion/_xyz_canvas_data.json").read_text(encoding="utf-8"))
recs = {
    eje: json.loads(Path(f"config/calibracion/{eje}.json").read_text(encoding="utf-8"))
    for eje in ("X", "Y", "Z")
}
refs = {"X": 200.0, "Y": 370.0, "Z": 200.0}


def const(name: str, v: dict) -> str:
    return (
        f"const {name} = {{\n"
        f"  t: {json.dumps(v['t'])},\n"
        f"  sg: {json.dumps(v['sg'])},\n"
        f"  pico: {v['pico']},\n"
        f"  corte: {v['corte']},\n"
        f"  umbral: {v['umbral']},\n"
        f"}};\n"
    )


def n(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def resolucion_um(pasos_por_mm: float) -> str:
    """1 paso de Marlin = 1/pasos_por_mm mm → µm."""
    um = 1000.0 / pasos_por_mm
    if abs(um - round(um)) < 1e-9:
        return f"{int(round(um))}"
    return f"{um:.4f}".rstrip("0").rstrip(".")


def resolucion_mm(pasos_por_mm: float) -> str:
    mm = 1.0 / pasos_por_mm
    return f"{mm:.6f}".rstrip("0").rstrip(".")


header = """import {
  Callout,
  Card,
  CardBody,
  CardHeader,
  Divider,
  Grid,
  H1,
  H2,
  LineChart,
  Pill,
  Stack,
  Stat,
  Table,
  Text,
} from "cursor/canvas";

"""

# Prefer X_max when only one X seek; keep X_A/X_B if both present.
emit_keys = []
if "X_max" in d:
    emit_keys.append("X_max")
if "X_A" in d and "X_max" not in d:
    emit_keys.append("X_A")
if "X_B" in d:
    emit_keys.append("X_B")
for k in ("Y_max", "Z_A", "Z_B"):
    if k in d:
        emit_keys.append(k)

consts = "".join(const(k, d[k]) for k in emit_keys)

x, y, z = recs["X"], recs["Y"], recs["Z"]
rows = ",\n          ".join(
    json.dumps(
        [
            eje,
            "0",
            n(recs[eje]["punto_medio_mm"]),
            n(recs[eje]["longitud_mm"]),
            n(recs[eje]["longitud_mm"]),
            n(refs[eje]),
            str(recs[eje]["umbral_stall"]),
            f"-{n(recs[eje]['punto_medio_mm'])}",
        ]
    )
    for eje in ("X", "Y", "Z")
)

res_rows = ",\n          ".join(
    json.dumps(
        [
            eje,
            n(recs[eje]["pasos_por_mm"]),
            resolucion_mm(recs[eje]["pasos_por_mm"]),
            resolucion_um(recs[eje]["pasos_por_mm"]),
        ]
    )
    for eje in ("X", "Y", "Z")
)

x_section = ""
if "X_max" in d:
    x_section = f"""
      <H2>X — solo máximo (partida mínimo, sg &lt; 100)</H2>
      <ChartCard title="X máximo" trace={{X_max}} tone="warning" file="{d['X_max'].get('file', '')}" />
"""
elif "X_A" in d and "X_B" in d:
    x_section = f"""
      <H2>X — ambos topes (sg &lt; 100)</H2>
      <Grid columns={{2}} gap={{12}}>
        <ChartCard title="Tope A" trace={{X_A}} tone="warning" file="{d['X_A'].get('file', '')}" />
        <ChartCard title="Tope B" trace={{X_B}} tone="info" file="{d['X_B'].get('file', '')}" />
      </Grid>
"""

body = f"""
function cats(times: number[]): string[] {{
  return times.map((t) => t.toFixed(1));
}}

type Trace = {{
  t: number[];
  sg: number[];
  pico: number;
  corte: number;
  umbral: number;
}};

function ChartCard(props: {{
  title: string;
  trace: Trace;
  tone: "warning" | "info" | "neutral";
  file: string;
}}) {{
  const {{ title, trace, tone, file }} = props;
  return (
    <Card>
      <CardHeader trailing={{<Pill tone={{tone}}>corte {{trace.corte}}</Pill>}}>
        {{title}}
      </CardHeader>
      <CardBody>
        <Stack gap={{8}}>
          <Text tone="secondary">
            pico {{trace.pico}} · umbral {{trace.umbral}} · final → {{trace.corte}}
          </Text>
          <LineChart
            height={{240}}
            beginAtZero
            yMax={{300}}
            categories={{cats(trace.t)}}
            series={{[{{ name: "sg_result", data: trace.sg, tone }}]}}
            referenceLines={{[
              {{
                value: trace.umbral,
                label: `umbral ${{trace.umbral}}`,
                tone: "danger",
              }},
            ]}}
          />
          <Text tone="secondary">{{file}}</Text>
        </Stack>
      </CardBody>
    </Card>
  );
}}

export default function CalibracionXyzVectores() {{
  return (
    <Stack gap={{28}}>
      <Stack gap={{8}}>
        <H1>Calibración XYZ — vectores y StallGuard</H1>
        <Text tone="secondary">
          Captura {x["fecha"]} · X/Y desde mínimo · Z libre
        </Text>
      </Stack>

      <Callout tone="info" title="Partida">
        X e Y en el mínimo físico: solo buscan el máximo. Z aleatorio: dos topes
        (A → sentido contrario → B). Medios sostenidos.
      </Callout>

      <H2>Vectores de calibración</H2>
      <Table
        headers={{[
          "Eje",
          "min",
          "medio",
          "max",
          "L medido",
          "L ref",
          "umbral",
          "M114",
        ]}}
        rows={{[
          {rows}
        ]}}
      />

      <Grid columns={{3}} gap={{12}}>
        <Stat value="[0 → {n(x['punto_medio_mm'])} → {n(x['longitud_mm'])}]" label="Vector X (mm)" />
        <Stat value="[0 → {n(y['punto_medio_mm'])} → {n(y['longitud_mm'])}]" label="Vector Y (mm)" />
        <Stat value="[0 → {n(z['punto_medio_mm'])} → {n(z['longitud_mm'])}]" label="Vector Z (mm)" />
      </Grid>

      <Divider />
{x_section}
      <Divider />
      <H2>Y — solo máximo</H2>
      <ChartCard title="Y máximo" trace={{Y_max}} tone="warning" file="{d.get('Y_max', {}).get('file', '')}" />

      <Divider />
      <H2>Z — ambos topes</H2>
      <Grid columns={{2}} gap={{12}}>
        <ChartCard title="Tope A" trace={{Z_A}} tone="warning" file="{d.get('Z_A', {}).get('file', '')}" />
        <ChartCard title="Tope B" trace={{Z_B}} tone="info" file="{d.get('Z_B', {}).get('file', '')}" />
      </Grid>

      <Divider />
      <H2>Resolución de paso mínimo</H2>
      <Text tone="secondary">
        Un paso de Marlin = 1 / pasos_por_mm. Es el desplazamiento mínimo
        comandable por eje (ya con los micropasos compilados).
      </Text>
      <Table
        headers={{["Eje", "pasos/mm", "mm/paso", "µm/paso"]}}
        rows={{[
          {res_rows}
        ]}}
      />
      <Grid columns={{3}} gap={{12}}>
        <Stat value="{resolucion_um(x['pasos_por_mm'])} µm" label="X · paso mínimo" />
        <Stat value="{resolucion_um(y['pasos_por_mm'])} µm" label="Y · paso mínimo" />
        <Stat value="{resolucion_um(z['pasos_por_mm'])} µm" label="Z · paso mínimo" />
      </Grid>
    </Stack>
  );
}}
"""

path = Path(
    r"C:\Users\askna\.cursor\projects\d-TONF-Controller\canvases\calibracion-xyz-vectores.canvas.tsx"
)
path.write_text(header + consts + body, encoding="utf-8")
print("wrote", path, path.stat().st_size)
