# Plan del hito 0.9 — Cierre de la Fase 0: trazabilidad de ensayos (revisión 2)

**Estado:** propuesta pendiente de aprobación del titular (2026-12-02). No se escribe código hasta que se apruebe.

**Origen:** la auditoría de la Fase 0 (`docs/calidad/2026-12-02_auditoria.md`). La condición de la puerta "todo ensayo en MLflow y contado para el Deflated Sharpe" no se cumplía. Este hito la hace cumplible. Incluye además los demás pendientes de la auditoría que la Fase 1 necesita.

## 1. Registro obligatorio de cada ensayo

**Problema:** hoy `run_backtest` no registra nada. Registra quien lo llama, si se acuerda. Así es como quedaron sin registrar las reconciliaciones de los hitos 0.6 y 0.7.

**Propuesta:**
- **`run_backtest` exige un argumento `tracker`, sin valor por defecto.** Quien lo llama tiene que elegir de forma explícita:
  - `MlflowTracker(uri, familia)`: registra el ensayo.
  - `SinRegistro(motivo)`: solo para tests y depuración. Escribe un aviso.
- **Test de la CI que impide el atajo:** busca `SinRegistro` en `src/` y falla si aparece fuera de los tests.
- **Qué se registra en cada ensayo:**
  - configuración completa;
  - estrategia;
  - familia;
  - `git_sha`, `git_dirty` y hash del diff;
  - instantánea de datos (`as_of`);
  - métricas;
  - avisos;
  - **la serie de rentabilidades diarias** (Parquet), que el Deflated Sharpe y la PBO necesitan para calcularse.
- **Árbol sucio:** si el código tiene cambios sin commitear, el ensayo se marca `borrador`.
  - Un borrador **no puede ser el resultado oficial ni el elegido**.
  - **Sí cuenta en el contador de intentos.** Si no contara, se podría probar con el código sin commitear, mirar los resultados, quedarse con lo mejor y commitear solo eso. Los intentos descartados desaparecerían del contador: justo el sesgo que se quiere evitar.
  - Corrige la revisión 1, que decía que los borradores no contaban.
- **Si MLflow no está disponible,** el motor falla. No ejecuta sin registrar.
- **Unidad de ensayo:** una configuración de estrategia que se evalúa para elegirla, no cada llamada al motor.
  - Las variantes de sensibilidad de una misma configuración (costes ×2, con o sin IRPF) se registran como runs hijos y no suman intentos.
  - En el simulador de la Fase 1, un ensayo es una candidata de la rejilla, no cada trayectoria simulada.
- **El simulador de la Fase 1** usará el mismo `tracker`.

## 2. Familias y contador de intentos

- **Familia:** el conjunto de ensayos que responden a la misma pregunta. Por ejemplo:
  - `fase0_referencia`;
  - `fase1_asignacion_moderado`.

  El nombre se fija en el preregistro de cada hito.
- **Familias preregistradas:** se declaran en `config/familias.yaml`, que se commitea antes del primer ensayo de cada hito.
  - Un ensayo con una familia que no esté en el fichero se rechaza.
  - Así se evita repartir los intentos en familias pequeñas para que el contador parezca bajo.
  - Las ejecuciones que comprueban el motor (reconciliaciones) van a una familia `validacion_motor`, que no se usa para elegir estrategias.
- **Contador:** número de configuraciones distintas ensayadas en la familia, borradores incluidos. Nunca se escribe a mano.
  - **Registro aparte en PostgreSQL, que solo admite altas** (sin permisos de UPDATE ni DELETE). MLflow guarda los runs en SQLite y desde su interfaz se pueden borrar: un borrado bajaría el contador sin que nadie se enterase.
  - El contador se lee de ese registro. Un test comprueba que coincide con MLflow, contando también los runs borrados.
- **Número efectivo de intentos:** los ensayos de una rejilla están muy correlacionados. Dos mezclas que se diferencian en 5 pp son casi la misma estrategia. Contarlos como independientes haría el Deflated Sharpe demasiado severo y rechazaría cualquier cosa.
  - Además del número bruto, se calcula el número efectivo agrupando los ensayos por la correlación de sus rentabilidades, como proponen López de Prado y Lewis (2019).
  - Se publican los dos y se decide con el efectivo. El bruto queda como cota prudente.
- **Ensayos anteriores:**
  - **0.8:** los 116 runs pasan a la familia `fase0_referencia`, con el desglose de configuraciones distintas, repeticiones y variantes. Ninguna estrategia de esa familia se eligió, así que su Deflated Sharpe solo sirve para comprobar que la cadena funciona.
  - **0.6 y 0.7:** los runs originales no se pueden recuperar. Se declara en el informe. Sí se **vuelven a ejecutar ahora** las reconciliaciones (casos a mano y vectorbt con datos reales) con el código actual, en la familia `validacion_motor`. Es barato y deja registro de que el motor de hoy pasa.

## 3. Deflated Sharpe

Bailey y López de Prado (2014).

**Qué es:** la probabilidad de que el Sharpe real supere el Sharpe máximo que se esperaría solo por azar tras N intentos.

**Datos que usa:**
- el número de intentos de la familia;
- la varianza de los Sharpe de esos intentos;
- la asimetría y la curtosis de la estrategia elegida;
- la longitud de la serie.

**Tests:**
1. **Ejemplo numérico del artículo,** si se puede contrastar con la fuente original.
2. **Monte Carlo:**
   - Se generan N estrategias sin ventaja real y se toma la mejor.
   - El Deflated Sharpe debe dar falsos positivos (> 0,95) en como mucho el 5 % de las repeticiones.
   - El Sharpe sin deflactar, en cambio, debe dar muchos más falsos positivos.
3. **Propiedades:**
   - Con N = 1 coincide con el Sharpe probabilístico.
   - Decrece al aumentar N.
   - Las colas gruesas lo bajan.

**Para qué sirve y para qué no:**
- El Deflated Sharpe y la PBO son las puertas de las **señales** (Fase 2 en adelante).
- En la Fase 1, la asignación se elige por restricciones de caída y comparación con alternativas simples (plan de la Fase 1, §2.3 y §3), no por el Sharpe.
- Allí se publican como información, pero no deciden.

## 4. PBO (probabilidad de sobreajuste en la selección)

**Método:** CSCV (Bailey, Borwein, López de Prado y Zhu, 2017).
1. Se parte en 16 bloques la matriz de rentabilidades de todos los ensayos de una familia.
2. Para cada una de las 12.870 combinaciones de 8 bloques, se elige el mejor ensayo dentro de muestra.
3. Se mira en qué posición queda fuera de muestra.

**Tests:**
- Con N estrategias aleatorias, la PBO sale en torno a 0,5.
- Con una estrategia claramente superior, sale cerca de 0.
- Con un solo ensayo, la PBO no está definida: abstención.
- **Requisito:** la PBO necesita rentabilidades históricas de todos los ensayos, alineadas en las mismas fechas. Con trayectorias simuladas no se puede calcular. En la Fase 1 se calcula sobre el backtest histórico mensual de cada candidata de la rejilla.

## 5. Naturaleza en la ingesta

**Problema:** AQR TSMOM (un backtest de investigación) y las curvas EA_ALL, EA_AAA y DE_BUND_ZERO (ajustes Svensson) figuran en la base como `hecho`.

**Propuesta:**
- Los adaptadores las marcan como `estimacion`.
- Al recargarlas se escriben **versiones nuevas** (sin UPDATE) con `known_at` igual al momento de la recarga. La historia conserva que antes figuraban como `hecho`.
- **La recarga sale de los ficheros raw ya guardados** (`replay_dataset`), sin volver a llamar a las APIs.
- **Matiz:** las curvas son una estadística oficial calculada con un modelo. Se marcan como `estimacion` porque su valor sale de un ajuste y no de un precio negociado; el documento de fuentes lo explica.
- **Hay que cambiar el cargador:** hoy solo detecta cambios en los valores, no en la naturaleza (`ingest/load.py`). Pasará a tratar un cambio de naturaleza como una corrección, con su test.
- **Hay que reconstruir los contenedores de Dagster.**

## 6. Costes en la historia larga

**Problema:** hoy la historia larga se publica sin costes de negociación.

**Propuesta:**
- Coste proporcional a la rotación, que ya se calcula bien.
- Supuesto fijo y declarado, sin ajustarlo a resultados:
  - 10 pb por unidad negociada en renta variable y en bonos;
  - 20 pb en oro.
- El TER ya está incluido en el lastre del empalme.
- El informe publica las cifras brutas y las netas.

## 7. Impacto de mercado

**Problema:** el plan de la Fase 0 decía "modelado", pero no existe.

**Propuesta:** modelarlo con la ley de la raíz cuadrada, que es la forma estándar.
- **Fórmula:** impacto = Y · σ_diaria · √(importe / negociado diario).
  - Y = 1, supuesto fijo y declarado.
  - σ y negociado salen de los estimadores que ya existen, que solo miran sesiones anteriores.
- **A tu tamaño:** con 250 € frente a millones negociados al día, sale prácticamente cero. Sirve para que la documentación sea verdad y para la Fase 6 (acciones poco líquidas).
- **Casos límite:**
  - **Sin negociado conocido** (volumen 0 o sin historia): no se divide por cero ni se inventa. Se aplica el tramo de spread más caro y se avisa.
  - **σ de un ETF que negocia pocos días** (precios sin actualizar) sale baja. Se acota con un mínimo declarado.
- **Tests:**
  - Sin negociado: aviso y tramo más caro.
  - Una orden de importe cero tiene impacto cero.
  - El impacto crece con el importe.
  - Sin lookahead (ya lo cubren los tests de los estimadores).

## 7b. Lo que no cambia este hito

Los costes de la historia larga (§6) usan las tarifas de hoy. Entre 1972 y 2000, negociar costaba bastante más (comisiones fijas, spreads más anchos). Es deliberado: la historia larga sirve para estimar el riesgo del inversor de hoy, no para reconstruir lo que pagaba un inversor de entonces. Queda declarado.

## 8. Verificación y cierre

1. Suite completa con integración, ruff y mypy, como en la CI.
2. Regenerar el informe 0.8 con el `tracker`. Las cifras de la validación no deberían cambiar, salvo las de la historia larga neta de costes. El informe dará el Deflated Sharpe de la familia `fase0_referencia` como prueba de que la cadena funciona; no sirve para elegir nada.
3. Actualizar el registro de la auditoría y la tabla de la puerta de la Fase 0.
4. Te presento la revisión de la puerta para que cierres la Fase 0. Solo después empieza la Fase 1, con su plan aprobado.

**Fuera de este hito** (pendientes para la Fase 6 y de datos, ya listados en la auditoría):
- splits incoherentes;
- cambios de ticker;
- lápidas en la carga;
- recargas completas de FRED, Eurostat e INE;
- deslistados españoles que faltan.

## Qué cambió y por qué (frente a la revisión 1)

| Revisión 1 | Revisión 2 | Motivo |
|---|---|---|
| Los borradores no contaban | Cuentan en el contador; solo no pueden ser el resultado oficial | Era una puerta trasera: probar sin commitear y registrar solo lo que salía bien |
| Contador leído de MLflow | Registro aparte en PostgreSQL, solo con altas, comprobado contra MLflow | En la interfaz de MLflow se pueden borrar runs y el contador bajaría |
| Familias libres | Preregistradas en `config/familias.yaml` | Repartir los intentos en familias pequeñas haría parecer que se probó poco |
| Cada run es un intento | Un intento es una configuración; las variantes no suman | Mezclar sensibilidades y repeticiones con estrategias distintas falsea el cálculo |
| Número bruto de intentos | Bruto y efectivo (agrupando por correlación) | Una rejilla de mezclas parecidas haría el Deflated Sharpe demasiado severo |
| Deflated Sharpe y PBO como si decidieran la Fase 1 | Deciden las señales; en la Fase 1 informan | La asignación se elige por caídas y comparación con mezclas simples |
| No se decía qué datos usa la PBO | Backtests históricos alineados | Con trayectorias simuladas la PBO no se puede calcular |
| Reconciliaciones 0.6/0.7 perdidas | Se vuelven a ejecutar ahora con registro | Barato; deja constancia de que el motor actual pasa |
| Impacto sin casos límite | Sin volumen: tramo más caro y aviso; σ con mínimo | Evita dividir por cero o un impacto falso de cero |
| Recarga de naturaleza sin método | Desde los ficheros raw guardados, sin llamar a las APIs | Más rápido y reproducible |

## Ejecución (2026-12-02)

Implementado en los commits abad83e y siguientes. Desviaciones respecto al plan, todas antes de ver resultados:

1. **312 runs del 0.8, no 116.** El informe se regeneró varias veces durante la auditoría y cada ejecución deja 28 runs. Se volcaron todos (`inversion.validation.backfill`). Son 4 configuraciones; el resto son variantes y repeticiones. Los 144 runs sin etiqueta `git_dirty` (anteriores a la auditoría) cuentan como borradores, porque su `git_sha` no garantiza el código ejecutado.
2. **Reclasificación sin `replay_dataset`.** La recarga desde raw fechaba la reclasificación con la fecha de descarga de cada fichero: el sistema habría "sabido" en el pasado algo que se decidió hoy. Además, `apply_history_mode` habría quitado la marca `pit_aproximado` del histórico en las versiones nuevas. Se escribió `reclassify_naturaleza`: lee la última versión de cada dato y escribe una versión nueva con la naturaleza cambiada y `known_at` = hoy. Copia el resto de campos tal cual, sin UPDATE y sin llamar a las APIs. Es idempotente, con test de integración.
3. **`log_to_mlflow` eliminado.** Permitía escribir en MLflow sin pasar por el registro de ensayos.
4. **Deflated Sharpe de `fase0_referencia`** sobre la historia larga mensual neta de costes, en exceso de liquidez. Es la única serie común y larga de las cuatro estrategias. La PBO también se calcula con ella.

Resultados: todas las cifras de la validación del motor siguen iguales. Deflated Sharpe 1,000 con N bruto 4 y N efectivo 2. PBO 0,43: la cadena funciona, y además indica que elegir entre las cuatro por su historia sería casi azar (nota en el informe 0.8, §5).

