import hashlib
import os
from datetime import datetime, timedelta
from io import BytesIO

import pandas as pd
import streamlit as st

from interfaz import (
    COLUMNAS_SOLO_LECTURA,
    DIAS_LABORABLES,
    ETIQUETAS_ESTRATEGIA,
    MATRIZ_FRECUENCIAS,
    aplicar_edicion,
    asegurar_refs,
    cargar_maestro_inicial,
    columnas_orden_dia,
    configuracion_columnas,
    exportar_maestro_csv,
    exportar_maestro_excel,
    exportar_plan_excel,
    filas_mapa,
    leer_tabla,
    maestro_vacio,
    maestros_iguales,
    matriz_a_tabla,
    opciones_comercial,
    orden_columnas,
    planificar,
    ruta_csv_defecto,
    tabla_a_matriz,
    texto_cupo_viernes,
    vista_editor,
)
from planificador import TURNO_SIGUIENTE

st.set_page_config(page_title="Planificador de Visitas MVP", layout="wide")

# --- Password protection ---
def check_password():
    def password_entered():
        if st.session_state.get("password") == "ITVSI":
            st.session_state["password_correct"] = True
            if "password" in st.session_state:
                del st.session_state["password"]
        else:
            st.session_state["password_correct"] = False

    if "password_correct" not in st.session_state:
        st.title("🔐 Acceso restringido")
        st.text_input("Introduce la contraseña", type="password", on_change=password_entered, key="password")
        st.stop()
    elif not st.session_state["password_correct"]:
        st.title("🔐 Acceso restringido")
        st.text_input("Introduce la contraseña", type="password", on_change=password_entered, key="password")
        st.error("Contraseña incorrecta")
        st.stop()
    return True

check_password()


def _config_columnas():
    spec = configuracion_columnas()
    config = {}
    for nombre, info in spec.items():
        tipo = info["tipo"]
        ancho = info.get("width")
        if tipo == "select":
            kwargs = dict(
                help=info.get("help"),
                options=info["opciones"],
                required=info.get("required", False),
                disabled=not info["editable"],
                width=ancho,
            )
            if "default" in info:
                kwargs["default"] = info["default"]
            config[nombre] = st.column_config.SelectboxColumn(info["label"], **kwargs)
        elif tipo == "numero":
            config[nombre] = st.column_config.NumberColumn(
                info["label"],
                help=info.get("help"),
                min_value=info.get("min"),
                step=info.get("step"),
                disabled=not info["editable"],
                width=ancho,
            )
        elif tipo == "bool":
            config[nombre] = st.column_config.CheckboxColumn(
                info["label"],
                help=info.get("help"),
                default=info.get("default", False),
                disabled=not info["editable"],
                width=ancho,
            )
        else:
            config[nombre] = st.column_config.TextColumn(
                info["label"],
                help=info.get("help"),
                disabled=not info["editable"],
                width=ancho,
            )
    referencia = st.column_config.TextColumn("Ref", disabled=True)
    referencia["hidden"] = True
    config["_ref"] = referencia
    return config


def _config_matriz():
    return {
        "actual": st.column_config.TextColumn("Actual", disabled=True),
        "A": st.column_config.NumberColumn(
            "Potencial A",
            min_value=1,
            step=1,
            help="Semanas entre visitas si el potencial es A.",
        ),
        "B": st.column_config.NumberColumn(
            "Potencial B",
            min_value=1,
            step=1,
            help="Semanas entre visitas si el potencial es B.",
        ),
        "C": st.column_config.NumberColumn(
            "Potencial C",
            min_value=1,
            step=1,
            help="Semanas entre visitas si el potencial es C.",
        ),
    }


def _nombre_plan(comercial, fecha):
    limpio = "".join(caracter if caracter.isalnum() or caracter in " _-" else "_" for caracter in str(comercial))
    limpio = limpio.strip() or "plan"
    return f"Plan_Visitas_{limpio}_{fecha}.xlsx"


def _mostrar_plan(resultado, comercial, fecha):
    agenda = resultado["agenda"]
    resumen = resultado["resumen"]
    faltantes = resultado["faltantes"]

    st.subheader("Cuadre por comercial")
    st.caption(
        "Cada comercial tiene su propia agenda y su propio cupo, viernes incluido. "
        "Cuadra cuando cada cliente objetivo tiene todas sus visitas. "
        "Quien sale con turno Siguiente no es objetivo y no aparece en qué falta."
    )
    st.dataframe(resumen, hide_index=True, width="stretch")

    if not faltantes.empty:
        st.subheader("Qué falta")
        st.dataframe(faltantes, hide_index=True, width="stretch")
    elif (resumen["Cuadra"] == "No").any():
        st.info("El cuadre no cierra, pero no hay visitas pendientes por cliente.")
    else:
        st.success("El plan cuadra: cada cliente objetivo tiene sus visitas.")

    if agenda is None:
        st.warning(
            "No hay clientes visitables con segmento completo (actual y potencial). "
            "Un P sin potencial queda fuera hasta que lo rellenes."
        )
    elif agenda.empty:
        st.info("No se asignaron visitas. Revisa el horizonte, las visitas manuales o los días laborables.")
    else:
        total_visits = len(agenda)
        clients_covered = agenda["Cliente"].nunique() if "Cliente" in agenda.columns else 0
        plan_days_count = agenda["Fecha"].nunique() if "Fecha" in agenda.columns else 0
        st.success(
            f"✅ Plan generado: **{total_visits}** visitas a **{clients_covered}** clientes "
            f"en {plan_days_count} días laborables"
        )
        col1, col2, col3 = st.columns(3)
        col1.metric("Visitas totales", total_visits)
        col2.metric("Clientes cubiertos", clients_covered)
        col3.metric("Promedio visitas/día", f"{total_visits / max(plan_days_count, 1):.1f}")

        st.subheader("📋 Agenda de Visitas")
        visible = agenda.drop(columns=["_id_interno"], errors="ignore")
        st.dataframe(visible, width="stretch", height=350)

        st.subheader("🗺️ Mapa de la ruta del día")
        if "Fecha" not in agenda.columns or agenda["Fecha"].empty:
            st.info("La agenda no trae fechas para el mapa.")
        else:
            fechas_disponibles = sorted(agenda["Fecha"].unique())
            dia_sel = st.selectbox(
                "Selecciona un día para ver el mapa",
                fechas_disponibles,
                key="dia_mapa",
            )
            dia_df = agenda[agenda["Fecha"] == dia_sel].copy()
            map_data = filas_mapa(agenda, dia_sel)
            if map_data:
                map_df = pd.DataFrame(map_data)
                st.map(map_df[["lat", "lon"]], zoom=10, width="stretch")
                st.caption(
                    f"Día {dia_sel}: {len(dia_df)} visitas · {len(map_data)} con ubicación en el mapa"
                )
                st.write("**Orden sugerido de visitas (por aparición):**")
                columnas = columnas_orden_dia(dia_df)
                if columnas:
                    st.dataframe(dia_df[columnas], width="stretch", hide_index=True)
            else:
                st.info("No hay coordenadas disponibles para las localidades de este día.")

    datos_plan = exportar_plan_excel(agenda, resumen, faltantes)
    st.download_button(
        label="⬇️ Descargar Plan en Excel",
        data=datos_plan,
        file_name=_nombre_plan(comercial, fecha),
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key="descarga_plan",
    )


# --- Main app ---
st.title("📅 Planificador de Visitas - MVP")
st.markdown(
    "**Plan de visitas por actual y potencial.** "
    "Edita el maestro, ajusta la matriz y genera la agenda."
)

if "clientes" not in st.session_state:
    try:
        st.session_state.clientes = cargar_maestro_inicial()
        st.session_state.origen_maestro = (
            "defecto" if os.path.isfile(ruta_csv_defecto()) else "vacio"
        )
    except Exception:
        st.session_state.clientes = asegurar_refs(maestro_vacio())
        st.session_state.origen_maestro = "vacio"
        st.session_state.error_carga = (
            "No se ha podido leer el maestro de arranque. "
            "Sube un CSV o un Excel, o añade filas en la tabla."
        )
if "matriz_frecuencias" not in st.session_state:
    st.session_state.matriz_frecuencias = dict(MATRIZ_FRECUENCIAS)
if st.session_state.pop("_reset_editor", False):
    st.session_state.pop("editor_clientes", None)

st.sidebar.header("⚙️ Parámetros configurables")

opciones = opciones_comercial(st.session_state.clientes)
if st.session_state.get("comercial_sel") not in opciones:
    st.session_state.comercial_sel = "Todos"
comercial_sel = st.sidebar.selectbox("Comercial", opciones, key="comercial_sel")

etiqueta_estrategia = st.sidebar.selectbox(
    "Estrategia de prioridad",
    list(ETIQUETAS_ESTRATEGIA),
    key="estrategia_sel",
    help="Crecer prioriza captar y hacer crecer. Defender clientes A adelanta a los AA'.",
)
estrategia = ETIQUETAS_ESTRATEGIA[etiqueta_estrategia]

with st.sidebar.expander("Matriz orientativa (actual × potencial, en semanas)"):
    st.caption("Semanas entre visitas. Se puede ajustar aquí, sin tocar el código.")
    tabla_matriz = matriz_a_tabla(st.session_state.matriz_frecuencias)
    matriz_editada = st.data_editor(
        tabla_matriz,
        key="editor_matriz",
        num_rows="fixed",
        hide_index=True,
        column_config=_config_matriz(),
    )
    nueva_matriz = tabla_a_matriz(matriz_editada)
    if nueva_matriz != st.session_state.matriz_frecuencias:
        st.session_state.matriz_frecuencias = nueva_matriz
        st.rerun()

horizonte = st.sidebar.slider(
    "Horizonte del plan (semanas)",
    min_value=4,
    max_value=26,
    value=12,
    key="horizonte",
    help=(
        "Si una frecuencia es mayor que este horizonte, solo entra la parte "
        "de clientes a la que le toca turno. El resto queda para el siguiente plan."
    ),
)
max_visitas = st.sidebar.slider(
    "Máximo de visitas por día",
    min_value=4,
    max_value=15,
    value=8,
    key="max_visitas",
)
st.sidebar.caption(
    texto_cupo_viernes(max_visitas)
    + ". El cupo del viernes es la mitad del máximo, redondeando hacia abajo."
)
agrupar_ruta = st.sidebar.checkbox(
    "Agrupar preferentemente por Ruta el mismo día",
    value=True,
    key="agrupar_ruta",
)
fecha_inicio = st.sidebar.date_input(
    "Fecha de inicio",
    datetime.today() + timedelta(days=1),
    key="fecha_inicio",
)
dias = st.sidebar.multiselect(
    "Días laborables",
    DIAS_LABORABLES,
    default=DIAS_LABORABLES,
    key="dias_laborables",
)

st.subheader("Carga del maestro")
uploaded = st.file_uploader(
    "Sube un CSV o Excel para reemplazar el maestro",
    type=["csv", "xlsx", "xls"],
    key="cargador_maestro",
    help="Siempre puedes subir un maestro editado. Sustituye la tabla de la sesión.",
)
if uploaded is not None:
    contenido = uploaded.getvalue()
    firma = (uploaded.name, hashlib.sha256(contenido).hexdigest())
    if firma != st.session_state.get("firma_carga"):
        try:
            st.session_state.clientes = leer_tabla(BytesIO(contenido), uploaded.name)
            st.session_state.firma_carga = firma
            st.session_state.origen_maestro = "subido"
            st.session_state.error_carga = ""
            st.session_state.plan_generated = False
            st.session_state._reset_editor = True
            st.rerun()
        except Exception:
            st.session_state.firma_carga = firma
            st.session_state.error_carga = (
                "No se ha podido leer el fichero. "
                "Tiene que ser un CSV o un Excel con la tabla de clientes."
            )

if st.session_state.get("error_carga"):
    st.error(st.session_state.error_carga)
elif st.session_state.get("origen_maestro") == "defecto":
    st.caption(
        "Maestro cargado al iniciar. "
        "Puedes sustituirlo cuando quieras subiendo otro CSV o Excel."
    )
elif st.session_state.get("origen_maestro") == "subido":
    st.caption("Maestro sustituido por el fichero subido. La tabla de la sesión es esta.")
elif len(st.session_state.clientes) == 0:
    st.warning("No hay un maestro cargado. Sube un CSV o Excel, o añade filas en la tabla.")

st.subheader("👥 Maestro de clientes")
st.caption(
    "Crea, modifica o borra filas. "
    "Actual y potencial son editables; el segmento (por ejemplo CA') es solo lectura. "
    "Los avisos se ven en la fila y se corrigen aquí mismo. "
    "Visitas recomendadas se recalculan con la matriz y el horizonte; "
    "visitas manual en blanco usa esa cifra, y 0 deja al cliente sin visitas. "
    "Si la frecuencia supera el horizonte, la columna Turno marca «Siguiente»: "
    "ese cliente queda para el siguiente plan y recomienda 0 visitas."
)
firma_calculo = (
    int(horizonte),
    fecha_inicio.isoformat(),
    tuple(
        sorted(
            (actual, potencial, int(semanas))
            for (actual, potencial), semanas in st.session_state.matriz_frecuencias.items()
        )
    ),
)
if st.session_state.get("firma_calculo") != firma_calculo:
    st.session_state.firma_calculo = firma_calculo
    st.session_state.pop("editor_clientes", None)
if comercial_sel != "Todos":
    st.caption(
        f"Mostrando los clientes de {comercial_sel}. "
        "El resto del maestro se conserva al guardar los cambios."
    )

vista = vista_editor(
    st.session_state.clientes,
    horizonte,
    st.session_state.matriz_frecuencias,
    comercial_sel,
    fecha_inicio,
)
n_siguiente = int((vista["turno"] == TURNO_SIGUIENTE).sum()) if "turno" in vista.columns else 0
if n_siguiente:
    st.caption(
        f"{n_siguiente} clientes quedan para el siguiente plan "
        "(0 visitas recomendadas). Una cifra en visitas manual sigue mandando."
    )
editado = st.data_editor(
    vista,
    key="editor_clientes",
    num_rows="dynamic",
    hide_index=True,
    height=460,
    column_config=_config_columnas(),
    disabled=list(COLUMNAS_SOLO_LECTURA),
    column_order=orden_columnas(vista),
)
nuevo = aplicar_edicion(st.session_state.clientes, editado, comercial_sel)
if not maestros_iguales(nuevo, st.session_state.clientes):
    st.session_state.clientes = nuevo
    st.session_state.plan_generated = False
    st.session_state._reset_editor = True
    st.rerun()

st.caption(f"Clientes en el maestro: {len(st.session_state.clientes)}")
csv_maestro = exportar_maestro_csv(st.session_state.clientes)
excel_maestro = exportar_maestro_excel(st.session_state.clientes)
col_csv, col_excel = st.columns(2)
col_csv.download_button(
    label="⬇️ Descargar maestro (CSV)",
    data=csv_maestro,
    file_name="maestro_clientes.csv",
    mime="text/csv",
    key="descarga_csv",
)
col_excel.download_button(
    label="⬇️ Descargar maestro (Excel)",
    data=excel_maestro,
    file_name="maestro_clientes.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    key="descarga_xlsx",
)

if st.button("🚀 Generar Plan de Visitas", type="primary", key="generar"):
    if not dias:
        st.warning("Elige al menos un día laborable.")
    else:
        resultado = planificar(
            st.session_state.clientes,
            comercial=comercial_sel,
            horizonte=horizonte,
            max_visitas=max_visitas,
            agrupar_ruta=agrupar_ruta,
            fecha_inicio=fecha_inicio,
            dias=dias,
            matriz=st.session_state.matriz_frecuencias,
            estrategia=estrategia,
        )
        st.session_state.resultado = resultado
        st.session_state.plan_generated = True
        st.session_state.plan_comercial = comercial_sel
        st.session_state.plan_fecha = fecha_inicio

if st.session_state.get("plan_generated") and st.session_state.get("resultado"):
    _mostrar_plan(
        st.session_state.resultado,
        st.session_state.get("plan_comercial", comercial_sel),
        st.session_state.get("plan_fecha", fecha_inicio),
    )

st.divider()
st.caption(
    "MVP para demostración. Acceso protegido. Sin clientes repetidos el mismo día. "
    "Incluye mapa aproximado por día."
)
