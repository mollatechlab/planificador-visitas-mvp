import ast
import hashlib
import importlib
import os
import sys
import types
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path

import pandas as pd
import streamlit as st

# --- Recarga de módulos locales ---
# Streamlit Community Cloud, al desplegar, sustituye los .py pero el proceso
# de Python sigue con la copia vieja de los módulos locales en sys.modules.
# app.py sí se vuelve a ejecutar y falla en `from interfaz import (...)` si esa
# copia no tiene los nombres nuevos. Aquí se recargan solo cuando el fichero
# cambió (o cuando no hay huella de lo que se cargó). Si no cambió, no se toca
# el módulo: otra ejecución de la pantalla no pierde rendimiento ni invalida st.cache.

_ATRIBUTO_HUELLA = "_huella_fuente_cargada"
_ORDEN_PREFERIDO = ("planificador", "interfaz")


def _raiz_app():
    return Path(__file__).resolve().parent


def _ruta_py(modulo):
    fichero = getattr(modulo, "__file__", None)
    if not fichero:
        return None
    ruta = Path(fichero)
    if ruta.suffix == ".pyc":
        if ruta.parent.name == "__pycache__":
            ruta = ruta.parent.parent / f"{ruta.name.split('.')[0]}.py"
        else:
            ruta = ruta.with_suffix(".py")
    if ruta.suffix != ".py":
        return None
    try:
        ruta = ruta.resolve()
    except OSError:
        return None
    if not ruta.is_file():
        return None
    return ruta


def _modulos_locales_cargados():
    raiz = _raiz_app()
    encontrados = []
    for nombre, modulo in list(sys.modules.items()):
        if not nombre or "." in nombre or not isinstance(modulo, types.ModuleType):
            continue
        ruta = _ruta_py(modulo)
        if ruta is None or ruta.parent != raiz or ruta.name == "app.py":
            continue
        if ruta.stem != nombre:
            continue
        encontrados.append((nombre, ruta))
    return encontrados


def _hash_fuente(ruta):
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def _huella_completa(ruta):
    datos = ruta.stat()
    return (datos.st_mtime_ns, datos.st_size, _hash_fuente(ruta))


def _fuente_obsoleta(modulo, ruta):
    """True si hay que recargar.

    La vía rápida es fecha de modificación y tamaño: si coinciden, no se lee
    el fichero. Si esa pareja cambió, el SHA-256 decide. Mismo contenido con
    otra fecha solo actualiza la huella. Sin huella (módulo arrastrado de un
    despliegue anterior) se considera obsoleto: la fecha del fichero ya es la
    nueva y no dice qué hay en memoria.
    """
    try:
        datos = ruta.stat()
    except OSError:
        return False
    stat = (datos.st_mtime_ns, datos.st_size)
    previa = getattr(modulo, _ATRIBUTO_HUELLA, None)
    if not isinstance(previa, tuple) or len(previa) != 3:
        return True
    if previa[0] == stat[0] and previa[1] == stat[1]:
        return False
    try:
        digest = _hash_fuente(ruta)
    except OSError:
        return True
    if previa[2] == digest:
        setattr(modulo, _ATRIBUTO_HUELLA, (stat[0], stat[1], digest))
        return False
    return True


def _anotar_huella(modulo, ruta):
    setattr(modulo, _ATRIBUTO_HUELLA, _huella_completa(ruta))


def _dependencias_locales(ruta, conocidos):
    try:
        arbol = ast.parse(ruta.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return set()
    deps = set()
    for nodo in ast.walk(arbol):
        modulos = []
        if isinstance(nodo, ast.Import):
            modulos = [alias.name for alias in nodo.names]
        elif isinstance(nodo, ast.ImportFrom) and nodo.level == 0 and nodo.module:
            modulos = [nodo.module]
        for modulo in modulos:
            base = modulo.split(".")[0]
            if base in conocidos:
                deps.add(base)
    return deps


def _grafo_local(rutas):
    conocidos = set(rutas)
    return {
        nombre: _dependencias_locales(ruta, conocidos) - {nombre}
        for nombre, ruta in rutas.items()
    }


def _orden_de_dependencias(deps):
    """Dependencias primero. A igualdad, planificador antes que interfaz."""
    preferencia = {nombre: indice for indice, nombre in enumerate(_ORDEN_PREFERIDO)}
    pendientes = set(deps)
    orden = []
    while pendientes:
        listos = [
            nombre
            for nombre in pendientes
            if deps.get(nombre, set()).isdisjoint(pendientes)
        ]
        if not listos:
            listos = list(pendientes)
        listos.sort(key=lambda nombre: (preferencia.get(nombre, len(preferencia)), nombre))
        elegido = listos[0]
        orden.append(elegido)
        pendientes.remove(elegido)
    return orden


def _con_dependientes(obsoletos, deps):
    inverso = {nombre: set() for nombre in deps}
    for nombre, bases in deps.items():
        for base in bases:
            inverso.setdefault(base, set()).add(nombre)
    cola = list(obsoletos)
    resultado = set(obsoletos)
    while cola:
        actual = cola.pop()
        for dependiente in inverso.get(actual, ()):
            if dependiente not in resultado:
                resultado.add(dependiente)
                cola.append(dependiente)
    return resultado


def recargar_modulos_locales_obsoletos():
    """Recarga módulos locales viejos. Devuelve los nombres recargados, en orden."""
    cargados = _modulos_locales_cargados()
    if not cargados:
        return []
    rutas = dict(cargados)
    obsoletos = [
        nombre
        for nombre, ruta in cargados
        if _fuente_obsoleta(sys.modules[nombre], ruta)
    ]
    if not obsoletos:
        return []
    deps = _grafo_local(rutas)
    a_recargar = _con_dependientes(obsoletos, deps)
    orden = [nombre for nombre in _orden_de_dependencias(deps) if nombre in a_recargar]
    recargados = []
    for nombre in orden:
        modulo = sys.modules.get(nombre)
        if modulo is None:
            continue
        importlib.reload(modulo)
        ruta = rutas.get(nombre)
        if ruta is not None and sys.modules.get(nombre) is not None:
            try:
                _anotar_huella(sys.modules[nombre], ruta)
            except OSError:
                pass
        recargados.append(nombre)
    return recargados


def marcar_modulos_recien_importados(ya_presentes):
    """Anota la huella de los módulos locales importados ahora, sin recargarlos."""
    for nombre, ruta in _modulos_locales_cargados():
        if nombre in ya_presentes:
            continue
        modulo = sys.modules.get(nombre)
        if modulo is None or getattr(modulo, _ATRIBUTO_HUELLA, None) is not None:
            continue
        try:
            _anotar_huella(modulo, ruta)
        except OSError:
            continue


# --- Fin recarga de módulos locales ---

# Antes de importar: si el proceso conserva módulos viejos, recargarlos.
_ya_importados = set(sys.modules)
recargar_modulos_locales_obsoletos()

from interfaz import (
    COLUMNAS_SOLO_LECTURA,
    DIAS_LABORABLES,
    ETIQUETAS_ESTRATEGIA,
    ETIQUETAS_REDONDEO,
    MATRIZ_FRECUENCIAS,
    aplicar_edicion,
    aplicar_propuesta,
    asegurar_refs,
    aviso_no_programadas,
    calcular_panel,
    cargar_maestro_inicial,
    columnas_orden_dia,
    configuracion_columnas,
    etiqueta_dia_mapa,
    exportar_maestro_csv,
    exportar_maestro_excel,
    exportar_plan_excel,
    fechas_agenda,
    filas_mapa,
    filtrar_agenda_dia,
    frase_saldo,
    leer_tabla,
    maestro_vacio,
    maestros_iguales,
    matriz_a_tabla,
    opciones_comercial,
    orden_columnas,
    periodos_a_tabla,
    periodos_iguales,
    periodos_viernes_defecto,
    planificar,
    promedio_visitas_por_comercial,
    ruta_csv_defecto,
    sincronizar_periodos_viernes,
    tabla_a_matriz,
    tabla_a_periodos,
    tabla_balance,
    tabla_preview,
    texto_caption_mapa,
    vista_editor,
)
from planificador import TURNO_SIGUIENTE, agenda_sin_internas

marcar_modulos_recien_importados(_ya_importados)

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
    no_programadas = resultado.get("no_programadas")
    total_no_programadas = int(resultado.get("visitas_no_programadas") or 0)

    st.subheader("Cuadre por comercial")
    st.caption(
        "Cada comercial tiene su propia agenda y su propio cupo, viernes incluido. "
        "Cuadra cuando cada cliente objetivo tiene todas sus visitas. "
        "Quien sale con turno Siguiente no es objetivo y no aparece en qué falta. "
        "Si una visita no cabe con la separación de su frecuencia, no se programa "
        "y cuenta como pendiente."
    )
    st.dataframe(resumen, hide_index=True, width="stretch")

    aviso = aviso_no_programadas(total_no_programadas)
    if aviso:
        st.warning(aviso)
        st.subheader("Visitas no programadas")
        st.caption(
            "Por cliente: visitas objetivo, programadas y no programadas. "
            "El motivo es «separación mínima», «sin huecos» o «ruta»."
        )
        st.dataframe(no_programadas, hide_index=True, width="stretch")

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
        plan_days_count = len(fechas_agenda(agenda))
        promedios = promedio_visitas_por_comercial(agenda)
        st.success(
            f"✅ Plan generado: **{total_visits}** visitas a **{clients_covered}** clientes "
            f"en {plan_days_count} días laborables"
        )
        col1, col2, col3 = st.columns(3)
        col1.metric("Visitas totales", total_visits)
        col2.metric("Clientes cubiertos", clients_covered)
        if promedios["varios"]:
            col3.metric(
                "Promedio visitas/día por comercial",
                f"{promedios['valor']:.1f}",
            )
        else:
            col3.metric("Promedio visitas/día", f"{promedios['valor']:.1f}")
        if promedios["varios"]:
            detalle = ", ".join(
                f"{nombre} {valor:.1f}"
                for nombre, valor in promedios["por_comercial"].items()
            )
            st.caption(f"Promedio de visitas por día de cada comercial: {detalle}.")

        st.subheader("📋 Agenda de Visitas")
        visible = agenda_sin_internas(agenda)
        st.dataframe(visible, width="stretch", height=350)

        st.subheader("🗺️ Mapa de la ruta del día")
        fechas_disponibles = fechas_agenda(agenda)
        if not fechas_disponibles:
            st.info("La agenda no trae fechas para el mapa.")
        else:
            dia_sel = st.selectbox(
                "Selecciona un día para ver el mapa",
                fechas_disponibles,
                format_func=etiqueta_dia_mapa,
                key="dia_mapa",
            )
            dia_df = filtrar_agenda_dia(agenda, dia_sel)
            map_data = filas_mapa(agenda, dia_sel)
            if map_data:
                map_df = pd.DataFrame(map_data)
                st.map(map_df[["lat", "lon"]], zoom=10, width="stretch")
                st.caption(texto_caption_mapa(agenda, dia_sel, len(map_data)))
                st.write("**Orden sugerido de visitas (por aparición):**")
                columnas = columnas_orden_dia(dia_df)
                if columnas:
                    visibles_dia = agenda_sin_internas(dia_df)
                    st.dataframe(visibles_dia[columnas], width="stretch", hide_index=True)
            else:
                st.info("No hay coordenadas disponibles para las localidades de este día.")

    datos_plan = exportar_plan_excel(agenda, resumen, faltantes, no_programadas)
    st.download_button(
        label="⬇️ Descargar Plan en Excel",
        data=datos_plan,
        file_name=_nombre_plan(comercial, fecha),
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key="descarga_plan",
    )


def _clave_ui(texto):
    limpio = "".join(caracter.lower() if caracter.isalnum() else "-" for caracter in str(texto))
    partes = [parte for parte in limpio.split("-") if parte]
    return "-".join(partes) or "x"


def _config_periodos(max_visitas):
    referencia = st.column_config.TextColumn("Id", disabled=True)
    referencia["hidden"] = True
    return {
        "nombre": st.column_config.TextColumn("Nombre", width="small"),
        "inicio": st.column_config.TextColumn(
            "Inicio (día/mes)",
            help="Día y mes, por ejemplo 1/10. El periodo se repite cada año.",
            width="small",
        ),
        "fin": st.column_config.TextColumn(
            "Fin (día/mes)",
            help="Día y mes, por ejemplo 31/3. Puede cruzar el cambio de año.",
            width="small",
        ),
        "visitas": st.column_config.NumberColumn(
            "Visitas del viernes",
            min_value=0,
            max_value=int(max_visitas),
            step=1,
            help="Cupo de los viernes de este periodo. 0 es un viernes sin visitas.",
            width="small",
        ),
        "_id": referencia,
    }


def _mostrar_panel_cuadre(horizonte, max_visitas, periodos, fecha_inicio, dias, estrategia, redondeo):
    panel = calcular_panel(
        st.session_state.clientes,
        horizonte=horizonte,
        max_visitas=max_visitas,
        fecha_inicio=fecha_inicio,
        dias=dias,
        matriz=st.session_state.matriz_frecuencias,
        estrategia=estrategia,
        redondeo=redondeo,
        periodos_viernes=periodos,
    )
    st.subheader("Panel de cuadre")
    st.caption(
        "Saldo en vivo: huecos del horizonte menos visitas a realizar. "
        "Si el número es negativo hay visitas por encima del cupo y el delta sale en rojo. "
        "Se recalcula al cambiar un parámetro o la tabla. "
        "Usa todo el maestro, también si arriba solo se ve un comercial."
    )
    bloques = list(panel["por_comercial"].items())
    bloques.append(("Total", panel["resumen"]))
    if panel["por_comercial"]:
        columnas = st.columns(min(len(bloques), 4))
        for indice, (nombre, info) in enumerate(bloques):
            saldo = int(info["saldo"])
            with columnas[indice % len(columnas)]:
                st.metric(nombre, frase_saldo(saldo), delta=saldo)
                if saldo < 0:
                    st.markdown(":red[Por encima del cupo]")
    else:
        st.info("No hay comerciales en el maestro.")
    st.dataframe(tabla_balance(panel), hide_index=True, width="stretch")

    aviso = st.session_state.pop("aviso_propuesta", "")
    if aviso:
        st.success(aviso)

    st.subheader("Propuestas")
    st.caption(
        "Nada cambia el maestro hasta que pulses Aceptar. "
        "Descartar solo oculta esa propuesta. "
        "Al aceptar, el saldo de arriba pasa a ser el resultante."
    )
    descartadas = set(st.session_state.get("propuestas_descartadas", []))
    visibles = [propuesta for propuesta in panel["propuestas"] if propuesta["id"] not in descartadas]
    hay_exceso = any(int(info["saldo"]) < 0 for info in panel["por_comercial"].values())
    hay_ocioso = any(int(info["saldo"]) > 0 for info in panel["por_comercial"].values())
    if not visibles:
        if panel["propuestas"]:
            st.caption("Has descartado las propuestas de este cuadre.")
        elif hay_exceso:
            st.info(
                "Hay comerciales por encima del cupo, pero no cabe una propuesta: "
                "o no se puede quitar una visita sin bajar de 1, "
                "o ningún otro comercial tiene huecos para absorber el traslado entero."
            )
        elif hay_ocioso:
            st.info(
                "Hay huecos libres, pero ningún cliente visitable con datos completos "
                "puede recibir otra visita respetando la separación mínima."
            )
        else:
            st.caption("Nadie está por encima del cupo ni tiene huecos libres. No hay propuestas.")
        return

    for propuesta in visibles:
        _pintar_propuesta(propuesta)


def _pintar_propuesta(propuesta):
    tipo = propuesta["tipo"]
    comercial = propuesta["comercial"]
    destino = propuesta.get("destino") or ""
    clave = f"{tipo}-{_clave_ui(comercial)}-{_clave_ui(destino or 'origen')}"
    if tipo == "reducir":
        st.markdown(f"**Quitar 1 visita a clientes de {comercial}**")
        texto = (
            f"Se baja 1 visita a {propuesta['clientes_afectados']} clientes de menor prioridad "
            f"({propuesta['visitas_afectadas']} visitas). "
            f"El exceso es {propuesta['exceso']}. No se baja de 1 visita."
        )
        if not propuesta["cubre_exceso"]:
            texto += " Con esto no se cubre todo el exceso. Se puede aceptar y volver a proponer."
    elif tipo == "anadir":
        st.markdown(f"**Añadir visitas a clientes de {comercial}**")
        n_visitas = int(propuesta["visitas_afectadas"])
        n_clientes = int(propuesta["clientes_afectados"])
        n_huecos = int(propuesta["exceso"])
        verbo = "añade" if n_visitas == 1 else "añaden"
        palabra_visita = "visita" if n_visitas == 1 else "visitas"
        palabra_cliente = "cliente" if n_clientes == 1 else "clientes"
        palabra_hueco = "hueco libre" if n_huecos == 1 else "huecos libres"
        texto = (
            f"Se {verbo} {n_visitas} {palabra_visita} a "
            f"{n_clientes} {palabra_cliente} de mayor prioridad, "
            f"de una en una y por turnos. Hay {n_huecos} {palabra_hueco}. "
            "No se pasa de lo que cabe con la separación mínima."
        )
        if not propuesta["cubre_exceso"]:
            texto += " Con esto no se llenan todos los huecos."
    else:
        st.markdown(f"**Mover clientes de {comercial} a {destino}**")
        texto = (
            f"Se mueven {propuesta['clientes_afectados']} clientes "
            f"({propuesta['visitas_afectadas']} visitas), los menos posibles entre los de menor prioridad. "
            "El destino tiene huecos suficientes."
        )
    texto += (
        f" Saldo de {comercial}: ahora {frase_saldo(propuesta['saldo_antes'])}; "
        f"tras aceptar, {frase_saldo(propuesta['saldo_despues'])}."
    )
    if tipo == "mover":
        texto += (
            f" {destino}: ahora {frase_saldo(propuesta['destino_saldo_antes'])}; "
            f"tras aceptar, {frase_saldo(propuesta['destino_saldo_despues'])}."
        )
    st.write(texto)
    st.dataframe(
        tabla_preview(propuesta),
        hide_index=True,
        width="stretch",
        key=f"preview-{clave}",
    )
    col_aceptar, col_descartar = st.columns(2)
    if col_aceptar.button("Aceptar", key=f"aceptar-{clave}", type="primary"):
        st.session_state.clientes = aplicar_propuesta(st.session_state.clientes, propuesta)
        st.session_state.plan_generated = False
        st.session_state._reset_editor = True
        if tipo == "mover":
            st.session_state.aviso_propuesta = (
                f"Propuesta aceptada. {comercial} pasa de {frase_saldo(propuesta['saldo_antes'])} "
                f"a {frase_saldo(propuesta['saldo_despues'])}. "
                f"{destino} pasa de {frase_saldo(propuesta['destino_saldo_antes'])} "
                f"a {frase_saldo(propuesta['destino_saldo_despues'])}."
            )
        else:
            st.session_state.aviso_propuesta = (
                f"Propuesta aceptada. {comercial} pasa de {frase_saldo(propuesta['saldo_antes'])} "
                f"a {frase_saldo(propuesta['saldo_despues'])}."
            )
        st.rerun()
    if col_descartar.button("Descartar", key=f"descartar-{clave}"):
        lista = list(st.session_state.get("propuestas_descartadas", []))
        if propuesta["id"] not in lista:
            lista.append(propuesta["id"])
        st.session_state.propuestas_descartadas = lista[-200:]
        st.rerun()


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

etiqueta_redondeo = st.sidebar.selectbox(
    "Redondeo de visitas recomendadas",
    list(ETIQUETAS_REDONDEO),
    key="redondeo_sel",
    help=(
        "Hacia arriba es el cálculo actual. "
        "Al más cercano usa el entero más próximo: el ,5 sube. "
        "Si el cliente entra en este plan, no baja de 1 visita."
    ),
)
redondeo = ETIQUETAS_REDONDEO[etiqueta_redondeo]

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
if "periodos_viernes" not in st.session_state:
    st.session_state.periodos_viernes = periodos_viernes_defecto(max_visitas)
else:
    sincronizados = sincronizar_periodos_viernes(st.session_state.periodos_viernes, max_visitas)
    if not periodos_iguales(sincronizados, st.session_state.periodos_viernes):
        st.session_state.periodos_viernes = sincronizados
        st.session_state.pop("editor_periodos", None)
tabla_periodos = periodos_a_tabla(st.session_state.periodos_viernes)
periodos_editados = st.sidebar.data_editor(
    tabla_periodos,
    key="editor_periodos",
    num_rows="dynamic",
    hide_index=True,
    column_config=_config_periodos(max_visitas),
    column_order=["nombre", "inicio", "fin", "visitas", "_id"],
)
periodos_viernes, avisos_periodos = tabla_a_periodos(
    periodos_editados,
    st.session_state.periodos_viernes,
    max_visitas,
)
if not periodos_iguales(periodos_viernes, st.session_state.periodos_viernes):
    st.session_state.periodos_viernes = periodos_viernes
    st.session_state.pop("editor_periodos", None)
    st.rerun()
for aviso in avisos_periodos:
    st.sidebar.error(aviso)
st.sidebar.caption(
    "Invierno (1/10–31/3): 0 visitas el viernes. "
    "Verano (1/4–30/9): la mitad del máximo, hacia abajo. "
    "Se repiten cada año. Un viernes fuera de todo periodo usa esa mitad. "
    "Si dos periodos se pisan, cuenta el de más arriba."
)
agrupar_ruta = st.sidebar.checkbox(
    "Agrupar preferentemente por Ruta el mismo día",
    value=True,
    key="agrupar_ruta",
)
fecha_inicio = st.sidebar.date_input(
    "Fecha de inicio",
    datetime.today() + timedelta(days=1),
    format="DD/MM/YYYY",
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
    redondeo,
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
    redondeo,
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

_mostrar_panel_cuadre(
    horizonte,
    max_visitas,
    st.session_state.periodos_viernes,
    fecha_inicio,
    dias,
    estrategia,
    redondeo,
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
            redondeo=redondeo,
            periodos_viernes=st.session_state.periodos_viernes,
        )
        st.session_state.resultado = resultado
        st.session_state.plan_generated = True
        st.session_state.plan_comercial = comercial_sel
        st.session_state.plan_fecha = fecha_inicio

if st.session_state.get("plan_generated") and st.session_state.get("resultado"):
    if st.session_state.get("plan_comercial") != comercial_sel:
        st.info(
            "Has cambiado de comercial. Pulsa «🚀 Generar Plan de Visitas» "
            "para generar el plan de nuevo."
        )
    else:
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
