"""Planificación de visitas comerciales.

La regla de «un cliente no sale más de una vez el mismo día» usa un
identificador interno por fila. La columna `codigo` no sirve como clave:
si falta, varios clientes colapsarían en el mismo id, y un código repetido
entre clientes distintos haría lo mismo.

Segmentación en dos ejes:

- `actual`: A, B o C (ya es cliente) o P (todavía no lo es).
- `potencial`: A, B o C (a qué tipo podría llegar), o vacío si falta.

`generar_plan` sigue aceptando la llamada de `app.py` (`freq_map` por
A/B/C/P). Con esa llamada se mantienen las frecuencias, la prioridad y
el redondeo hacia arriba anteriores, también cuando la frecuencia supera
el horizonte. El cupo del viernes, si no se indica otro, sigue a la mitad.
El modelo de matriz se activa con columnas
`actual`/`potencial`, con códigos con prima (`CA'`, `AC'`…) o pidiendo
`modelo="matriz"`.

En ese modelo, si la frecuencia es mayor que el horizonte el cliente no
entra en todos los planes. `le_toca_turno` reparte el grupo de forma
estable: entra una fracción cercana a horizonte/frecuencia y el resto
queda para el siguiente plan, con 0 visitas recomendadas.

Entre dos visitas consecutivas del mismo cliente hay al menos su
frecuencia en semanas (frecuencia × 7 días naturales). Si una visita no
cabe con esa separación, no se programa. Las visitas de cada cliente se
reparten por el horizonte apuntando a fechas objetivo separadas
horizonte/visitas. Cada comercial, en un mismo día, lleva como mucho dos
rutas numeradas, y si son dos tienen que ser vecinas (números seguidos).
`generar_plan` sigue devolviendo solo la agenda;
`generar_plan_detallado` añade las visitas que no se han podido colocar.
"""

from datetime import date, datetime, timedelta
import hashlib
import math
import re

import numpy as np
import pandas as pd

PRIORITY_MAP = {"A": 1, "B": 2, "C": 3, "P": 4}

# (actual, potencial) -> semanas entre visitas. Editable por parámetro.
MATRIZ_FRECUENCIAS = {
    ("C", "A"): 2,
    ("P", "A"): 3,
    ("B", "A"): 3,
    ("A", "A"): 4,
    ("C", "B"): 4,
    ("P", "B"): 5,
    ("B", "B"): 6,
    ("A", "B"): 6,
    # CC' y BC' a 14 semanas; PC' y AC' a 16. El resto no cambia.
    ("C", "C"): 14,
    ("B", "C"): 14,
    ("P", "C"): 16,
    ("A", "C"): 16,
}

# Textos cortos de la columna Turno. Vacío: la frecuencia cabe en el horizonte.
TURNO_ESTE = "Este"
TURNO_SIGUIENTE = "Siguiente"

# Lunes de referencia para numerar las semanas de calendario del turno.
_EPOCH_TURNOS = date(2000, 1, 3)

# Menor número = se planifica antes. Los empates se deshacen por ruta y nombre.
PRIORIDAD_CRECER = {
    ("C", "A"): 1,
    ("P", "A"): 1,
    ("B", "A"): 2,
    ("A", "A"): 2,
    ("C", "B"): 3,
    ("P", "B"): 3,
    ("B", "B"): 4,
    ("A", "B"): 5,
    ("C", "C"): 6,
    ("B", "C"): 6,
    ("P", "C"): 6,
    ("A", "C"): 6,
}

# Igual que crecer, pero AA' pasa por delante de la captación CA'/PA'.
PRIORIDAD_DEFENDER_A = {
    ("A", "A"): 1,
    ("C", "A"): 2,
    ("P", "A"): 2,
    ("B", "A"): 3,
    ("C", "B"): 4,
    ("P", "B"): 4,
    ("B", "B"): 5,
    ("A", "B"): 6,
    ("C", "C"): 7,
    ("B", "C"): 7,
    ("P", "C"): 7,
    ("A", "C"): 7,
}

AYUDA_ACTUAL = (
    "Situación actual del cliente: A, B o C si ya compra; "
    "P si todavía no es cliente."
)
AYUDA_POTENCIAL = (
    "Potencial previsto: A, B o C, el tipo de cliente al que podría llegar. "
    "Vacío si aún no se ha estimado."
)
AYUDA_COLUMNAS = {"actual": AYUDA_ACTUAL, "potencial": AYUDA_POTENCIAL}

MENSAJE_INCOMPLETO = (
    "Dato incompleto: este P no tiene potencial. Pendiente de rellenar."
)
MENSAJE_CODIGO_DUP = (
    "Código duplicado. Corrígelo: cada cliente tiene que llevar un código distinto."
)
MENSAJE_NOMBRE_DUP = (
    "Nombre comercial duplicado. Corrígelo para no mezclar clientes distintos."
)

DIAS_SEMANA = [
    "Lunes",
    "Martes",
    "Miércoles",
    "Jueves",
    "Viernes",
    "Sábado",
    "Domingo",
]

# Nombres visibles, en minúsculas. No dependen del locale del servidor.
DIAS_SEMANA_VISIBLE = [
    "lunes",
    "martes",
    "miércoles",
    "jueves",
    "viernes",
    "sábado",
    "domingo",
]

COLUMNAS_AGENDA = [
    "Fecha",
    "Día",
    "Comercial",
    "Código",
    "Cliente",
    "Localidad",
    "Ruta",
    "Tipo",
    "Frecuencia (sem.)",
    "Semanas desde la anterior",
    "Observaciones",
    "_id_interno",
    "_fecha",
]

COLUMNAS_AGENDA_INTERNAS = ("_id_interno", "_fecha")

MOTIVO_SEPARACION = "separación mínima"
MOTIVO_HUECOS = "sin huecos"
MOTIVO_RUTA = "ruta"

VENTANA_RUTA_MIN_DIAS = 3
_RUTA_NUMERO = re.compile(r"^(?:RUTA\s+)?(\d+)$", re.IGNORECASE)

COLUMNAS_NO_PROGRAMADAS = [
    "Comercial",
    "Código",
    "Cliente",
    "Visitas objetivo",
    "Programadas",
    "No programadas",
    "Motivo",
    "_id_interno",
]

_COMILLAS = str.maketrans("", "", "'´’‘′\"`")
_SEGMENTOS = set("ABCP")
_POTENCIALES = set("ABC")


def id_interno_cliente(indice, ocurrencia=0):
    """Id estable: índice de la fila en la tabla cargada, no el código comercial."""
    if ocurrencia:
        return f"cli:{indice}#{ocurrencia}"
    return f"cli:{indice}"


def asignar_id_interno(df):
    """Copia con `_id_interno` único aunque `codigo` falte o esté duplicado.

    El índice original se conserva al filtrar o reordenar, así que el mismo
    registro mantiene el mismo id dentro de una carga de datos.
    """
    out = df.copy()
    vistos = {}
    ids = []
    for idx in out.index:
        n = vistos.get(idx, 0)
        vistos[idx] = n + 1
        ids.append(id_interno_cliente(idx, n))
    out["_id_interno"] = ids
    return out


def _vacio(valor):
    if valor is None:
        return True
    if isinstance(valor, str):
        return False
    try:
        return bool(pd.isna(valor))
    except (TypeError, ValueError):
        return False


def normalizar_segmento(valor):
    """Mayúsculas, sin espacios ni comillas. Vacío si el valor viene nulo."""
    if _vacio(valor):
        return ""
    texto = str(valor).upper().translate(_COMILLAS)
    return "".join(texto.split())


def interpretar_codigo_segmento(valor):
    """Lee un código suelto o con prima.

    Devuelve `(actual, potencial, clase)` con clase `vacio`, `simple`,
    `par` o `invalido`. En un simple A/B/C el potencial es el mismo valor;
    en P simple el potencial queda vacío.
    """
    token = normalizar_segmento(valor)
    if not token:
        return "", "", "vacio"
    if len(token) == 1 and token in _SEGMENTOS:
        if token == "P":
            return "P", "", "simple"
        return token, token, "simple"
    if len(token) == 2 and token[0] in _SEGMENTOS and token[1] in _POTENCIALES:
        return token[0], token[1], "par"
    return "", "", "invalido"


def _potencial_explicito(valor):
    token = normalizar_segmento(valor)
    if token in _POTENCIALES:
        return token
    if len(token) == 2 and token[0] in _SEGMENTOS and token[1] in _POTENCIALES:
        return token[1]
    return ""


def _segmento_fila(row, columnas):
    """Resuelve `(actual, potencial, dato_incompleto)` sin inventar el potencial de un P."""
    if "actual" in columnas and "potencial" in columnas:
        actual = normalizar_segmento(row["actual"])
        potencial = normalizar_segmento(row["potencial"])
        if actual not in _SEGMENTOS:
            actual = ""
        if potencial not in _POTENCIALES:
            potencial = ""
        return actual, potencial, actual == "P" and potencial == ""

    tipo_a, tipo_p, tipo_clase = (
        interpretar_codigo_segmento(row["tipo"]) if "tipo" in columnas else ("", "", "vacio")
    )
    cli_a, cli_p, cli_clase = (
        interpretar_codigo_segmento(row["tipo_cliente"])
        if "tipo_cliente" in columnas
        else ("", "", "vacio")
    )
    prima = _potencial_explicito(row["tipo_prima"]) if "tipo_prima" in columnas else ""

    if tipo_clase in {"simple", "par"}:
        actual = tipo_a
    elif cli_clase in {"simple", "par"}:
        actual = cli_a
    else:
        actual = ""

    if prima:
        potencial = prima
    elif cli_clase == "par":
        potencial = cli_p
    elif tipo_clase == "par":
        potencial = tipo_p
    elif actual in _POTENCIALES:
        # A, B o C sin prima: el potencial previsto es el actual.
        potencial = actual
    else:
        potencial = ""

    return actual, potencial, actual == "P" and potencial == ""


def segmentar_clientes(df):
    """Copia con `actual`, `potencial` y `dato_incompleto`. No modifica `df`."""
    out = df.copy()
    columnas = set(df.columns)
    actuales = []
    potenciales = []
    incompletos = []
    for _, row in df.iterrows():
        actual, potencial, incompleto = _segmento_fila(row, columnas)
        actuales.append(actual)
        potenciales.append(potencial)
        incompletos.append(incompleto)
    out["actual"] = actuales
    out["potencial"] = potenciales
    out["dato_incompleto"] = incompletos
    return out


def mapa_de_prioridad(estrategia="crecer", prioridades=None):
    """Mapa `(actual, potencial) -> rango`. Un número más bajo se visita antes.

    `prioridades`, si se pasa, sustituye a la estrategia. Las parejas que no
    estén en el mapa quedan al final.
    """
    if prioridades is not None:
        return {tuple(clave): int(rango) for clave, rango in prioridades.items()}
    if estrategia == "crecer":
        return dict(PRIORIDAD_CRECER)
    if estrategia == "defender_a":
        return dict(PRIORIDAD_DEFENDER_A)
    raise ValueError(
        f"Estrategia desconocida: {estrategia!r}. Usa 'crecer' o 'defender_a'."
    )


def _modo_legado(df, freq_map, matriz_frecuencias, modelo):
    """True si hay que respetar la llamada actual de app.py (freq_map por tipo)."""
    if modelo == "legado":
        return True
    if modelo == "matriz":
        return False
    if matriz_frecuencias is not None:
        return False
    if freq_map is None:
        return False
    if "actual" in df.columns and "potencial" in df.columns:
        return False
    if "tipo" in df.columns:
        for valor in df["tipo"]:
            _, _, clase = interpretar_codigo_segmento(valor)
            if clase == "par":
                return False
    return True


def _numero_visita(valor):
    """Entero >= 0, o None si está vacío o no es un número válido.

    El 0 es válido: ese cliente no quiere visitas.
    """
    if isinstance(valor, bool) or _vacio(valor):
        return None
    if isinstance(valor, str):
        texto = valor.strip().replace(",", ".")
        if not texto:
            return None
        valor = texto
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    if math.isnan(numero) or numero < 0:
        return None
    return int(numero)


def _visita_manual(row):
    """`visitas_manual` manda; si está vacía, se mira `visitas_objetivo`."""
    if "visitas_manual" in row.index:
        manual = _numero_visita(row["visitas_manual"])
        if manual is not None:
            return manual
    if "visitas_objetivo" in row.index:
        return _numero_visita(row["visitas_objetivo"])
    return None


def _medio_arriba(ratio):
    """Entero más próximo. El .5 sube (1,5 → 2), no usa el redondeo del banco."""
    entero = math.floor(ratio)
    fraccion = ratio - entero
    if fraccion > 0.5 or math.isclose(fraccion, 0.5, rel_tol=0.0, abs_tol=1e-9):
        return entero + 1
    return entero


def _visitas_recomendadas(horizon_weeks, freq, redondeo="arriba"):
    """Visitas de la recomendación, sin aplicar todavía el turno.

    `arriba` es el redondeo hacia arriba de siempre. `cercano` es el entero
    más próximo y, si el cociente es positivo, deja al menos 1: quien entra
    en el plan no se queda en 0 por el redondeo. Quien no entra lo pone a 0
    el turno, después de esta cuenta.
    """
    if not _frecuencia_valida(freq):
        return 0
    try:
        horizonte = float(horizon_weeks)
    except (TypeError, ValueError):
        return 0
    ratio = horizonte / float(freq)
    if ratio <= 0:
        return 0
    if redondeo == "arriba":
        return int(math.ceil(ratio))
    if redondeo == "cercano":
        return max(1, _medio_arriba(ratio))
    raise ValueError(
        f"Redondeo desconocido: {redondeo!r}. Usa 'arriba' o 'cercano'."
    )


def _frecuencia_valida(freq):
    if isinstance(freq, bool) or freq is None:
        return False
    try:
        if pd.isna(freq):
            return False
        return float(freq) > 0
    except (TypeError, ValueError):
        return False


def _supera_horizonte(freq, horizonte):
    """True si la frecuencia, en semanas, es mayor que el horizonte del plan."""
    if not _frecuencia_valida(freq):
        return False
    try:
        return float(freq) > float(horizonte)
    except (TypeError, ValueError):
        return False


def semana_de_inicio(start_date):
    """Semana de calendario (lunes a domingo) de la fecha de inicio del plan.

    El índice 0 es la semana del lunes 3 de enero de 2000. Dos fechas de la
    misma semana comparten turno; un plan que empieza justo un horizonte
    de semanas más tarde avanza este índice en ese horizonte.
    """
    fecha = _fecha_inicio(start_date)
    return (fecha - _EPOCH_TURNOS).days // 7


def entra_en_ciclo(fase, semana, ciclo, horizonte):
    """True si la fase cae dentro de la ventana de `horizonte` semanas.

    La fase es la semana del ciclo en la que tocaría visitar al cliente.
    Entra si la distancia desde `semana` hasta esa fase, módulo `ciclo`,
    es menor que el horizonte. Si el ciclo cabe en el horizonte, entra siempre.
    """
    ciclo_n = int(ciclo)
    horizonte_n = int(horizonte)
    if ciclo_n <= 0 or horizonte_n <= 0:
        return False
    if ciclo_n <= horizonte_n:
        return True
    return (int(fase) - int(semana)) % ciclo_n < horizonte_n


def _fase_en_ciclo(identificador, ciclo):
    """Fase estable en `[0, ciclo)`. SHA-256, no `hash()`: no depende del proceso."""
    texto = "" if identificador is None else str(identificador)
    digest = hashlib.sha256(texto.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % int(ciclo)


def clave_de_turno(codigo, nombre, indice):
    """Identificador del turno: el código, si no el nombre, si no la fila.

    El mismo código (aunque el nombre difiera) comparte turno. Un código
    vacío no agrupa a los clientes: se usa el nombre y, en último caso, el
    índice de la fila en la tabla cargada.
    """
    codigo_n = _norm_codigo(codigo)
    if codigo_n:
        return f"codigo:{codigo_n}"
    nombre_n = _norm_nombre(nombre)
    if nombre_n:
        return f"nombre:{nombre_n}"
    return f"fila:{indice}"


def le_toca_turno(identificador, frecuencia, horizonte, start_date=None):
    """True si el cliente entra en este horizonte.

    Con frecuencia menor o igual al horizonte entra siempre: es la regla
    anterior. Si la frecuencia es mayor, entra solo cuando su fase del
    ciclo cae dentro de las semanas que abre la fecha de inicio. La
    proporción de fases que entran es horizonte/frecuencia.
    """
    if not _supera_horizonte(frecuencia, horizonte):
        return _frecuencia_valida(frecuencia)
    ciclo = int(math.ceil(float(frecuencia)))
    horizonte_n = int(math.floor(float(horizonte)))
    fase = _fase_en_ciclo(identificador, ciclo)
    return entra_en_ciclo(fase, semana_de_inicio(start_date), ciclo, horizonte_n)


def _recomendacion_y_turno(
    horizon_weeks, freq, identificador, start_date, aplicar_turnos, redondeo="arriba"
):
    """Visitas recomendadas y texto de turno.

    El modo legado no reparte por turnos. En la matriz, quien no entra
    queda a 0 y con el texto «Siguiente».
    """
    recomendada = _visitas_recomendadas(horizon_weeks, freq, redondeo)
    if not aplicar_turnos or not _supera_horizonte(freq, horizon_weeks):
        return recomendada, ""
    if le_toca_turno(identificador, freq, horizon_weeks, start_date):
        return recomendada, TURNO_ESTE
    return 0, TURNO_SIGUIENTE


def preparar_clientes(
    df,
    horizon_weeks,
    freq_map=None,
    *,
    matriz_frecuencias=None,
    estrategia="crecer",
    prioridades=None,
    modelo=None,
    start_date=None,
    redondeo="arriba",
):
    """Copia segmentada con frecuencia, visitas recomendadas y visitas a realizar.

    En modo matriz, `visitas_recomendadas` solo se calcula con `(actual,
    potencial)` completo. Si la frecuencia supera el horizonte, solo recomienda
    visita a quien le toca turno en `start_date`; el resto queda a 0
    (`turno` «Siguiente») y no entra en la demanda. Un número en
    `visitas_manual` o `visitas_objetivo` (0 incluido) sustituye a la
    recomendada; si está vacío, se usa la recomendada. En modo legado (la
    llamada de `app.py`) la frecuencia sale de `freq_map` por `tipo`,
    también para los P, y no se aplica el reparto por turnos.
    """
    legado = _modo_legado(df, freq_map, matriz_frecuencias, modelo)
    out = segmentar_clientes(df)
    matriz = dict(MATRIZ_FRECUENCIAS if matriz_frecuencias is None else matriz_frecuencias)
    prioridades_map = {} if legado else mapa_de_prioridad(estrategia, prioridades)
    freq_map = freq_map or {}

    frecuencias = []
    recomendadas = []
    realizar = []
    rangos = []
    turnos = []
    for indice, row in out.iterrows():
        freq = np.nan
        rango = 99
        if legado:
            tipo = normalizar_segmento(row["tipo"]) if "tipo" in out.columns else ""
            if tipo in freq_map and tipo in _SEGMENTOS:
                freq = freq_map[tipo]
                rango = PRIORITY_MAP.get(tipo, 99)
        else:
            par = (row["actual"], row["potencial"])
            if par in matriz and not row["dato_incompleto"]:
                freq = matriz[par]
                rango = prioridades_map.get(par, 99)
        codigo = row["codigo"] if "codigo" in row.index else None
        nombre = row["nombre_comercial"] if "nombre_comercial" in row.index else None
        recomendada, turno = _recomendacion_y_turno(
            horizon_weeks,
            freq,
            clave_de_turno(codigo, nombre, indice),
            start_date,
            aplicar_turnos=not legado,
            redondeo=redondeo,
        )
        manual = _visita_manual(row)
        frecuencias.append(freq)
        recomendadas.append(recomendada)
        realizar.append(recomendada if manual is None else manual)
        rangos.append(rango)
        turnos.append(turno)

    out["freq_semanas"] = frecuencias
    out["visitas_recomendadas"] = recomendadas
    out["visitas_a_realizar"] = realizar
    out["prioridad"] = rangos
    out["turno"] = turnos
    return out


def _norm_codigo(valor):
    if _vacio(valor):
        return ""
    texto = str(valor).strip()
    return "" if texto == "" or texto.lower() == "nan" else texto


def _norm_nombre(valor):
    if _vacio(valor):
        return ""
    return " ".join(str(valor).split()).casefold()


def validar_filas(df):
    """Avisos y errores por fila. No modifica `df`.

    - P sin potencial: dato incompleto, pendiente de rellenar.
    - `codigo` repetido (se ignoran vacíos y nulos): error en cada fila afectada.
    - `nombre_comercial` repetido, sin distinguir mayúsculas ni espacios de más:
      error en cada fila afectada. Un nombre vacío no cuenta como duplicado.
    """
    segmentado = segmentar_clientes(df)
    if "codigo" in df.columns:
        codigos = [_norm_codigo(valor) for valor in df["codigo"]]
    else:
        codigos = [""] * len(df)
    if "nombre_comercial" in df.columns:
        nombres = [_norm_nombre(valor) for valor in df["nombre_comercial"]]
    else:
        nombres = [""] * len(df)

    cuenta_codigos = {}
    for codigo in codigos:
        if codigo:
            cuenta_codigos[codigo] = cuenta_codigos.get(codigo, 0) + 1
    cuenta_nombres = {}
    for nombre in nombres:
        if nombre:
            cuenta_nombres[nombre] = cuenta_nombres.get(nombre, 0) + 1

    incompletos = []
    dup_codigo = []
    dup_nombre = []
    mensajes = []
    for i, (_, row) in enumerate(segmentado.iterrows()):
        es_incompleto = bool(row["dato_incompleto"])
        es_codigo = bool(codigos[i] and cuenta_codigos[codigos[i]] > 1)
        es_nombre = bool(nombres[i] and cuenta_nombres[nombres[i]] > 1)
        textos = []
        if es_incompleto:
            textos.append(MENSAJE_INCOMPLETO)
        if es_codigo:
            textos.append(MENSAJE_CODIGO_DUP)
        if es_nombre:
            textos.append(MENSAJE_NOMBRE_DUP)
        incompletos.append(es_incompleto)
        dup_codigo.append(es_codigo)
        dup_nombre.append(es_nombre)
        mensajes.append(" | ".join(textos))

    return pd.DataFrame(
        {
            "dato_incompleto": incompletos,
            "codigo_duplicado": dup_codigo,
            "nombre_duplicado": dup_nombre,
            "tiene_aviso": incompletos,
            "tiene_error": [c or n for c, n in zip(dup_codigo, dup_nombre)],
            "mensajes": mensajes,
        },
        index=df.index,
    )


def resolver_cupo_viernes(max_visits_day, cupo_viernes=None):
    """Cupo del viernes. None es la mitad del máximo, hacia abajo.

    Un valor fuera de 0..máximo se recorta a ese intervalo.
    """
    maximo = int(max_visits_day)
    if cupo_viernes is None:
        return maximo // 2
    cupo = int(cupo_viernes)
    if cupo < 0:
        return 0
    if cupo > maximo:
        return maximo
    return cupo


def _periodo_viernes(identificador, nombre, dia_inicio, mes_inicio, dia_fin, mes_fin, visitas, defecto):
    return {
        "id": identificador,
        "nombre": nombre,
        "dia_inicio": int(dia_inicio),
        "mes_inicio": int(mes_inicio),
        "dia_fin": int(dia_fin),
        "mes_fin": int(mes_fin),
        "inicio_texto": f"{int(dia_inicio)}/{int(mes_inicio)}",
        "fin_texto": f"{int(dia_fin)}/{int(mes_fin)}",
        "visitas": int(visitas),
        "defecto": defecto,
        "valido": True,
    }


def periodos_viernes_defecto(max_visits_day):
    """Invierno sin viernes (1/10–31/3) y verano a la mitad (1/4–30/9).

    Los dos se repiten cada año. El invierno cruza el cambio de año.
    """
    mitad = int(max_visits_day) // 2
    return [
        _periodo_viernes("invierno", "Invierno", 1, 10, 31, 3, 0, "cero"),
        _periodo_viernes("verano", "Verano", 1, 4, 30, 9, mitad, "mitad"),
    ]


def sincronizar_periodos_viernes(periodos, max_visits_day):
    """Recalcula el cupo de cada periodo según su criterio.

    `mitad` sigue al máximo hacia abajo. `cero` se queda en 0. `fijo` conserva
    el número y se recorta a 0..máximo.
    """
    maximo = int(max_visits_day)
    salida = []
    for periodo in periodos:
        copia = dict(periodo)
        defecto = copia.get("defecto") or "fijo"
        if defecto == "mitad":
            copia["visitas"] = maximo // 2
            copia["defecto"] = "mitad"
        elif defecto == "cero":
            copia["visitas"] = 0
            copia["defecto"] = "cero"
        else:
            copia["visitas"] = resolver_cupo_viernes(maximo, copia.get("visitas", 0))
            copia["defecto"] = "fijo"
        salida.append(copia)
    return salida


def fecha_en_periodo(fecha, periodo):
    """True si el día y el mes caen en el periodo, inclusive, aunque cruce el año."""
    if not periodo.get("valido", True):
        return False
    try:
        ini = (int(periodo["mes_inicio"]), int(periodo["dia_inicio"]))
        fin = (int(periodo["mes_fin"]), int(periodo["dia_fin"]))
    except (KeyError, TypeError, ValueError):
        return False
    if isinstance(fecha, datetime):
        fecha = fecha.date()
    actual = (fecha.month, fecha.day)
    if ini <= fin:
        return ini <= actual <= fin
    return actual >= ini or actual <= fin


def _solapan_periodos(izquierdo, derecho):
    for mes in range(1, 13):
        for dia in range(1, 32):
            try:
                fecha = date(2024, mes, dia)
            except ValueError:
                continue
            if fecha_en_periodo(fecha, izquierdo) and fecha_en_periodo(fecha, derecho):
                return True
    return False


def periodos_solapados(periodos):
    """Pares de nombres que se pisan. El orden es el de la tabla."""
    validos = [periodo for periodo in periodos if periodo.get("valido", True)]
    pares = []
    for indice, primero in enumerate(validos):
        for segundo in validos[indice + 1 :]:
            if _solapan_periodos(primero, segundo):
                pares.append(
                    (
                        primero.get("nombre") or "Sin nombre",
                        segundo.get("nombre") or "Sin nombre",
                    )
                )
    return pares


def cupo_viernes_en_fecha(dia, max_visits_day, periodos):
    """Cupo del viernes según el primer periodo que cubre el día.

    Si ninguno lo cubre, es la mitad del máximo, hacia abajo.
    """
    fecha = dia.date() if isinstance(dia, datetime) else dia
    for periodo in periodos or []:
        if fecha_en_periodo(fecha, periodo):
            return resolver_cupo_viernes(max_visits_day, periodo.get("visitas"))
    return resolver_cupo_viernes(max_visits_day, None)


def cupo_diario(dia, max_visits_day, cupo_viernes=None, periodos=None):
    """Los viernes (`weekday() == 4`) usan el periodo o, si no hay, `cupo_viernes`.

    Sin periodos y sin cupo, el viernes sigue a la mitad del máximo, hacia abajo.
    Con periodos, el primero que cubre el día manda y un viernes sin periodo
    usa esa misma mitad. El resto de días usa el máximo entero.
    """
    if dia.weekday() == 4:
        if periodos is not None:
            return cupo_viernes_en_fecha(dia, max_visits_day, periodos)
        return resolver_cupo_viernes(max_visits_day, cupo_viernes)
    return max_visits_day


def _fecha_inicio(start_date):
    if start_date is None:
        return date.today()
    if isinstance(start_date, datetime):
        return start_date.date()
    return start_date


def como_fecha(valor):
    """`date` a partir de date, datetime, Timestamp o texto dd/mm/aaaa o aaaa-mm-dd."""
    if valor is None or _vacio(valor):
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    if isinstance(valor, pd.Timestamp):
        if pd.isna(valor):
            return None
        return valor.date()
    texto = str(valor).strip()
    if not texto or texto.lower() == "nan":
        return None
    if len(texto) >= 10 and texto[2] == "/" and texto[5] == "/":
        try:
            return date(int(texto[6:10]), int(texto[3:5]), int(texto[0:2]))
        except ValueError:
            return None
    if len(texto) >= 10 and texto[4] == "-" and texto[7] == "-":
        try:
            return date(int(texto[0:4]), int(texto[5:7]), int(texto[8:10]))
        except ValueError:
            return None
    try:
        parsed = pd.to_datetime(texto, dayfirst=True, errors="coerce")
    except (TypeError, ValueError):
        return None
    if parsed is None or pd.isna(parsed):
        return None
    return parsed.date()


def formatear_fecha(valor):
    """Fecha visible: dd/mm/aaaa. Vacío si no hay fecha."""
    fecha = como_fecha(valor)
    if fecha is None:
        return ""
    return f"{fecha.day:02d}/{fecha.month:02d}/{fecha.year:04d}"


def nombre_dia(valor):
    """Día de la semana en español, en minúsculas. Vacío si no hay fecha."""
    fecha = como_fecha(valor)
    if fecha is None:
        return ""
    return DIAS_SEMANA_VISIBLE[fecha.weekday()]


def etiqueta_dia_mapa(valor):
    """Texto del selector del mapa: «28/12/2026 (lunes)»."""
    fecha = como_fecha(valor)
    if fecha is None:
        return ""
    return f"{formatear_fecha(fecha)} ({nombre_dia(fecha)})"


def _como_datetime(dia):
    if isinstance(dia, datetime):
        return dia
    fecha = como_fecha(dia)
    if fecha is None:
        raise ValueError(f"Fecha no reconocida: {dia!r}")
    return datetime.combine(fecha, datetime.min.time())


def dias_del_horizonte(horizon_weeks, start_date, working_days):
    """Días laborables del horizonte, en orden, con la misma regla que el plan."""
    if not working_days:
        return []
    indices = [DIAS_SEMANA.index(dia) for dia in working_days]
    objetivo = horizon_weeks * len(working_days)
    dias = []
    actual = datetime.combine(_fecha_inicio(start_date), datetime.min.time())
    while len(dias) < objetivo:
        if actual.weekday() in indices:
            dias.append(actual)
        actual += timedelta(days=1)
        if len(dias) > 250:
            break
    return dias


def huecos_disponibles(
    horizon_weeks,
    max_visits_day,
    start_date,
    working_days,
    cupo_viernes=None,
    periodos=None,
):
    """Suma de cupos del horizonte. Cada viernes usa su periodo, si lo hay."""
    return sum(
        cupo_diario(dia, max_visits_day, cupo_viernes, periodos)
        for dia in dias_del_horizonte(horizon_weeks, start_date, working_days)
    )


def _agenda_vacia():
    return pd.DataFrame(columns=COLUMNAS_AGENDA)


def _no_programadas_vacio():
    return pd.DataFrame(columns=COLUMNAS_NO_PROGRAMADAS)


def _tipo_visible(client):
    tipo = client["tipo"] if "tipo" in client.index else ""
    if not _vacio(tipo):
        texto = str(tipo).strip()
        if texto and texto.lower() != "nan":
            return texto
    actual = client.get("actual", "") or ""
    potencial = client.get("potencial", "") or ""
    if actual and potencial:
        return f"{actual}{potencial}'"
    return actual


def _freq_numero(freq):
    try:
        numero = float(freq)
    except (TypeError, ValueError):
        return 1.0
    if math.isnan(numero) or numero <= 0:
        return 1.0
    return numero


def _separacion_dias(freq):
    """Días naturales mínimos entre dos visitas: frecuencia × 7."""
    return _freq_numero(freq) * 7.0


def _respeta_separacion(dia, asignados, minimo):
    return all(abs((dia - otro).days) + 1e-9 >= minimo for otro in asignados)


def _fecha_objetivo(dias, indice, total):
    """Fecha objetivo de la visita `indice` de `total`, repartida por el horizonte.

    La visita 0 apunta al primer día laborable. El resto se separa
    horizonte/visitas sobre el tramo de calendario que cubren esos días.
    """
    if not dias:
        return None
    if total <= 1:
        return dias[0]
    inicio = dias[0]
    fin = dias[-1]
    span = (fin - inicio).days
    offset = int(round(indice * span / float(total)))
    if offset < 0:
        offset = 0
    if offset > span:
        offset = span
    return inicio + timedelta(days=offset)


def _numero_ruta(valor):
    """Número de ruta, o None si está vacía o no es una ruta numerada.

    Acepta `3`, `3.0` y `RUTA 3`. El resto (vacío, `RUTA V.`, texto) no
    cuenta como ruta: es compatible con cualquier día.
    """
    if _vacio(valor):
        return None
    texto = str(valor).strip()
    if not texto or texto.lower() == "nan":
        return None
    coincidencia = _RUTA_NUMERO.fullmatch(texto)
    if coincidencia:
        return int(coincidencia.group(1))
    try:
        numero = float(texto.replace(",", "."))
    except ValueError:
        return None
    if math.isnan(numero) or numero < 0:
        return None
    if not math.isclose(numero, round(numero), rel_tol=0.0, abs_tol=1e-9):
        return None
    return int(round(numero))


def _rutas_numericas(carga, dia):
    return {
        numero
        for numero in (_numero_ruta(visita.get("ruta")) for visita in carga[dia])
        if numero is not None
    }


def _ruta_compatible(carga, dia, ruta):
    """True si meter `ruta` en `dia` deja como mucho dos rutas vecinas."""
    numero = _numero_ruta(ruta)
    if numero is None:
        return True
    existentes = _rutas_numericas(carga, dia)
    if not existentes or numero in existentes:
        return True
    if len(existentes) >= 2:
        return False
    unica = next(iter(existentes))
    return abs(unica - numero) == 1


def _radio_ventana(freq):
    """Mitad de la frecuencia, en días naturales, con un mínimo de 3."""
    radio = int(round(_freq_numero(freq) * 3.5))
    if radio < VENTANA_RUTA_MIN_DIAS:
        return VENTANA_RUTA_MIN_DIAS
    return radio


def _en_ventana(dia, objetivo, radio):
    if objetivo is None:
        return True
    return abs((dia - objetivo).days) <= radio


def _rango_ruta(carga, dia, ruta):
    """0 misma ruta, 1 ruta vecina, 2 día sin rutas numeradas."""
    numero = _numero_ruta(ruta)
    existentes = _rutas_numericas(carga, dia)
    if numero is not None and numero in existentes:
        return 0
    if existentes:
        return 1
    return 2


def _elegir_dia(candidatos, objetivo, carga, cuenta, ruta, prefer_routes):
    """Día compatible: misma ruta, vecina, vacío; luego cercanía al objetivo."""

    def clave(dia):
        distancia = abs((dia - objetivo).days) if objetivo is not None else 0
        rango = _rango_ruta(carga, dia, ruta) if prefer_routes else 0
        return (rango, distancia, cuenta[dia], dia)

    return min(candidatos, key=clave)


def _motivo_unico(motivos):
    vistos = []
    for motivo in motivos:
        if motivo and motivo not in vistos:
            vistos.append(motivo)
    if not vistos:
        return MOTIVO_HUECOS
    return "; ".join(vistos)


def _repartir(visitables, dias, max_visits_day, prefer_routes, cupo_viernes=None, periodos=None):
    """Coloca visitas con separación dura y fechas objetivo.

    Devuelve `(carga, no_programadas)`. Si una visita no cabe respetando la
    frecuencia, no se programa: se prefieren menos visitas a menos separación.
    """
    carga = {dia: [] for dia in dias}
    cuenta = {dia: 0 for dia in dias}
    vistos = {dia: set() for dia in dias}
    no_programadas = []

    for _, client in visitables.iterrows():
        objetivo_visitas = int(client["visitas_a_realizar"])
        if objetivo_visitas <= 0:
            continue
        ruta = str(client.get("ruta", ""))
        client_id = client["_id_interno"]
        freq = client["freq_semanas"]
        freq_num = _freq_numero(freq)
        minimo = _separacion_dias(freq)
        asignados = []
        motivos = []
        for indice in range(objetivo_visitas):
            con_hueco = [
                dia
                for dia in dias
                if cuenta[dia] < cupo_diario(dia, max_visits_day, cupo_viernes, periodos)
                and client_id not in vistos[dia]
            ]
            if not con_hueco:
                motivos.append(MOTIVO_HUECOS)
                break
            candidatos = [
                dia
                for dia in con_hueco
                if _respeta_separacion(dia, asignados, minimo)
                and (not asignados or (dia - max(asignados)).days + 1e-9 >= minimo)
            ]
            if not candidatos:
                motivos.append(MOTIVO_SEPARACION)
                continue
            objetivo = _fecha_objetivo(dias, indice, objetivo_visitas)
            radio = _radio_ventana(freq)
            compatibles = [
                dia
                for dia in candidatos
                if _en_ventana(dia, objetivo, radio) and _ruta_compatible(carga, dia, ruta)
            ]
            if not compatibles:
                compatibles = [
                    dia for dia in candidatos if _ruta_compatible(carga, dia, ruta)
                ]
            if not compatibles:
                motivos.append(MOTIVO_RUTA)
                continue
            mejor = _elegir_dia(
                compatibles, objetivo, carga, cuenta, ruta, prefer_routes
            )
            carga[mejor].append(
                {
                    "codigo": client.get("codigo", ""),
                    "nombre": client["nombre_comercial"],
                    "localidad": client.get("localidad", ""),
                    "ruta": ruta,
                    "tipo": _tipo_visible(client),
                    "observaciones": client.get("observaciones", ""),
                    "freq_semanas": freq_num,
                    "_id_interno": client_id,
                }
            )
            cuenta[mejor] += 1
            vistos[mejor].add(client_id)
            asignados.append(mejor)
        programadas = len(asignados)
        faltan = objetivo_visitas - programadas
        if faltan > 0:
            codigo = client.get("codigo", "")
            no_programadas.append(
                {
                    "Comercial": "",
                    "Código": "" if _vacio(codigo) else codigo,
                    "Cliente": client.get("nombre_comercial", ""),
                    "Visitas objetivo": objetivo_visitas,
                    "Programadas": programadas,
                    "No programadas": faltan,
                    "Motivo": _motivo_unico(motivos),
                    "_id_interno": client_id,
                }
            )
    return carga, no_programadas


def _freq_visible(freq):
    numero = _freq_numero(freq) if freq != "" else None
    if numero is None:
        return pd.NA
    if math.isclose(numero, round(numero), rel_tol=0.0, abs_tol=1e-9):
        return int(round(numero))
    return numero


def _semanas_desde_anterior(dias_enteros):
    """Texto visible. Vacío en la primera visita del cliente."""
    if dias_enteros is None:
        return ""
    semanas = dias_enteros / 7.0
    if math.isclose(semanas, round(semanas), rel_tol=0.0, abs_tol=1e-9):
        return str(int(round(semanas)))
    return f"{semanas:.1f}"


def _filas_agenda(carga):
    filas = []
    for dia in sorted(carga):
        fecha = como_fecha(dia)
        for visita in carga[dia]:
            filas.append(
                {
                    "Fecha": formatear_fecha(fecha),
                    "Día": nombre_dia(fecha),
                    "Comercial": "",
                    "Código": visita["codigo"],
                    "Cliente": visita["nombre"],
                    "Localidad": visita["localidad"],
                    "Ruta": visita["ruta"],
                    "Tipo": visita["tipo"],
                    "Frecuencia (sem.)": _freq_visible(visita.get("freq_semanas", "")),
                    "Semanas desde la anterior": "",
                    "Observaciones": visita["observaciones"],
                    "_id_interno": visita["_id_interno"],
                    "_fecha": pd.Timestamp(fecha),
                }
            )
    if not filas:
        return _agenda_vacia()
    agenda = pd.DataFrame(filas, columns=COLUMNAS_AGENDA)
    agenda = agenda.sort_values(["_fecha", "Cliente", "_id_interno"], kind="mergesort")
    anterior = {}
    semanas = []
    for _, row in agenda.iterrows():
        clave = row["_id_interno"]
        fecha = como_fecha(row["_fecha"])
        previa = anterior.get(clave)
        if previa is None or fecha is None:
            semanas.append("")
        else:
            semanas.append(_semanas_desde_anterior((fecha - previa).days))
        if fecha is not None:
            anterior[clave] = fecha
    agenda["Semanas desde la anterior"] = semanas
    agenda["Frecuencia (sem.)"] = pd.to_numeric(agenda["Frecuencia (sem.)"], errors="coerce")
    return agenda.reset_index(drop=True)


def agenda_sin_internas(agenda):
    """Copia visible: sin `_id_interno` ni `_fecha`."""
    if not isinstance(agenda, pd.DataFrame):
        return _agenda_vacia().drop(columns=list(COLUMNAS_AGENDA_INTERNAS), errors="ignore")
    return agenda.drop(columns=list(COLUMNAS_AGENDA_INTERNAS), errors="ignore")


def fechas_agenda(agenda):
    """Fechas reales de la agenda, únicas y ordenadas."""
    if not isinstance(agenda, pd.DataFrame) or agenda.empty:
        return []
    if "_fecha" in agenda.columns:
        valores = [como_fecha(valor) for valor in agenda["_fecha"]]
    elif "Fecha" in agenda.columns:
        valores = [como_fecha(valor) for valor in agenda["Fecha"]]
    else:
        return []
    unicas = sorted({fecha for fecha in valores if fecha is not None})
    return unicas


def filtrar_agenda_dia(agenda, fecha):
    """Filas de un día, comparando la fecha real y no el texto visible."""
    if not isinstance(agenda, pd.DataFrame) or agenda.empty:
        return agenda.iloc[0:0] if isinstance(agenda, pd.DataFrame) else _agenda_vacia()
    objetivo = como_fecha(fecha)
    if objetivo is None:
        return agenda.iloc[0:0]
    if "_fecha" in agenda.columns:
        mascara = agenda["_fecha"].map(como_fecha).eq(objetivo)
    elif "Fecha" in agenda.columns:
        mascara = agenda["Fecha"].map(como_fecha).eq(objetivo)
    else:
        return agenda.iloc[0:0]
    return agenda.loc[mascara].copy()


def _vacio_freq(freq):
    try:
        if freq is None or pd.isna(freq):
            return True
    except TypeError:
        return True
    try:
        return float(freq) <= 0
    except (TypeError, ValueError):
        return True


def generar_plan_detallado(
    df,
    freq_map=None,
    horizon_weeks=12,
    max_visits_day=8,
    prefer_routes=True,
    start_date=None,
    working_days=None,
    *,
    matriz_frecuencias=None,
    estrategia="crecer",
    prioridades=None,
    modelo=None,
    cupo_viernes=None,
    redondeo="arriba",
    periodos_viernes=None,
):
    """Agenda y visitas no programadas.

    Devuelve `(None, tabla vacía)` si no hay clientes visitables con segmento
    válido. Si hay clientes pero ninguna visita cabe, la agenda queda vacía
    y `no_programadas` explica el motivo.
    """
    if working_days is None:
        working_days = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"]

    preparados = asignar_id_interno(
        preparar_clientes(
            df,
            horizon_weeks,
            freq_map,
            matriz_frecuencias=matriz_frecuencias,
            estrategia=estrategia,
            prioridades=prioridades,
            modelo=modelo,
            start_date=start_date,
            redondeo=redondeo,
        )
    )
    if "visitable" in preparados.columns:
        elegibles = preparados["visitable"] == True  # noqa: E712 - mismo criterio que el plan original
    else:
        elegibles = pd.Series(True, index=preparados.index)
    # Frecuencia ausente: no es un segmento planificable. Un 0 manual sigue siendo válido.
    con_frecuencia = ~preparados["freq_semanas"].map(_vacio_freq)
    reconocidos = preparados[elegibles & con_frecuencia]
    if reconocidos.empty:
        return None, _no_programadas_vacio()

    visitables = reconocidos[reconocidos["visitas_a_realizar"] > 0].copy()
    if visitables.empty:
        return _agenda_vacia(), _no_programadas_vacio()

    if "ruta" not in visitables.columns:
        visitables["ruta"] = ""
    if "nombre_comercial" not in visitables.columns:
        visitables["nombre_comercial"] = ""
    visitables = visitables.sort_values(
        ["prioridad", "ruta", "nombre_comercial"],
        kind="mergesort",
    )
    dias = dias_del_horizonte(horizon_weeks, start_date, working_days)
    carga, incidencias = _repartir(
        visitables,
        dias,
        max_visits_day,
        prefer_routes,
        cupo_viernes,
        periodos_viernes,
    )
    agenda = _filas_agenda(carga)
    if incidencias:
        no_programadas = pd.DataFrame(incidencias, columns=COLUMNAS_NO_PROGRAMADAS)
    else:
        no_programadas = _no_programadas_vacio()
    return agenda, no_programadas


def generar_plan(
    df,
    freq_map=None,
    horizon_weeks=12,
    max_visits_day=8,
    prefer_routes=True,
    start_date=None,
    working_days=None,
    *,
    matriz_frecuencias=None,
    estrategia="crecer",
    prioridades=None,
    modelo=None,
    cupo_viernes=None,
    redondeo="arriba",
    periodos_viernes=None,
):
    """Devuelve la agenda, o None si no hay clientes visitables con segmento válido.

    La firma posicional es la de `app.py`. Con `freq_map` y tipos A/B/C/P se
    conserva ese reparto. El viernes, si no se pasan periodos ni
    `cupo_viernes`, sigue a la mitad del máximo. Con periodos, cada viernes
    usa el primero que cubre ese día. `modelo="matriz"`, una matriz propia o
    códigos con prima usan la segmentación en dos ejes. `redondeo="arriba"`
    es el cálculo de siempre; `"cercano"` redondea al entero más próximo, con
    al menos 1 visita si el cliente entra en el plan.

    Entre dos visitas del mismo cliente hay al menos frecuencia × 7 días
    naturales. Si una visita no cabe, no se programa. En un mismo día y
    comercial caben como mucho dos rutas numeradas, y solo si son vecinas.
    """
    agenda, _no_programadas = generar_plan_detallado(
        df,
        freq_map,
        horizon_weeks,
        max_visits_day,
        prefer_routes,
        start_date,
        working_days,
        matriz_frecuencias=matriz_frecuencias,
        estrategia=estrategia,
        prioridades=prioridades,
        modelo=modelo,
        cupo_viernes=cupo_viernes,
        redondeo=redondeo,
        periodos_viernes=periodos_viernes,
    )
    return agenda


def _comercial_de(row):
    if "comercial" not in row.index:
        return "Sin comercial"
    valor = row["comercial"]
    if _vacio(valor):
        return "Sin comercial"
    texto = str(valor).strip()
    return texto or "Sin comercial"


def _estado_carga(saldo):
    if saldo > 0:
        return "Tiempo ocioso"
    if saldo < 0:
        return "Sobreesfuerzo"
    return "Ajustado"


def _bloque_cuadre(clientes, conteo, huecos):
    """Cobertura y capacidad de un grupo de clientes que comparten agenda."""
    faltantes = []
    objetivo_visitas = 0
    planificadas = 0
    cubiertos = 0
    objetivo_clientes = 0
    for _, cliente in clientes.iterrows():
        meta = int(cliente["visitas_a_realizar"])
        hechas = int(conteo.get(cliente["_id_interno"], 0))
        planificadas += hechas
        if meta <= 0:
            continue
        objetivo_clientes += 1
        objetivo_visitas += meta
        if hechas >= meta:
            cubiertos += 1
        if hechas < meta:
            codigo = cliente["codigo"] if "codigo" in cliente.index else ""
            faltantes.append(
                {
                    "comercial": cliente["_comercial"],
                    "id_interno": cliente["_id_interno"],
                    "codigo": "" if _vacio(codigo) else str(codigo),
                    "nombre": cliente.get("nombre_comercial", ""),
                    "visitas_objetivo": meta,
                    "visitas_planificadas": hechas,
                    "visitas_faltantes": meta - hechas,
                }
            )
    faltantes.sort(key=lambda item: (str(item["nombre"]), str(item["id_interno"])))
    if huecos > 0:
        porcentaje = 100.0 * objetivo_visitas / huecos
    elif objetivo_visitas == 0:
        porcentaje = 0.0
    else:
        porcentaje = float("inf")
    saldo = huecos - objetivo_visitas
    cuadra = not faltantes and planificadas == objetivo_visitas
    return {
        "cobertura": {
            "clientes_objetivo": objetivo_clientes,
            "clientes_cubiertos": cubiertos,
            "visitas_objetivo": objetivo_visitas,
            "visitas_planificadas": planificadas,
            "cuadra": cuadra,
            "faltantes": faltantes,
        },
        "capacidad": {
            "huecos_disponibles": huecos,
            "visitas_demandadas": objetivo_visitas,
            "visitas_asignadas": planificadas,
            "saldo": saldo,
            "porcentaje_carga": porcentaje,
            "estado": _estado_carga(saldo),
        },
    }


def _conteo_agenda(agenda, enriquecido):
    if agenda is None or not isinstance(agenda, pd.DataFrame) or agenda.empty:
        return {}
    if "_id_interno" in agenda.columns:
        return {clave: int(valor) for clave, valor in agenda.groupby("_id_interno").size().items()}
    if "Cliente" not in agenda.columns or "nombre_comercial" not in enriquecido.columns:
        return {}
    nombres = enriquecido["nombre_comercial"].map(lambda valor: "" if _vacio(valor) else str(valor))
    if not nombres.is_unique:
        return {}
    por_nombre = dict(zip(nombres, enriquecido["_id_interno"]))
    conteo = {}
    for nombre, visitas in agenda.groupby("Cliente").size().items():
        id_interno = por_nombre.get(nombre)
        if id_interno is not None:
            conteo[id_interno] = int(visitas)
    return conteo


def cuadrar_cobertura(
    df,
    agenda,
    horizon_weeks,
    max_visits_day,
    start_date,
    working_days,
    freq_map=None,
    *,
    matriz_frecuencias=None,
    estrategia="crecer",
    prioridades=None,
    modelo=None,
    cupo_viernes=None,
    redondeo="arriba",
    periodos_viernes=None,
):
    """Cobertura y capacidad por comercial, más el resumen global.

    Cada comercial tiene su propia agenda: los huecos del horizonte (viernes
    a la mitad) se le cuentan enteros, y el resumen suma esas agendas. `cuadra`
    es verdadero solo si cada cliente objetivo tiene todas sus visitas y no
    sobra ninguna. Quien tiene 0 visitas a realizar (no le toca turno, o lo
    dejó a 0 a mano) no es objetivo y no sale en `faltantes`. Si no cuadra,
    `faltantes` detalla el cliente y las visitas que le faltan. El estado de
    carga compara huecos con visitas demandadas:
    «Tiempo ocioso», «Ajustado» o «Sobreesfuerzo».
    """
    if working_days is None:
        working_days = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"]
    enriquecido = asignar_id_interno(
        preparar_clientes(
            df,
            horizon_weeks,
            freq_map,
            matriz_frecuencias=matriz_frecuencias,
            estrategia=estrategia,
            prioridades=prioridades,
            modelo=modelo,
            start_date=start_date,
            redondeo=redondeo,
        )
    )
    enriquecido["_comercial"] = [_comercial_de(row) for _, row in enriquecido.iterrows()]
    if "visitable" in enriquecido.columns:
        enriquecido = enriquecido[enriquecido["visitable"] == True].copy()  # noqa: E712
    huecos = huecos_disponibles(
        horizon_weeks,
        max_visits_day,
        start_date,
        working_days,
        cupo_viernes,
        periodos_viernes,
    )
    conteo = _conteo_agenda(agenda, enriquecido)

    nombres = sorted(enriquecido["_comercial"].unique()) if not enriquecido.empty else []
    por_comercial = {}
    for nombre in nombres:
        grupo = enriquecido[enriquecido["_comercial"] == nombre]
        por_comercial[nombre] = _bloque_cuadre(grupo, conteo, huecos)

    if not por_comercial:
        resumen = _bloque_cuadre(enriquecido.iloc[0:0], {}, 0)
    else:
        resumen = _bloque_cuadre(enriquecido, conteo, huecos * len(por_comercial))
        # El resumen junta los faltantes de todos; _bloque_cuadre ya los trae
        # porque `enriquecido` incluye a todos los comerciales.
    return {"por_comercial": por_comercial, "resumen": resumen}


def _texto_ruta(valor):
    if _vacio(valor):
        return ""
    texto = str(valor).strip()
    if not texto or texto.lower() == "nan":
        return ""
    return texto


def _texto_nombre(valor):
    if _vacio(valor):
        return ""
    texto = str(valor).strip()
    if texto.lower() == "nan":
        return ""
    return texto


def _balance_numeros(visitas, huecos):
    """Saldo = huecos − visitas a realizar. Negativo: por encima del cupo."""
    saldo = int(huecos) - int(visitas)
    return {
        "huecos": int(huecos),
        "visitas": int(visitas),
        "saldo": saldo,
        "estado": _estado_carga(saldo),
    }


def _registros_panel(
    df,
    horizon_weeks,
    freq_map,
    matriz_frecuencias,
    estrategia,
    prioridades,
    modelo,
    start_date,
    redondeo,
):
    """Una ficha por cliente visitable. No modifica `df`."""
    enriquecido = asignar_id_interno(
        preparar_clientes(
            df,
            horizon_weeks,
            freq_map,
            matriz_frecuencias=matriz_frecuencias,
            estrategia=estrategia,
            prioridades=prioridades,
            modelo=modelo,
            start_date=start_date,
            redondeo=redondeo,
        )
    )
    if "visitable" in enriquecido.columns:
        enriquecido = enriquecido[enriquecido["visitable"] == True].copy()  # noqa: E712
    registros = []
    for _, row in enriquecido.iterrows():
        ref = row["_ref"] if "_ref" in row.index else ""
        ref = "" if _vacio(ref) else str(ref).strip()
        registros.append(
            {
                "_ref": ref,
                "comercial": _comercial_de(row),
                "nombre": _texto_nombre(row["nombre_comercial"]) if "nombre_comercial" in row.index else "",
                "actual": "" if _vacio(row.get("actual", "")) else str(row.get("actual", "")),
                "potencial": "" if _vacio(row.get("potencial", "")) else str(row.get("potencial", "")),
                "ruta": _texto_ruta(row["ruta"]) if "ruta" in row.index else "",
                "prioridad": int(row["prioridad"]),
                "visitas": int(row["visitas_a_realizar"]),
                "freq": row["freq_semanas"],
                "manual_cero": _visita_manual(row) == 0,
            }
        )
    return registros


def _orden_menor_prioridad(clientes):
    """Menor prioridad primero. A igualdad, el que el plan colocaría más tarde.

    El plan ordena por prioridad, ruta y nombre de menor a mayor. Aquí se
    invierte ese orden para tocar antes a quien entraría al final.
    """
    orden = sorted(
        clientes,
        key=lambda c: (c["ruta"], c["nombre"], c["_ref"]),
        reverse=True,
    )
    return sorted(orden, key=lambda c: -int(c["prioridad"]))


def _orden_para_mover(clientes, rutas_destino):
    """Como la menor prioridad, y a igualdad se prefiere la ruta que el destino ya hace."""
    orden = sorted(
        clientes,
        key=lambda c: (c["ruta"], c["nombre"], c["_ref"]),
        reverse=True,
    )
    orden = sorted(
        orden,
        key=lambda c: 0 if c["ruta"] and c["ruta"] in rutas_destino else 1,
    )
    return sorted(orden, key=lambda c: -int(c["prioridad"]))


def _rutas_activas(clientes):
    return {c["ruta"] for c in clientes if c["visitas"] > 0 and c["ruta"]}


def _orden_mayor_prioridad(clientes):
    return list(reversed(_orden_menor_prioridad(clientes)))


def _dias_con_cupo(dias, max_visits_day, cupo_viernes, periodos):
    return [
        dia
        for dia in dias
        if cupo_diario(dia, max_visits_day, cupo_viernes, periodos) > 0
    ]


def _max_visitas_por_espaciado(dias, freq):
    if not dias or _vacio_freq(freq):
        return 0
    minimo = _separacion_dias(freq)
    n = 0
    ultimo = None
    for dia in dias:
        if ultimo is None or (dia - ultimo).days + 1e-9 >= minimo:
            n += 1
            ultimo = dia
    return n


def _clientes_a_anadir(clientes, libres, dias):
    if libres <= 0:
        return []
    actuales = {}
    topes = {}
    cache_tope = {}
    orden = []
    for cliente in _orden_mayor_prioridad(clientes):
        if cliente.get("manual_cero") or not cliente["_ref"] or _vacio_freq(cliente.get("freq")):
            continue
        clave_freq = float(cliente["freq"])
        if clave_freq not in cache_tope:
            cache_tope[clave_freq] = _max_visitas_por_espaciado(dias, cliente["freq"])
        tope = cache_tope[clave_freq]
        if int(cliente["visitas"]) >= tope:
            continue
        actuales[cliente["_ref"]] = int(cliente["visitas"])
        topes[cliente["_ref"]] = tope
        orden.append(cliente)
    if not orden:
        return []
    pendientes = int(libres)
    while pendientes > 0:
        avanzo = False
        for cliente in orden:
            if pendientes <= 0:
                break
            ref = cliente["_ref"]
            if actuales[ref] < topes[ref]:
                actuales[ref] += 1
                pendientes -= 1
                avanzo = True
        if not avanzo:
            break
    return [
        (cliente, actuales[cliente["_ref"]])
        for cliente in orden
        if actuales[cliente["_ref"]] != int(cliente["visitas"])
    ]


def _clientes_a_reducir(clientes, exceso):
    """Como mucho una visita por cliente, y nunca por debajo de 1.

    Solo entran quienes tienen 2 o más visitas a realizar y una `_ref`
    con la que se pueda escribir el maestro. Se cogen tantos como haga
    falta para cubrir el exceso, o todos los que se puedan si no llegan.
    """
    if exceso <= 0:
        return []
    candidatos = [
        c for c in _orden_menor_prioridad(clientes) if int(c["visitas"]) >= 2 and c["_ref"]
    ]
    return candidatos[: int(exceso)]


def _clientes_a_mover(clientes, exceso, libre, rutas_destino):
    """Prefijo de menor prioridad cuyas visitas cubren el exceso y caben en `libre`.

    No se salta a un cliente: si el siguiente no cabe entero, ese destino
    no sirve. Así no se mueve a alguien de más prioridad dejando atrás al
    de menos. Hace falta `_ref` para poder cambiar el comercial.
    """
    if exceso <= 0 or libre <= 0:
        return None
    orden = [
        c
        for c in _orden_para_mover(clientes, rutas_destino)
        if int(c["visitas"]) > 0 and c["_ref"]
    ]
    elegidos = []
    suma = 0
    for cliente in orden:
        visitas = int(cliente["visitas"])
        if suma + visitas > int(libre):
            break
        elegidos.append(cliente)
        suma += visitas
        if suma >= int(exceso):
            return elegidos
    return None


def _cambio_base(cliente, visitas_propuestas, comercial_propuesto):
    return {
        "_ref": cliente["_ref"],
        "nombre": cliente["nombre"],
        "actual": cliente["actual"],
        "potencial": cliente["potencial"],
        "ruta": cliente["ruta"],
        "visitas": int(cliente["visitas"]),
        "visitas_propuestas": int(visitas_propuestas),
        "comercial_propuesto": comercial_propuesto,
    }


def _id_propuesta(tipo, comercial, destino, cambios):
    partes = [tipo, comercial, destino or ""]
    for cambio in cambios:
        partes.append(
            f"{cambio['_ref']}:{cambio['visitas_propuestas']}:{cambio['comercial_propuesto']}"
        )
    return "|".join(partes)


def _propuesta_visitas(tipo, comercial, info, cambios, hueco, signo):
    afectadas = sum(
        abs(int(cambio["visitas_propuestas"]) - int(cambio["visitas"])) for cambio in cambios
    )
    return {
        "id": _id_propuesta(tipo, comercial, "", cambios),
        "tipo": tipo,
        "comercial": comercial,
        "destino": "",
        "exceso": hueco,
        "clientes_afectados": len(cambios),
        "visitas_afectadas": afectadas,
        "saldo_antes": int(info["saldo"]),
        "saldo_despues": int(info["saldo"]) + signo * afectadas,
        "destino_saldo_antes": None,
        "destino_saldo_despues": None,
        "cubre_exceso": afectadas >= hueco,
        "cambios": cambios,
    }


def _propuesta_reducir(comercial, info, clientes):
    exceso = -int(info["saldo"])
    elegidos = _clientes_a_reducir(clientes, exceso)
    if not elegidos:
        return None
    cambios = [
        _cambio_base(cliente, int(cliente["visitas"]) - 1, comercial) for cliente in elegidos
    ]
    return _propuesta_visitas("reducir", comercial, info, cambios, exceso, 1)


def _propuesta_anadir(comercial, info, clientes, dias):
    libres = int(info["saldo"])
    elegidos = _clientes_a_anadir(clientes, libres, dias)
    if not elegidos:
        return None
    cambios = [
        _cambio_base(cliente, visitas, comercial) for cliente, visitas in elegidos
    ]
    return _propuesta_visitas("anadir", comercial, info, cambios, libres, -1)


def _propuesta_mover(comercial, info, clientes, por_comercial, rutas):
    exceso = -int(info["saldo"])
    opciones = []
    for destino, dest_info in por_comercial.items():
        if destino == comercial or int(dest_info["saldo"]) <= 0:
            continue
        elegidos = _clientes_a_mover(
            clientes, exceso, int(dest_info["saldo"]), rutas.get(destino, set())
        )
        if not elegidos:
            continue
        visitas = sum(int(c["visitas"]) for c in elegidos)
        coincidencias = sum(
            1 for c in elegidos if c["ruta"] and c["ruta"] in rutas.get(destino, set())
        )
        opciones.append(
            (
                len(elegidos),
                -coincidencias,
                -(int(dest_info["saldo"]) - visitas),
                destino,
                elegidos,
                visitas,
            )
        )
    if not opciones:
        return None
    opciones.sort(key=lambda item: item[:4])
    _n, _coincidencias, _hueco, destino, elegidos, visitas = opciones[0]
    dest_info = por_comercial[destino]
    cambios = [
        _cambio_base(cliente, int(cliente["visitas"]), destino) for cliente in elegidos
    ]
    return {
        "id": _id_propuesta("mover", comercial, destino, cambios),
        "tipo": "mover",
        "comercial": comercial,
        "destino": destino,
        "exceso": exceso,
        "clientes_afectados": len(cambios),
        "visitas_afectadas": int(visitas),
        "saldo_antes": int(info["saldo"]),
        "saldo_despues": int(info["saldo"]) + int(visitas),
        "destino_saldo_antes": int(dest_info["saldo"]),
        "destino_saldo_despues": int(dest_info["saldo"]) - int(visitas),
        "cubre_exceso": int(visitas) >= exceso,
        "cambios": cambios,
    }


def panel_de_cuadre(
    df,
    horizon_weeks,
    max_visits_day,
    start_date,
    working_days,
    freq_map=None,
    *,
    matriz_frecuencias=None,
    estrategia="crecer",
    prioridades=None,
    modelo=None,
    cupo_viernes=None,
    redondeo="arriba",
    periodos_viernes=None,
):
    """Saldo en vivo por comercial y propuestas que todavía no se han aplicado.

    El saldo es el de la capacidad del cuadre: huecos del horizonte menos
    visitas a realizar. No mira si el reparto del día ha podido colocarlas.
    Positivo: huecos libres. Negativo: visitas por encima del cupo.

    Las propuestas no modifican `df`. Reducir baja 1 visita, fijando la
    cifra manual, en los clientes de menor prioridad que aún tengan al
    menos 2. Mover pasa clientes enteros a un comercial con huecos libres,
    los menos posibles, y solo si ese destino puede absorber todas las
    visitas movidas. Añadir sube visitas, de una en una y por prioridad,
    hasta llenar los huecos libres o hasta que ningún cliente quepa más
    con la separación mínima.
    """
    if working_days is None:
        working_days = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"]
    registros = _registros_panel(
        df,
        horizon_weeks,
        freq_map,
        matriz_frecuencias,
        estrategia,
        prioridades,
        modelo,
        start_date,
        redondeo,
    )
    huecos = huecos_disponibles(
        horizon_weeks,
        max_visits_day,
        start_date,
        working_days,
        cupo_viernes,
        periodos_viernes,
    )
    grupos = {}
    for registro in registros:
        grupos.setdefault(registro["comercial"], []).append(registro)

    por_comercial = {}
    for nombre in sorted(grupos):
        visitas = sum(int(c["visitas"]) for c in grupos[nombre] if int(c["visitas"]) > 0)
        por_comercial[nombre] = _balance_numeros(visitas, huecos)

    if not por_comercial:
        resumen = _balance_numeros(0, 0)
    else:
        resumen = _balance_numeros(
            sum(info["visitas"] for info in por_comercial.values()),
            huecos * len(por_comercial),
        )

    rutas = {nombre: _rutas_activas(grupo) for nombre, grupo in grupos.items()}
    dias_cupo = _dias_con_cupo(
        dias_del_horizonte(horizon_weeks, start_date, working_days),
        max_visits_day,
        cupo_viernes,
        periodos_viernes,
    )
    propuestas = []
    for nombre in sorted(por_comercial):
        info = por_comercial[nombre]
        if info["saldo"] < 0:
            reducir = _propuesta_reducir(nombre, info, grupos[nombre])
            if reducir is not None:
                propuestas.append(reducir)
            mover = _propuesta_mover(nombre, info, grupos[nombre], por_comercial, rutas)
            if mover is not None:
                propuestas.append(mover)
        elif info["saldo"] > 0:
            anadir = _propuesta_anadir(nombre, info, grupos[nombre], dias_cupo)
            if anadir is not None:
                propuestas.append(anadir)

    return {
        "por_comercial": por_comercial,
        "resumen": resumen,
        "propuestas": propuestas,
        "huecos_por_comercial": int(huecos) if por_comercial else 0,
    }
