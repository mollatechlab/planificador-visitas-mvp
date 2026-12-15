"""Planificación de visitas comerciales.

Las reglas de «un cliente no sale más de una vez el mismo día» y de
espaciado usan un identificador interno por fila. La columna `codigo` no
sirve como clave: si falta, `str` de ese valor es la cadena 'nan' (todos
los clientes sin código colapsan en uno) y algunos códigos están repetidos
entre clientes distintos.
"""

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

PRIORITY_MAP = {"A": 1, "B": 2, "C": 3, "P": 4}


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


def generar_plan(
    df,
    freq_map,
    horizon_weeks,
    max_visits_day,
    prefer_routes,
    start_date,
    working_days,
):
    """Devuelve la agenda, o None si no hay clientes visitables A/B/C/P."""
    visitables = df[df.get("visitable", True) == True].copy()
    visitables = visitables[visitables["tipo"].isin(["A", "B", "C", "P"])]

    if visitables.empty:
        return None

    visitables["freq_semanas"] = visitables["tipo"].map(freq_map)
    visitables["visitas_necesarias"] = np.ceil(
        horizon_weeks / visitables["freq_semanas"]
    ).astype(int)
    visitables["prioridad"] = visitables["tipo"].map(PRIORITY_MAP)
    visitables = visitables.sort_values(["prioridad", "ruta", "nombre_comercial"])
    visitables = asignar_id_interno(visitables)

    day_names = [
        "Lunes",
        "Martes",
        "Miércoles",
        "Jueves",
        "Viernes",
        "Sábado",
        "Domingo",
    ]
    working_indices = [day_names.index(d) for d in working_days]

    plan_days = []
    current = datetime.combine(start_date, datetime.min.time())
    while len(plan_days) < horizon_weeks * len(working_days):
        if current.weekday() in working_indices:
            plan_days.append(current)
        current += timedelta(days=1)
        if len(plan_days) > 250:
            break

    daily_load = {d: [] for d in plan_days}
    daily_count = {d: 0 for d in plan_days}
    daily_clients = {d: set() for d in plan_days}

    for _, client in visitables.iterrows():
        visitas_restantes = int(client["visitas_necesarias"])
        ruta = str(client.get("ruta", ""))
        client_id = client["_id_interno"]

        assigned_days = []
        for i in range(visitas_restantes):
            candidates = [
                d
                for d in plan_days
                if daily_count[d] < max_visits_day and client_id not in daily_clients[d]
            ]
            if not candidates:
                break

            if prefer_routes and ruta and ruta != "nan":
                preferred = [
                    d
                    for d in candidates
                    if any(str(c.get("ruta", "")) == ruta for c in daily_load[d])
                ]
                if preferred:
                    candidates = preferred

            if assigned_days:
                last_assigned = max(assigned_days)
                min_gap = max(1, int(client["freq_semanas"] * 5 * 0.7))
                spaced = [d for d in candidates if (d - last_assigned).days >= min_gap]
                if spaced:
                    candidates = spaced

            best_day = min(candidates, key=lambda d: daily_count[d])

            daily_load[best_day].append(
                {
                    "codigo": client.get("codigo", ""),
                    "nombre": client["nombre_comercial"],
                    "localidad": client.get("localidad", ""),
                    "ruta": ruta,
                    "tipo": client["tipo"],
                    "observaciones": client.get("observaciones", ""),
                }
            )
            daily_count[best_day] += 1
            daily_clients[best_day].add(client_id)
            assigned_days.append(best_day)

    agenda = []
    for day in sorted(daily_load.keys()):
        for v in daily_load[day]:
            agenda.append(
                {
                    "Fecha": day.strftime("%Y-%m-%d"),
                    "Día": day.strftime("%A"),
                    "Código": v["codigo"],
                    "Cliente": v["nombre"],
                    "Localidad": v["localidad"],
                    "Ruta": v["ruta"],
                    "Tipo": v["tipo"],
                    "Observaciones": v["observaciones"],
                }
            )

    return pd.DataFrame(agenda)
