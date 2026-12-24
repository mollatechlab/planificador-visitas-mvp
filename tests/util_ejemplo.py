"""Atajos para armar tablas ficticias. Todos los nombres llevan la marca EJEMPLO."""

import pandas as pd

DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"]


def fechas_reales(agenda):
    """Serie datetime de la agenda. Usa `_fecha` si está; si no, lee dd/mm/aaaa."""
    if "_fecha" in agenda.columns:
        return pd.to_datetime(agenda["_fecha"])
    return pd.to_datetime(agenda["Fecha"], dayfirst=True)


def ejemplo(**cambios):
    fila = {
        "comercial": "EJEMPLO Norte",
        "codigo": None,
        "nombre_comercial": "EJEMPLO Cliente",
        "localidad": "EJEMPLOVILLE",
        "ruta": "RUTA-EJEMPLO",
        "tipo": "A",
        "observaciones": "DATOS FICTICIOS",
        "visitable": True,
    }
    fila.update(cambios)
    return fila


def tabla(filas):
    return pd.DataFrame(filas)
