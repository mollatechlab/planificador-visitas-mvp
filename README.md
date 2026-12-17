# Planificador de Visitas - MVP

Demo Streamlit para armar el plan de visitas comerciales a partir de la segmentación actual / potencial.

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

## Uso de la pantalla

1. Al abrir, si existe `clientes_limpios.csv` se carga solo. El cargador de ficheros sigue siempre visible: se puede subir un CSV o un Excel (`.csv`, `.xlsx`, `.xls`) y ese fichero sustituye la tabla de la sesión.
2. Al leer cualquier fichero, el maestro se desdobla en `actual` y `potencial`. La tabla queda editable: se pueden crear filas, cambiar cualquier campo y borrarlas.
3. En la segmentación se editan dos columnas:
   - **Actual**: `A`, `B`, `C` o `P`.
   - **Potencial**: vacío, `A`, `B` o `C`.
   El código combinado (por ejemplo `CA'`) se muestra en solo lectura. La ayuda de cada columna es la de `AYUDA_COLUMNAS`.
4. Cada fila enseña los avisos de validación (código duplicado, nombre comercial duplicado y `P` sin potencial) para corregirlos en el sitio.
5. **Visitas recomendadas** se recalcula con la matriz y el horizonte y no se edita. **Visitas manual** sustituye esa cifra; vacío la deja, y `0` significa que ese cliente no quiere visitas.
6. El maestro editado se descarga en CSV y en Excel para volver a subirlo más adelante.

En la barra lateral:

- Comercial: `Todos` o uno concreto. El plan y la tabla visible se limitan a esa selección; el resto del maestro se conserva.
- Estrategia: `Crecer (por defecto)` o `Defender clientes A`.
- Matriz orientativa editable (`actual × potencial`, en semanas).
- Horizonte, máximo de visitas por día (el texto indica el cupo del viernes, la mitad redondeando hacia abajo: con 8, `Viernes: 4 visitas/día`), agrupar por ruta, fecha de inicio y días laborables.

Al generar el plan se llama al motor en modo matriz, con la matriz editada, la estrategia, el cupo reducido del viernes y las visitas manuales. Cada comercial tiene su propia agenda.

El bloque **Cuadre por comercial** resume, por comercial y en total, clientes y visitas objetivo frente a lo planificado, si cuadra (`Sí` / `No`), los huecos, el saldo, el porcentaje de carga y el estado (`Tiempo ocioso`, `Ajustado` o `Sobreesfuerzo`). Si alguien no cuadra, una tabla indica qué falta: comercial, cliente, actual, potencial y las visitas objetivo, planificadas y faltantes.

Se mantienen la agenda, el mapa del día (no falla si falta la ruta, y localiza la localidad aunque lleve tildes) y la descarga del plan en Excel, con las hojas `Agenda`, `Cuadre` y `Faltantes`.

## Datos

Incluye `clientes_limpios.csv` con clientes de Carolina y Santos ya limpiados. Ese fichero no se modifica desde la aplicación: los cambios viven en la sesión y se recuperan descargando el maestro.

## Identificador de cliente

El plan no usa la columna `codigo` como clave interna. Si viene vacía, varios clientes acababan compartiendo el mismo id (`nan`) y la regla de «un cliente por día» solo dejaba entrar a uno de ellos; un código repetido entre clientes distintos tenía el mismo efecto. Ahora cada fila tiene un id interno estable (`cli:` + índice en la tabla cargada). El código comercial se sigue mostrando en la agenda cuando existe.

## Segmentación actual y potencial

El motor (`planificador.py`) separa dos ejes:

- **actual**: `A`, `B` o `C` si ya es cliente; `P` si todavía no lo es.
- **potencial**: `A`, `B` o `C`, el tipo de cliente al que podría llegar. Vacío si falta por estimar.

Si la tabla ya trae `actual` y `potencial`, se normalizan (mayúsculas, sin espacios ni comillas). Si no, se reconstruyen desde `tipo` y, cuando existen, desde `tipo_prima` y `tipo_cliente`. `CA'` es actual C y potencial A; `AC'` es al revés. Se aceptan `'`, `´`, `’`, espacios y minúsculas. `A`, `B` o `C` sin prima se leen con potencial igual al actual. `P` sin prima queda con potencial vacío y como dato incompleto: no se inventa.

La matriz orientativa `(actual, potencial) → semanas` se puede sustituir desde la pantalla o por parámetro. La prioridad por defecto es `crecer` (captar y hacer crecer antes que defender). `defender_a` adelanta a los `AA'`.

`visitas_recomendadas` es el redondeo hacia arriba de horizonte / frecuencia. Si `visitas_manual` o `visitas_objetivo` trae un número ≥ 0 (el 0 incluido), esa cifra sustituye a la recomendada.

Los viernes el cupo del día es la mitad del máximo, redondeando hacia abajo (8 → 4, 7 → 3).

`validar_filas` señala los P sin potencial y los códigos o nombres comerciales duplicados, sin modificar la tabla. `cuadrar_cobertura` resume, por comercial y en total, si el plan cubre el objetivo y cómo queda la carga: tiempo ocioso, ajustado o sobreesfuerzo.

## Pruebas

```bash
pip install pytest
pytest
```

`tests/ejemplos/clientes_ejemplo.csv` son datos ficticios (clientes marcados `EJEMPLO`). No son clientes reales. Las pruebas de la interfaz usan solo ese tipo de datos.
