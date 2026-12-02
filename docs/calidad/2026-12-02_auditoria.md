# Auditoría de la Fase 0 (2026-12-02)

Seis revisores independientes revisaron cada uno un bloque, con scripts de reproducción y consultas de solo
lectura. Cada hallazgo confirmado se reprodujo antes de corregirlo, y cada corrección lleva un test de regresión.
Commits: 4285b7e y los siguientes.

Estado: **corregido** (con test) · **documentado** (corregida la afirmación o el aviso, sin cambiar el
cálculo) · **pendiente** (con la fase en la que hace falta).

## Lo que invalidaba la puerta tal como se declaró

| Condición de la puerta | Problema | Estado |
|---|---|---|
| 100 % de variables con test de no-lookahead | El test de la tendencia era vacío: comparaba `{}` con `{}` porque los datos sintéticos no tenían tipos de interés. El de paridad de riesgo solo detectaba fugas de más de unos 23 días. Los estimadores del spread no tenían ningún test efectivo | **Corregido**: todos los días hasta T, con el control de que el envenenamiento sí cambia decisiones posteriores; test directo de los estimadores; invariancia con costes reales |
| El motor reproduce un cálculo independiente | El independiente compartía reglas y lector de datos con el motor, y el criterio de CAGR no detectaba ni un día de lookahead ni cinco sesiones de retraso | **Corregido**: reescrito sin código compartido. Pesos idénticos en las 589 decisiones, diferencia anual de 0,19 pp como máximo y tests con errores sembrados |
| Todo ensayo en MLflow desde el primer día | Las reconciliaciones de los hitos 0.6 y 0.7 nunca se registraron. Los runs del 0.8 llevaban el `git_sha` del commit anterior al código que se ejecutó. No hay contador de intentos ni Deflated Sharpe | **Corregido en el hito 0.9**: `run_backtest` exige un registro (`MlflowTracker`) o una excusa explícita (`SinRegistro`, prohibida en `src/` por test). Registro de ensayos en PostgreSQL que solo admite altas, contador por familia preregistrada, coherencia con MLflow contando borrados, Deflated Sharpe y PBO. Los runs originales de los hitos 0.6 y 0.7 no se pueden recuperar; sus reconciliaciones se repitieron con registro (familia `validacion_motor`): 33/33 casos a mano y −0,017 pp frente a vectorbt |

## Corregido

**Backtester**
- Una orden pendiente no se reescalaba si el día de ejecución había un split. Ejemplo: un contrasplit 1:10 vendía toda la posición.
- Al ejecutar no se respetaban la liquidez mínima, la reserva del IRPF ni la liquidez apartada. Ejemplo: quedaba un 4 % de liquidez con un mínimo del 20 %.
- La venta forzosa para pagar el IRPF hacía una sola orden y solo el día del pago. Resultado: 132 días con liquidez negativa.
- Con un peso máximo por debajo del 100 % y una orden por aportación, nunca se invertía (12 vetos de 12).
- La reserva del IRPF de enero a junio se calculaba sin haber liquidado antes el año anterior.
- Se acumulaban órdenes vivas del mismo instrumento.
- EONIA y €STR se solapaban en el mismo día y uno de los dos se elegía de forma arbitraria.
- El spread empezaba sin historia previa.

**Variables**
- Se usaban filas en cuarentena. Ejemplo: volatilidad 0 en lugar de abstenerse.
- No había abstención con precios caducados. Ejemplo: Banco Popular un año después de su resolución.
- Faltaba el ajuste por scrip (unos 3 pp en Santander 2020).
- Se usaban datos `pit_aproximado` como si fueran point-in-time.

**Empalmes**
- El cupón cero ignoraba el rodamiento por la curva: −0,3 pp al año a 2 años y −0,8 pp a 5 años.
- Se daba por cerrado un mes sin dato a fin de mes.
- Contaba como completo el mes en que empieza un hueco de precios: 6 meses de SXRP.
- Las distribuciones se sumaban sin convertir la divisa (GBP sobre GBX).
- Un split y un scrip el mismo día se sobrescribían en lugar de multiplicarse.
- Se tomaban como reales años de ETF de distribución sin distribuciones registradas (IBGS 2007-2012: entre −1 y −4,6 pp al año).
- La liquidez incluía el mes en curso.

**Informe 0.8**
- La rotación no contaba la liquidez y sí contaba la compra inicial.
- La tabla "sin periodos empalmados" tenía 29 meses empalmados de bonos.
- Notas contradictorias con el código: ejecución al último precio válido y TWR independiente de la política de dividendos.

**Efecto en las cifras**
- Historia larga: entre 0,2 y 0,5 pp más de CAGR por los bonos.
- Validación del motor: sin cambios.
- Comprobaciones de comportamiento: todas siguen cumpliéndose.

## Documentado (sin cambiar el cálculo)

- La historia larga no es point-in-time: French, AQR y Shiller están en su versión actual, con fechas de publicación imputadas. No debe usarse para elegir parámetros.
- Antes de 1999 el tipo de cambio es una media mensual, lo que aplana la volatilidad de la renta variable y del oro en EUR.
- En el caso del titular, comparar costes ×1 y ×2 no mide la sensibilidad a costes, porque cambia la trayectoria.
- Tres de las ocho comprobaciones de comportamiento pasan casi por construcción, y ninguna detecta un lookahead.
- La aclaración "252 sesiones → 365 días" se decidió durante la ejecución.
- Contraste de la renta variable con el índice oficial: sin umbral de aceptación preregistrado y con un desfase de fechas plausible pero no comprobado.
- Con la cartera permanente, cinco sesiones de retraso no cambian la rentabilidad anual. Se detectan por la fecha de ejecución, que es un diagnóstico y no un criterio.

## Pendiente

### Antes de la Fase 1: corregido en el hito 0.9

- **MLflow obligatorio, contador de intentos y Deflated Sharpe**: ver la tabla de arriba.
- **Naturaleza en la ingesta**: los adaptadores emiten `estimacion` para AQR TSMOM y las curvas EA_ALL, EA_AAA y DE_BUND_ZERO. El cargador trata un cambio de naturaleza como corrección. Lo cargado antes se reclasificó con versiones nuevas fechadas el 2026-12-02 (117.507 filas, sin UPDATE).
- **Impacto de mercado**: modelado con la ley de la raíz cuadrada (y = 1, σ diaria con mínimo del 0,5 %). Sin negociado conocido: tramo de spread más caro, sin impacto y con aviso.
- **Historia larga sin costes**: 10 pb por unidad negociada en renta variable y bonos, 20 pb en oro, compra inicial incluida. Resta entre 0,01 y 0,19 pp de CAGR (la tendencia, la que más rota).

### Antes de la Fase 6

Afecta a las acciones, no a los 5 ETFs actuales.
- **Splits de EODHD incoherentes con el precio**: 47 de 503 (por ejemplo, AIS3.LSE invertido, o EBI.MC con precio plano). Hace falta un control en la carga y que un split no excuse un salto.
- **Cambios de ticker** (REE→RED, OHL→OHLA): aparecen como un instrumento duplicado y un falso deslistado, al que se aplica el descuento del 30 %.
- **Moneda de los dividendos en LSE** (GBX/GBP mal etiquetada).
- **Volumen ajustado por split**: el precio no lo está, así que la liquidez queda inflada antes del split.
- **Doble cómputo de scrip y dividendo** el mismo día (18 casos).
- **Control de saltos**: debería hacerse sobre la rentabilidad ajustada; además, la exención por evento es incondicional.
- **Distribuciones en otra divisa** (USD, BRL sobre EUR): ahora el empalme las rechaza con error en vez de sumarlas. Falta la conversión.
- **Supervivencia**: faltan grandes deslistados españoles (Banesto, Altadis, Terra, Iberia, Unión Fenosa…). No hay composición histórica de índices ni control de `launch_date`.
- **Costes fuera de la UE**: stamp duty británico, ITF de Francia e Italia y retención de los ETFs de EE. UU.

### Datos

Importante, sin urgencia de fase.
- **Carga sin lápidas**: un dato retirado por la fuente sigue vivo, y ya hubo DELETE manuales (157 eventos registrados).
- **Rebases de FRED, Eurostat e INE fuera de la ventana de corrección**: hace falta una recarga completa periódica.
- **`quality_issue` sin `known_at`**: los bloqueos antiguos nunca se retiran.
- **Agregados reconstruidos** (EA21) visibles antes de existir.
- **`announce_date` sin límite** (anuncios con 2 años de antelación).
- **Clave de `corporate_action` con `action_type`**, que se deriva del ratio.
- **Carga fuera de orden**: un dato viejo pasaría por corrección.
- **Excepciones no capturadas en `eodhd_job`**.
- **NaN literal** aceptado.
- **Filas con volumen 0 marcadas `ok`** (1,18 M).
- **Reconciliación con vectorbt**: no corre en CI porque no hay base de datos; solo se verifica en local.

## Seguridad

Sin hallazgos. Las claves no aparecen en el historial de git, en los ficheros raw, en los logs, en MLflow ni en la base. `.env` tiene permisos 600 y está ignorado por git.

## Revisión de la puerta de la Fase 0 (tras el hito 0.9)

| Condición (docs/plan_fase0.md §0) | Evidencia | Estado |
|---|---|---|
| 1. Informe de calidad por fuente, con huecos y supuestos | `docs/fuentes/`, `docs/calidad/`, este registro; empalmes documentados en `config/empalmes.yaml` | Cumple |
| 2. 100 % de variables con test de no-lookahead; CI en verde | Tests rehechos en la auditoría y test nuevo del impacto. Suite local con integración: todo en verde | Cumple, si la CI del push sale en verde |
| 3. Reconciliado con vectorbt (< 0,1 pp) y 10 casos a mano | −0,017 pp con datos reales; 33 casos a mano. Repetido y registrado en `validacion_motor` | Cumple |
| 4. Referencias frente a un cálculo independiente; crisis coherentes | Pesos idénticos en 589 decisiones, CAGR ≤ 0,016 pp, anual ≤ 0,19 pp; 8 comprobaciones de comportamiento | Cumple |
| 5. Todo ensayo en MLflow desde el primer día | Desde el hito 0.9 es imposible ejecutar sin registro. Los runs de los hitos 0.6 y 0.7 se perdieron; se repitieron con registro | **Cumple desde ahora, no desde el primer día**: aceptado por el titular |

Pendientes que no bloquean la Fase 1 (asignación entre 5 ETFs): los de la Fase 6 (acciones) y los de datos, listados arriba.

**Decisión del titular (2026-12-02): Fase 0 cerrada**, aceptando el matiz de la condición 5.
