"""Lógica de la pantalla: carga, edición, exportación y plan. Datos ficticios (EJEMPLO)."""

from datetime import date, timedelta
from io import BytesIO

import pandas as pd

from interfaz import (
    COLUMNAS_FALTANTES,
    COLUMNAS_SOLO_LECTURA,
    ETIQUETAS_ESTRATEGIA,
    aplicar_edicion,
    asegurar_refs,
    codigo_segmento,
    columnas_orden_dia,
    configuracion_columnas,
    coordenadas_localidad,
    exportar_maestro_csv,
    exportar_maestro_excel,
    exportar_plan_excel,
    filas_mapa,
    leer_tabla,
    maestros_iguales,
    matriz_a_tabla,
    opciones_comercial,
    planificar,
    tabla_a_matriz,
    texto_cupo_viernes,
    vista_editor,
)
from planificador import (
    AYUDA_COLUMNAS,
    MATRIZ_FRECUENCIAS,
    MENSAJE_CODIGO_DUP,
    MENSAJE_INCOMPLETO,
    MENSAJE_NOMBRE_DUP,
    cupo_diario,
)
from util_ejemplo import DIAS, ejemplo, tabla

INICIO = date(2026, 1, 5)


def _filas(*filas):
    return asegurar_refs(tabla(list(filas)))


def test_ayuda_de_actual_y_potencial_reutiliza_el_motor():
    config = configuracion_columnas()
    assert config["actual"]["help"] == AYUDA_COLUMNAS["actual"]
    assert config["potencial"]["help"] == AYUDA_COLUMNAS["potencial"]
    assert config["actual"]["opciones"] == ["A", "B", "C", "P"]
    assert config["potencial"]["opciones"] == ["", "A", "B", "C"]
    assert config["actual"]["editable"] is True
    assert config["potencial"]["editable"] is True
    assert config["segmento"]["editable"] is False
    assert config["visitas_recomendadas"]["editable"] is False
    assert config["visitas_manual"]["editable"] is True
    assert config["avisos"]["editable"] is False
    for columna in ("segmento", "visitas_recomendadas", "avisos", "_ref"):
        assert columna in COLUMNAS_SOLO_LECTURA


def test_estrategias_de_la_barra():
    assert ETIQUETAS_ESTRATEGIA["Crecer (por defecto)"] == "crecer"
    assert ETIQUETAS_ESTRATEGIA["Defender clientes A"] == "defender_a"


def test_cupo_de_viernes_redondea_hacia_abajo():
    assert texto_cupo_viernes(8) == "Viernes: 4 visitas/día"
    assert texto_cupo_viernes(7) == "Viernes: 3 visitas/día"
    viernes = INICIO
    while viernes.weekday() != 4:
        viernes += timedelta(days=1)
    assert texto_cupo_viernes(8) == f"Viernes: {cupo_diario(viernes, 8)} visitas/día"


def test_carga_desdobla_el_codigo_con_prima_y_no_guarda_columnas_calculadas():
    csv = (
        "comercial,codigo,nombre_comercial,localidad,ruta,tipo,observaciones,visitable\n"
        "EJEMPLO Norte,COD-EJEMPLO-CA,EJEMPLO Prima,Valencia,RUTA-EJEMPLO,CA',DATOS FICTICIOS,True\n"
        "EJEMPLO Norte,COD-EJEMPLO-P,EJEMPLO Sin Potencial,Gandía,RUTA-EJEMPLO,P,DATOS FICTICIOS,True\n"
    )
    df = leer_tabla(BytesIO(csv.encode("utf-8")), "maestro_ejemplo.csv")
    assert list(df["actual"]) == ["C", "P"]
    assert list(df["potencial"]) == ["A", ""]
    assert "segmento" not in df.columns
    assert "avisos" not in df.columns
    assert df["_ref"].is_unique
    assert opciones_comercial(df) == ["Todos", "EJEMPLO Norte"]


def test_excel_de_ejemplo_se_normaliza_igual_que_el_csv():
    origen = tabla(
        [
            ejemplo(nombre_comercial="EJEMPLO Excel", codigo="COD-EJEMPLO-XLS", tipo="AC'"),
        ]
    )
    buffer = BytesIO()
    origen.to_excel(buffer, index=False)
    buffer.seek(0)
    df = leer_tabla(buffer, "maestro_ejemplo.xlsx")
    assert df.loc[0, "actual"] == "A"
    assert df.loc[0, "potencial"] == "C"
    assert df.loc[0, "nombre_comercial"] == "EJEMPLO Excel"


def test_vista_muestra_avisos_segmento_y_recomendadas_sin_cambiar_el_maestro():
    df = _filas(
        ejemplo(nombre_comercial="EJEMPLO Limpio", codigo="COD-EJEMPLO-1", tipo="CA'"),
        ejemplo(nombre_comercial="EJEMPLO P", codigo="COD-EJEMPLO-P", tipo="P"),
        ejemplo(nombre_comercial="EJEMPLO Dup A", codigo="COD-EJEMPLO-DUP", tipo="A"),
        ejemplo(nombre_comercial="EJEMPLO Dup B", codigo="COD-EJEMPLO-DUP", tipo="B"),
        ejemplo(nombre_comercial="EJEMPLO  Doble", codigo="COD-EJEMPLO-N1", tipo="A"),
        ejemplo(nombre_comercial="  ejemplo   doble  ", codigo="COD-EJEMPLO-N2", tipo="B"),
    )
    vista = vista_editor(df, 12, None, "Todos")
    assert list(vista["segmento"])[0] == "CA'"
    assert codigo_segmento("C", "A") == "CA'"
    assert vista.loc[vista["nombre_comercial"] == "EJEMPLO Limpio", "visitas_recomendadas"].iloc[0] == 6
    assert MENSAJE_INCOMPLETO in vista.loc[vista["nombre_comercial"] == "EJEMPLO P", "avisos"].iloc[0]
    for nombre in ("EJEMPLO Dup A", "EJEMPLO Dup B"):
        assert MENSAJE_CODIGO_DUP in vista.loc[vista["nombre_comercial"] == nombre, "avisos"].iloc[0]
    for nombre in ("EJEMPLO  Doble", "ejemplo   doble"):
        assert MENSAJE_NOMBRE_DUP in vista.loc[vista["nombre_comercial"] == nombre, "avisos"].iloc[0]

    otra_matriz = dict(MATRIZ_FRECUENCIAS)
    otra_matriz[("C", "A")] = 12
    vista_lenta = vista_editor(df, 12, otra_matriz, "Todos")
    assert vista_lenta.loc[vista_lenta["nombre_comercial"] == "EJEMPLO Limpio", "visitas_recomendadas"].iloc[0] == 1
    assert vista_editor(df, 4, None, "Todos").loc[0, "visitas_recomendadas"] == 2

    assert maestros_iguales(df, aplicar_edicion(df, vista, "Todos"))


def test_crud_filtrado_conserva_al_otro_comercial():
    df = _filas(
        ejemplo(comercial="EJEMPLO Norte", nombre_comercial="EJEMPLO Norte Uno", codigo="COD-EJEMPLO-N", tipo="A"),
        ejemplo(comercial="EJEMPLO Sur", nombre_comercial="EJEMPLO Sur Uno", codigo="COD-EJEMPLO-S", tipo="B"),
    )
    vista = vista_editor(df, 12, None, "EJEMPLO Norte")
    assert list(vista["nombre_comercial"]) == ["EJEMPLO Norte Uno"]
    vista = vista.copy()
    vista.loc[0, "localidad"] = "EJEMPLO NUEVA"
    vista.loc[0, "actual"] = "C"
    vista.loc[0, "potencial"] = "A"
    vista.loc[0, "visitas_manual"] = 0
    # Fila nueva del editor: sin referencia y sin comercial.
    nueva = {columna: vista.iloc[0][columna] for columna in vista.columns}
    nueva["_ref"] = ""
    nueva["codigo"] = "COD-EJEMPLO-NUEVO"
    nueva["nombre_comercial"] = "EJEMPLO Norte Dos"
    nueva["actual"] = "P"
    nueva["potencial"] = "B"
    nueva["visitas_manual"] = 2
    nueva["segmento"] = "NO DEBE GUARDARSE"
    editado = pd.concat([vista, pd.DataFrame([nueva])], ignore_index=True)
    # Borrar no aplica: aquí mantenemos la fila norte y añadimos otra.
    resultado = aplicar_edicion(df, editado, "EJEMPLO Norte")
    assert maestros_iguales(
        resultado.loc[resultado["comercial"] == "EJEMPLO Sur"],
        df.loc[df["comercial"] == "EJEMPLO Sur"],
    )
    norte = resultado.loc[resultado["comercial"] == "EJEMPLO Norte"]
    assert set(norte["nombre_comercial"]) == {"EJEMPLO Norte Uno", "EJEMPLO Norte Dos"}
    uno = norte.loc[norte["nombre_comercial"] == "EJEMPLO Norte Uno"].iloc[0]
    assert uno["localidad"] == "EJEMPLO NUEVA"
    assert uno["actual"] == "C"
    assert uno["potencial"] == "A"
    assert int(uno["visitas_manual"]) == 0
    assert "segmento" not in resultado.columns

    sin_norte = editado.iloc[0:0]
    borrado = aplicar_edicion(resultado, sin_norte, "EJEMPLO Norte")
    assert list(borrado["comercial"]) == ["EJEMPLO Sur"]


def test_exportar_maestro_conserva_ediciones_y_el_cero():
    df = _filas(
        ejemplo(
            nombre_comercial="EJEMPLO Export",
            codigo="COD-EJEMPLO-EXP",
            tipo="A",
            visitas_manual=0,
            observaciones="DATOS FICTICIOS",
        )
    )
    df.loc[0, "actual"] = "C"
    df.loc[0, "potencial"] = "A"
    df.loc[0, "ruta"] = "RUTA-EJEMPLO-2"
    csv_bytes = exportar_maestro_csv(df)
    texto = csv_bytes.decode("utf-8-sig")
    assert "segmento" not in texto.splitlines()[0]
    assert "_ref" not in texto.splitlines()[0]
    assert "visitas_recomendadas" not in texto.splitlines()[0]
    recuperado = leer_tabla(BytesIO(csv_bytes), "maestro_ejemplo.csv")
    assert recuperado.loc[0, "actual"] == "C"
    assert recuperado.loc[0, "potencial"] == "A"
    assert int(recuperado.loc[0, "visitas_manual"]) == 0
    assert recuperado.loc[0, "ruta"] == "RUTA-EJEMPLO-2"
    assert recuperado.loc[0, "nombre_comercial"] == "EJEMPLO Export"

    excel = exportar_maestro_excel(df)
    desde_excel = leer_tabla(BytesIO(excel), "maestro_ejemplo.xlsx")
    assert int(desde_excel.loc[0, "visitas_manual"]) == 0
    assert desde_excel.loc[0, "actual"] == "C"
    assert desde_excel.loc[0, "potencial"] == "A"
    assert maestros_iguales(recuperado.drop(columns=["_ref"]), desde_excel.drop(columns=["_ref"]))


def test_matriz_orientativa_es_editable_y_cambia_la_recomendacion():
    assert tabla_a_matriz(matriz_a_tabla()) == dict(MATRIZ_FRECUENCIAS)
    tabla = matriz_a_tabla()
    tabla.loc[tabla["actual"] == "C", "A"] = 12
    matriz = tabla_a_matriz(tabla)
    assert matriz[("C", "A")] == 12
    assert matriz[("A", "A")] == MATRIZ_FRECUENCIAS[("A", "A")]
    df = _filas(ejemplo(nombre_comercial="EJEMPLO Matriz", codigo="COD-EJEMPLO-M", tipo="CA'"))
    assert vista_editor(df, 12, matriz).loc[0, "visitas_recomendadas"] == 1


def test_plan_respeta_matriz_estrategia_viernes_y_visitas_manual():
    df = _filas(
        ejemplo(nombre_comercial="EJEMPLO Crecer CA", codigo="COD-EJEMPLO-CA", tipo="CA'"),
        ejemplo(nombre_comercial="EJEMPLO Defender AA", codigo="COD-EJEMPLO-AA", tipo="AA'"),
    )
    # Frecuencia 1 para que el horizonte de 1 semana no active el turno.
    matriz_hueco = {par: 1 for par in MATRIZ_FRECUENCIAS}
    crecer = planificar(
        df,
        horizonte=1,
        max_visitas=1,
        agrupar_ruta=False,
        fecha_inicio=INICIO,
        dias=["Lunes"],
        estrategia="crecer",
        matriz=matriz_hueco,
    )
    defender = planificar(
        df,
        horizonte=1,
        max_visitas=1,
        agrupar_ruta=False,
        fecha_inicio=INICIO,
        dias=["Lunes"],
        estrategia="defender_a",
        matriz=matriz_hueco,
    )
    assert list(crecer["agenda"]["Cliente"]) == ["EJEMPLO Crecer CA"]
    assert list(defender["agenda"]["Cliente"]) == ["EJEMPLO Defender AA"]

    solo = _filas(
        ejemplo(nombre_comercial="EJEMPLO Manual", codigo="COD-EJEMPLO-MAN", tipo="CA'", visitas_manual=0)
    )
    manual = planificar(solo, horizonte=4, max_visitas=8, fecha_inicio=INICIO, dias=DIAS)
    assert manual["agenda"] is not None and manual["agenda"].empty
    assert manual["resumen"].loc[manual["resumen"]["Comercial"] == "Total", "Cuadra"].iloc[0] == "Sí"

    muchos = _filas(
        *[
            ejemplo(
                nombre_comercial=f"EJEMPLO Cupo {i:02d}",
                codigo=f"COD-EJEMPLO-C{i:02d}",
                tipo="A",
            )
            for i in range(36)
        ]
    )
    cupo = planificar(
        muchos,
        horizonte=1,
        max_visitas=8,
        agrupar_ruta=False,
        fecha_inicio=INICIO,
        dias=DIAS,
        matriz={("A", "A"): 1},
    )
    viernes = cupo["agenda"][pd.to_datetime(cupo["agenda"]["_fecha"]).dt.day_of_week == 4]
    assert int(viernes.groupby("Fecha").size().max()) == 4
    assert len(cupo["agenda"]) == 36


def test_cuadre_por_comercial_y_faltantes_con_actual_y_potencial():
    filas = []
    for comercial, cantidad in (("EJEMPLO Norte", 3), ("EJEMPLO Sur", 12)):
        for i in range(cantidad):
            filas.append(
                ejemplo(
                    comercial=comercial,
                    nombre_comercial=f"{comercial} {i:02d}",
                    codigo=f"COD-{comercial}-{i:02d}",
                    tipo="A",
                )
            )
    df = _filas(*filas)
    resultado = planificar(
        df,
        horizonte=1,
        max_visitas=2,
        agrupar_ruta=False,
        fecha_inicio=INICIO,
        dias=DIAS,
        matriz={("A", "A"): 1},
    )
    # Cupo 2 entre semana y 1 el viernes: 9 huecos por comercial.
    # Norte pide 3 y cabe; Sur pide 12 y entran 9. Cada agenda es independiente.
    assert len(resultado["agenda"]) == 3 + 9
    resumen = resultado["resumen"]
    norte = resumen.loc[resumen["Comercial"] == "EJEMPLO Norte"].iloc[0]
    sur = resumen.loc[resumen["Comercial"] == "EJEMPLO Sur"].iloc[0]
    total = resumen.loc[resumen["Comercial"] == "Total"].iloc[0]
    assert norte["Cuadra"] == "Sí"
    assert norte["Estado"] == "Tiempo ocioso"
    assert norte["Clientes objetivo"] == 3
    assert norte["Clientes cubiertos"] == 3
    assert norte["Huecos disponibles"] == 9
    assert norte["Saldo de huecos"] == 6
    assert sur["Cuadra"] == "No"
    assert sur["Estado"] == "Sobreesfuerzo"
    assert sur["Clientes objetivo"] == 12
    assert sur["Clientes cubiertos"] == 9
    assert sur["Visitas objetivo"] == 12
    assert sur["Visitas planificadas"] == 9
    assert total["Cuadra"] == "No"
    assert total["Clientes objetivo"] == 15
    assert total["Clientes cubiertos"] == 12
    assert list(COLUMNAS_FALTANTES) == list(resultado["faltantes"].columns)
    assert list(resultado["faltantes"]["Cliente"]) == [
        "EJEMPLO Sur 09",
        "EJEMPLO Sur 10",
        "EJEMPLO Sur 11",
    ]
    assert set(resultado["faltantes"]["Actual"]) == {"A"}
    assert set(resultado["faltantes"]["Potencial"]) == {"A"}
    assert set(resultado["faltantes"]["Faltantes"]) == {1}
    assert set(resultado["faltantes"]["Comercial"]) == {"EJEMPLO Sur"}

    solo_norte = planificar(
        df,
        comercial="EJEMPLO Norte",
        horizonte=1,
        max_visitas=2,
        agrupar_ruta=False,
        fecha_inicio=INICIO,
        dias=DIAS,
        matriz={("A", "A"): 1},
    )
    assert set(solo_norte["agenda"]["Cliente"]) == {
        "EJEMPLO Norte 00",
        "EJEMPLO Norte 01",
        "EJEMPLO Norte 02",
    }
    assert solo_norte["faltantes"].empty


def test_plan_sin_columna_ruta_y_mapa_con_tildes():
    df = tabla(
        [
            ejemplo(
                nombre_comercial="EJEMPLO Sin Ruta",
                codigo="COD-EJEMPLO-SR",
                tipo="A",
                localidad="Peñíscola",
            )
        ]
    ).drop(columns=["ruta"])
    resultado = planificar(df, horizonte=4, max_visitas=8, fecha_inicio=INICIO, dias=DIAS)
    assert resultado["agenda"] is not None
    assert "Ruta" in resultado["agenda"].columns
    assert "EJEMPLO Sin Ruta" in set(resultado["agenda"]["Cliente"])

    agenda = pd.DataFrame(
        [
            {
                "Fecha": "2026-01-05",
                "Cliente": "EJEMPLO Mapa",
                "Localidad": "Gandía",
                "Tipo": "AA'",
            }
        ]
    )
    puntos = filas_mapa(agenda, "2026-01-05")
    assert puntos[0]["Ruta"] == ""
    assert puntos[0]["lat"] == coordenadas_localidad("GANDIA")[0]
    assert coordenadas_localidad("Peñíscola") == coordenadas_localidad("PENISCOLA")
    assert coordenadas_localidad("Valencia") == coordenadas_localidad("VALÈNCIA")
    assert coordenadas_localidad("EJEMPLOVILLE") is None
    assert coordenadas_localidad(None) is None
    assert columnas_orden_dia(agenda) == ["Cliente", "Localidad", "Tipo"]
    agenda_con_comercial = agenda.copy()
    agenda_con_comercial["Comercial"] = "EJEMPLO Norte"
    assert columnas_orden_dia(agenda_con_comercial) == [
        "Comercial",
        "Cliente",
        "Localidad",
        "Tipo",
    ]
    assert filas_mapa(pd.DataFrame(), "2026-01-05") == []


def test_excel_del_plan_trae_agenda_cuadre_y_faltantes():
    df = _filas(
        ejemplo(nombre_comercial="EJEMPLO Plan", codigo="COD-EJEMPLO-PLAN", tipo="A"),
        ejemplo(nombre_comercial="EJEMPLO P", codigo="COD-EJEMPLO-P", tipo="P"),
    )
    resultado = planificar(df, horizonte=4, max_visitas=8, fecha_inicio=INICIO, dias=DIAS)
    libro = pd.ExcelFile(BytesIO(exportar_plan_excel(
        resultado["agenda"], resultado["resumen"], resultado["faltantes"]
    )))
    assert libro.sheet_names == ["Agenda", "Cuadre", "Faltantes", "No programadas"]
    agenda_xlsx = pd.read_excel(libro, sheet_name="Agenda")
    assert "_id_interno" not in agenda_xlsx.columns
    assert "_fecha" not in agenda_xlsx.columns
    assert "Comercial" in agenda_xlsx.columns
    assert "Frecuencia (sem.)" in agenda_xlsx.columns
    assert "Semanas desde la anterior" in agenda_xlsx.columns
    cuadre = pd.read_excel(libro, sheet_name="Cuadre")
    assert "Cuadra" in cuadre.columns
    assert "Estado" in cuadre.columns
    vacio = pd.ExcelFile(BytesIO(exportar_plan_excel(None, None, None)))
    assert vacio.sheet_names == ["Agenda", "Cuadre", "Faltantes", "No programadas"]


def test_maestro_vacio_y_comercial_vacio_no_rompen_el_plan():
    vacio = asegurar_refs(tabla([]))
    resultado = planificar(vacio, horizonte=4, max_visitas=8, fecha_inicio=INICIO, dias=DIAS)
    assert resultado["agenda"] is None
    assert list(resultado["resumen"]["Comercial"]) == ["Total"]
    assert resultado["faltantes"].empty

    df = _filas(ejemplo(comercial="", nombre_comercial="EJEMPLO Sin Comercial", codigo="COD-EJEMPLO-SC", tipo="B"))
    # BB' por defecto es cada 6 semanas: en un horizonte de 4 entraría el turno.
    # Aquí la frecuencia cabe en el horizonte; el test mira el comercial vacío.
    matriz_b = dict(MATRIZ_FRECUENCIAS)
    matriz_b[("B", "B")] = 4
    plan = planificar(df, horizonte=4, max_visitas=8, fecha_inicio=INICIO, dias=["Lunes"], matriz=matriz_b)
    assert plan["agenda"] is not None
    assert "EJEMPLO Sin Comercial" in set(plan["agenda"]["Cliente"])
    assert "Sin comercial" in set(plan["resumen"]["Comercial"])
