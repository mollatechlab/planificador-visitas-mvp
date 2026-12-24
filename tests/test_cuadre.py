"""Cuadre de cobertura y balance de capacidad. Datos ficticios (EJEMPLO)."""

from datetime import date

import pandas as pd

from planificador import cuadrar_cobertura, generar_plan
from util_ejemplo import DIAS, ejemplo, fechas_reales, tabla

INICIO = date(2026, 1, 5)
FREQ = {"A": 4, "B": 6, "C": 8, "P": 10}


def _params(**extra):
    params = dict(
        freq_map=None,
        horizon_weeks=1,
        max_visits_day=2,
        prefer_routes=False,
        start_date=INICIO,
        working_days=DIAS,
        modelo="matriz",
        # Frecuencia 1: estos tests miden cupo y cuadre con un horizonte de
        # 1 semana, no el reparto por turnos (AA' por defecto es cada 4).
        matriz_frecuencias={("A", "A"): 1},
    )
    params.update(extra)
    return params


def _cuadre_params(**extra):
    params = _params(**extra)
    params.pop("prefer_routes", None)
    return params


def _clientes(comercial, cantidad, **extra):
    return [
        ejemplo(
            comercial=comercial,
            nombre_comercial=f"{comercial} {i:02d}",
            codigo=f"COD-{comercial}-{i:02d}",
            tipo="A",
            **extra,
        )
        for i in range(cantidad)
    ]


def _plan(df, **extra):
    return generar_plan(df, **_params(**extra))


def test_ajustado_cuando_la_demanda_llena_los_huecos():
    # Cupo 2 entre semana y 1 el viernes: 9 huecos. 9 clientes de una visita.
    df = tabla(_clientes("EJEMPLO Norte", 9))
    agenda = _plan(df)
    assert len(agenda) == 9
    conteo = agenda.groupby(fechas_reales(agenda).dt.day_of_week).size()
    assert int(conteo.loc[4]) == 1
    assert int(conteo.drop(4).max()) == 2

    cuadre = cuadrar_cobertura(df, agenda, **_cuadre_params())
    bloque = cuadre["por_comercial"]["EJEMPLO Norte"]
    assert bloque == cuadre["resumen"]
    assert bloque["cobertura"]["clientes_objetivo"] == 9
    assert bloque["cobertura"]["clientes_cubiertos"] == 9
    assert bloque["cobertura"]["visitas_objetivo"] == 9
    assert bloque["cobertura"]["visitas_planificadas"] == 9
    assert bloque["cobertura"]["cuadra"] is True
    assert bloque["cobertura"]["faltantes"] == []
    capacidad = bloque["capacidad"]
    assert capacidad["huecos_disponibles"] == 9
    assert capacidad["visitas_demandadas"] == 9
    assert capacidad["visitas_asignadas"] == 9
    assert capacidad["saldo"] == 0
    assert capacidad["porcentaje_carga"] == 100
    assert capacidad["estado"] == "Ajustado"


def test_tiempo_ocioso_cuando_sobran_huecos():
    df = tabla(_clientes("EJEMPLO Norte", 3))
    agenda = _plan(df)
    cuadre = cuadrar_cobertura(df, agenda, **_cuadre_params())
    bloque = cuadre["resumen"]
    assert bloque["cobertura"]["cuadra"] is True
    assert bloque["cobertura"]["clientes_cubiertos"] == 3
    assert bloque["capacidad"]["huecos_disponibles"] == 9
    assert bloque["capacidad"]["visitas_demandadas"] == 3
    assert bloque["capacidad"]["visitas_asignadas"] == 3
    assert bloque["capacidad"]["saldo"] == 6
    assert bloque["capacidad"]["porcentaje_carga"] == 100 * 3 / 9
    assert bloque["capacidad"]["estado"] == "Tiempo ocioso"


def test_sobreesfuerzo_detalla_quien_y_cuantas_visitas_faltan():
    df = tabla(_clientes("EJEMPLO Sur", 12))
    agenda = _plan(df)
    assert len(agenda) == 9
    cuadre = cuadrar_cobertura(df, agenda, **_cuadre_params())
    cobertura = cuadre["resumen"]["cobertura"]
    assert cobertura["clientes_objetivo"] == 12
    assert cobertura["clientes_cubiertos"] == 9
    assert cobertura["visitas_objetivo"] == 12
    assert cobertura["visitas_planificadas"] == 9
    assert cobertura["cuadra"] is False
    assert [item["nombre"] for item in cobertura["faltantes"]] == [
        "EJEMPLO Sur 09",
        "EJEMPLO Sur 10",
        "EJEMPLO Sur 11",
    ]
    for item in cobertura["faltantes"]:
        assert item["visitas_objetivo"] == 1
        assert item["visitas_planificadas"] == 0
        assert item["visitas_faltantes"] == 1
        assert item["comercial"] == "EJEMPLO Sur"
    capacidad = cuadre["resumen"]["capacidad"]
    assert capacidad["huecos_disponibles"] == 9
    assert capacidad["visitas_demandadas"] == 12
    assert capacidad["visitas_asignadas"] == 9
    assert capacidad["saldo"] == -3
    assert capacidad["porcentaje_carga"] == 100 * 12 / 9
    assert capacidad["estado"] == "Sobreesfuerzo"


def test_faltan_visitas_aunque_sobre_tiempo():
    # Un cliente no repite día. Frecuencia 1 semana = 7 días naturales:
    # lunes y martes de la misma semana no pueden llevar las dos visitas.
    # De 5 visitas pedidas cabe 1.
    df = tabla(
        [
            ejemplo(
                nombre_comercial="EJEMPLO Parcial",
                codigo="COD-EJEMPLO-PARCIAL",
                tipo="AA'",
                visitas_manual=5,
            )
        ]
    )
    ajustes = dict(
        matriz_frecuencias={("A", "A"): 1},
        max_visits_day=8,
        working_days=["Lunes", "Martes"],
    )
    agenda = _plan(df, **ajustes)
    assert len(agenda) == 1
    assert agenda["Fecha"].nunique() == 1
    assert not agenda.duplicated(["Fecha", "Cliente"]).any()
    cuadre = cuadrar_cobertura(df, agenda, **_cuadre_params(**ajustes))
    cobertura = cuadre["resumen"]["cobertura"]
    assert cobertura["cuadra"] is False
    assert cobertura["visitas_objetivo"] == 5
    assert cobertura["visitas_planificadas"] == 1
    assert len(cobertura["faltantes"]) == 1
    falta = cobertura["faltantes"][0]
    assert falta["nombre"] == "EJEMPLO Parcial"
    assert falta["codigo"] == "COD-EJEMPLO-PARCIAL"
    assert falta["visitas_objetivo"] == 5
    assert falta["visitas_planificadas"] == 1
    assert falta["visitas_faltantes"] == 4
    capacidad = cuadre["resumen"]["capacidad"]
    assert capacidad["huecos_disponibles"] == 16
    assert capacidad["estado"] == "Tiempo ocioso"
    assert capacidad["saldo"] == 11


def test_resumen_global_suma_los_comerciales():
    df = tabla(_clientes("EJEMPLO Norte", 3) + _clientes("EJEMPLO Sur", 12))
    partes = []
    for comercial in ("EJEMPLO Norte", "EJEMPLO Sur"):
        partes.append(_plan(df[df["comercial"] == comercial]))
    agenda = pd.concat(partes, ignore_index=True)
    cuadre = cuadrar_cobertura(df, agenda, **_cuadre_params())

    norte = cuadre["por_comercial"]["EJEMPLO Norte"]
    sur = cuadre["por_comercial"]["EJEMPLO Sur"]
    assert norte["cobertura"]["cuadra"] is True
    assert norte["capacidad"]["estado"] == "Tiempo ocioso"
    assert norte["capacidad"]["saldo"] == 6
    assert sur["cobertura"]["cuadra"] is False
    assert sur["capacidad"]["estado"] == "Sobreesfuerzo"
    assert [item["nombre"] for item in sur["cobertura"]["faltantes"]] == [
        "EJEMPLO Sur 09",
        "EJEMPLO Sur 10",
        "EJEMPLO Sur 11",
    ]

    resumen = cuadre["resumen"]
    assert resumen["cobertura"]["clientes_objetivo"] == 15
    assert resumen["cobertura"]["clientes_cubiertos"] == 12
    assert resumen["cobertura"]["visitas_objetivo"] == 15
    assert resumen["cobertura"]["visitas_planificadas"] == 12
    assert resumen["cobertura"]["cuadra"] is False
    assert [item["nombre"] for item in resumen["cobertura"]["faltantes"]] == [
        "EJEMPLO Sur 09",
        "EJEMPLO Sur 10",
        "EJEMPLO Sur 11",
    ]
    assert resumen["capacidad"]["huecos_disponibles"] == 18
    assert resumen["capacidad"]["visitas_demandadas"] == 15
    assert resumen["capacidad"]["visitas_asignadas"] == 12
    assert resumen["capacidad"]["saldo"] == 3
    assert resumen["capacidad"]["estado"] == "Tiempo ocioso"


def test_manual_cero_no_es_objetivo_y_el_p_incompleto_tampoco():
    df = tabla(
        [
            ejemplo(nombre_comercial="EJEMPLO No Visitar", codigo="COD-EJEMPLO-0", visitas_manual=0),
            ejemplo(nombre_comercial="EJEMPLO P Suelto", codigo="COD-EJEMPLO-P", tipo="P"),
            ejemplo(nombre_comercial="EJEMPLO Si", codigo="COD-EJEMPLO-SI", tipo="A"),
        ]
    )
    agenda = _plan(df)
    cuadre = cuadrar_cobertura(df, agenda, **_cuadre_params())
    cobertura = cuadre["resumen"]["cobertura"]
    assert set(agenda["Cliente"]) == {"EJEMPLO Si"}
    assert cobertura["clientes_objetivo"] == 1
    assert cobertura["clientes_cubiertos"] == 1
    assert cobertura["cuadra"] is True
    assert cobertura["faltantes"] == []


def test_cuadre_no_modifica_la_tabla():
    df = tabla(_clientes("EJEMPLO Norte", 2))
    original = df.copy()
    agenda = _plan(df)
    cuadrar_cobertura(df, agenda, **_cuadre_params())
    pd.testing.assert_frame_equal(df, original)
    # La llamada antigua, con freq_map, también cuadra cuando cabe.
    legado = generar_plan(
        df,
        freq_map=FREQ,
        horizon_weeks=4,
        max_visits_day=8,
        prefer_routes=True,
        start_date=INICIO,
        working_days=DIAS,
    )
    cuadre = cuadrar_cobertura(
        df,
        legado,
        horizon_weeks=4,
        max_visits_day=8,
        start_date=INICIO,
        working_days=DIAS,
        freq_map=FREQ,
    )
    assert cuadre["resumen"]["cobertura"]["cuadra"] is True
    assert cuadre["resumen"]["cobertura"]["visitas_objetivo"] == 2
