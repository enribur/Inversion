# Fuente: Banco de España (Letras del Tesoro)

- **Fichero**: `https://www.bde.es/webbe/es/estadisticas/compartido/datos/csv/ti_1_4.csv` (tipos de interés del
  mercado primario: Letras del Tesoro, tipo marginal), sin clave. Se descarga completo en cada ingesta (~500 KB).
- **Licencia**: aviso legal del BdE: libre uso privado, incluidas copias en memoria local; citar «el Banco de
  España» y reproducir fielmente en cualquier difusión.
- **Código**: `src/inversion/providers/bde.py`; configuración en `config/series.yaml` (sección `bde`).
  Tabla: `yield_curve`, `curve_code = ES_LETRAS_MARGINAL`.

## Series

| Código BdE | Plazo | Desde |
|---|---|---|
| D_DTED0C0G | 3 meses | 1991 |
| D_DTED0E0G | 6 meses | 1992 |
| D_DTED0I0G | 9 meses | 1992 |
| D_DTED0G0G | 12 meses | 1987 |
| D_DTED0H0G | 18 meses | 1997 (hasta 2013) |

## `known_at`

La fecha del fichero es la de **emisión** (desembolso), no la de la subasta. El resultado de la subasta se publica
el mismo día de la subasta, unos días antes de la emisión. Por eso `known_at` = fin del día de emisión (23:59 de
Madrid): una cota segura, aunque llega unos días tarde. La marca es `ok`, con una nota que lo explica.

## Por qué el BdE y no el Excel del Tesoro (decisión del 2026-12-02)

El plan preveía el Tesoro con el BdE como alternativa. Al revisarlo:
- `historico_subastas-xlsx` del Tesoro tiene una hoja por año de 2001 a 2025 (sin 2026), cabeceras con celdas
  combinadas y, en 563 de 1.116 fechas, el año equivocado (2022 en hojas de otros años). Habría que deducir el año
  del nombre de la hoja.
- 2026 solo está en HTML en la web del Tesoro y en el BOE en PDF (publicado 7-9 días después).
- El CSV del BdE es regular, llega hasta noviembre de 2026 y empieza en 1987.

**Limitación**: el BdE solo ofrece el tipo marginal, no el medio. El Excel del Tesoro (marginal y medio) servirá
para contrastar en el hito 0.5 (calidad).
