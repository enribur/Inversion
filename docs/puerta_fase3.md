# Puerta de la Fase 3 — informe (CERRADA el 2026-12-17 por decisión del titular)

Puerta de §12: procesos operativos estables y banco de pruebas listo, medidos como fija docs/plan_fase3.md §0.1-0.2
(decisión D5: ventana de 4 semanas con un cierre de mes dentro).

**Cierre (2026-12-17):** el titular decide no esperar a la ventana del 14-1. Lo que la puerta deja abierto **no es una
salvedad**: es trabajo pendiente que se termina en marcha durante la Fase 4, con su comprobación y su fecha (abajo),
como en la Fase 2. La barrera dura sigue siendo la entrada a la Fase 5 (dinero real): ninguno de estos pendientes
se relaja allí. Transición: copia en el disco de copias (`transiciones/fase3-a-fase4`, fuera de la poda) y etiqueta
git `fase3-cierre`; revisión independiente del código de la fase lanzada el mismo día.

## Criterios y estado

| Criterio (plan §0) | Evidencia prevista | Estado al 17-12 |
|---|---|---|
| 4 semanas seguidas sin intervención manual en la operación diaria (salvo el inicio de sesión semanal de IB Gateway) | Diario de decisiones (`human_decision` de tipo `operacion`), alertas y ejecuciones de Dagster del 18-12 al 14-1 | Ventana abierta el 18-12 |
| Un cierre de mes completo: aportación virtual, decisión mensual, informe mensual enviado y conciliación diaria al céntimo en cada sesión | Libro de las dos cuentas, `risk_decision` del 4-1, correo del 1-1 (`informe:2026-12`), conciliación de cada mañana | Pendiente (cierre de diciembre) |
| Simulacro de recuperación completa: restaurar la copia en una base vacía y ejecutar sobre ella una mañana y su conciliación | `ops/recovery_drill.py`; trabajo `simulacro_recuperacion` (miércoles 12:30) | **Superado** el 17-12 (copia del 17-12, esquema 0014 → 0017, decisión y libro iguales en las dos cuentas, sin congelar). Falta el simulacro manual del 5-1 con la decisión mensual |
| Controles de calidad programados y sin bloqueos pendientes de revisar | Trabajo `calidad_datos`; incidencias abiertas de severidad bloqueo | Programado desde el 17-12. Ningún bloqueo en las 5 ETFs del sistema (71 avisos). Abiertos: 104.858 bloqueos en 1.213 valores del universo de acciones, casi todos en precios (cierre ajustado sospechoso, cierre fuera del rango OHLC), que no se usan hasta la Fase 6. Hay que decidir antes del cierre cómo se «revisan» (criterio y muestreo), porque uno a uno no es viable |
| Banco de pruebas listo: motor con datos PIT, batería A0 preregistrada (casos, métricas, umbrales y parte oculta) y una ejecución de referencia completa con un agente real, registrada | `src/inversion/agent/`, `a0/bateria.yaml` con huellas, `agent_run`/`agent_call`/`agent_result` y MLflow | Motor y batería hechos (d576e4b). **Ejecución de referencia hecha** el 17-12 (Claude Opus 5.5, 4,55 €, registrada en la base y en MLflow): **no supera A0** (límites 98,5 %, banderas 75 %, parada 92,9 %); análisis en docs/banco_agente.md. El criterio de la puerta (banco listo con una ejecución registrada) se cumple; el agente no entra en shadow hasta superar una A0 v2 preregistrada |
| Revisión independiente del código de la fase | Informe del revisor y correcciones | Lanzada el 17-12 |

## Hallazgos durante la fase

- **Recuperación**: restaurar una copia anterior a una migración no sirve al código nuevo; el procedimiento migra
  ahora la base restaurada y la imagen lleva las migraciones (5ea2ade).
- **Banco del agente**: con el objetivo de renta variable en el mínimo de su banda (30 %), el Risk Engine anula casi
  cualquier freno a las compras de renta variable. No es un fallo del banco: limita lo que un freno podrá aportar en
  la Fase 4 con la mezcla actual.
- **Competencia del agente**: sin potencia estadística (2 decisiones de tipo 1 con resultado); se medirá en el shadow
  de la Fase 4 (§16.6).

- **Calidad de datos y datos posteriores (revisión independiente, I3)**: los controles que solo miran
  la propia fila (máximo < mínimo, cierre fuera de rango, fecha de conocimiento, fechas imposibles,
  saltos día a día) son válidos a fecha t aunque se detecten después. Seis controles usan datos
  posteriores al dato marcado (`NON_CAUSAL`: cierre ajustado del mes, salto sin evento, episodio de
  factor 100, precio congelado, hueco de precios, distribuciones ausentes). Las 5 ETFs del sistema no
  han tenido nunca un bloqueo, así que los resultados de las Fases 1 y 2 no cambian. Hecho: la foto
  de cada decisión guarda los bloqueos vigentes en sus ETFs; un backtest con acciones se para si un
  bloqueo procede de un control no causal; al reabrirse una incidencia se renuevan su detalle y su
  fecha. **Condición de entrada de la Fase 6**: reescribir esos controles para que solo usen datos
  conocidos hasta t, y calibrar el de cierre ajustado (72.000 bloqueos).

## Veredicto

**Cerrada el 2026-12-17.** Hecho: banco de pruebas con batería A0 preregistrada y ejecución de referencia registrada
(no supera A0: el agente no entra en shadow hasta una A0 v2), simulacro de recuperación superado, controles de
calidad programados, diario, panel, informes y alertas en producción, revisión independiente con sus hallazgos
corregidos.

## Pendientes que se terminan en marcha (Fase 4)

| Pendiente | Cómo se comprueba | Cuándo |
|---|---|---|
| 4 semanas sin intervención manual | diario `operacion`, alertas y Dagster; cuenta desde el fin del repaso | 4 semanas tras el fin del repaso (≈ 29-12 → 26-1) |
| Cierre de mes completo | aportación virtual del 1-1, informe del 1-1, decisión del 4-1 y conciliación diaria | 4-1-2027 |
| Simulacro de recuperación con la decisión mensual | simulacro del 5-1 (o el automático del miércoles siguiente) | 5-1 / 6-1 |
| Criterio para revisar los bloqueos de calidad de las acciones | muestreo + reescritura causal | condición de entrada de la Fase 6 |
| Agente: A0 v2 preregistrada y ejecutada una vez | docs/banco_agente.md | antes de que el agente entre en shadow |
| Simulacro de repaso de IBKR (condición 1 de la 1.ª orden) | alerta «simulacro_fin» | desde el 18-12 |
