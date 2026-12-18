"""El control de app.py recarga módulos locales viejos. Solo datos EJEMPLO."""

import ast
import hashlib
import importlib
import os
import sys
import types
from pathlib import Path

import pandas as pd
import pytest

import interfaz as interfaz_real
import planificador as planificador_real

RAIZ = Path(__file__).resolve().parents[1]
APP = RAIZ / "app.py"
EJEMPLO = RAIZ / "tests" / "ejemplos" / "clientes_ejemplo.csv"
MAESTRO_REAL = RAIZ / "clientes_limpios.csv"


def _guardia():
    fuente = APP.read_text(encoding="utf-8")
    inicio = fuente.index("# --- Recarga de módulos locales ---")
    fin = fuente.index("# --- Fin recarga de módulos locales ---")
    espacio = {
        "__file__": str(APP),
        "ast": ast,
        "hashlib": hashlib,
        "importlib": importlib,
        "sys": sys,
        "types": types,
        "Path": Path,
    }
    exec(compile(fuente[inicio:fin], str(APP), "exec"), espacio)
    return espacio


def _importar(modulo, nombre):
    exec(f"from {modulo} import {nombre}", {})


def _nombres_importados_por_app():
    arbol = ast.parse(APP.read_text(encoding="utf-8"))
    salida = {}
    for nodo in arbol.body:
        if isinstance(nodo, ast.ImportFrom) and nodo.module in {"interfaz", "planificador"}:
            salida.setdefault(nodo.module, []).extend(alias.name for alias in nodo.names)
    return salida


def _instalar_viejo(nombre, ruta, atributo, huella=None):
    """Mete en sys.modules un módulo vacío cuyo fichero en disco es el nuevo."""
    spec = importlib.util.spec_from_file_location(nombre, ruta)
    modulo = importlib.util.module_from_spec(spec)
    exec("VERSION_ANTERIOR = True\n", modulo.__dict__)
    if huella is not None:
        setattr(modulo, atributo, huella)
    sys.modules[nombre] = modulo
    return modulo


@pytest.fixture
def guardia_y_modulos():
    espacio = _guardia()
    atributo = espacio["_ATRIBUTO_HUELLA"]
    nombres = ("planificador", "interfaz")
    guardados = {}
    for nombre in nombres:
        modulo = sys.modules.get(nombre)
        huella = getattr(modulo, atributo, None) if modulo is not None else None
        guardados[nombre] = (modulo, huella)
    try:
        yield espacio
    finally:
        for nombre, (modulo, huella) in guardados.items():
            if modulo is None:
                sys.modules.pop(nombre, None)
                continue
            sys.modules[nombre] = modulo
            if huella is None:
                if hasattr(modulo, atributo):
                    delattr(modulo, atributo)
            else:
                setattr(modulo, atributo, huella)


def test_la_guarda_va_antes_de_importar_y_la_contrasena_queda_despues():
    texto = APP.read_text(encoding="utf-8")
    llamada = "_ya_importados = set(sys.modules)\nrecargar_modulos_locales_obsoletos()\n"
    # El comentario del mecanismo también menciona el import; la sentencia va aparte.
    sentencia = "\nfrom interfaz import ("
    assert texto.index(llamada) < texto.index(sentencia)
    assert texto.index("from planificador import TURNO_SIGUIENTE") < texto.index(
        "marcar_modulos_recien_importados(_ya_importados)"
    )
    assert texto.index("marcar_modulos_recien_importados(_ya_importados)") < texto.index(
        "# --- Password protection ---"
    )


def test_una_version_vieja_en_memoria_se_recarga_y_los_nombres_nuevos_se_importan(
    guardia_y_modulos, monkeypatch
):
    espacio = guardia_y_modulos
    atributo = espacio["_ATRIBUTO_HUELLA"]
    rutas = {
        "planificador": Path(planificador_real.__file__).resolve(),
        "interfaz": Path(interfaz_real.__file__).resolve(),
    }
    for nombre, ruta in rutas.items():
        _instalar_viejo(nombre, ruta, atributo)

    nombres = _nombres_importados_por_app()
    assert "leer_tabla" in nombres["interfaz"]
    assert "TURNO_SIGUIENTE" in nombres["planificador"]
    for modulo, lista in nombres.items():
        for nombre in lista:
            with pytest.raises(ImportError):
                _importar(modulo, nombre)

    orden = []
    real = importlib.reload

    def _reload(modulo):
        orden.append(modulo.__name__)
        return real(modulo)

    monkeypatch.setattr(importlib, "reload", _reload)
    monkeypatch.setenv("PLANIFICADOR_CSV", str(EJEMPLO))
    mtime_real = MAESTRO_REAL.stat().st_mtime_ns

    recargados = espacio["recargar_modulos_locales_obsoletos"]()

    assert recargados == ["planificador", "interfaz"]
    assert orden == ["planificador", "interfaz"]
    for modulo, lista in nombres.items():
        for nombre in lista:
            _importar(modulo, nombre)

    abiertos = []
    original = open

    def vigilado(archivo, *args, **kwargs):
        abiertos.append(os.fspath(archivo))
        return original(archivo, *args, **kwargs)

    monkeypatch.setattr("builtins.open", vigilado)
    tabla = sys.modules["interfaz"].leer_tabla(EJEMPLO)
    esperado = pd.read_csv(EJEMPLO)
    assert list(tabla["nombre_comercial"]) == list(esperado["nombre_comercial"])
    assert tabla["nombre_comercial"].astype(str).str.contains("EJEMPLO").all()
    assert MAESTRO_REAL.stat().st_mtime_ns == mtime_real
    assert all("clientes_limpios.csv" not in ruta for ruta in abiertos)


def test_no_recarga_si_fecha_y_tamano_coinciden(guardia_y_modulos, monkeypatch):
    espacio = guardia_y_modulos
    atributo = espacio["_ATRIBUTO_HUELLA"]
    for _nombre, ruta in espacio["_modulos_locales_cargados"]():
        datos = ruta.stat()
        setattr(
            sys.modules[_nombre],
            atributo,
            (datos.st_mtime_ns, datos.st_size, "huella-distinta"),
        )

    lecturas = []
    original = Path.read_bytes

    def vigilada(self, *args, **kwargs):
        lecturas.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_bytes", vigilada)
    recargas = []
    real = importlib.reload

    def _reload(modulo):
        recargas.append(modulo.__name__)
        return real(modulo)

    monkeypatch.setattr(importlib, "reload", _reload)
    assert espacio["recargar_modulos_locales_obsoletos"]() == []
    assert recargas == []
    assert lecturas == []


def test_mismo_contenido_con_otra_fecha_no_recarga(guardia_y_modulos, monkeypatch):
    espacio = guardia_y_modulos
    atributo = espacio["_ATRIBUTO_HUELLA"]
    for nombre, ruta in espacio["_modulos_locales_cargados"]():
        espacio["_anotar_huella"](sys.modules[nombre], ruta)
    huella = getattr(sys.modules["interfaz"], atributo)
    setattr(sys.modules["interfaz"], atributo, (0, 0, huella[2]))

    recargas = []
    real = importlib.reload

    def _reload(modulo):
        recargas.append(modulo.__name__)
        return real(modulo)

    monkeypatch.setattr(importlib, "reload", _reload)
    assert espacio["recargar_modulos_locales_obsoletos"]() == []
    assert recargas == []
    anotada = getattr(sys.modules["interfaz"], atributo)
    assert anotada[0] == Path(interfaz_real.__file__).stat().st_mtime_ns
    assert anotada[2] == huella[2]


def test_recarga_dependientes_y_otro_modulo_local_en_orden(tmp_path, monkeypatch):
    nucleo = tmp_path / "nucleo.py"
    pantalla = tmp_path / "pantalla.py"
    extra = tmp_path / "extra_local.py"
    nucleo.write_text('NUEVO_NUCLEO = "nuevo"\n', encoding="utf-8")
    pantalla.write_text(
        "from nucleo import NUEVO_NUCLEO\nNUEVO_PANTALLA = NUEVO_NUCLEO\n",
        encoding="utf-8",
    )
    extra.write_text(
        "import pantalla\nNUEVO_EXTRA = pantalla.NUEVO_PANTALLA\n",
        encoding="utf-8",
    )

    espacio = _guardia()
    espacio["_raiz_app"] = lambda: tmp_path.resolve()
    atributo = espacio["_ATRIBUTO_HUELLA"]
    # importlib.reload vuelve a localizar el módulo en sys.path.
    sys.path.insert(0, str(tmp_path))

    def instalar(nombre, ruta, huella=None):
        return _instalar_viejo(nombre, ruta, atributo, huella)

    try:
        instalar("nucleo", nucleo, (0, 0, "f" * 64))
        instalar("pantalla", pantalla, espacio["_huella_completa"](pantalla.resolve()))
        instalar("extra_local", extra, espacio["_huella_completa"](extra.resolve()))
        with pytest.raises(ImportError):
            _importar("nucleo", "NUEVO_NUCLEO")

        orden = []
        real = importlib.reload

        def _reload(modulo):
            orden.append(modulo.__name__)
            return real(modulo)

        monkeypatch.setattr(importlib, "reload", _reload)
        recargados = espacio["recargar_modulos_locales_obsoletos"]()
        assert recargados == ["nucleo", "pantalla", "extra_local"]
        assert orden == recargados
        _importar("nucleo", "NUEVO_NUCLEO")
        _importar("pantalla", "NUEVO_PANTALLA")
        _importar("extra_local", "NUEVO_EXTRA")
        assert sys.modules["pantalla"].NUEVO_PANTALLA == "nuevo"
        assert sys.modules["extra_local"].NUEVO_EXTRA == "nuevo"
    finally:
        for nombre in ("nucleo", "pantalla", "extra_local"):
            sys.modules.pop(nombre, None)
        sys.path[:] = [entrada for entrada in sys.path if entrada != str(tmp_path)]
        importlib.invalidate_caches()


def test_el_orden_prefiere_planificador_antes_que_interfaz():
    espacio = _guardia()
    orden = espacio["_orden_de_dependencias"](
        {"interfaz": set(), "aaa": set(), "planificador": set()}
    )
    assert orden == ["planificador", "interfaz", "aaa"]


def test_un_import_limpio_anota_la_huella_y_el_siguiente_rerun_no_recarga(tmp_path, monkeypatch):
    ruta = tmp_path / "suelto.py"
    ruta.write_text('MARCA = "nueva"\n', encoding="utf-8")
    espacio = _guardia()
    espacio["_raiz_app"] = lambda: tmp_path.resolve()
    sys.modules.pop("suelto", None)
    try:
        assert espacio["recargar_modulos_locales_obsoletos"]() == []
        spec = importlib.util.spec_from_file_location("suelto", ruta)
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        sys.modules["suelto"] = modulo
        ya = set(sys.modules) - {"suelto"}
        espacio["marcar_modulos_recien_importados"](ya)
        assert getattr(modulo, espacio["_ATRIBUTO_HUELLA"]) == espacio["_huella_completa"](
            ruta.resolve()
        )

        recargas = []

        def _reload(mod):
            recargas.append(mod.__name__)
            raise AssertionError(mod.__name__)

        monkeypatch.setattr(importlib, "reload", _reload)
        assert espacio["recargar_modulos_locales_obsoletos"]() == []
        assert recargas == []
        _importar("suelto", "MARCA")
    finally:
        sys.modules.pop("suelto", None)
