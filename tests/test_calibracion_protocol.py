"""Identidad y plan del protocolo TONF_CAL_SG_XYZ (sin abrir puerto)."""

from tonf.banco import load_path
from tonf.calibracion import (
    ORCHESTRATOR_DOC,
    OTHER_CONTROL_SYSTEMS,
    PROTOCOL_DOC,
    PROTOCOL_ID,
    PROTOCOL_NAME,
    default_choices,
    describe_protocol,
)
from tonf.calibracion.plan import default_choices as plan_choices


def test_identidad_estable_y_no_mezcla_otros_sistemas():
    assert PROTOCOL_ID == "tonf.calibracion.stallguard.xyz"
    assert PROTOCOL_NAME == "TONF_CAL_SG_XYZ"
    assert PROTOCOL_DOC.endswith("protocolo-calibracion-stallguard-xyz.md")
    assert ORCHESTRATOR_DOC.endswith("control-usb-pc-orquestador.md")
    assert "tonf.suite" in OTHER_CONTROL_SYSTEMS
    assert "tonf.menu" in OTHER_CONTROL_SYSTEMS
    text = describe_protocol()
    assert PROTOCOL_ID in text
    assert "tonf.suite" in text


def test_plan_default_usa_corriente_y_partida_del_banco():
    bench = load_path()
    choices = default_choices(bench, force=True)
    assert [c.axis for c in choices] == ["X", "Y", "Z"]
    by = {c.id: c for c in bench.channels}
    for choice in choices:
        channel = by[choice.axis]
        assert choice.force is True
        assert choice.declared
        assert choice.corriente_ma == channel.corriente_ma
        assert choice.inicio_mm == 0.0
        assert choice.fin_mm > 0
    assert by["X"].partida == "minimo"
    assert by["Y"].partida == "minimo"
    assert by["Z"].partida == "libre"


def test_plan_puede_limitar_ejes():
    bench = load_path()
    choices = plan_choices(bench, axes=("X", "Z"), force=True)
    assert [c.axis for c in choices] == ["X", "Z"]
