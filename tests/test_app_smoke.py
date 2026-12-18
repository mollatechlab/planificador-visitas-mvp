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
    assert "Viernes: 4 visitas/día" in textos
    assert "siguiente plan" in textos.casefold()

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
