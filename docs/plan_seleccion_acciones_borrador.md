# Borrador: datos y validación para la selección de acciones (Fase 6)

Estado: **borrador**. Era el plan original de la Fase 0. Tras reordenar las fases (núcleo multiactivo primero),
su contenido pasa a la **Fase 6**. La infraestructura común (repo, esquema bitemporal, API PIT, calidad, tests de
no-lookahead y backtester) se construye ya en la Fase 0 multiactivo (`docs/plan_fase0.md`); este documento
define lo específico de las acciones. Las referencias internas a "Fase 0" deben leerse como "Fase 6".
Nota: Norgate queda descartado porque el sistema vive en un Mac mini (Norgate necesita Windows).
Referencia: `docs/diseno.md` (§5 datos, §6.4 costes, §7 validación, §11 implementación, §12 fases).

## 0. Objetivo y puerta de salida

Disponer de datos point-in-time fiables de EE. UU. y España, una API PIT única, controles de calidad, tests
de no-lookahead y un backtester event-driven con costes reales, validado con una estrategia de referencia conocida.

**Puerta de salida de la Fase 0** (todas obligatorias):
1. Informe de calidad de datos por fuente y mercado, con huecos documentados (sobre todo deslistadas en España).
2. 100 % de las variables con test de no-lookahead en verde; CI en verde.
3. El backtester event-driven se reconcilia con vectorbt (misma estrategia simplificada: diferencia de CAGR < 0,1 pp/año sin costes) y con 10 casos sintéticos de resultado conocido calculado a mano.
4. Prueba de la señal aleatoria: 200 señales barajadas → distribución de Sharpe centrada en ≈ 0 (menos costes); el percentil 95 se registra como umbral de ruido.
5. La estrategia de referencia multifactor en EE. UU. 2000-2024 da resultados *cualitativamente* coherentes con la literatura (signo positivo de cada factor a largo plazo, momentum crash en 2009, value débil en 2010-2020). **No se optimiza nada**: es una prueba del instrumento, no una estrategia candidata.
6. Todo ensayo registrado en MLflow desde el primer día.

---

## 1. Estructura del repositorio

```
Inversion/
├── CLAUDE.md                     # reglas del proyecto
├── README.md
├── pyproject.toml / uv.lock      # Python 3.12, dependencias fijadas
├── docker-compose.yml            # postgres+timescaledb, mlflow, dagster, streamlit
├── .env.example                  # nombres de variables (sin valores); .env en .gitignore
├── config/
│   ├── base.yaml                 # rutas, zonas horarias, calendarios
│   ├── providers.yaml            # proveedor activo por tipo de dato, límites de peticiones
│   ├── costs.yaml                # comisiones IBKR, parámetros de impacto, FX, ITF
│   ├── tax.yaml                  # retenciones por país, recuperabilidad
│   └── universe.yaml             # reglas de universo por mercado
├── docs/
│   ├── diseno.md
│   ├── plan_fase0.md
│   ├── adr/                      # decisiones de arquitectura (1 fichero por decisión)
│   └── calidad/                  # informes de calidad generados
├── src/inversion/
│   ├── core/                     # tipos comunes, enums (Naturaleza, Mercado...), config (Pydantic), logging
│   ├── calendar/                 # calendarios de mercado (NYSE, BME...), fechas hábiles
│   ├── db/                       # modelos SQL, migraciones (Alembic), sesión
│   ├── raw/                      # almacén raw inmutable (Parquet + hash + manifiesto)
│   ├── providers/                # adaptadores: interfaces + implementaciones
│   │   ├── base.py               # Protocols
│   │   ├── sharadar/  norgate/  edgar/  eodhd/  cnmv/  bme/  aeat/  fred/  ecb/  french/
│   ├── ingest/                   # normalización raw → bitemporal, mapeo de identificadores
│   ├── quality/                  # esquemas Pandera, reglas, cuarentena, informes
│   ├── pit/                      # API point-in-time (único acceso para modelos y backtester)
│   ├── features/                 # variables con su registro (inputs declarados) — Fase 0: solo las de la estrategia de referencia
│   ├── backtest/
│   │   ├── engine/               # event loop, eventos, reloj
│   │   ├── broker_sim/           # órdenes, fills, participación en volumen
│   │   ├── costs/                # comisión, spread, impacto, ITF, FX
│   │   ├── accounting/           # cartera, caja multi-divisa, dividendos y retenciones, acciones corporativas, deslistados
│   │   ├── metrics/              # métricas §7.3 del diseño
│   │   └── vbt_bridge/           # reconciliación con vectorbt
│   ├── strategies/reference/     # multifactor calidad+valor+momentum
│   ├── benchmarks/               # series de benchmark y mezclas
│   └── orchestration/            # assets y schedules de Dagster
├── tests/
│   ├── unit/  integration/  property/
│   ├── lookahead/                # un test por variable (generado desde el registro de features)
│   └── fixtures/                 # datos sintéticos pequeños (nunca datos licenciados en el repo)
├── notebooks/                    # solo exploración; nada de lógica de producción
└── .github/workflows/ci.yml
```

Los datos licenciados (Sharadar, Norgate, EODHD) **no se suben a git**: van en un volumen local o en un almacén privado, según la licencia.

---

## 2. Esquema de base de datos bitemporal

Convenciones para todas las tablas de hechos:
- `valid_from`, `valid_to` (`valid_to` nulo = vigente en el mundo): periodo en que el hecho es cierto.
- `known_at` (timestamptz, UTC): cuándo pudo conocerse públicamente. **Clave de toda consulta PIT.**
- `ingested_at` (timestamptz): cuándo lo descargamos (auditoría).
- `source` (enum), `source_record_id`, `raw_file_id` (FK al manifiesto raw).
- `naturaleza` ∈ {hecho, estimacion, prediccion}.
- `quality_flag` (ok / imputado / pit_aproximado / cuarentena) + `quality_note`.
- Nunca `UPDATE` de hechos: las correcciones son filas nuevas con un `known_at` posterior.

Consulta PIT canónica: `DISTINCT ON (clave) ... WHERE known_at <= :as_of ORDER BY clave, known_at DESC`.

### 2.1 Maestro de valores

**`security`** (una fila por instrumento, para siempre)
| Columna | Tipo | Nota |
|---|---|---|
| security_id | bigint PK | interno, permanente |
| asset_type | enum | acción ordinaria, preferente, ADR, ETF, REIT/SOCIMI, fondo |
| issuer_id | bigint FK | emisor (para varias clases de acciones) |
| country_incorporation | char(2) | para retenciones y el ITF |
| first_known_at | timestamptz | |

**`security_attribute_history`** (bitemporal): ticker, ISIN, nombre, mercado primario (MIC), divisa de cotización, sector/industria (GICS o equivalente, según la fuente), estado (activo / suspendido / deslistado). Los tickers cambian y se reutilizan; **nunca son una clave**.

**`security_identifier_map`**: mapea los identificadores de cada proveedor (permaticker de Sharadar, símbolo de Norgate, CIK, código EODHD, ISIN) → `security_id`, con validez temporal. Es el punto más delicado de la ingesta: los conflictos van a cuarentena.

**`delisting`**: security_id, fecha, motivo (OPA / fusión / quiebra / exclusión / traslado de mercado / otros), contraprestación (efectivo, acciones, mixta), valor final por acción si se conoce y fuente. Si falta el valor final: regla configurable y conservadora (p. ej., −30 % sobre el último precio para exclusiones por rendimiento, al estilo Shumway; −100 % en quiebras), marcada como `imputado`.

### 2.2 Precios

**`price_daily`** (hypertable de TimescaleDB, particionada por fecha): security_id, trade_date, open, high, low, close **sin ajustar**, volume, turnover (si existe), vwap (si existe), currency, `known_at` = cierre del mercado + margen, source.

**`adjustment_factor`**: factores de split y de dividendo derivados de `corporate_action`, con su `known_at` (el de la acción corporativa). Los precios ajustados se calculan **al vuelo para un `as_of`**, usando solo los factores conocidos hasta esa fecha. Esto evita el lookahead clásico de filtrar por "precio > 5 $" con precios ajustados hacia atrás por splits futuros.

**`fx_rate_daily`**: par, fecha, fijación (BCE 14:15 CET o cierre), fuente.

### 2.3 Acciones corporativas

**`corporate_action`**: security_id, tipo (dividendo en efectivo, dividendo scrip / en acciones, split, contrasplit, escisión (spin-off), ampliación con derechos, reducción de capital, cambio de nombre o ticker), fechas (anuncio, ex, registro, pago), ratio o importe, divisa, **tasa de retención aplicable** (de `tax.yaml` según el país de constitución), `known_at` = fecha de anuncio (no la fecha ex).

### 2.4 Fundamentales

**`fundamental_fact`** (formato largo, bitemporal):
| Columna | Nota |
|---|---|
| security_id / issuer_id | |
| concept | nombre canónico interno (p. ej., `revenue`, `ebit`, `cfo`, `capex`, `total_assets`, `shares_diluted`) |
| source_concept | etiqueta original (us-gaap:Revenues, campo de Sharadar, etiqueta ESEF) |
| period_type | Q / S (semestral) / FY / TTM |
| fiscal_period_end | = valid_from/valid_to del periodo |
| value, unit, currency, scale | |
| filing_type | 10-K, 10-Q, 8-K, informe financiero anual (IFA), informe financiero semestral (IFS), nota de prensa |
| filing_id | número de acceso (accession) de EDGAR / número de registro de la CNMV |
| known_at | hora de aceptación en EDGAR / fecha de registro en la CNMV (+ retraso conservador si solo hay fecha) |
| revision | 0 = primera publicación; > 0 = reexpresión |
| naturaleza | hecho (presentación oficial) / estimacion (proveedor sin fecha fiable) |

**`concept_mapping`**: tabla versionada que traduce los conceptos de cada fuente a los conceptos canónicos, con tests.

### 2.5 Índices y universos

**`index_membership`**: index_id, security_id, `valid_from` (fecha efectiva de entrada), `valid_to` (de salida), `known_at` (fecha de anuncio), fuente. Índices de la Fase 0: S&P 500 y Russell 1000/3000 (si los cubre la fuente), IBEX 35 (reconstruido), IBEX Medium/Small Cap (si se puede).

**`universe_snapshot`** (derivada, reproducible): fecha, universo, security_id, criterio aplicado. Se genera desde la API PIT, nunca a mano.

### 2.6 Tablas fiscales y de referencia

- **`ftt_eligibility`**: año, security_id, ISIN, fuente (lista de la AEAT), `known_at` (fecha de publicación de la lista). Se aplica a las compras de ese año natural.
- **`withholding_tax`**: país de origen, tipo de instrumento, tasa de retención, tasa recuperable vía convenio o deducción, validez temporal.
- **`macro_series`** / **`macro_observation`**: con vintages (ALFRED) → `known_at` = fecha de publicación del vintage.
- **`risk_free_rate`**: €STR/EONIA, T-bill, para el interés de la caja y para el Sharpe.
- **`raw_file`** (manifiesto): id, proveedor, endpoint, parámetros, fecha de descarga, hash SHA-256, ruta, licencia.

---

## 3. Ingesta con interfaces intercambiables

### 3.1 Interfaces (Protocols)

| Interfaz | Métodos principales | Implementaciones de la Fase 0 |
|---|---|---|
| `SecurityMasterProvider` | `list_securities(market, include_delisted=True)`, `identifiers(...)` | Sharadar (TICKERS), Norgate, EODHD (exchange-symbol-list con deslistadas), CNMV (registro de emisores) |
| `PriceProvider` | `daily_bars(ids, start, end, adjusted=False)` | Sharadar SEP, Norgate, EODHD |
| `CorporateActionsProvider` | `actions(ids, start, end)` | Sharadar (ACTIONS), Norgate, EODHD (splits/dividends) |
| `FundamentalsProvider` | `facts(ids, start, end)` → con fecha de presentación | Sharadar SF1 (as reported, con datekey), EDGAR companyfacts, CNMV/ESEF, EODHD (marcado `pit_aproximado`) |
| `IndexMembershipProvider` | `membership(index, start, end)` | Sharadar (SP500), Norgate, BME (reconstrucción) |
| `FilingsProvider` | `filings(issuer, types, start, end)` | EDGAR submissions, CNMV |
| `MacroProvider` | `series(id, vintages=True)` | FRED/ALFRED, BCE |
| `FxProvider` | `rates(pairs, start, end)` | BCE |
| `ReferenceDataProvider` | listas del ITF, retenciones | AEAT (fichero anual), configuración |

Cada adaptador: (1) descarga → raw inmutable con manifiesto; (2) normaliza al esquema canónico; (3) asigna `known_at` según una regla documentada y testeada para esa fuente; (4) pasa por los controles de calidad; (5) carga en la base bitemporal. Reintentos con backoff, límites de peticiones (EDGAR ≤ 10 por segundo, con User-Agent identificado) e ingesta incremental idempotente.

### 3.2 EE. UU.

- **Sharadar** (Nasdaq Data Link): TICKERS (maestro con deslistadas), SEP (precios), ACTIONS, SF1 (fundamentales con `datekey` = fecha de presentación), SP500 (constituyentes históricos). Regla de `known_at` para SF1: `datekey` + 1 día hábil (conservadora, porque no da la hora).
- **SEC EDGAR**: submissions (hora exacta de aceptación) para refinar el `known_at` de Sharadar mediante el número de acceso cuando se pueda; companyfacts como segunda fuente y reconciliación; Form 4 y 13F se dejan para la Fase 2.
- **Norgate**: precios con deslistadas y constituyentes históricos (S&P 500, Russell). **Advertencia práctica**: su librería de Python funciona a través de la aplicación Norgate Data Updater, que en la práctica requiere **Windows**. En un servidor Linux/Docker no funciona directamente. Opciones: (a) usar solo Sharadar para EE. UU. y prescindir de Norgate (recomendado para empezar); (b) exportar periódicamente desde una máquina Windows a Parquet; (c) Norgate solo como fuente de reconciliación.

### 3.3 España

- **EODHD**: precios del Mercado Continuo (código de bolsa MC), lista de símbolos *incluidas las deslistadas* (verificar cobertura y profundidad), splits y dividendos, fundamentales (marcados `pit_aproximado`, con retraso conservador de 90 días tras semestre y 120 tras ejercicio).
- **CNMV**: registro de emisores, informes financieros anuales y semestrales (ESEF iXBRL desde ~2021 → fundamentales con fecha de registro real), hechos relevantes / IP / OIR (para eventos y acciones corporativas), OPAs (motivo de deslistado). No hay API oficial: descarga respetuosa con caché; verificar las condiciones de uso.
- **BME**: comunicados del Comité Asesor Técnico del IBEX (revisiones de composición) → reconstrucción semiautomática de la composición histórica del IBEX 35. Nota: probablemente habrá que revisar a mano parte del histórico más antiguo.
- **AEAT**: lista anual de sociedades sujetas al ITF (desde 2021).
- **Riesgo**: si EODHD no tiene las deslistadas españolas con precios hasta su exclusión, hay que reconstruirlas (lista desde la CNMV + precios de donde existan). Si no se consigue, los backtests en España se declaran **con survivorship bias** y no cuentan para las puertas.

### 3.4 Comunes

FX y €STR del BCE; macro de FRED/ALFRED; factores Fama-French (Kenneth French Data Library) para la atribución; calendarios de mercado (`exchange_calendars` o `pandas_market_calendars`, con versión fijada).

---

## 4. Controles de calidad de datos

Implementados con Pandera (esquema) + reglas propias (lógica), ejecutados como *asset checks* de Dagster tras cada ingesta:

| Nivel | Control | Acción si falla |
|---|---|---|
| Esquema | tipos, rangos, nulos, unicidad de (clave, known_at) | Rechazo del lote |
| Temporal | `known_at` no futuro; `known_at ≥ fin de periodo` en fundamentales; `known_at` ≥ fecha de anuncio | Cuarentena |
| Precios | coherencia OHLC; volumen ≥ 0; rentabilidad diaria con \|z\| > 8 sin acción corporativa; huecos frente al calendario; precios congelados > N días | Alerta / cuarentena |
| Acciones corporativas | precio ajustado reconstruido frente al ajustado del proveedor (tolerancia del 0,5 %); splits que no cuadran con el salto de precio | Alerta |
| Contable | activo = pasivo + patrimonio (±1 %); Σ trimestres = anual (±1 %); signos (ingresos ≥ 0...) | Alerta / marca |
| Identificadores | un identificador de proveedor → un solo `security_id` por fecha; tickers reutilizados detectados | Cuarentena |
| Reconciliación | Sharadar frente a EDGAR (muestra de conceptos clave); Sharadar frente a Norgate en precios; EODHD frente a una segunda fuente en España (muestra) | Informe |
| Cobertura | % del universo con cada variable por mes; caída > 10 pp → alerta | Alerta |
| Deriva | PSI de cada variable frente a los 12 meses anteriores | Alerta |
| Survivorship | nº de deslistadas por año frente a una referencia esperada (p. ej., tasa histórica conocida); 0 deslistadas en un año = error | Bloqueo |

Salida: `docs/calidad/<fecha>_<fuente>.md` + tabla `quality_event`. Nada se descarta en silencio.

---

## 5. Test de no-lookahead

Tres niveles, todos en CI:

**5.1 Registro de variables.** Cada variable (feature) se declara con: nombre, función, tablas e inputs que lee, retraso mínimo y frecuencia. Un test falla si existe una variable sin su test de no-lookahead (se generan automáticamente desde el registro).

**5.2 Test de truncamiento (por variable).** Para N fechas `as_of` aleatorias (generadas con hypothesis):
1. Se calcula la variable con la base completa usando la API PIT.
2. Se calcula con una base físicamente truncada a `known_at ≤ as_of` (snapshot temporal en DuckDB).
3. Los resultados deben ser **idénticos**.

**5.3 Test de envenenamiento.** Todos los registros con `known_at > as_of` se sustituyen por valores extremos o NaN. La variable en `as_of` no debe cambiar. Detecta accesos que se saltan la API PIT.

**5.4 Tests específicos de trampas conocidas**:
- Fundamentales: se usan desde `known_at` (fecha de presentación), nunca desde el fin del periodo fiscal.
- Precios ajustados: un split o dividendo anunciado después de `as_of` no altera ningún precio visto en `as_of`.
- Universo: en `as_of` aparecen valores que luego se deslistaron, y no aparecen los que entraron más tarde.
- Índices: la pertenencia usa la fecha de anuncio/efectiva vigente en `as_of`.
- Reexpresiones: en `as_of` se ve la cifra original, no la reexpresada después.
- Macro: se usa el vintage disponible en `as_of` (ALFRED), no el dato revisado.
- Backtester: una señal calculada con el cierre de `t` solo puede ejecutarse a partir de la apertura de `t+1`; un test inyecta una "señal oráculo" (que conoce la rentabilidad de `t+1`) y verifica que el motor no puede aprovecharla al cierre de `t`.
- Normalizaciones de sección cruzada (z-scores, winsorización): se calculan solo con los datos de la fecha, nunca con estadísticos de toda la muestra.

---

## 6. Backtester event-driven con modelo de costes

### 6.1 Diseño

- **Reloj de eventos diario** por mercado (calendarios NYSE, BME, etc.): `MarketOpen → Fills → CorporateActions → MarketClose → Valuation → SignalTime → OrderGeneration`.
- **Datos**: únicamente a través de la API PIT con `as_of = timestamp del evento`.
- **Órdenes**: generadas al cierre de `t` con datos conocidos hasta ese momento y ejecutadas en la apertura de `t+1` (configurable: apertura, VWAP aproximado o cierre de `t+1`). Límite de participación ≤ 10 % del volumen del día (con ejecución parcial y arrastre del resto).
- **Contabilidad multi-divisa**: caja por divisa, conversión a EUR con FX BCE (más el coste de cambio), interés de la caja al €STR menos el diferencial (configurable).
- **Acciones corporativas sobre precios sin ajustar**: los splits ajustan el número de acciones; los dividendos en efectivo se abonan en la fecha de pago **netos de retención** (y se registra la parte recuperable por separado); los scrip permiten elegir efectivo o acciones (por defecto, efectivo, que es lo conservador y simple); las escisiones crean una nueva posición.
- **Deslistados**: la posición se liquida al valor final (OPA/fusión) o aplicando la regla de rentabilidad de deslistado (§2.1).
- **Salidas**: operaciones, posiciones diarias, NAV bruto y neto, costes desglosados por componente, impuestos y retenciones, métricas (§7.3 del diseño), todo registrado en MLflow con el git sha y el snapshot de datos.

### 6.2 Modelo de costes (`config/costs.yaml`)

| Componente | Modelo |
|---|---|
| Comisión | Tarifa IBKR por mercado (fija o escalonada, con mínimos y máximos) |
| Spread | Mitad del spread estimado por valor y día (Corwin-Schultz / Abdi-Ranaldo a partir de máximos y mínimos; suelo mínimo por tramo de capitalización) |
| Slippage | Componente fijo en puntos básicos por tramo de liquidez |
| Impacto | `k · σ_diaria · sqrt(Q/ADV)`, con k = 0,7 por defecto, calibrable |
| **ITF España** | 0,2 % del importe en **compras** de valores incluidos en `ftt_eligibility` del año natural de la operación; excluidas las ventas. Test unitario con casos límite (cambio de año, valor que entra o sale de la lista) |
| FX | Coste de conversión del bróker (p. ej., 2 pb + mínimo) en compras y ventas fuera de EUR |
| Retenciones | Tasa del país de constitución sobre el dividendo bruto; la parte recuperable se contabiliza aparte y no se suma por defecto (conservador) |
| Impuestos sobre plusvalías | Fuera del backtest de la Fase 0 (se calcula como informe aparte); entra en la Fase 3 |

Sensibilidad obligatoria: cada resultado se informa con costes ×1 y ×2.

### 6.3 Reconciliación

- Diez escenarios sintéticos con la solución calculada a mano (comprar y mantener con split, dividendo con retención, deslistado por quiebra, OPA, compra sujeta al ITF, ejecución parcial por volumen, cambio de divisa, etc.).
- Estrategia simplificada (sin costes, rebalanceo mensual, pesos iguales) ejecutada en vectorbt y en el motor propio → diferencias explicadas.

---

## 7. Estrategia de referencia multifactor

Objetivo: **validar el instrumento**, no encontrar alfa. Las definiciones son estándar y no se tocan después de ver resultados (se preregistran en MLflow antes de la primera ejecución).

- **Universo EE. UU.**: acciones ordinarias en NYSE, NASDAQ y AMEX; las 1.000 mayores por capitalización en cada fecha (PIT, incluidas las deslistadas); precio sin ajustar > 5 $; ADV de 3 meses > 5 M$. Alternativa: los constituyentes históricos del S&P 500 / Russell 1000.
- **Universo España**: Mercado Continuo con capitalización > 300 M€ y ADV > 0,5 M€ (PIT). *Advertencia*: universo de unos 50-70 valores; los resultados serán muy ruidosos y no cuentan como evidencia de ventaja.
- **Señales** (z-score de sección cruzada, winsorizado al 1 %/99 % por fecha, neutralizado por sector):
  - *Calidad*: media de z(beneficio bruto / activos), z(−devengos totales / activos) y z(−deuda neta / EBITDA). Para financieras: z(ROE) y z(−apalancamiento) por separado.
  - *Valor*: media de z(EBIT / EV) y z(FCF / EV). Para financieras: z(valor contable / capitalización).
  - *Momentum*: rentabilidad de t−12 a t−1 meses (sin el último mes).
  - *Compuesto*: media simple de los tres (pesos iguales; sin optimizar).
- **Datos**: fundamentales TTM a partir del último dato con `known_at ≤ as_of`; un valor sin al menos 2 de los 3 componentes → excluido (abstención).
- **Cartera**: largo solo; quintil superior del compuesto con pesos iguales (variante: las 50 mejores); tope por sector del 25 %; rebalanceo mensual (señal el último día hábil, ejecución en la apertura del siguiente); liquidez mínima del 5 %; banda de no-operación del 1 %.
- **Benchmarks**: universo con pesos iguales (el más justo para aislar la selección), universo ponderado por capitalización, S&P 500 total return en EUR; en España, IBEX 35 con dividendos.
- **Informe**: métricas §7.3, atribución Fama-French 5 + momentum, resultados por sub-periodo (tabla §7.2 del diseño), costes ×1 y ×2, rotación y contribución de cada factor por separado (quintiles de cada uno).
- **Expectativa preregistrada (cualitativa)**: rentabilidad en exceso frente al universo de pesos iguales positiva pero modesta y no garantizada después de costes; drawdowns significativos; caída fuerte del momentum en 2009; debilidad del valor en 2010-2020. **Un Sharpe > 1,5 o una rentabilidad en exceso > 6 % anual tras costes se tratará como sospecha de bug o de lookahead**, y se investigará antes de aceptar nada.

---

## 8. Hitos internos de la Fase 0 (orden de ejecución)

| Hito | Contenido | Criterio de cierre |
|---|---|---|
| 0.1 | Esqueleto del repo, uv, Docker (Postgres + TimescaleDB, MLflow), CI, configuración, logging | CI en verde; `docker compose up` funcional |
| 0.2 | Esquema bitemporal + migraciones + API PIT + tests de la API con datos sintéticos | Tests de truncamiento y envenenamiento en verde sobre fixtures |
| 0.3 | Raw inmutable + adaptadores de EE. UU. (Sharadar, EDGAR) | Ingesta completa e incremental; reconciliación Sharadar–EDGAR |
| 0.4 | Adaptadores de España (EODHD, CNMV, BME, AEAT) + reconstrucción IBEX/deslistadas | Informe de cobertura y huecos de España |
| 0.5 | Controles de calidad completos e informes | Informe de calidad por fuente |
| 0.6 | Backtester: motor, contabilidad, costes, ITF, retenciones, deslistados | 10 escenarios sintéticos correctos; test de la señal oráculo |
| 0.7 | Reconciliación con vectorbt + prueba de la señal aleatoria | Diferencias explicadas; umbral de ruido registrado |
| 0.8 | Estrategia de referencia, preregistro, ejecución e informe | Informe y revisión de la puerta de la Fase 0 |

---

## 9. Revisión de skills y plugins

Revisión hecha leyendo el código, sin instalar ni ejecutar nada:
`tradermonty/claude-trading-skills` (74 skills) y los plugins `financial-analysis` y `equity-research` de `anthropics/financial-services` (v0.1.2).

**Conclusión general**: ninguna skill es necesaria para la Fase 0. Ninguna trabaja con datos point-in-time (usan FMP, FinViz o yfinance con datos actuales o revisados), todo es de EE. UU. y nada cubre España ni la CNMV. Sirven como *checklists* metodológicas, nunca como fuente de datos ni de decisiones.

| Uso | Skills |
|---|---|
| Fase 0 (referencia) | `backtest-expert` (checklist de sesgos y robustez; solo el SKILL.md) |
| Fase 1 | `equity-research`: earnings-analysis, earnings-preview, model-update; `financial-analysis`: dcf-model, comps-analysis, 3-statement-model **como checklist** frente a nuestro motor (la implementación es propia; además usan una ERP fija y datos buscados en la web, no PIT) |
| Fase 2 (contraste) | residual-edge-analyzer (atribución OLS con HAC), macro-regime-detector, market-breadth-analyzer, uptrend-analyzer |
| Fase 3-4 | thesis-tracker, catalyst-calendar; position-sizer y drawdown-circuit-breaker como referencia para el Risk Engine; trader-memory-core y signal-postmortem como inspiración del diario |
| No instalar | skill-idea-miner, skill-designer, dual-axis-skill-reviewer, skill-integration-tester, pipeline `edge-*`, manifoldbt-backtester, mt5-robot-tester, cripto, opciones, futuros, COT, stockbee, breakout/parabolic planners, portfolio-manager (Alpaca), fiscalidad de dividendos de EE. UU., screeners de FMP/FinViz como fuente de datos, y las skills de Office/banca de inversión (lbo, decks, pptx/xlsx-author, audit/clean-xls, morning-note) |

**Riesgos detectados**:
- `skill-idea-miner` lee **todos los logs de sesión de Claude Code** de `~/.claude/projects` y los pasa a `claude -p`. Exposición de conversaciones privadas. **No instalar.**
- El repo de tradermonty incluye un pipeline de autogeneración de skills que lanza `claude -p --allowedTools Read,Edit,Write` sin supervisión desde launchd. No se copia con las skills, pero no debe ejecutarse.
- `edge-hint-extractor` ejecuta un comando arbitrario recibido por argumento (`--llm-ideas-cmd`); otras skills lanzan subprocesos (pytest, uv, navegador, MetaTrader).
- Claves de API: 28 scripts aceptan `--api-key` por línea de comandos (quedan en el historial y en `ps`); uno pone la clave de FMP en la URL (puede acabar en logs o proxies); otro recomienda guardar las claves de Alpaca en `~/.bashrc`.
- Datos mutables de terceros: las skills de amplitud descargan CSV del propio autor desde GitHub, que puede cambiarlos en cualquier momento.
- Dependencias sin fijar (`>=`), `pip install` manuales y `manifoldbt` sin versión.
- Afirmaciones de rentabilidad sin verificar (CANSLIM "100-300 %", PEAD "55-65 % win rate") y umbrales in-sample sin corrección por pruebas múltiples.
- `financial-analysis` registra **12 servidores MCP remotos** (FactSet, Morningstar, S&P, LSEG, PitchBook, Box, Egnyte...). No ejecutan nada en local y sin cuenta no hacen nada, pero conviene **eliminar su `.mcp.json`** al instalar. No hay hooks en ningún plugin. Por lo demás, el código de los plugins de Anthropic está limpio (sin subprocesos ni red en los scripts).
- No se detectó prompt injection, telemetría ni envío de claves a terceros.

**Recomendación de instalación**: no copiar `skills/*` en bloque (son 74, con riesgos y mucho ruido para el contexto). Copiar solo las skills seleccionadas en el momento de su fase, fijando el commit del repo de origen y revisando cada actualización.

---

## 10. Qué necesito de ti

### Decisiones (bloquean el diseño de la Fase 0)
1. **Norgate**: ¿tienes o vas a tener una máquina Windows? Si no, propongo **solo Sharadar para EE. UU.** (precios, deslistadas, SP500 histórico y fundamentales) y prescindir de Norgate.
2. **Profundidad histórica**: propongo EE. UU. desde 1998-2000 (si la licencia de Sharadar lo cubre) y España desde lo que dé EODHD (documentando huecos).
3. **Dónde vivirá el sistema**: este entorno en la nube es efímero. Postgres, los datos licenciados y MLflow necesitan una máquina persistente (tu PC, un mini-PC o un VPS). Eso condiciona Docker y las copias de seguridad.
4. **Contacto para el User-Agent de SEC EDGAR**: la SEC exige identificarse con nombre y email en las peticiones. Dime qué contacto usar (no usaré tu email sin tu permiso).
5. **Banda de España**: ¿es una restricción personal firme o una hipótesis a validar? Cambia el benchmark y la validación.
6. **Tolerancia máxima de drawdown** y **benchmark oficial** (propuesta: 30 % IBEX 35 con dividendos + 70 % MSCI World neto, en EUR).
7. Confirmación de **IBKR** como bróker (solo para la tarifa del modelo de costes en la Fase 0; la conexión llega en la Fase 4).

### Compras (verifica los precios y las licencias actuales; los míos son orientativos)
1. **Sharadar Core US Equities Bundle** (Nasdaq Data Link): fundamentales SF1, precios SEP, TICKERS, ACTIONS, SP500. Comprueba que la licencia personal permite almacenamiento local.
2. **EODHD**, plan con precios mundiales + fundamentales (y comprobar la cobertura de las **deslistadas del Mercado Continuo** antes de pagar un año: probar con el plan mensual).
3. (Opcional) **Norgate US Stocks**, nivel con constituyentes históricos, solo si existe la máquina Windows.

### Claves de API (cuando toque, no ahora)
- Nasdaq Data Link (Sharadar), EODHD y FRED (gratis). Se configuran como secretos del entorno, **nunca pegadas en el chat ni en el repo**.
- Para ejecutar la ingesta desde este entorno en la nube habrá que permitir el acceso a los hosts de los proveedores (data.nasdaq.com, eodhd.com, sec.gov, cnmv.es, bolsasymercados.es, api.stlouisfed.org, data-api.ecb.europa.eu).

---

## 11. Puntos débiles del diseño (resumen; detalle en `docs/diseno.md` §13)

1. **Datos de España**: sin deslistadas ni composición histórica fiables, los backtests del mercado principal tendrán survivorship bias. Es el mayor riesgo técnico del proyecto y se descubrirá en el hito 0.4: puede obligar a replantear el papel de España en la validación.
2. **Universo español pequeño**: con 50-70 valores invertibles, las estrategias de sección cruzada tienen poquísima potencia estadística. España no puede validar una ventaja por sí sola; EE. UU. hace de laboratorio y España de replicación.
3. **Banda de España del 25–40 %**: concentración sectorial y tracking error altos frente a índices globales; el benchmark debe reflejarla.
4. **Fase 0 muy grande**: incluye datos de dos mercados, calidad, PIT y un backtester completo. Riesgo de alargarse. Si se alarga, la propuesta es cerrar primero EE. UU. completo (hitos 0.1-0.3 + 0.5-0.8) y tratar España (0.4) como una subfase.
5. **Backtester propio**: es una fuente de bugs sutiles. Por eso la reconciliación y los casos sintéticos son puerta, no un extra.
6. **`known_at` de Sharadar sin hora**: el retraso conservador de +1 día hábil puede ser insuficiente en algún caso (presentaciones después del cierre) o excesivo. Se refina con la hora de aceptación de EDGAR.
7. **Fundamentales internacionales "PIT aproximado"**: el retraso fijo es una aproximación; puede filtrar información (si hay reexpresiones) o retrasarla. Las señales que dependan de ellos tendrán un umbral de exigencia mayor.
8. **Potencia estadística general**: incluso con datos perfectos, demostrar un IR de 0,3-0,5 requiere décadas (§7.4 del diseño). El resultado más probable puede ser "no se demuestra ventaja", y el sistema debe aceptarlo.
9. **Dependencia de proveedores y licencias**: si una licencia no permite almacenar los datos localmente, el diseño de raw inmutable choca con ella. Hay que comprobarlo antes de comprar.
