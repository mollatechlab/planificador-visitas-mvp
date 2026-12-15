"""Plan con clientes ficticios (marca EJEMPLO).

Varios no tienen `codigo` y otros comparten COD-EJEMPLO-DUP. Con capacidad
de sobra, cada cliente visitable recibe las visitas de su frecuencia, y
ninguno aparece dos veces el mismo día.
"""

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from planificador import asignar_id_interno, generar_plan

EJEMPLO = Path(__file__).resolve().parents[1] / "tests" / "ejemplos" / "clientes_ejemplo.csv"

FREQ = {"A": 2, "B": 1, "C": 2, "P": 4}
HORIZON = 2
MAX_DAY = 8
START = date(2026, 1, 5)
DAYS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"]


def _plan(df):
    return generar_plan(
        df,
        freq_map=FREQ,
        horizon_weeks=HORIZON,
        max_visits_day=MAX_DAY,
        prefer_routes=True,
        start_date=START,
        working_days=DAYS,
    )


def _visitables(df):
    visitables = df[df["visitable"] == True].copy()
    return visitables[visitables["tipo"].isin(["A", "B", "C", "P"])]


def test_id_unico_y_estable_si_falta_el_codigo_o_esta_duplicado():
    df = pd.read_csv(EJEMPLO)
    primera = asignar_id_interno(df)
    segunda = asignar_id_interno(df)

    assert primera["_id_interno"].tolist() == segunda["_id_interno"].tolist()
    assert primera["_id_interno"].is_unique
    assert not primera["_id_interno"].isin(["nan", "COD-EJEMPLO-DUP"]).any()

    sin_codigo = primera[primera["codigo"].isna()]
    assert len(sin_codigo) >= 2
    assert sin_codigo["_id_interno"].nunique() == len(sin_codigo)

    duplicados = primera[primera["codigo"] == "COD-EJEMPLO-DUP"]
    assert len(duplicados) >= 2
    assert duplicados["_id_interno"].nunique() == len(duplicados)

    # El id sigue al índice de la fila cargada, también si se filtran otras filas.
    sub = asignar_id_interno(df.iloc[1::2])
    for idx in sub.index:
        assert sub.at[idx, "_id_interno"] == primera.at[idx, "_id_interno"]


def test_todos_reciben_visitas_y_ningun_cliente_repite_dia():
    df = pd.read_csv(EJEMPLO)
    original = df.copy()
    agenda = _plan(df)
    pd.testing.assert_frame_equal(df, original)

    assert agenda is not None and not agenda.empty

    visitables = _visitables(df)
    esperadas = np.ceil(HORIZON / visitables["tipo"].map(FREQ)).astype(int)
    conteo = agenda.groupby("Cliente").size()

    assert set(conteo.index) == set(visitables["nombre_comercial"])
    for nombre, n in zip(visitables["nombre_comercial"], esperadas):
        assert conteo[nombre] == n, nombre

    # Un cliente real no sale dos veces el mismo día.
    assert not agenda.duplicated(["Fecha", "Cliente"]).any()
    assert int(agenda.groupby("Fecha").size().max()) <= MAX_DAY

    # Quienes no tienen código no comparten cupo: en algún día coinciden varios.
    sin_codigo = set(
        visitables.loc[visitables["codigo"].isna(), "nombre_comercial"]
    )
    por_dia_sin_codigo = (
        agenda[agenda["Cliente"].isin(sin_codigo)].groupby("Fecha")["Cliente"].nunique()
    )
    assert int(por_dia_sin_codigo.max()) >= 2

    # El mismo código en clientes distintos tampoco los bloquea entre sí.
    dup = agenda[agenda["Código"].astype(str) == "COD-EJEMPLO-DUP"]
    assert dup["Cliente"].nunique() == 12
    assert int(dup.groupby("Fecha")["Cliente"].nunique().max()) >= 2

    # Espaciado por frecuencia (tipo B: dos visitas, hueco mínimo de la regla).
    min_gap = max(1, int(FREQ["B"] * 5 * 0.7))
    b_names = set(visitables.loc[visitables["tipo"] == "B", "nombre_comercial"])
    for nombre, grupo in agenda[agenda["Cliente"].isin(b_names)].groupby("Cliente"):
        fechas = sorted(pd.to_datetime(grupo["Fecha"]))
        assert len(fechas) >= 2
        for previa, siguiente in zip(fechas, fechas[1:]):
            assert (siguiente - previa).days >= min_gap

    excluidos = {"EJEMPLO NoVisitable 01", "EJEMPLO TipoInvalido 01"}
    assert excluidos.isdisjoint(set(agenda["Cliente"]))


def test_plan_determinista():
    df = pd.read_csv(EJEMPLO)
    pd.testing.assert_frame_equal(_plan(df), _plan(df))


def test_sin_visitables_no_hay_plan():
    df = pd.DataFrame(
        {
            "codigo": [None, "COD-EJEMPLO"],
            "nombre_comercial": ["EJEMPLO Fuera 01", "EJEMPLO Fuera 02"],
            "localidad": ["EJEMPLOVILLE", "EJEMPLOVILLE"],
            "ruta": ["RUTA-EJEMPLO", "RUTA-EJEMPLO"],
            "tipo": ["A", "Z"],
            "observaciones": ["DATOS FICTICIOS", "DATOS FICTICIOS"],
            "visitable": [False, True],
        }
    )
    assert _plan(df) is None
