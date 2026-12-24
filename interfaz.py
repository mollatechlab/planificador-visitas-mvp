"""Preparación, edición y exportación del maestro para la pantalla.

La app de Streamlit llama a estas funciones. No leen `clientes_limpios.csv`
salvo que se les pase esa ruta: los tests usan solo tablas ficticias.
"""

from __future__ import annotations

import math
import os
import unicodedata
from datetime import date, timedelta
from io import BytesIO

import pandas as pd

from planificador import (
    AYUDA_COLUMNAS,
    COLUMNAS_AGENDA,
    COLUMNAS_NO_PROGRAMADAS,
    MATRIZ_FRECUENCIAS,
    agenda_sin_internas,
    asignar_id_interno,
    cuadrar_cobertura,
    cupo_diario,
    etiqueta_dia_mapa,
    fechas_agenda,
    filtrar_agenda_dia,
    generar_plan_detallado,
    normalizar_segmento,
    panel_de_cuadre,
    periodos_solapados,
    periodos_viernes_defecto,
    preparar_clientes,
    resolver_cupo_viernes,
    segmentar_clientes,
    sincronizar_periodos_viernes,
    validar_filas,
)

OPCIONES_ACTUAL = ["A", "B", "C", "P"]
OPCIONES_POTENCIAL = ["", "A", "B", "C"]
ORDEN_ACTUAL = ["C", "P", "B", "A"]
ORDEN_POTENCIAL = ["A", "B", "C"]

ETIQUETAS_ESTRATEGIA = {
    "Crecer (por defecto)": "crecer",
    "Defender clientes A": "defender_a",
}

ETIQUETAS_REDONDEO = {
    "Hacia arriba": "arriba",
    "Al más cercano": "cercano",
}

DIAS_LABORABLES = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"]

# Columnas que se recalculan al pintar. No se guardan en el maestro ni en la descarga.
COLUMNAS_CALCULADAS = (
    "dato_incompleto",
    "segmento",
    "visitas_recomendadas",
    "turno",
    "avisos",
    "freq_semanas",
    "visitas_a_realizar",
    "prioridad",
    "_id_interno",
    "_comercial",
)

COLUMNAS_SOLO_LECTURA = ("segmento", "visitas_recomendadas", "turno", "avisos", "_ref")

COLUMNAS_TEXTO = (
    "comercial",
    "codigo",
    "nombre_comercial",
    "localidad",
    "ruta",
    "observaciones",
)

COLUMNAS_VISIBLES = (
    "comercial",
    "nombre_comercial",
    "codigo",
    "localidad",
    "ruta",
    "actual",
    "potencial",
    "segmento",
    "visitas_recomendadas",
    "turno",
    "visitas_manual",
    "avisos",
    "visitable",
    "observaciones",
)

HOJAS_PLAN = ("Agenda", "Cuadre", "Faltantes", "No programadas")

COLUMNAS_NO_PROGRAMADAS_VISIBLES = (
    "Comercial",
    "Código",
    "Cliente",
    "Visitas objetivo",
    "Programadas",
    "No programadas",
    "Motivo",
)

COLUMNAS_CUADRE = (
    "Comercial",
    "Clientes objetivo",
    "Clientes cubiertos",
    "Visitas objetivo",
    "Visitas planificadas",
    "Cuadra",
    "Huecos disponibles",
    "Saldo de huecos",
    "% de carga",
    "Estado",
)

COLUMNAS_FALTANTES = (
    "Comercial",
    "Cliente",
    "Actual",
    "Potencial",
    "Visitas objetivo",
    "Planificadas",
    "Faltantes",
)

COLUMNAS_BALANCE = (
    "Comercial",
    "Huecos",
    "Visitas a realizar",
    "Saldo",
    "Estado",
)

COLUMNAS_PREVIEW_REDUCIR = (
    "Cliente",
    "Actual",
    "Potencial",
    "Ruta",
    "Visitas ahora",
    "Visitas tras aceptar",
)

COLUMNAS_PREVIEW_MOVER = (
    "Cliente",
    "Actual",
    "Potencial",
    "Ruta",
    "Visitas",
    "Pasa a",
)

# Coordenadas aproximadas. La clave de búsqueda ignora mayúsculas y tildes.
LOCALIDAD_COORDS = {
    "VALENCIA": (39.4699, -0.3763),
    "ALFAFAR": (39.4233, -0.3898),
    "BENETUSER": (39.4250, -0.3961),
    "CATARROJA": (39.4000, -0.4000),
    "TORRENT": (39.4361, -0.4653),
    "SILLA": (39.3619, -0.4122),
    "PAIPORTA": (39.4281, -0.4177),
    "MASSANASA": (39.4083, -0.3986),
    "ALDAIA": (39.4639, -0.4606),
    "PICASSENT": (39.3617, -0.4617),
    "DENIA": (38.8408, 0.1057),
    "GANDIA": (38.9667, -0.1833),
    "ALCOY": (38.7055, -0.4743),
    "CALPE": (38.6457, 0.0494),
    "ALZIRA": (39.1517, -0.4350),
    "CARLET": (39.2267, -0.5217),
    "PATERNA": (39.5028, -0.4406),
    "MISLATA": (39.4750, -0.4181),
    "BURJASSOT": (39.5097, -0.4111),
    "MANISES": (39.4917, -0.4611),
    "QUART DE POBLET": (39.4833, -0.4417),
    "CASTELLON": (39.9864, -0.0513),
    "VILLAJOYOSA": (38.5072, -0.2328),
    "BENICARLO": (40.4167, 0.4167),
    "PEGO": (38.8417, -0.1167),
    "OLIVA": (38.9194, -0.1214),
    "BENIPARREL": (39.3833, -0.4111),
    "ALCASSER": (39.3667, -0.4417),
    "ALMUSSAFES": (39.2917, -0.4167),
    "BENIFAIO": (39.2833, -0.4250),
    "SEDAVI": (39.4250, -0.3833),
    "MELIANA": (39.5278, -0.3486),
    "PUZOL": (39.6167, -0.3000),
    "MASSAMAGREL": (39.5667, -0.3333),
    "RAFELBUNYOL": (39.5917, -0.3333),
    "FOIOS": (39.5389, -0.3569),
    "MUSEROS": (39.5667, -0.3417),
    "VINAROZ": (40.4700, 0.4740),
    "ALCOCÉBER": (40.2500, 0.2833),
    "OROPESA": (40.0917, 0.1333),
    "PEÑISCOLA": (40.3583, 0.4083),
    "TORREBLANCA": (40.2167, 0.2000),
}


def _viernes_de_referencia():
    dia = date(2026, 1, 1)
    while dia.weekday() != 4:
        dia += timedelta(days=1)
    return dia


_VIERNES = _viernes_de_referencia()


def _vacio(valor):
    if valor is None:
        return True
    if isinstance(valor, str):
        return False
    try:
        return bool(pd.isna(valor))
    except (TypeError, ValueError):
        return False


def _texto(valor):
    if _vacio(valor):
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    if isinstance(valor, int) and not isinstance(valor, bool):
        return str(valor)
    texto = str(valor).strip()
    if texto.lower() == "nan":
        return ""
    if texto.endswith(".0") and texto[:-2].isdigit():
        return texto[:-2]
    return texto


def _ref_texto(valor):
    texto = _texto(valor)
    return "" if texto.lower() == "none" else texto


def visitas_manual_o_vacio(valor):
    """Entero ≥ 0, o vacío si no hay un número válido. El 0 se conserva."""
    if isinstance(valor, bool) or _vacio(valor):
        return pd.NA
    if isinstance(valor, str):
        texto = valor.strip().replace(",", ".")
        if not texto:
            return pd.NA
        valor = texto
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return pd.NA
    if math.isnan(numero) or numero < 0:
        return pd.NA
    return int(numero)


def _visitable(valor):
    if isinstance(valor, bool):
        return valor
    if _vacio(valor):
        return True
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        if isinstance(valor, float) and math.isnan(valor):
            return True
        return bool(valor)
    texto = str(valor).strip().casefold()
    if texto in {"", "nan", "none"}:
        return True
    if texto in {"1", "true", "verdadero", "si", "sí", "yes", "y"}:
        return True
    if texto in {"0", "false", "falso", "no", "n"}:
        return False
    return True


def ruta_csv_defecto():
    """Ruta del maestro que se intenta abrir al arrancar.

    `PLANIFICADOR_CSV` permite apuntar a otro fichero (los tests lo usan
    para no abrir el maestro real).
    """
    return os.environ.get("PLANIFICADOR_CSV", "clientes_limpios.csv")


def texto_cupo_viernes(max_visitas, cupo_viernes=None):
    """Texto del cupo efectivo del viernes.

    Sin segundo argumento es la mitad del máximo, hacia abajo.
    """
    cupo = cupo_diario(_VIERNES, int(max_visitas), cupo_viernes)
    return f"Viernes: {cupo} visitas/día"


def cupo_viernes_efectivo(max_visitas, cupo_actual, max_anterior):
    """Cupo del viernes que debe mostrar la barra.

    Si no hay cifra, o la que hay es la mitad del máximo anterior, se usa
    la mitad del máximo nuevo. Una cifra puesta a mano se conserva y se
    recorta a 0..máximo.
    """
    maximo = int(max_visitas)
    defecto = resolver_cupo_viernes(maximo, None)
    if cupo_actual is None:
        return defecto
    cupo = int(cupo_actual)
    if max_anterior is not None and int(max_anterior) != maximo:
        if cupo == resolver_cupo_viernes(int(max_anterior), None):
            return defecto
    return resolver_cupo_viernes(maximo, cupo)


COLUMNAS_PERIODOS = ("nombre", "inicio", "fin", "visitas", "_id")


def _parse_dia_mes(valor):
    """Lee un día/mes. None si no es una fecha real (el 29/2 sí vale)."""
    if isinstance(valor, bool) or _vacio(valor):
        return None
    texto = str(valor).strip().lower()
    if not texto or texto == "nan":
        return None
    texto = texto.replace("-", "/").replace(".", "/").replace(" ", "")
    partes = texto.split("/")
    if len(partes) != 2 or not partes[0].isdigit() or not partes[1].isdigit():
        return None
    dia = int(partes[0])
    mes = int(partes[1])
    try:
        date(2024, mes, dia)
    except ValueError:
        return None
    return dia, mes


def _texto_dia_mes(dia, mes):
    return f"{int(dia)}/{int(mes)}"


def _id_periodo_nuevo(usados):
    cursor = 1
    while f"p{cursor}" in usados:
        cursor += 1
    identificador = f"p{cursor}"
    usados.add(identificador)
    return identificador


def periodos_a_tabla(periodos):
    """Tabla de la barra: nombre, inicio, fin y visitas del viernes."""
    filas = []
    for periodo in periodos:
        if periodo.get("inicio_texto"):
            inicio = str(periodo["inicio_texto"])
        elif periodo.get("dia_inicio") and periodo.get("mes_inicio"):
            inicio = _texto_dia_mes(periodo["dia_inicio"], periodo["mes_inicio"])
        else:
            inicio = ""
        if periodo.get("fin_texto"):
            fin = str(periodo["fin_texto"])
        elif periodo.get("dia_fin") and periodo.get("mes_fin"):
            fin = _texto_dia_mes(periodo["dia_fin"], periodo["mes_fin"])
        else:
            fin = ""
        filas.append(
            {
                "nombre": periodo.get("nombre") or "",
                "inicio": inicio,
                "fin": fin,
                "visitas": int(periodo.get("visitas") or 0),
                "_id": periodo.get("id") or "",
            }
        )
    if not filas:
        return pd.DataFrame(columns=list(COLUMNAS_PERIODOS))
    return pd.DataFrame(filas, columns=list(COLUMNAS_PERIODOS))


def tabla_a_periodos(tabla, anteriores, max_visitas):
    """Lee la tabla editada. Devuelve periodos y avisos, sin aplicar el solape.

    Un número distinto del que ya tenía el periodo deja de seguir al defecto.
    Una fila nueva sin número usa la mitad del máximo y la sigue.
    """
    maximo = int(max_visitas)
    previos = {periodo.get("id"): periodo for periodo in anteriores or []}
    usados = set(previos)
    periodos = []
    avisos = []
    if tabla is None or len(tabla) == 0:
        return [], avisos
    registros = tabla.to_dict(orient="records")
    for indice, row in enumerate(registros):
        identificador = _ref_texto(row.get("_id", "")) if "_id" in row else ""
        previo = previos.get(identificador) if identificador else None
        if previo is None and not identificador and indice < len(anteriores or []):
            previo = (anteriores or [])[indice]
            identificador = previo.get("id") or ""
        if identificador in {periodo.get("id") for periodo in periodos}:
            previo = None
            identificador = ""
        if not identificador:
            identificador = _id_periodo_nuevo(usados)
        else:
            usados.add(identificador)
        nombre = _texto(row.get("nombre", "")) or (previo.get("nombre") if previo else "") or f"Periodo {indice + 1}"
        inicio_txt = _texto(row.get("inicio", ""))
        fin_txt = _texto(row.get("fin", ""))
        inicio = _parse_dia_mes(inicio_txt)
        fin = _parse_dia_mes(fin_txt)
        visitas_leidas = visitas_manual_o_vacio(row.get("visitas"))
        if previo is not None and not _vacio(visitas_leidas) and int(visitas_leidas) == int(previo.get("visitas", -1)):
            defecto = previo.get("defecto") or "fijo"
        elif _vacio(visitas_leidas):
            defecto = "mitad"
        elif previo is not None and previo.get("defecto") == "cero" and int(visitas_leidas) == 0:
            defecto = "cero"
        elif int(visitas_leidas) == maximo // 2 and (previo is None or previo.get("defecto") == "mitad"):
            defecto = "mitad"
        else:
            defecto = "fijo"
        if defecto == "mitad":
            visitas = maximo // 2
        elif defecto == "cero":
            visitas = 0
        else:
            visitas = resolver_cupo_viernes(maximo, 0 if _vacio(visitas_leidas) else visitas_leidas)
        valido = inicio is not None and fin is not None
        if not valido:
            avisos.append(
                f"«{nombre}» tiene una fecha que no es un día/mes válido. Ese periodo no se aplica."
            )
        periodo = {
            "id": identificador,
            "nombre": nombre,
            "dia_inicio": None if inicio is None else inicio[0],
            "mes_inicio": None if inicio is None else inicio[1],
            "dia_fin": None if fin is None else fin[0],
            "mes_fin": None if fin is None else fin[1],
            "inicio_texto": inicio_txt or ("" if inicio is None else _texto_dia_mes(*inicio)),
            "fin_texto": fin_txt or ("" if fin is None else _texto_dia_mes(*fin)),
            "visitas": int(visitas),
            "defecto": defecto,
            "valido": valido,
        }
        if valido:
            periodo["inicio_texto"] = _texto_dia_mes(*inicio)
            periodo["fin_texto"] = _texto_dia_mes(*fin)
        periodos.append(periodo)
    for primero, segundo in periodos_solapados(periodos):
        avisos.append(
            f"«{primero}» y «{segundo}» se solapan. Cuenta el que está más arriba."
        )
    return periodos, avisos


def periodos_iguales(izquierdos, derechos):
    if len(izquierdos) != len(derechos):
        return False
    campos = (
        "id",
        "nombre",
        "dia_inicio",
        "mes_inicio",
        "dia_fin",
        "mes_fin",
        "inicio_texto",
        "fin_texto",
        "visitas",
        "defecto",
        "valido",
    )
    for izquierdo, derecho in zip(izquierdos, derechos):
        for campo in campos:
            if izquierdo.get(campo) != derecho.get(campo):
                return False
    return True


def periodos_aplicables(periodos):
    """Los que el motor puede usar, en el orden de la tabla."""
    return [periodo for periodo in periodos if periodo.get("valido", True)]


def etiqueta_comercial(valor):
    texto = _texto(valor)
    return texto or "Sin comercial"


def codigo_segmento(actual, potencial):
    """Código combinado de solo lectura, por ejemplo `CA'`."""
    actual_n = normalizar_segmento(actual)
    potencial_n = normalizar_segmento(potencial)
    if actual_n in OPCIONES_ACTUAL and potencial_n in {"A", "B", "C"}:
        return f"{actual_n}{potencial_n}'"
    if actual_n in OPCIONES_ACTUAL:
        return actual_n
    return ""


def maestro_vacio():
    columnas = [
        "comercial",
        "codigo",
        "nombre_comercial",
        "localidad",
        "ruta",
        "actual",
        "potencial",
        "visitable",
        "observaciones",
        "visitas_manual",
        "_ref",
    ]
    return pd.DataFrame(columns=columnas)


def _como_texto(df, columnas):
    """Fuerza dtype de texto. Una tabla vacía no puede quedar como float."""
    salida = df.copy()
    for columna in columnas:
        salida[columna] = salida[columna].astype("string").fillna("")
    return salida


def _quitar_calculadas(df):
    quitar = [columna for columna in COLUMNAS_CALCULADAS if columna in df.columns]
    if not quitar:
        return df
    return df.drop(columns=quitar)


def normalizar_maestro(df):
    """Copia con `actual` y `potencial` normalizados y el resto de campos editables.

    No rellena `_ref`: una referencia vacía marca una fila nueva del editor.
    """
    if df is None:
        return maestro_vacio()
    if not isinstance(df, pd.DataFrame):
        raise TypeError("El maestro tiene que ser una tabla.")
    if df.empty and len(df.columns) == 0:
        return maestro_vacio()

    trabajo = _quitar_calculadas(df.copy())
    segmentado = segmentar_clientes(trabajo)
    if "dato_incompleto" in segmentado.columns:
        segmentado = segmentado.drop(columns=["dato_incompleto"])

    for columna in COLUMNAS_TEXTO:
        if columna not in segmentado.columns:
            segmentado[columna] = ""
        else:
            segmentado[columna] = [_texto(valor) for valor in segmentado[columna]]

    segmentado["actual"] = [
        valor if valor in OPCIONES_ACTUAL else ""
        for valor in (normalizar_segmento(v) for v in segmentado["actual"])
    ]
    segmentado["potencial"] = [
        valor if valor in {"A", "B", "C"} else ""
        for valor in (normalizar_segmento(v) for v in segmentado["potencial"])
    ]
    if "visitable" not in segmentado.columns:
        segmentado["visitable"] = True
    segmentado["visitable"] = [_visitable(valor) for valor in segmentado["visitable"]]
    if "visitas_manual" not in segmentado.columns:
        segmentado["visitas_manual"] = pd.NA
    segmentado["visitas_manual"] = [
        visitas_manual_o_vacio(valor) for valor in segmentado["visitas_manual"]
    ]
    if "_ref" in segmentado.columns:
        segmentado["_ref"] = [_ref_texto(valor) for valor in segmentado["_ref"]]
    else:
        segmentado["_ref"] = ""
    segmentado = segmentado.reset_index(drop=True)
    return _como_texto(
        segmentado,
        [columna for columna in (*COLUMNAS_TEXTO, "actual", "potencial", "_ref") if columna in segmentado.columns],
    )


def asegurar_refs(df):
    """Copia con `_ref` única y no vacía en cada fila."""
    salida = normalizar_maestro(df)
    usados = set()
    final = []
    for valor in salida["_ref"]:
        texto = _ref_texto(valor)
        if texto and texto not in usados:
            usados.add(texto)
            final.append(texto)
        else:
            final.append(None)
    cursor = 0
    for indice, texto in enumerate(final):
        if texto is not None:
            continue
        while f"f{cursor}" in usados:
            cursor += 1
        final[indice] = f"f{cursor}"
        usados.add(f"f{cursor}")
        cursor += 1
    salida["_ref"] = final
    return salida


def _leer_frame(origen, nombre):
    nombre_l = (nombre or "").lower()
    if nombre_l.endswith(".csv"):
        return pd.read_csv(origen)
    if nombre_l.endswith((".xlsx", ".xls", ".xlsm")):
        return pd.read_excel(origen)
    raise ValueError("El maestro tiene que ser un CSV o un Excel (.csv, .xlsx, .xls).")


def leer_tabla(origen, nombre=None):
    """Lee un CSV o Excel y lo deja listo para editar (`actual`, `potencial`, refs)."""
    if nombre is None:
        if isinstance(origen, (str, os.PathLike)):
            nombre = os.fspath(origen)
        else:
            nombre = getattr(origen, "name", "") or ""
    frame = _leer_frame(origen, nombre)
    if "_ref" in frame.columns:
        frame = frame.drop(columns=["_ref"])
    return asegurar_refs(frame)


def cargar_maestro_inicial():
    """Maestro de arranque: el CSV por defecto si existe; si no, una tabla vacía."""
    ruta = ruta_csv_defecto()
    if ruta and os.path.isfile(ruta):
        return leer_tabla(ruta)
    return asegurar_refs(maestro_vacio())


def opciones_comercial(df):
    maestro = normalizar_maestro(df)
    if maestro.empty:
        return ["Todos"]
    nombres = sorted({etiqueta_comercial(valor) for valor in maestro["comercial"]})
    return ["Todos", *nombres]


def configuracion_columnas():
    """Descripción de columnas del editor, sin depender de Streamlit.

    `help` de actual y potencial reutiliza `AYUDA_COLUMNAS`.
    """
    return {
        "comercial": {"tipo": "texto", "label": "Comercial", "editable": True, "width": "small"},
        "codigo": {"tipo": "texto", "label": "Código", "editable": True, "width": "small"},
        "nombre_comercial": {
            "tipo": "texto",
            "label": "Nombre comercial",
            "editable": True,
            "width": "medium",
        },
        "localidad": {"tipo": "texto", "label": "Localidad", "editable": True, "width": "small"},
        "ruta": {"tipo": "texto", "label": "Ruta", "editable": True, "width": "small"},
        "actual": {
            "tipo": "select",
            "label": "Actual",
            "editable": True,
            "width": "small",
            "opciones": list(OPCIONES_ACTUAL),
            "help": AYUDA_COLUMNAS["actual"],
            "required": False,
        },
        "potencial": {
            "tipo": "select",
            "label": "Potencial",
            "editable": True,
            "width": "small",
            "opciones": list(OPCIONES_POTENCIAL),
            "help": AYUDA_COLUMNAS["potencial"],
            "required": False,
            "default": "",
        },
        "segmento": {
            "tipo": "texto",
            "label": "Segmento",
            "editable": False,
            "width": "small",
            "help": "Código combinado, solo lectura (por ejemplo CA'). Se cambia editando Actual y Potencial.",
        },
        "visitable": {
            "tipo": "bool",
            "label": "Visitable",
            "editable": True,
            "default": True,
            "width": "small",
        },
        "observaciones": {
            "tipo": "texto",
            "label": "Observaciones",
            "editable": True,
            "width": "medium",
        },
        "visitas_recomendadas": {
            "tipo": "numero",
            "label": "Visitas recomendadas",
            "editable": False,
            "width": "small",
            "help": (
                "Calculadas con la matriz, el horizonte y el redondeo de la barra. "
                "Hacia arriba es el cálculo de siempre. "
                "Al más cercano usa el entero más próximo y, si el cliente entra "
                "en este plan, deja al menos 1 visita. "
                "0 con turno Siguiente: este plan no le toca."
            ),
        },
        "turno": {
            "tipo": "texto",
            "label": "Turno",
            "editable": False,
            "width": "small",
            "help": (
                "Solo si la frecuencia supera el horizonte. "
                "«Este»: entra en este plan. "
                "«Siguiente»: queda para el siguiente plan y recomienda 0 visitas. "
                "Visitas manual sigue mandando, también el 0."
            ),
        },
        "visitas_manual": {
            "tipo": "numero",
            "label": "Visitas manual",
            "editable": True,
            "width": "small",
            "min": 0,
            "step": 1,
            "help": (
                "Vacío: se usa la recomendada. 0: este cliente no quiere visitas. "
                "Un número manda sobre el turno."
            ),
        },
        "avisos": {
            "tipo": "texto",
            "label": "Avisos",
            "editable": False,
            "width": "medium",
            "help": "Duplicados de código o de nombre comercial, y P sin potencial.",
        },
    }


def orden_columnas(df):
    preferidas = [columna for columna in COLUMNAS_VISIBLES if columna in df.columns]
    resto = [
        columna
        for columna in df.columns
        if columna not in preferidas and columna != "_ref"
    ]
    columnas = preferidas + resto
    if "_ref" in df.columns:
        columnas.append("_ref")
    return columnas


def vista_editor(
    df, horizonte, matriz=None, comercial="Todos", fecha_inicio=None, redondeo="arriba"
):
    """Tabla del editor: segmentos, visitas recomendadas, turno y avisos.

    `segmento`, `visitas_recomendadas`, `turno` y `avisos` son de presentación.
    `fecha_inicio` es la del plan: con la misma fecha, el turno no cambia.
    """
    completo = asegurar_refs(df)
    matriz_eff = dict(MATRIZ_FRECUENCIAS if matriz is None else matriz)
    preparados = preparar_clientes(
        completo,
        horizonte,
        matriz_frecuencias=matriz_eff,
        modelo="matriz",
        start_date=fecha_inicio,
        redondeo=redondeo,
    )
    avisos = validar_filas(completo)
    vista = completo.copy()
    vista["segmento"] = [
        codigo_segmento(actual, potencial)
        for actual, potencial in zip(vista["actual"], vista["potencial"])
    ]
    vista["visitas_recomendadas"] = [
        int(valor) for valor in preparados["visitas_recomendadas"]
    ]
    vista["turno"] = ["" if _vacio(valor) else str(valor) for valor in preparados["turno"]]
    vista["visitas_manual"] = pd.to_numeric(vista["visitas_manual"], errors="coerce")
    vista["visitable"] = vista["visitable"].astype(bool)
    vista["avisos"] = ["" if _vacio(valor) else str(valor) for valor in avisos["mensajes"]]
    if comercial not in (None, "Todos"):
        mask = vista["comercial"].map(etiqueta_comercial).eq(comercial)
        vista = vista.loc[mask].copy()
    vista = vista.reset_index(drop=True)
    vista = _como_texto(
        vista,
        [
            columna
            for columna in (
                *COLUMNAS_TEXTO,
                "actual",
                "potencial",
                "segmento",
                "turno",
                "avisos",
                "_ref",
            )
            if columna in vista.columns
        ],
    )
    if "visitas_recomendadas" in vista.columns:
        vista["visitas_recomendadas"] = pd.to_numeric(
            vista["visitas_recomendadas"], errors="coerce"
        )
    if "visitas_manual" in vista.columns:
        vista["visitas_manual"] = pd.to_numeric(vista["visitas_manual"], errors="coerce")
    if "visitable" in vista.columns:
        vista["visitable"] = vista["visitable"].astype(bool)
    return vista.loc[:, orden_columnas(vista)]


def _valores_iguales(izq, der):
    def firma(valor):
        if isinstance(valor, bool):
            return ("b", valor)
        if _vacio(valor):
            return ("n", None)
        if isinstance(valor, int) and not isinstance(valor, bool):
            return ("num", float(valor))
        if isinstance(valor, float):
            if math.isnan(valor):
                return ("n", None)
            return ("num", float(valor))
        return ("s", str(valor))

    return firma(izq) == firma(der)


def maestros_iguales(izq, der):
    """True si el contenido editable coincide. Ignora `_ref` y columnas calculadas."""
    aa = normalizar_maestro(izq)
    bb = normalizar_maestro(der)
    if len(aa) != len(bb):
        return False
    columnas = sorted(
        (
            set(aa.columns) | set(bb.columns)
        )
        - set(COLUMNAS_CALCULADAS)
        - {"_ref"}
    )
    for columna in columnas:
        if columna not in aa.columns or columna not in bb.columns:
            return False
        for valor_a, valor_b in zip(aa[columna], bb[columna]):
            if not _valores_iguales(valor_a, valor_b):
                return False
    return True


def aplicar_edicion(maestro, editado, comercial="Todos"):
    """Incorpora el resultado del editor al maestro completo.

    Con un comercial concreto solo se sustituyen sus filas: el resto se conserva.
    Una fila nueva sin comercial hereda el comercial seleccionado.
    """
    base = asegurar_refs(maestro)
    if comercial in (None, "Todos"):
        refs_mostrados = set(base["_ref"])
    else:
        mask = base["comercial"].map(etiqueta_comercial).eq(comercial)
        refs_mostrados = set(base.loc[mask, "_ref"])

    if editado is None or len(editado) == 0:
        cambios = []
    else:
        cambios = normalizar_maestro(editado).to_dict(orient="records")

    nuevos = []
    editados_por_ref = {}
    for registro in cambios:
        ref = _ref_texto(registro.get("_ref", ""))
        registro["_ref"] = ref
        if ref and ref in refs_mostrados:
            editados_por_ref[ref] = registro
        else:
            registro["_ref"] = ""
            if (
                comercial not in (None, "Todos", "Sin comercial")
                and etiqueta_comercial(registro.get("comercial", "")) == "Sin comercial"
            ):
                registro["comercial"] = comercial
            nuevos.append(registro)

    filas = []
    for _, row in base.iterrows():
        ref = row["_ref"]
        if ref not in refs_mostrados:
            filas.append(row.to_dict())
        elif ref in editados_por_ref:
            filas.append(editados_por_ref[ref])
    filas.extend(nuevos)
    if not filas:
        return asegurar_refs(maestro_vacio())
    return asegurar_refs(pd.DataFrame(filas))


def matriz_a_tabla(matriz=None):
    """Tabla editable actual × potencial, en semanas."""
    origen = dict(MATRIZ_FRECUENCIAS if matriz is None else matriz)
    filas = []
    for actual in ORDEN_ACTUAL:
        fila = {"actual": actual}
        for potencial in ORDEN_POTENCIAL:
            fila[potencial] = int(origen[(actual, potencial)])
        filas.append(fila)
    return pd.DataFrame(filas)


def tabla_a_matriz(tabla, base=None):
    """Vuelve a la matriz del motor. Un valor inválido recupera el de la base."""
    origen = dict(MATRIZ_FRECUENCIAS if base is None else base)
    matriz = {}
    if tabla is not None and len(tabla):
        for _, row in tabla.iterrows():
            actual = normalizar_segmento(row["actual"]) if "actual" in row.index else ""
            if actual not in ORDEN_ACTUAL:
                continue
            for potencial in ORDEN_POTENCIAL:
                numero = visitas_manual_o_vacio(row[potencial]) if potencial in row.index else pd.NA
                if _vacio(numero) or int(numero) < 1:
                    matriz[(actual, potencial)] = int(origen[(actual, potencial)])
                else:
                    matriz[(actual, potencial)] = int(numero)
    for par, semanas in origen.items():
        matriz.setdefault(par, int(semanas))
    return matriz


def _parametros_plan(
    horizonte,
    max_visitas,
    agrupar_ruta,
    fecha_inicio,
    dias,
    matriz,
    estrategia,
    cupo_viernes=None,
    redondeo="arriba",
    periodos_viernes=None,
):
    if dias is None:
        dias = list(DIAS_LABORABLES)
    if fecha_inicio is None:
        fecha_inicio = date.today()
    return dict(
        freq_map=None,
        horizon_weeks=int(horizonte),
        max_visits_day=int(max_visitas),
        prefer_routes=bool(agrupar_ruta),
        start_date=fecha_inicio,
        working_days=list(dias),
        matriz_frecuencias=dict(MATRIZ_FRECUENCIAS if matriz is None else matriz),
        estrategia=estrategia,
        modelo="matriz",
        cupo_viernes=cupo_viernes,
        redondeo=redondeo,
        periodos_viernes=periodos_viernes,
    )


def generar_agendas(
    df,
    horizonte,
    max_visitas,
    agrupar_ruta,
    fecha_inicio,
    dias,
    matriz=None,
    estrategia="crecer",
    cupo_viernes=None,
    redondeo="arriba",
    periodos_viernes=None,
):
    """Una agenda por comercial (cada uno con su propio cupo) y las concatena.

    Devuelve `(agenda, no_programadas)`. `agenda` es None si ningún grupo
    tiene clientes planificables.
    """
    # Se conserva el índice: el id interno del plan y el del cuadre salen de él.
    if "actual" not in df.columns or "potencial" not in df.columns:
        maestro = normalizar_maestro(df)
    else:
        maestro = df
    if maestro.empty:
        return None, pd.DataFrame(columns=COLUMNAS_NO_PROGRAMADAS)
    params = _parametros_plan(
        horizonte,
        max_visitas,
        agrupar_ruta,
        fecha_inicio,
        dias,
        matriz,
        estrategia,
        cupo_viernes,
        redondeo,
        periodos_viernes,
    )
    grupos = {}
    for indice, row in maestro.iterrows():
        grupos.setdefault(etiqueta_comercial(row["comercial"]), []).append(indice)

    partes = []
    incidencias = []
    alguno = False
    for nombre in sorted(grupos):
        sub = maestro.loc[grupos[nombre]]
        agenda, no_programadas = generar_plan_detallado(sub, **params)
        if agenda is None:
            continue
        alguno = True
        if not agenda.empty:
            bloque = agenda.copy()
            bloque["Comercial"] = nombre
            partes.append(bloque)
        if isinstance(no_programadas, pd.DataFrame) and not no_programadas.empty:
            bloque = no_programadas.copy()
            bloque["Comercial"] = nombre
            incidencias.append(bloque)
    if not alguno:
        return None, pd.DataFrame(columns=COLUMNAS_NO_PROGRAMADAS)
    if partes:
        agenda = pd.concat(partes, ignore_index=True)
        if "_fecha" in agenda.columns:
            agenda = agenda.sort_values(
                ["_fecha", "Comercial"] if "Comercial" in agenda.columns else ["_fecha"],
                kind="mergesort",
            ).reset_index(drop=True)
    else:
        agenda = pd.DataFrame(columns=COLUMNAS_AGENDA)
    if incidencias:
        faltan = pd.concat(incidencias, ignore_index=True)
    else:
        faltan = pd.DataFrame(columns=COLUMNAS_NO_PROGRAMADAS)
    return agenda, faltan


def _fila_cuadre(nombre, bloque):
    cobertura = bloque["cobertura"]
    capacidad = bloque["capacidad"]
    porcentaje = capacidad["porcentaje_carga"]
    if porcentaje == float("inf") or (isinstance(porcentaje, float) and math.isnan(porcentaje)):
        porcentaje_visible = None
    else:
        porcentaje_visible = round(float(porcentaje), 1)
    return {
        "Comercial": nombre,
        "Clientes objetivo": cobertura["clientes_objetivo"],
        "Clientes cubiertos": cobertura["clientes_cubiertos"],
        "Visitas objetivo": cobertura["visitas_objetivo"],
        "Visitas planificadas": cobertura["visitas_planificadas"],
        "Cuadra": "Sí" if cobertura["cuadra"] else "No",
        "Huecos disponibles": capacidad["huecos_disponibles"],
        "Saldo de huecos": capacidad["saldo"],
        "% de carga": porcentaje_visible,
        "Estado": capacidad["estado"],
    }


def tabla_resumen_cuadre(cuadre):
    filas = [
        _fila_cuadre(nombre, bloque) for nombre, bloque in cuadre["por_comercial"].items()
    ]
    filas.append(_fila_cuadre("Total", cuadre["resumen"]))
    return pd.DataFrame(filas, columns=list(COLUMNAS_CUADRE))


def tabla_faltantes(df, cuadre, horizonte, matriz=None, estrategia="crecer"):
    """Qué falta, con actual y potencial, solo de los comerciales que no cuadran."""
    matriz_eff = dict(MATRIZ_FRECUENCIAS if matriz is None else matriz)
    if "actual" not in df.columns or "potencial" not in df.columns:
        base = normalizar_maestro(df)
    else:
        base = df
    preparados = asignar_id_interno(
        preparar_clientes(
            base,
            horizonte,
            matriz_frecuencias=matriz_eff,
            estrategia=estrategia,
            modelo="matriz",
        )
    )
    por_id = {row["_id_interno"]: row for _, row in preparados.iterrows()}
    filas = []
    for _nombre, bloque in cuadre["por_comercial"].items():
        if bloque["cobertura"]["cuadra"]:
            continue
        for item in bloque["cobertura"]["faltantes"]:
            origen = por_id.get(item["id_interno"])
            filas.append(
                {
                    "Comercial": item["comercial"],
                    "Cliente": item["nombre"],
                    "Actual": "" if origen is None else origen["actual"],
                    "Potencial": "" if origen is None else origen["potencial"],
                    "Visitas objetivo": item["visitas_objetivo"],
                    "Planificadas": item["visitas_planificadas"],
                    "Faltantes": item["visitas_faltantes"],
                }
            )
    return pd.DataFrame(filas, columns=list(COLUMNAS_FALTANTES))


def planificar(
    df,
    *,
    comercial="Todos",
    horizonte=12,
    max_visitas=8,
    agrupar_ruta=True,
    fecha_inicio=None,
    dias=None,
    matriz=None,
    estrategia="crecer",
    cupo_viernes=None,
    redondeo="arriba",
    periodos_viernes=None,
):
    """Plan en modo matriz, más el cuadre y la tabla de faltantes."""
    maestro = asegurar_refs(df)
    if comercial not in (None, "Todos"):
        mask = maestro["comercial"].map(etiqueta_comercial).eq(comercial)
        universo = maestro.loc[mask].copy()
    else:
        universo = maestro
    if dias is None:
        dias = list(DIAS_LABORABLES)
    if universo.empty:
        agenda = None
        no_programadas = pd.DataFrame(columns=COLUMNAS_NO_PROGRAMADAS)
    else:
        agenda, no_programadas = generar_agendas(
            universo,
            horizonte,
            max_visitas,
            agrupar_ruta,
            fecha_inicio,
            dias,
            matriz,
            estrategia,
            cupo_viernes,
            redondeo,
            periodos_viernes,
        )
        if agenda is None:
            no_programadas = pd.DataFrame(columns=COLUMNAS_NO_PROGRAMADAS)
    params = _parametros_plan(
        horizonte,
        max_visitas,
        agrupar_ruta,
        fecha_inicio,
        dias if dias else [],
        matriz,
        estrategia,
        cupo_viernes,
        redondeo,
        periodos_viernes,
    )
    cuadre = cuadrar_cobertura(
        universo if not universo.empty else maestro.iloc[0:0],
        agenda if isinstance(agenda, pd.DataFrame) else pd.DataFrame(),
        horizon_weeks=params["horizon_weeks"],
        max_visits_day=params["max_visits_day"],
        start_date=params["start_date"],
        working_days=params["working_days"],
        freq_map=None,
        matriz_frecuencias=params["matriz_frecuencias"],
        estrategia=estrategia,
        modelo="matriz",
        cupo_viernes=params["cupo_viernes"],
        redondeo=params["redondeo"],
        periodos_viernes=params["periodos_viernes"],
    )
    visibles = tabla_no_programadas(no_programadas)
    return {
        "agenda": agenda,
        "cuadre": cuadre,
        "resumen": tabla_resumen_cuadre(cuadre),
        "faltantes": tabla_faltantes(
            universo if not universo.empty else maestro.iloc[0:0],
            cuadre,
            params["horizon_weeks"],
            params["matriz_frecuencias"],
            estrategia,
        ),
        "no_programadas": visibles,
        "visitas_no_programadas": int(visibles["No programadas"].sum())
        if not visibles.empty
        else 0,
        "universo": universo.reset_index(drop=True),
    }


def tabla_no_programadas(no_programadas):
    """Lista visible por cliente, sin el id interno."""
    if not isinstance(no_programadas, pd.DataFrame) or no_programadas.empty:
        return pd.DataFrame(columns=list(COLUMNAS_NO_PROGRAMADAS_VISIBLES))
    columnas = [
        columna
        for columna in COLUMNAS_NO_PROGRAMADAS_VISIBLES
        if columna in no_programadas.columns
    ]
    tabla = no_programadas.loc[:, columnas].copy()
    if "No programadas" in tabla.columns:
        tabla = tabla[tabla["No programadas"] > 0]
    return tabla.reset_index(drop=True)


def aviso_no_programadas(total):
    """Texto del aviso cuando quedan visitas sin colocar."""
    total = int(total)
    if total <= 0:
        return ""
    palabra = "visita" if total == 1 else "visitas"
    return (
        f"Hay {total} {palabra} sin programar. "
        "No se colocan si no respetan la separación mínima de su frecuencia, "
        "si no quedan huecos o si no hay un día con ruta compatible. "
        "El detalle está en «Visitas no programadas»."
    )


def columnas_exportacion(df):
    maestro = normalizar_maestro(df)
    ordenadas = [
        columna
        for columna in (
            "comercial",
            "codigo",
            "nombre_comercial",
            "localidad",
            "ruta",
            "actual",
            "potencial",
            "visitable",
            "observaciones",
            "visitas_manual",
        )
        if columna in maestro.columns
    ]
    resto = [
        columna
        for columna in maestro.columns
        if columna not in ordenadas and columna != "_ref" and columna not in COLUMNAS_CALCULADAS
    ]
    return maestro.loc[:, ordenadas + resto]


def exportar_maestro_csv(df):
    return columnas_exportacion(df).to_csv(index=False).encode("utf-8-sig")


def exportar_maestro_excel(df):
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        columnas_exportacion(df).to_excel(writer, sheet_name="Clientes", index=False)
    return buffer.getvalue()


def exportar_plan_excel(agenda, resumen, faltantes, no_programadas=None):
    """Libro con Agenda, Cuadre, Faltantes y No programadas.

    La hoja Agenda no lleva `_id_interno` ni `_fecha`.
    """
    if not isinstance(agenda, pd.DataFrame):
        agenda = pd.DataFrame(columns=COLUMNAS_AGENDA)
    agenda = agenda_sin_internas(agenda)
    if not isinstance(resumen, pd.DataFrame):
        resumen = pd.DataFrame(columns=list(COLUMNAS_CUADRE))
    if not isinstance(faltantes, pd.DataFrame):
        faltantes = pd.DataFrame(columns=list(COLUMNAS_FALTANTES))
    visibles = tabla_no_programadas(no_programadas)
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        agenda.to_excel(writer, sheet_name="Agenda", index=False)
        resumen.to_excel(writer, sheet_name="Cuadre", index=False)
        faltantes.to_excel(writer, sheet_name="Faltantes", index=False)
        visibles.to_excel(writer, sheet_name="No programadas", index=False)
    return buffer.getvalue()


def _sin_tildes(texto):
    descompuesto = unicodedata.normalize("NFD", texto)
    return "".join(caracter for caracter in descompuesto if unicodedata.category(caracter) != "Mn")


def _clave_localidad(localidad):
    if _vacio(localidad):
        return ""
    return _sin_tildes(str(localidad).strip().upper())


_COORD_POR_CLAVE = {_clave_localidad(nombre): coords for nombre, coords in LOCALIDAD_COORDS.items()}


def coordenadas_localidad(localidad):
    """Coordenadas de la localidad, tolerando mayúsculas y tildes."""
    return _COORD_POR_CLAVE.get(_clave_localidad(localidad))


def filas_mapa(agenda, fecha):
    """Puntos del día. No falla si falta la columna Ruta.

    El día se compara por la fecha real, no por el texto visible.
    """
    if not isinstance(agenda, pd.DataFrame) or agenda.empty:
        return []
    if "_fecha" not in agenda.columns and "Fecha" not in agenda.columns:
        return []
    dia = filtrar_agenda_dia(agenda, fecha)
    filas = []
    for _, row in dia.iterrows():
        localidad = row["Localidad"] if "Localidad" in row.index else None
        coords = coordenadas_localidad(localidad)
        if not coords:
            continue
        filas.append(
            {
                "lat": coords[0],
                "lon": coords[1],
                "Cliente": "" if "Cliente" not in row.index else row["Cliente"],
                "Localidad": "" if _vacio(localidad) else localidad,
                "Tipo": "" if "Tipo" not in row.index else row["Tipo"],
                "Ruta": "" if "Ruta" not in row.index else row["Ruta"],
            }
        )
    return filas


def columnas_orden_dia(agenda):
    return [
        columna
        for columna in ("Comercial", "Cliente", "Localidad", "Ruta", "Tipo")
        if columna in agenda.columns
    ]


def promedio_visitas_por_comercial(agenda):
    vacio = {"por_comercial": {}, "valor": 0.0, "varios": False}
    if not isinstance(agenda, pd.DataFrame) or agenda.empty:
        return vacio
    if "Comercial" not in agenda.columns:
        dias = max(len(fechas_agenda(agenda)), 1)
        return {"por_comercial": {}, "valor": len(agenda) / dias, "varios": False}
    por_comercial = {}
    for nombre, grupo in agenda.groupby(agenda["Comercial"].map(etiqueta_comercial), sort=True):
        dias = max(len(fechas_agenda(grupo)), 1)
        por_comercial[str(nombre)] = len(grupo) / dias
    if not por_comercial:
        dias = max(len(fechas_agenda(agenda)), 1)
        return {"por_comercial": {}, "valor": len(agenda) / dias, "varios": False}
    valor = sum(por_comercial.values()) / len(por_comercial)
    return {
        "por_comercial": por_comercial,
        "valor": valor,
        "varios": len(por_comercial) > 1,
    }


def texto_caption_mapa(agenda, fecha, n_mapa):
    dia_df = filtrar_agenda_dia(agenda, fecha)
    n_visitas = 0 if not isinstance(dia_df, pd.DataFrame) else len(dia_df)
    desglose = ""
    if isinstance(dia_df, pd.DataFrame) and "Comercial" in dia_df.columns and not dia_df.empty:
        conteos = dia_df["Comercial"].map(etiqueta_comercial).value_counts()
        if len(conteos) > 1:
            partes = ", ".join(
                f"{nombre} {int(conteos[nombre])}" for nombre in sorted(conteos.index.astype(str))
            )
            desglose = f" ({partes})"
    return (
        f"Día {etiqueta_dia_mapa(fecha)}: {n_visitas} visitas{desglose} · "
        f"{int(n_mapa)} con ubicación en el mapa"
    )


def calcular_panel(
    df,
    *,
    horizonte=12,
    max_visitas=8,
    fecha_inicio=None,
    dias=None,
    matriz=None,
    estrategia="crecer",
    cupo_viernes=None,
    redondeo="arriba",
    periodos_viernes=None,
):
    """Saldo y propuestas del maestro completo. No modifica `df`."""
    maestro = asegurar_refs(df)
    params = _parametros_plan(
        horizonte,
        max_visitas,
        True,
        fecha_inicio,
        dias if dias else [],
        matriz,
        estrategia,
        cupo_viernes,
        redondeo,
        periodos_viernes,
    )
    return panel_de_cuadre(
        maestro,
        horizon_weeks=params["horizon_weeks"],
        max_visits_day=params["max_visits_day"],
        start_date=params["start_date"],
        working_days=params["working_days"],
        freq_map=None,
        matriz_frecuencias=params["matriz_frecuencias"],
        estrategia=estrategia,
        modelo="matriz",
        cupo_viernes=params["cupo_viernes"],
        redondeo=params["redondeo"],
        periodos_viernes=params["periodos_viernes"],
    )


def tabla_balance(panel):
    """Tabla del saldo en vivo, con la fila Total al final."""
    filas = []
    for nombre, info in panel["por_comercial"].items():
        filas.append(_fila_balance(nombre, info))
    filas.append(_fila_balance("Total", panel["resumen"]))
    return pd.DataFrame(filas, columns=list(COLUMNAS_BALANCE))


def _fila_balance(nombre, info):
    return {
        "Comercial": nombre,
        "Huecos": int(info["huecos"]),
        "Visitas a realizar": int(info["visitas"]),
        "Saldo": int(info["saldo"]),
        "Estado": info["estado"],
    }


def tabla_preview(propuesta):
    """Clientes que cambiarían si se acepta la propuesta. Sin referencias internas."""
    cambios = propuesta.get("cambios") or []
    if propuesta.get("tipo") == "mover":
        filas = [
            {
                "Cliente": cambio["nombre"],
                "Actual": cambio["actual"],
                "Potencial": cambio["potencial"],
                "Ruta": cambio["ruta"],
                "Visitas": int(cambio["visitas"]),
                "Pasa a": cambio["comercial_propuesto"],
            }
            for cambio in cambios
        ]
        return pd.DataFrame(filas, columns=list(COLUMNAS_PREVIEW_MOVER))
    filas = [
        {
            "Cliente": cambio["nombre"],
            "Actual": cambio["actual"],
            "Potencial": cambio["potencial"],
            "Ruta": cambio["ruta"],
            "Visitas ahora": int(cambio["visitas"]),
            "Visitas tras aceptar": int(cambio["visitas_propuestas"]),
        }
        for cambio in cambios
    ]
    return pd.DataFrame(filas, columns=list(COLUMNAS_PREVIEW_REDUCIR))


def aplicar_propuesta(maestro, propuesta):
    """Copia del maestro con la propuesta escrita en visitas manual o en el comercial.

    Reducir y añadir fijan `visitas_manual`. Mover cambia `comercial`. El resto
    de filas no se toca. La copia entra en la descarga porque es el maestro de
    la sesión.
    """
    df = asegurar_refs(maestro)
    if not propuesta or not propuesta.get("cambios"):
        return df
    tipo = propuesta.get("tipo")
    if tipo not in {"reducir", "mover", "anadir"}:
        raise ValueError(f"Propuesta desconocida: {tipo!r}. Usa 'reducir', 'mover' o 'anadir'.")
    salida = df.copy()
    indice = {ref: i for i, ref in enumerate(salida["_ref"])}
    for cambio in propuesta["cambios"]:
        i = indice.get(cambio.get("_ref"))
        if i is None:
            continue
        if tipo == "mover":
            salida.at[i, "comercial"] = str(cambio["comercial_propuesto"])
        else:
            salida.at[i, "visitas_manual"] = int(cambio["visitas_propuestas"])
    return asegurar_refs(salida)


def frase_saldo(saldo):
    """Texto corto del saldo: de más, libres o ajustado."""
    saldo = int(saldo)
    if saldo < 0:
        visitas = -saldo
        palabra = "visita" if visitas == 1 else "visitas"
        return f"{visitas} {palabra} por encima del cupo"
    if saldo > 0:
        palabra = "hueco libre" if saldo == 1 else "huecos libres"
        return f"{saldo} {palabra}"
    return "ajustado"
