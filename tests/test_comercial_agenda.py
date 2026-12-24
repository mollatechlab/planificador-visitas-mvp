"""Agenda combinada con columna Comercial. Datos ficticios (EJEMPLO)."""

from datetime import date
from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest

from interfaz import (
    asegurar_refs,
    columnas_orden_dia,
    exportar_plan_excel,
    planificar,
    promedio_visitas_por_comercial,
    texto_caption_mapa,
)
from planificador import (
    COLUMNAS_AGENDA,
    cupo_diario,
    dias_del_horizonte,
    periodos_viernes_defecto,
)
from util_ejemplo import DIAS, ejemplo, fechas_reales, tabla

INICIO = date(2026, 12, 25)
INICIO_VERANO = date(2026, 4, 6)
NORTE = "EJEMPLO Norte"
SUR = "EJEMPLO Sur"
MAX_VISITAS = 8
HORIZONTE = 12


def _filas(*filas):
    return asegurar_refs(tabla(list(filas)))


def _dos_comerciales(n_por_comercial=10, tipo="CA'", visitas_manual=None):
    filas = []
    for comercial, prefijo in ((NORTE, "N"), (SUR, "S")):
        for i in range(n_por_comercial):
            extra = {}
            if visitas_manual is not None:
                extra["visitas_manual"] = visitas_manual
            filas.append(
                ejemplo(
                    comercial=comercial,
                    nombre_comercial=f"EJEMPLO {prefijo} {i:02d}",
                    codigo=f"COD-EJEMPLO-{prefijo}{i:02d}",
                    tipo=tipo,
                    **extra,
                )
            )
    return _filas(*filas)


def _plan_todos(df, **extra):
    params = dict(
        comercial="Todos",
        horizonte=HORIZONTE,
        max_visitas=MAX_VISITAS,
        fecha_inicio=INICIO,
        dias=DIAS,
        periodos_viernes=periodos_viernes_defecto(MAX_VISITAS),
    )
    params.update(extra)
    return planificar(df, **params)


def _assert_invariantes(agenda, inicio, horizonte, dias, max_visitas, periodos):
    assert agenda is not None and not agenda.empty
    fechas = [pd.Timestamp(fecha).date() for fecha in fechas_reales(agenda)]
    horizonte_dias = {pd.Timestamp(dia).date() for dia in dias_del_horizonte(horizonte, inicio, dias)}
    nombres_dia = {
        "Lunes": 0,
        "Martes": 1,
        "Miércoles": 2,
        "Jueves": 3,
        "Viernes": 4,
        "Sábado": 5,
        "Domingo": 6,
    }
    laborables = {nombres_dia[nombre] for nombre in dias}

    assert min(fechas) >= inicio
    assert max(fechas) <= max(horizonte_dias)
    assert set(fechas) <= horizonte_dias
    assert all(fecha.weekday() in laborables for fecha in fechas)

    por_comercial_fecha = agenda.groupby(["Comercial", "Fecha"]).size()
    assert int(por_comercial_fecha.max()) <= max_visitas

    ids = agenda["_id_interno"] if "_id_interno" in agenda.columns else agenda["Cliente"]
    duplicados = pd.DataFrame({"id": ids, "fecha": fechas_reales(agenda)})
    assert not duplicados.duplicated(["id", "fecha"]).any()

    if "_id_interno" in agenda.columns:
        grupos = agenda.groupby("_id_interno")
    else:
        grupos = agenda.groupby("Cliente")
    for _, grupo in grupos:
        visitas = sorted(
            pd.to_datetime(
                grupo["_fecha"] if "_fecha" in grupo.columns else grupo["Fecha"],
                dayfirst=True,
            )
        )
        freq = float(grupo["Frecuencia (sem.)"].iloc[0])
        minimo = freq * 7
        for previa, siguiente in zip(visitas, visitas[1:]):
            assert (siguiente - previa).days + 1e-9 >= minimo

    if periodos is not None:
        for (comercial, fecha_txt), cuenta in por_comercial_fecha.items():
            fecha = pd.to_datetime(fecha_txt, dayfirst=True).date()
            assert int(cuenta) <= cupo_diario(fecha, max_visitas, periodos=periodos), (
                comercial,
                fecha_txt,
                int(cuenta),
            )


def test_columnas_agenda_incluye_comercial_tras_el_dia():
    assert COLUMNAS_AGENDA[0] == "Fecha"
    assert COLUMNAS_AGENDA[1] == "Día"
    assert COLUMNAS_AGENDA[2] == "Comercial"


def test_agenda_con_todos_trae_comercial_y_respeta_el_cupo_por_comercial():
    df = _dos_comerciales(n_por_comercial=12, tipo="CA'")
    resultado = _plan_todos(df)
    agenda = resultado["agenda"]
    assert "Comercial" in agenda.columns
    assert set(agenda["Comercial"]) == {NORTE, SUR}
    assert list(agenda.columns[:3]) == ["Fecha", "Día", "Comercial"]
    visibles = [columna for columna in agenda.columns if not str(columna).startswith("_")]
    assert "Comercial" in visibles
    _assert_invariantes(
        agenda,
        INICIO,
        HORIZONTE,
        DIAS,
        MAX_VISITAS,
        periodos_viernes_defecto(MAX_VISITAS),
    )
    por_fecha = agenda.groupby("Fecha").size()
    assert int(por_fecha.max()) <= MAX_VISITAS * 2
    por_comercial = agenda.groupby(["Comercial", "Fecha"]).size()
    assert int(por_comercial.max()) <= MAX_VISITAS


def test_viernes_de_temporada_no_superan_el_cupo_de_cada_comercial():
    df = _dos_comerciales(n_por_comercial=12, tipo="CA'", visitas_manual=6)
    periodos = periodos_viernes_defecto(MAX_VISITAS)

    invierno = _plan_todos(df, fecha_inicio=INICIO, periodos_viernes=periodos)
    agenda_invierno = invierno["agenda"]
    viernes_invierno = agenda_invierno[fechas_reales(agenda_invierno).dt.day_of_week == 4]
    assert viernes_invierno.empty
    _assert_invariantes(agenda_invierno, INICIO, HORIZONTE, DIAS, MAX_VISITAS, periodos)

    verano = _plan_todos(df, fecha_inicio=INICIO_VERANO, periodos_viernes=periodos)
    agenda_verano = verano["agenda"]
    viernes_verano = agenda_verano[fechas_reales(agenda_verano).dt.day_of_week == 4]
    if not viernes_verano.empty:
        por_comercial = viernes_verano.groupby(["Comercial", "Fecha"]).size()
        assert int(por_comercial.max()) <= MAX_VISITAS // 2
    _assert_invariantes(agenda_verano, INICIO_VERANO, HORIZONTE, DIAS, MAX_VISITAS, periodos)


def test_promedio_y_caption_se_desglosan_por_comercial():
    df = _dos_comerciales(n_por_comercial=10, tipo="CA'")
    agenda = _plan_todos(df)["agenda"]
    promedios = promedio_visitas_por_comercial(agenda)
    assert promedios["varios"] is True
    assert set(promedios["por_comercial"]) == {NORTE, SUR}
    assert all(valor <= MAX_VISITAS + 1e-9 for valor in promedios["por_comercial"].values())
    combinado = len(agenda) / max(agenda["Fecha"].nunique(), 1)
    assert combinado > max(promedios["por_comercial"].values())

    fecha = pd.to_datetime(agenda["_fecha"].iloc[0]).date()
    texto = texto_caption_mapa(agenda, fecha, 0)
    assert NORTE in texto and SUR in texto
    assert "visitas (" in texto
    assert columnas_orden_dia(agenda)[0] == "Comercial"

    libro = pd.ExcelFile(
        BytesIO(
            exportar_plan_excel(
                agenda,
                _plan_todos(df)["resumen"],
                _plan_todos(df)["faltantes"],
            )
        )
    )
    agenda_xlsx = pd.read_excel(libro, sheet_name="Agenda")
    assert "Comercial" in agenda_xlsx.columns
    assert set(agenda_xlsx["Comercial"]) == {NORTE, SUR}


def test_un_solo_comercial_tambien_lleva_la_columna():
    df = _filas(
        ejemplo(
            comercial=NORTE,
            nombre_comercial="EJEMPLO Unico Norte",
            codigo="COD-EJEMPLO-UN",
            tipo="A",
        )
    )
    agenda = planificar(
        df,
        comercial=NORTE,
        horizonte=4,
        max_visitas=8,
        fecha_inicio=date(2026, 1, 5),
        dias=DIAS,
    )["agenda"]
    assert "Comercial" in agenda.columns
    assert set(agenda["Comercial"]) == {NORTE}
    promedios = promedio_visitas_por_comercial(agenda)
    assert promedios["varios"] is False


def test_apptest_cambiar_comercial_oculta_el_plan(tmp_path, monkeypatch):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    csv_path = tmp_path / "clientes_ejemplo_dos.csv"
    filas = [
        "comercial,codigo,nombre_comercial,localidad,ruta,tipo,observaciones,visitable"
    ]
    for comercial, prefijo in ((NORTE, "N"), (SUR, "S")):
        for i in range(6):
            filas.append(
                f"{comercial},COD-EJEMPLO-{prefijo}{i:02d},EJEMPLO {prefijo} {i:02d},"
                "EJEMPLOVILLE,RUTA-EJEMPLO,CA',DATOS FICTICIOS,True"
            )
    csv_path.write_text("\n".join(filas) + "\n", encoding="utf-8")
    monkeypatch.setenv("PLANIFICADOR_CSV", str(csv_path))

    app = Path(__file__).resolve().parents[1] / "app.py"
    at = AppTest.from_file(app, default_timeout=90)
    at.session_state["password_correct"] = True
    at.run()
    assert not at.exception, at.exception
    assert at.selectbox(key="comercial_sel").value == "Todos"

    at.button(key="generar").click().run()
    assert not at.exception, at.exception
    assert at.session_state["plan_generated"] is True
    assert at.session_state["plan_comercial"] == "Todos"
    subtitulos = " ".join(elemento.value for elemento in at.subheader)
    assert "Agenda de Visitas" in subtitulos
    agendas = [
        marco.value
        for marco in at.dataframe
        if {"Fecha", "Día", "Comercial", "Cliente"} <= set(getattr(marco.value, "columns", []))
    ]
    assert agendas
    assert set(agendas[0]["Comercial"]) == {NORTE, SUR}

    at.selectbox(key="comercial_sel").set_value(NORTE).run()
    assert not at.exception, at.exception
    subtitulos = " ".join(elemento.value for elemento in at.subheader)
    assert "Agenda de Visitas" not in subtitulos
    assert "Cuadre por comercial" not in subtitulos
    infos = " ".join(elemento.value for elemento in at.info)
    assert "Has cambiado de comercial" in infos
    assert "Generar Plan de Visitas" in infos
    assert at.session_state["plan_comercial"] == "Todos"
