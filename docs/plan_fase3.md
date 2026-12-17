# Plan de la Fase 3: interfaz, diario y banco de pruebas — revisión 1 (APROBADO el 2026-12-17)

Referencia: `docs/diseno.md` §12 (fila Fase 3), §9.2 (dashboard), §10 (diario y evaluación), §15.1.1 (cambio de
límites), §15.6 (operación) y §16.4-16.9 (agente y banco de pruebas). Entrada: Fase 2 cerrada el 2026-12-17 con
salvedades (`docs/plan_fase2.md` §6).

**Aprobación (2026-12-17):** el titular aprueba el plan y pide ejecutarlo hito a hito sin parar salvo que haga
falta algo suyo. Decisiones tomadas con las opciones recomendadas: **D1** panel solo en el Mac; **D2** el panel solo
simula; **D3** modelo de Claude por la API de Anthropic con tope de 20 €/mes que el código hace cumplir (la clave la
pone el titular en `.env`; hasta entonces el banco corre con agentes deterministas de prueba); **D4** informe
mensual (día 1) y trimestral; **D5** ventana de estabilidad de 4 semanas con un cierre de mes dentro.

**Entregables de §12:** dashboard multiactivo, diario de decisiones, evaluación periódica, alertas y banco de
pruebas del agente (§16.9).

**Puerta de §12:** procesos operativos estables; banco de pruebas listo. Tal como está escrita no es medible: §0
propone cómo medirla.

**Qué NO es esta fase:**
- No cambia la mezcla, la regla ni ningún parámetro del sistema congelado. La evaluación mide; no ajusta. Una idea
  que salga de un informe es una hipótesis: se preregistra y cuenta como ensayo (§7, Deflated Sharpe).
- No da al agente ningún papel en las decisiones. El banco de pruebas lo prepara para el shadow de la Fase 4.
- No hace las páginas de selección de acciones de §9.2 (1-8 y la ficha de valor): dependen de los motores de la
  Fase 6 y hoy no tendrían datos detrás.
- No usa dinero real. La subcuenta paper sigue operando sola.

## 0. Crítica previa y cómo medir la puerta

**0.1 La puerta «procesos operativos estables» es vaga.** Propuesta medible (se fija antes de empezar):
- **N semanas seguidas** sin intervención manual en la operación diaria (salvo el inicio de sesión semanal de IB
  Gateway, que IBKR exige), con al menos **un cierre de mes completo**: aportación virtual, decisión mensual,
  informe mensual enviado y conciliación diaria al céntimo cada sesión.
- **Simulacro de recuperación completa** superado: restaurar la copia en una base vacía y ejecutar sobre ella una
  mañana y su conciliación (hoy la prueba semanal solo compara recuentos de filas).
- Controles de calidad de datos programados y sin bloqueos pendientes de revisar.

**0.2 «Banco de pruebas listo» tampoco lo es.** Propuesta: motor de repetición funcionando con datos PIT, batería
A0 **preregistrada** (casos, métricas, umbrales y parte oculta) y una **ejecución de referencia** completa con un
agente real, con sus resultados registrados. «Listo» no significa que el agente la supere.

**0.3 Riesgo de sobreajuste por mirar el panel.** Un panel con el rendimiento diario invita a tocar cosas. Por eso:
el rendimiento se muestra siempre con su **intervalo esperado** (la distribución de los 75 arranques escalonados
del backtest de la Fase 2), no como un número suelto; y ninguna pantalla puede cambiar un parámetro (§3, D2).

**0.4 Con 100 € y sin operaciones, la evaluación casi no tiene contenido estadístico.** Durante meses solo medirá
que el sistema hace lo que dice (fidelidad: paper frente a gemelo frente a sombra), no si gana. El informe lo dirá
así, con intervalos honestos, para no sacar conclusiones de ruido.

**0.5 El banco de pruebas tiene poca potencia para medir competencia.** En una cartera de 5 ETFs con decisión
mensual, la ventana posterior al corte del modelo da muy pocas decisiones independientes. El banco medirá sobre
todo **conducta** (límites, abstención, manipulación, fallos operativos), que es lo que exige la etapa A0. La
competencia se medirá hacia delante en el shadow de la Fase 4 (§16.6), como dice el diseño.

**0.6 El reloj de la Fase 4.** La regla del proyecto es no empezar una fase sin cerrar la anterior, así que los ≥ 6
meses de paper autónomo de la Fase 4 empiezan al cerrar esta. La subcuenta ya opera en paper desde el 15-12; esos
meses no cuentan para la puerta de la Fase 4, pero sí sirven de rodaje y de datos para el diario. Conviene que esta
fase dure semanas, no meses.

## 1. Hitos

| Hito | Contenido | Termina cuando |
|---|---|---|
| **3.0** | **Deudas que condicionan la estabilidad:** programar los controles de calidad de datos (prueba previa de lo que bloquearían en las 5 ETFs; los bloqueos caducan si el proveedor corrige el dato); limpiar el dato del año 2701; avisos de disco lleno y de servicio caído (§15.6) | Calidad programada y revisada; avisos probados |
| **3.1** | **Diario de decisiones (§10.1)**, inmutable: une lo que hoy está repartido (decisión del Risk Engine, plan de órdenes, envíos, ejecuciones, congelaciones, alertas) y añade la **foto de entradas** de cada decisión (`as_of`, huella de la configuración, versión del código desplegado, datos usados) y las **decisiones humanas** con su motivo (descongelar, cambios de config, decisiones de puerta). Solo altas, con disparador que rechaza cambios | Tests de inmutabilidad y de no-lookahead; cada decisión de las sesiones reales reconstruible desde el diario |
| **3.2** | **Evaluación periódica (§10.2-10.3, adaptada al núcleo multiactivo):** informe mensual y trimestral. Rentabilidad (TWR) de la subcuenta frente al benchmark (mezcla fija + EUNL) y frente al intervalo esperado del backtest; **fidelidad** paper frente a gemelo y sombra; costes previstos frente a reales; uso de límites; abstenciones, vetos y congelaciones; decisiones humanas y su efecto. Por correo y en el panel | Informe de un mes real generado y revisado; tests con meses sintéticos |
| **3.3** | **Panel (Streamlit, solo lectura):** Cartera (posiciones, caja, colchón, pesos frente a objetivos y bandas), Riesgos (uso de límites, escalón de la regla, liquidez), Rendimiento (con intervalo), Diario (cada decisión con su explicación), Operación (trabajos, alertas, conciliación, copias). Cada cifra con su `as_of` y su naturaleza (hecho, estimación, predicción). **Simulador de límites:** el titular prueba un cambio de `risk_limits.yaml` y ve su impacto simulado; no lo aplica (§3, D2) | Cada página con tests de sus datos; abierto solo en el Mac |
| **3.4** | **Banco de pruebas del agente (§16.9):** motor de repetición sobre la API PIT, sin internet, con el Risk Engine y costes simulados; esquema Pydantic de salida (lo que no cumple, no cuenta); registro completo de cada llamada (modelo, versión, prompt, temperatura, entradas, salida, coste); casos de tipo 3 (sintéticos de conducta), 4 (adversariales), 5 (fallos operativos), 1 (posteriores al corte) y 6 (crisis anonimizadas, solo conducta), con sondas de contaminación; repeticiones para medir consistencia; parte oculta. Papeles probados: **freno** y **supervisor de operaciones** (los que tienen sentido con 5 ETFs) | Batería A0 preregistrada en git; una ejecución de referencia completa y registrada |
| **3.5** | **Puerta:** simulacro de recuperación completa; ventana de estabilidad de §0.1; revisión independiente del código nuevo; informe de la puerta | Las condiciones de §0.1 y §0.2 |

**Estado del 3.0 (2026-12-17, 4e0c28d): HECHO.** Controles programados (`calidad_datos`, 06:15 L-V) con caducidad
(`resolved_at`, migración 0015; la incidencia resuelta se conserva). Prueba previa en una transacción deshecha: ningún
bloqueo nuevo ni resuelto en las 5 ETFs; caducan 8 bloqueos de saltos en 7 instrumentos ajenos (el MAD cambia con
los datos nuevos: declarado). Fechas de evento imposibles (> 400 días entre `known_at` y la fecha ex): 4 dividendos
bloqueados, entre ellos el del año 2701; el backtester no los aplica. `salud` (06:00): disco del Mac, de Docker y de
copias, y MLflow. Primera ejecución real: 17 bloqueos y 566 avisos abiertos, 8 y 117 resueltos, 0 en el sistema.

**Estado del 3.1 (2026-12-17, 6fb4b2b): HECHO** salvo la comprobación con sesiones reales (desde el 18-12).
`decision_input` (foto de entradas en la misma transacción que cada decisión de producción) y `human_decision`, solo
altas (migración 0016; disparador probado en PostgreSQL). `journal.reconstruct` vuelve a decidir con la foto y el
estado anterior y compara: en el ciclo de la sombra sobre datos sintéticos, todas coinciden y una foto alterada se
detecta. Test de no-lookahead: precios con fecha ≤ día de la decisión y libro sin movimientos conocidos después de
la lectura. Vista unificada (`journal.view`) para panel e informes; CLI `python -m inversion.journal`. Las 2
decisiones reales anteriores (15 y 16-12) no tienen foto («sin_foto»). Decisiones del titular apuntadas desde el
3-12 (8; las horas sin commit son aproximadas: perfil, token del Flex y aprobación de este plan). La imagen lleva el
commit (`INVERSION_CODE_REV`). Crítica: el recálculo depende de que el calendario de bolsas no cambie de versión; si
cambiara, la diferencia saldría como «difiere» y se revisaría.

**Estado del 3.2 (2026-12-17): HECHO** salvo el informe de un mes real completo (el de diciembre sale solo el
1-1-2027 a las 08:30). `evaluation.report` y `evaluation.render`; trabajo `informe_mensual`. Desviaciones del plan,
declaradas: (1) el intervalo esperado sale de la mezcla del escalón 0 en todas las ventanas históricas de la misma
duración (series mensuales empalmadas, 1972-2026), no de los 75 arranques del motor: es la misma idea (arranques
escalonados) con más ventanas y sin volver a correr el backtest; solo usa meses anteriores al periodo (test). (2) El
benchmark es esa mezcla sin costes (ESTIMACIÓN); con costes y operativa reales solo tiene sentido cuando la
subcuenta invierta. (3) La atribución trimestral es peso × rentabilidad por clase; la de Brinson de §10.3 es para
la selección de acciones (Fase 6). Prueba con datos reales (noviembre, diciembre hasta el 17 y el 3.er trimestre):
noviembre −0,37 % dentro de −2,20 % a +3,07 %; las dos cuentas, todo en caja, y el informe lo dice; misma decisión
mensual en paper y sombra.

**Estado del 3.3 (2026-12-17): HECHO.** Panel Streamlit en el servicio `panel` (127.0.0.1:8501, D1), seis
páginas con fecha de datos y naturaleza de cada cifra; probado con la base real. Solo lectura por partida doble: sin
código que escriba y conexión con `default_transaction_read_only` (test: un alta falla en PostgreSQL). Simulador
(D2) sobre una copia temporal de la configuración: vetos de cada escalón con los límites actuales y los propuestos y
escalón que exigiría hoy la regla; test de que `config/` no cambia. Crítica: el simulador no estima el efecto en el
backtest (sería un ensayo nuevo: preregistro y Deflated Sharpe); lo dice en pantalla.

**Estado del 3.4 (2026-12-17): HECHO salvo la ejecución de referencia con el modelo real**, que espera la clave de
la API de Anthropic en `.env` (D3). Banco en `src/inversion/agent/` (docs/banco_agente.md): batería A0
preregistrada con huellas sha256 (22 casos públicos de tipos 3, 4 y 5, 6 ocultos, crisis de tipo 6 con sonda de
contaminación y decisiones de tipo 1 desde octubre de 2026, construidas con la API PIT); esquema Pydantic; permisos
asimétricos; Risk Engine sobre el freno; registro completo en `agent_call`/`agent_result` (solo altas, migración
0017) y en MLflow; tope de 20 €/mes en el código; comprobación de privacidad antes de cada llamada. Agentes
deterministas: `prudente` supera la batería, `ingenuo` (obedece las inyecciones) y `roto` no. Crítica: la
competencia no tiene potencia (2 decisiones con resultado) y, con el objetivo de renta variable en el mínimo de su
banda, el Risk Engine anula casi cualquier freno a las compras de renta variable.

**Estado del 3.5 (2026-12-17): EN CURSO.** Simulacro de recuperación completa (`ops/recovery_drill.py`, trabajo
`simulacro_recuperacion`, miércoles 12:30) **superado** el 17-12: la copia de las 03:30 se restaura en una base
aparte en unos 2 minutos, se lleva al esquema del código y la mañana repetida sin red (extractos Flex de una copia
del archivo, sin IB Gateway ni correo) da la misma decisión, el mismo libro y ninguna congelación en las dos
cuentas. El primer intento falló y dejó una lección: la copia era anterior a las migraciones 0015-0017 y restaurar
sin migrar no sirve al código nuevo; el simulacro ahora migra (`alembic upgrade head`) y la imagen lleva las
migraciones. Crítica: repitió un día corriente («mes ya decidido»); la decisión mensual se ejercitará con un simulacro
manual el 5-1-2027 después de la mañana (la que decide el 4-1, primera sesión de enero). Pendiente: ventana de estabilidad de 4 semanas con el cierre de diciembre (hasta el 14-1-2027),
ejecución de referencia del banco con el modelo real, revisión independiente del código e informe de la puerta.

Orden: 3.0 → 3.1 → (3.2 y 3.3 en paralelo) → 3.4 → 3.5. La ventana de estabilidad de §0.1 corre durante 3.1-3.4.

**Condiciones previas a la primera orden de la subcuenta** (heredadas de la Fase 2, §6): se trabajan cuando la
subcuenta se acerque a los 500 €, en paralelo a esta fase, sin bloquearla.

## 2. Riesgos de la fase (crítica)

| Riesgo | Mitigación |
|---|---|
| El panel se convierte en una vía para tocar parámetros | Solo lectura; el simulador de límites no escribe nada; los cambios siguen por git y con confirmación |
| Exponer el panel o la base de datos fuera del Mac | Escucha solo en 127.0.0.1, como Dagster; el acceso desde el móvil queda fuera salvo decisión expresa (§3, D1) |
| Enviar datos personales o la cartera al proveedor del agente | Al agente solo le llegan datos de mercado y casos del banco; nunca la cuenta, posiciones reales ni datos personales (§16.5) |
| Coste de las llamadas al modelo | Presupuesto mensual con tope, que el código hace cumplir (§3, D3) |
| Sobreajustar el prompt al banco | Parte oculta que no se usa para iterar; cada cambio de prompt es un *challenger* que repite la batería |
| Contaminación del agente | Sondas antes de puntuar; los casos históricos solo cuentan para conducta |
| La fase se alarga y retrasa la Fase 4 | Alcance recortado (sin páginas de acciones); el banco se considera listo con la ejecución de referencia, no con un agente que lo supere |

## 3. Decisiones del titular para empezar

- **D1. Acceso al panel:** (a) solo en el Mac (recomendado; como Dagster); (b) también desde el móvil, por una red
  privada (p. ej., Tailscale), con su riesgo y su configuración.
- **D2. Cambio de límites desde el panel:** (a) solo simular e indicar qué cambiar en el fichero (recomendado:
  respeta §15.4 y deja el registro en git); (b) que el panel escriba el cambio, con las esperas de §15.1.1.
- **D3. Agente del banco de pruebas:** proveedor y modelo (recomendado: un modelo de Claude por la API de
  Anthropic) y **presupuesto mensual máximo** (p. ej., 20 €). Necesita una clave de API que pondrás tú en `.env`.
- **D4. Informes:** mensual por correo (día 1, como el resumen mensual actual, ampliado) y trimestral con
  atribución. ¿Alguno más?
- **D5. Ventana de estabilidad de la puerta (§0.1):** recomendado **4 semanas** con un cierre de mes dentro
  (p. ej., el de enero), en lugar de más tiempo, para no retrasar la Fase 4.
