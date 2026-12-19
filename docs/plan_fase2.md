# Plan de la Fase 2: riesgo, cartera y ejecución — revisión 1 (APROBADA por el titular el 2026-12-03)

**Fase CERRADA el 2026-12-17 por decisión del titular, con salvedades: ver §6.**

Referencia: `docs/diseno.md` §12 (fila Fase 2), §6.3, §7.5, §9, §15.3-15.6 y §18.4. Entrada: el sistema congelado
de la Fase 1 (`config/sistema_fase1.yaml`) y la puerta cerrada (`docs/calidad/2026-12-03_puerta_fase1.md`).

**Entregables de §12:** Risk Engine con veto y límites exteriores del titular; construcción de cartera y rebalanceo
por bandas; guardarraíles y verificador previo a cada operación (§15.5); conexión con IBKR en paper.

**Puerta de §12:** backtest de la cartera completa que supera §7.5; límites nunca violados; simulacros de kill switch
superados.

**Qué NO es esta fase:**
- No busca rentabilidad nueva, ni elige acciones (eso es la Fase 6).
- No hace dashboard (Fase 3) ni agente.
- No usa dinero real.
- No cambia la mezcla ni la regla. Convierte el sistema congelado en algo que funciona solo, con seguridad y de forma
  verificable.

## 0. Dos problemas que hay que decidir antes de empezar

### 0.1 Tal como está escrita, la puerta no se puede superar por construcción

§7.5 pide, para la estrategia apta para paper trading, «supera al benchmark mezclado tras costes e impuestos»,
además de un DSR > 0,95, una PBO < 0,25 y un alfa factorial con t > 2. El benchmark decidido para la cartera es la
propia mezcla sin la regla. El sistema es esa mezcla más un freno de emergencia que cuesta un 0,08 % de patrimonio
mediano: **en rentabilidad no puede superarla, y tampoco tiene alfa factorial que medir.** Su valor está en el riesgo
de cola, no en la rentabilidad.

Además, esta fase no elige nada nuevo. El DSR y la PBO miden el sobreajuste de una selección, y la de la Fase 1 ya
se midió.

**Propuesta: puerta de la Fase 2 adaptada** (preregistrada en el hito 2.0, antes de ver ningún resultado):
1. **Fidelidad de implementación.** El pipeline completo (Risk Engine, construcción de cartera, órdenes, verificador
   y motor) reproduce el sistema congelado en 2010-2026:
   - TWR anual dentro de ±0,25 pp y caída máxima dentro de ±2 pp del motor de la Fase 1;
   - mismo número de cambios de escalón que en el control del 1.6, con su límite de control del 17 %.
2. **Coste frente al benchmark:**
   - patrimonio neto como mucho un 0,53 % por debajo de la mezcla sin regla (umbral del 1.4);
   - peor caída igual o menor;
   - el coste se mide en el motor y en el simulador.
3. **Límites nunca violados** en el backtest completo ni en los arranques escalonados, con la definición de §0.2.
4. **Simulacros:** cada guardarraíl y cada kill switch de §15.5 actúa en su prueba de inyección de fallos.
5. **DSR y PBO:** solo si la fase introduce una elección nueva, por ejemplo el método de redondeo a acciones enteras
   del hito 2.3. En ese caso, con el N efectivo y el método congelado (decisión del titular).

Es una desviación de §7.5 y se declarará como tal: §7.5 se pensó para estrategias con alfa. Para la Fase 6
(selección de acciones) volverá a regir entera.

### 0.2 El suelo de la renta variable coincide con el objetivo

- **El choque:** el objetivo de renta variable es el 30 % (27 % global + 3 % España) y el límite exterior del titular
  es 30-50 %. La banda de no operación es de 5 pp. En cuanto la bolsa baje un poco, el peso **real** queda por debajo
  del 30 % sin que haya emergencia. Leído sobre el peso real, eso sería una violación del límite en casi cualquier
  mes malo.
- **Tal como se ha simulado:** en las simulaciones de la Fase 1 los límites se aplican a los **objetivos**, y el peso
  real deriva dentro de la banda. Además, el comentario de `risk_limits.yaml` dice «se vigila sobre el peso real».
- **Propuesta:**
  - los límites exteriores se aplican a los **pesos objetivo** (el Risk Engine veta cualquier objetivo fuera de
    banda, salvo en emergencia);
  - el **peso real** tiene que volver dentro de [límite − banda de rebalanceo, límite + banda] en el siguiente
    reequilibrio mensual. Esa es la definición de «límite violado» para la puerta.
- **Alternativa:** subir el objetivo de renta variable para separarlo del suelo. Cambiaría la mezcla y obligaría a
  volver al 1.3. No la recomiendo.
- **Quién decide:** la interpretación de `risk_limits.yaml` la fija el titular. Su comentario se cambiaría con su
  confirmación, igual que `provisional: true`, que hoy sigue en el fichero aunque la Fase 1 ya fijó los valores.

## 1. Hitos

| Hito | Contenido | Termina cuando |
|---|---|---|
| **2.0** | Preregistro de la puerta de la Fase 2 (§0.1) y congelación del método del N efectivo (`overfit.effective_trials` y sus parámetros). Familia `fase2_implementacion` en `config/familias.yaml`. Decisiones del titular de §3 | Preregistro en git antes de cualquier ensayo |
| **2.1** | **Estado de la cartera real:** posiciones, caja y lotes con FIFO, en la base de datos con `valid_from`/`known_at`. IRPF con FIFO y la regla de los dos meses. TWR y caída **medidos sobre la cartera real**, que hasta ahora era una debilidad declarada (la regla medía la caída sobre la cartera de referencia). Aportaciones como flujo externo | Tests a mano: FIFO, dos meses, TWR con aportaciones, no-lookahead |
| **2.2** | **Risk Engine:** lee `risk_limits.yaml` (solo lectura, con huella sha256 registrada en cada decisión) y `sistema_fase1.yaml`. Calcula el escalón de la regla v4 (decisión mensual) y la vigilancia (modelo E y correlación). **Veta** cualquier objetivo fuera de banda, salvo en emergencia, y cualquier cambio mayor de 10 pp por clase y mes. Se abstiene si los datos están desactualizados. Cada decisión queda registrada con su motivo | Tests de cada veto y de la abstención; la decisión con la caída real coincide con la de la referencia cuando no hay deriva |
| **2.3** | **Construcción de cartera y órdenes:** objetivos → órdenes con el umbral de 500 €, aportaciones dirigidas a lo infraponderado, ventas solo por banda, límite o regla, ITF y la regla de los dos meses como coste. **Acciones enteras** (§3, D3): si IBKR no permite fracciones de estos ETFs, redondeo con mínimo error de seguimiento, y se mide su coste frente a la simulación con fracciones | Tests; error de seguimiento con acciones enteras medido en el motor |
| **2.4** | **Guardarraíles (§15.5):** verificador previo a cada operación como **proceso separado**, con código mínimo y su propia lectura de la configuración. Comprueba límites, universo, tamaño máximo, precio frente al último conocido, ITF y liquidez. Si discrepa, la orden no sale. Kill switches con acción definida: pérdida diaria > 4σ, datos desactualizados, reconciliación fallida, tasa de rechazos y hombre muerto. Órdenes limitadas con collar e identificadores idempotentes | Simulacro de inyección de fallos por guardarraíl: precio absurdo, datos corruptos, bróker caído, orden duplicada |
| **2.5** | **IBKR paper:** `ib_async` con IB Gateway, reconexión y reinicio diario. Si no se confirma el 2FA, abstención y nunca un intento de saltárselo. Reconciliación diaria de posiciones, caja y ejecuciones. Credenciales sin permiso de retirada, en el llavero o en `.env` (600); el titular las introduce y Claude no las ve nunca. Límites preventivos de la cuenta en el propio bróker | Una semana de órdenes de prueba en paper reconciliadas al céntimo |
| **2.6** | **Operación diaria:** orquestación con Dagster (ingesta → calidad → Risk Engine → órdenes → verificador → envío → reconciliación). Alertas diarias, inmediatas y mensuales (canal en §3, D4). Heartbeat externo. Copias de seguridad de la base de datos y del raw | Dos semanas de ejecución diaria sin intervención, en paper |
| **2.7** | **Backtest de la puerta y revisión:** el pipeline completo en el motor (2010-2026, 75 arranques escalonados y control de la regla) y en el simulador. Auditorías de registro y preregistros. Revisión independiente del código. Informe de la puerta | Las condiciones de §0.1 |

Orden: 2.0 → 2.1 → 2.2 → 2.3 → 2.4 → 2.7 (backtest), con 2.5-2.6 en paralelo en cuanto exista la cuenta paper.
**El paper trading que cuenta es la Fase 4**: aquí solo se prueba la conexión.

**Pendiente heredado de la Fase 1 (decisión 5):** buscar si existe un UCITS de tendencia invertible con historia
propia. Es investigación de escritorio, no se implementa. Si existe, su evaluación sería un hito propio con
preregistro.

## 2. Riesgos de la fase (crítica)

- **Que la implementación no sea el sistema validado.** Ya pasó una vez: el motor decidía cada día y la regla
  validada decide cada mes. La condición de fidelidad (§0.1-1) y el control del 1.6 existen por eso.
- **Acciones enteras con 500 € por compra.** Un EUNL cuesta unos 100 €, SXRP y XEON más de 100 €. Con importes tan
  pequeños, redondear a acciones enteras puede desviar la mezcla varios puntos. La Fase 1 simuló con fracciones, así
  que si no hay fracciones el sistema real es otro. Se mide en 2.3 antes de seguir.
- **Complejidad frente a capital.** Cada guardarraíl es código que puede fallar. Se prioriza lo mínimo de §15.5 y nada
  más. El verificador es deliberadamente simple y distinto del motor.
- **El Mac como servidor.** Si se apaga, el hombre muerto evita órdenes, pero también las aportaciones. El heartbeat
  externo tiene que avisar.
- **La caída medida sobre la cartera real puede discrepar de la de referencia** (deriva, efectivo pendiente). Si la
  regla decide con la real, hay que comprobar que eso no cambia lo validado. Se compara en 2.2 y, si difiere, se
  declara y se decide.

## 3. Decisiones del titular para empezar

- **D1. Puerta adaptada (§0.1).** Propuesta: aprobarla. Se declara como desviación de §7.5.
- **D2. Límites sobre los objetivos con tolerancia en el peso real (§0.2).** Propuesta: aprobarla. Exige tu
  confirmación para cambiar el comentario de `risk_limits.yaml` y quitar `provisional: true`.
- **D3. Acciones enteras o fraccionarias.** Hay que comprobar en IBKR si estos ETFs admiten fracciones; con acceso a
  la cuenta lo compruebo yo en la API de paper. Propuesta: diseñar para acciones enteras, el caso peor, y usar
  fracciones solo si existen.
- **D4. Canal de alertas:** email o Telegram. Propuesta: email, que no exige crear un bot. Las claves, en `.env`.
- **D5. Cuenta de IBKR.** Para la paper hace falta solicitar una cuenta real. Que yo sepa, IBKR la activa al aprobar
  esa cuenta; hay que confirmar si además exige fondearla. Lo haces tú cuando quieras; hasta entonces avanzo con 2.0-2.4, que no la necesitan.

## 4. Decisiones del titular (2026-12-03)

- **D1:** puerta adaptada (§0.1), declarada como desviación de §7.5.
- **D2:** los límites se aplican a los objetivos, con tolerancia en el peso real.
  - `config/risk_limits.yaml` actualizado con su confirmación: comentario de lectura y `provisional: false`.
  - Los bloques discrecionales siguen provisionales.
- **D3:** se diseña para acciones enteras; fracciones solo si IBKR las permite para estos ETFs.
- **D4:** alertas por email.
- **D5:** el titular abrirá la cuenta de IBKR cuando quiera. Hasta entonces se avanza en 2.0-2.4.

## 5. Avance

- **2.0 (hecho):** `config/preregistro_fase2.yaml`, familia `fase2_implementacion` y método del N efectivo congelado
  por huella (`tests/unit/test_preregistro_fase2.py`).
- **2.1 (hecho):** libro de movimientos `portfolio_event`, solo con altas (migración 0008), y estado a una fecha
  (`portfolio/ledger.py`) con FIFO e IRPF del `TaxBook`. TWR y caída de la cartera real (`portfolio/performance.py`),
  con la misma convención de participaciones que el motor.
- **2.2 (hecho):** `risk/system.py` (sistema congelado y huella de la configuración) y `risk/risk_engine.py`
  (abstención, regla v4 mensual con la caída real y veto).
  - Elige los mismos escalones que `SurvivalWeights` con la misma caída (test).
  - Tiene test de no-lookahead.
  - **Parámetro nuevo** `config/operacion.yaml: datos.antiguedad_maxima_sesiones = 0`: el precio tiene que ser del
    día. Solo puede hacer el sistema más prudente; no es un límite del titular.
  - Caída real frente a la de referencia: medida (abajo). Ya no queda pendiente para el 2.7.
- **Medidas adelantadas (2026-12-03, `docs/calidad/2026-12-03_medidas_fase2.md`, familia `fase2_implementacion`,
  sin selección):**
  - **Acciones enteras frente a fracciones.** Las enteras no empeoran nada que importe:
    - TWR 5,06 % frente a 5,01 % (2010-2026, con 4GLD) y 5,41 % frente a 5,42 % (2020-2026, con 8PSG).
    - Neto: −0,6 % y −1,1 %.
    - Siguen la mezcla igual o mejor: desviación en régimen de 3,5 % frente a 4,2 %, y de 3,4 % frente a 6,0 %.
      **Sin mecanismo demostrado** (errata del 2026-12-03): la explicación «el sobrante de las fracciones queda
      en efectivo» queda retirada, porque el efectivo medio la contradice en 2020-2026 (5,6 % frente a 6,0 %).
      Lo más probable es que dependa del orden de compras en una sola historia. Lo que se sostiene es que las
      enteras no son peores.
    - Caída máxima: entre 0,5 y 0,9 pp más.
    - **Decisión de diseño:** se diseña para acciones enteras, y las fracciones no son un requisito. Lo que sí
      tarda es el arranque: 16-17 meses hasta que la mezcla se desvía ≤ 5 % (con 100 € de inicio y 200-300 €/mes,
      es inevitable). El arranque se publica aparte en el 2.7.
  - **Caída real frente a la de referencia.**
    - Con la regla del sistema (25 %): diferencia media de 0,33 pp y máxima de 2,2 pp, en 193 meses; ningún mes
      exige otro escalón.
    - En el control del 17 %, donde la regla actúa: 7 de 193 meses exigen otro escalón. Es la cartera real la que
      la regla validada medía (simulador del 1.5), así que la Fase 2 la usa.
  - **La regla v4 no cambió de escalón ni una vez en 2010-2026 con el sistema real** (ni en 2020 ni en 2022): 0
    cambios, y 8 en el control del 17 %.
    - Es un seguro para colas que esta historia no contiene, validado en el simulador con bootstrap.
    - Por eso la desviación medida frente al escalón 0 era correcta en este caso. El script ya la mide frente
      al escalón vigente.
    - El informe de la puerta lo dirá así: en esta historia, el sistema es la mezcla fija con un seguro que no
      se disparó.
- **Revisión independiente del 2.1-2.2 (2026-12-03), hallazgos corregidos (migración 0010):**
  1. Un tope mensual del titular más estricto que el salto entre escalones bloqueaba para siempre las reducciones.
     Ahora el tope efectivo es el mínimo de los dos, y un salto que no cabe es una incoherencia: se alerta y la
     regla reduce con el tope del sistema validado.
  2. Una abstención el día 1 se saltaba la regla todo el mes. Ahora la decisión se toma por clave de mes y queda
     pendiente hasta la primera sesión con datos.
  3. El estado solo vivía en memoria: un reinicio volvía al escalón 0. Ahora existe el registro `risk_decision`,
     solo de altas y con una decisión mensual por mes, y `RiskEngine.restore`.
  4. Dos llamadas en el mismo mes avanzaban dos escalones. Ahora la segunda no hace nada.
  5. El libro aceptaba movimientos que lo hacían irreproducible y no había forma de corregirlos. Ahora `append`
     reproduce el libro antes de insertar, y existe el movimiento `anulacion`.
  6. El orden fijo por tipo rompía una compra y una venta del mismo día, y una compra pagada con el dividendo del
     día. Ahora se ordena por `executed_at` (la hora sintética solo cuando falta, con los dividendos antes de las
     compras).
  7. El FIFO dependía del orden de las filas. Ahora se desempata por `ref`.
  8. Una comisión se contaba dos veces. Ahora se rechazan gastos negativos y fechas sin zona horaria, y se aplica el
     límite del convenio a las retenciones extranjeras.
  - Un calendario que no llega al día ahora causa abstención; los calendarios publicados incluyen las sesiones
    futuras.
  - **Pendiente, anotado:**
    - Valoración en festivos de una sola bolsa: quien llama pasa el último cierre con fecha ≤ día, y se hará en el
      2.4.
    - Test de extremo a extremo libro → caída → decisión: en el 2.7.
    - Retiradas e intereses de caja: antes de la Fase 5.
    - Vigilancia (modelo E y correlación): 2.4.
- **2.3 (hecho, 2026-12-03):** `portfolio/orders.py`.
  - **Sin lógica de órdenes nueva:** llama a `make_orders` y `risk_check` del motor con la configuración de
    `simulation.validate.owner_config`, la misma función que usa la validación (`engine_run`, extraída sin cambiar
    su resultado). Lo que cambia es la entrada: la cartera sale del libro de movimientos.
  - **Test de fidelidad** (`tests/unit/test_orders_runtime.py`):
    - el motor corre 24 meses con la regla v4 y una caída fuerte;
    - en cada una de las 24 decisiones mensuales, el runtime reconstruye la cartera desde el libro y propone
      exactamente las mismas órdenes, con la misma caja, patrimonio, reserva de IRPF, precios y ventas forzosas;
    - el periodo tiene 12 compras y 9 meses con venta forzosa;
    - dos mutaciones (sin ventas forzosas, sin reserva de IRPF) hacen fallar el test.
  - **Lo que se añade, sin cambiar órdenes:**
    - coste estimado con la tarifa real (ITF incluido);
    - aviso de pérdidas diferidas por la regla de los dos meses (en ventas y en compras);
    - aviso si el coste estimado no cabe;
    - referencia idempotente por orden, para el 2.4.
  - Solo hay órdenes en la decisión mensual y sin abstención, como en el motor.
  - El error de seguimiento con acciones enteras está medido arriba (medidas adelantadas). Cumple la condición de
    cierre.
  - ~~Observación sobre ventas forzosas de 1-2 títulos~~: retirada. Salió del test sintético con tablas S
    agresivas; con el sistema real, la regla no actuó en 2010-2026.
  - Las aportaciones que lleguen a mitad de mes esperan a la siguiente decisión mensual, como en el motor.
- **Revisión crítica del 2.2-2.3 (2026-12-03), corregida (migración 0011):**
  1. **Una venta forzosa de la regla se perdía** si el plan del día de la decisión no salía (precio que no llega,
     veto, reinicio): solo se calculaba el día del cambio de escalón.
     - Ahora las ventas forzosas son las clases cuyo objetivo está por debajo del último plan con éxito
       (`order_plan`, solo altas, un plan con éxito por mes). Si cada mes hay plan, coincide con el motor.
     - Simulacro: con el fallo antiguo, el gemelo pierde todas las ventas forzosas del periodo; con el arreglo,
       las conserva.
  2. **El plan del mes queda pendiente** hasta que sale: una abstención no deja el mes sin la compra de la
     aportación.
  3. **Reinicio con otra configuración:** si los objetivos guardados son un escalón de la escalera nueva, se
     sigue desde ahí; si no, abstención con alerta hasta la revisión del titular. Nunca se traduce solo.
  4. **Gemelo del runtime** (`runtime/daily.py` y `runtime/twin.py`):
     - el código real (libro → caída real → Risk Engine → plan → ejecución → libro) se reinicia cada día desde
       la base de datos;
     - un bróker simulado ejecuta como el motor;
     - el titular aporta y paga el IRPF;
     - modela distribuciones y splits.
     **Test:** con la regla en reposo hace exactamente las mismas operaciones que el motor validado
     (`tests/unit/test_runtime_twin.py`). **Con datos reales:** `scripts/gemelo_fase2.py` e informe
     `docs/calidad/2026-12-03_gemelo_fase2.md`.
  - **Decisión:** el IRPF se sigue reservando en la cuenta y se modela como pagado desde ella, coherente con la
    validación. En la realidad lo paga el titular desde su banco; con este capital la diferencia es pequeña.
  - **Diferencias conocidas del gemelo:**
    - la distribución tributa con la fecha de cobro, no con la fecha ex (solo importa en el cambio de año);
    - las órdenes pendientes no se ajustan por un split entre la decisión y la ejecución.

### 2.4 rediseñado (2026-12-03, aprobado por el titular)

Con una orden al mes, el riesgo está en el momento de enviarla y en la conexión con el bróker, no en el
intradía.
- **Verificador previo a cada orden:** función pura con su propia lectura de la configuración, ejecutada como
  paso separado antes del envío. Comprueba:
  - universo, lado y títulos enteros;
  - tamaño máximo;
  - precio límite frente al último cierre conocido (collar);
  - peso resultante dentro de los límites;
  - liquidez tras la orden;
  - referencia no enviada antes (idempotencia, con la `order_ref` del plan).
- **Kill switches del preregistro** (`preregistro_fase2.yaml`, sin cambios): se mantienen los 10 simulacros. La
  pérdida diaria > 4σ congela y alerta, como está preregistrado. Es barato y no dispara órdenes, pero con una
  orden al mes su valor es bajo; queda dicho.
- **Conciliación por Flex Web Service de IBKR** (solo lectura, con token, sin Gateway ni 2FA): posiciones, caja y
  ejecuciones contra el libro. **A verificar con la cuenta.**
- **Envío:** API solo el día de la orden mensual. Si la sesión del Gateway no está autenticada, alerta por
  email al titular para que la abra; nunca un intento de saltarse el 2FA. **A verificar:** si IBKR admite
  órdenes a la subasta de cierre (MOC/LOC) en XETRA y en Madrid, que sería lo más fiel al «cierre siguiente»
  del motor; si no, una limitada con collar.

### 2.7 ampliado: escenarios de estrés

La regla no actuó en la historia real, así que el gemelo se ejecuta también con caídas forzadas sobre la cartera
real:
- 2008 trasladada y caída de 2020 al doble, sobre los instrumentos del sistema;
- tablas S de la historia (no las sintéticas).
Se comprueba que la reducción, las ventas forzosas, el tope mensual y la vuelta a subir funcionan de extremo a
extremo, con fallos inyectados (datos atrasados, reinicios). Es información de implementación, no selección:
no cuenta para el Deflated Sharpe.
- **2.4 (hecho, 2026-12-03; migración 0012):**
  - **Verificador** (`guard/verifier.py`):
    - solo biblioteca estándar y yaml, con su propia lectura de la configuración; un test falla si se le añade
      una importación del motor;
    - corre en un proceso aparte (`python -I`) con la foto del BRÓKER, no la del motor;
    - comprueba universo (solo ETF/ETC, así que el ITF no aplica), títulos enteros, collar del 3 %, precio
      anómalo (salto > 20 % frente a la mediana de 5 sesiones), tope por orden (máx(1.500 €, 35 % del
      patrimonio); la mayor orden de 2010-2026 fue de 1.337 €), caja con margen de costes, ninguna orden que
      aleje una clase de su banda (con la tolerancia validada), España, liquidez mínima y discrepancia con lo
      invertido según el motor;
    - un fallo rechaza el lote entero; las órdenes ya enviadas se omiten, y si aún no se han ejecutado cuentan
      para la caja.
  - **Envío** (`runtime/submit.py`), en este orden: congelación, hombre muerto, plan (con reintento hasta 5
    sesiones, la caducidad del motor), conciliación, verificador y envío idempotente (`enviando` antes de llamar
    al bróker; tras un reinicio se pregunta al bróker por la referencia).
  - **Kill switches** (`guard/killswitch.py`) y alertas (tablas `order_submission`, `guard_event` y `alert`, solo
    altas). Solo el titular descongela.
  - **Dos modos de congelación** (desviación declarada en la interpretación de «congelar» del preregistro):
    - **total:** conciliación fallida y tasa de rechazos;
    - **sin riesgo nuevo** (diseno.md §15.5): pérdida diaria > 4σ. Siguen las ventas y las compras de liquidez,
      para que congelar en plena caída no bloquee las reducciones de la regla.
  - **σ ex ante:** la de los pesos de ayer con la covarianza de sus instrumentos. El simulacro destapó que una σ
    histórica de la cartera disparaba en falso durante el arranque.
  - **Simulacros:** `tests/unit/test_drills_fase2.py`, uno por fallo preregistrado (10), con un test que exige
    que estén todos. Verificador: `tests/unit/test_verifier.py`.
  - **Frecuencia con datos reales** (2020-04 → 2026-11, gemelo con guardarraíles, informativo):
    - 0 alertas de datos corruptos;
    - 2 abstenciones por datos;
    - **7 congelaciones por pérdida diaria > 4σ** (una al año): 24-01-2022, 13-06-2022, 15-12-2022,
      02-08-2024, 03 y 04-04-2025, 19-03-2026. Cada una retiene las compras hasta que el titular revise:
      **decidido por el titular: se mantiene como está preregistrada** (opción A, 2026-12-03; ver más abajo en este mismo §5).
  - **Pendiente de la cuenta (2.5):** adaptador de IBKR para el envío y la foto (API) y para la conciliación (Flex),
    con los límites preventivos en el propio bróker y el redondeo del precio límite al tick de cada bolsa. Email
    de las alertas en el 2.6.
- **Revisión crítica del 2.4 (2026-12-03).** Al pasar cada plan real de 2020-2026 por el circuito de envío, el
  verificador **vetaba 7 de 43 planes del sistema validado (16 %)**. Los tests no lo vieron porque probaban
  cada regla con casos inventados, nunca la historia validada. Causas y arreglos:
  - **Caja (3):** el límite de compra (cierre + 1 %) más un margen de costes inventado no cabía con toda la
    caja invertida. Ahora el margen es el coste real (máx(3 €, 0,1 %)) y **cada compra se recorta a los
    títulos que caben al precio límite**, que es como comprueba la caja el bróker. Las ventas cuentan al
    límite.
  - **Banda, liquidez y España en el arranque (3):** con 100 € y compras enteras de 500 € a una sola clase, el
    peso tras la compra sale de banda por construcción. Ahora el verificador mira el peso **antes** de cada
    orden: veta comprar una clase que ya está por encima de su máximo más la tolerancia, vender una que ya
    está por debajo de su mínimo, y vender liquidez por debajo del mínimo.
  - **Festivo local (1):** se exigía el cierre del mismo día a todas las bolsas (XETRA cierra en Pentecostés).
    Ahora vale el último cierre de cada bolsa con hasta 5 días naturales.
  - **Motivo equivocado:** un símbolo fuera del universo se rechazaba por «sin cierre». El universo se
    comprueba ahora primero, y los tests comprueban el motivo de cada rechazo.
  - **Conciliación a la misma hora de corte:** el libro al cierre de la sesión anterior frente al extracto del
    bróker a ese cierre (Flex), no frente a la foto del momento. Antes, cada aportación o cargo llegado entre
    medias habría provocado una congelación total. Nuevo simulacro de la aportación llegada tras el corte.
    **Requisito del 2.5:** importar a diario la actividad de Flex al libro antes de conciliar.
- **Gemelo por el circuito real** (`run_twin(..., via_broker=...)`: guardarraíles, verificador, títulos al
  límite y ejecución solo si el cierre alcanza el límite; orden del día). Con datos reales de 2020-04 a
  2026-11 (informativo):
  - **0 vetos;**
  - 48 órdenes enviadas y 45 ejecutadas, frente a 47 del motor;
  - 2 compras recortadas una acción;
  - 3 compras sin ejecutar porque el cierre subió más de un 1 % (02-06-2023, 04-03-2024 y 03-06-2025); el dinero
    espera al plan siguiente;
  - **patrimonio final 25.151,55 € frente a 25.129,19 € del motor (+0,09 %)**: diferencia despreciable y
    de signo casual;
  - test en la suite: el gemelo sintético por el circuito real nunca se bloquea.
- **Desviación declarada del preregistro** (puerta 2, «límites nunca violados»), decidida antes del backtest
  de la puerta: la tolerancia sobre el peso REAL rige desde que el patrimonio alcanza la compra mínima
  dividida por la tolerancia, 500 € / 0,075 ≈ **6.667 €**. Por debajo, una sola compra mínima mueve el peso
  de una clase más que la tolerancia, y la condición falla por construcción, también en los arranques
  escalonados de 2010-2016 que exige la puerta. Por debajo del umbral, la desviación se publica, pero no
  suspende. Los límites de la DECISIÓN (objetivos del Risk Engine) rigen siempre. Aprobada por el titular
  («Adelante», 2026-12-03).
- **Congelación por pérdida diaria > 4σ:** se mantiene como está preregistrada (opción A, 2026-12-03).
  Coste aceptado: sin revisión del titular en 5 sesiones, se pierde la compra de ese mes.
- **2.7, prueba corta de la puerta (2026-12-03): tres fallos más del 2.4, corregidos antes de la ejecución que
  cuenta.** El arranque de 2010-10 por el circuito real se bloqueaba 534 veces, y en diciembre de 2012 la
  cartera llegó a estar al 81 % en liquidez:
  - **El tope por orden estaba mal calibrado.** Dije que la mayor orden de 2010-2026 fue de 1.337 €, pero solo
    lo medí en 2020-2026. En el arranque de 2010 el sistema validado compra hasta 1.990 € de una vez, más del
    35 % del patrimonio. Vetarlas acumulaba caja, las órdenes siguientes crecían y se vetaban en cadena.
    Arreglo: **el tope en euros se aplica solo a las ventas.** Las compras las limitan la caja y el control de
    pesos, que ahora también mira el peso tras el lote: ninguna venta deja su clase por debajo del mínimo
    menos la tolerancia, y desde ≈ 6.667 € (el mismo umbral declarado para la puerta) ninguna compra la deja
    por encima del máximo más la tolerancia.
  - **Las órdenes no tenían plazo.** Una compra enviada que no llegaba a su límite seguía «pendiente» para
    siempre, con el límite recalculado cada día, y bloqueaba los reintentos por caja. Arreglo: **órdenes GTD**,
    válidas hasta la quinta sesión tras el plan con el límite fijo, como el motor retiene las suyas 5 sesiones.
    El gemelo las intenta cada sesión hasta que caducan. El verificador no vuelve a revisar el límite de una
    orden ya enviada.
  - **Los reintentos reutilizaban el número de acciones de una orden vetada,** calculado con el precio de otro
    día. Ahora solo conservan sus títulos las órdenes que salieron al bróker.
  - Quedan 4 bloqueos en 6 años por huecos de más de 5 días en los cierres de SXRP (2012-2014, datos de
    origen). Se reintentan en la sesión siguiente y se publican.
  - Nuevos tests: tope solo en ventas y control tras el lote (verificador) y órdenes GTD (simulacros).
- **2.7, backtest de la puerta, primera ejecución (2026-12-03; `docs/calidad/2026-12-03_puerta_fase2_ejecucion1.md`,
  registrada):**
  - ✔ fidelidad 2010-2026: rentabilidad +0,11 pp y caída +0,07 pp frente al motor;
  - ✔ control de la regla: diferencia de efectos −0,07 pp en rentabilidad y +0,13 pp en caída;
  - ✔ coste frente al benchmark: 0 % (la regla no actuó con datos reales);
  - ✘ **límites nunca violados: 22 violaciones del peso real en 9 de los 75 arranques.**
  - **Causa:** el sistema validado de la Fase 1 no controlaba en sus compras la banda de España, que está definida
    sobre la renta variable (0-15 %). Con poco patrimonio, una compra entera del ETF del IBEX llevaba a España
    al 23-27 % de la renta variable. El motor también lo hacía: el 26 % en agosto de 2015 en el arranque de
    2013-07. El verificador vetaba esas compras y, como rechaza el lote entero, en 2 arranques la renta
    variable cayó al 22 %.
- **Corrección preregistrada** (`config/preregistro_2_7.yaml`, escrito antes de medir; titular: «Corregir la
  política»):
  - España solo se compra hasta el 15 % de la renta variable; si pasa del 15 % + 7,5 pp, se vende hasta su
    objetivo dentro de la renta variable (10 %);
  - en el motor y en el simulador, sin parámetros nuevos.
  - Los tests destaparon dos fallos de mi primera versión: vendía «hasta su objetivo sobre el patrimonio» (no
    vendía nada si la renta variable global iba baja) y calculaba el espacio con la renta variable de antes de
    las ventas del mismo reequilibrio.
  - **Medida** (`docs/calidad/2026-12-03_espana_fase2.md`, registrada):
    - España máxima dentro de la renta variable desde 6.667 €: del 26,2 % al 18,5 %; arranques por encima del
      22,5 %: de 23 a 0;
    - Δ patrimonio en los 75 arranques: media +0,20 %, p10 −0,33 %, p90 +0,75 % (ruido, no mejora);
    - simulador: −0,06 %; la peor probabilidad de superar el límite no sube.
  - **Adoptada** según la regla preregistrada (coste ≤ 0,53 % en el motor y en el simulador; probabilidad sin
    subir). Activa en `sistema_fase1.yaml` (`operativa.espana_dentro_de_rv`), que comparten el motor, el gemelo
    y el runtime.
  - Se repite la puerta con el sistema corregido.
- **2.7, segunda ejecución de la puerta** (`docs/calidad/2026-12-03_puerta_fase2_ejecucion2.md`, registrada) con la
  corrección de España: ✔ fidelidad, ✔ control, ✔ coste; ✘ límites: 2 violaciones (antes 22), las dos de la
  renta variable al 22,1 % (mínimo 30 % − 7,5 pp).
  - Arranque 2013-02: una compra de oro con límite no se ejecutó en enero de 2015 (el oro subió > 1 % en 5
    sesiones); en marzo la política metió toda la caja en oro (23 % > 15 % + 7,5), el verificador vetó el lote
    repetidamente y la cartera quedó descompensada. El motor nunca pasa el máximo al comprar (0 casos en 75
    arranques), pero la operación real con órdenes limitadas sí puede llegar.
  - Arranque 2015-10: la medida comprobaba el peso la sesión siguiente al plan, antes de que se ejecutara la
    orden GTD (defecto de la medida, no del sistema).
- **Preregistro 2.7b** (`config/preregistro_2_7b.yaml`, antes de medir; titular: «Sí, A y B»):
  - A: las compras no pasan el máximo de su clase ni de su grupo; si lo que cabe no llega a la compra mínima, va a
    la siguiente más rezagada. **v2, antes de medir:** desde 6.667 € (con menos, la compra mínima de 500 € ya pasa
    el máximo de cualquier clase y todo iría al monetario; es el umbral del verificador).
  - B: la puerta mide el peso real cuando terminan las órdenes del plan (ejecutadas o caducadas a las 5 sesiones).
  - **Medida de A** (`docs/calidad/2026-12-03_maximos_fase2.md`, registrada): Δ patrimonio en 75 arranques media
    −0,05 %, mediana −0,00 %, p10 −0,86 %, p90 +0,56 %; simulador +0,19 %; probabilidad sin cambio. Peor exceso
    tras una compra: del +6,6 % al +1,2 %; por encima del máximo + 7,5 pp: 0 y 0. Ojo: la métrica «arranques por
    encima del máximo» (75 en ambos) cuenta cualquier clase sobre su máximo en un día con compras, aunque no sea la
    comprada (deriva de precios entre ventas mensuales, o ejecución a otro precio): es descriptiva, no una
    violación. **Adoptada** y activa en `sistema_fase1.yaml` (`operativa.compras_hasta_maximo`).
  - Tercera ejecución de la puerta con el sistema corregido.
- **Tercera ejecución de la puerta** (`docs/calidad/2026-12-04_puerta_fase2_ejecucion3.md`): 1 violación. En el
  arranque 2015-10, la compra limitada de renta variable del plan de 2017-12 no se ejecutó (el ETF subió un 2,3 %,
  por encima del límite cierre + 1 %) y caducó; la renta variable siguió al 22,2 % hasta el plan siguiente. Es un
  riesgo de ejecución de las órdenes limitadas, no de la política (el motor ejecuta siempre al cierre).
- **Auditoría de las Fases 0-2** (2026-12-04, cuatro revisiones independientes; informe en `docs/calidad/`). Bloqueaban
  el cierre tres fallos críticos del circuito de envío, invisibles en los tests porque el gemelo usa un mercado con
  barras futuras y un bróker que rechaza referencias repetidas. Arreglados (cacd6a3, 09ded4b):
  - C1: calendario publicado de las bolsas (`calendar/exchanges.py`) para la espera y el plazo GTD;
  - C2-C3, I5: commit por cambio de estado; consulta al bróker antes de reenviar tras cualquier fallo;
  - I1: liquidez mínima también en las compras del verificador; I2: una compra pagada con una venta espera a que la
    venta se ejecute; I3: hombre muerto por sesiones y con hora real; M2, M6.
  - Simulacros nuevos: mercado conocido por la mañana, bróker que acepta referencias repetidas, timeout a mitad del
    lote, bróker caído en la consulta, compra que espera a su venta, lunes sin falso hombre muerto. Los tres
    primeros fallan con el código anterior.
- **Preregistro 2.7c** (`config/preregistro_2_7c.yaml`, antes de medir; titular: «Replanificar al caducar»,
  «Preregistrar y medir», «Publicar ambas»):
  - plan extra cuando una orden caduca sin ejecutarse y la cartera queda fuera de banda (`runtime/daily.py`);
  - venta por límite exterior por encima del máximo + la banda. **Medida** (`docs/calidad/2026-12-04_banda_fase2.md`,
    registrada): Δ patrimonio en 75 arranques media +0,05 %, p10 −0,49 %, p90 +0,71 %; simulador +0,17 %;
    probabilidad sin cambio; 125 → 105 operaciones en 2010-2026. **Adoptada** y activa
    (`operativa.venta_limite_con_banda`). Ojo: con la banda, una clase puede pasar el máximo + 7,5 pp entre dos
    revisiones mensuales (+7,6 % un día en 2010-2026);
  - la puerta publica la medida original y la B; la condición se evalúa con B.
  - Prueba diferencial motor ↔ simulador como test permanente (`tests/unit/test_engine_vs_simulator.py`).
  - `sistema_fase1.yaml` pasa a la versión 2.

- **Cuarta ejecución de la puerta** (`docs/calidad/2026-12-04_puerta_fase2_ejecucion4.md`): fidelidad, control de la
  regla y coste ✔; 2 violaciones del peso real con la medida B (3 con la original), todas por órdenes limitadas
  (cierre ± 1 %, GTD 5 sesiones) que no se ejecutaron; el plan extra del 2.7c llegó tarde (2026-03, oro 22,7 %).
- **Revisión independiente del 2026-12-04** (código del 2.7b-2.7c), arreglada:
  - crítico: `order_plan.month` era `String(7)` y el plan extra «AAAA-MM+replan» abortaba `run_day` en PostgreSQL
    (migración 0013 y test contra PostgreSQL);
  - el plan extra solo salta el día en que caduca la última orden (no semanas después) y con los límites de
    emergencia si la decisión lo es; primero las comprobaciones baratas;
  - una orden ya ejecutada en el libro nunca se reenvía (tampoco tras un envío incierto);
  - `durable()` antes de cada salida del envío; la medida B cuenta solo las ejecuciones del propio plan y no
    valora a 0 una posición sin precio;
  - simulacro de extremo a extremo del plan extra con el gemelo y el circuito de envío; un test que aceptaba dos
    resultados ahora exige el real.
  - Pendiente declarado (M1): la prueba diferencial motor ↔ simulador es con coste cero; la comisión y la compra
    mínima solo se contrastan con los arranques de la puerta.
- **Preregistro 2.7d** (`config/preregistro_2_7d.yaml`, antes de implementar; titular: «Subasta de cierre con
  límite»): órdenes del día a la subasta de cierre (LOC), límite = último cierre ± 3 % (el collar del verificador;
  `limite_precio` 0,01 → 0,03, redondeado hacia el cierre), reenvío diario con los mismos títulos hasta la quinta
  sesión tras el plan; el plan extra queda de respaldo. Validez pendiente de que IBKR admita LOC en XETRA y Madrid
  (hito 2.5). **Regla de parada:** la quinta ejecución es la última de la puerta de la Fase 2.
- **2.5, parte sin cuenta** (aprobada por el titular el 2026-12-04): adaptador `broker/ibkr.py` sobre `ib_async`
  (órdenes LOC del día con `orderRef` = «<order_ref>@<día>», límite al tick de la bolsa hacia el cierre, solo una
  cuenta paper `DU…` en `127.0.0.1:4002`, abstención sin conexión o sin sesión), importación de ejecuciones al libro
  (una por subasta, parciales agregadas; `ledger.order_ref_of` es el contrato con el envío: auditoría I4), tests con
  un IBKR falso y dos simulacros del circuito real con el adaptador; `scripts/ibkr_comprobar.py` (solo lectura) y
  `docs/ibkr_paper.md`. Pendiente con la cuenta: Flex (hasta entonces el envío se abstiene), importación diaria y
  la semana de órdenes de prueba. Limitación declarada: una orden ejecutada en parte no se reenvía (el plan del mes
  siguiente corrige).
- **Quinta ejecución** (`docs/calidad/2026-12-04_puerta_fase2_ejecucion5.md`): fidelidad, regla y coste ✔; 2
  violaciones del peso real (de 7.223 comprobaciones, exceso ≤ 0,6 pp), ambas de la política validada y no de la
  ejecución. **Decisión del titular: aceptar con salvedad** (tras ver el resultado; declarado). Backtest de la puerta
  aprobado con salvedad. **Falta para cerrar la Fase 2:** hito 2.5 con la cuenta (Flex, importación diaria y una
  semana de órdenes de prueba en paper conciliadas al céntimo).
- **2.6, parte sin cuenta** (aprobada por el titular el 2026-12-04; copias en disco externo, señal de vida con
  healthchecks.io, avisos por email según D4):
  - contexto de producción del runtime (`runtime/context.py`) y **cuenta sombra** (`runtime/shadow.py`): el ciclo
    diario con datos reales y ejecuciones simuladas al cierre; hace las mismas operaciones que el gemelo validado
    y repetir un momento no duplica nada (tests);
  - dos fallos encontrados al montarlo, arreglados: un envío repetido el mismo día lo rechazaba el verificador, y
    al repetir la mañana una orden de hoy se ejecutaba con el cierre de ayer;
  - avisos por email (`ops/notify.py`), señal de vida (`ops/heartbeat.py`), copias con verificación, retención y
    prueba de restauración (`ops/backup.py`), trabajos y horarios de Dagster con sensor de fallos
    (`orchestration/operacion.py`), migraciones 0013-0014 aplicadas a la base principal, guía
    `docs/operacion_diaria.md`;
  - en marcha desde el 2026-12-04 en la cuenta sombra (primer día: aportación de 100 €, escalón 0, plan sin
    órdenes por debajo de la orden mínima). Pendiente del titular: SMTP, healthchecks.io y disco externo en `.env`.
  - **Puerta del 2.6:** dos semanas sin intervención en paper, con la cuenta de IBKR.
    Acortada por el titular el 2026-12-10 (desviación declarada, ver «Puerta del 2.6 acortada» al final).
- **2.5, extracto Flex e importación diaria sin cuenta** (aprobado por el titular el 2026-12-07):
  - `broker/flex.py`: descarga por Flex Web Service (token en `.env`, nunca en errores), archivo del XML por sesión
    (permisos 600, fuera de git), lectura estricta (una cuenta paper, formato de fechas acordado, niveles de detalle
    esperados; lo que no entiende lo rechaza) y paso al libro: ejecuciones agregadas por referencia de bróker (la
    misma función que las de la API), aportaciones, dividendos netos de su retención y comisiones; retiradas,
    intereses, otra divisa y operaciones ajenas → abstención y aviso para revisión manual;
  - `IbkrBroker.statement` concilia con el extracto archivado; `runtime/ibkr_paper.py`: mañana (Flex → libro con la
    hora REAL de llegada → decisión) y envío por IB Gateway; `run_day` y `submit_plan` aceptan `known_by` (leer el
    libro hasta la hora real de la decisión, solo con fecha valor hasta la sesión decidida); por defecto, sin
    cambios para el gemelo y la sombra;
  - Dagster: `ibkr_manana` (cada media hora 07:00-10:30, porque IBKR genera el extracto de madrugada; alerta solo
    en el último intento) e `ibkr_envio` (11:00), en pausa hasta que exista el token Flex; Docker llega a IB
    Gateway por `host.docker.internal` (solo la propia máquina);
  - tests con extractos sintéticos y un IBKR falso que ejecuta LOC al cierre y entrega el extracto cada noche:
    durante 130 sesiones el libro cuadra al céntimo con el bróker, nada se congela y repetir un momento no
    duplica nada. **Salvedad:** construido con la documentación pública de IBKR; el primer extracto real lo valida.
  - sensor de fallos de Dagster verificado con una ejecución lanzada por el daemon (alerta urgente creada); arreglo:
    con `INVERSION_BACKUP_DIR` vacío la copia buscaba la marca en la carpeta actual (ahora se abstiene).
- **2.5, con la cuenta paper** (2026-12-08; cuenta aprobada por IBKR ese día, sin fondos reales):
  - cuenta paper creada (nace con **1.000.000 EUR ficticios**), consulta Flex `inversion_diario` (todas las
    columnas; Trades a nivel de ejecución con Order Reference) y token del Flex Web Service en `.env` (un año);
    IBKR acepta el token (aún sin extracto: cuenta recién creada). IB Gateway 10.50 estable (firmado y notarizado),
    modo IB API, cuenta paper, puerto 4002;
  - `scripts/ibkr_comprobar.py` contra la cuenta real encontró tres fallos que los simuladores no podían ver:
    1. EUNL, SXRP y 8PSG no se identifican por símbolo (IBKR registra p. ej. EUNL como IWDA): los contratos se
       piden **por ISIN** en la bolsa del sistema; los ETF de XETRA están en `IBIS2`, no en `IBIS`;
    2. la caja llega como `$LEDGER-CashBalance`, no como `CashBalance`: se aceptan las dos;
    3. **IBKR no admite por la API la subasta de cierre (LOC) ni en XETRA ni en Madrid** (no está en los tipos de
       orden de los contratos). Según el preregistro 2.7d decide el titular: **limitada del día en sesión**
       (decisión del 2026-12-08), mismo collar (último cierre ± 3 %), mismo reenvío durante 5 sesiones, sin
       parámetros nuevos. Corrección de la ejecución, no de la política (no cuenta para el Deflated Sharpe).
       **Salvedad declarada:** la quinta ejecución de la puerta se midió con ejecución al cierre; con la limitada en
       sesión se ejecuta al precio de las 11:00 (ruido de precio sin sesgo esperado; el diferencial ya está en los
       costes). La semana de órdenes de prueba en paper mide la diferencia real;
  - **subcuenta virtual**: el sistema opera dentro de la cuenta de 1 M€ una subcuenta con los flujos de la sombra
    (100 € + 250 €/mes, IRPF desde la cuenta, como el motor validado), apuntados en el libro y no en el bróker. La
    caja del bróker se concilia restándole el colchón (`config/ibkr.yaml`) y sumándole esos flujos, con la misma
    tolerancia (1 €, `operacion.yaml`); las posiciones, tal cual. Un ingreso real en el extracto no se apunta (lo
    invertiría): aviso y revisión manual;
  - tras los arreglos, la comprobación pasa entera (5 contratos por ISIN, LMT admitida, caja leída); tests: 130
    sesiones con la subcuenta virtual cuadran sin congelar, una desviación de 1,01 € congela, un ingreso real no se
    apunta. Suite: 605 tests.
  - IB Gateway: API de solo lectura, puerto 4002, solo localhost (IP de confianza 127.0.0.1) y reinicio automático
    a las 05:00 (titular). Comprobado: Docker conecta (`host.docker.internal`) y una conexión desde la red local se
    rechaza. Dagster reiniciado: `ibkr_manana` e `ibkr_envio` en marcha desde el 2026-12-09.
  - Pendiente: validar el primer extracto Flex real (el del 2026-12-08, que puede traer el saldo ficticio inicial
    como ingreso: no se apunta y avisa); semana de órdenes de prueba (quitar «Read-Only API» solo con autorización
    del titular; con 100 € no habrá órdenes hasta el umbral de 500 €, así que la semana necesita una decisión).
- **2.5, simulacro de órdenes en paper** (plan aprobado por el titular el 2026-12-08, con autorización para quitar
  «Read-Only API» durante el simulacro): con 100 € y el umbral de 500 € el sistema no envía órdenes en meses, así
  que el circuito con IBKR se prueba con un guion de 5 sesiones (`runtime/ibkr_drill.py`, cuenta del libro
  `ibkr_prueba`, aportación virtual de 2.000 €; los 5 ETF a 1 título suman ~950 €): 1) compra de 1 título de cada ETF; 2) venta de uno; 3) compra con
  el límite fuera de mercado; 4) su reenvío y la consulta por referencia (idempotencia); 5) venta de todo. Cada
  mañana importa el Flex de la víspera (las ejecuciones «sim-…» a su libro; el resto, a la subcuenta) y cada paso
  empieza conciliando; la mañana tras el paso 5, si cuadra y no quedan posiciones, alerta «simulacro_fin» con
  ejecuciones, comisiones y precio de ejecución frente al cierre (la salvedad de la limitada en sesión), y la
  subcuenta del sistema arranca ese mismo día. Una conciliación que no cuadra congela el simulacro. Sin Risk Engine
  ni verificador (el guion no es una decisión de la política). No cuenta para el Deflated Sharpe.
  - el colchón de la subcuenta ya no se fija (1 M€): se mide con la caja del extracto de su primer día, así que lo
    que deje el simulacro no descuadra; `subcuenta_virtual.activa` y `simulacro.activo` en `config/ibkr.yaml`;
  - tests: el simulacro completo cierra sin posiciones y sin congelar; la subcuenta arranca después con el colchón
    medido; con la API de solo lectura el paso 1 se rechaza, avisa y se reintenta; un título de más congela.
    Suite: 609 tests.
  - **2026-12-09, primer día** (detalle en `docs/ibkr_paper.md`): el primer extracto real no traía la caja en EUR
    (consulta sin «Currency Breakout»): corregida la consulta y rearchivado el extracto; el lector la exige (antes,
    0 sin avisar). Paso 1 de las 11:00 cancelado por IB Gateway (error 10311: el enrutado directo es una
    precaución; el titular la marcó como ignorada); el adaptador guarda ahora el código y el texto de cada error de
    IBKR (desplegado solo ese cambio sobre `c2a9759`). Relanzado a mano a las 11:24 a petición del titular: las 5
    compras ejecutadas. Comisión del enrutado directo: 4 € por orden frente a 3 € con SMART y en el modelo
    (what-if; se confirma con el extracto): decisión del titular tras el simulacro. Suite: 666 tests.
- **Preregistro 2.7e** (`config/preregistro_2_7e.yaml`, aprobado por el titular el 2026-12-09 antes de implementar
  y de medir; calendario adelantado): SMART con la bolsa del sistema como principal (what-if: 3 € en Madrid, 3-3,75
  € en XETRA, frente a 4 € del envío directo), `ibkr_fija.min_eur` 3,75 €, `liquidez_minima_siempre: true`, y la
  sexta y última ejecución de la puerta con las variantes A y B (veredicto), C y D (se publican) y A3 (referencia).
  Arreglado antes de medir: el motor de la puerta no recibía la liquidez mínima siempre y el gemelo sí.
  **Resultado** (`docs/calidad/2026-12-09_puerta_fase2_ejecucion6.md`, 282 min): en A y B pasan la fidelidad
  (+0,24 y +0,08 pp), el control de la regla y el coste. Los límites fallan solo por las causas de la quinta
  ejecución (2-3 de ≈ 7.200 comprobaciones; exceso ≤ 0,5 pp): **la puerta queda «aceptada por el titular», no
  superada**. Crítica declarada: la fidelidad de A pasa por 0,01 pp y A3 (3 €) la supera; no es robusta, y la mide
  de verdad el paper (2.6). Efecto de la comisión de 3,75 €: −0,06 pp de TWR anual.
- **Puerta del 2.6 acortada** (decisión del titular, 2026-12-10, escrita antes de ver ningún resultado): el titular
  acorta la ventana de dos semanas a la que termina el **lunes 2026-12-14** (Claude propuso hasta el 16-12, con el
  2.5). Criterio:
  - **Copias:** el disco externo (volumen cifrado), una copia y una prueba de restauración correctas, con los
    recuentos del manifiesto.
  - **Simulacros de fallo controlados (10-11 dic, sin órdenes):** disco sin marca (el trabajo falla sin copiar al
    disco interno, alerta urgente y `/fail` a la señal de vida), IB Gateway cerrado (aviso de las 10:05 o lanzado a
    mano, correo), reinicio de Dagster (los horarios siguen).
  - **Ventana sin intervención:** sesiones del 11 y del 14-12, con el fin de semana en medio (reinicios
    automáticos del Gateway a las 05:00 y su reautenticación semanal): ninguna acción manual sobre el sistema
    (relanzar trabajos, tocar la base o `config/`), alertas cuando corresponde, señal de vida diaria, copias de
    cada noche y conciliaciones del simulacro sin diferencias. Lo que haga el titular por su cuenta en IBKR
    (reautenticación semanal) no cuenta como intervención.
  - Si algo falla, se arregla y la puerta se decide de nuevo con el titular.
  - **Crítica declarada:** dos sesiones no demuestran dos semanas sin intervención (no habrá cierre de mes ni la
    operación de la subcuenta, que empieza tras el simulacro); por eso, aunque se cumpla, la puerta queda
    «superada con criterio acortado», no superada sin más. La Fase 2 sigue sin poder cerrarse antes de la
    conciliación final del 2.5 (2026-12-16).
- **Resultado de la puerta del 2.6 (2026-12-14): superada con criterio acortado.**
  - **Copias:** volumen APFS cifrado del disco externo creado por el titular el 14-12. Primera copia
    completa a las 11:35 (volcado verificado con `pg_restore --list` y sha256; raw con 133.100 ficheros) y
    restauración de prueba a las 11:37 con los recuentos del manifiesto iguales (8 movimientos del libro, 37
    envíos, 7 decisiones de riesgo, 1 plan, 1.454 ensayos). Desde entonces, copia diaria a las 03:30 y
    restauración los domingos a las 05:00.
  - **Simulacros de fallo:** disco sin marca (14-12, 11:25: el trabajo falla sin copiar nada, alerta urgente,
    correo a las 11:30 y `/fail` a la señal de vida); IB Gateway cerrado (14-12, 12:09: aviso lanzado a mano,
    alerta urgente, correo a las 12:10; el titular volvió a abrir sesión); reinicio de Dagster (10-12: los
    horarios siguieron sin fallos).
  - **Ventana sin intervención (11 y 14-12):** ninguna acción manual sobre el sistema; conciliaciones del
    simulacro sin diferencias; avisos de las 10:05 con sesión; ninguna alerta que no correspondiera.
  - **Salvedades:** (1) los simulacros de disco y Gateway se hicieron el 14 tras la ventana, no el 10-11 como
    estaba escrito, porque el volumen no existía hasta entonces; (2) el reinicio automático del Gateway del
    sábado 12 a las 05:00 no recuperó la sesión (reautenticación semanal de IBKR): el titular tuvo que volver
    a entrar antes del lunes; el aviso de las 10:05 lo habría detectado, pero no llegó a dispararse; (3) la
    crítica declarada sigue en pie: dos sesiones no son dos semanas.
- **Cierre de la Fase 2 (decisión del titular, 2026-12-14):** la fase se cierra el **2026-12-16 a primera hora**, con
  la conciliación final del simulacro que hace la importación de la mañana sobre el extracto Flex del 15 (paso 5).
  El titular pidió cerrar el 15; no es posible con el extracto (IBKR lo genera de madrugada), y descartó una
  conciliación improvisada contra el Gateway el mismo 15. Si la conciliación del 16 no cuadra, la fase no se cierra.
- **Conciliación final del simulacro (2026-12-16):** el Flex del 15 se importó a las 07:00 (las cuatro ventas del
  paso 5 por SMART, 3 € cada una, en gettex, BME y Borsa Italiana); sin posiciones ni en el extracto ni en el libro;
  alerta «simulacro_fin»: 10 ejecuciones, 35 € de comisiones, −20,4 pb frente al cierre de media. Ninguna otra
  alerta ni congelación; copia de las 03:30 correcta. **La caja no cuadró al céntimo:** −0,01 € en todas las
  conciliaciones desde el 09, por un fallo nuestro, no de IBKR: la compra de SXRP a 133,515 € se redondeó con
  `round()` sobre el binario (133,51) y IBKR redondea cada ejecución con el medio hacia arriba (133,52).
  - **Corrección (aprobada por el titular el 2026-12-15, hecha el 16):** cálculo de cada ejecución en decimal con
    el medio hacia arriba y contraste con el importe del Flex, que si difiere no se apunta y avisa (eb6937c, 694
    tests; los 10 importes reales del simulacro coinciden con el cálculo nuevo, solo SXRP difería con el antiguo);
    desplegado; en el libro, solo altas: anulación de `sim-1-SXRP.XETRA@2026-12-09` y alta de
    `…@2026-12-09#c1` a −137,52 €, conocidas el 16 (lo conocido antes no cambia). Reconciliación de solo lectura
    de las sesiones 09, 10, 11, 14 y 15 tras la corrección: **caja +0,00 € y posiciones exactas todos los días.**
  - **Salvedad:** el «al céntimo» se alcanzó tras corregir un fallo del sistema, no durante la semana de prueba.
  - Visto al verificar: el resumen del simulacro (y otros lectores del libro: colchón medido, IRPF ya pagado,
    órdenes ejecutadas) cuentan también los movimientos anulados; sin efecto hoy (la única anulación es esta y el
    simulacro ya cerró). **Corregido el mismo día** (db05e9d): `load` devuelve el libro vigente.
- **Revisiones independientes antes del cierre (2026-12-16, plan aprobado por el titular):** dos revisores sin
  código propio (ejecución, Flex, libro y conciliación; Risk Engine, guardarraíles, correo y copias), cada hallazgo
  comprobado y corregido con un test que fallaba antes (716 tests; desplegado c95a58f):
  - Flex por fecha exacta (`fd` = `td`, probado contra IBKR con el extracto del 15) y recuperación de las sesiones
    sin importar (con la aportación virtual del mes); antes un festivo de EE. UU. o una mañana perdida dejaban
    ejecuciones fuera del libro para siempre.
  - Un movimiento de caja no admitido se aparta con alerta y el resto del día se apunta; los intereses de la caja
    de la cuenta paper son del colchón (sumados a su desfase).
  - Cada ejecución contrastada con IBKR: importe con signo, neto (`netCash`), comisión al céntimo por ejecución;
    comisión devuelta o impuesto por operación no se apuntan. Extractos aleatorios (hypothesis) contra el neto en
    céntimos enteros: hallado y corregido que una venta con comisión mayor que el importe se rechazaba.
  - Sin órdenes duplicadas: una orden caducada se consulta al bróker antes de reenviarla; con su bolsa cerrada
    (Xetra el 24 y 31 de diciembre) espera a la sesión siguiente.
  - Alertas que faltaban: envío que no puede conciliar, abstención o veto del Risk Engine (la sombra tuvo una sin
    aviso), sensor de fallos con la base caída (la señal externa sale antes). Rechazos ya revisados al descongelar
    no recongelan. La misma alerta no se repite en cada reintento. Copias: un directorio de datos ausente falla.
  - **Pendiente, condición previa a la primera orden de la subcuenta** (con 100 € y el umbral de 500 €, meses):
    (1) simulacro de repaso con el código final en paper (precio con medio céntimo, rechazo, anulación, mañana
    saltada, una orden con Xetra cerrada); (2) ejecuciones parciales (hoy una parcial cuenta como orden completa)
    y reintento de una orden rechazada dentro de su ventana, con validación frente al motor; (3) límites cerca del
    mercado (aviso 2161 de IBKR, con validación); (4) impuesto por operación antes del bloque español.
  - **Pendientes menores, resueltos el 2026-12-16 (c88207c):** las alertas de la decisión llevan la hora real; el
    resumen diario cubre desde el último enviado (21:00-24:00, fin de semana, día sin correo);
    `datos.antiguedad_maxima_sesiones` se lee. `known_at` de los flujos virtuales: se mantiene la fecha de
    decisión (son de una regla fija, conocidos de antemano; con la hora de la recuperación la decisión de los
    días siguientes no los vería). Queda la tolerancia de caja (1 €; cambiarla exige autorización: `config/`).
  - **Operación (2026-12-16):** cada correo de alerta trae, por tipo, qué ha pasado y qué hacer (un test exige
    guía para cada tipo que el código da); el domingo a las 19:00, comprobación en solo lectura de la sesión
    de IB Gateway para el lunes y aviso 30 días antes de que caduque el token del Flex.
- **Tercera revisión independiente (2026-12-16): datos y point-in-time.** Sin lookahead en el camino de decisión
  (API PIT, reglas de `known_at`, divisas, hora de decisión). Las 5 ETFs del sistema no están afectadas por lo
  hallado (comprobado en la base). Corregido: la ventana incremental de la ingesta partía de fechas ex futuras
  (43 instrumentos, uno con fecha del año 2701) y dejaba sin descargar dividendos (4b3ebeb). **Pendiente antes de
  usar acciones individuales** (selección de valores, bloque español): (1) un split corregido por EODHD que cambia
  de tipo se aplicaría dos veces (hoy no hay ninguno, comprobado); (2) lo que EODHD retira no se retira nunca;
  (3) un símbolo reutilizado en la lista de activos mezcla dos valores y pierde el deslistado; (5b) limpiar el
  dato del año 2701. **Pendiente para el núcleo actual:** (4) los controles de calidad no están programados (la
  última ejecución fue el 2026-12-02; los bloqueos del mercado son de entonces) y los bloqueos no caducan si el
  proveedor corrige; menores: mes recién cerrado con huecos al final, un registro raro que bloquea un dataset.

## 6. Cierre de la fase (2026-12-17, decisión del titular)

El titular decidió el 2026-12-16 cerrar la fase el 17 («cerramos la fase 2 mañana como último día») y lo confirmó
el 17, tras revisar la mañana con todo el código y la configuración finales: importación del extracto del 16 a la
primera (pedido por fecha), IB Gateway con sesión a las 10:05, envío de las 11:00 sin plan (100 € < umbral de
500 €), ninguna alerta. Conciliación de la subcuenta al céntimo (tolerancia 0,01 € desde el 16-12) los días 15 y
16: libro 100,00 € = bróker menos colchón 100,00 €. Último despliegue: 384344b (730 tests).

**Lo que se cerró el último día:** la conciliación solo corría en el envío y solo con órdenes; con 100 € la
subcuenta no se habría conciliado en meses. Ahora concilia cada mañana con el extracto, haya plan o no, y congela
el mismo día si descuadra (comprobado contra los extractos reales del 15 y 16, sin escribir).

**Salvedades (la fase NO se cierra con la puerta de §12 superada en sentido estricto):**
- **2.7 (backtest de la puerta):** aceptada por el titular el 2026-12-09, **no superada**; la fidelidad de la
  cartera A quedó al límite. Se aceptó a sabiendas, con el riesgo declarado.
- **2.6 (operación diaria):** superada con el **criterio acortado** aprobado por el titular (2026-12-14), no con
  las dos semanas completas sin intervención.
- **2.5 (IBKR paper):** «reconciliadas al céntimo» se cumplió **después** del simulacro: hubo un céntimo de
  diferencia (redondeo por ejecución) que se corrigió en código y en el libro (anulación y asiento nuevo) el
  2026-12-16. Los **límites preventivos de la cuenta en el propio IBKR** no constan configurados.

**Condiciones previas a la primera orden de la subcuenta** (con 100 € y el umbral de 500 €, meses; no se
envía nada antes de cumplirlas):
1. simulacro de repaso con el código final en paper (medio céntimo, rechazo, anulación, mañana saltada, orden
   con Xetra cerrada);
2. ejecuciones parciales y reintento de una orden rechazada dentro de su ventana, validados frente al motor;
3. límites cerca del mercado (aviso 2161 de IBKR), con validación;
4. impuesto por operación antes del bloque español;
5. límites preventivos de la cuenta configurados en IBKR por el titular (tamaño por orden, importe diario,
   productos) y comprobados;
6. desmarcar «API solo lectura» en IB Gateway (marcada el 2026-12-16).

**Pendiente de la tercera revisión (datos):** programar los controles de calidad (última ejecución 2026-12-02)
con una prueba previa de lo que bloquearían en las 5 ETFs; y, antes de usar acciones individuales, splits
corregidos de tipo, retiradas del proveedor, símbolos reutilizados y el dato del año 2701.

**Siguiente:** plan de la Fase 3 (`docs/diseno.md` §12: interfaz, diario y banco de pruebas) para aprobación del
titular antes de escribir código.


## 7. Después del cierre: séptima y octava ejecución de la puerta (2026-12-17)

Pedidas por el titular el 17-12, ya cerrada la fase. No cambian el veredicto de la sexta salvo lo que dice el
preregistro 2.7f; no cuentan como ensayos nuevos de la política (misma política, otra medida de la ejecución).

- **Séptima, de control** (`docs/calidad/2026-12-17_puerta_fase2_ejecucion7_control.md`): la sexta repetida con
  el código final. Idéntica en criterios, rentabilidades, caídas, operaciones y violaciones de límites; solo el
  patrimonio neto tras IRPF sube entre 4 y 7 céntimos (sobre ≈ 74.000 €) por los arreglos de signo y comisión
  por ejecución del 16-12. **Sin regresiones.**
- **Octava, la ejecución real** (preregistro 2.7f, `config/preregistro_2_7f.yaml`, escrito antes de medir;
  `docs/calidad/2026-12-17_puerta_fase2_ejecucion8_limitada.md`): la limitada del día a las 11:00 con collar del
  3 %, aproximada con el peor de apertura y cierre (E, veredicto) y su media (F, se publica). Código en
  `backtest/config.py` (`session_price`), motor y gemelo; por defecto sigue el cierre (833 tests).
  - **E:** fidelidad ✔, control de la regla ✔, coste ✔, límites ✘ solo por las causas ya aceptadas (2014-05-05 y
    2015-09-04 renta variable, 2026-02-03 oro). TWR 5,17 % anual, caída máxima −12,4 %. F: 5,16 % / −12,5 %.
  - **Según el preregistro, la ejecución de las 11:00 queda validada en el backtest con esa salvedad.**
  - **Crítica:** sin máximo ni mínimo diarios el modelo es conservador en las ejecuciones; en SXRP la apertura
    coincide con el cierre en el 22,7 % de las sesiones y el modelo se acerca al cierre. El deslizamiento real
    frente al precio del envío solo lo mide el paper (Fase 4).
