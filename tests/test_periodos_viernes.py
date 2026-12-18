"""Viernes por temporada. Datos ficticios (EJEMPLO)."""

from datetime import date

import pandas as pd

from interfaz import (
    asegurar_refs,
    periodos_a_tabla,
    periodos_iguales,
    tabla_a_periodos,
)
from planificador import (
    cupo_diario,
    cupo_viernes_en_fecha,
    fecha_en_periodo,
    generar_plan,
    huecos_disponibles,
    panel_de_cuadre,
    periodos_solapados,
    periodos_viernes_defecto,
    sincronizar_periodos_viernes,
)
from util_ejemplo import DIAS, ejemplo, tabla

INICIO_INVIERNO = date(2026, 12, 19)
INICIO_VERANO = date(2026, 4, 6)
CRUCE = date(2026, 3, 16)


def _viernes(fecha, periodos, maximo=8):
    assert fecha.weekday() == 4
    return cupo_diario(fecha, maximo, periodos=periodos)


def test_defecto_invierno_a_cero_y_verano_a_la_mitad_sin_solape():
    periodos = periodos_viernes_defecto(8)
    assert [p["nombre"] for p in periodos] == ["Invierno", "Verano"]
    assert periodos[0]["visitas"] == 0
    assert periodos[0]["defecto"] == "cero"
    assert periodos[1]["visitas"] == 4
    assert periodos[1]["defecto"] == "mitad"
    assert periodos_solapados(periodos) == []
    assert fecha_en_periodo(date(2026, 10, 1), periodos[0])
    assert fecha_en_periodo(date(2027, 3, 31), periodos[0])
    assert fecha_en_periodo(date(2024, 2, 29), periodos[0])
    assert not fecha_en_periodo(date(2026, 4, 1), periodos[0])
    assert fecha_en_periodo(date(2026, 4, 1), periodos[1])
    assert fecha_en_periodo(date(2026, 9, 30), periodos[1])
    assert not fecha_en_periodo(date(2026, 10, 1), periodos[1])
    # Sin periodos, el viernes sigue a la mitad: las pruebas antiguas no cambian.
    assert cupo_diario(date(2026, 1, 9), 8) == 4
    assert cupo_diario(date(2026, 1, 5), 8, periodos=periodos) == 8


def test_cada_viernes_usa_su_periodo_y_el_hueco_de_invierno_es_384():
    periodos = periodos_viernes_defecto(8)
    assert _viernes(date(2026, 12, 25), periodos) == 0
    assert _viernes(date(2027, 1, 1), periodos) == 0
    assert _viernes(date(2027, 3, 12), periodos) == 0
    assert _viernes(date(2026, 4, 10), periodos) == 4
    assert _viernes(date(2026, 9, 25), periodos) == 4
    assert huecos_disponibles(12, 8, INICIO_INVIERNO, DIAS, periodos=periodos) == 8 * 4 * 12
    assert huecos_disponibles(12, 8, INICIO_VERANO, DIAS, periodos=periodos) == 12 * (8 * 4 + 4)
    # 16/3 y 23/3 invierno; 3/4 y 10/4 verano.
    assert huecos_disponibles(4, 8, CRUCE, DIAS, periodos=periodos) == 4 * 4 * 8 + 0 + 0 + 4 + 4


def test_sin_periodo_se_usa_la_mitad_y_el_primero_gana_si_se_solapan():
    verano = periodos_viernes_defecto(8)[1]
    assert cupo_viernes_en_fecha(date(2027, 1, 8), 8, [verano]) == 4
    todo_el_ano = {
        "id": "ano",
        "nombre": "Año",
        "dia_inicio": 1,
        "mes_inicio": 1,
        "dia_fin": 31,
        "mes_fin": 12,
        "visitas": 1,
        "defecto": "fijo",
        "valido": True,
    }
    primero_el_ano = [todo_el_ano, verano]
    primero_el_verano = [verano, todo_el_ano]
    assert periodos_solapados(primero_el_ano) == [("Año", "Verano")]
    assert cupo_viernes_en_fecha(date(2026, 7, 3), 8, primero_el_ano) == 1
    assert cupo_viernes_en_fecha(date(2026, 7, 3), 8, primero_el_verano) == 4
    assert cupo_viernes_en_fecha(date(2027, 1, 8), 8, primero_el_verano) == 1


def test_el_maximo_recalcula_la_mitad_y_no_toca_un_numero_fijado():
    periodos = periodos_viernes_defecto(8)
    subido = sincronizar_periodos_viernes(periodos, 10)
    assert subido[0]["visitas"] == 0
    assert subido[1]["visitas"] == 5
    periodos[1]["visitas"] = 6
    periodos[1]["defecto"] = "fijo"
    assert sincronizar_periodos_viernes(periodos, 10)[1]["visitas"] == 6
    assert sincronizar_periodos_viernes(periodos, 4)[1]["visitas"] == 4


def test_la_tabla_avisa_fechas_y_solapes_y_conserva_el_criterio():
    periodos = periodos_viernes_defecto(8)
    tabla = periodos_a_tabla(periodos)
    leidos, avisos = tabla_a_periodos(tabla, periodos, 8)
    assert avisos == []
    assert periodos_iguales(leidos, periodos)
    tabla.loc[tabla["nombre"] == "Verano", "visitas"] = 6
    cambiados, avisos = tabla_a_periodos(tabla, periodos, 8)
    assert avisos == []
    verano = next(p for p in cambiados if p["nombre"] == "Verano")
    assert verano["defecto"] == "fijo"
    assert verano["visitas"] == 6
    assert sincronizar_periodos_viernes(cambiados, 10)[1]["visitas"] == 6

    tabla.loc[tabla["nombre"] == "Invierno", "fin"] = "32/3"
    rotos, avisos = tabla_a_periodos(tabla, periodos, 8)
    assert any("no se aplica" in aviso for aviso in avisos)
    assert rotos[0]["valido"] is False
    assert cupo_viernes_en_fecha(date(2026, 12, 25), 8, rotos) == 4

    tabla = periodos_a_tabla(periodos)
    tabla.loc[tabla["nombre"] == "Verano", "inicio"] = "1/1"
    tabla.loc[tabla["nombre"] == "Verano", "fin"] = "31/12"
    pisados, avisos = tabla_a_periodos(tabla, periodos, 8)
    assert any("se solapan" in aviso for aviso in avisos)
    # Invierno va primero: en diciembre manda el 0. En julio solo cubre el verano.
    assert cupo_viernes_en_fecha(date(2026, 12, 25), 8, pisados) == 0
    assert cupo_viernes_en_fecha(date(2026, 7, 3), 8, pisados) == 4

    vacia = tabla.iloc[0:0]
    nueva = pd.concat(
        [
            vacia,
            pd.DataFrame(
                [{"nombre": "Puente", "inicio": "1/5", "fin": "31/5", "visitas": pd.NA, "_id": ""}]
            ),
        ],
        ignore_index=True,
    )
    anadidos, avisos = tabla_a_periodos(nueva, [], 8)
    assert avisos == []
    assert anadidos[0]["defecto"] == "mitad"
    assert anadidos[0]["visitas"] == 4
    assert tabla_a_periodos(vacia, periodos, 8) == ([], [])


def test_la_agenda_y_el_saldo_siguen_el_viernes_de_cada_fecha():
    periodos = periodos_viernes_defecto(8)
    df = tabla(
        [
            ejemplo(
                nombre_comercial=f"EJEMPLO Temporada {i:03d}",
                codigo=f"COD-EJEMPLO-T{i:03d}",
                tipo="A",
            )
            for i in range(200)
        ]
    )
    agenda = generar_plan(
        df,
        freq_map=None,
        horizon_weeks=4,
        max_visits_day=8,
        prefer_routes=False,
        start_date=CRUCE,
        working_days=DIAS,
        modelo="matriz",
        matriz_frecuencias={("A", "A"): 1},
        periodos_viernes=periodos,
    )
    conteo = agenda.groupby("Fecha").size()
    assert "2026-03-20" not in set(agenda["Fecha"])
    assert "2026-03-27" not in set(agenda["Fecha"])
    assert int(conteo["2026-04-03"]) == 4
    assert int(conteo["2026-04-10"]) == 4
    assert len(agenda) == huecos_disponibles(4, 8, CRUCE, DIAS, periodos=periodos)

    # Un solo cliente a 0 visitas: el saldo es el hueco. Invierno cabe en 384.
    cero = tabla(
        [ejemplo(nombre_comercial="EJEMPLO Cero", codigo="COD-EJEMPLO-0", visitas_manual=0)]
    )
    panel = panel_de_cuadre(
        cero,
        12,
        8,
        INICIO_INVIERNO,
        DIAS,
        modelo="matriz",
        periodos_viernes=periodos,
    )
    assert panel["por_comercial"]["EJEMPLO Norte"]["huecos"] == 384
    assert panel["por_comercial"]["EJEMPLO Norte"]["saldo"] == 384

    # Con poco hueco de invierno hay exceso; en verano, el mismo pedido cabe.
    cargados = asegurar_refs(
        tabla(
            [
                ejemplo(
                    comercial="EJEMPLO Norte",
                    nombre_comercial=f"EJEMPLO Carga {i:02d}",
                    codigo=f"COD-EJEMPLO-C{i:02d}",
                    tipo="CC'",
                    visitas_manual=20,
                )
                for i in range(20)
            ]
        )
    )
    invierno = panel_de_cuadre(
        cargados,
        1,
        8,
        date(2026, 12, 21),
        DIAS,
        modelo="matriz",
        periodos_viernes=periodos,
    )
    verano = panel_de_cuadre(
        cargados,
        1,
        8,
        date(2026, 4, 6),
        DIAS,
        modelo="matriz",
        periodos_viernes=periodos,
    )
    # Lunes a jueves 32. Invierno sin viernes: exceso 400-32. Verano suma 4.
    assert invierno["por_comercial"]["EJEMPLO Norte"]["huecos"] == 32
    assert verano["por_comercial"]["EJEMPLO Norte"]["huecos"] == 36
    assert invierno["por_comercial"]["EJEMPLO Norte"]["saldo"] == 32 - 400
    assert verano["por_comercial"]["EJEMPLO Norte"]["saldo"] == 36 - 400
    reducir_invierno = next(p for p in invierno["propuestas"] if p["tipo"] == "reducir")
    reducir_verano = next(p for p in verano["propuestas"] if p["tipo"] == "reducir")
    assert reducir_invierno["exceso"] == 400 - 32
    assert reducir_verano["exceso"] == 400 - 36
