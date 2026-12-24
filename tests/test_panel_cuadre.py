"""Panel de cuadre: saldo en vivo, propuestas, redondeo y viernes. Datos ficticios (EJEMPLO)."""

from datetime import date

import pandas as pd

from interfaz import (
    ETIQUETAS_REDONDEO,
    aplicar_propuesta,
    calcular_panel,
    cupo_viernes_efectivo,
    exportar_maestro_csv,
    frase_saldo,
    leer_tabla,
    planificar,
    tabla_balance,
    tabla_preview,
    texto_cupo_viernes,
    vista_editor,
)
from io import BytesIO

from planificador import (
    cuadrar_cobertura,
    cupo_diario,
    generar_plan,
    huecos_disponibles,
    panel_de_cuadre,
    preparar_clientes,
    resolver_cupo_viernes,
)
from util_ejemplo import DIAS, ejemplo, tabla

INICIO = date(2026, 1, 5)


def _filas(*filas):
    from interfaz import asegurar_refs

    return asegurar_refs(tabla(list(filas)))


def _params(**extra):
    params = dict(
        freq_map=None,
        horizon_weeks=1,
        max_visits_day=3,
        start_date=INICIO,
        working_days=["Lunes"],
        modelo="matriz",
        estrategia="crecer",
        redondeo="arriba",
        cupo_viernes=None,
    )
    params.update(extra)
    return params


def test_redondeo_hacia_arriba_sigue_igual_y_el_cercano_baja_solo_por_debajo_de_medio():
    # 12/5 = 2,4 → 3 hacia arriba, 2 al más cercano.
    # 12/8 = 1,5 → 2 en los dos: el ,5 sube.
    # 12/9 = 1,333… → 2 hacia arriba, 1 al más cercano.
    # 12/4 = 3 exacto en los dos.
    assert preparar_clientes(
        tabla([ejemplo(tipo="AA'")]), 12, modelo="matriz", matriz_frecuencias={("A", "A"): 5}
    ).loc[0, "visitas_recomendadas"] == 3
    assert preparar_clientes(
        tabla([ejemplo(tipo="AA'")]),
        12,
        modelo="matriz",
        matriz_frecuencias={("A", "A"): 5},
        redondeo="arriba",
    ).loc[0, "visitas_recomendadas"] == 3
    cercano = preparar_clientes(
        tabla([ejemplo(nombre_comercial="EJEMPLO Cercano", tipo="AA'")]),
        12,
        modelo="matriz",
        matriz_frecuencias={("A", "A"): 5},
        redondeo="cercano",
    )
    assert int(cercano.loc[0, "visitas_recomendadas"]) == 2
    assert cercano.loc[0, "turno"] == ""

    for redondeo, visitas_8, visitas_9 in (("arriba", 2, 2), ("cercano", 2, 1)):
        prep = preparar_clientes(
            tabla(
                [
                    ejemplo(nombre_comercial="EJEMPLO Ocho", codigo="COD-EJEMPLO-8", tipo="AA'"),
                    ejemplo(nombre_comercial="EJEMPLO Nueve", codigo="COD-EJEMPLO-9", tipo="AB'"),
                ]
            ),
            12,
            modelo="matriz",
            matriz_frecuencias={("A", "A"): 8, ("A", "B"): 9},
            redondeo=redondeo,
            start_date=INICIO,
        )
        por_nombre = dict(zip(prep["nombre_comercial"], prep["visitas_recomendadas"]))
        assert int(por_nombre["EJEMPLO Ocho"]) == visitas_8
        assert int(por_nombre["EJEMPLO Nueve"]) == visitas_9

    try:
        preparar_clientes(
            tabla([ejemplo()]), 12, modelo="matriz", redondeo="inventar"
        )
    except ValueError as exc:
        assert "cercano" in str(exc)
    else:
        raise AssertionError("debía rechazar el redondeo")


def test_al_mas_cercano_no_baja_de_una_si_entra_y_deja_cero_si_no():
    # 12/30 = 0,4. Sin el mínimo sería 0; quien entra se queda en 1.
    filas = [
        ejemplo(
            nombre_comercial=f"EJEMPLO Ciclo {i:03d}",
            codigo=f"COD-EJEMPLO-CICLO-{i:03d}",
            tipo="AA'",
        )
        for i in range(40)
    ]
    df = tabla(filas)
    matriz = {("A", "A"): 30}
    cercano = preparar_clientes(
        df, 12, modelo="matriz", matriz_frecuencias=matriz, start_date=INICIO, redondeo="cercano"
    )
    arriba = preparar_clientes(
        df, 12, modelo="matriz", matriz_frecuencias=matriz, start_date=INICIO, redondeo="arriba"
    )
    este = cercano["turno"] == "Este"
    siguiente = cercano["turno"] == "Siguiente"
    assert int(este.sum()) > 0
    assert int(siguiente.sum()) > 0
    assert set(cercano.loc[este, "visitas_recomendadas"]) == {1}
    assert set(cercano.loc[siguiente, "visitas_recomendadas"]) == {0}
    assert list(cercano["visitas_recomendadas"]) == list(arriba["visitas_recomendadas"])

    df_vista = _filas(
        ejemplo(nombre_comercial="EJEMPLO PB", codigo="COD-EJEMPLO-PB", tipo="PB'")
    )
    assert int(vista_editor(df_vista, 12, None, "Todos", INICIO).loc[0, "visitas_recomendadas"]) == 3
    assert int(
        vista_editor(df_vista, 12, None, "Todos", INICIO, "cercano").loc[0, "visitas_recomendadas"]
    ) == 2
    assert ETIQUETAS_REDONDEO["Hacia arriba"] == "arriba"
    assert ETIQUETAS_REDONDEO["Al más cercano"] == "cercano"


def test_el_viernes_configurable_repite_la_mitad_y_acepta_cero_y_el_maximo():
    viernes = date(2026, 1, 9)
    lunes = date(2026, 1, 5)
    assert viernes.weekday() == 4
    assert resolver_cupo_viernes(8, None) == 4
    assert resolver_cupo_viernes(7, None) == 3
    assert cupo_diario(viernes, 8) == 4
    assert cupo_diario(viernes, 8, 0) == 0
    assert cupo_diario(viernes, 8, 6) == 6
    assert cupo_diario(viernes, 8, 99) == 8
    assert cupo_diario(viernes, 8, -3) == 0
    assert cupo_diario(lunes, 8, 0) == 8
    assert texto_cupo_viernes(8) == "Viernes: 4 visitas/día"
    assert texto_cupo_viernes(8, 0) == "Viernes: 0 visitas/día"
    assert texto_cupo_viernes(8, 6) == "Viernes: 6 visitas/día"
    assert huecos_disponibles(1, 8, INICIO, DIAS) == huecos_disponibles(1, 8, INICIO, DIAS, 4)
    assert huecos_disponibles(1, 8, INICIO, DIAS, 0) == 32
    assert huecos_disponibles(1, 8, INICIO, DIAS, 8) == 40
    assert huecos_disponibles(1, 8, INICIO, ["Lunes"], 0) == huecos_disponibles(1, 8, INICIO, ["Lunes"], 8)

    assert cupo_viernes_efectivo(8, None, None) == 4
    assert cupo_viernes_efectivo(10, 4, 8) == 5
    assert cupo_viernes_efectivo(10, 6, 8) == 6
    assert cupo_viernes_efectivo(4, 6, 8) == 4
    assert cupo_viernes_efectivo(10, 0, 8) == 0
    assert cupo_viernes_efectivo(8, 4, 8) == 4


def _agenda_cupo(cupo):
    df = tabla(
        [
            ejemplo(
                nombre_comercial=f"EJEMPLO Viernes {i:02d}",
                codigo=f"COD-EJEMPLO-V{i:02d}",
                tipo="A",
            )
            for i in range(40)
        ]
    )
    return generar_plan(
        df,
        freq_map=None,
        horizon_weeks=1,
        max_visits_day=8,
        prefer_routes=False,
        start_date=INICIO,
        working_days=DIAS,
        modelo="matriz",
        matriz_frecuencias={("A", "A"): 1},
        cupo_viernes=cupo,
    )


def test_el_plan_respeta_el_cupo_de_viernes_indicado():
    for cupo in (None, 0, 6, 8):
        esperado = 4 if cupo is None else cupo
        agenda = _agenda_cupo(cupo)
        viernes = agenda[pd.to_datetime(agenda["_fecha"]).dt.day_of_week == 4]
        if esperado == 0:
            assert viernes.empty
        else:
            assert int(viernes.groupby("Fecha").size().max()) == esperado
        otros = agenda[pd.to_datetime(agenda["_fecha"]).dt.day_of_week != 4]
        assert int(otros.groupby("Fecha").size().max()) == 8


def test_el_saldo_en_vivo_coincide_con_el_cuadre_y_cambia_con_los_parametros():
    df = _filas(
        *[
            ejemplo(
                comercial="EJEMPLO Norte",
                nombre_comercial=f"EJEMPLO Norte {i:02d}",
                codigo=f"COD-EJEMPLO-N{i:02d}",
                tipo="A",
            )
            for i in range(3)
        ],
        *[
            ejemplo(
                comercial="EJEMPLO Sur",
                nombre_comercial=f"EJEMPLO Sur {i:02d}",
                codigo=f"COD-EJEMPLO-S{i:02d}",
                tipo="A",
            )
            for i in range(12)
        ],
    )
    # Misma situación que el cuadre de una semana con cupo 2 y viernes a 1: 9 huecos.
    ajustes = dict(
        horizon_weeks=1,
        max_visits_day=2,
        start_date=INICIO,
        working_days=DIAS,
        modelo="matriz",
        matriz_frecuencias={("A", "A"): 1},
    )
    panel = panel_de_cuadre(df, **ajustes)
    agenda_partes = []
    for comercial in ("EJEMPLO Norte", "EJEMPLO Sur"):
        agenda_partes.append(
            generar_plan(
                df[df["comercial"] == comercial],
                freq_map=None,
                prefer_routes=False,
                **ajustes,
            )
        )
    agenda = pd.concat(agenda_partes, ignore_index=True)
    cuadre = cuadrar_cobertura(df, agenda, freq_map=None, **ajustes)
    for nombre in ("EJEMPLO Norte", "EJEMPLO Sur"):
        assert panel["por_comercial"][nombre]["saldo"] == cuadre["por_comercial"][nombre]["capacidad"]["saldo"]
        assert panel["por_comercial"][nombre]["estado"] == cuadre["por_comercial"][nombre]["capacidad"]["estado"]
        assert panel["por_comercial"][nombre]["huecos"] == cuadre["por_comercial"][nombre]["capacidad"]["huecos_disponibles"]
    assert panel["resumen"]["saldo"] == cuadre["resumen"]["capacidad"]["saldo"]
    assert panel["por_comercial"]["EJEMPLO Norte"]["saldo"] == 6
    assert panel["por_comercial"]["EJEMPLO Sur"]["saldo"] == -3
    assert panel["por_comercial"]["EJEMPLO Sur"]["estado"] == "Sobreesfuerzo"

    # Viernes a 0: el hueco de cada comercial baja en 1 y el saldo también.
    sin_viernes = panel_de_cuadre(df, cupo_viernes=0, **ajustes)
    assert sin_viernes["por_comercial"]["EJEMPLO Norte"]["huecos"] == 8
    assert sin_viernes["por_comercial"]["EJEMPLO Norte"]["saldo"] == 5
    assert sin_viernes["por_comercial"]["EJEMPLO Sur"]["saldo"] == -4

    original = df.copy()
    panel_de_cuadre(df, **ajustes)
    pd.testing.assert_frame_equal(df, original)

    balance = tabla_balance(panel)
    assert list(balance["Comercial"]) == ["EJEMPLO Norte", "EJEMPLO Sur", "Total"]
    assert int(balance.loc[balance["Comercial"] == "EJEMPLO Sur", "Saldo"].iloc[0]) == -3
    assert frase_saldo(-3) == "3 visitas por encima del cupo"
    assert frase_saldo(1) == "1 hueco libre"
    assert frase_saldo(0) == "ajustado"


def _pareja(estrategia_no_usada=None):
    return _filas(
        ejemplo(
            nombre_comercial="EJEMPLO AA",
            codigo="COD-EJEMPLO-AA",
            tipo="AA'",
            visitas_manual=2,
            ruta="RUTA-EJEMPLO-A",
        ),
        ejemplo(
            nombre_comercial="EJEMPLO CA",
            codigo="COD-EJEMPLO-CA",
            tipo="CA'",
            visitas_manual=2,
            ruta="RUTA-EJEMPLO-B",
        ),
    )


def test_reducir_quita_una_al_de_menor_prioridad_y_no_baja_de_uno():
    df = _pareja()
    # Dos clientes a 2 visitas y 3 huecos: exceso 1. En crecer, AA va detrás de CA.
    base = _params()
    crecer = panel_de_cuadre(df, **base)
    reducir = next(p for p in crecer["propuestas"] if p["tipo"] == "reducir")
    assert reducir["exceso"] == 1
    assert reducir["clientes_afectados"] == 1
    assert reducir["visitas_afectadas"] == 1
    assert reducir["cubre_exceso"] is True
    assert [c["nombre"] for c in reducir["cambios"]] == ["EJEMPLO AA"]
    assert reducir["cambios"][0]["visitas"] == 2
    assert reducir["cambios"][0]["visitas_propuestas"] == 1
    assert reducir["saldo_antes"] == -1
    assert reducir["saldo_despues"] == 0

    defender = panel_de_cuadre(df, **{**base, "estrategia": "defender_a"})
    reducir_def = next(p for p in defender["propuestas"] if p["tipo"] == "reducir")
    assert [c["nombre"] for c in reducir_def["cambios"]] == ["EJEMPLO CA"]

    # A igualdad de prioridad se toca antes al que el plan colocaría más tarde.
    empatados = _filas(
        ejemplo(nombre_comercial="EJEMPLO Alfa", codigo="COD-EJEMPLO-ALFA", tipo="CC'", visitas_manual=2),
        ejemplo(nombre_comercial="EJEMPLO Zeta", codigo="COD-EJEMPLO-ZETA", tipo="CC'", visitas_manual=2),
    )
    # Huecos 3, demanda 4.
    empate = panel_de_cuadre(empatados, **base)
    reducir_empate = next(p for p in empate["propuestas"] if p["tipo"] == "reducir")
    assert [c["nombre"] for c in reducir_empate["cambios"]] == ["EJEMPLO Zeta"]

    # Solo hay una visita que se puede quitar: no se baja de 1 y no se toca al que ya está en 1.
    corto = _filas(
        ejemplo(nombre_comercial="EJEMPLO Bajo", codigo="COD-EJEMPLO-BAJO", tipo="CC'", visitas_manual=2),
        ejemplo(nombre_comercial="EJEMPLO Uno", codigo="COD-EJEMPLO-UNO", tipo="CC'", visitas_manual=1),
    )
    # Demanda 3, huecos 1 (lunes con máximo 1): exceso 2, pero solo cabe quitar 1.
    parcial = panel_de_cuadre(corto, **{**base, "max_visits_day": 1})
    reducir_parcial = next(p for p in parcial["propuestas"] if p["tipo"] == "reducir")
    assert reducir_parcial["cubre_exceso"] is False
    assert reducir_parcial["clientes_afectados"] == 1
    assert reducir_parcial["cambios"][0]["visitas_propuestas"] == 1
    assert all(c["visitas_propuestas"] >= 1 for c in reducir_parcial["cambios"])

    # Quien ya está en 1 no entra en la propuesta, aunque haya exceso.
    muchos_unos = _filas(
        *[
            ejemplo(
                nombre_comercial=f"EJEMPLO Uno {i}",
                codigo=f"COD-EJEMPLO-U{i}",
                tipo="CC'",
                visitas_manual=1,
            )
            for i in range(4)
        ]
    )
    sin_bajar = panel_de_cuadre(muchos_unos, **base)
    assert sin_bajar["por_comercial"]["EJEMPLO Norte"]["saldo"] == -1
    assert [p for p in sin_bajar["propuestas"] if p["tipo"] == "reducir"] == []


def test_mover_elige_el_minimo_de_menor_prioridad_y_solo_si_caben():
    # Lunes, máximo 4: 4 huecos. Norte pide 6. Exceso 2.
    # Zeta (ruta que no coincide, nombre alto) y Alfa (ruta que el destino ya hace).
    norte = [
        ejemplo(
            comercial="EJEMPLO Norte",
            nombre_comercial="EJEMPLO Zeta",
            codigo="COD-EJEMPLO-ZETA",
            tipo="CC'",
            ruta="RUTA-EJEMPLO-B",
            visitas_manual=3,
        ),
        ejemplo(
            comercial="EJEMPLO Norte",
            nombre_comercial="EJEMPLO Alfa",
            codigo="COD-EJEMPLO-ALFA",
            tipo="CC'",
            ruta="RUTA-EJEMPLO-A",
            visitas_manual=3,
        ),
    ]
    sur = [
        ejemplo(
            comercial="EJEMPLO Sur",
            nombre_comercial="EJEMPLO Sur Ruta",
            codigo="COD-EJEMPLO-SUR",
            tipo="AA'",
            ruta="RUTA-EJEMPLO-A",
            visitas_manual=1,
        )
    ]
    este = [
        ejemplo(
            comercial="EJEMPLO Este",
            nombre_comercial="EJEMPLO Este Vacio",
            codigo="COD-EJEMPLO-ESTE",
            tipo="AA'",
            ruta="RUTA-EJEMPLO-Z",
            visitas_manual=0,
        )
    ]
    df = _filas(*norte, *sur, *este)
    # Huecos 4. Norte 6, exceso 2. Sur demanda 1, libres 3. Este libres 4.
    # Sin preferencia de ruta, RUTA-B va antes que RUTA-A al invertir el orden
    # y se movería Zeta. Sur ya hace RUTA-A, así que Alfa pasa delante.
    # Los dos destinos mueven 1 cliente; gana Sur por la ruta coincidente.
    panel = panel_de_cuadre(df, **_params(max_visits_day=4))
    mover = next(p for p in panel["propuestas"] if p["tipo"] == "mover" and p["comercial"] == "EJEMPLO Norte")
    assert mover["destino"] == "EJEMPLO Sur"
    assert mover["clientes_afectados"] == 1
    assert mover["visitas_afectadas"] == 3
    assert [c["nombre"] for c in mover["cambios"]] == ["EJEMPLO Alfa"]
    assert mover["saldo_antes"] == -2
    assert mover["saldo_despues"] == 1
    assert mover["destino_saldo_antes"] == 3
    assert mover["destino_saldo_despues"] == 0
    preview = tabla_preview(mover)
    assert list(preview["Pasa a"]) == ["EJEMPLO Sur"]
    assert "codigo" not in preview.columns
    assert "_ref" not in preview.columns

    # La prioridad manda sobre la ruta: el CC se mueve antes que el CA aunque
    # el CA coincida con la ruta del destino.
    prioridad = _filas(
        ejemplo(
            comercial="EJEMPLO Norte",
            nombre_comercial="EJEMPLO Bajo",
            codigo="COD-EJEMPLO-BAJO",
            tipo="CC'",
            ruta="RUTA-EJEMPLO-NO",
            visitas_manual=2,
        ),
        ejemplo(
            comercial="EJEMPLO Norte",
            nombre_comercial="EJEMPLO Alto",
            codigo="COD-EJEMPLO-ALTO",
            tipo="CA'",
            ruta="RUTA-EJEMPLO-SI",
            visitas_manual=2,
        ),
        ejemplo(
            comercial="EJEMPLO Sur",
            nombre_comercial="EJEMPLO Receptor",
            codigo="COD-EJEMPLO-REC",
            tipo="AA'",
            ruta="RUTA-EJEMPLO-SI",
            visitas_manual=1,
        ),
    )
    # Huecos 3. Norte pide 4, exceso 1. Sur pide 1, libres 2. Cabe el de 2.
    panel_prio = panel_de_cuadre(prioridad, **_params())
    mover_prio = next(p for p in panel_prio["propuestas"] if p["tipo"] == "mover")
    assert [c["nombre"] for c in mover_prio["cambios"]] == ["EJEMPLO Bajo"]

    # No se salta al primero si no cabe, aunque el siguiente sí cupiera.
    # Huecos 4. Norte: 3 + 1 = 4, y hace falta exceso con un destino justo.
    # Primer cliente 3, libres del destino 2, exceso 1. El de 1 visita cabría, pero no se salta.
    ajustado = _filas(
        ejemplo(
            comercial="EJEMPLO Norte",
            nombre_comercial="EJEMPLO Grande",
            codigo="COD-EJEMPLO-G",
            tipo="CC'",
            visitas_manual=3,
        ),
        ejemplo(
            comercial="EJEMPLO Norte",
            nombre_comercial="EJEMPLO Pequeno",
            codigo="COD-EJEMPLO-P",
            tipo="CA'",
            visitas_manual=2,
        ),
        ejemplo(
            comercial="EJEMPLO Sur",
            nombre_comercial="EJEMPLO Justo",
            codigo="COD-EJEMPLO-J",
            tipo="AA'",
            visitas_manual=2,
        ),
    )
    # Huecos 4. Norte 5, exceso 1. Sur 2, libres 2. El CC (3) no cabe en 2 y es el primero.
    panel_salto = panel_de_cuadre(ajustado, **_params(max_visits_day=4))
    assert panel_salto["por_comercial"]["EJEMPLO Norte"]["saldo"] == -1
    assert [p for p in panel_salto["propuestas"] if p["tipo"] == "mover"] == []

    # Mínimo de clientes: tres de 1 visita cubren un exceso de 3 y el cuarto no entra.
    piezas = _filas(
        *[
            ejemplo(
                comercial="EJEMPLO Norte",
                nombre_comercial=f"EJEMPLO {i:02d}",
                codigo=f"COD-EJEMPLO-M{i:02d}",
                tipo="CC'",
                visitas_manual=1,
            )
            for i in range(4)
        ],
        ejemplo(
            comercial="EJEMPLO Sur",
            nombre_comercial="EJEMPLO Receptor Minimo",
            codigo="COD-EJEMPLO-RMIN",
            tipo="AA'",
            visitas_manual=0,
        ),
    )
    # Huecos 1 con máximo 1: Norte pide 4, exceso 3. Sur libres 1. No caben 3.
    no_cabe = panel_de_cuadre(piezas, **{**_params(), "max_visits_day": 1})
    assert [p for p in no_cabe["propuestas"] if p["tipo"] == "mover"] == []
    # Huecos 4. Norte pide 4, no hay exceso. Subimos el norte... ya son 4 y huecos 4.
    # Con máximo 3: huecos 3, Norte 4, exceso 1. Sur libres 3. Se mueve 1, no 4.
    minimo = panel_de_cuadre(piezas, **_params())
    mover_min = next(p for p in minimo["propuestas"] if p["tipo"] == "mover")
    assert mover_min["clientes_afectados"] == 1
    assert mover_min["visitas_afectadas"] == 1
    assert mover_min["destino"] == "EJEMPLO Sur"


def test_aceptar_escribe_el_maestro_y_el_saldo_resultante_sin_tocar_el_original():
    df = _pareja()
    original = df.copy()
    panel = calcular_panel(
        df,
        horizonte=1,
        max_visitas=3,
        fecha_inicio=INICIO,
        dias=["Lunes"],
        estrategia="crecer",
        redondeo="arriba",
    )
    reducir = next(p for p in panel["propuestas"] if p["tipo"] == "reducir")
    aplicado = aplicar_propuesta(df, reducir)
    pd.testing.assert_frame_equal(df, original)
    aa = aplicado.loc[aplicado["nombre_comercial"] == "EJEMPLO AA"].iloc[0]
    ca = aplicado.loc[aplicado["nombre_comercial"] == "EJEMPLO CA"].iloc[0]
    assert int(aa["visitas_manual"]) == 1
    assert pd.isna(ca["visitas_manual"]) or int(ca["visitas_manual"]) == 2
    assert ca["comercial"] == "EJEMPLO Norte"
    assert aa["comercial"] == "EJEMPLO Norte"

    despues = calcular_panel(
        aplicado,
        horizonte=1,
        max_visitas=3,
        fecha_inicio=INICIO,
        dias=["Lunes"],
        estrategia="crecer",
    )
    assert despues["por_comercial"]["EJEMPLO Norte"]["saldo"] == reducir["saldo_despues"]
    assert despues["por_comercial"]["EJEMPLO Norte"]["estado"] == "Ajustado"

    csv_bytes = exportar_maestro_csv(aplicado)
    recuperado = leer_tabla(BytesIO(csv_bytes), "maestro_ejemplo.csv")
    assert int(recuperado.loc[recuperado["nombre_comercial"] == "EJEMPLO AA", "visitas_manual"].iloc[0]) == 1

    cargado = _filas(
        ejemplo(
            comercial="EJEMPLO Norte",
            nombre_comercial="EJEMPLO Movible",
            codigo="COD-EJEMPLO-MOV",
            tipo="CC'",
            visitas_manual=2,
        ),
        ejemplo(
            comercial="EJEMPLO Norte",
            nombre_comercial="EJEMPLO Se Queda",
            codigo="COD-EJEMPLO-QUEDA",
            tipo="CA'",
            visitas_manual=2,
        ),
        ejemplo(
            comercial="EJEMPLO Sur",
            nombre_comercial="EJEMPLO Quieto",
            codigo="COD-EJEMPLO-QUI",
            tipo="AA'",
            visitas_manual=0,
        ),
    )
    # Huecos 3. Norte pide 4, exceso 1. Sur tiene 3 libres: cabe el CC de 2 visitas.
    panel_mover = calcular_panel(
        cargado,
        horizonte=1,
        max_visitas=3,
        fecha_inicio=INICIO,
        dias=["Lunes"],
    )
    mover = next(p for p in panel_mover["propuestas"] if p["tipo"] == "mover")
    assert mover["clientes_afectados"] == 1
    assert [c["nombre"] for c in mover["cambios"]] == ["EJEMPLO Movible"]
    movido = aplicar_propuesta(cargado, mover)
    assert list(movido.loc[movido["nombre_comercial"] == "EJEMPLO Movible", "comercial"]) == ["EJEMPLO Sur"]
    assert list(movido.loc[movido["nombre_comercial"] == "EJEMPLO Se Queda", "comercial"]) == ["EJEMPLO Norte"]
    assert list(movido.loc[movido["nombre_comercial"] == "EJEMPLO Quieto", "comercial"]) == ["EJEMPLO Sur"]
    despues_mover = calcular_panel(
        movido,
        horizonte=1,
        max_visitas=3,
        fecha_inicio=INICIO,
        dias=["Lunes"],
    )
    assert despues_mover["por_comercial"]["EJEMPLO Norte"]["saldo"] == mover["saldo_despues"]
    assert despues_mover["por_comercial"]["EJEMPLO Sur"]["saldo"] == mover["destino_saldo_despues"]
    # Aplicar otra vez la misma propuesta no vuelve a cambiar el comercial.
    otra = aplicar_propuesta(movido, mover)
    assert list(otra["comercial"]) == list(movido["comercial"])

    plan = planificar(
        aplicado,
        horizonte=4,
        max_visitas=8,
        agrupar_ruta=False,
        fecha_inicio=INICIO,
        dias=DIAS,
        matriz={("C", "A"): 1, ("A", "A"): 1},
    )
    # CA se queda en 2 (manual) y AA pasa a 1. La cifra manual manda sobre la frecuencia.
    assert int((plan["agenda"]["Cliente"] == "EJEMPLO AA").sum()) == 1
    assert int((plan["agenda"]["Cliente"] == "EJEMPLO CA").sum()) == 2


def _ociosos():
    return _filas(
        ejemplo(
            nombre_comercial="EJEMPLO CA",
            codigo="COD-EJEMPLO-CA",
            tipo="CA'",
            visitas_manual=1,
        ),
        ejemplo(
            nombre_comercial="EJEMPLO AA",
            codigo="COD-EJEMPLO-AA",
            tipo="AA'",
            visitas_manual=1,
        ),
    )


def test_anadir_propone_visitas_extra_cuando_hay_huecos_libres():
    df = _ociosos()
    panel = panel_de_cuadre(df, **_params(horizon_weeks=3, max_visits_day=1, working_days=["Lunes"], matriz_frecuencias={("C", "A"): 1, ("A", "A"): 1}))
    assert panel["por_comercial"]["EJEMPLO Norte"]["saldo"] == 1
    assert panel["por_comercial"]["EJEMPLO Norte"]["estado"] == "Tiempo ocioso"
    anadir = next(p for p in panel["propuestas"] if p["tipo"] == "anadir")
    assert anadir["exceso"] == 1
    assert anadir["visitas_afectadas"] == 1
    assert anadir["cubre_exceso"] is True
    assert anadir["saldo_antes"] == 1
    assert anadir["saldo_despues"] == 0
    assert [p["tipo"] for p in panel["propuestas"] if p["tipo"] == "reducir"] == []


def test_anadir_llena_los_huecos_en_turnos_y_respeta_la_prioridad():
    df = _ociosos()
    base = _params(
        horizon_weeks=4,
        max_visits_day=1,
        working_days=["Lunes"],
        matriz_frecuencias={("C", "A"): 1, ("A", "A"): 1},
    )
    crecer = panel_de_cuadre(df, **base)
    assert crecer["por_comercial"]["EJEMPLO Norte"]["saldo"] == 2
    anadir = next(p for p in crecer["propuestas"] if p["tipo"] == "anadir")
    por_nombre = {c["nombre"]: c for c in anadir["cambios"]}
    assert por_nombre["EJEMPLO CA"]["visitas_propuestas"] == 2
    assert por_nombre["EJEMPLO AA"]["visitas_propuestas"] == 2
    assert anadir["saldo_despues"] == 0
    assert anadir["cubre_exceso"] is True

    un_hueco = panel_de_cuadre(
        df,
        **{**base, "horizon_weeks": 3},
    )
    elegido = next(p for p in un_hueco["propuestas"] if p["tipo"] == "anadir")
    assert [c["nombre"] for c in elegido["cambios"]] == ["EJEMPLO CA"]

    defender = panel_de_cuadre(df, **{**base, "horizon_weeks": 3, "estrategia": "defender_a"})
    elegido_def = next(p for p in defender["propuestas"] if p["tipo"] == "anadir")
    assert [c["nombre"] for c in elegido_def["cambios"]] == ["EJEMPLO AA"]


def test_anadir_se_detiene_si_ningun_cliente_cabe_mas_por_separacion():
    df = _filas(
        ejemplo(
            nombre_comercial="EJEMPLO Tope",
            codigo="COD-EJEMPLO-TOPE",
            tipo="AA'",
            visitas_manual=2,
        )
    )
    panel = panel_de_cuadre(
        df,
        **_params(
            horizon_weeks=4,
            max_visits_day=2,
            working_days=["Lunes"],
            matriz_frecuencias={("A", "A"): 2},
        ),
    )
    assert panel["por_comercial"]["EJEMPLO Norte"]["huecos"] == 8
    assert panel["por_comercial"]["EJEMPLO Norte"]["saldo"] == 6
    assert [p for p in panel["propuestas"] if p["tipo"] == "anadir"] == []


def test_anadir_incluye_turno_siguiente_y_no_toca_no_visitables_incompletos_ni_cero_manual():
    df = _filas(
        ejemplo(
            nombre_comercial="EJEMPLO Cabe",
            codigo="COD-EJEMPLO-CABE",
            tipo="CA'",
            visitas_manual=3,
        ),
        ejemplo(
            nombre_comercial="EJEMPLO Cero",
            codigo="COD-EJEMPLO-CERO",
            tipo="CA'",
            visitas_manual=0,
        ),
        ejemplo(
            nombre_comercial="EJEMPLO Siguiente",
            codigo="COD-EJEMPLO-SIG",
            tipo="AC'",
        ),
        ejemplo(
            nombre_comercial="EJEMPLO Fuera",
            codigo="COD-EJEMPLO-FUERA",
            tipo="CA'",
            visitas_manual=1,
            visitable=False,
        ),
        ejemplo(
            nombre_comercial="EJEMPLO Incompleto",
            codigo="COD-EJEMPLO-INC",
            tipo="P",
        ),
    )
    panel = panel_de_cuadre(
        df,
        **_params(
            horizon_weeks=6,
            max_visits_day=1,
            working_days=["Lunes"],
            matriz_frecuencias={("C", "A"): 2, ("A", "C"): 16},
        ),
    )
    anadir = next(p for p in panel["propuestas"] if p["tipo"] == "anadir")
    nombres = [c["nombre"] for c in anadir["cambios"]]
    assert "EJEMPLO Cero" not in nombres
    assert "EJEMPLO Fuera" not in nombres
    assert "EJEMPLO Incompleto" not in nombres
    assert "EJEMPLO Cabe" not in nombres
    siguiente = next(c for c in anadir["cambios"] if c["nombre"] == "EJEMPLO Siguiente")
    assert siguiente["visitas"] in {0, 1}
    assert siguiente["visitas_propuestas"] == siguiente["visitas"] + 1


def test_aceptar_anadir_escribe_manual_y_actualiza_el_saldo():
    df = _ociosos()
    original = df.copy()
    panel = calcular_panel(
        df,
        horizonte=3,
        max_visitas=1,
        fecha_inicio=INICIO,
        dias=["Lunes"],
        matriz={("C", "A"): 1, ("A", "A"): 1},
        estrategia="crecer",
    )
    anadir = next(p for p in panel["propuestas"] if p["tipo"] == "anadir")
    aplicado = aplicar_propuesta(df, anadir)
    pd.testing.assert_frame_equal(df, original)
    ca = aplicado.loc[aplicado["nombre_comercial"] == "EJEMPLO CA"].iloc[0]
    aa = aplicado.loc[aplicado["nombre_comercial"] == "EJEMPLO AA"].iloc[0]
    assert int(ca["visitas_manual"]) == 2
    assert int(aa["visitas_manual"]) == 1
    despues = calcular_panel(
        aplicado,
        horizonte=3,
        max_visitas=1,
        fecha_inicio=INICIO,
        dias=["Lunes"],
        matriz={("C", "A"): 1, ("A", "A"): 1},
        estrategia="crecer",
    )
    assert despues["por_comercial"]["EJEMPLO Norte"]["saldo"] == anadir["saldo_despues"]
    csv_bytes = exportar_maestro_csv(aplicado)
    recuperado = leer_tabla(BytesIO(csv_bytes), "maestro_ejemplo.csv")
    assert int(recuperado.loc[recuperado["nombre_comercial"] == "EJEMPLO CA", "visitas_manual"].iloc[0]) == 2
