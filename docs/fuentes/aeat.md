# Fuente: AEAT (lista anual de sociedades sujetas al ITF)

- **Qué**: sociedades españolas con capitalización superior a 1.000 M€ a 1 de diciembre del año anterior; sus
  compras pagan el Impuesto sobre las Transacciones Financieras (0,2 %). Tabla `ftt_eligibility`.
- **Ficheros**: un PDF por ejercicio (`config/series.yaml`, sección `aeat_itf`). Disponibles 2023-2026. **Las listas
  de 2021 y 2022 ya no están en la sede** (comprobado el 2026-12-02): el ITF de esas fechas no se puede aplicar con
  datos; el backtester tendrá que abstenerse o usar la lista de 2023 marcada como supuesto (decisión del hito 0.6).
- **Lectura**: todos los ISIN del documento (solo contiene la lista), con el nombre de su fila. Si el nombre no se
  reconoce (las dos clases de Grifols no lo llevan en su fila), queda vacío.
- **`known_at`**: 31-12 del año anterior a las 12:00 de Madrid (`pit_aproximado`). La AEAT la publica en diciembre
  (la de 2026, el 11-12-2025): siempre se conoce antes de entrar en vigor el 1 de enero.
- **`valid_from` / `valid_to`**: 1 de enero y 31 de diciembre del ejercicio. `instrument_id` vacío: un ISIN tiene
  varias cotizaciones y el cruce se hace al usar el dato.

## Cruce con las cotizaciones (2026-12-02)

| Ejercicio | Sociedades | Con cotización en Madrid por ISIN |
|---|---:|---:|
| 2023 | 53 | 50 |
| 2024 | 52 | 50 |
| 2025 | 59 | 56 |
| 2026 | 61 | 59 |

Los que no cruzan explican un **defecto de EODHD**: aplica el ISIN actual a toda la historia del símbolo. Aena
cambió de ISIN con su split de 2025 y Ferrovial era española hasta junio de 2023. Sin corregirlo, el backtester no
cobraría el ITF en compras que sí lo pagaban. Los ISIN históricos verificados están en `config/isin_historico.yaml`.
Inmocemento (escindida de FCC en 2025) no está en la lista de EODHD; EDP Renováveis cotiza en Lisboa.

```
uv run python -m inversion.ingest.cli aeat
```
