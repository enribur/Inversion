# Instrumentos del hito 1.4: qué está verificado y qué no (consultado el 2026-12-03)

## Comercialización en España (KID en español)

**Marco.** IBKR Ireland es una empresa de la UE y está sujeta al reglamento PRIIPs: a un cliente minorista no se le puede vender un producto sin KID. Por eso los minoristas europeos no pueden comprar ETFs de EE. UU. en IBKR. Para España, la CNMV exige el KID en español: en octubre de 2024 pidió a los intermediarios que dejaran de vender Xetra-Gold a particulares por no tenerlo ([OCU](https://www.ocu.org/inversiones/invertir/etf/articulos/2024/10/xetra-gold-etc-fondo-vetado)). No hay documentación pública de cómo aplica IBKR el requisito de idioma a cada producto. **La comprobación definitiva es la ficha del producto dentro de la cuenta** (también en la de paper trading): IBKR indica si se puede comprar y enlaza el KID.

| Clase | Instrumento | ISIN | Estado |
|---|---|---|---|
| Oro (actual) | Xetra-Gold (4GLD) | DE000A0S9GB0 | **No comercializable a minoristas en España** (CNMV, 2024-10, según la OCU). Sus titulares pueden mantenerlo o venderlo |
| Oro (candidato 1) | Invesco Physical Gold ETC (8PSG en Xetra, EUR) | IE00B579F325 | KID en español no encontrado en la web; la OCU lo cita como alternativa para inversores españoles. Pendiente de comprobar en IBKR |
| Oro (candidato 2) | WisdomTree Physical Swiss Gold (GZUR en Xetra, EUR) | JE00B588CD74 | Igual que el anterior. Poca liquidez y datos solo desde 2023-07 |
| Renta variable | iShares Core MSCI World (EUNL) | IE00B4L5Y983 | La sociedad (iShares III plc) está registrada en la CNMV como IIC extranjera: registro 806, de 13/11/2009. La ficha de BlackRock España lista España entre los países de registro. El subfondo concreto no aparece en la consulta pública. Pendiente de comprobar en IBKR |
| Bonos | iShares € Govt Bond 3-7yr (SXRP) | IE00B3VTML14 | Sin verificar. Pendiente de comprobar en IBKR |
| Monetario | Xtrackers II EUR Overnight Rate Swap 1C (XEON) | LU0290358497 | DWS publica en español la rentabilidad pasada; KID en español no encontrado. Pendiente de comprobar en IBKR |
| España | Amundi IBEX 35 UCITS ETF Dist (LYXIB) | FR0010251744 | Sin verificar; reparte dividendos anuales |
| España (acumulación) | Amundi Ibex 35 UCITS ETF Acc (AMIBX) | sin ISIN en la base | Datos solo desde 2026-01 y unas 79 participaciones al día: el spread anula la ventaja fiscal con un 3 % de la cartera. Descartado por ahora |

## Datos de mercado (base de datos, EODHD)

| Instrumento | Sesiones | Desde | Volumen mediano (60 sesiones) |
|---|---|---|---|
| 4GLD | 4.809 | 2008-01 | 127.971 |
| 8PSG | 1.722 | 2020-03 | 15.407 |
| GZUR | 870 | 2023-07 | 2.507 |
| XEON | 4.932 | 2007-06 | 200.874 |
| LYXIB | 4.982 | 2006-12 | 2.610 |

## Costes

- **XEON:** TER del 0,10 %; acumula; índice €STR + 8,5 pb ([Deutsche Börse](https://live.deutsche-boerse.com/en/etf/xtrackers-ii-eur-overnight-rate-swap-ucits-etf-1c)).
- **Invesco Physical Gold:** TER del 0,12 %. **WisdomTree Physical Swiss Gold:** 0,15 %. Fuente: OCU, 2024-10. **Medido** (2026-12-03, 2020-04 a 2026-11, frente al oro al contado en EUR): 8PSG −0,42 pp/año, 4GLD −0,29 pp/año, con un error de ±1,2 pp/año. El TER menor de 8PSG no se ve en los datos: no se puede afirmar que sea más barato.
- **IBKR, tarifa escalonada:** mínimo de 1,25 € y máximo de 29 € ([IBKR Ireland](https://www.interactivebrokers.ie/en/pricing/commissions-stocks-europe.php)). Tasas de Xetra de unos 0,15-0,20 € por orden según una fuente secundaria ([eupersonalfinance](https://www.eupersonalfinance.eu/articles/ibkr-tiered-vs-fixed)). Para Madrid las fuentes se contradicen.
- **IBKR, intereses:** 0 % sobre los primeros 10.000 € y el índice de referencia − 0,5 % por encima (IBKR Pro). Con un patrimonio inferior a 100.000 € el tipo es menor, pero la fórmula no está publicada ([IBKR](https://www.interactivebrokers.ie/en/index.php?f=1595)).

## Decisión operativa para la validación

**Aplicada el 2026-12-03:** la clase oro se empalma con 8PSG desde 2020-04 (`config/empalmes.yaml`), con el 0,30 % anual antes. La validación con 8PSG desde 2020-04 pasa (`docs/calidad/2026-12-03_validacion_topes_8psg.md`). El KID en español sigue pendiente de comprobar en IBKR.

La rentabilidad de la clase oro sale del oro al contado desde 1971, así que el instrumento solo cambia costes, spread y recorridos recientes.

- La validación simulador frente a motor de 2010 a 2026 usa la historia de 4GLD (la más larga) **con los costes del candidato** (TER, tramo de spread por su volumen).
- Desde 2020-03 se repite con 8PSG, para comprobar que el cambio de instrumento no altera el resultado.
- Ningún instrumento se usa con dinero real sin comprobar antes en IBKR que se puede comprar (lista de arriba).
