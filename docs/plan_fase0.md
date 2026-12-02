# Plan de la Fase 0 — Fundamentos de datos multiactivo y validación

Estado: **aprobado por el titular (2026-12-01)**. En ejecución.
Referencia: `docs/diseno.md` (§5 datos, §6.4 costes, §7 validación, §11 implementación, §12 fases, §18 asignación de activos).

Contexto: tras reordenar las fases, el sistema empieza por un **núcleo multiactivo** (renta variable indexada,
bonos, bonos ligados a la inflación, oro, liquidez remunerada y seguimiento de tendencia, con ETFs/ETCs/fondos
UCITS). La selección de acciones llega en la Fase 6 (`docs/plan_seleccion_acciones_borrador.md`). Todo lo que se
construye aquí (esquema bitemporal, API PIT, calidad, tests de no-lookahead, backtester) es la base común de
todas las fases posteriores.

## 0. Objetivo y puerta de salida

**Estado: cerrada el 2026-12-02** (revisión de la puerta en `docs/calidad/2026-12-02_auditoria.md`).

Disponer de datos point-in-time fiables de las clases de activo, una API PIT única, controles de calidad, tests
de no-lookahead y un backtester event-driven multiactivo con costes y fiscalidad española, validado con
estrategias de referencia conocidas.

**Puerta de salida** (todas obligatorias):
1. Informe de calidad por fuente, con huecos y supuestos documentados (sobre todo los empalmes índice → ETF).
2. 100 % de las variables con test de no-lookahead en verde; CI en verde.
3. Backtester reconciliado con vectorbt (diferencia de CAGR < 0,1 pp/año en la misma estrategia sin costes) y con 10 casos sintéticos calculados a mano.
4. Las estrategias de referencia (§7) reproducen, dentro de una tolerancia, resultados calculados de forma independiente a partir de los índices oficiales, y su comportamiento en las crisis es coherente con lo conocido.
5. Todo ensayo registrado en MLflow desde el primer día.

---

## 1. Estructura del repositorio

```
Inversion/
├── CLAUDE.md · README.md · pyproject.toml · uv.lock
├── docker-compose.yml            # postgres+timescaledb, mlflow, dagster (imágenes arm64 para el Mac mini)
├── .env.example                  # nombres de variables, sin valores
├── config/
│   ├── base.yaml                 # rutas, zonas horarias, calendarios
│   ├── providers.yaml            # proveedor activo por tipo de dato
│   ├── instruments.yaml          # instrumentos aprobados por clase de activo (ISIN, tipo, domicilio, UCITS)
│   ├── costs.yaml                # comisiones IBKR, spreads, FX
│   ├── tax.yaml                  # tramos del ahorro por año, FIFO, regla de los dos meses, traspasos
│   └── risk_limits.yaml          # límites exteriores del titular (solo lectura para el runtime)
├── docs/  (diseno.md, plan_fase0.md, plan_seleccion_acciones_borrador.md, adr/, calidad/)
├── src/inversion/
│   ├── core/                     # tipos, enums (Naturaleza, ClaseActivo...), config Pydantic, logging
│   ├── calendar/                 # calendarios de mercado y de valoración de fondos
│   ├── db/                       # modelos, migraciones (Alembic)
│   ├── raw/                      # almacén raw inmutable (Parquet + hash + manifiesto)
│   ├── providers/                # interfaces + adaptadores
│   │   ├── base.py
│   │   ├── eodhd/ ecb/ fred/ eurostat/ ine/ tesoro/ aqr/ french/ jst/ wgc/ shiller/
│   ├── ingest/                   # normalización raw → bitemporal, empalmes índice → instrumento
│   ├── quality/                  # Pandera, reglas, cuarentena, informes
│   ├── pit/                      # API point-in-time (único acceso para modelos y backtester)
│   ├── features/                 # registro de variables con inputs declarados
│   ├── backtest/
│   │   ├── engine/ broker_sim/ costs/ tax/ accounting/ metrics/ vbt_bridge/
│   ├── strategies/reference/     # 60/40, paridad de riesgo, tendencia, cartera permanente
│   ├── benchmarks/
│   └── orchestration/            # Dagster
├── tests/ (unit/ integration/ property/ lookahead/ fixtures/)
├── notebooks/                    # solo exploración
└── .github/workflows/ci.yml
```

Los datos con licencia no se suben a git.

---

## 2. Clases de activo e instrumentos de la Fase 0

| Clase | Índice de referencia (historia larga) | Instrumentos candidatos (UCITS, a elegir en la Fase 1) |
|---|---|---|
| Renta variable global | MSCI World / ACWI de rentabilidad total neta en EUR; historia larga con Kenneth French (mercado de EE. UU. desde 1926, internacional desde 1990) y Macrohistory JST (anual desde 1870) | ETFs de acumulación domiciliados en Irlanda o fondos indexados |
| Renta variable España | IBEX 35 con dividendos | ETF o fondo sobre el IBEX (la banda de España se aplica también aquí) |
| Bonos de gobierno zona euro | Índices de bonos soberanos euro 1-3 y 3-7 años; historia larga reconstruida a partir de rendimientos (BCE, Bundesbank) | ETFs o fondos de bonos soberanos euro |
| Bonos ligados a la inflación | Índices euro ligados a la inflación | ETFs de inflación euro |
| Oro | Precio del oro en EUR (World Gold Council) | ETCs respaldados por oro físico |
| Liquidez remunerada | €STR (antes EONIA), letras del Tesoro | ETFs monetarios, letras |
| Seguimiento de tendencia | Series de AQR Data Library (*Time Series Momentum*, *Century of Factor Premia*) | Fondos o ETFs UCITS de futuros gestionados (si los hay accesibles) |

**Regla de instrumentos**: solo UCITS con KID disponible (PRIIPs), domicilio y política de distribución
registrados, y fecha de lanzamiento conocida. Un instrumento no existe para el backtester antes de su fecha de
lanzamiento (§5).

**Ampliación por los bloques discrecionales del titular (2026-12-02, `docs/diseno.md` §19):**

| Bloque | Datos necesarios en la Fase 0 | Fuente |
|---|---|---|
| Valores españoles | Maestro de valores del Mercado Continuo (con deslistados), precios diarios sin ajustar, dividendos y splits; lista anual de sociedades sujetas al ITF | EODHD (código de bolsa MC); AEAT |
| Criptomonedas | Maestro y precios de ETPs/ETNs de Bitcoin y Ethereum (con datos de respaldo físico del folleto); precio de referencia de BTC y ETH en EUR para el benchmark | EODHD (Xetra, SIX, Euronext); APIs públicas de Coinbase o Kraken |

---

## 3. Esquema de base de datos bitemporal

Convenciones de todas las tablas de hechos: `valid_from`, `valid_to`, `known_at` (UTC), `ingested_at`, `source`,
`source_record_id`, `raw_file_id`, `naturaleza` (hecho / estimacion / prediccion), `quality_flag`. Sin `UPDATE`
de hechos: las correcciones son filas nuevas con un `known_at` posterior. Consulta PIT canónica:
"para cada clave, la fila con el mayor `known_at ≤ as_of`".

| Tabla | Contenido |
|---|---|
| `instrument` | id interno permanente, tipo (ETF, ETC, fondo, índice, letra, acción en la Fase 6), clase de activo |
| `instrument_attribute_history` (bitemporal) | ISIN, ticker por bolsa, nombre, domicilio, UCITS, KID disponible, TER, política de distribución (acumulación o distribución), divisa, cubierto a divisa sí/no, índice replicado, gestora, fecha de lanzamiento, fecha de cierre o fusión |
| `instrument_identifier_map` | identificadores de cada proveedor → id interno, con validez temporal |
| `price_daily` (hypertable) | OHLCV sin ajustar de instrumentos cotizados, divisa, `known_at` = cierre + margen |
| `nav_daily` | valor liquidativo de fondos, con su `known_at` real (normalmente publicado el día hábil siguiente) |
| `index_level_daily` | niveles de índices (precio y rentabilidad total), divisa, fuente |
| `distribution` | dividendos y distribuciones de ETFs (fechas de anuncio, ex y pago), retención aplicable |
| `corporate_action` | splits y fusiones de instrumentos (poco frecuentes en ETFs, pero existen) |
| `yield_curve` | curvas de tipos por plazo (BCE, Tesoro, Bundesbank), con vintages si existen |
| `macro_observation` | inflación (HICP, IPC), crecimiento, etc., con vintages (ALFRED) y fecha de publicación |
| `long_history_series` | series largas de baja frecuencia (Macrohistory JST, Shiller, AQR), con un `known_at` conservador (fecha de publicación de la versión usada) |
| `fx_rate_daily` | fijaciones del BCE |
| `risk_free_rate` | €STR/EONIA diario |
| `splice_rule` | regla de empalme índice → instrumento por clase: periodo, índice, ajustes (TER, diferencia de seguimiento) |
| `ftt_eligibility` | lista anual de sociedades españolas sujetas al ITF: ISIN, año, `valid_from` = 1 de enero, `known_at` = publicación de la AEAT |
| `tax_rule` | tramos del ahorro por año, tratamiento por tipo de instrumento (ETF frente a fondo traspasable), retenciones |
| `raw_file` | manifiesto: proveedor, endpoint, parámetros, fecha, hash SHA-256, licencia |

El esquema se diseña para crecer: las tablas de acciones (fundamentales, deslistados, pertenencia a índices,
lista del ITF) se añaden en la Fase 6 sin cambiar las anteriores.

---

## 4. Ingesta con interfaces intercambiables

| Interfaz | Uso | Implementaciones de la Fase 0 |
|---|---|---|
| `InstrumentProvider` | maestro y atributos de instrumentos | EODHD + `config/instruments.yaml` (datos del KID verificados a mano) |
| `PriceProvider` | precios diarios de instrumentos cotizados | EODHD (IBKR más adelante para contraste) |
| `NavProvider` | valores liquidativos de fondos | EODHD (si cubre el ISIN) o la web de la gestora (verificar condiciones de uso) |
| `IndexLevelProvider` | índices de referencia | EODHD; series académicas para la historia larga |
| `YieldCurveProvider` | curvas | BCE (curvas del área euro), Tesoro Público, Bundesbank |
| `MacroProvider` | inflación y macro con vintages | FRED/ALFRED, Eurostat, INE |
| `FxProvider` | tipos de cambio | BCE |
| `LongHistoryProvider` | series largas | Kenneth French Data Library, AQR Data Library, Macrohistory JST, datos de Shiller, World Gold Council |

Cada adaptador: descarga → raw inmutable con manifiesto → normalización → regla de `known_at` documentada y
testeada → controles de calidad → carga bitemporal. Ingesta incremental e idempotente, con reintentos y límites
de peticiones.

**Empalmes índice → instrumento** (necesarios porque muchos ETFs UCITS solo tienen 10-20 años de historia):
antes del lanzamiento del instrumento se usa el índice, restando su TER y una diferencia de seguimiento
estimada. Los periodos empalmados se marcan (`quality_flag = empalmado`), y los resultados se informan con y sin
ellos.

---

## 5. Controles de calidad

| Nivel | Control | Acción |
|---|---|---|
| Esquema | tipos, rangos, nulos, unicidad de (clave, `known_at`) | Rechazo del lote |
| Temporal | `known_at` no futuro; liquidativos con su retraso real; macro con fecha de publicación | Cuarentena |
| Precios | coherencia OHLC, saltos con \|z\| > 8 sin evento, huecos frente al calendario, precios congelados | Alerta o cuarentena |
| Seguimiento | rentabilidad del instrumento frente a su índice: diferencia de seguimiento y *tracking error* fuera de rango | Alerta |
| Prima/descuento | precio del ETF frente a su valor liquidativo, si se dispone de él | Alerta |
| Curvas | coherencia entre plazos, saltos anómalos | Alerta |
| Empalmes | continuidad en la fecha de empalme; rentabilidades del periodo empalmado frente a las del índice | Informe |
| Reconciliación | segunda fuente para una muestra (p. ej., índice de EODHD frente a datos públicos del proveedor del índice) | Informe |
| Cobertura | % de instrumentos con datos por fecha | Alerta |

Salida: `docs/calidad/<fecha>_<fuente>.md` + tabla `quality_event`. Nada se descarta en silencio.

---

## 6. Test de no-lookahead

Mismos tres niveles que en el diseño, en CI:
1. **Registro de variables**: cada variable declara sus inputs; una variable sin test generado hace fallar CI.
2. **Truncamiento**: la variable calculada con la base completa vía API PIT es idéntica a la calculada con la base truncada a `known_at ≤ as_of`, para fechas aleatorias (hypothesis).
3. **Envenenamiento**: los registros con `known_at > as_of` se sustituyen por valores extremos y la variable en `as_of` no cambia.

**Trampas específicas del multiactivo**:
- Un instrumento no puede elegirse antes de su fecha de lanzamiento, ni después de su cierre o fusión (sesgo de supervivencia de ETFs).
- El universo de instrumentos se elige con criterios aplicados en cada fecha, no "los ETFs que conocemos hoy".
- Los valores liquidativos de fondos se conocen con retraso: una orden sobre un fondo se ejecuta al liquidativo siguiente, nunca al de la fecha de la señal.
- La macro usa el vintage disponible en la fecha (ALFRED); las series anuales largas, con un retraso conservador.
- Señales de tendencia y volatilidad: solo cierres hasta `t`; ejecución a partir de `t+1`.
- Los parámetros de empalme (diferencia de seguimiento) se estiman con datos anteriores a la fecha en que se usan, o se declaran como supuesto fijo.
- Test de la "señal oráculo": una señal que conoce la rentabilidad de `t+1` no puede aprovecharse al cierre de `t`.

---

## 7. Backtester event-driven multiactivo

- **Reloj** diario con calendarios por bolsa y por fondo (días de valoración).
- **Órdenes**: generadas al cierre de `t`; ETFs y ETCs ejecutados en la apertura de `t+1` (configurable), con límite de participación en el volumen; fondos al liquidativo del día de la orden más el retraso de corte de la gestora (configurable, normalmente `t+1`), con liquidación en `t+2` o `t+3`.
- **Contabilidad** multidivisa en EUR (FX del BCE más coste de cambio), liquidez remunerada al €STR menos un diferencial.
- **Distribuciones** de ETFs de distribución, netas de retención; los ETFs de acumulación reinvierten dentro del precio (sin doble contabilidad del TER, que ya está en el precio o el liquidativo).
- **Costes**: comisión real por mercado y tipo de instrumento (tarifa de IBKR; comisión de la plataforma de fondos, si se usan), mitad del spread por instrumento, slippage, impacto (despreciable a este tamaño, pero modelado), FX.
- **Fiscalidad española** (`config/tax.yaml`, por año): tramos de la base del ahorro sobre las plusvalías realizadas, criterio FIFO para valores homogéneos, regla de los dos meses en ventas con pérdidas, **traspasos entre fondos sin tributar** frente a venta de ETFs con tributación. El backtest informa del resultado **antes y después de impuestos**. Los tramos se parametrizan y verifican con la normativa vigente de cada año (no se codifican a mano en la lógica).
- **ITF**: no se aplica a ETFs ni a fondos. El módulo se construye ya (con sus tests) porque es obligatorio para las acciones españolas de la Fase 6.
- **Salidas**: operaciones, posiciones, NAV bruto, neto de costes y neto de impuestos, costes e impuestos desglosados, métricas de §7.3 del diseño, todo en MLflow con el git sha y el snapshot de datos.
- **Reconciliación**: 10 casos sintéticos (compra y venta con FIFO, regla de los dos meses, traspaso de fondo, distribución con retención, cambio de divisa, orden de fondo con retraso de liquidativo, etc.) y estrategia simplificada contrastada con vectorbt.

---

## 8. Estrategias de referencia (validan el instrumento, no buscan ventaja)

Preregistradas en MLflow antes de la primera ejecución; sin optimizar.

1. **60/40**: 60 % renta variable global, 40 % bonos soberanos euro; rebalanceo mensual.
2. **Cartera permanente**: 25 % renta variable, 25 % bonos largos, 25 % oro, 25 % liquidez; rebalanceo anual.
3. **Paridad de riesgo simple**: pesos inversamente proporcionales a la volatilidad de 12 meses de renta variable, bonos y oro; mensual.
4. **Tendencia en clases de activo**: cada clase se mantiene si su rentabilidad de 12 meses supera a la de la liquidez y se sustituye por liquidez si no (momentum de series temporales); mensual.

**Comprobaciones**:
- Las rentabilidades sin costes coinciden, dentro de una tolerancia, con un cálculo independiente a partir de los índices oficiales.
- Comportamiento en 2000-2002, 2008, 2011-2012, 2020 y 2022 coherente con lo conocido (p. ej., el 60/40 cae con fuerza en 2022 porque bonos y acciones bajan a la vez; la tendencia protege en caídas largas y sufre en giros rápidos).
- Resultados con y sin periodos empalmados, con costes ×1 y ×2, y antes y después de impuestos.
- Un resultado excepcionalmente bueno de cualquiera de ellas se trata como sospecha de error.

---

## 9. Infraestructura en el Mac mini

Detalle en `docs/diseno.md` §11.2: contenedores arm64 que arrancan solos, reposo desactivado, arranque tras corte
de luz, SAI recomendado, Time Machine más copia cifrada fuera de casa, acceso solo por VPN privada, FileVault,
usuario dedicado y heartbeat externo. En la Fase 0 solo hacen falta la base de datos, MLflow y Dagster; IB
Gateway llega en la Fase 2.

---

## 10. Hitos internos

| Hito | Contenido | Cierre |
|---|---|---|
| 0.1 | Esqueleto del repo, uv, Docker en el Mac mini, CI, configuración, logging | CI en verde; servicios levantan solos tras reiniciar |
| 0.2 | Esquema bitemporal, migraciones, API PIT y sus tests con datos sintéticos | Truncamiento y envenenamiento en verde |
| 0.3 | Raw inmutable y adaptadores (EODHD, BCE, FRED/ALFRED, Eurostat, INE, Tesoro) | Ingesta completa e incremental |
| 0.4 | Series largas (French, AQR, JST, Shiller, WGC) y empalmes índice → instrumento | Informe de empalmes |
| 0.4b | Datos de los bloques discrecionales: acciones españolas (EODHD), lista del ITF (AEAT), ETPs cripto y precios de referencia de BTC/ETH | Informe de cobertura (incluidos deslistados españoles) |
| 0.5 | Controles de calidad e informes | Informe de calidad por fuente |
| 0.6 | Backtester: motor, contabilidad, costes, fiscalidad, fondos e ITF | 10 casos sintéticos correctos; test de la señal oráculo |
| 0.7 | Reconciliación con vectorbt | Diferencias explicadas |
| 0.8 | Estrategias de referencia, preregistro, ejecución e informe | Revisión de la puerta de la Fase 0 |

---

## 11. Qué necesito de ti

**Decisiones**
1. ~~Aprobar este plan~~ (aprobado).
2. ~~Valor inicial de la pérdida máxima~~ (moderado, −25 %).
3. ~~ETFs, fondos o ambos~~ → **solo IBKR con ETFs/ETCs/ETPs** (decisión del titular, 2026-12-01). El backtester modela el coste fiscal de cada rebalanceo y prioriza rebalancear con aportaciones, dividendos y liquidez; el soporte de traspasos de fondos queda con prioridad baja.
4. **Si las Fases 7, 8 y 9 pueden avanzar en paralelo** tras la Fase 6.
5. Si actualizo el objetivo de `CLAUDE.md` (§15.1) y el permiso para crear `main` y abrir el pull request.

**Compras**: solo **EODHD** (plan que incluya ETFs, índices y, si es posible, fondos por ISIN; prueba primero el
plan mensual para comprobar la cobertura de los instrumentos UCITS que nos interesan). Sharadar se aplaza a la
Fase 6. Coste orientativo de esta etapa: ~100-600 € al año (verifica precios y licencias).

**Claves de API** (cuando toque): EODHD y FRED (gratuita). Se guardan como secretos en el Mac mini, nunca en el
chat ni en el repositorio. El contacto para SEC EDGAR ya no hace falta hasta la Fase 6.

---

## 12. Puntos débiles

1. **Historia corta de los instrumentos UCITS**: los empalmes índice → ETF son un supuesto. Se informa con y sin ellos.
2. **Historia de los bonos sesgada**: 40 años de bajada de tipos (1981-2021). Las simulaciones necesitan periodos inflacionarios (años setenta), que solo existen en series largas, anuales y menos precisas.
3. **Series largas de baja frecuencia**: Macrohistory JST es anual; útil para la asignación estratégica, no para validar señales mensuales.
4. **Licencias de índices**: los niveles históricos de índices (MSCI, Bloomberg, etc.) tienen licencias restrictivas. Hay que confirmar qué permite EODHD y usar series académicas donde no se pueda.
5. **Datos de fondos**: los valores liquidativos históricos de fondos españoles pueden ser difíciles de conseguir con calidad; puede condicionar la decisión ETFs frente a fondos.
6. **Seguimiento de tendencia**: los productos UCITS accesibles son pocos y con historia corta; las series de AQR son de investigación, brutas de costes de un producto real.
7. **Riesgo de sobreajuste en la asignación**: pocas observaciones independientes; por eso la estratégica debe batir a alternativas simples y lo táctico empieza en D0.
