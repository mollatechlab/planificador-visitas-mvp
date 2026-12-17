"""Segmentación actual/potencial con datos ficticios (marca EJEMPLO)."""

import pandas as pd

from planificador import (
    AYUDA_ACTUAL,
    AYUDA_COLUMNAS,
    AYUDA_POTENCIAL,
    MATRIZ_FRECUENCIAS,
    segmentar_clientes,
)
from util_ejemplo import ejemplo, tabla


def _par(df):
    fila = segmentar_clientes(df).iloc[0]
    return fila["actual"], fila["potencial"], bool(fila["dato_incompleto"])


def test_textos_de_ayuda_reutilizables():
    assert "A, B o C" in AYUDA_ACTUAL
    assert "P" in AYUDA_ACTUAL
    assert "Vacío" in AYUDA_POTENCIAL
    assert AYUDA_COLUMNAS == {"actual": AYUDA_ACTUAL, "potencial": AYUDA_POTENCIAL}


def test_matriz_orientativa_por_defecto():
    assert MATRIZ_FRECUENCIAS == {
        ("C", "A"): 2,
        ("P", "A"): 3,
        ("B", "A"): 3,
        ("A", "A"): 4,
        ("C", "B"): 4,
        ("P", "B"): 5,
        ("B", "B"): 6,
        ("A", "B"): 6,
        ("C", "C"): 10,
        ("B", "C"): 10,
        ("P", "C"): 12,
        ("A", "C"): 12,
    }
    assert ("P", "") not in MATRIZ_FRECUENCIAS


def test_tipo_simple_sin_prima():
    assert _par(tabla([ejemplo(tipo="A")])) == ("A", "A", False)
    assert _par(tabla([ejemplo(tipo="b")])) == ("B", "B", False)
    assert _par(tabla([ejemplo(tipo=" C ")])) == ("C", "C", False)
    assert _par(tabla([ejemplo(tipo="P")])) == ("P", "", True)
    assert _par(tabla([ejemplo(tipo=" p ")])) == ("P", "", True)
    assert _par(tabla([ejemplo(tipo="P´")])) == ("P", "", True)


def test_prima_distinguida_y_comillas_raras():
    casos = {
        "CA'": ("C", "A", False),
        "AC'": ("A", "C", False),
        "ca´": ("C", "A", False),
        "p b’": ("P", "B", False),
        "C C'": ("C", "C", False),
        "AA’": ("A", "A", False),
        " PB' ": ("P", "B", False),
        "a c’": ("A", "C", False),
    }
    for codigo, esperado in casos.items():
        assert _par(tabla([ejemplo(tipo=codigo)])) == esperado, codigo


def test_ca_no_es_ac():
    ca = _par(tabla([ejemplo(tipo="CA'")]))
    ac = _par(tabla([ejemplo(tipo="AC'")]))
    assert ca == ("C", "A", False)
    assert ac == ("A", "C", False)
    assert ca != ac


def test_p_sin_prima_no_inventa_potencial():
    df = tabla([ejemplo(nombre_comercial="EJEMPLO Sin Potencial", tipo="P")])
    original = df.copy()
    segmentado = segmentar_clientes(df)
    pd.testing.assert_frame_equal(df, original)
    assert segmentado.loc[0, "potencial"] == ""
    assert bool(segmentado.loc[0, "dato_incompleto"])


def test_columnas_actual_y_potencial_se_normalizan_y_mandan():
    df = tabla(
        [
            ejemplo(
                tipo="ZZ",
                tipo_cliente="CC'",
                actual=" a ",
                potencial=" ’b’ ",
            ),
            ejemplo(
                nombre_comercial="EJEMPLO Potencial Vacio",
                tipo="A",
                actual="P",
                potencial=None,
            ),
            ejemplo(
                nombre_comercial="EJEMPLO Potencial Blanco",
                actual="P",
                potencial="  ",
            ),
            ejemplo(
                nombre_comercial="EJEMPLO Ya Estimado",
                actual="p",
                potencial="A'",
            ),
        ]
    )
    segmentado = segmentar_clientes(df)
    assert list(zip(segmentado["actual"], segmentado["potencial"], segmentado["dato_incompleto"])) == [
        ("A", "B", False),
        ("P", "", True),
        ("P", "", True),
        ("P", "A", False),
    ]


def test_tipo_prima_y_tipo_cliente_completan_sin_inventar():
    df = tabla(
        [
            ejemplo(tipo="A", tipo_prima="B'", nombre_comercial="EJEMPLO Prima B"),
            ejemplo(tipo="A", tipo_cliente="AB'", nombre_comercial="EJEMPLO Cliente AB"),
            ejemplo(tipo="P", tipo_prima="", tipo_cliente="", nombre_comercial="EJEMPLO P Vacio"),
            ejemplo(tipo="P", tipo_prima="A'", tipo_cliente="P", nombre_comercial="EJEMPLO P Con Prima"),
            ejemplo(tipo="C", tipo_prima="A'", tipo_cliente="CA'", nombre_comercial="EJEMPLO CA"),
            ejemplo(tipo="", tipo_cliente="p c’", nombre_comercial="EJEMPLO Solo Cliente"),
        ]
    )
    segmentado = segmentar_clientes(df)
    assert list(zip(segmentado["actual"], segmentado["potencial"], segmentado["dato_incompleto"])) == [
        ("A", "B", False),
        ("A", "B", False),
        ("P", "", True),
        ("P", "A", False),
        ("C", "A", False),
        ("P", "C", False),
    ]
    assert segmentado.loc[segmentado["nombre_comercial"] == "EJEMPLO P Vacio", "potencial"].item() == ""
