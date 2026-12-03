# Puerta de la Fase 1 — informe (hito 1.6) — 2026-12-03

Plan: `docs/plan_hito_1_6.md` (revisión 2, aprobada). Sistema congelado: `config/sistema_fase1.yaml`.
Auditorías: `scripts/puerta_fase1.py`. Integración: `docs/calidad/2026-12-03_integracion.md`. Tabla S robusta (1.5c): `docs/calidad/2026-12-03_robusta.md`.

## 1. Veredicto por condición

| # | Condición | Veredicto | Evidencia |
|---|---|---|---|
| 1 | Asignación elegida con la regla preregistrada antes de ver resultados | Cumple | Preregistro del 1.3 en git antes de su primer ensayo; la revisión 3 (regla de reserva) se declaró como cambio posterior y cuenta como ensayo 304 |
| 2 | −25 % fuera de muestra: mitades cruzadas | Cumple con desviación declarada | Falla una de las dos comprobaciones cruzadas (mitad B); la regla preregistrada tomó la mezcla más prudente |
| 3 | −25 % del sistema completo (crisis, sintético, probabilidad, sensibilidades) | Cumple | Integración: reproducción idéntica del 1.5b v4; peor probabilidad 0,02 %; peor crisis real −14,9 %; sintético −21,7 %; ninguna sensibilidad rompe el límite (la peor, 3,04 %); 75 arranques del motor con peor caída −13,6 %; control simulador-motor 0,09 pp (tolerancia 0,25) |
| 4 | Frente a las alternativas simples | Gana por eliminación | Ninguna alternativa simple cumple las crisis reales y la probabilidad; no se puede decir que las «supere» |
| 5 | Modelo de riesgo validado (Kupiec, Christoffersen) | Cumple con desviación declarada | 1.5a: elegido E (FHS-GJR-GARCH); muestra desde 2014-02 (calentamiento del GARCH), no desde 2010 |
| 6 | Registro completo; familias declaradas antes del primer ensayo | Cumple | Auditoría (`scripts/puerta_fase1.py`): 6 familias y 433 ensayos; MLflow coincide con el registro; ningún borrador ni ningún ensayo anterior a su familia; los 6 preregistros, subidos antes del primero de sus ensayos |
| 7 | DSR y PBO de la configuración elegida frente a §7.5 | Cumple con el N efectivo (decisión del titular); en el límite con el bruto | DSR de la elegida 0,949 con N bruto 295 (umbral 0,95) y 0,986 con N efectivo 11. PBO por Sharpe 0,28 (no mide la decisión del 1.3); proxy histórico de la regla del 1.3: 23 % en el moderado; margen calibrado al 5 %: 0,015 (moderado), que exigiría ≤ 0,180 en nuevas evaluaciones (la mezcla tiene 0,116) |
| 8 | ETFs frente a fondos traspasables (decisión 6) | Propuesta: ETFs | Sin fondo traspasable de oro físico; plataformas de fondos sin API (incumple la autonomía); ahorro máximo de los fondos ≈ 1 % en 10 años |
| 9 | D1 fuera de la fase | Pendiente de aprobación del titular | plan_fase1 §5 |
| 10 | Decisiones abiertas | Pendientes | 5 (tendencia), 7 (divisa), 8 (benchmark, obligatoria antes de la Fase 2) |

## 2. Lo que se corrigió durante la puerta

1. La regla del 1.5b (revisión 4) llevaba el oro al 21 % y la liquidez al 100 %. El oro se corrigió con
   topes por clase (preregistro v4, revalidada). La liquidez la autorizó el titular en emergencia.
2. Los escalones de liquidez eran inalcanzables con el tope mensual: escalera en octavos (preregistro v3).
3. El motor diario decidía cada día y la regla validada decide cada mes: corregido. El control de
   implementación pasa ahora (0,09 pp frente a 0,25).
4. El contador de ensayos habría infravalorado la versión 4: los nombres llevan ahora la versión.
5. La PBO publicada en el 1.3 medía una selección por Sharpe que no se usó.
6. Revisión independiente del código (agente sin contexto): ningún fallo que invalide resultados; los hallazgos
   menores se corrigieron o se declararon.

## 3. Lo que sigue siendo débil (no se maquilla)

- La parte histórica de la elección sobreajusta: proxy del 23 % en el moderado. La mezcla adoptada se salva por
  las restricciones simuladas, que la llevaron al mínimo de la banda.
- **Riesgo conocido y aceptado por el titular (1.5c): si falla la diversificación** (bonos y oro caen con la
  bolsa, como en 2022 o los setenta), la regla v4 supera el −25 % en el 4,4 % (bloques 12-24) y el 6,5 %
  (bloques 36) de las trayectorias. El segundo valor incumple el umbral del 5 %. La tabla robusta lo bajaba al
  0,1-0,2 %, pero no se adoptó: alarga el encierro (p90 de 22 a 35 meses en bloques de 36) y empeora 2000-03
  en 0,3 pp, dos condiciones preregistradas. El titular decidió mantener la v4 y vigilar con la alerta de
  correlación entre bonos y acciones. Propuesta para la Fase 2, sin decidir: una versión que vuelva antes a la
  mezcla y no venda en caídas cortas. Sería un ensayo nuevo, con datos ya vistos.
- Encierro en liquidez tras una caída profunda: p90 de 35 meses y máximo de 102 en las simulaciones.
- Cuatro de las cinco condiciones de adopción del 1.5b usan la tabla S dentro de muestra; la validación
  cruzada es la evidencia fuera de muestra.
- No hay datos sin mirar: la prueba fuera de muestra de verdad será el paper trading.
- La caída se mide sobre la cartera de referencia, no sobre la real (la Fase 2 tiene que medir la real).

## 4. Opinión crítica sobre lo que viene

- **Lo validado es una cartera diversificada fija con un freno de emergencia, no una ventaja sobre el mercado.**
  Es robusta y conocida, y eso es bueno. La mezcla gana a las alternativas simples porque es la única que cumple
  los límites, no porque rinda más.
- **La historia de 1972-2026 se ha usado ya muchas veces**: la regla va por la v4, más el 1.5c. Más iteraciones
  sobre ella restan. La regla queda quieta salvo por los disparadores de vigencia o datos nuevos. La prueba fuera
  de muestra de verdad es el paper trading.
- **Con el capital actual, el patrimonio a 5 años lo deciden las aportaciones.** Lo que más importa es lo
  operativo: costes, constancia, fiscalidad y no anular el sistema en una caída.
- **Prioridad propuesta antes de investigar más: la parte operativa**, que es justo la Fase 2 de `docs/diseno.md`
  §12: Risk Engine con veto, rebalanceo por bandas, guardarraíles, verificador previo a cada operación, kill switch
  y conexión con IBKR en paper. Hay que añadir la caída medida sobre la cartera real y el IRPF con FIFO.
- **La selección de acciones es la Fase 6**, no la 2. Se planteará como una pregunta que puede salir negativa:
  ¿elegir valores gana a EUNL después de costes reales con el capital de entonces? El benchmark y el número de
  ensayos se fijan antes de empezar. (Corregido el 2026-12-03: una versión anterior de este informe la llamaba
  Fase 2.)

## 5. Decisiones del titular para cerrar la Fase 1

1. Aprobar el cierre de la Fase 1 con las desviaciones declaradas, o volver a un hito concreto.
2. Decisión 6: ETFs en IBKR (recomendado) o la simulación completa de fondos.
3. D1 fuera de la Fase 1.
4. Decisiones 5, 7 y 8: cerrar con la propuesta o aplazar. La 8 (benchmark) es obligatoria antes de la Fase 2.

Ya decidido por el titular el 2026-12-03:
- Se acepta el encierro en liquidez.
- DSR de la Fase 2 con el N efectivo y el método congelado (se publica el bruto).
- Margen de seguridad calibrado para nuevas evaluaciones del 1.3.
- Se mantiene la regla v4 tras el 1.5c.

## 6. Decisión del titular (2026-12-03): FASE 1 CERRADA

Aprobados, con las propuestas recomendadas:
1. Cierre de la Fase 1 con las desviaciones declaradas.
2. Decisión 6: ETFs en IBKR.
3. D1 fuera de la Fase 1.
4. Decisiones 5, 7 y 8:
   - tendencia, aplazada a la Fase 2;
   - divisa sin cubrir (bonos en euros);
   - benchmark: la mezcla fija sin regla y neta para la cartera, y EUNL para la renta variable.

Sistema vigente: `config/sistema_fase1.yaml` (mezcla 30/35/15/20, decisión 10, regla de supervivencia v4).
Pendiente antes de dinero real: comprobar en IBKR el KID español de EUNL, SXRP, 8PSG, XEON y LYXIB.
