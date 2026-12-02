# Fuente: Deutsche Bundesbank (curva de la deuda federal)

- **Qué**: tipos cupón cero (método de Svensson) de la deuda federal alemana cotizada, a 2 y 5 años (`yield_curve`,
  `curve_code = DE_BUND_ZERO`, `tenor_months` 24 y 60). Mensual desde 1972-09.
- **API**: `https://api.statistiken.bundesbank.de/rest/data/BBSIS/M.I.ZST.ZI.EUR.S1311.B.A604.R02XX.R.A.A._Z._Z.A`
  (R05XX para 5 años), `format=sdmx_csv`. Sin clave. Licencia: uso libre citando la fuente.
- **Valor mensual = fin de mes**: comprobado el 2026-12-02 (2 años: 3,06 en 10-2026 y 3,07 en 11-2026, iguales al
  último día hábil de la serie diaria). `valid_from` = último día del mes.
- **`known_at`**: sin vintages. Histórico: fin de mes + 5 días, 23:59 en Fráncfort (`pit_aproximado`); después,
  el instante de descarga.
- **Uso**: primer tramo (1972-2004) de los empalmes de bonos 1-3 y 3-7 años (`config/empalmes.yaml`). Sesgo: el
  Bund es el bono más seguro de Europa; infravalora rentabilidad y riesgo de la deuda de la zona euro anterior al
  euro.

```
uv run python -m inversion.ingest.cli bundesbank
```
