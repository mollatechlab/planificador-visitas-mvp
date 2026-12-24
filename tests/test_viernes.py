"""El viernes trabaja a mitad de cupo. Datos ficticios (EJEMPLO)."""

from datetime import date, datetime

import pandas as pd

from planificador import cupo_diario, generar_plan, huecos_disponibles
from util_ejemplo import DIAS, ejemplo, tabla

INICIO = date(2026, 1, 5)  # lunes


def test_cupo_de_viernes_par_e_impar():
    lunes = datetime(2026, 1, 5)
    jueves = datetime(2026, 1, 8)
    viernes = datetime(2026, 1, 9)
    assert lunes.weekday() != 4
    assert viernes.weekday() == 4
    assert cupo_diario(lunes, 8) == 8
    assert cupo_diario(jueves, 8) == 8
    assert cupo_diario(viernes, 8) == 4
    assert cupo_diario(viernes, 7) == 3
    assert cupo_diario(lunes, 7) == 7
    assert cupo_diario(viernes, 1) == 0
    assert huecos_disponibles(1, 8, INICIO, DIAS) == 8 * 4 + 4
    assert huecos_disponibles(1, 7, INICIO, DIAS) == 7 * 4 + 3


def _llenar(max_visits_day, clientes):
    df = tabla(
        [
            ejemplo(
                nombre_comercial=f"EJEMPLO Cupo {i:02d}",
                codigo=f"COD-EJEMPLO-{i:02d}",
                tipo="A",
            )
            for i in range(clientes)
        ]
    )
    # freq 1 y horizonte de 1 semana: una visita por cliente, sin que el espaciado importe.
    return generar_plan(
        df,
        freq_map={"A": 1, "B": 1, "C": 1, "P": 1},
        horizon_weeks=1,
        max_visits_day=max_visits_day,
        prefer_routes=False,
        start_date=INICIO,
        working_days=DIAS,
    )


def test_el_plan_llena_el_viernes_a_la_mitad_con_maximo_par_e_impar():
    for maximo, cupo_viernes, total in ((8, 4, 36), (7, 3, 31)):
        agenda = _llenar(maximo, total)
        assert len(agenda) == total
        assert not agenda.duplicated(["Fecha", "Cliente"]).any()
        conteo = agenda.groupby("_fecha").size()
        viernes = 0
        otros = 0
        for fecha, visitas in conteo.items():
            dia = pd.Timestamp(fecha)
            if dia.weekday() == 4:
                assert int(visitas) == cupo_viernes
                viernes += 1
            else:
                assert int(visitas) == maximo
                otros += 1
        assert viernes == 1
        assert otros == 4
