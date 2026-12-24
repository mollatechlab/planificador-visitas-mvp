"""La llamada actual de app.py sigue generando un plan. Datos ficticios (EJEMPLO)."""

import inspect
from datetime import date

import pandas as pd

from planificador import generar_plan
from util_ejemplo import DIAS, ejemplo, fechas_reales, tabla

INICIO = date(2026, 1, 5)


def test_la_firma_de_generar_plan_acepta_la_llamada_de_app():
    nombres = list(inspect.signature(generar_plan).parameters)
    assert nombres[:7] == [
        "df",
        "freq_map",
        "horizon_weeks",
        "max_visits_day",
        "prefer_routes",
        "start_date",
        "working_days",
    ]


def test_freq_map_se_mantiene_y_el_p_simple_sigue_en_la_agenda():
    """A con freq 3 no es la matriz (AA' cada 4). P simple no se descarta."""
    df = tabla(
        [
            ejemplo(nombre_comercial="EJEMPLO Actual A", codigo="COD-EJEMPLO-A", tipo="A"),
            ejemplo(nombre_comercial="EJEMPLO Potencial P", codigo="COD-EJEMPLO-P", tipo="P"),
        ]
    )
    original = df.copy()
    freq_map = {"A": 3, "B": 6, "C": 8, "P": 10}
    # Misma forma de llamada que app.py (argumentos por nombre).
    agenda = generar_plan(
        df,
        freq_map=freq_map,
        horizon_weeks=12,
        max_visits_day=8,
        prefer_routes=True,
        start_date=INICIO,
        working_days=DIAS,
    )
    pd.testing.assert_frame_equal(df, original)
    assert agenda is not None
    for columna in ["Fecha", "Día", "Código", "Cliente", "Localidad", "Ruta", "Tipo", "Observaciones"]:
        assert columna in agenda.columns

    conteo = agenda.groupby("Cliente").size().to_dict()
    # ceil(12/3) = 4. La matriz AA' daría ceil(12/4) = 3.
    assert conteo["EJEMPLO Actual A"] == 4
    # ceil(12/10) = 2. En el modelo de matriz este P se quedaría fuera.
    assert conteo["EJEMPLO Potencial P"] == 2
    assert set(agenda.loc[agenda["Cliente"] == "EJEMPLO Actual A", "Tipo"]) == {"A"}
    assert set(agenda.loc[agenda["Cliente"] == "EJEMPLO Potencial P", "Tipo"]) == {"P"}
    assert not agenda.duplicated(["Fecha", "Cliente"]).any()

    viernes = agenda[fechas_reales(agenda).dt.day_of_week == 4]
    if not viernes.empty:
        assert int(viernes.groupby("Fecha").size().max()) <= 8 // 2


def test_la_llamada_posicional_antigua_sigue_funcionando():
    df = tabla([ejemplo(nombre_comercial="EJEMPLO Posicional", codigo="COD-EJEMPLO-POS", tipo="B")])
    agenda = generar_plan(
        df,
        {"A": 4, "B": 6, "C": 8, "P": 10},
        6,
        8,
        True,
        INICIO,
        DIAS,
    )
    # ceil(6/6) = 1. Sigue siendo la frecuencia B del mapa, no la de BB' en la matriz.
    assert agenda is not None
    assert len(agenda) == 1
    assert agenda.iloc[0]["Cliente"] == "EJEMPLO Posicional"
    assert agenda.iloc[0]["Tipo"] == "B"
