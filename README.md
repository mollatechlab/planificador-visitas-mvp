# Planificador de Visitas - MVP

Demo Streamlit para automatizar el plan de visitas comerciales basado en segmentación A/B/C/P.

## Despliegue rápido en Streamlit Community Cloud

1. Ve a [share.streamlit.io](https://share.streamlit.io)
2. Conecta tu cuenta de GitHub
3. Selecciona este repositorio (`planificador-visitas-mvp`)
4. Main file: `app.py`
5. Deploy

Obtendrás una URL pública tipo `https://tuusuario-planificador-visitas-mvp.streamlit.app` que puedes enlazar desde mollatechlab.com.

## Ejecución local

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Datos

Incluye `clientes_limpios.csv` con clientes de Carolina y Santos ya limpiados.

## Identificador de cliente

El plan no usa la columna `codigo` como clave interna. Si viene vacía, varios clientes acababan compartiendo el mismo id (`nan`) y la regla de «un cliente por día» solo dejaba entrar a uno de ellos; un código repetido entre clientes distintos tenía el mismo efecto. Ahora cada fila tiene un id interno estable (`cli:` + índice en la tabla cargada). El código comercial se sigue mostrando en la agenda cuando existe. Frecuencias, prioridades y el resto de reglas no cambian.

## Pruebas

```bash
pip install pytest
pytest
```

`tests/ejemplos/clientes_ejemplo.csv` son datos ficticios (clientes marcados `EJEMPLO`). No son clientes reales.
