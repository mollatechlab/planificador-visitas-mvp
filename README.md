# Planificador de Visitas - MVP

Demo Streamlit para armar el plan de visitas comerciales a partir de la segmentación actual / potencial.

## Despliegue rápido en Streamlit Community Cloud

1. Ve a [share.streamlit.io](https://share.streamlit.io)
2. Conecta tu cuenta de GitHub
3. Selecciona este repositorio (`planificador-visitas-mvp`)
4. Main file: `app.py`
5. Deploy

Obtendrás una URL pública tipo `https://tuusuario-planificador-visitas-mvp.streamlit.app` que puedes enlazar desde mollatechlab.com.

Al volver a desplegar (un push a `main`), Community Cloud sustituye los ficheros pero el proceso de Python que ya servía la app sigue en marcha. Los módulos locales (`planificador`, `interfaz` y cualquier otro `.py` del proyecto) se quedan en `sys.modules` con el código anterior. `app.py` sí se ejecuta otra vez, desde el fichero nuevo, y `from interfaz import (...)` pide nombres que esa copia vieja no tiene. Ese es el `ImportError` de después de los PR #4 y #5. **Reboot app** lo corregía porque arranca un proceso limpio, que lee los ficheros ya actualizados.

`app.py` lo evita antes de importar esos módulos. Cuando carga uno, guarda una huella: fecha de modificación y tamaño del `.py`, más el SHA-256 del contenido. En cada ejecución del script compara esa huella con el disco:

- Si la fecha y el tamaño coinciden, no lee el fichero ni recarga. Cada vez que la pantalla se vuelve a ejecutar sigue con el módulo ya importado: no pierde rendimiento y no invalida `st.cache`.
- Si la fecha o el tamaño cambian y el SHA-256 es el mismo, solo actualiza la huella.
- Si no hay huella (el proceso todavía lleva los módulos de antes de este control) o el contenido cambió, recarga con `importlib.reload`. El orden es el de las dependencias: primero `planificador`, después `interfaz`, y luego quien dependa de ellos. Si cambia `planificador`, `interfaz` se recarga también, para volver a enlazar lo que importa de él.

No hace falta pulsar **Reboot app** por este `ImportError`. La comprobación no interviene en la contraseña de acceso.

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
5. **Visitas recomendadas** se recalcula con la matriz, el horizonte y la fecha de inicio, y no se edita. **Turno** (solo lectura) aparece cuando la frecuencia es mayor que el horizonte: `Este` entra en este plan y `Siguiente` queda para el siguiente, con 0 visitas recomendadas. **Visitas manual** sustituye esa cifra, también en ese caso; vacío la deja, y `0` significa que ese cliente no quiere visitas.
6. El maestro editado se descarga en CSV y en Excel para volver a subirlo más adelante.

En la barra lateral:

- Comercial: `Todos` o uno concreto. El plan y la tabla visible se limitan a esa selección; el resto del maestro se conserva. Si cambias el comercial después de generar, el plan anterior se oculta y hay que pulsar de nuevo **Generar Plan de Visitas**.
- Estrategia: `Crecer (por defecto)` o `Defender clientes A`.
- Matriz orientativa editable (`actual × potencial`, en semanas).
- Horizonte, máximo de visitas por día, agrupar por ruta, fecha de inicio (dd/mm/aaaa) y días laborables.
- Redondeo de las visitas recomendadas: `Hacia arriba` (el cálculo de siempre y el valor por defecto) o `Al más cercano`.
- Viernes por temporada, en una tabla editable: nombre, inicio y fin (día/mes, se repiten cada año) y visitas del viernes. Por defecto, invierno (1/10–31/3) va a 0 y verano (1/4–30/9) a la mitad del máximo, hacia abajo.

Al generar el plan se llama al motor en modo matriz, con la matriz editada, la estrategia, el redondeo elegido, el viernes de cada fecha según la temporada y las visitas manuales. Cada comercial tiene su propia agenda.

## Agenda combinada y selector de comercial

Con `Todos`, la agenda junta las visitas de cada comercial y lleva la columna `Comercial` (también en el listado del día y en la hoja Agenda del Excel). El cupo sigue siendo por comercial: un mismo día puede sumar más visitas en la tabla combinada, pero cada comercial no pasa de su máximo. El texto bajo el mapa, si hay más de un comercial, desglosa el día, por ejemplo `16 visitas (EJEMPLO Norte 8, EJEMPLO Sur 8)`. **Promedio visitas/día** se calcula por comercial; con varios, la métrica se etiqueta **Promedio visitas/día por comercial** y no divide el total combinado entre los días.

Si, después de generar, cambias el desplegable de comercial, el plan generado se oculta y aparece: «Has cambiado de comercial. Pulsa «🚀 Generar Plan de Visitas» para generar el plan de nuevo.» El comercial con el que se generó queda guardado en la sesión y se compara con el selector.

Entre dos visitas consecutivas del mismo cliente hay al menos su frecuencia en semanas, contada en días naturales (frecuencia × 7). Es una regla dura: si una visita no cabe con esa separación, no se programa. Se prefieren menos visitas a menos separación. Las visitas de cada cliente se reparten por el horizonte: la visita `i` de `n` apunta a una fecha objetivo separada horizonte/visitas, sin bajar nunca de la frecuencia. Siguen valiendo un cliente como máximo una vez al día, la prioridad, el cupo diario, el viernes por temporada, el turno cuando la frecuencia supera el horizonte y las visitas editadas a mano.

Por comercial y día caben como mucho dos rutas numeradas (`3` o `RUTA 3`), y si hay dos tienen que ser vecinas (2 y 3). Una ruta vacía o no numerada no cuenta. Cada visita mira primero una ventana de media frecuencia (en días, mínimo 3) alrededor de su fecha objetivo. Si ahí no hay un día con ruta compatible, busca en el resto del horizonte a partir de la visita anterior más la separación. El motivo `ruta` solo aparece si no queda ningún día factible con ruta compatible.

Si quedan visitas sin programar, un aviso indica el total y una tabla por cliente muestra visitas objetivo, programadas, no programadas y el motivo: `separación mínima`, `sin huecos` o `ruta`. Esas visitas también salen en «Qué falta» del cuadre, porque el objetivo no se ha cubierto. El panel de cuadre en vivo no cambia: sigue midiendo huecos frente a visitas a realizar, antes de generar la agenda.

El bloque **Cuadre por comercial** resume, por comercial y en total, clientes y visitas objetivo frente a lo planificado, si cuadra (`Sí` / `No`), los huecos, el saldo, el porcentaje de carga y el estado (`Tiempo ocioso`, `Ajustado` o `Sobreesfuerzo`). Si alguien no cuadra, una tabla indica qué falta: comercial, cliente, actual, potencial y las visitas objetivo, planificadas y faltantes. Un cliente con turno `Siguiente` no es objetivo: no cuenta en la demanda ni sale en qué falta.

La agenda, en pantalla y en Excel, muestra `Fecha` como dd/mm/aaaa, `Día` en español (lunes…domingo), `Comercial`, `Frecuencia (sem.)` y `Semanas desde la anterior` (vacía en la primera visita del cliente en el plan). El orden y el filtro del mapa usan la fecha real, no el texto. El selector del mapa enseña, por ejemplo, `28/12/2026 (lunes)`, y el texto bajo el mapa usa el mismo formato. Los nombres de día no dependen del locale del servidor.

Se mantienen la agenda, el mapa del día (no falla si falta la ruta, y localiza la localidad aunque lleve tildes) y la descarga del plan en Excel, con las hojas `Agenda`, `Cuadre`, `Faltantes` y `No programadas`. La hoja Agenda no incluye `_id_interno`.

## Panel de cuadre

Encima de generar el plan hay un saldo en vivo por comercial. Es huecos del horizonte menos visitas a realizar: positivo son huecos libres, negativo son visitas por encima del cupo. El cero queda ajustado. Cada comercial se ve como una métrica; el delta es ese saldo y sale en rojo cuando hay sobrecarga. Debajo va la misma cifra en tabla, con el total. Cambia al tocar un parámetro, la matriz, el redondeo, las temporadas del viernes o la tabla de clientes, sin esperar a generar la agenda. Mira el maestro entero, aunque el desplegable de comercial enseñe solo uno.

Si alguien queda por encima del cupo o con huecos libres, el panel ofrece propuestas. No se aplican solas: cada una enseña los clientes afectados y los botones Aceptar y Descartar.

- **Quitar 1 visita.** En el comercial sobrecargado, se baja una visita a los de menor prioridad según la estrategia activa (en crecer, el grupo de potencial C va el último; un CA' no se toca antes que un CC'). A igual prioridad se toca antes a quien el plan colocaría más tarde. Como mucho una visita por cliente y propuesta, y nunca por debajo de 1. El 0 solo lo pone quien lo escriba a mano. Se hace escribiendo `visitas_manual`, así que entra en la descarga del maestro. Si no hay bastantes clientes con 2 o más visitas, la propuesta quita las que puede y se puede volver a aceptar.
- **Mover clientes.** Se pasan clientes enteros a otro comercial que tenga huecos libres, los menos posibles, empezando por los de menor prioridad. Si empatan, se prefieren los de una ruta que el destino ya tenga. Solo se ofrece si un único destino puede absorber todas las visitas movidas. No se salta un cliente de menor prioridad para llevarse otro que quepa mejor: si el primero no cabe, ese destino no recibe la propuesta.
- **Añadir visitas.** En el comercial con huecos libres, se sube una visita por pasada a los clientes de mayor prioridad según la misma estrategia, y se da otra vuelta hasta llenar los huecos o hasta que ningún cliente quepa más. El tope de cada cliente es el máximo de visitas que caben en el horizonte con la separación mínima de su frecuencia, en los días con cupo. No entran los no visitables, los de dato incompleto ni quien tiene un 0 escrito a mano. Quien está a 0 por el turno «Siguiente» sí puede recibir visita. Se escribe `visitas_manual`, igual que al quitar.

Al aceptar, el maestro de la sesión queda modificado y el saldo de arriba pasa a ser el resultante. Descartar solo oculta esa propuesta.

## Datos

Incluye `clientes_limpios.csv` con clientes de Carolina y Santos ya limpiados. Ese fichero no se modifica desde la aplicación: los cambios viven en la sesión y se recuperan descargando el maestro.

## Identificador de cliente

El plan no usa la columna `codigo` como clave interna. Si viene vacía, varios clientes acababan compartiendo el mismo id (`nan`) y la regla de «un cliente por día» solo dejaba entrar a uno de ellos; un código repetido entre clientes distintos tenía el mismo efecto. Ahora cada fila tiene un id interno estable (`cli:` + índice en la tabla cargada). El código comercial se sigue mostrando en la agenda cuando existe.

## Segmentación actual y potencial

El motor (`planificador.py`) separa dos ejes:

- **actual**: `A`, `B` o `C` si ya es cliente; `P` si todavía no lo es.
- **potencial**: `A`, `B` o `C`, el tipo de cliente al que podría llegar. Vacío si falta por estimar.

Si la tabla ya trae `actual` y `potencial`, se normalizan (mayúsculas, sin espacios ni comillas). Si no, se reconstruyen desde `tipo` y, cuando existen, desde `tipo_prima` y `tipo_cliente`. `CA'` es actual C y potencial A; `AC'` es al revés. Se aceptan `'`, `´`, `’`, espacios y minúsculas. `A`, `B` o `C` sin prima se leen con potencial igual al actual. `P` sin prima queda con potencial vacío y como dato incompleto: no se inventa.

La matriz orientativa `(actual, potencial) → semanas` se puede sustituir desde la pantalla o por parámetro. Por defecto, `CC'` y `BC'` van cada 14 semanas, y `PC'` y `AC'` cada 16. El resto de parejas no cambia (`CA'` 2, `PA'` y `BA'` 3, `AA'` y `CB'` 4, `PB'` 5, `BB'` y `AB'` 6). La prioridad por defecto es `crecer` (captar y hacer crecer antes que defender). `defender_a` adelanta a los `AA'`.

`visitas_recomendadas`, con el redondeo `Hacia arriba`, es el redondeo hacia arriba de horizonte / frecuencia cuando la frecuencia cabe en el horizonte. `Al más cercano` usa el entero más próximo: el ,5 sube (1,5 → 2), no el redondeo del banco. Si el cliente entra en este plan, no baja de 1 aunque el cociente sea menor que 0,5. Quien queda en el turno `Siguiente` sigue en 0. Con los valores por defecto el resultado es el de siempre. Si `visitas_manual` o `visitas_objetivo` trae un número ≥ 0 (el 0 incluido), esa cifra sustituye a la recomendada.

## Reparto por turnos

Si la frecuencia es mayor que el horizonte (por ejemplo `AC'` a 16 semanas en un plan de 12), el cliente no entra en todos los planes. Solo entra cuando le toca turno. Si entra, la recomendación sigue siendo el redondeo hacia arriba (con esa frecuencia, 1 visita). Si no entra, recomienda 0, la columna Turno dice `Siguiente` y no cuenta como demanda ni como faltante en el cuadre. Una cifra manual sigue mandando, también el 0.

El turno es determinista: la misma tabla y la misma fecha de inicio dan el mismo resultado. Cada cliente tiene una fase fija en su ciclo de frecuencia semanas, sacada de un SHA-256 del código (si no hay código, del nombre; si tampoco, del índice de la fila). No se usa `hash()` de Python, porque cambia entre procesos. Entra en el plan si la distancia desde la semana de la fecha de inicio hasta esa fase, módulo la frecuencia, es menor que el horizonte. La semana es de calendario, de lunes a domingo, numerada desde el lunes 3 de enero de 2000. Así, la proporción de clientes que entra se acerca a horizonte/frecuencia (12/16 es un 75 %).

Un plan que empieza exactamente un horizonte de semanas más tarde avanza esa ventana. Con frecuencia 16 y horizonte 12, quien queda fuera ahora entra en el siguiente. Con una frecuencia mayor que dos horizontes, parte de ese resto espera un plan más: si no, se visitaría más a menudo de lo que marca la frecuencia.

El modo legado (`freq_map` por `A`/`B`/`C`/`P`, la llamada antigua) no usa este reparto y mantiene el redondeo hacia arriba, incluido el mínimo de una visita. La pantalla trabaja siempre en modo matriz.

Los viernes dependen de la temporada, y la temporada se repite cada año. Por defecto el invierno (1 de octubre a 31 de marzo, cruza el cambio de año) no tiene visitas el viernes, y el verano (1 de abril a 30 de septiembre) usa la mitad del máximo, redondeando hacia abajo (8 → 4, 7 → 3). Con un plan de 12 semanas que empieza el 19 de diciembre de 2026 todo el horizonte es invierno, así que el cupo de cada comercial es 8 × 4 × 12 = 384, no 432. La tabla de la barra deja cambiar fechas, cupo, y añadir o quitar periodos. El verano sigue a la mitad cuando cambia el máximo, mientras no se haya escrito otro número; el invierno se queda en 0 por el mismo motivo. Un número escrito a mano se conserva y se recorta a 0..máximo. Un viernes que no cae en ningún periodo usa la mitad del máximo. Si dos periodos se pisan, se avisa y cuenta el de más arriba. Una fecha que no es un día/mes válido deja ese periodo fuera. Sin periodos, el motor mantiene el viernes a la mitad: es la llamada antigua.

## Separación y visitas no programadas

La frecuencia de la matriz (o del mapa legado A/B/C/P) es el mínimo entre visitas del mismo cliente. Con frecuencia 2, dos visitas no pueden quedar a menos de 14 días naturales. Un cliente no sale dos veces el mismo día. Si el horizonte, el cupo o esa separación no dejan hueco, la visita queda fuera y se informa.

La misma dureza vale para las rutas del día: como mucho dos números, y solo si son vecinos. Si ni en la ventana ni en el resto del horizonte queda un día con ruta compatible, el motivo es `ruta`. Si el bloqueo es el cupo o la separación, el motivo sigue siendo `sin huecos` o `separación mínima`.

`generar_plan` sigue devolviendo solo la agenda. `generar_plan_detallado` devuelve también la tabla de no programadas. La pantalla usa esa tabla para el aviso, el listado y la hoja `No programadas` del Excel.

`validar_filas` señala los P sin potencial y los códigos o nombres comerciales duplicados, sin modificar la tabla. `cuadrar_cobertura` resume, por comercial y en total, si el plan cubre el objetivo y cómo queda la carga: tiempo ocioso, ajustado o sobreesfuerzo. Las visitas demandadas son las que hay que hacer de verdad (`visitas_a_realizar`), así que el turno Siguiente y el 0 manual no generan sobreesfuerzo.

## Pruebas

```bash
pip install pytest
pytest
```

`tests/ejemplos/clientes_ejemplo.csv` son datos ficticios (clientes marcados `EJEMPLO`). No son clientes reales. Las pruebas de la interfaz usan solo ese tipo de datos.

`tests/test_comercial_agenda.py` arma dos comerciales ficticios (`EJEMPLO Norte` y `EJEMPLO Sur`) y comprueba la columna `Comercial`, el cupo por comercial y día, los viernes de temporada y que al cambiar el selector el plan se oculta.

`tests/test_recarga_modulos.py` simula un despliegue con el proceso todavía en marcha: mete en `sys.modules` una versión vieja de un módulo local, sin los nombres que importa `app.py`, ejecuta el control y comprueba que esos nombres ya se pueden importar. Si lee un maestro, es el de `EJEMPLO`.
