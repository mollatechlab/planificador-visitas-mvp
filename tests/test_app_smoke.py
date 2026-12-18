"""Humo de la app con datos ficticios (EJEMPLO). No abre el maestro real."""

import os
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest

RAIZ = Path(__file__).resolve().parents[1]
APP = RAIZ / "app.py"
EJEMPLO = RAIZ / "tests" / "ejemplos" / "clientes_ejemplo.csv"

BLOQUE_PASSWORD = """# --- Password protection ---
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
"""


def test_la_proteccion_por_contrasena_sigue_igual():
    texto = APP.read_text(encoding="utf-8")
    assert BLOQUE_PASSWORD in texto
    assert "clientes_limpios.csv" not in texto or "PLANIFICADOR_CSV" in texto


def _app(csv_path):
    os.environ["PLANIFICADOR_CSV"] = str(csv_path)
    at = AppTest.from_file(APP, default_timeout=90)
    at.session_state["password_correct"] = True
    return at.run()


def test_smoke_con_maestro_de_ejemplo_genera_el_cuadre(monkeypatch):
    monkeypatch.setenv("PLANIFICADOR_CSV", str(EJEMPLO))
    at = _app(EJEMPLO)
    assert not at.exception, at.exception

    assert len(at.file_uploader) == 1
    assert at.selectbox(key="comercial_sel").value == "Todos"
    assert at.selectbox(key="estrategia_sel").value == "Crecer (por defecto)"
    assert at.selectbox(key="redondeo_sel").value == "Hacia arriba"
    periodos = at.data_editor(key="editor_periodos").value
    assert list(periodos["nombre"]) == ["Invierno", "Verano"]
    assert int(periodos.loc[periodos["nombre"] == "Invierno", "visitas"].iloc[0]) == 0
    assert int(periodos.loc[periodos["nombre"] == "Verano", "visitas"].iloc[0]) == 4
    assert at.data_editor(key="editor_periodos").editing_mode == "dynamic"
    assert at.data_editor(key="editor_clientes").editing_mode == "dynamic"
    assert at.data_editor(key="editor_matriz").editing_mode == "fixed"

    editor = at.data_editor(key="editor_clientes").value
    assert len(editor) == len(pd.read_csv(EJEMPLO))
    assert editor["nombre_comercial"].astype(str).str.contains("EJEMPLO").all()
    assert set(editor["actual"]) <= {"", "A", "B", "C", "P"}
    assert "segmento" in editor.columns
    assert "visitas_recomendadas" in editor.columns
    assert "turno" in editor.columns
    assert "visitas_manual" in editor.columns
    assert "avisos" in editor.columns

    textos = " ".join(elemento.value for elemento in at.caption)
    assert "1/10" in textos
    assert "mitad" in textos
    assert "siguiente plan" in textos.casefold()
    assert any(elemento.value == "Panel de cuadre" for elemento in at.subheader)
    assert len(at.metric) >= 2
    assert all("por encima" not in metrica.value for metrica in at.metric)

    filas_antes = len(at.session_state["clientes"])
    at.slider(key="horizonte").set_value(10).run()
    assert not at.exception, at.exception
    assert len(at.session_state["clientes"]) == filas_antes

    at.button(key="generar").click().run()
    assert not at.exception, at.exception
    subtitulos = " ".join(elemento.value for elemento in at.subheader)
    assert "Cuadre por comercial" in subtitulos
    etiquetas = [boton.label for boton in at.download_button]
    assert any("CSV" in etiqueta for etiqueta in etiquetas)
    assert any("maestro" in etiqueta.lower() and "Excel" in etiqueta for etiqueta in etiquetas)
    assert any("Plan" in etiqueta for etiqueta in etiquetas)

    contenido = (
        "comercial,codigo,nombre_comercial,localidad,ruta,tipo,observaciones,visitable\n"
        "EJEMPLO Norte,COD-EJEMPLO-NUEVO,EJEMPLO Subido,Valencia,RUTA-EJEMPLO,CA',DATOS FICTICIOS,True\n"
    ).encode("utf-8")
    at.file_uploader[0].upload("maestro_ejemplo.csv", contenido, "text/csv").run()
    assert not at.exception, at.exception
    sustituido = at.data_editor(key="editor_clientes").value
    assert list(sustituido["nombre_comercial"]) == ["EJEMPLO Subido"]
    assert sustituido.iloc[0]["actual"] == "C"
    assert sustituido.iloc[0]["potencial"] == "A"
    assert sustituido.iloc[0]["segmento"] == "CA'"


def test_smoke_sin_fichero_el_cargador_sigue_disponible(tmp_path, monkeypatch):
    inexistente = tmp_path / "no-hay-maestro.csv"
    monkeypatch.setenv("PLANIFICADOR_CSV", str(inexistente))
    at = _app(inexistente)
    assert not at.exception, at.exception
    assert len(at.file_uploader) == 1
    assert at.data_editor(key="editor_clientes").editing_mode == "dynamic"
    assert len(at.session_state["clientes"]) == 0
    assert any(elemento.value == "Panel de cuadre" for elemento in at.subheader)


def _delta(metrica):
    texto = metrica.proto.delta.strip().replace("−", "-").replace("+", "")
    return int(float(texto))


def test_smoke_redondeo_y_viernes_recalculan_sin_generar(monkeypatch):
    monkeypatch.setenv("PLANIFICADOR_CSV", str(EJEMPLO))
    at = _app(EJEMPLO)
    assert not at.exception, at.exception

    from datetime import date

    at.date_input(key="fecha_inicio").set_value(date(2026, 12, 21)).run()
    assert not at.exception, at.exception
    contenido_cero = (
        "comercial,codigo,nombre_comercial,localidad,ruta,tipo,observaciones,visitable,visitas_manual\n"
        "EJEMPLO Norte,COD-EJEMPLO-0,EJEMPLO Cero,EJEMPLOVILLE,RUTA-EJEMPLO,A,DATOS FICTICIOS,True,0\n"
    ).encode("utf-8")
    at.file_uploader[0].upload("maestro_ejemplo.csv", contenido_cero, "text/csv").run()
    assert not at.exception, at.exception
    # 12 semanas de invierno, viernes a 0: 8 × 4 × 12.
    assert _delta(next(m for m in at.metric if m.proto.label != "Total")) == 384
    at.date_input(key="fecha_inicio").set_value(date(2026, 4, 6)).run()
    assert not at.exception, at.exception
    # El mismo horizonte en verano recupera el viernes a 4: 12 × 4 visitas.
    assert _delta(next(m for m in at.metric if m.proto.label != "Total")) == 432

    contenido = (
        "comercial,codigo,nombre_comercial,localidad,ruta,tipo,observaciones,visitable\n"
        "EJEMPLO Norte,COD-EJEMPLO-PB,EJEMPLO Cercano,EJEMPLOVILLE,RUTA-EJEMPLO,PB',DATOS FICTICIOS,True\n"
    ).encode("utf-8")
    at.file_uploader[0].upload("maestro_ejemplo.csv", contenido, "text/csv").run()
    assert not at.exception, at.exception
    editor = at.data_editor(key="editor_clientes").value
    assert int(editor.loc[0, "visitas_recomendadas"]) == 3

    at.selectbox(key="redondeo_sel").set_value("Al más cercano").run()
    assert not at.exception, at.exception
    editor = at.data_editor(key="editor_clientes").value
    assert int(editor.loc[0, "visitas_recomendadas"]) == 2
    assert editor.loc[0, "nombre_comercial"] == "EJEMPLO Cercano"

    at.slider(key="max_visitas").set_value(10).run()
    assert not at.exception, at.exception
    periodos = at.data_editor(key="editor_periodos").value
    assert int(periodos.loc[periodos["nombre"] == "Invierno", "visitas"].iloc[0]) == 0
    assert int(periodos.loc[periodos["nombre"] == "Verano", "visitas"].iloc[0]) == 5


def test_smoke_propuestas_con_aceptar_y_descartar(monkeypatch):
    monkeypatch.setenv("PLANIFICADOR_CSV", str(EJEMPLO))
    at = _app(EJEMPLO)
    assert not at.exception, at.exception
    # Horizonte corto y máximo bajo para que el ejemplo que subimos no quepa.
    at.slider(key="horizonte").set_value(4).run()
    at.slider(key="max_visitas").set_value(4).run()
    assert not at.exception, at.exception
    periodos = at.data_editor(key="editor_periodos").value
    assert int(periodos.loc[periodos["nombre"] == "Invierno", "visitas"].iloc[0]) == 0
    assert int(periodos.loc[periodos["nombre"] == "Verano", "visitas"].iloc[0]) == 2

    filas = ["comercial,codigo,nombre_comercial,localidad,ruta,tipo,observaciones,visitable,visitas_manual"]
    for i in range(8):
        filas.append(
            f"EJEMPLO Norte,COD-EJEMPLO-N{i:02d},EJEMPLO Norte {i:02d},EJEMPLOVILLE,RUTA-EJEMPLO,C,DATOS FICTICIOS,True,10"
        )
    filas.append(
        "EJEMPLO Sur,COD-EJEMPLO-S00,EJEMPLO Sur 00,EJEMPLOVILLE,RUTA-EJEMPLO,A,DATOS FICTICIOS,True,1"
    )
    contenido = ("\n".join(filas) + "\n").encode("utf-8")
    at.file_uploader[0].upload("maestro_ejemplo.csv", contenido, "text/csv").run()
    assert not at.exception, at.exception

    norte = next(m for m in at.metric if m.proto.label == "EJEMPLO Norte")
    assert "por encima" in norte.value
    assert norte.proto.color == 0  # rojo
    assert _delta(norte) < 0
    claves = [boton.key for boton in at.button]
    assert "aceptar-reducir-ejemplo-norte-origen" in claves
    assert "descartar-reducir-ejemplo-norte-origen" in claves
    assert "aceptar-mover-ejemplo-norte-ejemplo-sur" in claves

    manuales = list(at.session_state["clientes"]["visitas_manual"])
    at.button(key="descartar-reducir-ejemplo-norte-origen").click().run()
    assert not at.exception, at.exception
    assert list(at.session_state["clientes"]["visitas_manual"]) == manuales
    assert "aceptar-reducir-ejemplo-norte-origen" not in [boton.key for boton in at.button]

    at.button(key="aceptar-mover-ejemplo-norte-ejemplo-sur").click().run()
    assert not at.exception, at.exception
    maestro = at.session_state["clientes"]
    movidos = int((maestro["comercial"] == "EJEMPLO Sur").sum()) - 1
    assert movidos >= 1
    assert any("Propuesta aceptada" in elemento.value for elemento in at.success)
    norte_despues = next(m for m in at.metric if m.proto.label == "EJEMPLO Norte")
    assert _delta(norte_despues) > _delta(norte)
    # La descarga del maestro incluye el comercial nuevo: sigue en la tabla de la sesión.
    assert "EJEMPLO Sur" in set(at.data_editor(key="editor_clientes").value["comercial"])
