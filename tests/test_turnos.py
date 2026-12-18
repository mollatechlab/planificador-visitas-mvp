"""Reparto por turnos cuando la frecuencia supera el horizonte.

Datos ficticios (marca EJEMPLO). No usa el maestro real.
"""

from datetime import date, timedelta

import pandas as pd

from interfaz import (
    COLUMNAS_CALCULADAS,
    COLUMNAS_SOLO_LECTURA,
    configuracion_columnas,
    exportar_maestro_csv,
    vista_editor,
)
from planificador import (
    TURNO_ESTE,
    TURNO_SIGUIENTE,
    clave_de_turno,
    cuadrar_cobertura,
    entra_en_ciclo,
    generar_plan,
    le_toca_turno,
    preparar_clientes,
    semana_de_inicio,
)
from util_ejemplo import DIAS, ejemplo, tabla

INICIO = date(2026, 1, 5)  # lunes


def _grupo(cantidad, tipo, prefijo):
    return tabla(
        [
            ejemplo(
                nombre_comercial=f"EJEMPLO Turno {i:04d}",
                codigo=f"{prefijo}-{i:04d}",
                tipo=tipo,
            )
            for i in range(cantidad)
        ]
    )


def _preparar(df, horizonte, frecuencia, par, inicio=INICIO):
    return preparar_clientes(
        df,
        horizonte,
        modelo="matriz",
        matriz_frecuencias={par: frecuencia},
        start_date=inicio,
    )


def test_la_proporcion_se_acerca_a_horizonte_entre_frecuencia():
    # 400 clientes EJEMPLO. 16 semanas es AC'; 14 semanas es BC'.
    for frecuencia, horizonte, tipo, par in (
        (16, 12, "AC'", ("A", "C")),
        (14, 12, "BC'", ("B", "C")),
    ):
        df = _grupo(400, tipo, f"COD-EJEMPLO-P{frecuencia}")
        prep = _preparar(df, horizonte, frecuencia, par)
        entradas = int((prep["turno"] == TURNO_ESTE).sum())
        fuera = int((prep["turno"] == TURNO_SIGUIENTE).sum())
        assert entradas + fuera == len(prep)
        assert abs(entradas / len(prep) - horizonte / frecuencia) <= 0.05
        assert set(prep.loc[prep["turno"] == TURNO_ESTE, "visitas_recomendadas"]) == {1}
        assert set(prep.loc[prep["turno"] == TURNO_SIGUIENTE, "visitas_recomendadas"]) == {0}
        assert set(prep.loc[prep["turno"] == TURNO_SIGUIENTE, "visitas_a_realizar"]) == {0}


def test_el_reparto_es_determinista_y_no_depende_del_orden():
    df = _grupo(50, "AC'", "COD-EJEMPLO-DET")
    primera = _preparar(df, 12, 16, ("A", "C"))
    segunda = _preparar(df, 12, 16, ("A", "C"))
    assert list(primera["turno"]) == list(segunda["turno"])
    assert list(primera["visitas_recomendadas"]) == list(segunda["visitas_recomendadas"])

    reorden = df.iloc[::-1].reset_index(drop=True)
    tercera = _preparar(reorden, 12, 16, ("A", "C"))
    assert dict(zip(primera["codigo"], primera["turno"])) == dict(zip(tercera["codigo"], tercera["turno"]))


def test_la_recomendacion_sigue_a_la_clave_de_turno():
    df = _grupo(25, "AC'", "COD-EJEMPLO-CLAVE")
    prep = _preparar(df, 12, 16, ("A", "C"))
    for indice, row in df.iterrows():
        clave = clave_de_turno(row["codigo"], row["nombre_comercial"], indice)
        entra = le_toca_turno(clave, 16, 12, INICIO)
        assert int(prep.loc[indice, "visitas_recomendadas"]) == (1 if entra else 0)
        assert prep.loc[indice, "turno"] == (TURNO_ESTE if entra else TURNO_SIGUIENTE)


def test_sin_codigo_el_turno_sale_del_nombre_y_el_codigo_igual_comparte_turno():
    df = tabla(
        [
            ejemplo(codigo=None, nombre_comercial="EJEMPLO Sin Codigo Alfa", tipo="AC'"),
            ejemplo(codigo="", nombre_comercial="EJEMPLO Sin Codigo Beta", tipo="AC'"),
            ejemplo(codigo="COD-EJEMPLO-MISMO", nombre_comercial="EJEMPLO Nombre A", tipo="AC'"),
            ejemplo(codigo="COD-EJEMPLO-MISMO", nombre_comercial="EJEMPLO Nombre B", tipo="AC'"),
        ]
    )
    prep = _preparar(df, 12, 16, ("A", "C"))
    for indice, row in df.iterrows():
        clave = clave_de_turno(row["codigo"], row["nombre_comercial"], indice)
        entra = le_toca_turno(clave, 16, 12, INICIO)
        assert int(prep.loc[indice, "visitas_recomendadas"]) == (1 if entra else 0)
    assert prep.loc[2, "turno"] == prep.loc[3, "turno"]
    assert int(prep.loc[2, "visitas_recomendadas"]) == int(prep.loc[3, "visitas_recomendadas"])


def test_el_plan_siguiente_recoge_a_quien_quedo_fuera():
    df = _grupo(200, "AC'", "COD-EJEMPLO-ROT")
    ahora = _preparar(df, 12, 16, ("A", "C"), INICIO)
    luego = _preparar(df, 12, 16, ("A", "C"), INICIO + timedelta(weeks=12))
    fuera = ahora["turno"] == TURNO_SIGUIENTE
    assert int(fuera.sum()) > 0
    assert (luego.loc[fuera, "turno"] == TURNO_ESTE).all()
    assert (luego.loc[fuera, "visitas_recomendadas"] == 1).all()
    assert not ahora["turno"].equals(luego["turno"])
    # Quien entra en el segundo y no en el primero estaba fuera en el primero.
    nuevos = (luego["turno"] == TURNO_ESTE) & (ahora["turno"] == TURNO_SIGUIENTE)
    assert int(nuevos.sum()) == int(fuera.sum())


def test_entra_en_ciclo_rota_la_ventana_y_respeta_la_proporcion():
    ciclo, horizonte = 16, 12
    for semana in range(48):
        entradas = [entra_en_ciclo(fase, semana, ciclo, horizonte) for fase in range(ciclo)]
        assert sum(entradas) == horizonte
        for fase, entra in enumerate(entradas):
            siguiente = entra_en_ciclo(fase, semana + horizonte, ciclo, horizonte)
            if not entra:
                assert siguiente

    # Ciclo más largo que dos horizontes: parte del resto espera otro plan.
    ciclo_largo, horizonte_corto = 30, 12
    fuera = [fase for fase in range(ciclo_largo) if not entra_en_ciclo(fase, 0, ciclo_largo, horizonte_corto)]
    entran_luego = [
        fase for fase in fuera if entra_en_ciclo(fase, horizonte_corto, ciclo_largo, horizonte_corto)
    ]
    assert entran_luego
    assert len(entran_luego) < len(fuera)

    # Si el ciclo cabe en el horizonte, entran todas las fases.
    assert all(entra_en_ciclo(fase, 3, 4, 12) for fase in range(4))


def test_semana_de_inicio_avanza_de_lunes_a_lunes():
    assert semana_de_inicio(date(2000, 1, 3)) == 0
    assert semana_de_inicio(date(2000, 1, 9)) == 0
    assert semana_de_inicio(date(2000, 1, 10)) == 1
    assert semana_de_inicio(INICIO + timedelta(weeks=12)) == semana_de_inicio(INICIO) + 12
    assert semana_de_inicio(INICIO) == semana_de_inicio(INICIO + timedelta(days=6))


def test_frecuencia_que_cabe_en_el_horizonte_no_cambia():
    casos = [(2, 12, 6), (3, 12, 4), (4, 12, 3), (5, 12, 3), (6, 12, 2), (12, 12, 1)]
    for frecuencia, horizonte, visitas in casos:
        df = tabla(
            [
                ejemplo(
                    nombre_comercial=f"EJEMPLO Frecuencia {frecuencia}",
                    codigo=f"COD-EJEMPLO-F{frecuencia}",
                    tipo="AA'",
                )
            ]
        )
        prep = _preparar(df, horizonte, frecuencia, ("A", "A"))
        assert int(prep.loc[0, "freq_semanas"]) == frecuencia
        assert int(prep.loc[0, "visitas_recomendadas"]) == visitas
        assert int(prep.loc[0, "visitas_a_realizar"]) == visitas
        assert prep.loc[0, "turno"] == ""


def test_visitas_manual_mandan_sobre_el_turno():
    df = _grupo(40, "AC'", "COD-EJEMPLO-MAN")
    prep = _preparar(df, 12, 16, ("A", "C"))
    fuera = prep.index[prep["turno"] == TURNO_SIGUIENTE]
    dentro = prep.index[prep["turno"] == TURNO_ESTE]
    assert len(fuera) and len(dentro)
    i_fuera = int(fuera[0])
    i_dentro = int(dentro[0])
    df = df.copy()
    df.loc[i_fuera, "visitas_manual"] = 1
    df.loc[i_dentro, "visitas_manual"] = 0

    prep2 = _preparar(df, 12, 16, ("A", "C"))
    assert int(prep2.loc[i_fuera, "visitas_recomendadas"]) == 0
    assert prep2.loc[i_fuera, "turno"] == TURNO_SIGUIENTE
    assert int(prep2.loc[i_fuera, "visitas_a_realizar"]) == 1
    assert int(prep2.loc[i_dentro, "visitas_recomendadas"]) == 1
    assert prep2.loc[i_dentro, "turno"] == TURNO_ESTE
    assert int(prep2.loc[i_dentro, "visitas_a_realizar"]) == 0

    agenda = generar_plan(
        df,
        freq_map=None,
        horizon_weeks=12,
        max_visits_day=8,
        prefer_routes=False,
        start_date=INICIO,
        working_days=DIAS,
        modelo="matriz",
        matriz_frecuencias={("A", "C"): 16},
    )
    cuadre = cuadrar_cobertura(
        df,
        agenda,
        horizon_weeks=12,
        max_visits_day=8,
        start_date=INICIO,
        working_days=DIAS,
        freq_map=None,
        matriz_frecuencias={("A", "C"): 16},
        modelo="matriz",
    )
    cobertura = cuadre["resumen"]["cobertura"]
    nombre_fuera = df.loc[i_fuera, "nombre_comercial"]
    nombre_dentro = df.loc[i_dentro, "nombre_comercial"]
    assert nombre_fuera in set(agenda["Cliente"])
    assert nombre_dentro not in set(agenda["Cliente"])
    faltantes = {item["nombre"] for item in cobertura["faltantes"]}
    assert nombre_dentro not in faltantes
    sin_demanda = set(
        prep2.loc[prep2["visitas_a_realizar"] == 0, "nombre_comercial"]
    )
    assert nombre_dentro in sin_demanda
    assert faltantes.isdisjoint(sin_demanda)
    assert cobertura["visitas_objetivo"] == int(prep2["visitas_a_realizar"].sum())
    assert cobertura["cuadra"] is True
    assert cuadre["resumen"]["capacidad"]["estado"] != "Sobreesfuerzo"


def test_cuadre_no_cuenta_como_faltante_a_quien_no_le_toca():
    # Frecuencia 2 y horizonte 1: entra cerca de la mitad. Solo cabe 1 visita.
    df = _grupo(30, "AC'", "COD-EJEMPLO-FALTA")
    matriz = {("A", "C"): 2}
    prep = _preparar(df, 1, 2, ("A", "C"))
    fuera = set(prep.loc[prep["turno"] == TURNO_SIGUIENTE, "nombre_comercial"])
    dentro = set(prep.loc[prep["turno"] == TURNO_ESTE, "nombre_comercial"])
    assert fuera and dentro
    assert len(dentro) < len(prep)
    agenda = generar_plan(
        df,
        freq_map=None,
        horizon_weeks=1,
        max_visits_day=1,
        prefer_routes=False,
        start_date=INICIO,
        working_days=["Lunes"],
        modelo="matriz",
        matriz_frecuencias=matriz,
    )
    assert len(agenda) == 1
    cuadre = cuadrar_cobertura(
        df,
        agenda,
        horizon_weeks=1,
        max_visits_day=1,
        start_date=INICIO,
        working_days=["Lunes"],
        freq_map=None,
        matriz_frecuencias=matriz,
        modelo="matriz",
    )
    cobertura = cuadre["resumen"]["cobertura"]
    assert cobertura["clientes_objetivo"] == len(dentro)
    assert cobertura["visitas_objetivo"] == len(dentro)
    assert cobertura["cuadra"] is False
    nombres_faltan = {item["nombre"] for item in cobertura["faltantes"]}
    assert nombres_faltan.isdisjoint(fuera)
    assert nombres_faltan == dentro - set(agenda["Cliente"])
    assert cuadre["resumen"]["capacidad"]["visitas_demandadas"] == len(dentro)


def test_la_vista_muestra_el_turno_y_no_lo_exporta():
    df = _grupo(30, "AC'", "COD-EJEMPLO-VISTA")
    matriz = {("A", "C"): 16}
    vista = vista_editor(df, 12, matriz, "Todos", INICIO)
    assert "turno" in vista.columns
    assert "turno" in COLUMNAS_SOLO_LECTURA
    assert "turno" in COLUMNAS_CALCULADAS
    config = configuracion_columnas()["turno"]
    assert config["label"] == "Turno"
    assert config["editable"] is False
    siguiente = vista["turno"] == TURNO_SIGUIENTE
    assert int(siguiente.sum()) > 0
    assert (vista.loc[siguiente, "visitas_recomendadas"] == 0).all()
    assert (vista.loc[vista["turno"] == TURNO_ESTE, "visitas_recomendadas"] == 1).all()
    cabecera = exportar_maestro_csv(df).decode("utf-8-sig").splitlines()[0]
    assert "turno" not in cabecera.split(",")
    assert "visitas_recomendadas" not in cabecera.split(",")


def test_el_modo_legado_mantiene_el_minimo_de_una_visita():
    df = tabla(
        [
            ejemplo(
                nombre_comercial=f"EJEMPLO Legado {i:02d}",
                codigo=f"COD-EJEMPLO-LEG-{i:02d}",
                tipo="P",
            )
            for i in range(20)
        ]
    )
    prep = preparar_clientes(
        df,
        2,
        freq_map={"A": 2, "B": 1, "C": 2, "P": 4},
        start_date=INICIO,
    )
    # ceil(2/4) = 1 para todos. El legado no reparte por turnos.
    assert set(int(valor) for valor in prep["visitas_recomendadas"]) == {1}
    assert set(prep["turno"]) == {""}
    assert not pd.isna(prep["visitas_recomendadas"]).any()
