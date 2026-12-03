# Plan del hito 1.6: informe y revisión de la puerta de la Fase 1 (revisión 2, aprobada por el titular el 2026-12-03)

Requisito: el 1.5b cerrado (ejecución que cuenta de la revisión 4, adopte o no la regla).

**Decisión del titular (2026-12-03):** el sintético no se declara de antemano como escenario no exigible; se
decide con los números de la prueba de integración (§2).

## 0. Crítica de la revisión 1 (borrador del 2026-12-03)

1. **Planteaba mal la condición central.** Hablaba de «supera a las alternativas simples fuera de muestra» y decía
   que las mitades del 1.3 eran informativas. Ninguna de las dos cosas es cierta:
   - Según plan_fase1 §3, lo que se comprueba fuera de muestra es que **se cumple el límite de caída**, no que la
     mezcla gane más.
   - En el 1.3 las mitades formaban parte de la regla, y **el moderado falló una de las dos comprobaciones
     cruzadas** (mitad B). Por eso se tomó la mezcla más prudente.
2. **No veía lo más grave: el moderado no cumple el −25 % en todos los escenarios preregistrados.**
   - Se eligió por la regla de reserva: en el sintético pierde un 27,0 %.
   - Con la sensibilidad del «margen fijo del 1.2», su probabilidad de superar el −25 % es del 6,6 %, por encima
     del 5 %.
   - El prudente (7,6 % con comisión mínima) y el dinámico (8,3 % con margen fijo) también rompen su límite en
     alguna sensibilidad.
   - La puerta tiene que decir si **el sistema completo** (mezcla, forma de invertir y regla de supervivencia, si
     se adopta) cumple el límite, no cada pieza por separado.
3. **Trataba como opcional un entregable obligatorio.** docs/diseno.md §12 incluye la comparativa ETFs frente a
   fondos traspasables, y la decisión 6 la mandaba al 1.4, que no la hizo (solo hay una sensibilidad del fondo
   multiactivo en el 1.3). Además, la regla de supervivencia **vende**:
   - con ETFs, cada venta paga IRPF;
   - con fondos traspasables, no.
   El argumento contrario también es fuerte: el sistema actúa solo, IBKR tiene API y las plataformas de fondos en
   general no.
4. **No resolvía la contradicción entre documentos.**
   - diseno.md §12 pide que la estratégica «supere» a las simples.
   - plan_fase1 §0 admite que solo las «iguale».
   - Según el 1.3, ninguna alternativa simple cumple el límite, así que la elegida gana por eliminación. Eso no
     es superarlas.
   - Prevalece el documento más específico y aprobado después (plan_fase1), pero hay que declararlo.
5. **Interpretaba mal el Deflated Sharpe y la PBO.**
   - El DSR publicado en el 1.3 (0,994) es el de la mezcla con mejor Sharpe de la rejilla (una del prudente), no
     el de la elegida.
   - La PBO del 1.3 es 0,28, por encima del 0,25 de §7.5 para pasar a paper.
   - En la Fase 1 informan y no deciden, pero la puerta de la Fase 2 sí usa §7.5. Hay que avisar ahora.
6. **Faltaba la prueba de integración.** Cada hito se validó por separado:
   - 1.3: la mezcla;
   - 1.4: el umbral de 500 €, XEON y la tarifa;
   - 1.5b: la regla de supervivencia, con su tope de 10 puntos al mes y sus ventas forzadas.
   Nadie ha ejecutado juntas las piezas tal como las ejecutará la Fase 2.
7. **Faltaba lo que hace autónomo al sistema** (memoria `sistema-autonomo`):
   - La mezcla depende de las rentabilidades declaradas de hoy (€STR 2,44 %, bono a 5 años 3,46 %). Si los
     tipos se mueven mucho, la decisión envejece y nadie lo detecta.
   - Hace falta una regla preregistrada que reabra la decisión.
8. **La reproducibilidad «exacta» era ingenua.**
   - Los datos con licencia no están en git, así que la reproducción depende de la base de datos y de su
     `known_at`.
   - Sin una huella de los datos de entrada no se distingue un fallo de código de una revisión del proveedor.
9. **No repasaba las decisiones del titular.** Las propuestas 5 (tendencia), 7 (divisa) y 8 (benchmark) siguen
   sin cerrar. La 8 hace falta en la Fase 2: §7.5 exige superar al benchmark mezclado.
10. **Señales tácticas (D1).** diseno.md §12 las pone como entregable; plan_fase1 §5 las saca de la fase. La
    desviación tiene que constar como decisión aprobada, no como nota.

## 1. Tabla de la puerta (cada fila con evidencia y veredicto: cumple, cumple con desviación declarada o no cumple)

| # | Condición | Evidencia |
|---|---|---|
| 1 | Asignación elegida con la regla preregistrada antes de ver resultados | Commit del preregistro del 1.3 frente a la fecha de su primer ensayo |
| 2 | Límite del −25 % fuera de muestra: mitades cruzadas | 1.3: una comprobación cruzada falla; se toma la más prudente (la regla lo prevé) |
| 3 | **Límite del −25 % del sistema completo** en crisis reales, sintético, probabilidad y sensibilidades | Prueba de integración (§2) |
| 4 | Frente a las alternativas simples: supera, iguala o gana por eliminación | 1.3 (declarar cuál de las tres) |
| 5 | Modelo de riesgo validado con Kupiec y Christoffersen | 1.5a, muestra desde 2014-02 (desviación declarada respecto a «2010») |
| 6 | Registro completo, familias declaradas antes del primer ensayo | Auditoría (§3) |
| 7 | DSR y PBO **de la configuración elegida**, con N bruto y efectivo, frente a los umbrales de §7.5 | Recalculado (§3) |
| 8 | ETFs frente a fondos traspasables (decisión 6) | §4 |
| 9 | D1 fuera de la fase | Decisión del titular (§6) |
| 10 | Decisiones abiertas de plan_fase1 §8 cerradas o aplazadas con motivo | §6 |

## 2. Prueba de integración del sistema de la Fase 1 (lo nuevo de este hito)

- **`config/sistema_fase1.yaml`:** la configuración congelada que recibirá la Fase 2.
  - Contenido: mezcla, instrumentos, tarifa, umbral, XEON, bandas, regla de supervivencia (si se adopta), modelo
    de vigilancia y fecha de cada decisión, con su informe de origen.
  - Un test comprueba que coincide con `risk_limits.yaml` y con los preregistros.
- **Una sola ejecución que cuenta** (familia nueva `fase1_puerta`, `seleccion: false`, declarada antes):
  - el simulador del 1.3, con todas las combinaciones, crisis, sintético y sensibilidades;
  - el motor diario 2010-2026, con esa configuración exacta.
  No elige nada: comprueba.
- **Sensibilidades marcadas:** cualquier sensibilidad que pase del límite se lista con su valor. No se esconde
  en una tabla.
- **Prueba de robustez del motor**, con las mismas reglas:
  - arranques escalonados (una trayectoria por cada mes de inicio en 2010-2016);
  - en lugar de una sola trayectoria, la distribución de la caída máxima y del patrimonio.

## 3. Auditorías automáticas (`scripts/puerta_fase1.py`, con tests de casos a mano)

1. **Registro.**
   - Cada ejecución de MLflow de `fase1_*` tiene su alta en el registro de solo altas, y al revés.
   - Ninguna es anterior al commit de su familia ni de su preregistro.
2. **Preregistros intactos.** Ninguno cambió después de su primera ejecución sin declararlo (git log frente a las
   fechas de las ejecuciones).
3. **Huella de datos.**
   - Para cada informe se calcula un hash de las series de entrada leídas con su `as_of`.
   - Si la huella coincide y el número no, es un fallo de código. Si la huella no coincide, es una revisión del
     proveedor y se declara.
   - Se reproducen los números clave de cada informe.
4. **DSR y PBO de la elegida:**
   - DSR del moderado elegido con el N de su familia;
   - PBO con CSCV sobre la rejilla del moderado (no sobre los tres perfiles juntos).
   - Se comparan con §7.5 (0,95 y 0,25) como aviso para la Fase 2.
5. **No-lookahead:** cada función que genera variables en la Fase 1 tiene su test (inventario automático frente a
   `tests/`). Si falta alguno, la puerta no pasa.

## 4. ETFs frente a fondos traspasables (decisión 6, entregable de §12)

- **Comparación con el simulador del 1.3/1.4:**
  - mismas trayectorias;
  - costes reales de un fondo indexado (TER de los fondos indexados globales, de bonos y monetarios accesibles
    en España, con su fuente);
  - sin comisión por compra;
  - traspasos sin IRPF, con el IRPF diferido al reembolso final;
  - sin oro físico: el oro no existe en fondo indexado traspasable, así que se declara la mezcla posible.
- **La medida también incluye la autonomía:** si una plataforma no tiene API, cada aportación y cada acción de la
  regla de supervivencia exige al titular. Eso choca con «el sistema actúa solo» y se puntúa como condición, no
  como preferencia.
- **Resultado posible:** ETFs, fondos o un núcleo de fondos con oro y XEON en IBKR. Lo decide el titular con los
  números.

## 5. Vigencia: cuándo se reabre la Fase 1 sin el titular

Se preregistran disparadores que el sistema vigila solo. Cuando salta uno, se repite la evaluación del 1.3 con los
datos nuevos y se publica el resultado; nada cambia sin validación:
- €STR o bono a 5 años movidos más de 1,5 puntos desde las rentabilidades declaradas;
- correlación bonos-acciones en régimen positivo más de 60 sesiones;
- excepciones del modelo de riesgo en zona roja de Basilea;
- revisión anual fija.

## 6. Decisiones del titular que cierra este hito

- Aprobar la desviación D1 (fuera de la fase).
- Decisión 6 (ETFs o fondos), con los números del §4.
- Decisiones 5, 7 y 8: cerrar con la propuesta o aplazar con motivo. La 8 (benchmark) es obligatoria antes de la
  Fase 2.
- Si alguna fila de la tabla queda en «no cumple»: volver al hito concreto o aceptarlo de forma explícita, en
  frío y por escrito.

## 7. Salida

- `docs/calidad/<fecha>_puerta_fase1.md`:
  - la tabla con su veredicto;
  - la integración, las auditorías y la comparativa de fondos;
  - la revisión crítica: los sesgos declarados en la fase y si alguno cambia la decisión.
- `config/sistema_fase1.yaml` congelado.

## 8. Riesgos y sesgos de este hito

- **La tentación de ajustar el sistema al ver la integración.** La integración solo comprueba. Si falla, se
  vuelve al hito afectado con un preregistro nuevo, que cuenta como ensayo.
- **La comparativa de fondos llega tarde y con una sola semilla.** Se usan las dos semillas y las tres primas,
  como en el 1.3.
- **La PBO del moderado puede salir alta.** Es información para la Fase 2, no motivo para elegir otra mezcla
  ahora.

## 9. Desviaciones durante la ejecución (2026-12-03)

1. **Proxy histórico de la PBO de la regla del 1.3 (§3.4).** *(Corregido tras la revisión independiente: no
   es la regla real; ver el punto 5.)* La PBO por CSCV clásica elige por Sharpe, pero el 1.3 no eligió por Sharpe.
   - **Qué se calcula además:** `gate.rule_pbo` aplica el criterio del 1.3. Dentro de muestra elige la mezcla
     de mayor rentabilidad declarada que no pasa de su límite con margen mensual. Fuera de muestra mira si esa
     mezcla lo rompe. Se trabaja solo con la historia, en 16 bloques.
   - **Resultado con los datos del 1.3:** la mezcla elegida rompe el límite fuera de muestra en el 63,3 % de
     las particiones del prudente, el 23,3 % del moderado y el 23,3 % del dinámico.
   - **Lectura:** la parte histórica de la regla, sola, sobreajusta. Si la mezcla adoptada sale bien parada es
     por las otras restricciones del 1.3 (probabilidad simulada, crisis y sintético), que la empujaron al
     mínimo de la banda. Esa mezcla (30/35/15/20) no rompe el límite en ningún bloque: su peor caída es del
     11,6 %, frente a un límite con margen del 19,5 %.
   - **Aviso:** la PBO por Sharpe (0,28) también se publica, pero no mide la decisión del 1.3.
2. **Coherencia de la configuración.** El test de `sistema_fase1.yaml` encontró dos incoherencias de la regla
   del 1.5b con las bandas del titular: liquidez por encima del 70 % y oro por encima del 15 %. La primera la
   resolvió el titular (liquidez de emergencia hasta el 100 %); la segunda llevó al preregistro 1.5b versión 4.
3. **Crítica de la regla del 1.5b (diagnóstico `scripts/diagnosticos/diag_lock.py`, sin registro).**
   - **El criterio de coste del 1.5b era débil.** Medía el patrimonio mediano de todas las trayectorias, y ahí
     la regla casi nunca pesa (coste mediano del 0,00 %).
   - **La regla actúa en el 20-21 % de las trayectorias a 10 años.** En ellas el coste es moderado: mediana del
     −0,3 % y p10 del −2,0 % frente a no tener la regla.
   - **Encierro en liquidez.** Pasa un tiempo por debajo del escalón 0: mediana de 7 meses, p90 de 35 meses y
     máximo de 102 meses. Es el defecto conocido de las reglas de suelo: con la renta variable vendida, la
     cartera tarda en recuperar el máximo.
   - **Lo que se añade a la integración (§2):** el coste condicionado a que la regla actúe (mediana y p10) y la
     duración del encierro (p50, p90 y máximo).
   - **Límite que se declara:** la tabla S es histórica. En un régimen de «diversificación fallida» la S real
     sería del 33 %, no del 11,6 %. La regla permitiría entonces más riesgo del debido con cada caída. Ajustar
     S según la correlación bonos-acciones queda como candidata para la Fase 2, con su propia validación.
4. **ETFs frente a fondos traspasables (§4): propuesta de cerrar con una cota en lugar de una simulación
   completa.**

   Hay dos condiciones estructurales (fuentes públicas consultadas el 2026-12-03; hay que comprobarlas en los
   KID y con la plataforma antes de cualquier decisión con dinero):

   1. **No existe un fondo traspasable de oro físico.** Las normas UCITS impiden que un fondo se concentre en
      una sola materia prima; el oro físico solo existe como ETC, que tributa al vender. Una cartera de fondos
      queda híbrida (fondos más 8PSG en el bróker) o sin oro, y el oro es uno de los dos diversificadores de la
      mezcla.
   2. **Sin API en las plataformas de fondos.** MyInvestor automatiza solo sus propias carteras. La parte en
      fondos, incluidas las acciones de la regla de supervivencia, la tendría que ejecutar el titular a mano.
      Eso incumple la condición de autonomía del §4.

   **Cota del beneficio máximo.** El 1.4 (revisión 2) estima, en mediana a 10 años, 285 € de costes y 90 € de
   IRPF pagado sobre unos 35.400 € de patrimonio. Los fondos ahorrarían como mucho esos 375 € (≈ 1 %):
   - sin comisión por orden;
   - el IRPF solo se aplaza hasta el reembolso;
   - la parte de oro sigue en un ETC;
   - las comisiones de gestión son parecidas (≈ 0,12 % frente a 0,10-0,20 %).

   **Propuesta para la decisión 6:** ETFs en IBKR. Se revisa cuando haya una plataforma de fondos con API o
   cuando el patrimonio haga que el aplazamiento del IRPF pese de verdad (en la retirada, a décadas vista). Si
   el titular prefiere la simulación completa, se hace con su preregistro.
5. **Revisión independiente del código del 1.5b y del 1.6** (un agente sin contexto previo, de solo lectura).
   No encontró ningún fallo que invalide los resultados publicados.

   **Corregido:**
   - `rule_pbo` es un **proxy histórico**, no la regla del 1.3. La regla real mira la probabilidad simulada sin
     margen; el proxy usa la peor caída mensual por bloque con el margen del 1.2 y trunca las caídas en la
     frontera de los bloques. Las cifras (63 %, 23 %, 23 %) indican un orden de magnitud.
   - El test del motor no comprobaba el tope mensual. Hay un test nuevo con el tope activo en marzo y liberado
     en abril.
   - Si falta la tabla S de un mes, la regla ya no se queda inactiva en silencio: falla.
   - Tests de no-lookahead nuevos para la tabla S de cada mes (`survival.monthly_tables`, que sale del script)
     y para la estrategia diaria.

   **Declarado y pendiente de medir en la integración (§2):**
   - **Retardo de ejecución.** La caída de referencia usa los pesos nuevos desde la sesión siguiente, pero la
     cartera real tarda en ejecutarse, y más con el umbral de 500 €.
   - **Una sola compra al mes en el simulador.** Al bajar de escalón, el simulador recompra solo la clase más
     rezagada y el resto se queda en efectivo. El motor compra varias. Se cuantifica con una ejecución de
     control simulador-motor con la regla activa en un tramo con caída.
   - **Cuatro de las cinco condiciones de adopción del 1.5b usan la tabla S dentro de muestra.** Solo la
     validación cruzada es honesta fuera de muestra. Es la evidencia que pesa.
6. **El control de la prueba de humo de la integración destapó que el motor diario aplicaba una regla
   distinta de la validada.**
   - **Qué pasaba:** el motor decidía cada día y el simulador del 1.5b, que es lo que se validó y adoptó,
     decide a principio de mes. Con el límite de control del 17 %, el motor cambió de escalón 34 veces,
     bajando y subiendo alrededor del umbral. El efecto de la regla le costaba 0,60 pp de TWR al año, frente a
     0,34 en el simulador. El control falló por 0,27 pp, con una tolerancia de 0,25.
   - **Corrección:** `SurvivalWeights` decide solo en la primera sesión de cada mes, con la caída del cierre
     anterior, como el simulador. La regla adoptada no cambia (la decidió el simulador). El preregistro 1.6
     tampoco cambia. La prueba de humo no contaba.
   - **Lo que se gana:** en el sistema real hay menos operaciones y menos IRPF, y la regla es exactamente la
     validada.
   - **Declarado:** decidir cada día bajaría antes en una caída rápida, pero no está validado y en el control
     costó más.

## 10. Respuesta a las debilidades de la puerta (decisiones del titular, 2026-12-03)

1. **Sobreajuste de la parte histórica de la elección (proxy del 23 %):** se calcula en la auditoría de la puerta un
   margen de seguridad calibrado, el que baja la tasa de fallo fuera de muestra al 5 % con las mismas particiones.
   Cualquier nueva evaluación del 1.3 por los disparadores de vigencia exigirá «caída ≤ límite − margen» dentro de
   muestra. La mezcla vigente no cambia: su peor caída por bloque es 0,116, frente a un límite con margen de 0,195.
2. **La tabla S solo conoce el pasado: opción A, hito 1.5c** (`config/preregistro_1_5c.yaml`). S pasa a ser el p95
   del peor caso en 36 meses sobre 500 historias remuestreadas por bloques de 12-24 meses.
   - Decide un estrés de diversificación fallida: bonos y oro caen con la bolsa, y las tablas de las dos reglas se
     calculan con la historia real, así que ninguna conoce ese régimen. Se adopta con McNemar.
   - Además tiene que cumplir:
     - no empeorar el caso normal ni la validación cruzada;
     - coste mediano ≤ 0,53 % y coste condicionado p10 ≥ −3 %;
     - encierro: p90 de meses fuera de la mezcla como mucho 6 más que la v4;
     - crisis: ninguna peor.
   - Comprobación de diseño previa, que solo mira la tabla: S0 robusta 0,171 < 0,25, así que la regla es viable.
     Empezaría a reducir con una caída del 9,6 % y no del 15,2 %.
   - Si se adopta, se repite la integración.
3. **Encierro en liquidez: se acepta.** Medir desde un máximo de 36 meses, o reiniciarlo, debilitaría el −25 %
   (permitiría caídas encadenadas por encima del 40 % desde el máximo real). El coste es pequeño y se vigila.
4. **DSR de la Fase 2: N efectivo con el método congelado.** Agrupación de `overfit.effective_trials`, con sus
   parámetros de hoy, fijados en un preregistro antes de la Fase 2. El N bruto se publica siempre como información.

### Resultados (2026-12-03)

- **Margen calibrado** (`gate.calibrated_margin`, en `scripts/puerta_fase1.py`): el menor margen extra dentro de
  muestra que deja el fallo fuera de muestra del proxy en el 5 % o menos.
  - Prudente: 0,030. Moderado: 0,015. Dinámico: 0,035.
  - En el moderado, una nueva evaluación del 1.3 exigiría una peor caída por bloque ≤ 0,180, en lugar de ≤ 0,195.
    La mezcla vigente tiene 0,116.
  - Está calibrado con la misma historia, así que es una protección para el futuro, no evidencia independiente.
- **1.5c, ejecución que cuenta** (`docs/calidad/2026-12-03_robusta.md`): **no se adopta.**
  - Cumple seis de las ocho condiciones. En el estrés de diversificación fallida, la v4 supera el −25 % en el
    4,4 % / 6,5 % de las trayectorias y la robusta en el 0,19 % / 0,09 %; McNemar: 418 salvadas, 0 perdidas.
  - Falla el encierro: p90 de 22 a 35 meses en bloques de 36, cuando el máximo eran 6 meses más.
  - Falla la crisis de 2000-03: −12,6 % → −12,9 %, cuando el máximo era 0,1 puntos.
  - **Decisión del titular: se mantiene la v4.** El riesgo con diversificación fallida queda declarado y se vigila
    con la correlación entre bonos y acciones. No se ajustan umbrales después de ver los resultados.
  - Propuesta para la Fase 2, sin decidir: una versión que vuelva antes a la mezcla y no venda en caídas cortas. Sería
    un ensayo nuevo diseñado con estos datos ya vistos, y eso se declarará.
