# Fixtures de EODHD

Formato JSON de la API de EODHD (`exchange-symbol-list`, `eod`, `div`, `splits`), comprobado con
respuestas reales el 2026-12-02. **Valores sintéticos**: solo para tests.

- `symbols_xetra.json`: lista de activos con tipos que no se cargan (Common Stock en Xetra), un
  símbolo repetido y un ISIN no válido.
- `eod_split.json`: precios sin ajustar alrededor de un split 4:1, con una fila de relleno (volumen 0
  y O = H = L = C) y una fila sin cierre.
- `div.json`: un dividendo con fecha de anuncio, otro sin ella y dos pagos con el mismo día ex.
- `splits.json`: split, ampliación liberada (scrip), contrasplit y ratio 1.
- `warning.json`: respuesta recortada por el plan gratuito (aviso en cada fila).
- `eod_epoch.json`: fila suelta fechada el 1969-12-31 (fecha cero de Unix) delante de la historia real.
