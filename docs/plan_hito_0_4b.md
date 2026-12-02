# Hito 0.4b: datos de los bloques discrecionales

Estado: **hecho** (2026-12-02). El titular pidió avanzar sin esperar aprobación paso a paso ("continúa con el resto
de la fase 0"); el alcance es el de `plan_fase0.md` §2 (ampliación por los bloques discrecionales) y §10.

| Dato | Fuente | Resultado |
|---|---|---|
| Acciones españolas, con deslistadas, precios, dividendos y splits | EODHD (Madrid), ya en el 0.3f | 235 activas y 131 deslistadas |
| Lista anual del ITF | AEAT (PDF por ejercicio) | 2021-2026 (2021 y 2022 desde la Wayback Machine, añadidas en el 0.6) |
| ISIN históricos para cruzar el ITF | Manual con prueba (`config/isin_historico.yaml`) | Aena (split 2025), Ferrovial (traslado 2023) |
| ETPs de cripto, activos y deslistados | EODHD (ya en el 0.3f) | ≈ 170 cotizaciones en 5 bolsas |
| Precio de referencia de BTC y ETH | EODHD (`BTC-USD.CC`, `ETH-USD.CC`) | BTC desde 2010, ETH desde 2015 |

**Desviación**: el plan citaba Coinbase o Kraken para el precio de referencia. EODHD ya lo da (contratado, con
`known_at` controlado y raw), así que no se añade otra fuente; Coinbase/Kraken quedan como contraste en el hito 0.5.

**Informe de cierre**: `docs/calidad/2026-12-02_cobertura_bloques.md`.

**Pendiente para fases posteriores**: respaldo físico, emisor y comisión de cada ETP (folleto/KID, hito 0.8);
regla para las compras de 2021-2022 sin lista del ITF (hito 0.6).
