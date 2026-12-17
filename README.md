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

El plan no usa la columna `codigo` como clave interna. Si viene vacía, varios clientes acababan compartiendo el mismo id (`nan`) y la regla de «un cliente por día» solo dejaba entrar a uno de ellos; un código repetido entre clientes distintos tenía el mismo efecto. Ahora cada fila tiene un id interno estable (`cli:` + índice en la tabla cargada). El código comercial se sigue mostrando en la agenda cuando existe.

## Segmentación actual y potencial

El motor (`planificador.py`) separa dos ejes:

- **actual**: `A`, `B` o `C` si ya es cliente; `P` si todavía no lo es.
- **potencial**: `A`, `B` o `C`, el tipo de cliente al que podría llegar. Vacío si falta por estimar.

Si la tabla ya trae `actual` y `potencial`, se normalizan (mayúsculas, sin espacios ni comillas). Si no, se reconstruyen desde `tipo` y, cuando existen, desde `tipo_prima` y `tipo_cliente`. `CA'` es actual C y potencial A; `AC'` es al revés. Se aceptan `'`, `´`, `’`, espacios y minúsculas. `A`, `B` o `C` sin prima se leen con potencial igual al actual. `P` sin prima queda con potencial vacío y como dato incompleto: no se inventa.

La matriz orientativa `(actual, potencial) → semanas` se puede sustituir. La prioridad por defecto es `crecer` (captar y hacer crecer antes que defender). `defender_a` adelanta a los `AA'`. También se puede pasar un mapa propio por pareja.

`visitas_recomendadas` es el redondeo hacia arriba de horizonte / frecuencia. Si `visitas_manual` o `visitas_objetivo` trae un número ≥ 0 (el 0 incluido), esa cifra sustituye a la recomendada.

Los viernes el cupo del día es la mitad del máximo, redondeando hacia abajo (8 → 4, 7 → 3).

`validar_filas` señala los P sin potencial y los códigos o nombres comerciales duplicados, sin modificar la tabla. `cuadrar_cobertura` resume, por comercial y en total, si el plan cubre el objetivo y cómo queda la carga: tiempo ocioso, ajustado o sobreesfuerzo.

`app.py` sigue llamando a `generar_plan` con el mapa de frecuencias A/B/C/P. Esa llamada se mantiene y un P simple sigue entrando en la agenda con esa frecuencia. El viernes a mitad de cupo sí se aplica, porque el reparto es el mismo. La pantalla que edita actual, potencial y visitas irá en un cambio posterior.

## Pruebas

```bash
pip install pytest
pytest
```

`tests/ejemplos/clientes_ejemplo.csv` son datos ficticios (clientes marcados `EJEMPLO`). No son clientes reales.
