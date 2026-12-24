"""Separación estricta, reparto uniforme, avisos y fechas en español.

Datos ficticios (marca EJEMPLO). No usa el maestro real.
"""

import re
from datetime import date
from io import BytesIO

import pandas as pd

from interfaz import (
    asegurar_refs,
    exportar_plan_excel,
    filas_mapa,
    planificar,
)
from planificador import (
    MOTIVO_HUECOS,
    MOTIVO_SEPARACION,
    como_fecha,
    etiqueta_dia_mapa,
    fechas_agenda,
    filtrar_agenda_dia,
    formatear_fecha,
    generar_plan,
    generar_plan_detallado,
    nombre_dia,
)
from util_ejemplo import DIAS, ejemplo, fechas_reales, tabla

INICIO = date(2026, 1, 5)
FECHA_ES = re.compile(r"^\d{2}/\d{2}/\d{4}$")
DIAS_VISIBLES = {
    "lunes",
    "martes",
    "miércoles",
    "jueves",
    "viernes",
    "sábado",
    "domingo",
}


def _plan(df, **extra):
    params = dict(
        freq_map=None,
        horizon_weeks=12,
        max_visits_day=8,
        prefer_routes=False,
        start_date=INICIO,
        working_days=DIAS,
        modelo="matriz",
    )
    params.update(extra)
    return generar_plan(df, **params)


def _detalle(df, **extra):
    params = dict(
        freq_map=None,
        horizon_weeks=12,
        max_visits_day=8,
        prefer_routes=False,
        start_date=INICIO,
        working_days=DIAS,
        modelo="matriz",
    )
    params.update(extra)
    return generar_plan_detallado(df, **params)


def _pares_cumplen(agenda, freq):
    pares = 0
    cumplen = 0
    minimo = float(freq) * 7
    for _, grupo in agenda.groupby("_id_interno"):
        fechas = sorted(pd.to_datetime(grupo["_fecha"]))
        for previa, siguiente in zip(fechas, fechas[1:]):
            pares += 1
            if (siguiente - previa).days + 1e-9 >= minimo:
                cumplen += 1
    return pares, cumplen


def test_separacion_al_menos_la_frecuencia_en_todos_los_pares():
    df = tabla(
        [
            ejemplo(
                nombre_comercial="EJEMPLO Freq 2",
                codigo="COD-EJEMPLO-F2",
                tipo="CA'",
            ),
            ejemplo(
                nombre_comercial="EJEMPLO Freq 4",
                codigo="COD-EJEMPLO-F4",
                tipo="AA'",
            ),
            ejemplo(
                nombre_comercial="EJEMPLO Freq 6",
                codigo="COD-EJEMPLO-F6",
                tipo="BB'",
            ),
        ]
    )
    agenda = _plan(df)
    assert agenda is not None and not agenda.empty
    freqs = {
        "EJEMPLO Freq 2": 2,
        "EJEMPLO Freq 4": 4,
        "EJEMPLO Freq 6": 6,
    }
    for nombre, freq in freqs.items():
        grupo = agenda[agenda["Cliente"] == nombre]
        pares, cumplen = _pares_cumplen(grupo, freq)
        assert pares >= 1, nombre
        assert cumplen == pares, nombre
        assert set(grupo["Frecuencia (sem.)"]) == {freq}


def test_reparto_por_todo_el_horizonte_no_amontonado_al_principio():
    df = tabla(
        [
            ejemplo(
                nombre_comercial="EJEMPLO Reparto",
                codigo="COD-EJEMPLO-REP",
                tipo="CA'",
            )
        ]
    )
    # CA' cada 2 semanas: 6 visitas en 12 semanas.
    agenda = _plan(df)
    grupo = agenda[agenda["Cliente"] == "EJEMPLO Reparto"].sort_values("_fecha")
    assert len(grupo) == 6
    fechas = list(pd.to_datetime(grupo["_fecha"]))
    horizonte_dias = (fechas[-1] - fechas[0]).days
    assert horizonte_dias >= 8 * 7
    primer_tercio = fechas[0] + (fechas[-1] - fechas[0]) / 3
    assert sum(fecha <= primer_tercio for fecha in fechas) <= 3
    assert fechas[-1] >= fechas[0] + pd.Timedelta(days=8 * 7)
    pares, cumplen = _pares_cumplen(grupo, 2)
    assert pares == 5
    assert cumplen == 5


def test_visitas_no_programadas_por_separacion_minima():
    df = tabla(
        [
            ejemplo(
                nombre_comercial="EJEMPLO Apretado",
                codigo="COD-EJEMPLO-APR",
                tipo="AA'",
                visitas_manual=8,
            )
        ]
    )
    # Frecuencia 4 semanas: en 8 semanas caben como mucho 3 visitas (0, 28 y 56).
    agenda, faltan = _detalle(
        df,
        horizon_weeks=8,
        matriz_frecuencias={("A", "A"): 4},
    )
    assert agenda is not None
    assert len(agenda) <= 3
    assert not faltan.empty
    fila = faltan.iloc[0]
    assert fila["Cliente"] == "EJEMPLO Apretado"
    assert int(fila["Visitas objetivo"]) == 8
    assert int(fila["Programadas"]) == len(agenda)
    assert int(fila["No programadas"]) == 8 - len(agenda)
    assert MOTIVO_SEPARACION in str(fila["Motivo"])
    pares, cumplen = _pares_cumplen(agenda, 4)
    assert cumplen == pares


def test_visitas_no_programadas_por_falta_de_huecos():
    df = tabla(
        [
            ejemplo(
                nombre_comercial=f"EJEMPLO Hueco {i:02d}",
                codigo=f"COD-EJEMPLO-H{i:02d}",
                tipo="AA'",
            )
            for i in range(6)
        ]
    )
    # Un solo lunes y un hueco: 5 clientes se quedan sin visita.
    agenda, faltan = _detalle(
        df,
        horizon_weeks=1,
        max_visits_day=1,
        working_days=["Lunes"],
        matriz_frecuencias={("A", "A"): 1},
    )
    assert len(agenda) == 1
    assert int(faltan["No programadas"].sum()) == 5
    assert set(faltan["Motivo"]) == {MOTIVO_HUECOS}
    assert set(faltan["Programadas"]) == {0}


def test_un_cliente_como_maximo_una_vez_al_dia():
    df = tabla(
        [
            ejemplo(
                nombre_comercial="EJEMPLO Diario",
                codigo="COD-EJEMPLO-DIA",
                tipo="CA'",
                visitas_manual=6,
            ),
            ejemplo(
                nombre_comercial="EJEMPLO Diario 2",
                codigo="COD-EJEMPLO-DIA2",
                tipo="AA'",
                visitas_manual=3,
            ),
        ]
    )
    agenda = _plan(df)
    assert not agenda.duplicated(["_fecha", "_id_interno"]).any()
    assert not agenda.duplicated(["Fecha", "Cliente"]).any()


def test_fechas_en_espanol_sin_locale():
    assert formatear_fecha(date(2026, 12, 28)) == "28/12/2026"
    assert nombre_dia(date(2026, 12, 28)) == "lunes"
    assert nombre_dia(date(2026, 12, 27)) == "domingo"
    assert etiqueta_dia_mapa(date(2026, 12, 28)) == "28/12/2026 (lunes)"
    assert como_fecha("28/12/2026") == date(2026, 12, 28)
    assert como_fecha("2026-12-28") == date(2026, 12, 28)

    df = tabla(
        [
            ejemplo(
                nombre_comercial="EJEMPLO Fecha",
                codigo="COD-EJEMPLO-FEC",
                tipo="AA'",
            )
        ]
    )
    agenda = _plan(df, horizon_weeks=4)
    assert not agenda.empty
    assert agenda["Fecha"].map(lambda valor: bool(FECHA_ES.match(str(valor)))).all()
    assert set(agenda["Día"]).issubset(DIAS_VISIBLES)
    assert list(agenda["Fecha"]) == [formatear_fecha(valor) for valor in agenda["_fecha"]]
    assert list(agenda["Día"]) == [nombre_dia(valor) for valor in agenda["_fecha"]]
    # El orden de la agenda sigue la fecha real, no el texto dd/mm/aaaa.
    reales = list(pd.to_datetime(agenda["_fecha"]))
    assert reales == sorted(reales)
    primera = agenda.iloc[0]
    assert primera["Semanas desde la anterior"] == ""
    dias = fechas_agenda(agenda)
    assert dias == sorted(dias)
    filtrada = filtrar_agenda_dia(agenda, dias[0])
    assert len(filtrada) == int((agenda["_fecha"] == pd.Timestamp(dias[0])).sum())


def test_planificar_avisa_no_programadas_y_el_excel_las_incluye():
    df = asegurar_refs(
        tabla(
            [
                ejemplo(
                    nombre_comercial="EJEMPLO Aviso",
                    codigo="COD-EJEMPLO-AVI",
                    tipo="AA'",
                    visitas_manual=8,
                    localidad="Valencia",
                )
            ]
        )
    )
    resultado = planificar(
        df,
        horizonte=8,
        max_visitas=8,
        agrupar_ruta=False,
        fecha_inicio=INICIO,
        dias=DIAS,
        matriz={("A", "A"): 4},
    )
    assert resultado["visitas_no_programadas"] >= 1
    tabla_faltan = resultado["no_programadas"]
    assert list(tabla_faltan["Cliente"]) == ["EJEMPLO Aviso"]
    assert int(tabla_faltan.iloc[0]["Visitas objetivo"]) == 8
    assert int(tabla_faltan.iloc[0]["No programadas"]) >= 1
    assert MOTIVO_SEPARACION in str(tabla_faltan.iloc[0]["Motivo"])
    assert "_id_interno" not in tabla_faltan.columns

    libro = pd.ExcelFile(
        BytesIO(
            exportar_plan_excel(
                resultado["agenda"],
                resultado["resumen"],
                resultado["faltantes"],
                resultado["no_programadas"],
            )
        )
    )
    assert "No programadas" in libro.sheet_names
    hoja = pd.read_excel(libro, sheet_name="No programadas")
    assert list(hoja["Cliente"]) == ["EJEMPLO Aviso"]
    agenda_xlsx = pd.read_excel(libro, sheet_name="Agenda")
    assert "_id_interno" not in agenda_xlsx.columns
    assert agenda_xlsx["Fecha"].map(lambda valor: bool(FECHA_ES.match(str(valor)))).all()
    assert set(agenda_xlsx["Día"]).issubset(DIAS_VISIBLES)

    mapa = filas_mapa(resultado["agenda"], resultado["agenda"].iloc[0]["_fecha"])
    assert mapa
    assert mapa[0]["Cliente"] == "EJEMPLO Aviso"


def test_semanas_desde_la_anterior_vacias_en_la_primera_visita():
    df = tabla(
        [
            ejemplo(
                nombre_comercial="EJEMPLO Semanas",
                codigo="COD-EJEMPLO-SEM",
                tipo="CA'",
            )
        ]
    )
    agenda = _plan(df)
    grupo = agenda[agenda["Cliente"] == "EJEMPLO Semanas"].sort_values("_fecha")
    assert grupo.iloc[0]["Semanas desde la anterior"] == ""
    resto = grupo.iloc[1:]
    assert not resto.empty
    for _, fila in resto.iterrows():
        assert float(fila["Semanas desde la anterior"]) + 1e-9 >= 2
    fechas = fechas_reales(grupo)
    assert list(fechas) == sorted(fechas)
