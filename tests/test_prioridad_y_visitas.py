"""Prioridad, frecuencias y visitas manuales. Clientes ficticios (EJEMPLO)."""

from datetime import date

import numpy as np
import pandas as pd

from planificador import (
    PRIORIDAD_CRECER,
    PRIORIDAD_DEFENDER_A,
    generar_plan,
    mapa_de_prioridad,
    preparar_clientes,
)
from util_ejemplo import ejemplo, tabla

INICIO = date(2026, 1, 5)
PARES = [
    ("C", "A"),
    ("P", "A"),
    ("B", "A"),
    ("A", "A"),
    ("C", "B"),
    ("P", "B"),
    ("B", "B"),
    ("A", "B"),
    ("C", "C"),
    ("B", "C"),
    ("P", "C"),
    ("A", "C"),
]


def _cartera():
    return tabla(
        [
            ejemplo(
                codigo=f"COD-EJEMPLO-{actual}{potencial}",
                nombre_comercial=f"EJEMPLO {actual}{potencial}",
                tipo=f"{actual}{potencial}'",
            )
            for actual, potencial in PARES
        ]
    )


def _plan(df, **extra):
    params = dict(
        freq_map=None,
        horizon_weeks=1,
        max_visits_day=1,
        prefer_routes=False,
        start_date=INICIO,
        working_days=["Lunes"],
        modelo="matriz",
    )
    params.update(extra)
    return generar_plan(df, **params)


def _nombres(agenda):
    if agenda is None or agenda.empty:
        return set()
    return set(agenda["Cliente"])


def _grupos(estrategia):
    grupos = {}
    for par, rango in mapa_de_prioridad(estrategia).items():
        grupos.setdefault(rango, []).append(par)
    return grupos


def test_orden_de_crecer_y_defender_a():
    crecer = _grupos("crecer")
    assert crecer[1] == [("C", "A"), ("P", "A")]
    assert crecer[2] == [("B", "A"), ("A", "A")]
    assert crecer[3] == [("C", "B"), ("P", "B")]
    assert crecer[4] == [("B", "B")]
    assert crecer[5] == [("A", "B")]
    assert crecer[6] == [("C", "C"), ("B", "C"), ("P", "C"), ("A", "C")]
    assert mapa_de_prioridad("crecer") == PRIORIDAD_CRECER

    defender = _grupos("defender_a")
    assert defender[1] == [("A", "A")]
    assert defender[2] == [("C", "A"), ("P", "A")]
    assert defender[3] == [("B", "A")]
    assert defender[4] == [("C", "B"), ("P", "B")]
    assert defender[5] == [("B", "B")]
    assert defender[6] == [("A", "B")]
    assert defender[7] == [("C", "C"), ("B", "C"), ("P", "C"), ("A", "C")]
    assert mapa_de_prioridad("defender_a") == PRIORIDAD_DEFENDER_A

    assert mapa_de_prioridad("crecer")[("C", "A")] < mapa_de_prioridad("crecer")[("A", "A")]
    assert mapa_de_prioridad("defender_a")[("A", "A")] < mapa_de_prioridad("defender_a")[("C", "A")]


def test_estrategia_desconocida():
    try:
        mapa_de_prioridad("inventar")
    except ValueError as exc:
        assert "crecer" in str(exc)
        assert "defender_a" in str(exc)
    else:
        raise AssertionError("debía rechazar la estrategia")


def test_crecer_adelanta_captacion_y_defender_a_adelanta_aa():
    df = _cartera()
    # Frecuencia 1: cabe en el horizonte de 1 semana y no activa el turno.
    # Aquí solo se comprueba el orden de prioridad, con un lunes y un hueco.
    matriz = {par: 1 for par in PARES}
    assert _nombres(_plan(df, estrategia="crecer", max_visits_day=1, matriz_frecuencias=matriz)) == {
        "EJEMPLO CA"
    }
    assert _nombres(_plan(df, estrategia="crecer", max_visits_day=2, matriz_frecuencias=matriz)) == {
        "EJEMPLO CA",
        "EJEMPLO PA",
    }
    assert _nombres(_plan(df, estrategia="defender_a", max_visits_day=1, matriz_frecuencias=matriz)) == {
        "EJEMPLO AA"
    }
    assert _nombres(_plan(df, estrategia="defender_a", max_visits_day=3, matriz_frecuencias=matriz)) == {
        "EJEMPLO AA",
        "EJEMPLO CA",
        "EJEMPLO PA",
    }


def test_mapa_de_prioridad_personalizado():
    df = _cartera()
    # Misma razón: con horizonte de 1 semana la frecuencia tiene que caber.
    agenda = _plan(df, prioridades={("A", "C"): 1}, matriz_frecuencias={par: 1 for par in PARES})
    assert _nombres(agenda) == {"EJEMPLO AC"}


def test_ca_y_ac_no_comparten_frecuencia():
    df = tabla(
        [
            ejemplo(nombre_comercial="EJEMPLO Crecer CA", tipo="CA'", codigo="COD-EJEMPLO-CA"),
            ejemplo(nombre_comercial="EJEMPLO Mantener AC", tipo="AC'", codigo="COD-EJEMPLO-AC"),
        ]
    )
    preparados = preparar_clientes(df, 12, modelo="matriz", start_date=INICIO)
    por_freq = dict(zip(preparados["nombre_comercial"], preparados["freq_semanas"]))
    por_nombre = dict(zip(preparados["nombre_comercial"], preparados["visitas_recomendadas"]))
    # CA' cada 2 semanas -> 6 visitas. AC' cada 16: en 12 semanas entra solo
    # si le toca turno (1) o queda para el siguiente (0).
    assert por_freq == {"EJEMPLO Crecer CA": 2, "EJEMPLO Mantener AC": 16}
    assert por_nombre["EJEMPLO Crecer CA"] == 6
    assert por_nombre["EJEMPLO Mantener AC"] in (0, 1)

    agenda = _plan(
        df,
        horizon_weeks=12,
        max_visits_day=8,
        working_days=["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"],
    )
    conteo = agenda.groupby("Cliente").size().to_dict() if agenda is not None and not agenda.empty else {}
    assert conteo.get("EJEMPLO Crecer CA", 0) == 6
    assert conteo.get("EJEMPLO Mantener AC", 0) == por_nombre["EJEMPLO Mantener AC"]


def test_la_matriz_se_puede_sustituir():
    df = tabla([ejemplo(nombre_comercial="EJEMPLO Matriz Propia", tipo="CA'")])
    propia = {("C", "A"): 1}
    preparados = preparar_clientes(df, 2, modelo="matriz", matriz_frecuencias=propia)
    assert int(preparados.loc[0, "visitas_recomendadas"]) == 2
    agenda = _plan(df, horizon_weeks=2, max_visits_day=8, matriz_frecuencias=propia, working_days=["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"])
    assert len(agenda) == 2


def test_visitas_manual_cero_y_override_al_alza():
    df = tabla(
        [
            ejemplo(nombre_comercial="EJEMPLO No Quiere", codigo="COD-EJEMPLO-0", visitas_manual=0, visitas_objetivo=9),
            ejemplo(nombre_comercial="EJEMPLO Sube", codigo="COD-EJEMPLO-5", visitas_manual=5, visitas_objetivo=1),
            ejemplo(nombre_comercial="EJEMPLO Vacio", codigo="COD-EJEMPLO-NAN", visitas_manual=np.nan, visitas_objetivo=np.nan),
            ejemplo(nombre_comercial="EJEMPLO Objetivo", codigo="COD-EJEMPLO-OBJ", visitas_manual=np.nan, visitas_objetivo=3),
            ejemplo(nombre_comercial="EJEMPLO Blanco", codigo="COD-EJEMPLO-BLANCO", visitas_manual="", visitas_objetivo=""),
        ]
    )
    original = df.copy()
    # Frecuencia 1 semana para que el hueco mínimo quepa en el horizonte.
    matriz = {("A", "A"): 1}
    preparados = preparar_clientes(df, 8, modelo="matriz", matriz_frecuencias=matriz)
    pd.testing.assert_frame_equal(df, original)
    recomendadas = dict(zip(preparados["nombre_comercial"], preparados["visitas_recomendadas"]))
    realizar = dict(zip(preparados["nombre_comercial"], preparados["visitas_a_realizar"]))
    assert set(recomendadas.values()) == {8}
    assert realizar == {
        "EJEMPLO No Quiere": 0,
        "EJEMPLO Sube": 5,
        "EJEMPLO Vacio": 8,
        "EJEMPLO Objetivo": 3,
        "EJEMPLO Blanco": 8,
    }

    agenda = generar_plan(
        df,
        freq_map=None,
        horizon_weeks=8,
        max_visits_day=8,
        prefer_routes=False,
        start_date=INICIO,
        working_days=["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"],
        modelo="matriz",
        matriz_frecuencias=matriz,
    )
    conteo = agenda.groupby("Cliente").size().to_dict()
    assert "EJEMPLO No Quiere" not in conteo
    assert conteo["EJEMPLO Sube"] == 5
    assert conteo["EJEMPLO Vacio"] == 8
    assert conteo["EJEMPLO Objetivo"] == 3
    assert conteo["EJEMPLO Blanco"] == 8


def test_visitas_objetivo_sin_columna_manual():
    df = tabla(
        [
            ejemplo(nombre_comercial="EJEMPLO Cero Objetivo", codigo="COD-EJEMPLO-CERO", visitas_objetivo=0),
            ejemplo(nombre_comercial="EJEMPLO Tres Objetivo", codigo="COD-EJEMPLO-TRES", visitas_objetivo=3),
        ]
    )
    matriz = {("A", "A"): 1}
    agenda = generar_plan(
        df,
        freq_map=None,
        horizon_weeks=4,
        max_visits_day=8,
        prefer_routes=False,
        start_date=INICIO,
        working_days=["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"],
        modelo="matriz",
        matriz_frecuencias=matriz,
    )
    assert set(agenda["Cliente"]) == {"EJEMPLO Tres Objetivo"}
    assert len(agenda) == 3


def test_solo_con_visita_manual_cero_la_agenda_queda_vacia():
    df = tabla([ejemplo(nombre_comercial="EJEMPLO No Quiere", codigo="COD-EJEMPLO-0", visitas_manual=0)])
    agenda = _plan(df, horizon_weeks=4, max_visits_day=8, working_days=["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"])
    assert agenda is not None
    assert agenda.empty


def test_p_incompleto_no_entra_en_el_plan_de_matriz():
    df = tabla([ejemplo(nombre_comercial="EJEMPLO P Incompleto", tipo="P", codigo="COD-EJEMPLO-P")])
    preparados = preparar_clientes(df, 12, modelo="matriz")
    assert preparados.loc[0, "potencial"] == ""
    assert int(preparados.loc[0, "visitas_recomendadas"]) == 0
    assert generar_plan(
        df,
        freq_map={"A": 4, "B": 6, "C": 8, "P": 10},
        horizon_weeks=12,
        max_visits_day=8,
        prefer_routes=False,
        start_date=INICIO,
        working_days=["Lunes"],
        modelo="matriz",
    ) is None
