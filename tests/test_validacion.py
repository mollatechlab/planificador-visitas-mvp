"""Avisos y errores por fila, sin tocar la tabla. Datos ficticios (EJEMPLO)."""

import numpy as np
import pandas as pd

from planificador import (
    MENSAJE_CODIGO_DUP,
    MENSAJE_INCOMPLETO,
    MENSAJE_NOMBRE_DUP,
    validar_filas,
)
from util_ejemplo import ejemplo, tabla


def test_p_incompleto_codigo_y_nombre_duplicados():
    df = tabla(
        [
            ejemplo(nombre_comercial="EJEMPLO Limpio", codigo="COD-EJEMPLO-OK", tipo="A"),
            ejemplo(nombre_comercial="EJEMPLO P Sin Prima", codigo="COD-EJEMPLO-P", tipo="P"),
            ejemplo(nombre_comercial="EJEMPLO P Con Prima", codigo="COD-EJEMPLO-PA", tipo="PA'"),
            ejemplo(nombre_comercial="EJEMPLO Cod Uno", codigo="COD-EJEMPLO-DUP", tipo="B"),
            ejemplo(nombre_comercial="EJEMPLO Cod Dos", codigo=" COD-EJEMPLO-DUP ", tipo="C"),
            ejemplo(nombre_comercial="EJEMPLO  Doble", codigo="COD-EJEMPLO-N1", tipo="A"),
            ejemplo(nombre_comercial="  ejemplo   doble  ", codigo="COD-EJEMPLO-N2", tipo="B"),
            ejemplo(nombre_comercial="EJEMPLO Sin Codigo 1", codigo=None, tipo="A"),
            ejemplo(nombre_comercial="EJEMPLO Sin Codigo 2", codigo="", tipo="A"),
            ejemplo(nombre_comercial="EJEMPLO Sin Codigo 3", codigo=np.nan, tipo="C"),
            ejemplo(nombre_comercial="EJEMPLO Sin Codigo 4", codigo="   ", tipo="B"),
            ejemplo(
                nombre_comercial="  EJEMPLO   Mezcla ",
                codigo="COD-EJEMPLO-MEZCLA",
                tipo="P",
            ),
            ejemplo(
                nombre_comercial="ejemplo mezcla",
                codigo="COD-EJEMPLO-MEZCLA",
                tipo="P",
            ),
        ]
    )
    original = df.copy()
    avisos = validar_filas(df)
    pd.testing.assert_frame_equal(df, original)
    assert avisos.index.equals(df.index)

    limpio = avisos.iloc[0]
    assert not limpio["dato_incompleto"]
    assert not limpio["codigo_duplicado"]
    assert not limpio["nombre_duplicado"]
    assert limpio["mensajes"] == ""
    assert not limpio["tiene_aviso"]
    assert not limpio["tiene_error"]

    p_vacio = avisos.iloc[1]
    assert p_vacio["dato_incompleto"] and p_vacio["tiene_aviso"]
    assert not p_vacio["tiene_error"]
    assert MENSAJE_INCOMPLETO in p_vacio["mensajes"]

    p_completo = avisos.iloc[2]
    assert not p_completo["dato_incompleto"]
    assert p_completo["mensajes"] == ""

    for indice in (3, 4):
        assert avisos.loc[indice, "codigo_duplicado"]
        assert not avisos.loc[indice, "nombre_duplicado"]
        assert MENSAJE_CODIGO_DUP in avisos.loc[indice, "mensajes"]

    for indice in (5, 6):
        assert avisos.loc[indice, "nombre_duplicado"]
        assert not avisos.loc[indice, "codigo_duplicado"]
        assert MENSAJE_NOMBRE_DUP in avisos.loc[indice, "mensajes"]

    for indice in (7, 8, 9, 10):
        assert not avisos.loc[indice, "codigo_duplicado"]
        assert avisos.loc[indice, "mensajes"] == ""

    for indice in (11, 12):
        fila = avisos.loc[indice]
        assert fila["dato_incompleto"]
        assert fila["codigo_duplicado"]
        assert fila["nombre_duplicado"]
        assert fila["tiene_aviso"] and fila["tiene_error"]
        assert MENSAJE_INCOMPLETO in fila["mensajes"]
        assert MENSAJE_CODIGO_DUP in fila["mensajes"]
        assert MENSAJE_NOMBRE_DUP in fila["mensajes"]


def test_tres_filas_con_el_mismo_nombre_se_marcan_todas():
    df = tabla(
        [
            ejemplo(nombre_comercial="EJEMPLO Triple", codigo=f"COD-EJEMPLO-{i}", tipo="A")
            for i in range(3)
        ]
    )
    avisos = validar_filas(df)
    assert avisos["nombre_duplicado"].tolist() == [True, True, True]
    assert not avisos["codigo_duplicado"].any()
