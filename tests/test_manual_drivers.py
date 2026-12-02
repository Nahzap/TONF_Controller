"""Reconocimiento de drivers, sin abrir el puerto."""

from tonf.manual.drivers import parse_m114, parse_m122
from tonf.manual.pace import tramos_mm
from tonf.manual.stall import Caida, espera_entre_muestras, frena_si_sigue_en_marcha, load_sample, stalled_load


def test_m122_reconoce_x_y_marca_ola_solo_en_su_columna():
    body = "\n".join(
        [
            "Testing X connection... OK",
            "Testing Y connection... Error: All LOW",
            "Testing Z connection... Error: All LOW",
            "Testing I connection... Error: All LOW",
            "Testing J connection... Error: All LOW",
            "ola\t\t*",
            "ok",
        ]
    )
    reports, ambiguous = parse_m122(body)
    assert reports["X"].uart_ok is True
    assert reports["X"].ola is False
    assert reports["Y"].uart_ok is False
    assert reports["Y"].detail == "Error: All LOW"
    assert reports["Y"].ola is True
    assert reports["Z"].ola is False
    assert reports["A"].uart_ok is False
    assert reports["B"].uart_ok is False
    assert ambiguous == []


def test_una_falla_sin_columna_no_se_copia_a_x():
    reports, ambiguous = parse_m122("Testing X connection... OK\nola *\nok\n")
    assert reports["X"].uart_ok is True
    assert reports["X"].ola is False
    assert ambiguous == ["ola"]


def test_sg_result_en_marcha_es_carga_y_en_reposo_no():
    moving = "sg_result\t40\t200\t10\t0\t0\ntstep\t180\tmax\t90\tmax\tmax\nok\n"
    assert load_sample(moving, "X") == (40, True)
    assert load_sample(moving, "Y") == (200, False)
    assert load_sample("sg_result\t0\t0\ntstep\tmax\tmax\nok\n", "X") == (0, False)
    assert load_sample("ok\n", "X") == (None, None)
    # M122 X: una columna — no usar el índice de la tabla de cinco ejes.
    solo = "sg_result\t14\ntstep\t188\nok\n"
    assert load_sample(solo, "X") == (14, True)
    assert load_sample(solo, "Y") == (14, True)  # el único valor es el del eje pedido


def test_una_carga_baja_distinta_de_cero_es_el_tope():
    assert stalled_load(36, 100) is True
    assert stalled_load(106, 100) is False
    assert stalled_load(0, 100) is False
    assert stalled_load(None, 100) is False


def test_una_caida_frente_al_pico_de_marcha_es_el_tope():
    caida = Caida(50, 0.55, 1, piso=100)
    assert caida.toma(178) is False
    assert caida.toma(168) is False
    assert caida.toma(248) is False
    assert caida.toma(140) is False  # sobre 0.55*248
    assert caida.toma(70) is True  # una muestra basta: frenar ya


def test_x_detecta_metal_en_la_primera_caida():
    """Regresión: libre 222→102 al metal; con 0.45+piso fallaba por 2 enteros."""
    caida = Caida(130, 0.55, 1, piso=130)
    assert caida.toma(222) is False
    assert caida.toma(102) is True


def test_y_spike_sg104_corta_sin_moler():
    """Condición SG: tras pico libre, sg≈104 es metal → corta ya."""
    caida = Caida(110, 0.55, 1, piso=140)
    assert caida.toma(126) is False
    assert caida.toma(84) is False  # aún sin libre (≥140)
    assert caida.toma(190) is False
    assert caida.toma(104) is True


def test_si_ya_esta_contra_el_metal_frena_sin_seguir_forzando():
    """Sin pico libre (≥ piso) no corta; tras marcha libre, sg bajo sí."""
    caida = Caida(50, 0.35, 1, piso=100)
    assert caida.toma(54) is False
    assert caida.toma(48) is False
    assert caida.toma(30) is False
    assert caida.toma(150) is False
    assert caida.toma(30) is True


def test_la_banda_libre_no_dispara_con_umbral_alto():
    """Regresión: umbral 100 / fracción floja cortaban X a mitad de recorrido."""
    caida = Caida(50, 0.35, 1, piso=100)
    assert [caida.toma(sg) for sg in (174, 90, 160, 120, 100)] == [
        False,
        False,
        False,
        False,
        False,
    ]


def test_el_regreso_al_medio_sale_en_los_tramos_que_ya_giraron():
    assert tramos_mm(46, 10) == [10, 10, 10, 10, 6]
    assert tramos_mm(-46, 10) == [-10, -10, -10, -10, -6]


def test_z_corre_el_tramo_antes_de_leer_el_driver():
    assert espera_entre_muestras(300, 10, 18.4) == 2.0
    assert espera_entre_muestras(1800, None, 1.0) == 0.02


def test_carga_al_metal_es_tope_aunque_tstep_sea_max():
    """M122 llega tarde: sg bajo con tstep max sigue siendo el límite físico."""
    caida = Caida(50, 0.35, 1, piso=100)
    assert caida.toma(262) is False
    assert frena_si_sigue_en_marcha(caida, 0, False) is False  # reposo vacío
    assert frena_si_sigue_en_marcha(caida, 40, False) is True  # carga al metal
    assert frena_si_sigue_en_marcha(caida, 40, True) is True


def test_z_frena_por_fraccion_o_umbral():
    caida = Caida(50, 0.55, 1, piso=100)
    assert caida.toma(110) is False
    assert caida.toma(2) is True  # bajo umbral
    caida = Caida(50, 0.55, 1, piso=100)
    assert caida.toma(296) is False
    assert caida.toma(200) is False  # aire, sobre 55% del pico
    assert caida.toma(160) is True  # ≤55% de 296


def test_m114_toma_la_posicion_logica_y_no_el_count():
    body = "X:150.00 Y:0.00 Z:0.00 A:0.00 B:0.00 Count X:12000 Y:0 Z:0 A:0 B:0\nok\n"
    assert parse_m114(body)["X"] == 150.0
    assert parse_m114(body)["A"] == 0.0
