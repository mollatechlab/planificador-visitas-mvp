"""Rutas vecinas por comercial y día. Datos ficticios (EJEMPLO)."""

from datetime import date

import pandas as pd

from planificador import (
    MOTIVO_HUECOS,
    MOTIVO_RUTA,
    MOTIVO_SEPARACION,
    _numero_ruta,
    cupo_diario,
    dias_del_horizonte,
    generar_plan_detallado,
    periodos_viernes_defecto,
)
from util_ejemplo import DIAS, ejemplo, fechas_reales, tabla

INICIO = date(2026, 12, 25)
HORIZONTE = 12
MAX_VISITAS = 8


def _detalle(df, **extra):
    params = dict(
        freq_map=None,
        horizon_weeks=HORIZONTE,
        max_visits_day=MAX_VISITAS,
        prefer_routes=True,
        start_date=INICIO,
        working_days=DIAS,
        modelo="matriz",
        periodos_viernes=periodos_viernes_defecto(MAX_VISITAS),
    )
    params.update(extra)
    return generar_plan_detallado(df, **params)


def _cliente(indice, ruta, tipo="AA'", **extra):
    return ejemplo(
        nombre_comercial=f"EJEMPLO Ruta {indice:02d}",
        codigo=f"COD-EJEMPLO-R{indice:02d}",
        tipo=tipo,
        ruta=ruta,
        **extra,
    )


def _numeros_del_dia(grupo):
    return sorted(
        {
            numero
            for numero in (_numero_ruta(valor) for valor in grupo["Ruta"])
            if numero is not None
        }
    )


def _assert_regla_rutas(agenda):
    if agenda is None or agenda.empty:
        return
    clave = ["Fecha"]
    if "Comercial" in agenda.columns:
        clave = ["Comercial", "Fecha"]
    for _, grupo in agenda.groupby(clave):
        numeros = _numeros_del_dia(grupo)
        assert len(numeros) <= 2
        if len(numeros) == 2:
            assert abs(numeros[0] - numeros[1]) == 1


def _assert_invariantes(agenda, inicio, horizonte, dias, max_visitas, periodos):
    assert agenda is not None
    if agenda.empty:
        return
    fechas = [pd.Timestamp(fecha).date() for fecha in fechas_reales(agenda)]
    horizonte_dias = {
        pd.Timestamp(dia).date() for dia in dias_del_horizonte(horizonte, inicio, dias)
    }
    laborables = {0, 1, 2, 3, 4}
    assert min(fechas) >= inicio
    assert set(fechas) <= horizonte_dias
    assert all(fecha.weekday() in laborables for fecha in fechas)

    por_fecha = agenda.groupby("Fecha").size()
    for fecha_txt, cuenta in por_fecha.items():
        fecha = pd.to_datetime(fecha_txt, dayfirst=True).date()
        assert int(cuenta) <= cupo_diario(fecha, max_visitas, periodos=periodos)

    duplicados = pd.DataFrame(
        {"id": agenda["_id_interno"], "fecha": fechas_reales(agenda)}
    )
    assert not duplicados.duplicated(["id", "fecha"]).any()

    for _, grupo in agenda.groupby("_id_interno"):
        visitas = sorted(pd.to_datetime(grupo["_fecha"]))
        freq = float(grupo["Frecuencia (sem.)"].iloc[0])
        minimo = freq * 7
        for previa, siguiente in zip(visitas, visitas[1:]):
            assert (siguiente - previa).days + 1e-9 >= minimo

    _assert_regla_rutas(agenda)


def test_numero_ruta_lee_entero_prefijo_y_desconoce_el_resto():
    assert _numero_ruta("3") == 3
    assert _numero_ruta(3) == 3
    assert _numero_ruta(3.0) == 3
    assert _numero_ruta("RUTA 3") == 3
    assert _numero_ruta("ruta 11") == 11
    assert _numero_ruta("") is None
    assert _numero_ruta(None) is None
    assert _numero_ruta("RUTA V.") is None
    assert _numero_ruta("RUTA-EJEMPLO") is None


def test_cada_dia_como_mucho_dos_rutas_vecinas():
    df = tabla(
        [_cliente(i, str((i % 6) + 1), tipo="CA'") for i in range(18)]
        + [_cliente(50 + i, f"RUTA {(i % 4) + 1}", tipo="BA'") for i in range(8)]
        + [_cliente(80, "", tipo="AA'"), _cliente(81, "RUTA V.", tipo="AA'")]
    )
    agenda, _faltan = _detalle(df)
    _assert_invariantes(
        agenda,
        INICIO,
        HORIZONTE,
        DIAS,
        MAX_VISITAS,
        periodos_viernes_defecto(MAX_VISITAS),
    )
    assert not agenda.empty


def test_rutas_lejanas_no_comparten_el_mismo_dia():
    df = tabla(
        [
            _cliente(1, "3", tipo="CA'", visitas_manual=4),
            _cliente(2, "11", tipo="CA'", visitas_manual=4),
            _cliente(3, "RUTA 3", tipo="CA'", visitas_manual=4),
            _cliente(4, "RUTA 11", tipo="CA'", visitas_manual=4),
        ]
    )
    agenda, _faltan = _detalle(df, horizon_weeks=8)
    _assert_regla_rutas(agenda)
    for _, grupo in agenda.groupby("Fecha"):
        numeros = set(_numeros_del_dia(grupo))
        assert not ({3, 11} <= numeros)


def test_rutas_vecinas_si_pueden_compartir_dia():
    df = tabla(
        [
            _cliente(i, "2" if i < 4 else "3", tipo="AA'", visitas_manual=1)
            for i in range(8)
        ]
    )
    agenda, faltan = _detalle(
        df,
        horizon_weeks=1,
        max_visits_day=8,
        working_days=["Lunes"],
        matriz_frecuencias={("A", "A"): 1},
        periodos_viernes=None,
    )
    assert len(agenda) == 8
    assert faltan.empty
    assert _numeros_del_dia(agenda) == [2, 3]


def test_tres_rutas_el_mismo_dia_no_caben_aunque_haya_hueco():
    df = tabla(
        [
            _cliente(1, "2", tipo="AA'", visitas_manual=1),
            _cliente(2, "3", tipo="AA'", visitas_manual=1),
            _cliente(3, "4", tipo="AA'", visitas_manual=1),
        ]
    )
    agenda, faltan = _detalle(
        df,
        horizon_weeks=1,
        max_visits_day=8,
        working_days=["Lunes"],
        matriz_frecuencias={("A", "A"): 1},
        periodos_viernes=None,
    )
    _assert_regla_rutas(agenda)
    assert len(agenda) == 2
    assert int(faltan["No programadas"].sum()) == 1
    assert MOTIVO_RUTA in set(faltan["Motivo"])


def test_ruta_vacia_o_desconocida_no_cuenta_como_ruta():
    df = tabla(
        [
            _cliente(1, "5", tipo="AA'", visitas_manual=1),
            _cliente(2, "6", tipo="AA'", visitas_manual=1),
            _cliente(3, "", tipo="AA'", visitas_manual=1),
            _cliente(4, "RUTA-EJEMPLO", tipo="AA'", visitas_manual=1),
        ]
    )
    agenda, faltan = _detalle(
        df,
        horizon_weeks=1,
        max_visits_day=8,
        working_days=["Lunes"],
        matriz_frecuencias={("A", "A"): 1},
        periodos_viernes=None,
    )
    assert len(agenda) == 4
    assert faltan.empty
    _assert_regla_rutas(agenda)
    assert _numeros_del_dia(agenda) == [5, 6]


def test_la_regla_vale_aunque_no_se_agrupe_por_ruta():
    df = tabla(
        [
            _cliente(1, "3", tipo="CA'", visitas_manual=3),
            _cliente(2, "11", tipo="CA'", visitas_manual=3),
        ]
    )
    agenda, _faltan = _detalle(df, prefer_routes=False, horizon_weeks=8)
    _assert_regla_rutas(agenda)


def test_si_la_ventana_no_cabe_se_usa_otro_dia_del_horizonte():
    df = tabla(
        [
            _cliente(1, "2", tipo="AA'", visitas_manual=1),
            _cliente(2, "3", tipo="AA'", visitas_manual=1),
            _cliente(3, "4", tipo="AA'", visitas_manual=1),
        ]
    )
    agenda, faltan = _detalle(
        df,
        horizon_weeks=2,
        max_visits_day=8,
        working_days=["Lunes"],
        matriz_frecuencias={("A", "A"): 1},
        periodos_viernes=None,
    )
    assert faltan.empty
    assert len(agenda) == 3
    _assert_regla_rutas(agenda)
    por_fecha = {
        fecha: _numeros_del_dia(grupo) for fecha, grupo in agenda.groupby("Fecha")
    }
    assert len(por_fecha) == 2
    assert [2, 3] in por_fecha.values()
    assert [4] in por_fecha.values()


def test_motivo_separacion_si_el_hueco_no_respeta_la_frecuencia():
    df = tabla(
        [
            _cliente(1, "3", tipo="AA'", visitas_manual=3),
        ]
    )
    agenda, faltan = _detalle(
        df,
        horizon_weeks=8,
        matriz_frecuencias={("A", "A"): 4},
    )
    assert not faltan.empty
    assert MOTIVO_SEPARACION in str(faltan.iloc[0]["Motivo"])
    assert MOTIVO_RUTA not in str(faltan.iloc[0]["Motivo"])
    pares = 0
    grupo = agenda[agenda["Cliente"] == "EJEMPLO Ruta 01"].sort_values("_fecha")
    fechas = list(pd.to_datetime(grupo["_fecha"]))
    for previa, siguiente in zip(fechas, fechas[1:]):
        pares += 1
        assert (siguiente - previa).days + 1e-9 >= 28
    assert pares >= 1


def test_invariantes_con_cupo_viernes_y_prioridad():
    df = tabla(
        [_cliente(i, str((i % 5) + 2), tipo="CA'") for i in range(10)]
        + [_cliente(20 + i, str((i % 3) + 8), tipo="CC'") for i in range(6)]
    )
    agenda, faltan = _detalle(df)
    _assert_invariantes(
        agenda,
        INICIO,
        HORIZONTE,
        DIAS,
        MAX_VISITAS,
        periodos_viernes_defecto(MAX_VISITAS),
    )
    viernes = agenda[fechas_reales(agenda).dt.day_of_week == 4]
    assert viernes.empty
    if not faltan.empty:
        motivos = set()
        for texto in faltan["Motivo"]:
            motivos.update(parte.strip() for parte in str(texto).split(";"))
        assert motivos <= {MOTIVO_SEPARACION, MOTIVO_HUECOS, MOTIVO_RUTA}
