# Plan del hito 0.9 — Cierre de la Fase 0: trazabilidad de ensayos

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
- **Árbol sucio:** si el código tiene cambios sin commitear, `MlflowTracker` se niega a registrar como ensayo válido. Lo marca `borrador` y no cuenta para la selección. La regla de "commitea antes" pasa así del informe al motor.
- **El simulador de la Fase 1** usará el mismo `tracker`.

## 2. Familias y contador de intentos

- **Familia:** el conjunto de ensayos que responden a la misma pregunta. Por ejemplo:
  - `fase0_referencia`;
  - `fase1_asignacion_moderado`.

  El nombre se fija en el preregistro de cada hito.
- **Contador:** número de ensayos válidos de la familia, sacado de MLflow (`search_runs` por la etiqueta `familia`, excluidos los `borrador`). Nunca se escribe a mano.
- **Ensayos anteriores:**
  - **0.8:** los 116 runs pasan a la familia `fase0_referencia`. Como contienen ejecuciones repetidas por las correcciones, se cuentan todos (es lo conservador).
  - **0.6 y 0.7:** las reconciliaciones no se registraron y no se pueden reconstruir. Se declara en el informe. No eligieron estrategias, así que no inflan ninguna selección.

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

## 4. PBO (probabilidad de sobreajuste en la selección)

**Método:** CSCV (Bailey, Borwein, López de Prado y Zhu, 2017).
1. Se parte en 16 bloques la matriz de rentabilidades de todos los ensayos de una familia.
2. Para cada una de las 12.870 combinaciones de 8 bloques, se elige el mejor ensayo dentro de muestra.
3. Se mira en qué posición queda fuera de muestra.

**Tests:**
- Con N estrategias aleatorias, la PBO sale en torno a 0,5.
- Con una estrategia claramente superior, sale cerca de 0.
- Con un solo ensayo, la PBO no está definida: abstención.

## 5. Naturaleza en la ingesta

**Problema:** AQR TSMOM (un backtest de investigación) y las curvas EA_ALL, EA_AAA y DE_BUND_ZERO (ajustes Svensson) figuran en la base como `hecho`.

**Propuesta:**
- Los adaptadores las marcan como `estimacion`.
- Al recargarlas se escriben **versiones nuevas** (sin UPDATE) con `known_at` igual al momento de la recarga. La historia conserva que antes figuraban como `hecho`.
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
- **Tests:**
  - Una orden de importe cero tiene impacto cero.
  - El impacto crece con el importe.
  - Sin lookahead (ya lo cubren los tests de los estimadores).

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
