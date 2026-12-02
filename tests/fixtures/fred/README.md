# Fixtures de FRED/ALFRED

Formato JSON de `fred/series/observations` con `realtime_start`/`realtime_end` (todos los vintages).
**Valores sintéticos**: solo para tests.

`dgs10*.json`: serie diaria pedida **sin vintages** (valores actuales; la API limita a 2.000 las
fechas de vintage por petición). `dgs10_next.json` corrige el 27-11 y añade el 01-12.
