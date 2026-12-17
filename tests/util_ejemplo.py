"""Atajos para armar tablas ficticias. Todos los nombres llevan la marca EJEMPLO."""

import pandas as pd

DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"]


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
