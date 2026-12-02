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

## Dinero a un día en Fráncfort (SU0101), desde el hito 0.8

`BBIG1/M.D0.EUR.MMKT.GMFFM.ON.AVE.MA`: media mensual no ponderada del tipo del dinero a un día entre bancos de
Fráncfort, 1959-12 a 2012-05. Se carga hasta 1998-12 como `risk_free_rate` (`DE_TAGESGELD`), una fila por mes con
`valid_from` = fin de mes y `known_at` = fin de mes + 5 días (`pit_aproximado`). Es la liquidez en DEM/EUR antes
del EONIA (enero de 1999: 3,14 % en las dos). No es un tipo oficial ni invertible por un particular: supuesto.
Convención de días: 360/360 hasta 06-1990 y real/360 después (según el Bundesbank); no se corrige.

## Naturaleza (hito 0.9, 2026-12-02)

La curva cupón cero `DE_BUND_ZERO` se carga como `estimacion` (ajuste Svensson). El tipo del dinero a un día (`DE_TAGESGELD`) sigue como `hecho`. Lo cargado antes se reclasificó con versiones nuevas fechadas el 2026-12-02, sin UPDATE.
