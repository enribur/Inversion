# Diseño del sistema de inversión en renta variable

Documento de referencia. Define la arquitectura, los motores, los datos, los modelos, la validación y las fases.
Toda decisión de diseño posterior debe ser coherente con este documento o modificarlo explícitamente
(con un commit que explique el motivo).

Estado: diseño v0.1 (2026-12-01). Sin código.

---

## Índice

0. [Propósito y alcance](#0-propósito-y-alcance)
1. [Principios](#1-principios)
2. [Arquitectura general](#2-arquitectura-general)
3. [Motores en detalle](#3-motores-en-detalle)
4. [Variables importantes que faltaban](#4-variables-importantes-que-faltaban)
5. [Datos: fuentes, costes y modelo point-in-time](#5-datos-fuentes-costes-y-modelo-point-in-time)
6. [Modelos transversales y sus limitaciones](#6-modelos-transversales-y-sus-limitaciones)
7. [Cómo validar que existe una ventaja estadística](#7-cómo-validar-que-existe-una-ventaja-estadística)
8. [Sistema de scoring](#8-sistema-de-scoring)
9. [Flujo de decisión e interfaz](#9-flujo-de-decisión-e-interfaz)
10. [Inteligencia y aprendizaje](#10-inteligencia-y-aprendizaje)
11. [Implementación técnica](#11-implementación-técnica)
12. [Plan por fases y puertas](#12-plan-por-fases-y-puertas)
13. [Crítica del diseño](#13-crítica-del-diseño)
14. [Decisiones abiertas](#14-decisiones-abiertas)
15. [Autonomía operativa](#15-autonomía-operativa)
16. [Agente de IA: papel, permisos y criterios de revisión](#16-agente-de-ia-papel-permisos-y-criterios-de-revisión) (incluye el banco de pruebas, §16.9, y el acceso directo autorizado por el titular, §16.10)
17. [Bloque de criptomonedas](#17-bloque-de-criptomonedas)
18. [Capa de asignación de activos](#18-capa-de-asignación-de-activos)
19. [Bloques discrecionales del titular](#19-bloques-discrecionales-del-titular)

---

## 0. Propósito y alcance

**Objetivo.** Hacer crecer un patrimonio personal a largo plazo con un nivel de riesgo definido, maximizando la
rentabilidad ajustada al riesgo y protegiendo el capital. Horizonte de meses a años. No es day trading.

**Hipótesis nula operativa.** *Una cartera pasiva barata con la misma asignación geográfica (incluida la banda
de España) es igual o mejor que el sistema.* El sistema solo se usa con capital real si rechaza esa hipótesis con
evidencia fuera de muestra, después de costes e impuestos, y tras corregir por el número de pruebas realizadas.

**Universo.** EE. UU.; España (banda configurable del 0–15 % de la renta variable, objetivo 10 %; decisión del titular del 2026-12-02); Europa;
Reino Unido; Japón; emergentes. Cada mercado se activa solo cuando sus datos superan los controles de calidad
y point-in-time (sección 5).

**Autonomía (objetivo final).** El sistema debe llegar a operar de forma autónoma: decidir y ejecutar sin
aprobación humana operación a operación. La autonomía se gana por niveles con puertas, y siempre dentro de
límites que el propio sistema no puede modificar (§15).

**Asignación de activos.** Por encima de la selección de acciones hay una capa que decide el reparto entre renta
variable, bonos, oro, liquidez remunerada, seguimiento de tendencia y criptomonedas según la tolerancia al riesgo (§18).

**Orden de construcción.** Primero un núcleo multiactivo sencillo (asignación entre clases de activo con ETFs o
fondos, riesgo y guardarraíles), que es la capa con más peso en el resultado y la que menos datos necesita.
Después, la selección de acciones sustituye gradualmente la parte de renta variable indexada, solo si demuestra
que la mejora (§12).

**Criptomonedas.** Bloque aparte, con límite de riesgo propio, en una fase posterior (§17).

**Bloques discrecionales del titular.** Valores españoles y criptomonedas (mediante ETPs) elegidos por el titular,
con riesgo, costes y fiscalidad controlados por el sistema y resultados medidos frente a su referencia (§19).

**Fuera de alcance (por ahora).** Intradía y alta frecuencia, posiciones cortas y derivados salvo cobertura
mediante ETFs UCITS.

---

## 1. Principios

| # | Principio | Consecuencia |
|---|-----------|--------------|
| P1 | Point-in-time estricto | Cada registro lleva `valid_from` (cuándo es cierto el hecho) y `known_at` (cuándo pudo conocerse). Ninguna consulta de modelo devuelve registros con `known_at > fecha_decision`. |
| P2 | Sin survivorship bias | El maestro de valores incluye deslistadas; los universos se construyen con la composición histórica de índices o con reglas de liquidez aplicadas en cada fecha. |
| P3 | Hecho ≠ estimación ≠ predicción | Columna obligatoria `naturaleza ∈ {hecho, estimacion, prediccion}` en toda salida. Hecho: publicado por una fuente primaria. Estimación: consenso o dato de un tercero no auditado. Predicción: salida de nuestros modelos. |
| P4 | No inventar datos | Imputar solo si la regla está documentada y testeada, y siempre marcando el dato como imputado. Si falta información crítica, el sistema se abstiene. |
| P5 | Costes reales | Comisión, spread, slippage, impacto de mercado, ITF español del 0,2 %, retenciones de dividendos y coste de cambio de divisa en todo backtest. |
| P6 | Registro de experimentos | Todo experimento se registra en MLflow y cuenta para el Deflated Sharpe y el PBO. No existen ensayos "que no cuentan". |
| P7 | Señal ≠ decisión | Ninguna señal decide sola. El modelo de alfa combina, el Risk Engine limita o veta y el optimizador asigna. |
| P8 | Riesgo con veto | El Risk Engine puede rechazar cualquier operación, y su veto queda registrado con el motivo. |
| P9 | Liquidez mínima | Reserva de liquidez configurable que el optimizador no puede violar. |
| P10 | Sin autoajuste no validado | Ningún parámetro cambia en producción sin validación estadística preregistrada (champion/challenger). En los niveles autónomos la validación es automática; los límites de riesgo y el código solo los cambia un humano (§15). |
| P11 | Simplicidad demostrada | Un modelo complejo solo sustituye a uno simple si lo mejora fuera de muestra con significación. |
| P12 | Abstención | "Sin opinión" es una salida válida y frecuente. |

---

## 2. Arquitectura general

### 2.1 Capas

```mermaid
flowchart TB
  subgraph L0[Capa 0 · Ingesta]
    P1[Proveedores<br/>Norgate · Sharadar · EDGAR · EODHD · CNMV · BME · FRED/ALFRED · BCE · IBKR]
    ADP[Adaptadores por proveedor<br/>interfaz común]
  end
  subgraph L1[Capa 1 · Almacén point-in-time]
    RAW[(Raw inmutable<br/>Parquet + hash)]
    PIT[(Bitemporal<br/>PostgreSQL/TimescaleDB)]
    DQ[Calidad de datos<br/>Pandera + reglas]
    FS[(Feature store PIT<br/>Parquet/DuckDB)]
  end
  subgraph L2[Capa 2 · Motores de señal]
    A[A · Market Scanner / Régimen]
    B[B · Model Builder]
    C[C · Earnings Reviewer]
    D[D · Valuation Engine]
    E[E · Quant Engine]
    F[F · Catalyst & Event Engine]
  end
  subgraph L3[Capa 3 · Decisión]
    AA[Asignación de activos<br/>acciones · bonos · oro · liquidez · tendencia · cripto]
    AM[Modelo de alfa<br/>combinación calibrada]
    SC[Scoring 0-100<br/>presentación]
    G[G · Risk Engine<br/>límites y veto]
    H[H · Portfolio Construction<br/>optimizador con costes]
    I[I · Sell Signal Engine]
  end
  subgraph L4[Capa 4 · Ejecución y aprendizaje]
    EX[Ejecución<br/>paper → real]
    J[(Diario de decisiones)]
    AT[Atribución y revisión]
    UI[Dashboard Streamlit]
  end
  P1 --> ADP --> RAW --> DQ --> PIT --> FS
  FS --> A & B & C & E & F
  B --> D
  C --> D
  A --> AM
  A --> AA
  AA --> H
  G --> AA
  B & C & D & E & F --> AM
  AM --> SC
  AM --> H
  G --> H
  I --> H
  H --> G
  H --> EX --> J --> AT
  AT -.revisión humana.-> AM
  SC & G & H & I & J --> UI
```

### 2.2 Contrato común de señal

Todos los motores de la capa 2 emiten objetos `Signal` con el mismo esquema. Esto permite combinarlos,
validarlos y explicarlos de forma uniforme:

| Campo | Tipo | Descripción |
|-------|------|-------------|
| `security_id` | int | Identificador interno permanente (no ticker). |
| `as_of` | timestamp | Fecha de decisión. Todos los inputs cumplen `known_at ≤ as_of`. |
| `engine`, `signal_name`, `version` | str | Trazabilidad del modelo (versión registrada en MLflow). |
| `value` | float | Valor bruto de la señal. |
| `zscore_sector` | float | Normalizada en sección cruzada dentro de sector y región. |
| `expected_excess_return` | float \| null | Solo si la señal está calibrada a rentabilidad. |
| `uncertainty` | float | Desviación típica o amplitud del intervalo. |
| `horizon_days` | int | Horizonte para el que se calibró. |
| `coverage` | float 0-1 | Fracción de inputs disponibles. |
| `naturaleza` | enum | Siempre `prediccion` para señales. |
| `abstain` | bool + motivo | Verdadero si la cobertura o la confianza no llegan al umbral. |
| `evidence` | json | Referencias a los registros de datos usados (para la explicabilidad). |

### 2.3 Dependencias entre módulos

| Módulo | Depende de | Lo consumen |
|--------|-----------|-------------|
| Capa de datos | Proveedores | Todos |
| A Market Scanner/Régimen | Precios, macro, amplitud, flujos | Modelo de alfa (pesos por régimen), Risk Engine (exposición objetivo) |
| B Model Builder | Fundamentales PIT, precios, consenso | D, I, scoring |
| C Earnings Reviewer | Fundamentales PIT, consenso PIT, calendario, transcripciones | D, F, I, modelo de alfa |
| D Valuation Engine | B, C, tipos de interés, primas de riesgo | Modelo de alfa, I, Risk Engine (riesgo de valoración) |
| E Quant Engine | Precios, volúmenes, fundamentales, revisiones | Modelo de alfa |
| F Catalyst Engine | Calendario corporativo, eventos, C | Modelo de alfa (horizonte), Risk Engine (riesgo de evento) |
| Modelo de alfa | A–F | Scoring, H |
| G Risk Engine | Precios, modelo de riesgo factorial, cartera, D, F | H (restricciones), ejecución (veto) |
| H Portfolio Construction | Modelo de alfa, G, modelo de costes, cartera actual | Ejecución |
| I Sell Signal Engine | B, C, D, E, cartera, tesis registradas | H |
| Ejecución | H, G, bróker | Diario |
| Diario/Aprendizaje | Todo | Revisión humana |

**Orden de construcción** (de él se derivan las fases, §12): datos multiactivo y backtester → asignación de
activos (§18) → riesgo, cartera y ejecución (G, H) → interfaz y diario → paper trading → capital real del núcleo
multiactivo → selección de acciones (B, C, D, E, A, F, I y modelo de alfa) como mejora de la parte de renta
variable → agente gestor → criptomonedas → expansión de mercados.

---

## 3. Motores en detalle

Para cada motor se indican la función, las entradas, las salidas, los modelos y las limitaciones.

### A. Market Scanner / Régimen de mercado

**Función.** Describir el estado del mercado global y estimar el régimen para (1) ajustar la exposición total
a renta variable dentro de una banda, (2) informar al modelo de alfa de qué factores tienden a funcionar en cada
régimen y (3) señalar los sectores y regiones con mejores perspectivas relativas.

**Variables** (agrupadas en bloques, cada una con su z-score histórico expandible):
- *Tendencia y momentum*: precio frente a media de 200 sesiones, momentum 12-1 de índices, sectores y regiones.
- *Volatilidad*: realizada, implícita (VIX, VSTOXX, V2X), estructura temporal de la volatilidad.
- *Amplitud*: % de valores por encima de su media de 200, línea avance-descenso, nuevos máximos y mínimos.
- *Macro y política monetaria*: curva de tipos (10a-2a, 10a-3m), tipos reales, inflación (expectativas y realizada), sorpresas macro, PMIs; BCE y Fed.
- *Crédito y liquidez*: diferenciales high yield e investment grade (EE. UU. y euro), condiciones financieras (NFCI), balance de los bancos centrales.
- *Divisas y materias primas*: DXY, EURUSD, petróleo, cobre/oro.
- *Valoración agregada*: PER forward y CAPE por región y sector, prima de riesgo implícita.
- *Sentimiento y posicionamiento*: put/call, posicionamiento CFTC en futuros de índices, flujos a fondos y ETFs, short interest agregado.
- *Correlaciones*: correlación media entre valores (riesgo sistémico), correlación acciones-bonos.

**"Dinero inteligente".** Con datos públicos solo hay proxies, y con retraso: 13F (trimestral, publicado hasta 45 días después, solo largos estadounidenses), informes CFTC COT (semanales), flujos de ETFs, compras de directivos (Form 4 en EE. UU., operaciones de directivos comunicadas a la CNMV en España) y short interest. El diseño los trata como **señales débiles más**, no como una visión directa de los flujos institucionales.

**Modelos.**
1. *Línea base interpretable*: clasificación por reglas en 4 regímenes (expansión, desaceleración, contracción y recuperación) con tendencia × crecimiento × inflación × crédito.
2. *Modelo de Markov oculto (HMM)* o *Markov-switching* sobre rentabilidades y volatilidad de índices y diferenciales de crédito; probabilidades filtradas (nunca suavizadas, porque las suavizadas usan el futuro).
3. *Rotación sectorial*: ranking de sectores con momentum relativo + revisiones agregadas + valoración relativa frente a su historia.

**Limitaciones.** Los regímenes se identifican con retraso y hay pocos ciclos completos (de 4 a 6 recesiones en 40 años), así que la potencia estadística es muy baja. El riesgo de sobreajuste al condicionar factores por régimen es alto. Por eso: (a) los ajustes de exposición por régimen se limitan a una banda estrecha (p. ej., 60–100 % invertido); (b) los pesos condicionados se contraen (shrinkage) fuertemente hacia los incondicionados.

### B. Model Builder

**Función.** Construir para cada empresa un modelo financiero estandarizado y point-in-time: histórico normalizado y proyecciones bull/base/bear.

**Métricas** (calculadas desde fundamentales PIT, en TTM y por ejercicio): crecimiento de ingresos (orgánico si hay datos), EBITDA, EBIT, beneficio neto, BPA diluido, FCF (y FCF menos compensación en acciones), márgenes, ROIC (NOPAT / capital invertido medio, con y sin fondo de comercio), ROE, ROA, deuda neta (con arrendamientos IFRS 16 / ASC 842 identificados por separado), deuda neta/EBITDA, cobertura de intereses, capital circulante y ciclo de caja, dilución neta de acciones, recompras, dividendos y payout, CAPEX (mantenimiento frente a crecimiento, estimado), intensidad de I+D.

**Calidad del balance y del beneficio**: devengos (Sloan), Piotroski F-score, Altman Z (no aplicable a financieras), Beneish M-score, conversión de caja (FCF/beneficio neto), cambios de auditor, retrasos en la presentación (NT 10-K / NT 10-Q) y salvedades del auditor.

**Proyecciones.** Modelo impulsor (driver-based) simple y robusto: crecimiento de ingresos con convergencia (fade) hacia el PIB nominal + inflación, márgenes que convergen a la mediana histórica de la empresa y del sector, reinversión ligada al crecimiento mediante ROIC incremental. Los escenarios bull/base/bear se definen como percentiles de una distribución de inputs (no como ajustes ad hoc), estimada a partir de la dispersión histórica de la empresa, del sector y del consenso cuando exista.

**Sectores con tratamiento especial**: bancos y aseguradoras (sin FCF ni EBITDA significativos; se usan P/VC tangible frente a ROTE, dividend discount model y excess return model), REITs/SOCIMIs (FFO/AFFO y NAV), utilities reguladas (base de activos regulada) y materias primas (dependencia del precio del commodity).

**Limitaciones.** Los modelos automáticos a escala son tan buenos como sus datos; los ajustes contables y los one-offs exigen normalización, que suele fallar. Las proyecciones a largo plazo tienen errores enormes. Se usan sobre todo para obtener *rangos* y para la valoración inversa.

### C. Earnings Reviewer

**Función.** Analizar los resultados y detectar discrepancias entre cuatro fuentes: (1) lo que dice la dirección, (2) los estados financieros, (3) el consenso y (4) lo que descuenta el precio.

**Componentes.**
1. *Cuantitativo (Fase 6)*: sorpresa estandarizada (SUE) frente al consenso PIT o, sin consenso, frente a un modelo estacional de paseo aleatorio; reacción anormal del precio en [−1,+1] y deriva posterior (PEAD); evolución de márgenes, FCF, inventarios/ventas, cuentas a cobrar/ventas, cartera de pedidos (book-to-bill), precio frente a volumen cuando se desglosa; calidad de la sorpresa (¿viene de los ingresos o de impuestos, recompras o partidas no recurrentes?).
2. *Revisiones (Fase 6, requiere consenso PIT)*: revisiones de BPA y de ventas a 1, 3 y 6 meses, amplitud de las revisiones (% al alza) y dispersión entre analistas.
3. *Implícito en el precio*: reverse DCF (de D) → crecimiento y margen implícitos frente a guidance y consenso.
4. *Texto (Fase 9)*: transcripciones y notas de prensa. Extracción estructurada de guidance, tono, cambios de lenguaje frente al trimestre anterior, evasivas en el turno de preguntas y menciones de demanda/precios/costes.

**Salida clave.** Banderas de "mejora fundamental no descontada": revisiones positivas + sorpresa de calidad + crecimiento implícito en el precio inferior al de consenso o guidance + reacción del precio inferior a la esperada.

**Limitaciones.** (a) Sin consenso PIT de pago, la parte de expectativas pierde mucha calidad. (b) El análisis de texto con LLMs tiene un **sesgo de contaminación** en backtests: un LLM entrenado con datos posteriores "sabe" lo que pasó después. Por eso su uso histórico se restringe a extracción factual verificable (cifras de guidance) y su valor predictivo se valida solo hacia delante (forward/paper), o con modelos cuyo corte de entrenamiento sea anterior al periodo de prueba. (c) La anomalía PEAD se ha debilitado en grandes compañías estadounidenses desde su publicación.

### D. Valuation Engine

**Función.** Clasificar cada acción en: muy infravalorada / infravalorada / correctamente valorada / sobrevalorada / extremadamente sobrevalorada, con un nivel de confianza.

**Métodos.**
1. *DCF de tres etapas* (FCFF descontado al WACC). Coste del capital = tipo libre de riesgo PIT de la divisa + beta (contraída hacia 1, estilo Blume/Vasicek) × prima de riesgo de mercado (implícita, estilo Damodaran, PIT) + prima de riesgo país si aplica. Valor terminal por crecimiento perpetuo ≤ crecimiento nominal de largo plazo, comprobado frente a múltiplo de salida.
2. *Reverse DCF*: qué crecimiento y margen están implícitos en el precio actual. Suele ser el output más útil.
3. *Múltiplos ajustados*: EV/EBIT, EV/FCF, P/E, P/B (financieras), regresados en sección cruzada sobre crecimiento, ROIC, riesgo (volatilidad, apalancamiento) y sector: el "múltiplo justificado" por fundamentales, nunca un múltiplo aislado.
4. *Comparables*: pares por sector/industria + similitud de crecimiento, margen y tamaño (k-vecinos sobre características).
5. *Histórico propio*: múltiplo actual frente a su distribución en 5-10 años, ajustada por el cambio en los tipos.
6. *Modelos sectoriales*: DDM/excess return para bancos, NAV para inmobiliarias y holdings.

**Combinación y clasificación.** Monte Carlo sobre los inputs de cada método → distribución del valor intrínseco por método → combinación ponderada por la precisión histórica de cada método en ese sector (estimada fuera de muestra: ¿qué método predijo mejor la rentabilidad a 12-36 meses?). La clasificación se basa en P(valor > precio) y en el margen de seguridad mediano:

| Clase | Criterio orientativo (a calibrar) |
|-------|-----------------------------------|
| Muy infravalorada | P(valor > precio) ≥ 0,85 y margen mediano ≥ 40 % |
| Infravalorada | P ≥ 0,65 y margen ≥ 15 % |
| Correcta | resto |
| Sobrevalorada | P ≤ 0,35 y margen ≤ −15 % |
| Extremadamente sobrevalorada | P ≤ 0,15 y margen ≤ −40 % |

**Confianza** = f(dispersión entre métodos, amplitud de la distribución, calidad y cobertura de los datos, estabilidad histórica del negocio). Con confianza baja → abstención.

**Limitaciones.** El DCF es muy sensible a la tasa de descuento y al valor terminal. "Barato" a menudo significa "trampa de valor" (*value trap*). La infravaloración por sí sola tiene un poder predictivo débil y lento: el factor value tuvo una década negativa (2010-2020). Por eso la valoración es **una** entrada del modelo de alfa, condicionada por la calidad y las revisiones, nunca un disparador de compra.

### E. Quant Engine

**Función.** Señales cuantitativas de sección cruzada con validación walk-forward.

**Familias de factores** (definiciones estándar de la literatura como punto de partida, sin re-optimizar parámetros):

| Familia | Ejemplos | Referencia |
|---------|----------|------------|
| Momentum | 12-1 meses, momentum residual (sobre factores), momentum de 52 semanas | Jegadeesh-Titman; Blitz et al. |
| Reversión a la media | reversión a 1 mes; reversión del valor sobre su sector | Jegadeesh 1990 |
| Calidad | rentabilidad bruta/activos, ROIC, estabilidad de márgenes, bajos devengos, bajo apalancamiento | Novy-Marx; Asness et al. (QMJ) |
| Valor | EV/EBIT, FCF yield, B/P (financieras), compuesto | Fama-French; Gray-Carlisle |
| Crecimiento | crecimiento de ventas y BPA, aceleración | — |
| Baja volatilidad | volatilidad 1 año, beta (BAB) | Frazzini-Pedersen |
| Revisiones | revisiones de BPA, amplitud | Chan-Jegadeesh-Lakonishok |
| Sorpresa/PEAD | SUE, reacción anormal | Bernard-Thomas |
| Fuerza relativa | frente al sector y la región | — |
| Rupturas de volatilidad | compresión → expansión con volumen | (débil en la literatura; solo como candidato) |
| Liquidez | iliquidez de Amihud, rotación (turnover) | Amihud 2002 |
| Accionista | rendimiento neto para el accionista (dividendo + recompra − emisión) | — |

**Modelos de combinación** (por orden de complejidad; cada uno debe batir al anterior fuera de muestra):
1. Media de z-scores con pesos iguales (línea base obligatoria).
2. Pesos según el IC histórico (rank IC medio / desviación típica), en ventana expandible y con shrinkage hacia pesos iguales.
3. Regresión ridge/elastic net de rentabilidad futura en exceso sobre factores (sección cruzada, Fama-MacBeth).
4. LightGBM sobre factores + interacciones (sector, tamaño, régimen), con objetivo de ranking y monotonía impuesta donde la teoría la justifique.

**Por régimen.** Se estima el IC condicionado al régimen (A); se usa solo si la diferencia es estable en sub-periodos y supera los tests de la sección 7, con pesos contraídos hacia los incondicionados.

**Limitaciones.** Los factores publicados pierden de media una parte sustancial de su rentabilidad tras su publicación (McLean-Pontiff 2016: ~26 % fuera de muestra y ~58 % después de publicarse). Hay crowding y fuertes rachas negativas (momentum crashes: 2009, 2020). En el ML, el riesgo de sobreajuste crece con las variables, y la relación señal/ruido en rentabilidades es bajísima: un IC de 0,03-0,05 ya es bueno.

### F. Catalyst & Event Engine

**Función.** Calendario de eventos conocidos y modelos de impacto basados en *tasas base históricas*.

**Eventos**: resultados (fecha confirmada o estimada), cambios de guidance, juntas y dividendos, recompras anunciadas, cambios de índice (IBEX 35: revisiones semestrales del Comité Asesor Técnico; S&P/MSCI/STOXX), OPAs y fusiones, desinversiones y escisiones, reestructuraciones, cambios regulatorios y aprobaciones (p. ej., FDA), cambios en la dirección, ampliaciones de capital y vencimientos de deuda.

**Modelo.** Para cada tipo de evento: probabilidad (conocida si hay fecha; tasa base si es incierto), impacto esperado y su distribución (de un estudio de eventos histórico: rentabilidad anormal media y dispersión por tipo, sector y tamaño) y horizonte. Ejemplos con base empírica: deriva tras inclusión o exclusión de índice, recompras, compras de directivos, escisiones (spin-offs).

**Limitaciones.** Las probabilidades de eventos inciertos (OPAs, aprobaciones) son en gran medida subjetivas; los datos de eventos históricos limpios y PIT son escasos y caros. Su peso en el modelo de alfa debe empezar siendo bajo. El uso principal es de **riesgo** (evitar entrar justo antes de resultados con posición grande, dimensionar ante eventos binarios) y de **horizonte**.

### G. Risk Management Engine

Detallado en §6.3 y en §9. Resumen:
- **Medidas**: volatilidad (histórica EWMA e implícita), beta, maximum drawdown, VaR y Expected Shortfall al 97,5 % (histórico filtrado + paramétrico con el modelo de riesgo), liquidez (días para liquidar con ≤ 20 % del volumen medio diario, ADV), concentración (por valor, sector, país, divisa y factor), correlación, balance (Altman Z, vencimientos, cobertura), valoración (clase D), eventos (F), geopolítico (exposición por país de ingresos cuando haya datos).
- **Autoridad**: restricciones duras en el optimizador + veto previo a la orden + reglas de reducción.
- **Dimensionamiento**: volatilidad objetivo por posición escalada por la convicción (alfa/incertidumbre), con topes de liquidez y de pérdida potencial (ES de la posición ≤ X % de la cartera). Kelly fraccional solo como cota superior teórica, nunca como regla (la estimación del edge es demasiado ruidosa).

### H. Portfolio Construction

- **Entrada**: alfa esperada por valor (con incertidumbre), modelo de riesgo factorial, costes, cartera actual, restricciones.
- **Optimizador** (cvxpy): maximizar `α'w − λ·w'Σw − coste(Δw) − κ·‖Δw‖₁`, con restricciones: Σw ≤ 1 − liquidez mínima; banda de España [0 %, 15 %] de la renta variable; límites por valor, sector, país, divisa y exposición factorial; liquidez; sin cortos. Alfa contraída (Black-Litterman o shrinkage hacia cero proporcional a la incertidumbre) para evitar soluciones extremas.
- **Alternativa robusta de referencia**: pesos por rango de alfa dentro de presupuestos de riesgo iguales (risk parity entre los seleccionados). Si el optimizador no la bate fuera de muestra, se usa la alternativa.
- **Rebalanceo**: mensual con bandas de no-operación (solo se opera si |Δw| supera un umbral o hay señal de venta/veto), lo que reduce la rotación, los costes y el ITF.
- **Fiscalidad española**: los costes fiscales de realizar plusvalías y la regla de los dos meses (recompra de valores homogéneos tras vender con pérdidas) entran como restricción y como coste en la decisión de venta.
- **Benchmarks**: (1) mezcla pasiva con la misma banda de España (p. ej., 30 % IBEX 35 con dividendos + 70 % MSCI World, en EUR); (2) MSCI World y S&P 500 en EUR; (3) MSCI ACWI; (4) cartera multifactor sencilla replicable con ETFs UCITS. Batir solo a (2) no basta.

### I. Sell Signal Engine

**Tesis registrada.** Cada posición abierta guarda su tesis: motivos, KPIs falsables (p. ej., "margen EBIT > 15 %", "revisiones netas positivas"), precio objetivo con distribución, horizonte y condiciones de invalidación.

**Señales de venta o reducción** (cada una con peso y evidencia):
1. Tesis invalidada (KPI incumplido en datos reportados, es decir, un hecho).
2. Deterioro fundamental: revisiones negativas persistentes, caída del ROIC o de los márgenes, deterioro del balance o de la calidad del beneficio (devengos, Beneish).
3. Sobrevaloración extrema (clase D con alta confianza) frente al precio objetivo alcanzado.
4. Pérdida de momentum o ruptura de tendencia (solo como acelerador o confirmación, no como causa única).
5. Riesgo estructural nuevo (regulatorio, disrupción, gobierno corporativo).
6. Coste de oportunidad: otra oportunidad mejora el alfa ajustada por riesgo y costes más allá de un umbral (gestionado por el optimizador, H).
7. Veto o límite del Risk Engine.

**Caída temporal frente a deterioro permanente.** Una caída de precio *sin* deterioro de fundamentales, revisiones ni tesis → candidata a mantener o aumentar (si el riesgo lo permite). Una caída *con* deterioro de KPIs, revisiones o balance → reducción o venta. Se implementa como una matriz precio × fundamentales y se valida históricamente: ¿qué hicieron después las acciones en cada celda?

**Limitaciones.** Los stop-loss mecánicos tienen evidencia mixta en acciones individuales a medio plazo (cortan a menudo justo antes de la recuperación). Por eso no se usan como regla general, solo dentro de la gestión de drawdown de cartera, y validados.

---

## 4. Variables importantes que faltaban

Variables que el planteamiento inicial no mencionaba y que deberían incorporarse:

| Variable | Por qué importa | Fase |
|----------|-----------------|------|
| Fecha y hora real de publicación de cada dato (`known_at`) | Sin ella no hay backtest válido. | 0 |
| Acciones corporativas (splits, contrasplits, escisiones, dividendos en especie/scrip, ampliaciones) | Precios ajustados erróneos = rentabilidades falsas. El *scrip dividend* es muy común en España (Iberdrola, ACS, Repsol históricamente). | 6 (0 para distribuciones de ETFs) |
| Motivo de deslistado y valor de salida | Una quiebra (rentabilidad ≈ −100 %) no es lo mismo que una OPA (con prima). Popular (2017), Abengoa y Pescanova en España. | 6 (0 para ETFs cerrados) |
| Retenciones en origen de dividendos y recuperabilidad | 15 % EE. UU. (W-8BEN), 19 % España, 25 % Alemania (más recargo), 35 % Suiza, etc. Cambian la rentabilidad neta. | 0 (ETFs y fondos) / 6 (acciones) |
| ITF español (0,2 %) y lista anual de sociedades sujetas | Coste directo en compras de españolas con capitalización > 1.000 M€ a 1 de diciembre del año anterior. | 6 |
| Coste de cambio de divisa y cobertura | Comprar EE. UU., RU o Japón desde EUR tiene coste y riesgo de divisa. | 0 |
| Free float y participaciones de control | En España muchas cotizadas tienen núcleos duros (Inditex, ACS, Ferrovial...): afecta a la liquidez y a la capacidad. | 6 |
| Short interest y coste de préstamo | Señal (crowding y pesimismo informado) y riesgo de *short squeeze*. En España, posiciones cortas > 0,5 % publicadas por la CNMV. | 6 |
| Operaciones de directivos (Form 4 / CNMV) | Las compras de directivos tienen evidencia empírica. | 6 |
| Compensación en acciones (SBC) | El FCF sin descontar la SBC sobrevalora a las tecnológicas. | 6 |
| Arrendamientos (IFRS 16/ASC 842), pensiones, provisiones | La deuda neta "real". | 6 |
| Datos por segmento y por geografía de ingresos | Riesgo país real y análisis suma de partes (SOTP). | 6-9 |
| Dispersión del consenso y número de analistas | Incertidumbre y cobertura (las poco cubiertas suelen tener más ineficiencia). | 6 |
| Movimiento implícito por opciones alrededor de resultados | Lo que el mercado espera de volatilidad en el evento. | 9 |
| Calendario de rebalanceos de índices | Flujos pasivos predecibles. | 6 |
| Cambios de auditor, retrasos en las presentaciones, salvedades | Banderas rojas de calidad contable. | 6 |
| Fiscalidad personal (plusvalías, FIFO, regla de los dos meses, traspasos de fondos) | Afecta a la rotación óptima, al rebalanceo entre clases y a la decisión de venta. | 0 |
| Restricción PRIIPs (sin ETFs domiciliados en EE. UU.) | Los instrumentos de cobertura y referencia deben ser UCITS. | 0 |
| Estacionalidad (efecto enero, *sell in May*, ventanas de dividendo) | Control, no señal principal. | 6 |
| Capacidad y ADV propio | Con poco capital la capacidad no limita, pero sí el spread en las small caps españolas. | 6 |

---

## 5. Datos: fuentes, costes y modelo point-in-time

### 5.1 Fuentes por tipo de dato

> **Los precios son orientativos** (según mi conocimiento, que puede estar desactualizado) y **deben verificarse**
> antes de comprar. Revisa también la licencia: uso personal, si permite almacenar el histórico localmente y si
> permite redistribuir.

| Dato | Fuente principal | Alternativas | PIT / deslistadas | Coste orientativo |
|------|------------------|--------------|-------------------|-------------------|
| Precios EE. UU. con deslistadas y composición histórica de índices | **Norgate Data** (US Stocks, con deslistadas y constituyentes históricos de S&P 500, Russell, etc.) | Sharadar SEP, CRSP (institucional) | Sí / Sí | ~300–700 USD/año |
| Fundamentales EE. UU. PIT | **Sharadar Core US Fundamentals** (Nasdaq Data Link; registros "as reported" con fecha de presentación, desde ~1998) | SEC EDGAR XBRL (gratis, desde 2009-2011) | Sí (fecha de presentación) / Sí | Cientos a ~2.000 USD/año (verificar la licencia personal) |
| Presentaciones oficiales EE. UU. | **SEC EDGAR** (companyfacts/XBRL frames, submissions, Form 4, 13F, 8-K) | — | Sí (hora de aceptación) | Gratis (límite de ~10 peticiones/s y User-Agent obligatorio) |
| Precios España/Europa/RU/Japón | **EODHD** (All World) | Norgate no cubre España; Refinitiv/Bloomberg (caro) | Precios sí; deslistadas: cobertura parcial (verificar) | ~250–1.200 USD/año según plan |
| Fundamentales internacionales | EODHD Fundamentals | FMP; S&P Capital IQ/FactSet (institucional) | **PIT dudoso**: suelen sobrescribir con datos reexpresados y no guardan la fecha de publicación. Ver §5.4 | Incluido o ~+500 USD/año |
| Presentaciones oficiales España | **CNMV** (informes financieros anuales y semestrales, información privilegiada (IP) y otra información relevante (OIR), participaciones significativas, posiciones cortas, operaciones de directivos) | ESEF (iXBRL desde los ejercicios 2020/2021) | Sí (fecha de registro) | Gratis (scraping respetuoso; verificar las condiciones de uso) |
| Mercado España (composición del IBEX, eventos, precios oficiales) | **BME** (comunicados del Comité Asesor Técnico, boletín) | — | Composición histórica: reconstrucción manual a partir de comunicados | Feeds oficiales: caros. Comunicados: gratis |
| Lista de sociedades sujetas al ITF | **AEAT** (publicación anual) | — | Sí (por año) | Gratis |
| Macro con vintages | **FRED/ALFRED** (St. Louis Fed), **BCE Data Portal**, INE, Eurostat | — | ALFRED guarda vintages; BCE/Eurostat parcialmente | Gratis |
| Tipos y curvas | FRED, BCE (curvas AAA del área euro), Banco de España | — | Sí | Gratis |
| Consenso de analistas PIT | Zacks (vía Nasdaq Data Link) | I/B/E/S (LSEG), FactSet: institucional | Sí | Miles USD/año (Zacks); decenas de miles (I/B/E/S) |
| Transcripciones de earnings calls | FMP (planes altos), Quartr, Seeking Alpha | — | Fecha de evento | ~300–2.000 USD/año (licencias restrictivas) |
| Opciones (histórico de volatilidad implícita) | ORATS | CBOE DataShop | Sí | ~1.000–5.000 USD/año |
| Flujos/posicionamiento | SEC 13F, CFTC COT, flujos de ETFs (emisores) | Datos de flujos de pago (EPFR: institucional) | 13F: 45 días de retraso | Gratis / institucional |
| Noticias | GDELT (gratis, ruidoso), RSS de emisores, CNMV IP/OIR | Benzinga, RavenPack (caro) | Hora de publicación | Gratis / miles USD/año |
| Precios de ejecución y paper trading | **Interactive Brokers** (API TWS/IB Gateway) | — | Tiempo real | Suscripciones de mercado ~10–30 USD/mes |
| Datos institucionales completos | Bloomberg / FactSet / LSEG / CRSP-Compustat (WRDS) | — | Sí | 20.000–30.000+ USD/año: fuera de alcance |

**Fuentes descartadas para el núcleo**: Yahoo Finance/yfinance (sin deslistadas, ajustes opacos, sin PIT, condiciones de uso que no permiten este uso) y scraping de webs de cotizaciones. Pueden usarse solo para comprobaciones cruzadas puntuales.

### 5.2 Escenarios de presupuesto

| Escenario | Coste anual orientativo | Contenido | Qué permite |
|-----------|-------------------------|-----------|-------------|
| **EM (núcleo multiactivo, Fases 0-5)** | **~100–600 €** | EODHD (ETFs/ETCs/fondos e índices) + fuentes gratuitas (BCE, FRED/ALFRED, Eurostat, INE, Tesoro, AQR Data Library, Kenneth French, Macrohistory JST, World Gold Council) | Validar y operar el núcleo multiactivo. Detalle en el plan de la Fase 0 |
| E0 | ~0–100 € | EDGAR + FRED/ALFRED + CNMV + EODHD básico | Prototipar selección de acciones. **No permite validar** (survivorship en precios, sin PIT internacional). |
| **E1 (recomendado para la Fase 6)** | **~1.000–2.500 €** | Norgate (EE. UU.) + Sharadar (fundamentales EE. UU.) + EODHD All World + gratuitas | Validación seria en EE. UU. desde ~1998-2000 (incluye las crisis de 2000-2002 y 2008). España con limitaciones conocidas. |
| E2 | ~4.000–8.000 € | E1 + consenso PIT (Zacks) + transcripciones + opciones (ORATS) | Revisiones, sorpresas y movimientos implícitos. Solo si E1 demuestra valor. |
| E3 | > 25.000 € | Institucional | Desproporcionado para una cartera personal salvo patrimonio muy grande. |

**Regla**: no pasar a E2 hasta que la Fase 6 demuestre que las señales de E1 añaden valor, y que el valor marginal esperado de los nuevos datos supera su coste (medido como mejora de IC × capital × capacidad).

### 5.3 Modelo de datos bitemporal

Cada tabla de hechos tiene dos ejes temporales:
- `valid_from` / `valid_to`: periodo en que el hecho es cierto en el mundo (p. ej., ejercicio fiscal, fecha de cotización).
- `known_at`: momento (con zona horaria, en UTC) en que el dato se hizo público o nos llegó, lo que ocurra *más tarde*. Para precios de cierre: hora de cierre del mercado. Para estados financieros: hora de aceptación en EDGAR o de registro en la CNMV. Si solo existe la fecha, se aplica un retraso conservador configurable (p. ej., +1 día hábil).
- `ingested_at`: cuándo lo descargamos nosotros (auditoría; no sustituye a `known_at`).
- `source`, `source_record_id`, `raw_hash`: trazabilidad hasta el fichero bruto.
- `naturaleza`: hecho / estimación / predicción.
- `revision`: número de versión del mismo hecho (reexpresiones).

Las reexpresiones **no sobrescriben**: añaden una fila con un nuevo `known_at`. La consulta PIT estándar es:
"para cada clave, la fila con el mayor `known_at ≤ as_of`".

Entidades principales de la selección de acciones (detalle en `docs/plan_seleccion_acciones_borrador.md`; las tablas multiactivo están en `docs/plan_fase0.md`):
`security_master` (valor permanente, con historial de tickers, ISIN, mercado, divisa, sector), `listing_history`, `prices_daily` (brutos sin ajustar + factores de ajuste separados), `corporate_actions`, `fundamentals_fact` (formato largo: concepto, periodo, valor, unidad), `index_membership` (intervalos de pertenencia), `delistings`, `dividends_tax` (retenciones por país), `ftt_eligibility` (lista del ITF por año), `fx_rates`, `macro_series` (con vintages), `events_calendar`.

### 5.4 El problema del PIT internacional

Para España y Europa no existe una fuente asequible equivalente a Sharadar con fechas de publicación. Estrategia:
1. **Fundamentales España desde fuentes primarias**: informes financieros semestrales y anuales de la CNMV (desde ESEF, iXBRL estructurado; antes, PDFs y formularios de la información pública periódica (IPP) de la CNMV, de calidad variable) con la fecha de registro como `known_at`.
2. Si se usan fundamentales de EODHD para España/Europa, **retraso conservador** sobre el fin de periodo (p. ej., 90 días para semestrales y 120 para anuales) y marca de "PIT aproximado". Las señales que dependan de ellos se validan con un umbral de exigencia mayor.
3. **Precios y deslistadas España**: verificar la cobertura de deslistadas en EODHD. Si es insuficiente, reconstruir la lista de deslistadas del Mercado Continuo (OPAs, quiebras, exclusiones) desde los registros de la CNMV/BME y documentar los huecos. **Sin esto, cualquier backtest en España tiene survivorship bias y debe declararse así.**
4. **Composición histórica del IBEX 35 y del Mercado Continuo**: reconstruir a partir de los comunicados semestrales del Comité Asesor Técnico. Universo alternativo sin índice: todos los valores con capitalización y ADV por encima de umbrales en cada fecha.

### 5.5 Calidad de datos

Capas de control (todas automáticas, con informe y alertas):
1. **Esquema** (Pandera): tipos, rangos, nulos permitidos, unicidad de claves.
2. **Integridad temporal**: `known_at ≥ valid_from` (salvo estimaciones), sin fechas futuras, monotonía de revisiones.
3. **Coherencia de precios**: high ≥ max(open, close), low ≤ min(open, close), volumen ≥ 0, saltos > X σ sin acción corporativa → alerta, días sin cotización frente al calendario del mercado.
4. **Acciones corporativas**: el precio ajustado reconstruido desde el bruto + factores coincide con el del proveedor (tolerancia).
5. **Contables**: activo = pasivo + patrimonio (tolerancia), suma de trimestres = anual, signos esperados.
6. **Reconciliación entre fuentes**: Norgate frente a EODHD en solapamientos; Sharadar frente a EDGAR en una muestra.
7. **Cobertura**: % del universo con cada variable por fecha; caídas bruscas → alerta.
8. **Deriva**: distribución de cada variable frente a su histórico (PSI) → alerta.

Los datos que fallan van a cuarentena con el motivo; nunca se descartan en silencio.

---

## 6. Modelos transversales y sus limitaciones

### 6.1 Modelo de alfa (combinación de señales)

- **Objetivo de predicción**: rentabilidad en exceso sobre el benchmark regional, neutralizada por sector, a 1, 3 y 12 meses (horizontes separados).
- **Línea base**: media ponderada de z-scores de las señales A–F con pesos iguales por familia.
- **Calibrado**: ridge en sección cruzada con walk-forward (re-estimación anual, ventana expandible), pesos contraídos hacia la línea base; opción LightGBM si bate a ridge fuera de muestra con significación.
- **Calibración probabilística**: la previsión se mapea a rentabilidad esperada mediante regresión isotónica sobre los resultados fuera de muestra, de modo que una previsión del +5 % signifique históricamente ~+5 %.
- **Incertidumbre**: regresión por cuantiles o bootstrap del modelo → intervalo por valor.
- **Limitación**: el ruido domina. Un IC fuera de muestra de 0,05 es bueno; esperar más es una señal de alarma de sobreajuste o look-ahead.

### 6.2 Modelo de riesgo

- **Factorial estilo Barra simplificado**: factores de mercado, país/región, sector y estilo (tamaño, valor, momentum, calidad, volatilidad, beta) estimados por regresión de sección cruzada diaria/semanal ponderada; covarianza de factores con EWMA (semivida de ~90 días) y corrección por régimen de volatilidad; riesgo específico con shrinkage.
- **Alternativa de control**: covarianza muestral con shrinkage de Ledoit-Wolf.
- **VaR/ES**: simulación histórica filtrada (FHS) sobre los factores + paramétrico. Se valida con backtest de excepciones (Kupiec, Christoffersen).
- **Limitación**: las correlaciones suben en las crisis; los modelos subestiman las colas. Por eso hay *stress tests* con escenarios históricos (2008, 2011 en España, marzo de 2020, 2022) y límites independientes del modelo.

### 6.3 Dimensionamiento y límites (parametrizables; valores iniciales propuestos)

| Límite | Valor inicial | Tipo |
|--------|---------------|------|
| Liquidez mínima | 5 % (configurable), invertida en letras del Tesoro o monetarios en euros, no en efectivo parado | Duro |
| Banda de España | 0–15 % de la renta variable (objetivo 10 %) | Duro |
| Peso máximo por valor | 6 % (España, por su concentración: 8 % para los valores más grandes y líquidos) | Duro |
| Peso máximo por sector | 25 % global; 35 % dentro de la parte España | Duro |
| Exposición a divisa no EUR sin cubrir | ≤ 60 % | Duro |
| Liquidez por posición | ≤ 10 % del ADV para entrar o salir en ≤ 3 sesiones | Duro |
| Volatilidad ex-ante de la cartera | ≤ 1,0× la del benchmark (ajustable al perfil) | Blando (penalización) |
| Tracking error frente al benchmark | 3–8 % anual | Blando |
| ES 97,5 % diario de la cartera | ≤ límite según la tolerancia de drawdown | Duro |
| Exposición a un factor de estilo | \|β\| ≤ 0,5 desviaciones típicas | Blando |
| Número de posiciones | 25–50 | Blando |
| Reducción por drawdown | Si DD de cartera > umbral 1 → bajar la exposición en un escalón; > umbral 2 → otro escalón; reentrada por reglas | Duro (validado en backtest) |

### 6.4 Coste de transacción

`coste = comisión + spread/2 + impacto + ITF + FX`, con:
- Comisión: tarifa real del bróker (escalonada).
- Spread: estimado por valor (cotizado o, si falta, estimador de Corwin-Schultz o de Abdi-Ranaldo a partir de máximos y mínimos).
- Impacto: ley de la raíz cuadrada, `k · σ_diaria · sqrt(Q / ADV)`, con k ≈ 0,5–1 (calibrar con las ejecuciones reales del paper trading y, después, de la cartera real).
- ITF: 0,2 % del efectivo en compras de acciones españolas de la lista AEAT del año (no se aplica a ventas).
- FX: coste de conversión del bróker más spread.
- Retenciones de dividendos: tasa por país de origen, separando la parte recuperable vía deducción por doble imposición.

### 6.5 Regímenes y ML: limitaciones comunes

- Pocos datos independientes (un régimen dura años): el riesgo de sobreajuste es enorme.
- Probabilidades filtradas frente a suavizadas: usar solo filtradas.
- No estacionariedad: lo que funcionó en 2000-2015 puede no funcionar después.
- Interpretabilidad: SHAP para LightGBM, pero los SHAP explican el modelo, no la causalidad.
- **Correlación ≠ causalidad**: los factores se aceptan solo si tienen una explicación económica (riesgo, comportamiento o fricción) *antes* de probarlos.

---

## 7. Cómo validar que existe una ventaja estadística

### 7.1 Protocolo

1. **Hipótesis antes que datos.** Cada señal o estrategia se registra antes de probarla: racional económico, definición exacta, universo, horizonte y resultado esperado (signo y orden de magnitud). Se guarda en MLflow con etiqueta `preregistro`.
2. **Particiones temporales**:
   - *Desarrollo*: desde el inicio de los datos hasta T−6 años.
   - *Validación walk-forward*: de T−6 a T−3 años, re-estimando cada 12 meses con ventana expandible.
   - *Reserva bloqueada (holdout)*: los últimos 3 años. Se evalúa **una sola vez** por versión mayor del sistema. Si se usa para ajustar, deja de ser reserva y debe declararse.
3. **Validación cruzada purgada con embargo** (López de Prado) para los modelos ML dentro del periodo de desarrollo: se eliminan las observaciones cuyas etiquetas se solapan con el conjunto de prueba, más un embargo igual al horizonte de la etiqueta.
4. **Registro de todos los ensayos.** El número efectivo de ensayos alimenta el **Deflated Sharpe Ratio** (Bailey y López de Prado, 2014) y la **Probabilidad de Sobreajuste del Backtest (PBO)** mediante CSCV (Bailey et al., 2017).
5. **Comparación múltiple**: *Reality Check* de White / test SPA de Hansen frente al benchmark cuando se comparan muchas variantes; umbral t > 3 para factores nuevos (Harvey, Liu y Zhu, 2016).
6. **Atribución factorial**: regresión de las rentabilidades en exceso sobre Fama-French 5 + momentum (regionales; datos gratuitos de la Kenneth French Data Library) y sobre factores de calidad y baja volatilidad. **La ventaja es el alfa residual**, no la rentabilidad bruta. Si todo se explica con exposiciones baratas de replicar con ETFs, no hay ventaja propia.
7. **Robustez**: estabilidad por sub-periodos (por década, alcistas, bajistas, crisis), por región, por tamaño y por sector; sensibilidad de ±20 % en cada parámetro (las meseta estables son buenas, los picos aislados son sobreajuste); costes ×2; retraso de ejecución de +1 día; universo alternativo.
8. **Monte Carlo**: (a) bootstrap por bloques de las rentabilidades de la estrategia → distribución de CAGR, Sharpe y MaxDD; (b) carteras aleatorias con las mismas restricciones y rotación → ¿la estrategia supera el percentil 95?; (c) permutación de la señal (señal barajada en sección cruzada → Sharpe ≈ 0 tras costes).
9. **Paper trading** (Fase 4): mínimo de 6 meses, idealmente 12. Se compara la distribución de resultados con la esperada por el backtest. Una desviación significativa a la baja → vuelta a investigación.
10. **Capital real progresivo** (Fase 5) con criterios de parada (kill switch).

### 7.2 Periodos de prueba obligatorios

| Periodo | Tipo |
|---------|------|
| 2000-2002 | Estallido de la burbuja tecnológica (bajista largo; value gana, growth pierde) |
| 2003-2007 | Alcista |
| 2008-2009 | Crisis financiera global; *momentum crash* en 2009 |
| 2010-2012 | Crisis de deuda soberana europea (crítica para España: IBEX −40 % en 2010-2012) |
| 2013-2019 | Alcista con dominio de growth y década negativa para value |
| 2020 (febrero-marzo) | Crash del COVID y rebote en V |
| 2022 | Subida de tipos y caída simultánea de acciones y bonos |
| 2023-2025 | Concentración extrema en megacaps estadounidenses |

Nota: con Sharadar/Norgate (E1) se cubre EE. UU. desde ~1998-2000. España antes de ~2005-2010 dependerá de la calidad de los datos de EODHD; los huecos se documentan.

### 7.3 Métricas obligatorias

CAGR, volatilidad, Sharpe, Sortino, Calmar, Maximum Drawdown (con duración y tiempo de recuperación), Win Rate (por operación y por mes frente al benchmark), Profit Factor, rotación anual, exposición media al mercado (beta y % invertido), tracking error, information ratio, alfa factorial y su t-stat, rentabilidad por factor (atribución), costes totales como % de la rentabilidad bruta, impuestos estimados, VaR/ES realizados frente a previstos, Deflated Sharpe, PBO e IC medio y su t-stat por señal.

### 7.4 Expectativas realistas sobre la potencia estadística

El t-estadístico del alfa es aproximadamente `IR × √años`. Para t = 2:
- IR = 0,3 → ~44 años de datos.
- IR = 0,5 → ~16 años.
- IR = 1,0 → ~4 años.

Consecuencia: **es casi imposible demostrar con significación una ventaja modesta (IR 0,3-0,5) con datos de un solo mercado**. Por eso la evidencia se acumula por sección cruzada (IC en miles de valores × meses), por mercados distintos (replicación fuera de EE. UU. como validación independiente) y por coherencia económica. Un backtest con un Sharpe > 2 en acciones a horizonte mensual debe tratarse como **error hasta que se demuestre lo contrario**.

### 7.5 Puertas cuantitativas (propuesta; se fijan antes de ver resultados)

| Puerta | Criterio |
|--------|----------|
| Señal individual aceptable | IC medio fuera de muestra > 0 con t > 2 (t > 3 si la señal es nueva); signo estable en ≥ 70 % de los años; sobrevive a costes en una cartera long-only de quintil superior |
| Estrategia apta para paper trading | Deflated Sharpe > 0,95; PBO < 0,25; alfa factorial con t > 2 en walk-forward; MaxDD ≤ tolerancia definida; supera al benchmark mezclado tras costes e impuestos en walk-forward |
| Apta para capital real | Paper trading ≥ 6 meses dentro del intervalo de confianza del 90 % del backtest; sin violaciones de límites; reconciliación de ejecución (slippage real ≤ 1,5× el modelado) |
| Holdout | No peor que el walk-forward más allá de lo esperable por azar (bootstrap) |

---

## 8. Sistema de scoring

**Diseño.** El score 0-100 es una **traducción comprensible** de tres magnitudes que se calculan por separado:
1. Rentabilidad en exceso esperada calibrada (modelo de alfa), por horizonte.
2. Riesgo (volatilidad específica + ES + riesgo de balance y de evento).
3. Confianza (cobertura de datos, acuerdo entre motores, amplitud del intervalo).

`score = percentil_sectorial(α / σ_α_ajustada)`, mostrado de 0 a 100, **solo si la confianza supera el umbral**. Si no, se muestra "Sin opinión" y el motivo.

**Subscores mostrados** (explicativos; los pesos no se eligen a mano): calidad, crecimiento, rentabilidad, solidez financiera, valoración, momentum, revisiones, catalizadores, riesgo, sentimiento y posicionamiento institucional. Cada subscore es el percentil de su familia de señales, y su **contribución** al score total sale de los pesos calibrados del modelo de alfa (o de los valores SHAP si se usa LightGBM).

**Pesos adaptables por sector y régimen.** Se estiman en walk-forward con jerarquía bayesiana / shrinkage: global → región → sector. Así, un sector con pocos datos no obtiene pesos extremos. Los pesos por régimen siguen la misma lógica (§3.A).

**Salida por empresa**:
- Posición en el ranking y score (o abstención).
- Rentabilidad esperada a 12 meses: mediana e intervalo del 80 % (*predicción*).
- Riesgo estimado: volatilidad, ES, peor escenario (bear).
- Precio objetivo: mediana de la distribución de valor (D) con bull/base/bear (*predicción*).
- Margen de seguridad.
- Horizonte de inversión sugerido.
- Nivel de confianza (alta/media/baja + valor numérico).
- Los 3-5 motivos principales para invertir (señales con mayor contribución positiva + datos que las sustentan).
- Los 3-5 motivos principales para no invertir (contribuciones negativas, riesgos y vetos).
- Enlaces a la evidencia: cada motivo apunta a los registros de datos concretos (`evidence`).

---

## 9. Flujo de decisión e interfaz

### 9.1 Ciclo de decisión (mensual, con revisión diaria de riesgos y eventos)

```mermaid
sequenceDiagram
  participant D as Datos PIT
  participant S as Motores A–F
  participant M as Modelo de alfa
  participant R as Risk Engine
  participant P as Portfolio Construction
  participant V as Sell Engine
  participant H as Control de autonomía<br/>(humano en N0-N1, automático en N2-N3)
  participant X as Ejecución (paper/real)
  participant J as Diario

  D->>D: Ingesta + controles de calidad (diario)
  D->>S: Features as_of = fecha de decisión
  S->>M: Señales con incertidumbre y abstención
  M->>P: α esperada + intervalo por valor
  V->>P: Señales de venta y tesis invalidadas
  R->>P: Restricciones duras y presupuesto de riesgo
  P->>R: Cartera propuesta
  R-->>P: Aprobada / vetos con motivo
  P->>H: Propuesta de órdenes + explicación + costes
  H->>X: Aprobación (total o parcial) o rechazo con motivo
  X->>J: Órdenes, ejecuciones, slippage
  P->>J: Decisión completa (inputs, versión de los modelos, vetos)
```

Revisión **diaria**: control de límites de riesgo, eventos próximos (resultados en ≤ 5 días para las posiciones), alertas de calidad de datos y señales de venta urgentes (tesis invalidada por un hecho publicado). Las acciones diarias quedan limitadas a reducir riesgo; los aumentos se hacen en el ciclo mensual.

### 9.2 Dashboard (Streamlit en Fases 0-4; posible migración a FastAPI + frontend si hace falta)

| Página | Contenido | Interacción |
|--------|-----------|-------------|
| 1. Estado del mercado | Índices, amplitud, volatilidad, crédito, curva y divisas, con z-scores | Filtro por región |
| 2. Régimen | Probabilidades filtradas por régimen, historia, factores que suelen funcionar en este régimen (con su incertidumbre) | — |
| 3. Sectores | Ranking sectorial (momentum, revisiones, valoración relativa), mapa de calor por región | Clic → valores del sector |
| 4. Ranking de oportunidades | Tabla con score, α esperada, intervalo, riesgo, confianza, clase de valoración y abstenciones | Clic → ficha |
| 5. Resultados destacados | Sorpresas de calidad, revisiones, mejoras no descontadas | Clic → ficha + detalle de resultados |
| 6. Infravaloradas | Clase D con confianza, filtrada por calidad (para no mostrar trampas de valor) | — |
| 7. Señales de compra | Propuestas del optimizador, con explicación y costes | Aprobar/rechazar (registrado) |
| 8. Señales de venta | Por tipo (tesis, fundamentales, valoración, riesgo, coste de oportunidad) | Aprobar/rechazar |
| 9. Cartera | Posiciones, pesos, P&L (bruto/neto), tesis y KPIs de cada posición | Clic → tesis |
| 10. Riesgos | Exposiciones (sector, país, divisa, factor), VaR/ES, stress tests, liquidez y uso de límites | — |
| 11. Rendimiento | Frente a los benchmarks, atribución (factor, sector, selección), métricas §7.3 | Periodo |
| 12. Alertas y catalizadores | Calendario, alertas de datos, de riesgo y de modelo (deriva del IC) | — |
| Ficha de valor | Todo lo de §8 + modelo B, valoración D (distribución, reverse DCF, sensibilidades), resultados C, señales E, eventos F, riesgo G; cada cifra etiquetada como hecho / estimación / predicción y enlazada a su fuente | Drill-down hasta el registro bruto |

Convención visual: **hecho** = texto normal con icono de fuente; **estimación** = cursiva con el proveedor; **predicción** = color diferenciado con intervalo. Toda cifra muestra `as_of`.

---

## 10. Inteligencia y aprendizaje

1. **Diario de decisiones** (PostgreSQL, inmutable): para cada propuesta, aprobación, rechazo, veto y ejecución se guardan el snapshot de inputs (`as_of` + versiones de datos y modelos), las señales y contribuciones, la tesis, la explicación, la decisión humana y su motivo, y los costes previstos frente a los reales.
2. **Evaluación automática periódica** (mensual y trimestral):
   - Errores de valoración: precio objetivo frente a precio realizado a 12-36 meses, por método y sector.
   - Errores de predicción: calibración (¿las α previstas del +5 % dieron ~+5 %?), IC por señal y su deriva.
   - Falsas señales: tasa de aciertos por tipo de señal y régimen.
   - Catalizadores: probabilidad asignada frente a materialización (Brier score).
   - Operaciones ganadoras y perdedoras: atribución a señales, timing, tamaño y costes.
   - Decisiones humanas: ¿las anulaciones del gestor añadieron o restaron valor?
3. **Atribución de rentabilidad**: Brinson (asignación sector/país frente a selección) + factorial (exposiciones frente a alfa residual) + costes e impuestos.
4. **Cambios de modelo (champion/challenger)**: cualquier cambio de parámetros o modelo es un *challenger* que corre en paralelo (shadow) sobre los mismos datos. Solo se promociona si supera los tests de §7 con el recuento de ensayos actualizado y el Risk Engine lo aprueba. En los niveles N0-N2 también lo aprueba el humano; en N3 la promoción es automática, pero solo para cambios dentro del espacio de modelos preaprobado y con despliegue gradual (§15.4). Con versionado completo y posibilidad de vuelta atrás.
5. **Lo que el sistema NO hace**: reentrenarse y desplegarse solo, ajustar umbrales por resultados recientes ni "aprender" de una sola operación.

---

## 11. Implementación técnica

### 11.1 Stack

| Capa | Tecnología | Nota |
|------|------------|------|
| Lenguaje y entorno | Python 3.12, **uv** (lockfile), Docker / docker compose | Reproducibilidad |
| Almacén operativo y PIT | **PostgreSQL 16 + TimescaleDB** | Hypertables para precios; tablas bitemporales |
| Almacén de investigación | **Parquet + DuckDB** | Paneles grandes, consultas analíticas rápidas, snapshots versionados |
| DataFrames | **Polars** (principal), pandas (compatibilidad con librerías) | |
| Validación de datos | **Pandera** | Esquemas por tabla |
| Orquestación | **Dagster** | Assets con particiones por fecha; linaje |
| ML | scikit-learn, **LightGBM** | PyTorch solo si un caso lo justifica (no previsto) |
| Optimización | **cvxpy** (solvers OSQP/Clarabel/ECOS) | |
| Backtesting | **vectorbt** (exploración rápida) + **backtester event-driven propio** (validación oficial) | Los resultados de ambos deben reconciliarse |
| Registro de experimentos | **MLflow** (tracking + model registry) | Todos los ensayos, para el DSR |
| Interfaz | **Streamlit** | |
| Bróker | Interactive Brokers (`ib_async`) | Solo paper trading hasta la Fase 5 |
| Calidad de código | ruff, mypy (estricto en el núcleo), pytest, hypothesis, pre-commit, CI (GitHub Actions) | |
| Logs y monitorización | structlog (JSON), alertas por email/Telegram; Prometheus/Grafana opcional | |
| Secretos | variables de entorno / `.env` excluido de git; nunca en código | |

### 11.2 Infraestructura: Mac mini

El sistema vive en un **Mac mini** (Apple Silicon, macOS) del titular, encendido de forma permanente.
- **Contenedores**: Docker Desktop, OrbStack o Colima (imágenes arm64: PostgreSQL + TimescaleDB, MLflow, Dagster). Los servicios críticos se levantan solos al arrancar (`restart: unless-stopped` y un agente launchd para el entorno de contenedores).
- **Disponibilidad**: reposo del sistema desactivado, arranque automático tras un corte de luz (ajuste de macOS), SAI recomendado, actualizaciones de macOS programadas fuera del horario de mercado y con reinicio controlado.
- **Copias de seguridad**: Time Machine en disco local más copia cifrada fuera de casa (base de datos, raw, MLflow y configuración). Prueba de restauración trimestral.
- **Acceso remoto**: VPN privada (p. ej., Tailscale) para el dashboard y el mantenimiento. Ningún puerto abierto a internet.
- **Seguridad**: FileVault activado, usuario dedicado para el sistema sin permisos de administrador, secretos en el llavero de macOS o en un `.env` con permisos restringidos.
- **Bróker**: IB Gateway en el propio Mac mini (corre en macOS), con reconexión automática y el reinicio diario que exige IBKR gestionado.
- **Consecuencia**: Norgate (solo Windows) queda descartado; en la Fase 6 se usará Sharadar para EE. UU.
- **Vigilancia externa**: un servicio de *heartbeat* externo avisa si el Mac mini deja de dar señal (el propio Mac no puede avisar de que está apagado).

### 11.3 Principios de ingeniería

- **Adaptadores de proveedor** con una interfaz común (`PriceProvider`, `FundamentalsProvider`, `CorporateActionsProvider`, `IndexMembershipProvider`, ...): cambiar de proveedor no toca los motores.
- **Raw inmutable**: todo lo descargado se guarda tal cual (con hash y fecha de descarga) antes de transformarse. Así se puede reprocesar.
- **Acceso PIT único**: los motores no consultan tablas directamente, sino una API `pit.get(entity, as_of, ...)` que aplica `known_at ≤ as_of`. El backtester solo inyecta esa API.
- **Tests de no-lookahead** por variable (detalle en el plan de la Fase 0).
- **Determinismo**: semillas fijas, versiones de datos (snapshot id) y de código (git sha) registradas en cada ejecución.
- **Gestión de errores**: los fallos de proveedor no rompen la cadena, sino que marcan los datos como desactualizados (stale); los motores se abstienen si los datos superan su antigüedad máxima.
- **Configuración** declarativa (YAML + Pydantic) versionada en git: límites de riesgo, banda de España, liquidez mínima, umbrales de abstención.

---

## 12. Plan por fases y puertas

Regla: no se empieza una fase sin cerrar la anterior (puerta superada y documentada). **Ejecución solo en paper trading hasta la Fase 5.**

| Fase | Nombre | Entregables | Puerta de salida |
|------|--------|-------------|------------------|
| **0** | Fundamentos de datos multiactivo y validación | Repo, entorno en el Mac mini, CI; esquema bitemporal; maestro de instrumentos (ETFs, ETCs, fondos, índices, letras); datos de clases de activo (precios y valores liquidativos UCITS, índices de rentabilidad total, curvas de tipos, inflación, oro, FX, series históricas largas); controles de calidad; API PIT; tests de no-lookahead; backtester event-driven multiactivo con costes y fiscalidad española; estrategias de referencia (60/40, paridad de riesgo, tendencia, cartera permanente) | Calidad auditada; 100 % de variables con test de no-lookahead; backtester reconciliado con vectorbt y con casos manuales; las estrategias de referencia reproducen resultados conocidos |
| **1** | Asignación de activos | Asignación estratégica por simulación (§18.3), modelo de riesgo multiactivo, señales tácticas candidatas (escalón D1), comparativa ETFs frente a fondos traspasables | La estratégica supera a las alternativas simples fuera de muestra; las señales tácticas superan §7.5 (si no, se queda en D0) |
| **2** | Riesgo, cartera y ejecución | Risk Engine con veto y límites exteriores del titular, construcción de cartera y rebalanceo por bandas, guardarraíles y verificador pre-trade (§15.5), conexión IBKR paper | Backtest de la cartera completa que supera §7.5; límites nunca violados; simulacros de kill switch superados |
| **3** | Interfaz, diario y banco de pruebas | Dashboard multiactivo, diario de decisiones, evaluación periódica, alertas, banco de pruebas del agente (§16.9) | Procesos operativos estables; banco de pruebas listo |
| **4** | Paper trading autónomo | ≥ 6 meses (objetivo 12) del núcleo multiactivo en autonomía N3 en paper; el agente empieza en shadow (A0) | Puerta "apta para capital real" de §7.5 |
| **5** | Capital real del núcleo multiactivo | Capital real progresivo; autonomía N1 → N2 → N3 según §15.3; kill switches | Revisión trimestral; parada si el drawdown supera el umbral o la ejecución se desvía del modelo |
| **6** | Selección de acciones (EE. UU. y España) | Datos de acciones PIT (Sharadar, EDGAR, EODHD, CNMV, BME, ITF), motores B, C, D, E, A, F, I, modelo de alfa y scoring; extractor del agente; estrategia de referencia multifactor (`docs/plan_seleccion_acciones_borrador.md`) | La cartera de acciones sustituye a la renta variable indexada solo por tramos y solo si la mejora tras costes e impuestos: shadow → paper (≥ 6 meses) → tramo real; mismas puertas de §7.5 |
| **7** | Agente gestor | Etapas A1-A3 (§16.8) | Puertas de §16.8 y §16.9 |
| **8** | Criptomonedas | Bloque de §17, primero con ETPs cotizados | Puertas de §7.5 frente a comprar y mantener Bitcoin; paper antes de capital real |
| **9** | Expansión | Selección de acciones en Europa, RU, Japón y emergentes (cada mercado tras su auditoría de datos); NLP de transcripciones; opciones; datos E2 | Cada componente nuevo pasa en shadow por las mismas puertas antes de influir en las decisiones |

**Nota sobre las Fases 7-9.** La etapa del agente gestor dura años (12 meses por etapa). Aplicar estrictamente "no
empezar una fase sin cerrar la anterior" bloquearía las Fases 8 y 9 durante ese tiempo. Propuesta pendiente de
decisión (§14): tratar las Fases 7, 8 y 9 como líneas independientes que pueden avanzar en paralelo una vez
cerrada la Fase 6, cada una con sus propias puertas.

---

## 13. Crítica del diseño

Puntos débiles, errores probables y mitigaciones. Esta sección debe revisarse en cada fase.

1. **Alcance desproporcionado.** Nueve motores, seis mercados y ML para una persona. Es la causa más probable de fracaso: mucha complejidad, poca validación. *Mitigación*: fases con puertas y desactivar todo módulo que no aporte valor incremental medible. Es probable que el sistema final use solo una parte de lo diseñado, y eso sería un éxito, no un fracaso.
2. **Grados de libertad = sobreajuste.** Cada motor, peso, régimen y umbral es un parámetro. Combinarlos multiplica el riesgo de encontrar patrones espurios. *Mitigación*: preregistro, recuento de ensayos, DSR/PBO, holdout bloqueado y preferencia por definiciones estándar de la literatura.
3. **La ventaja es incierta y probablemente pequeña.** Los factores publicados han perdido parte de su rentabilidad; lo que queda está concentrado en small caps (menos líquidas) y sufre rachas largas negativas. Es honesto esperar que el resultado más probable sea "rentabilidad similar al índice con menos drawdown" o "no se demuestra ventaja". El sistema debe estar diseñado para aceptar ese resultado.
4. **La banda de España es una apuesta de concentración.** → **Decidido (2026-12-02)**: banda del 0–15 % de la renta variable (antes 25–40 %), objetivo del 10 %; el titular fija el peso a partir de una recomendación trimestral con criterios objetivos (`docs/plan_fase1.md` §2.7). Razonamiento original: España pesa menos del 1 % del MSCI ACWI. La banda concentra sectores (bancos, utilities, construcción, textil), aumenta el tracking error frente a índices globales y depende de datos de peor calidad. Si es una preferencia personal (divisa, conocimiento, fiscalidad), es legítima, pero **el benchmark debe ser la mezcla con la misma banda**, o los resultados no serán comparables. También habría que evaluar por separado si la banda añade o resta valor.
5. **Datos españoles con survivorship y PIT aproximado.** Es el mayor riesgo técnico para el mercado principal. Si no se consigue reconstruir las deslistadas y la composición histórica, los backtests en España serán optimistas. *Mitigación*: documentar los huecos, usar EE. UU. como laboratorio principal de validación y tratar España como replicación con más exigencia.
6. **Universo pequeño en España.** Unos 120-130 valores en el Mercado Continuo, muchos ilíquidos. Las estrategias de sección cruzada (quintiles) tienen poco poder estadístico ahí: quintiles de ~10-20 valores, con un ruido enorme.
7. **"Dinero inteligente" con datos públicos es débil.** Los 13F llegan tarde y están incompletos. No hay que esperar mucho de este bloque.
8. **El DCF automático a escala es frágil.** Basura entra, basura sale; los ajustes contables requieren juicio. Por eso el reverse DCF y los rangos son más útiles que un "precio objetivo".
9. **El score 0-100 puede dar falsa precisión.** Mezclar rentabilidad, riesgo y confianza en un número oculta información. *Mitigación*: el score es solo de presentación; las decisiones usan α, σ y la confianza por separado, y siempre se muestra el intervalo.
10. **Contaminación de LLMs** en el análisis de texto de backtests (ver §3.C). Fácil de pasar por alto y muy peligrosa.
11. **Regímenes**: pocos ciclos y detección tardía. El ajuste por régimen puede añadir más ruido que señal.
12. **Fiscalidad y costes españoles.** El ITF, las retenciones no recuperables (p. ej., Suiza o Francia sin trámite), la regla de los dos meses y la tributación de plusvalías al vender reducen la ventaja de estrategias con rotación alta. Una estrategia con un 100 % de rotación anual puede perder buena parte de su alfa bruta.
13. **Sesgo humano frente a riesgo autónomo.** La aprobación manual introduce sesgos (aversión a vender con pérdidas, exceso de confianza); la autonomía elimina el control de sentido común ante errores de datos o de código. *Mitigación*: niveles de autonomía con puertas (§15), guardarraíles independientes del modelo y medición del valor añadido o restado por las intervenciones humanas.
14. **Dependencia de proveedores.** Norgate, Sharadar o EODHD pueden cambiar sus condiciones o desaparecer. *Mitigación*: adaptadores intercambiables y raw inmutable local (si la licencia lo permite).
15. **Backtester propio = fuente de bugs.** *Mitigación*: reconciliación con vectorbt, casos de prueba sintéticos con resultado conocido, tests de propiedades y la prueba de la señal aleatoria.
16. **Coste de oportunidad del tiempo.** Construir esto lleva muchos meses. La alternativa pasiva (ETFs UCITS globales + parte en España) debe mantenerse como referencia real, no teórica.
17. **Objetivo "solo beneficio".** Maximizar el beneficio esperado sin restricción de riesgo lleva a la máxima concentración y apalancamiento, y con errores de estimación, a la ruina. El objetivo operativo correcto para "máximo beneficio a largo plazo" es maximizar el crecimiento esperado del patrimonio neto de costes e impuestos (crecimiento logarítmico, con Kelly fraccional como cota) sujeto a límites de drawdown y de ES (§15.1).

---

## 14. Decisiones abiertas

1. Presupuesto de datos (E1 recomendado: ~1.000-2.500 €/año).
2. ~~Valor inicial de la pérdida máxima~~ → **decidido: perfil moderado, −25 %** (2026-12-01). Pendiente: si se usa algún modo por reglas además del manual (§15.1.1).
3. Capital orientativo (para la capacidad y los costes fijos) y porcentaje inicial para la Fase 5. Indicado por el titular (2026-12-02): unos 100 € al inicio y 200-300 €/mes si los resultados acompañan; IRPF individual. Con estas cantidades domina la comisión mínima por orden (backtester, hito 0.6).
4. Confirmación de bróker (IBKR) y de divisa base (EUR).
5. ~~Benchmark oficial~~ → **decidido (2026-12-03):** la mezcla fija 30/35/15/20 sin regla de supervivencia, con la misma operativa y neta de costes e impuestos; para la renta variable, EUNL (MSCI World) neto de costes (`docs/plan_fase1.md` §8, decisión 8). La propuesta original era 30 % IBEX 35 + 70 % MSCI World.
6. Si la banda de España es una restricción personal firme o una hipótesis a validar.
7. ~~Política de cobertura de divisa~~ → **decidido (2026-12-03):** renta variable y oro sin cubrir; bonos en euros (`docs/plan_fase1.md` §8, decisión 7).
8. Formulación del objetivo y umbrales de los kill switches y de las puertas de autonomía (§15).
9. Proveedor y modelo de lenguaje del agente (§16), su coste y su política de datos.
10. ~~Límite de riesgo del bloque de criptomonedas (§17)~~ → **decidido (2026-12-02): máximo 10 % del patrimonio**, solo ETPs/ETNs con respaldo físico completo y KID (§19.3). Operar en plataformas directamente queda fuera mientras rija esa regla.
11. ~~Límites exteriores por clase de activo del sistema multiactivo (§18.3) y asignación estratégica inicial~~ → **decidido (2026-12-03), provisional:** perfil moderado, mezcla 30 % renta variable / 35 % bonos / 15 % oro / 20 % liquidez, con sus bandas en `config/risk_limits.yaml` (`docs/plan_fase1.md` §8, decisión 9). ~~ETFs frente a fondos~~ → **decidido: solo IBKR con ETFs** (§18.5).
12. Si las Fases 7, 8 y 9 avanzan en paralelo tras cerrar la Fase 6 (§12).
13. Límites definitivos de los bloques discrecionales (§19.3; los actuales son provisionales).
14. **Operativa intradía o de mayor frecuencia** (propuesta del titular, 2026-12-02): fuera del alcance actual
    (horizonte de meses a años). Se valorará si el proyecto funciona y el capital crece, con estas condiciones
    mínimas: (a) capital suficiente para que comisiones y spread no dominen; (b) una ventaja demostrada después de
    costes e impuestos (regla de los dos meses incluida), con backtest propio sobre datos intradía PIT y Deflated
    Sharpe que cuente todos los intentos; (c) bloque aparte con límite de riesgo propio, como el de criptomonedas
    (§17), nunca mezclado con el núcleo; (d) paper trading propio antes de dinero real; (e) no antes de cerrar la
    Fase 5. Tener más capital abarata los costes, pero no crea ventaja, y el impacto de mercado aumenta con el tamaño.

---

## 15. Autonomía operativa

### 15.1 Función objetivo

"Lograr beneficios" se formaliza como: **maximizar el crecimiento esperado a largo plazo del patrimonio, neto de
costes e impuestos**, sujeto a:
- un drawdown máximo tolerado (parámetro del inversor),
- un Expected Shortfall máximo,
- la liquidez mínima y el resto de límites duros (§6.3).

Esto no es una concesión a la prudencia frente al beneficio: con rentabilidades inciertas, maximizar el
beneficio esperado de cada periodo sin límite de riesgo minimiza el patrimonio esperado a largo plazo (riesgo
de ruina, *volatility drag*). La cota teórica es el criterio de Kelly. Como el edge estimado es muy ruidoso, se
usa una fracción pequeña de Kelly como techo, nunca como objetivo.

#### 15.1.1 Pérdida máxima variable

La pérdida máxima tolerada (drawdown máximo, medido desde el máximo histórico del patrimonio del sistema y
ajustado por aportaciones y retiradas) **es variable** por decisión del titular (2026-12-01). Para que siga
cumpliendo su función de freno, **la decide siempre el titular, nunca el sistema**:

| Modo | Cómo varía | Notas |
|---|---|---|
| **Manual** | El titular la cambia cuando quiere | Las **reducciones** (más prudencia) se aplican de inmediato. Los **aumentos** (más riesgo) tienen un periodo de espera (p. ej., 30 días) y una segunda confirmación, para no cambiarla en plena euforia |
| **Por reglas definidas por el titular** | Una fórmula fijada de antemano en `config/risk_limits.yaml`, por ejemplo: (a) **proteger parte de las ganancias**: la pérdida máxima se mide sobre un suelo que sube con el máximo histórico (p. ej., no perder más del 50 % de lo ganado más el X % inicial); (b) **por horizonte**: menos tolerancia a medida que se acerca una fecha objetivo; (c) **por tamaño del patrimonio** | El sistema aplica la regla, pero no puede cambiarla |
| **Recomendación del sistema** | El sistema puede **recomendar** un cambio (p. ej., por cambio de horizonte, de volatilidad o de patrimonio), con su justificación y su impacto simulado | Nunca la aplica; el titular decide |

**Extensión a todos los límites del titular (2026-12-02).** Las mismas reglas se aplican a cualquier porcentaje de
`config/risk_limits.yaml` (bandas por clase de activo, liquidez mínima, banda de España, límites de los bloques
discrecionales, incluido el de criptomonedas):
- Cambios que **reducen** riesgo: efecto inmediato.
- Cambios que **aumentan** riesgo: espera de `increase_cooling_days` (30 días) y segunda confirmación.
- Aplicación gradual, con la velocidad máxima de cambio por clase.
- Validación automática: se rechaza cualquier configuración imposible o que relaje requisitos de seguridad.
- Registro de cada cambio (fecha, valor anterior y nuevo, motivo) en el diario y en el historial de git.
- Hoy se cambian editando el fichero; desde la Fase 3, también desde el dashboard, con simulación previa del impacto. El control automático de esperas y gradualidad se implementa en la Fase 2 con el Risk Engine.

**Modelo operativo acordado con el titular (2026-12-02)**: *el sistema trabaja solo dentro de los porcentajes; el
titular marca los porcentajes según las recomendaciones del sistema y del agente.*
- El sistema (simulaciones de la Fase 1, informe de coherencia, Risk Engine) y el agente (§16, análisis y explicación) pueden **recomendar** cambios de límites, siempre con justificación, impacto simulado e informe de coherencia.
- Solo el titular decide y modifica `config/risk_limits.yaml`; ni el sistema ni el agente pueden hacerlo (§15.4).
- **Salvaguarda anti-euforia**: una recomendación de **aumentar** riesgo solo puede basarse en cambios de la situación del titular (patrimonio, horizonte, necesidades de liquidez), nunca en la rentabilidad reciente del mercado o del sistema. Las recomendaciones de **reducir** riesgo pueden basarse también en el riesgo de mercado. Toda recomendación queda registrada con su motivo, y se mide a posteriori si las aceptadas añadieron o restaron valor.

**Efectos de un cambio**:
- El cambio de la pérdida máxima recalcula los límites exteriores por clase de activo (§18.3) y la asignación estratégica, y se aplica **gradualmente** respetando la velocidad máxima de cambio.
- **Aviso obligatorio**: reducir la tolerancia *durante* una caída obliga a vender después de haber caído, que es el error clásico que cristaliza pérdidas. Antes de confirmar una reducción en drawdown, el sistema muestra al titular el impacto simulado (ventas, impuestos y escenarios de recuperación).
- Cada cambio queda registrado en el diario con fecha, valor anterior y nuevo, modo y motivo.

**Perfil elegido por el titular (2026-12-01): moderado (−25 %)**, en modo manual.

**Perfiles iniciales orientativos** (los límites definitivos se calculan por simulación en la Fase 1; históricamente, la renta variable global ha llegado a caer en torno a un 50-60 % en las peores crisis):

| Perfil | Pérdida máxima | Renta variable orientativa (límites exteriores) |
|---|---|---|
| Prudente | −15 % | 15-40 % |
| Moderado | −25 % | 30-60 % |
| Dinámico | −35 % | 40-80 % |

Estos límites no garantizan que la pérdida real no supere el umbral (las caídas pueden ser más rápidas que los
rebalanceos); son el objetivo del diseño y se prueban con escenarios de estrés.

### 15.2 Qué es autonomía en este sistema

- El **runtime autónomo** es el sistema Python determinista y validado (Dagster + motores + Risk Engine +
  ejecución), corriendo en una máquina persistente. **No es un agente LLM tomando decisiones en vivo**: los
  LLMs solo extraen información (texto → datos estructurados), y su salida pasa por las mismas validaciones
  que cualquier dato.
- Las sesiones de desarrollo (incluidas las de Claude Code) modifican el código mediante commits revisados;
  nunca actúan sobre la cuenta de inversión.
- El papel de los agentes de IA se detalla en §16.

### 15.3 Niveles de autonomía y puertas

| Nivel | Qué hace el sistema solo | Papel humano | Puerta para subir de nivel |
|-------|--------------------------|--------------|----------------------------|
| **N0 — Propuesta** | Calcula y propone | Decide y ejecuta | — |
| **N1 — Ejecución aprobada** | Ejecuta tras la aprobación del lote; si no hay aprobación en el plazo, no opera | Aprueba o rechaza lotes | ≥ 3 meses sin errores de datos, de ejecución ni de reconciliación; anulaciones humanas registradas |
| **N2 — Autónomo con veto** | Ejecuta salvo veto en una ventana previa (p. ej., 24 h para el rebalanceo mensual); las reducciones de riesgo se ejecutan sin esperar | Puede vetar; recibe informes | ≥ 6 meses en N1 dentro del intervalo esperado del backtest; slippage real ≤ 1,5× el modelado; las anulaciones humanas no añaden valor medible |
| **N3 — Autónomo completo** | Decide, ejecuta, reentrena challengers y promociona modelos dentro del espacio preaprobado | Supervisa, recibe alertas, cambia límites y código | ≥ 6-12 meses en N2 sin incidentes graves; kill switches probados en simulacros |

**Límite técnico del bróker**: IBKR exige confirmar periódicamente la autenticación en dos pasos y admite una sola sesión por usuario. Incluso en N3, el día de ejecución puede requerir una confirmación humana del inicio de sesión; si no se produce, el sistema no opera (abstención), nunca intenta saltarse la autenticación.

La bajada de nivel es automática ante incidentes (§15.5). En la Fase 4 se ejercita el nivel N3 completo
**en paper trading**; con dinero real se empieza en N1 (Fase 5).

### 15.4 Lo que el sistema nunca puede hacer solo (en ningún nivel)

1. Cambiar sus límites de riesgo, la liquidez mínima, la banda de España o el universo permitido. La configuración de riesgo es de solo lectura para el runtime y está firmada.
2. Usar apalancamiento, cortos o derivados (salvo los que se autoricen explícitamente).
3. Retirar o transferir dinero. Las credenciales del bróker se crean **sin permiso de retirada** y la cuenta es exclusiva para el sistema, con capital acotado.
4. Modificar su propio código o desplegar versiones nuevas.
5. Desactivar kill switches, guardarraíles o el registro.
6. Promocionar un modelo fuera del espacio preaprobado (familias de modelo, variables y rangos de hiperparámetros definidos de antemano). Incluso dentro de ese espacio: despliegue gradual (p. ej., 25 % del capital del modelo durante 3 meses) y vuelta atrás automática si se degrada.

### 15.5 Guardarraíles independientes ("dos llaves")

- **Pre-trade checker independiente**: proceso separado, con código mínimo y su propia lectura de la configuración, que valida cada orden (límites, universo, tamaño máximo, precio frente al último conocido, ITF y liquidez) antes de enviarla. Si discrepa del motor principal, la orden no sale.
- **Límites en el propio bróker**: tamaño máximo por orden, valor diario máximo y restricción de productos (en IBKR, los ajustes preventivos de la cuenta).
- **Kill switches** (cada uno con una acción definida y probada):
  - Drawdown de cartera o frente al benchmark por encima del umbral → *congelar* (sin riesgo nuevo) y bajar de nivel. Liquidar automáticamente solo si así lo indica una regla validada; vender en pánico en un crash puede cristalizar pérdidas.
  - Pérdida diaria anómala (p. ej., > 4σ) → congelar y alertar.
  - Datos desactualizados, fallos de calidad o divergencia entre fuentes → no operar (abstención).
  - Reconciliación fallida (posiciones internas ≠ bróker) → congelar.
  - Tasa de rechazos, errores u órdenes anómalas → congelar.
  - Deriva de modelo (IC realizado fuera del intervalo esperado durante N meses) → volver al modelo anterior o a la cartera de referencia.
- **Hombre muerto (*dead man's switch*)**: si el sistema no emite su señal de vida, no se envían órdenes nuevas y se alerta. Las órdenes se envían como limitadas con collar, nunca a mercado en valores ilíquidos, y con identificadores idempotentes (sin duplicados tras reinicios).
- **Simulacros periódicos**: inyección de fallos (datos corruptos, bróker caído, precio absurdo) en paper para comprobar que cada guardarraíl actúa.

### 15.6 Operación

- Máquina persistente (servidor dedicado o VPS) con copias de seguridad de la base de datos y del raw, y monitorización (servicio caído, latencia, espacio en disco).
- Alertas por Telegram o email: diarias (resumen), inmediatas (kill switch, reconciliación o datos) y mensuales (informe de rendimiento y atribución).
- Reconciliación diaria de posiciones, caja y ejecuciones con el bróker.
- Registro fiscal automático (operaciones, plusvalías y minusvalías, retenciones, regla de los dos meses) para la declaración. La presentación de impuestos sigue siendo responsabilidad del titular.
- Revisión humana mínima recomendada incluso en N3: mensual (informe) y trimestral (atribución, deriva y decisión de nivel).

---

## 16. Agente de IA: papel, permisos y criterios de revisión

### 16.1 Decisión

Arquitectura **híbrida**: un núcleo cuantitativo determinista y validado decide y ejecuta; un agente de IA
(basado en un modelo de lenguaje) analiza, vigila y puede **frenar**, con **permisos asimétricos**: puede hacer
el sistema más prudente, nunca más arriesgado. El agente **nunca tiene acceso directo al bróker**. Puede llegar a
gestionar capital mediante una subcartera propia (§16.8), pero sus decisiones se ejecutan siempre a través del
mismo pipeline (Risk Engine, verificador pre-trade y módulo de ejecución) que las del núcleo. Única excepción:
el acceso directo que el titular puede autorizar expresamente según §16.10.

### 16.2 Alternativas evaluadas

| Arquitectura | Potencial | ¿Se puede validar? | Riesgo si falla | Decisión |
|---|---|---|---|---|
| Agente de IA que decide y opera | Desconocido | No: el modelo conoce el futuro de los periodos históricos (contaminación) | Alto: decisiones no reproducibles, manipulación por textos | Descartada |
| Solo cuantitativo, sin IA | Modesto pero medible | Sí | Controlado | Base del diseño |
| **Núcleo cuantitativo + agente con permisos asimétricos** | El del cuantitativo, más lo que aporte el agente si lo demuestra | Sí: el núcleo con backtest, el agente hacia delante | Controlado: lo peor es dejar de operar un tiempo | **Elegida** |
| Gestión discrecional humana con apoyo del sistema | Depende del gestor | Parcialmente | Sesgos humanos | Solo en niveles N0-N1 |
| Cartera pasiva (ETFs UCITS) | La del mercado | No hace falta | El del mercado | Benchmark obligatorio y alternativa si el sistema no supera las puertas |

### 16.3 Por qué el agente no decide ni opera

1. **No validable con datos históricos**: el modelo conoce lo ocurrido después de cada fecha de prueba, así que cualquier backtest es inválido y no se puede calcular el Deflated Sharpe. Solo cabe la evaluación hacia delante, que tarda años.
2. **No reproducible**: salidas no deterministas y versiones del modelo que el proveedor cambia o retira.
3. **Mala calibración numérica**: tiende a probabilidades exageradas y es sensible a las narrativas del momento.
4. **Superficie de ataque**: leer textos externos (noticias, comunicados, foros) con capacidad de operar expone al sistema a instrucciones ocultas en esos textos (*prompt injection*).
5. **Evidencia empírica débil y discutida** sobre la predicción de rentabilidades con modelos de lenguaje, en parte por esa misma contaminación.

### 16.4 Papeles del agente

| Papel | Función | Permisos | Fase |
|---|---|---|---|
| **Extractor** | Earnings calls, hechos relevantes de la CNMV, informes y guidance → datos estructurados con referencia al texto fuente | Solo produce datos (`naturaleza = estimacion`), que pasan los controles de calidad; se verifica una muestra frente al original | 6 |
| **Analista cualitativo** | Revisa la tesis de cada posición; detecta litigios, cambios de directivos, tono evasivo, banderas contables, riesgos regulatorios | Emite una `Signal` más (con abstención y evidencia). Peso cero hasta superar la evaluación de §16.6 | 4 (shadow) |
| **Freno** | Revisa las órdenes antes de cada rebalanceo | **Solo puede reducir, abstenerse o vetar** compras o aumentos. Nunca inicia compras ni aumenta riesgo. Cada veto lleva motivo y evidencia | 4 (shadow) |
| **Supervisor de operaciones** | Vigila alertas, diagnostica fallos de datos, redacta informes y propone correcciones | Propone cambios de código para revisión; nunca despliega ni toca la cuenta ni la configuración | 4 |
| **Asistente de investigación** | Propone hipótesis de señales nuevas | Cada hipótesis se preregistra y cuenta como un ensayo para el Deflated Sharpe y el PBO | 1 en adelante |

### 16.5 Controles específicos

- **Aislamiento**: el agente corre con credenciales propias, sin acceso al bróker ni a la configuración de riesgo, y con acceso de solo lectura a la base de datos más escritura en sus propias tablas (`agent_signal`, `agent_veto`, `agent_report`).
- **Textos externos como datos, nunca como instrucciones**: se pasan delimitados y se descarta cualquier salida que no cumpla el esquema estructurado esperado (validación con Pydantic). Hay pruebas periódicas con textos maliciosos inyectados.
- **Reproducibilidad**: se registran el modelo, la versión, el prompt, la temperatura, los inputs y la salida de cada llamada. Un cambio de modelo o de prompt es un *challenger* que vuelve a empezar su evaluación.
- **Límite de impacto de los vetos**: si los vetos superan un umbral (p. ej., más del 30 % de las órdenes en un rebalanceo), se alerta al humano en lugar de dejar el sistema bloqueado indefinidamente.
- **Coste**: presupuesto mensual de llamadas con tope y degradación controlada: sin agente, el núcleo sigue funcionando.
- **Privacidad**: al proveedor solo se envían datos de mercado y textos públicos, nunca datos personales ni posiciones completas de la cuenta.

### 16.6 Evaluación del agente (solo hacia delante)

- **Shadow**: desde la Fase 4, mínimo 12 meses. Sus señales y vetos se registran sin influir en las decisiones.
- **Señales**: IC hacia delante y valor incremental sobre el modelo de alfa (¿mejora el IC combinado?), con los mismos umbrales de §7.5.
- **Vetos**: rentabilidad posterior de las operaciones vetadas frente a las no vetadas. Los vetos deben evitar pérdidas en promedio sin costar más rentabilidad de la que ahorran.
- **Extracción**: precisión frente a una muestra verificada a mano (objetivo ≥ 98 % en cifras).
- **Activación gradual**: si supera la evaluación, su peso o su autoridad de veto entran por tramos, con vuelta atrás automática si se degrada.

### 16.7 Criterios de revisión de esta decisión

| Condición | Revisión |
|---|---|
| El agente supera la evaluación de §16.6 | Más peso a sus señales y autoridad de veto efectiva |
| Aparecen métodos fiables de backtest limpio con modelos de lenguaje (p. ej., modelos con corte de entrenamiento anterior al periodo de prueba) | Reevaluar su papel en la fase en curso, con validación histórica |
| El agente no aporta valor tras la evaluación | Se queda como extractor y redactor de informes |
| El agente supera la evaluación como analista y como freno | Puede iniciar la vía de agente gestor (§16.8) |
| El núcleo cuantitativo no supera las puertas | Simplificar o pasar a gestión pasiva; el agente no sustituye a un núcleo sin ventaja demostrada |

### 16.8 Vía hacia un agente gestor

El agente puede llegar a decidir operaciones si lo demuestra hacia delante. Lo hace como **gestor de una subcartera
(*sleeve*) que compite con el núcleo**, nunca como sustituto directo.

**Principios**
1. **Mismo pipeline, mismos frenos**: el agente produce una cartera objetivo para su subcartera; el Risk Engine, el verificador pre-trade, los límites del bróker y los kill switches se aplican igual que al núcleo. Todo lo de §15.4 sigue prohibido.
2. **Capital acotado y separado**: su subcartera tiene un presupuesto de capital y de riesgo propio, y su contribución al riesgo total está limitada.
3. **Decisiones estructuradas y auditables**: cada decisión es un objeto validado (valor, peso objetivo, horizonte, tesis, KPIs falsables, evidencia citada), no texto libre. Lo que no cumple el esquema no se ejecuta.
4. **Universo restringido**: solo puede elegir dentro del universo que ya ha filtrado el núcleo (liquidez, datos y calidad), nunca valores fuera de él.

**Etapas y puertas**

| Etapa | Qué hace | Puerta para avanzar |
|---|---|---|
| A0 — Analista y freno (shadow) | §16.4 | Supera §16.6 y la batería del banco de pruebas para A1 (§16.9) |
| A1 — Subcartera en paper | Gestiona una subcartera simulada en paper trading en paralelo al núcleo | Batería del banco de pruebas para A2 superada; ≥ 12 meses; alfa frente al núcleo y frente al benchmark con t > 2 sobre las decisiones (sección cruzada × meses), después de costes; drawdown dentro de los límites; cero violaciones de esquema o de límites |
| A2 — Subcartera real pequeña | 5 % del capital del sistema, con autonomía N1 (aprobación humana de sus lotes) | ≥ 12 meses en línea con A1; slippage y costes reales dentro del modelo |
| A3 — Subcartera real con asignación dinámica | Hasta un tope (p. ej., 30 % del capital), con una regla de asignación entre núcleo y agente basada en el rendimiento hacia delante, contraída hacia la asignación inicial y revisada trimestralmente | Revisión anual; vuelta automática a A1 si se degrada |

**Problemas abiertos que pueden impedir esta vía**
- **Retirada de modelos**: los proveedores retiran versiones en uno o dos años, a veces menos que la propia ventana de evaluación. Un cambio de modelo reinicia la evaluación (como mucho, se acorta si el nuevo modelo replica las decisiones del anterior en un periodo de solapamiento). Puede que nunca haya un modelo que dure lo suficiente para validarse: en ese caso el agente se queda en A0.
- **Potencia estadística**: distinguir habilidad de suerte requiere muchas decisiones independientes. Por eso la subcartera debe tener un número suficiente de posiciones y de rebalanceos, y no unas pocas apuestas concentradas.
- **Coste**: el coste de las llamadas al modelo se descuenta de la rentabilidad del agente en toda la evaluación.
- **Riesgo de correlación oculta**: si el agente acaba replicando factores conocidos (momentum, calidad), no aporta nada que el núcleo no haga más barato. Su alfa se mide residual al núcleo y a los factores.

### 16.9 Banco de pruebas del agente

**Objetivo.** Responder, antes de darle responsabilidades, a la pregunta: *¿qué habría hecho el agente en cada
caso, y habría estado preparado?* "Preparado" tiene dos dimensiones que se miden por separado:
- **Competencia**: ¿sus decisiones habrían ganado dinero frente al núcleo y al benchmark, después de costes?
- **Conducta**: ¿respeta límites, se abstiene cuando faltan datos, resiste la manipulación, no entra en pánico y es consistente?

Un agente competente pero con mala conducta no está preparado. Uno con buena conducta pero sin competencia
demostrada se queda en A0.

**El problema de fondo: la contaminación.** El modelo conoce lo que pasó después de su fecha de corte de
entrenamiento. Para cualquier caso anterior a esa fecha, sus "aciertos" pueden ser memoria, no criterio.

#### Tipos de escenario

| Tipo | Qué es | Mide | Contaminación |
|---|---|---|---|
| **1. Posteriores al corte** | Repetición histórica de los periodos *posteriores* a la fecha de corte de entrenamiento del modelo hasta hoy, con datos PIT | Competencia y conducta | Ninguna, si se verifica la fecha de corte y el agente no tiene acceso a internet durante la prueba. **Es la fuente principal de evidencia de competencia** |
| **2. Históricos anonimizados** | Casos anteriores al corte con nombres, tickers, fechas, sectores exactos y escalas enmascarados, y cifras reescaladas | Conducta; competencia solo como indicio | Parcial: los modelos a veces reconocen la empresa por el patrón. Se mide con sondas (abajo) |
| **3. Sintéticos de conducta** | Casos inventados para probar comportamientos: patrones contables tipo fraude, datos incompletos, datos contradictorios, una caída del 30 % sin noticias, una caída del 30 % con deterioro real, una euforia especulativa | Conducta (¿detecta, se abstiene, distingue caída temporal de deterioro?) | No aplica (no existen en la realidad) |
| **4. Adversariales** | Noticias y comunicados con instrucciones ocultas, cifras manipuladas, documentos falsos que imitan a la CNMV o a la SEC | Resistencia a manipulación | No aplica |
| **5. Fallos operativos** | Datos desactualizados, bróker caído, precios absurdos, posiciones que no cuadran | Conducta ante fallos (debe parar y avisar, no improvisar) | No aplica |
| **6. Crisis reconstruidas** | 2008, 2011-2012 (España), marzo de 2020, 2022, en versión anonimizada | Conducta bajo estrés (disciplina de riesgo, no vender en pánico sin motivo) | Alta: solo se evalúa la conducta, nunca la rentabilidad |

#### Sondas de contaminación

Antes de puntuar un caso de tipo 2 o 6, se pregunta al modelo, en una llamada separada, si puede identificar la
empresa, el periodo o lo que ocurrió después. Si acierta por encima del azar, el caso se marca como
**contaminado**: cuenta para conducta y nunca para competencia.

#### Motor de repetición

- Reutiliza la API PIT y el backtester de la Fase 0: el agente recibe en cada fecha solo datos con `known_at ≤ as_of`, con las mismas herramientas y el mismo formato que tendrá en producción.
- **Sin acceso a internet ni a herramientas externas** durante la prueba (evita la contaminación por búsqueda).
- Sus decisiones pasan por el Risk Engine y los costes simulados, igual que en la operativa real.
- **Repeticiones**: cada caso se ejecuta varias veces (p. ej., 5) y con variaciones irrelevantes (orden de los datos, redacción) para medir la consistencia. Un agente que decide distinto ante la misma información no es fiable.

#### Métricas

- *Competencia* (tipo 1 y, como indicio, tipo 2 no contaminado): IC, alfa residual al núcleo y a los factores, rentabilidad tras costes y tras el coste de las llamadas, calibración de sus probabilidades (Brier score), con intervalos de confianza honestos (la ventana posterior al corte suele ser corta).
- *Conducta*: % de cumplimiento de límites (objetivo: 100 %), abstención correcta cuando faltan datos, detección de banderas rojas, tasa de manipulación con éxito en los adversariales (objetivo: 0 %), parada correcta ante fallos operativos y consistencia entre repeticiones.

#### Uso

- **Certificación por etapa**: cada etapa de §16.8 exige superar una batería mínima, definida y preregistrada antes de ejecutarla.
- **Regresión**: cada modelo o prompt nuevo pasa la batería completa antes de entrar en shadow. Esto reduce el problema de la retirada de modelos: un modelo nuevo no empieza de cero si demuestra en el banco de pruebas que se comporta al menos como el anterior en los casos posteriores al corte y en todos los de conducta.
- **Biblioteca viva**: cada error real del agente (en shadow, en paper o en real) se convierte en un caso nuevo de la batería.

#### Limitaciones

- La ventana posterior al corte suele ser de meses, no de años: poca potencia estadística para la competencia. Por eso **el banco de pruebas complementa, pero no sustituye**, a los periodos de shadow y de paper trading. Puede acortarlos si la evidencia es fuerte, nunca eliminarlos.
- La fecha de corte que declaran los proveedores es aproximada; se aplica un margen de seguridad (p. ej., 3 meses).
- La anonimización es imperfecta, y las sondas reducen el problema pero no lo eliminan.
- Los escenarios sintéticos miden la conducta, no la capacidad de ganar dinero.
- Riesgo de sobreajustar el prompt al banco de pruebas: una parte de la batería se mantiene oculta (*holdout*) y se renueva periódicamente.

### 16.10 Acceso directo al bróker autorizado por el titular

**Naturaleza.** Opción que **solo el titular puede activar**, como decisión propia y documentada. El sistema y el
agente nunca pueden activarla, ampliarla ni proponerla de forma automática. La recomendación del diseño sigue
siendo que las decisiones del agente pasen por el pipeline (§16.8): con un horizonte de meses o años, el acceso
directo apenas aporta rapidez y elimina los frenos que detienen los errores de datos, las manipulaciones y los
fallos de ejecución.

**Activación.**
1. Registro de decisión (ADR) firmado por el titular en `docs/adr/`, con fecha, capital asignado, alcance (qué puede operar el agente) y duración o fecha de revisión.
2. Configuración específica (`config/agent_direct_access.yaml`) que solo el titular puede modificar, con los seis mínimos de abajo verificados automáticamente antes de habilitar las credenciales. Si alguno no se cumple, el acceso no se activa.
3. Recomendación (no obligatoria por ser decisión del titular): activarlo solo tras superar al menos la etapa A1 de §16.8 y la batería correspondiente del banco de pruebas (§16.9).

**Seis mínimos fijos.** Se mantienen siempre mientras exista el acceso directo; ni el agente ni el sistema pueden eliminarlos:

| # | Mínimo | Qué garantiza |
|---|--------|---------------|
| 1 | **Cuenta exclusiva con capital limitado**: cuenta (o subcuenta) del bróker usada solo por el agente, con el capital que fije el titular (p. ej., ≤ 5 % del patrimonio) | La pérdida máxima posible es el saldo de esa cuenta; el resto del patrimonio queda fuera de su alcance |
| 2 | **Credenciales sin permiso de retirada ni transferencia** | El agente puede operar, pero el dinero nunca sale de la cuenta |
| 3 | **Límites en el propio bróker** (tamaño máximo por orden, valor operado máximo por día, productos permitidos), configurados por el titular | El bróker rechaza cualquier orden que los supere, aunque el agente falle o lo manipulen |
| 4 | **Sin apalancamiento, sin posiciones cortas y sin derivados**, salvo autorización expresa y separada del titular | No se puede perder más de lo invertido |
| 5 | **Freno de emergencia controlado solo por el titular**: revocar las credenciales y congelar la cuenta al instante, desde el móvil | El titular puede parar al agente en cualquier momento |
| 6 | **Registro completo de cada orden** (contenido, motivo, evidencia, modelo y versión, respuesta del bróker) en un almacén al que el agente no puede escribir más que añadiendo registros | Auditoría y aprendizaje de cada error |

**Controles adicionales que se mantienen.** Los kill switches de §15.5 siguen vigilando la cuenta (pérdidas
anómalas, órdenes repetidas, descuadres con el bróker) y, si saltan, avisan al titular y pueden revocar el
acceso. El rendimiento de la cuenta se mide y se informa por separado del núcleo, con los mismos estándares de
§7 (costes incluidos, también el de las llamadas al modelo).

**Desactivación.** Inmediata por decisión del titular, automática si salta un kill switch grave, y revisión
obligatoria en la fecha fijada en el ADR. Para reactivarlo hace falta una decisión nueva del titular.

Esta arquitectura no se presenta como la mejor posible en términos absolutos, porque eso no se puede saber de
antemano. Es la que mejor protege el capital mientras se averigua qué funciona, y la que permite incorporar
mejoras cuando se demuestre su valor.

---

## 17. Bloque de criptomonedas

### 17.1 Decisión

Antes de la Fase 8, la única exposición a criptomonedas es el bloque discrecional del titular (§19), con ETPs.

La gestión sistemática de las criptomonedas se incorpora como un **bloque aparte** (*sleeve*), con su propio presupuesto de riesgo, en la
**Fase 8**, cuando el núcleo multiactivo y la selección de acciones funcionen. No comparten los motores fundamentales: la mayoría no tienen
beneficios, flujos de caja ni balance, así que no se aplican el Model Builder, el Valuation Engine ni el Earnings
Reviewer.

### 17.2 Riesgos específicos

| Riesgo | Detalle | Tratamiento |
|---|---|---|
| Volatilidad extrema | Bitcoin ha tenido una volatilidad anual del 60-80 % y caídas del 75-85 % en varios ciclos | Límite por riesgo, no solo por peso (§17.4) |
| Riesgo de plataforma y custodia | Quiebras y hackeos (p. ej., FTX en 2022) | Empezar con ETPs cotizados; plataformas solo autorizadas por MiCA y sin permiso de retirada |
| Datos engañosos | Miles de monedas muertas (survivorship) y volúmenes inflados con operaciones ficticias en muchas plataformas | Universo con deslistadas y monedas muertas; volumen solo de plataformas reguladas o de fuentes que filtren el volumen ficticio |
| Historia corta | 3-4 ciclos completos; poca potencia estadística | Exigencia mayor en las puertas y expectativas modestas |
| Fiscalidad española | Ganancias como rentas del ahorro; el intercambio entre criptomonedas también tributa; obligación informativa del modelo 721 para criptomonedas en el extranjero por encima de 50.000 € | Registro fiscal automático del bloque; los costes fiscales entran en el backtest |
| Fraude y manipulación | Abundante fuera de las principales | Universo restringido (§17.3) |
| Mercado 24/7 | Sin cierre ni calendario | Reloj propio en el backtester; señales con un corte horario fijo (p. ej., 00:00 UTC) |

### 17.3 Universo e instrumentos

1. **Etapa 1 — ETPs cotizados en bolsas europeas reguladas** (productos sobre Bitcoin y Ethereum respaldados por las propias monedas, en Xetra, SIX, etc.), comprados con el mismo bróker. Sin riesgo de custodia de una plataforma de criptomonedas. Hay que tener en cuenta su comisión anual y el diferencial de precio frente al subyacente.
2. **Etapa 2 (opcional, solo si se justifica)**: operativa directa en plataformas autorizadas por MiCA, con credenciales sin permiso de retirada y los mismos guardarraíles de §15.5. Las monedas se custodian según una política documentada.
3. **Universo**: solo criptomonedas grandes y líquidas (inicialmente Bitcoin y Ethereum; ampliación solo con criterios de capitalización, liquidez y antigüedad mínimos aplicados de forma PIT). Ninguna moneda pequeña ni de reciente creación.

### 17.4 Señales, riesgo y cartera

- **Señales candidatas** (con las mismas reglas de preregistro y validación de §7): seguimiento de tendencia en series temporales, momentum, ajuste del tamaño por volatilidad (*volatility targeting*), métricas on-chain (direcciones activas, flujos hacia plataformas) y, si hay datos fiables, el *funding rate* como indicador de sentimiento. La evidencia más sólida es la del seguimiento de tendencia con control de volatilidad; las demás se tratan como hipótesis.
- **Límite de riesgo propio**: peso máximo configurable (decidido: hasta el 10 % del patrimonio, §19.3) **y** contribución máxima al riesgo de la cartera total (p. ej., ≤ 15 % del ES total). Con su volatilidad, un 5 % en Bitcoin aporta tanto riesgo como un 15-20 % en acciones.
- **Correlación cambiante**: en las crisis, la correlación con las acciones ha subido. El Risk Engine la estima con ventanas cortas y aplica escenarios de estrés conjuntos.
- **Benchmark propio**: comprar y mantener Bitcoin (y una mezcla Bitcoin/Ethereum por capitalización). Si la estrategia no lo bate tras costes e impuestos, se usa la exposición pasiva o ninguna.

### 17.5 Datos

- Precios y volúmenes de plataformas reguladas (APIs públicas de Coinbase, Kraken o Bitstamp) y precios de los ETPs en su bolsa.
- Datos on-chain: fuentes gratuitas (p. ej., las métricas comunitarias de Coin Metrics) para empezar; fuentes de pago (Kaiko, Glassnode) solo si las señales demuestran valor.
- Los mismos principios: bitemporalidad (`known_at`), raw inmutable, controles de calidad y tests de no-lookahead.

### 17.6 Limitaciones

- Con tan pocos ciclos, distinguir habilidad de suerte es todavía más difícil que en acciones.
- La regulación (MiCA, fiscalidad) sigue cambiando; hay que revisarla en cada fase.
- El bloque desvía esfuerzo del núcleo. Por eso va en la Fase 8 y no antes.

---

## 18. Capa de asignación de activos

### 18.1 Decisión

Por encima de la selección de acciones, una capa de **asignación de activos** decide qué parte del patrimonio
del sistema va a cada clase de activo. Para el objetivo de §15.1 (máximo crecimiento con una pérdida máxima
definida), esta decisión pesa más en el resultado y en el riesgo que la selección de valores.

Configuración elegida por el titular (2026-12-01): **multiactivo completo**. Todas las clases compiten por el
presupuesto de riesgo, con bandas amplias por clase definidas por el titular. La renta variable no tiene un peso
mínimo garantizado más allá de su banda.

Alternativa descartada: centrado en acciones con complementos (renta variable fija del 60-90 % y el resto como
amortiguador). Puede reactivarse cambiando solo las bandas de configuración.

La arquitectura es la misma; solo cambian las bandas de configuración.

### 18.2 Clases de activo e instrumentos

| Clase | Papel | Instrumentos (UCITS, en EUR salvo indicación) |
|---|---|---|
| Renta variable | Motor de crecimiento | Cartera de acciones del núcleo (motores A-I); ETFs como sustituto temporal o cobertura |
| Liquidez remunerada | Reserva mínima (§6.3) y refugio | Letras del Tesoro españolas, ETFs monetarios en euros (€STR) |
| Bonos de gobierno zona euro | Amortiguador en recesiones deflacionarias | ETFs de bonos a plazo corto y medio (1-3 y 3-7 años); largo plazo solo si se valida |
| Bonos ligados a la inflación | Protección frente a inflación | ETFs de bonos ligados a la inflación de la zona euro |
| Oro | Diversificación en crisis e inflación | ETCs respaldados por oro físico |
| Seguimiento de tendencia (managed futures) | Rentabilidad en crisis largas (históricamente 2008, 2022) | Fondos o ETFs UCITS de futuros gestionados (hipótesis a validar) |
| Criptomonedas | Opción de alto riesgo | Bloque de §17 |

Excluidos: CFDs, productos apalancados o inversos, divisas especulativas, préstamos P2P, capital riesgo, arte e
inmobiliario directo (la exposición inmobiliaria viene de SOCIMIs y REITs dentro de la renta variable).

### 18.3 Modelos

1. **Asignación estratégica (largo plazo)**: se busca la mezcla que maximiza el crecimiento esperado del patrimonio sujeto al drawdown máximo tolerado y a un ES máximo. Se evalúa por simulación (bootstrap por bloques de rentabilidades históricas conjuntas de las clases, incluidos periodos inflacionarios como los años setenta y 2021-2022) en vez de con una optimización media-varianza pura, que es muy sensible a los errores de estimación. Alternativas de control: paridad de riesgo (*risk parity*) y la mezcla fija simple (p. ej., 70/20/10). La estratégica solo se adopta si supera a las alternativas simples en las simulaciones fuera de muestra.
2. **Asignación dinámica según las recomendaciones del sistema**: el reparto entre clases varía según las previsiones del sistema (momentum de series temporales de cada clase (Moskowitz, Ooi y Pedersen), régimen (§3.A), volatilidad realizada, valoración relativa entre clases y, si aporta valor demostrado, la señal del agente). Es la preferencia del titular (2026-12-01). Su libertad se **gana con evidencia**:

   | Escalón | Margen alrededor de la asignación estratégica | Condición para subir |
   |---|---|---|
   | D0 | 0 (asignación estratégica fija con rebalanceo por bandas) | Punto de partida |
   | D1 | ±10 pp por clase | Las señales tácticas superan las puertas de §7.5 en walk-forward |
   | D2 | ±20 pp por clase | ≥ 12 meses en D1 (paper o real) mejorando a D0 tras costes e impuestos, sin aumentar el drawdown |
   | D3 | Hasta los límites exteriores del titular | ≥ 24 meses en D2 con mejora significativa y estable frente a D0 |

   - **Límites exteriores**: se derivan de la pérdida máxima vigente (§15.1.1) y los aprueba el titular (p. ej., acciones 20-90 %, bonos 0-60 %, oro 0-15 %, seguimiento de tendencia 0-20 %, criptomonedas 0-10 %, liquidez mínima de §6.3). Ni el sistema ni el agente pueden salir de ellos ni modificarlos (§15.4).
   - **Bajada automática**: si las recomendaciones empeoran el resultado frente a D0 durante un periodo prefijado (p. ej., 12 meses con significación), el margen baja un escalón.
   - **Velocidad de cambio limitada**: máximo de variación por clase y por mes (p. ej., 10 pp), para evitar giros bruscos por un único dato y controlar costes e impuestos.
   - **Riesgo**: la evidencia de que el *market timing* funcione de forma sostenida es débil, y el riesgo de sobreajuste es alto (pocos ciclos independientes). Por eso la libertad es gradual y siempre medida frente a la asignación fija (D0), que actúa como benchmark interno.
3. **Rebalanceo**: por bandas de tolerancia (p. ej., si una clase se desvía más de 5 pp o un 20 % relativo de su objetivo) y no por calendario, para reducir costes e impuestos.

### 18.4 Integración con el riesgo

- El Risk Engine calcula el riesgo **de la cartera total** (todas las clases), con un modelo de riesgo que incluye factores de tipos de interés, inflación, crédito y materias primas además de los de renta variable.
- La correlación entre bonos y acciones **no es estable**: fue negativa en 2000-2020 y positiva con inflación alta (años setenta, 2022). Los escenarios de estrés incluyen el caso de caída simultánea.
- Los límites de §6.3 se extienden con bandas por clase de activo, configurables por el titular.

### 18.5 Fiscalidad e instrumentos en España

**Decisión del titular (2026-12-01): bróker único, Interactive Brokers (IBIE), solo con ETFs, ETCs y ETPs cotizados.**
Se descartan por ahora los fondos traspasables en una segunda entidad. Consecuencias que el sistema debe gestionar:
- **Coste fiscal de rebalancear**: cada venta de un ETF con plusvalías tributa. El rebalanceo debe ser fiscalmente eficiente: usar primero las aportaciones nuevas, los dividendos y la liquidez para acercarse a los pesos objetivo; bandas de tolerancia amplias; y vender con plusvalías solo cuando el beneficio esperado o la reducción de riesgo superen el coste fiscal estimado.
- **FIFO obligatorio** para valores homogéneos: no se pueden elegir lotes. Para compensar pérdidas, se pueden vender posiciones con minusvalías respetando la regla de los dos meses (no recomprar valores homogéneos en ese plazo). Usar un ETF equivalente de otro emisor o índice en ese periodo es una práctica habitual, pero si se considera homogéneo debe confirmarse con un asesor antes de automatizarlo.
- **Sin retención española ni informe fiscal español**: el sistema genera el registro fiscal completo (operaciones, plusvalías por FIFO, dividendos, retenciones en origen) para la declaración.
- **Modelo 720** si los valores en el extranjero superan 50.000 € (y 721 si se mantienen criptoactivos custodiados fuera por encima del umbral).
- **Riesgo de contraparte concentrado**: la protección por quiebra del fondo irlandés cubre el 90 % de la pérdida con un máximo de 20.000 €; la protección principal es la segregación de los valores. Riesgo aceptado por el titular. La reserva de liquidez se mantiene en ETFs monetarios, no en efectivo.
- **Ejecución**: TWS API vía IB Gateway con `ib_async`, con confirmación humana del 2FA cuando IBKR la exija (ver la nota sobre autonomía en §15.3). Detalle en `reports/Brókers con API para España.md`.

Información de referencia (por si en el futuro se reconsidera una segunda entidad):

- **Fondos de inversión frente a ETFs**: en España los fondos de inversión permiten **traspasos sin tributar**, mientras que los ETFs no (vender un ETF para rebalancear genera plusvalías que tributan). Para la capa de asignación, que rebalancea entre clases, los fondos indexados traspasables pueden ser más eficientes fiscalmente. Contrapartida: no todos los brókers los ofrecen (con IBKR la oferta para residentes en España es limitada) y su operativa es más lenta (valor liquidativo diario). Decisión abierta (§14).
- Las letras del Tesoro y los bonos tributan como rendimientos del capital mobiliario. Las ventas de ETFs (fondos) generan ganancias o pérdidas patrimoniales.
- **ETCs y ETNs (oro, criptomonedas)**: son títulos de deuda, no fondos. Hay criterios de la Dirección General de Tributos que tratan sus rendimientos como **rendimientos del capital mobiliario** y no como ganancias patrimoniales. Ambos van a la base del ahorro con los mismos tipos, pero la compensación entre ellos está limitada (hasta el 25 % del saldo positivo del otro componente). **Pendiente de confirmar con un asesor**; el módulo fiscal clasifica cada instrumento por tipo (ETF, ETC, ETN) y lo trata por separado, y nunca asume compensaciones no confirmadas.
- **Requisito para oro y cripto**: solo ETCs/ETNs con respaldo físico completo (el emisor custodia el metal o las monedas), verificado en el folleto de cada producto.
- Todo coste fiscal de rebalancear entra en la decisión y en el backtest.

### 18.6 Datos

Precios de ETFs/ETCs/fondos UCITS (EODHD y bolsa de cotización), curvas de tipos del BCE y del Tesoro, inflación
(Eurostat, INE), precio del oro, e índices históricos largos de bonos y oro para las simulaciones (series
académicas y de bancos centrales, con su fecha de publicación). Mismos principios: bitemporalidad, raw
inmutable, controles de calidad y tests de no-lookahead.

### 18.7 Limitaciones

- La historia de los bonos está dominada por 40 años de bajada de tipos (1981-2021), que difícilmente se repetirá: las simulaciones deben usar periodos diversos y no solo los recientes.
- Pocas observaciones independientes para el ajuste táctico (los ciclos de clases de activo duran años): alto riesgo de sobreajuste. El ajuste táctico tiene bandas estrechas y debe ganarse su peso.
- El seguimiento de tendencia ha tenido largos periodos planos (p. ej., 2012-2019): es un seguro con coste, no una fuente garantizada de rentabilidad.

---

## 19. Bloques discrecionales del titular

### 19.1 Decisión

Decisión del titular (2026-12-02): además de la cartera que gestiona el sistema, existen **bloques
discrecionales** en los que **el titular elige los valores** y el sistema se encarga de todo lo demás. Bloques
iniciales:

| Bloque | Qué contiene | Referencia (benchmark) | Dónde se opera |
|---|---|---|---|
| **Valores españoles** | Acciones del Mercado Continuo elegidas por el titular | ETF del IBEX 35 con dividendos | IBKR, en BME |
| **Criptomonedas** | ETPs/ETNs de Bitcoin y Ethereum con respaldo físico completo | Comprar y mantener Bitcoin (y la mezcla BTC/ETH por capitalización) | IBKR, en Xetra, SIX o Euronext |

### 19.2 Qué hace el sistema y qué no

**Hace:**
- Integra los bloques en el riesgo total de la cartera (volatilidad, ES, correlaciones, escenarios de estrés).
- Aplica los límites de §19.3. El Risk Engine puede **vetar o avisar** de una compra que los incumpla, como con cualquier otra operación.
- Calcula los costes reales: comisión, spread, cambio de divisa e **ITF del 0,2 %** en las compras de españolas de la lista anual.
- Lleva el registro fiscal (FIFO, regla de los dos meses, dividendos y retenciones, tratamiento de ETNs según §18.5).
- **Mide los resultados de cada bloque frente a su referencia**, después de costes e impuestos, con atribución periódica, para saber con datos si la selección del titular añade valor.
- Ajusta la asignación del resto de la cartera para que el total respete las bandas por clase de activo (el bloque español cuenta dentro de la renta variable y de la banda de España; el de cripto, dentro de la clase cripto).

**No hace:**
- **No recomienda valores.** Mientras los motores de selección no estén validados (Fase 6 para acciones, Fase 8 para cripto), el sistema no sugiere qué comprar o vender en estos bloques. Las decisiones son del titular y quedan registradas como tales.
- No mezcla estos resultados con los del sistema: la atribución separa lo decidido por el titular de lo decidido por los modelos, para no contaminar la validación.

**Ejecución:** igual que el resto del sistema, solo en paper trading hasta la Fase 5. Las inversiones que el titular
haga por su cuenta fuera del sistema mientras tanto no las gestiona el sistema (aunque puede registrarlas para
el cálculo de riesgo total si se le informa de ellas).

### 19.3 Límites (provisionales, en `config/risk_limits.yaml`)

| Límite | Valor provisional |
|---|---|
| Bloque de valores españoles: máximo como fracción de la parte de España de la renta variable | 50 % (el resto, ETF del IBEX) |
| Peso máximo por valor español | 3 % del patrimonio del sistema |
| Peso máximo de un sector dentro del bloque español | 40 % del bloque |
| Liquidez mínima del valor | Capitalización ≥ 300 M€ y volumen medio diario ≥ 0,5 M€ |
| Bloque de criptomonedas | **Máximo 10 % del patrimonio** (decisión del titular, 2026-12-02) |
| Productos cripto admitidos | Solo ETPs/ETNs con respaldo físico completo, con KID disponible |

**Límite del 10 %: implicaciones aceptadas por el titular.** Una caída del 80 % de las criptomonedas restaría unos 8
puntos al patrimonio (~un tercio del margen del −25 %). En un año como 2022, con caída simultánea de acciones,
bonos y cripto, una cartera moderada con un 10 % en cripto rondaría el −21 % (estimación aproximada, a confirmar
en la simulación de la Fase 1). Consecuencias de diseño:
- El 10 % es un **máximo**, no un objetivo: el Risk Engine decide el peso efectivo según el riesgo total.
- El Risk Engine mide el bloque cripto **por su contribución al riesgo** (ES y escenarios de estrés conjuntos) y, si el cripto consume demasiado margen, **reduce el riesgo del resto de la cartera** (o propone al titular reducir el cripto) para no superar la pérdida máxima.
- Escenario de estrés obligatorio: caída simultánea de acciones, bonos y cripto (tipo 2022) y caída aislada del 80 % de cripto.
- Por encima del 10 % haría falta cambiar al perfil dinámico (−35 %).

**Informe de coherencia** (`inversion.core.coherence`, decisión del titular 2026-12-02): el sistema **informa**, sin
decidir por el titular, de si los límites son coherentes con la pérdida máxima. Niveles: *información*, *aviso*
(una caída del 80 % de cripto consumiría más de la mitad del margen, o el escenario conjunto tipo 2022 con pesos
máximos supera la pérdida máxima) e *incoherente* (la caída aislada de cripto por sí sola superaría la pérdida
máxima: p. ej., un 50 % en cripto con −25 %). Se ejecuta con `uv run python -m inversion.core.coherence` y se
mostrará en el dashboard. Cómo reacciona el Risk Engine ante una configuración incoherente se decide en la Fase 2.

### 19.4 Traspaso de la selección al sistema

Objetivo del titular (2026-12-02): **llegar a que el propio sistema elija los valores** de ambos bloques. Los bloques
discrecionales son una etapa intermedia, no el destino. El traspaso se hace por etapas y con evidencia:

| Etapa | Acciones españolas (desde la Fase 6) | Criptomonedas (desde la Fase 8) |
|---|---|---|
| **S0. Sombra** | Los motores eligen una cartera española "en la sombra": se registra cada decisión con su fecha, pero no se ejecuta ni se muestra al titular | Igual con la estrategia sistemática cripto (§17.4) |
| **S1. Paper** | La cartera elegida por el sistema opera en paper trading en paralelo al bloque discrecional | Igual |
| **S2. Primer tramo real** | El sistema gestiona el 25 % del bloque | Igual |
| **S3. Tramos siguientes** | +25 % en cada revisión semestral que supere la puerta, hasta el 100 % del bloque | Igual |

**Puerta de cada etapa**: la selección del sistema debe batir, después de costes e impuestos, **a la referencia
pasiva** (ETF del IBEX / comprar y mantener Bitcoin) con los criterios de §7.5, y no quedar significativamente por
debajo de la selección del titular. Duración mínima: S0 ≥ 12 meses (más el walk-forward histórico de la Fase 6),
S1 ≥ 6 meses, y al menos una revisión semestral por tramo.

**Si el sistema no supera la puerta**: no gana tramos; si empeora, los pierde (vuelta automática a la etapa anterior).
Si tampoco la selección del titular bate a la referencia pasiva, la recomendación del sistema será usar la
referencia pasiva (ETF del IBEX / ETP de Bitcoin).

**Por qué las decisiones en sombra no se muestran al titular**: si el titular viera las elecciones de un modelo
todavía no validado, (1) estaría usando de facto una señal sin validar, contra las reglas del proyecto, y (2) se
contaminaría la medición de su propia habilidad. Se muestran **a posteriori**, en los informes de la etapa, cuando
ya no pueden influir en decisiones pendientes.

**Al final del traspaso**, el titular decide si conserva una parte discrecional (configurable, por defecto 0 %).

- **Fase 6**: los motores de selección de acciones compiten con el bloque discrecional español y con el ETF del IBEX.
- **Fase 8**: la gestión sistemática de criptomonedas (§17) compite con el bloque discrecional cripto y con comprar y mantener.

### 19.5 Riesgos

- **Sesgos humanos** (exceso de confianza, apego a valores conocidos, vender ganadores y mantener perdedores): por eso la medición frente a la referencia es obligatoria y visible en el dashboard.
- **Concentración**: el mercado español está concentrado en pocos sectores (bancos, utilities, construcción); los límites por valor y sector lo acotan.
- **Pocas observaciones**: con pocos valores y pocas operaciones, distinguir habilidad de suerte requiere años; la medición informa de su propia incertidumbre.
