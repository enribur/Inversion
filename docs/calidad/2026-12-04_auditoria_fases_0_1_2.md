# Auditoría de las Fases 0, 1 y 2 — 2026-12-04

Cuatro revisiones independientes en solo lectura, sin acceso a mis conclusiones: datos y Fase 0; motor y simulador; registro, preregistros y puertas; código de operación de la Fase 2. Cada hallazgo marcado «verificado» lo he comprobado yo después en el código o en git. Los demás se publican como plausibles.

## Veredicto

- **Lo que está bien construido:**
  - el esquema point-in-time (bitemporal, sin UPDATE, lectores con `known_at`);
  - costes y fiscalidad;
  - la ejecución en la sesión siguiente;
  - la coherencia entre motor y simulador: prueba diferencial con 20.000 estados aleatorios, idénticos;
  - los secretos y los datos con licencia fuera de git;
  - todos los preregistros están en git antes de su ejecución que cuenta.
- **La Fase 2 no puede cerrarse todavía.** El circuito de envío tiene tres fallos críticos que, operando con un bróker real, enviarían órdenes tarde, con un plazo vencido o duplicadas. Los tests no los veían porque el gemelo usa un mercado con barras futuras y un bróker simulado que rechaza referencias repetidas.
- **Método:** varias reglas de CLAUDE.md se han cumplido solo en parte, y hay que decirlo sin suavizar:
  - pruebas cortas sin registrar que influyeron en decisiones;
  - criterios cambiados después de ver resultados (declarados);
  - una puerta de la Fase 1 cerrada redefiniendo condiciones (aceptado por el titular);
  - Deflated Sharpe calculado sin el registro acumulado.

## 1. Críticos (bloquean el cierre de la Fase 2)

| # | Hallazgo | Dónde | Estado |
|---|---|---|---|
| C1 | El calendario sale de los días que ya tienen precio. En producción, por la mañana no hay barra de hoy: el plan no se envía en su sesión y, al día siguiente, sale con `good_till` ya vencido. Los rechazos acaban congelando la cuenta y la ejecución pasa a T+2, sin fidelidad con el motor. | `runtime/submit.py:186-193, 222-223`; `backtest/market.py:77` | verificado |
| C2 | `submit_plan` no hace commit de cada estado. Si el bróker falla a mitad del lote, se deshace el registro de lo ya enviado y el reintento lo reenvía. IBKR no exige que `orderRef` sea único: compra doble. | `runtime/submit.py:287-296` | verificado |
| C3 | Un `BrokerDown` al enviar queda como «no_enviada» y se reenvía sin consultar al bróker; un timeout tras aceptar la orden la duplica. `broker.find` también puede lanzar sin captura (I5). | `runtime/submit.py:248-250, 292-293` | verificado |

## 2. Importantes

**Operación (Fase 2):**
- **I1. El verificador aprueba compras que dejan la liquidez por debajo del 5 %.** Solo la comprueba cuando se vende liquidez, y el motor usa `liquidez_minima_efectivo: 0`. Choca con «liquidez mínima siempre».
- **I2. Las compras cuentan con el producto de ventas que aún no se han ejecutado.** Si la venta limitada no se ejecuta y la compra sí, hay descubierto, el libro no puede apuntarlo y la cuenta se congela.
- **I3. El hombre muerto usa una hora sintética (23:00 del día).** Daría alerta cada lunes y tras cada festivo, y no mide si el proceso está vivo.
- **I4. Contrato implícito entre la `ref` de la ejecución y la `order_ref`.** Las ejecuciones parciales no caben en él.

**Política validada:**
- **El oro se vende en cuanto pasa del 15 % exacto (su objetivo es también su máximo).** Así lo hacen el motor y el simulador, pero `risk_limits.yaml` permite el máximo + la banda. Genera ventas pequeñas casi cada mes: en 10 años, unos 34-70 € más de costes y 26-190 € más de IRPF según el tamaño. Es el comportamiento validado en el 1.4: cambiarlo exige preregistro y medida.

**Datos:**
- Las tablas S de la puerta y del gemelo recortan por `valid_from`, no por `known_at` (revisiones de French, `quality_issue` sin `known_at`).
- El dividendo del IBEX antes de 2011 (4,3 %) es la media real de 2011-2026: lookahead declarado.
- Los huecos de España se rellenan con la renta variable global (`inputs.py:62`): datos inventados, contados pero usados.
- Las referencias RiskParity y Trend usan cierres sin ajustar por splits.
- Un símbolo reutilizado por otro valor mezcla historias; una deslistada que comparte símbolo se pierde.
- Una corrección del proveedor que cambia la fecha de un dividendo o split no anula el registro anterior: posible doble cobro.
- La decisión del motor valora la cartera con la última versión del `Market`, no con la vista PIT (fuga pequeña, solo si hay revisiones de precio).

**Método y registro:**
- **Pruebas cortas sin registrar que influyeron en decisiones:** 1.5b v2, el motor del 1.6, el suelo de la Fase 2; además, diagnósticos en rejilla (`diag_floor`, `diag_minS`) antes de la regla v4. Contradice «cada experimento se registra y cuenta».
- **El Deflated Sharpe usa N = columnas de la ejecución.** No hay recuento acumulado entre familias, aunque las elecciones fueron secuenciales (perfil → mezcla → operativa → regla v3 → v4).
- **La marca «borrador» solo mira `src` y `config`.** No mira `scripts/`, donde viven las reglas de adopción.
- **Repetir la puerta no suma ensayos:** `count_trials` deduplica por configuración. El pipeline del gemelo no se registra.
- **Criterios cambiados tras ver resultados**, todos declarados:
  - la regla de reserva del 1.3;
  - el umbral del 0,53 %, rehecho tras ver el 5,06 %, y que después decide seis hitos;
  - la v4 del 1.5b y la ampliación de los límites de emergencia;
  - la medida «B» de la puerta de la Fase 2, decidida tras ver la segunda ejecución, que convierte en aprobado el fallo del arranque 2015-10.
- **La Fase 1 se cerró sin superar su puerta tal como la define `diseno.md` §12.** No supera a las alternativas; la mitad B falla; el escenario sintético da −27 % frente a −25 %; el DSR de 0,949 con el N bruto pasa con el N efectivo, decidido después de ver la cifra; el PBO de 0,28 se sustituyó por un proxy. Declarado y aceptado por el titular.
- **Un solo periodo histórico.** El umbral del 0,53 % sale de 75 ventanas muy solapadas (≈1,6 independientes). La regla nunca actúa en 2010-2026, así que el coste frente al benchmark (0 %) no informa.
- **La regla que corre usa tablas S mensuales con historia creciente; la validada usó la tabla fija.** Riesgo acotado: S solo puede subir.
- **La puerta de la Fase 2 no comprueba el peso real por debajo de 6.667 €.** Son unos 26 meses de cada ventana de 120: justo el régimen en el que empezará el titular.
- **`sistema_fase1.yaml` cambió dos veces en la Fase 2 sin subir de versión.**

## 3. Menores

- Fase 0 cerrada con condiciones declaradas sin cumplir: MLflow desde el primer día, CI, composición histórica de índices.
- Sin composición histórica de índices ni deslistadas fuera de Madrid y de los ETF. Los ETF del sistema se eligieron sabiendo cuáles sobrevivieron. Bloquea la selección de acciones.
- Arrastres de datos sin tope de antigüedad (FX, €STR, `cash_rate`, que devuelve 0 si no hay dato, inflación). ITF a 0 sin aviso si falta la lista de la AEAT de un año. Comisión escalonada sin el máximo de 29 €.
- Dividendos imputados en la fecha ex en lugar de la de pago.
- Divisiones entre `1 − tope` sin comprobación.
- Tests de España y máximos del simulador comparados con una fórmula, no con `make_orders`; no hay test diferencial entre motor y simulador.
- Verificador: se fía de la bandera de emergencia que le pasa quien llama; supone ETF si falta `kinds`; acepta `config_dir` del payload.
- Precio límite sin tabla de ticks. Zona horaria en el hombre muerto. Congelaciones solapadas que se levantan juntas. Posición sin precio valorada a 0 en `_daily_loss`.
- Variables sin test directo de no-lookahead: `daily_sources`, `build_shapes`, `load_history`, `index_returns`, `usd_per_eur`, `eur_cash_monthly`, `cash_return`, `risk.data`, `Market.daily_vol`, `K.data_anomalies`. Solo 3 variables pasan por el registro `@feature`.
- Ritmo: tres fases en tres días. La aprobación de la v4 del 1.5b llegó 8 minutos después de la crítica.

## 4. Estado y plan

**Arreglado en la Fase 2 (con tests):**
- C1-C3 e I5: calendario de las bolsas, commit por cambio de estado, consulta al bróker antes de reenviar.
- I1-I3: liquidez mínima en el verificador, las compras esperan a las ventas que las pagan, hombre muerto por
  sesiones y con hora real.
- Verificador: tipo de instrumento obligatorio y configuración fija.
- Prueba diferencial motor ↔ simulador como test permanente (sin costes: pendiente declarado).
- Política: España dentro de la RV (2.7), compras hasta el máximo (2.7b), venta por límite con banda (2.7c), todas
  preregistradas, medidas y con coste ≈ 0. Ejecución: subasta de cierre con límite (2.7d).
- `sistema_fase1.yaml` pasa a la versión 2.
- Revisión del 2026-12-04: columna del mes en PostgreSQL (crítico), plan extra solo al caducar, sin reenviar
  órdenes ejecutadas.

**Puerta de la Fase 2 (cinco ejecuciones, todas publicadas en `docs/calidad/`):** 22 → 2 → 1 → 3 → 2 violaciones del
peso real. En la quinta, las dos son de la política validada, no de la ejecución: el oro se mueve por encima de
máximo + banda entre dos revisiones mensuales, y con ≈ 8.000 € un déficit de 25 € no llega a la orden mínima.
Exceso máximo 0,6 pp, en 2 de 7.223 comprobaciones. Decide el titular (regla de parada del 2.7d).

**Hito 2.5 sin cuenta:** adaptador de IBKR, importación de ejecuciones con la referencia de la orden (cierra I4),
script de comprobación de solo lectura y guía. Pendiente de la cuenta: Flex, importación diaria y la semana de
pruebas.

**Propuesta para lo de método y datos (decide el titular; nada cambia la política validada):**

| Hallazgo | Propuesta | Cuándo |
|---|---|---|
| Pruebas cortas sin registrar | Registrar también las `--smoke` en MLflow con etiqueta `smoke`, y que cuenten en el recuento de ensayos | Fase 3, antes de cualquier experimento nuevo |
| DSR sin recuento acumulado | Un registro único de ensayos por pregunta de investigación (no por familia); el DSR usa el N acumulado. Recalcular el de la Fase 1 y publicarlo, pase o no | Fase 3 |
| Marca «borrador» sin `scripts/` | Incluir `scripts/` y `migrations/` en la comprobación de árbol limpio | **Hecho** (2026-12-04) |
| Tablas S por `valid_from` | Recortar por `known_at`; test de no-lookahead | Fase 3 |
| Dividendo del IBEX antes de 2011 | Rehacer con la rentabilidad por dividendo publicada de cada año, o declarar un rango de sensibilidad | Fase 3 |
| Huecos de España rellenados | Marcar la serie como estimada y medir la sensibilidad sin el relleno | Fase 3 |
| Splits en las referencias | Usar precios ajustados en RiskParity y Trend | Fase 3 |
| Reutilización de símbolos y correcciones del proveedor | Clave por identificador estable (ISIN + fechas); una corrección anula el registro anterior | Antes de la Fase 6 (acciones) |
| Valoración del motor no PIT | Valorar con la vista `known_at` | Fase 3 |
| ITF a 0 sin aviso | Abstenerse si falta la lista de un año para una acción española | **Hecho** (2026-12-04; el sistema actual no tiene ISIN español) |
| Arranque por debajo de 6.667 € sin comprobar | Comprobación propia del arranque: el reparto converge al objetivo en N meses (preregistrar N) | Fase 3 |
| Un solo periodo histórico | Publicar en cada informe que la puerta es de fidelidad y seguridad, no de rentabilidad; la prueba de rentabilidad real es la Fase 4 (paper ≥ 6 meses) | Siempre |
| Iteraciones de la política sobre los mismos datos | Las correcciones son de ajuste a los límites del titular, con coste ≈ 0; queda congelada la política tras la quinta ejecución (regla de parada del 2.7d) | Hecho |
