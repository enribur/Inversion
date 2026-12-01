# Entidades españolas (brókers/bancos) y marco fiscal-regulatorio español para un inversor minorista residente — situación a diciembre de 2026

Fecha de acceso de todas las fuentes: 2026-12-01 salvo indicación. Nota de método: en esta sesión no se pudieron abrir varias webs directamente (www3.agenciatributaria.gob.es y www.ocu.org no resolvían en la red del entorno). Muchos datos proceden de los fragmentos de resultados de búsqueda y no del texto completo de la página. Están marcados **[snippet]** cuando la verificación fue sólo por fragmento. Esto no es asesoramiento fiscal: sólo resume reglas.

## (A1) ¿Algún bróker o banco español ofrece una API oficial de trading para particulares?

### Takeaway
No se ha encontrado ninguna entidad española (Bankinter, Renta 4, MyInvestor, Openbank, Self Bank/Singular, ING, Inversis, Andbank, Interdin, GVC Gaesco) que publique una API oficial de envío de órdenes para clientes minoristas. Las APIs que sí existen son las de PSD2 (información de cuentas y pagos), que no sirven para operar. La automatización posible es indirecta: ProRealTime con trading automático en servidor (documentado para Bankinter) y, presumiblemente, plataformas de terceros como MetaTrader en algunas entidades, aunque esto último no está verificado.

### Cited Findings
- Renta 4 publica estadísticas trimestrales de su "interfaz API" bajo la normativa PSD2, es decir, acceso regulado de terceros para información de cuentas y pagos, no para órdenes de valores. — [Renta 4, Normativa PSD2](https://www.r4.com/normativa/normativa-psd2) **[snippet]**
- Un agregador (Openbankingtracker) lista para Renta 4 Banco sólo APIs de Account Information, Payment Initiation y Confirmation of Funds, todas de PSD2. — [Openbankingtracker – Renta 4](https://openbankingtracker.com/provider/renta4/apis) **[snippet; fuente secundaria]**
- Brokerrank afirma que Renta 4 permite "algorithmic trading through its API integration", pero la misma página dice que Renta 4 publica poco más allá de sus plataformas propias. Afirmación no confirmada por ninguna fuente oficial. — [Brokerrank – Renta 4](https://brokerrank.net/broker/renta-4) **[snippet; fiabilidad baja]**
- La página de cuenta de Renta 4 menciona una cuenta única con servicios opcionales (alertas, terminal de trading) y no menciona ninguna API. — [Renta 4 – Cuenta única](https://www.r4.com/ventajas-r4/cuenta-unica) **[snippet]**
- ProRealTime tiene versiones específicas para clientes de Bankinter en las que las órdenes de una estrategia se envían automáticamente y se pueden asociar a alertas que se ejecutan solas. — [ProRealTime – Bankinter](https://www.prorealtime.com/es/web/xmrv-bkt0327/bankinter-only0327) **[snippet]**
- El trading automático de ProRealTime corre en sus servidores: las órdenes se envían "incluso cuando su plataforma esté cerrada". Los sistemas se programan en ProBuilder, el lenguaje propio, o sin código, y se pueden someter a backtest antes de usarlos. — [ProRealTime – Trading automático](https://www.prorealtime.com/es/auto-trading); [ProRealTime – Biblioteca de sistemas](https://www.prorealtime.com/es/biblioteca-sistemas) **[snippet]**

### Inferences
- Para el proyecto (Python + backtester propio), ninguna entidad española encontrada permite conectar directamente el sistema por API. El camino español viable sería semiautomático: el sistema genera órdenes y una persona las introduce, o se traduce la lógica a ProBuilder con ProRealTime y Bankinter. Esa segunda vía obliga a duplicar la lógica en un lenguaje cerrado, con riesgo de discrepancias entre backtest y ejecución.
- El FIX institucional existe en estas entidades para clientes profesionales e institucionales, pero no he encontrado fuente que lo documente para particulares. Conviene preguntarlo directamente a Renta 4 y a GVC Gaesco.

### Gaps
- No encontré documentación oficial sobre si Interdin, GVC Gaesco, Self Bank o Renta 4 ofrecen MetaTrader, NinjaTrader, Visual Chart, TradingView-broker o FIX a minoristas. La búsqueda sobre Interdin y MetaTrader no devolvió nada relevante.
- No se verificó si ProRealTime con trading automático está disponible también en Renta 4, Self Bank o Interdin. Dependiendo de la versión, ProRealTime sólo cubre ciertos productos (habitualmente derivados y CFD) y no necesariamente acciones de contado.
- No se consultaron directamente Openbank, ING, Inversis, Andbank ni MyInvestor en este punto. No hay evidencia de API de trading en ninguna de ellas, pero esto es ausencia de evidencia, no evidencia de ausencia.

## (A2) Productos y costes: BME, ETF UCITS, ETP de cripto, fondos traspasables; corretaje en órdenes de 1.000 € y 10.000 € en BME y Xetra

### Takeaway
No pude obtener tablas de tarifas oficiales y actualizadas de cada entidad: las webs de comparadores no se podían abrir y las páginas de tarifas no aparecieron en las búsquedas. Datos puntuales: Renta 4 con tarifa plana de 1 € por operación (Finect, 2026); Self Bank sin custodia, mantenimiento ni inactividad (Finect); MyInvestor lista ETP de bitcoin en Xetra de varios emisores. La tabla de costes a 1.000 € y 10.000 € queda como laguna.

### Cited Findings
- Renta 4: "tarifa plana de 1 euro por operación de compraventa (acciones, ETFs, bonos, derivados o criptomonedas), independientemente del importe", según un artículo de Finect, comparativa 2026 (julio). No dice a qué mercados se aplica (posiblemente sólo a ciertos mercados o a una cuenta concreta), así que debe verificarse en el folleto de tarifas de Renta 4. — [Finect – Mejores brókers 2026](https://www.finect.com/usuario/AsunInfante/articulos/mejores-brokers-online-empezar-invertir) **[snippet]**
- Self Bank: sin comisión de custodia, mantenimiento ni inactividad en la cuenta de bolsa. — [Finect – Mejores brókers 2026](https://www.finect.com/usuario/AsunInfante/articulos/mejores-brokers-online-empezar-invertir) **[snippet]**
- Comparadores 2026: algunas entidades no dan acceso a Xetra, y en la comparativa de depósitos ETF de 2026 ningún bróker cobraba custodia. Ojo: esa comparativa incluye sobre todo brókers no españoles. — [Economipedia – comparador](https://economipedia.com/comparador-brokers-espana); [Northern Finance – depósitos ETF 2026](https://northern.finance/es/?p=267249) **[snippet; posibles vínculos comerciales]**
- MyInvestor lista en su página de cripto ETP de bitcoin negociados en Xetra (Xtrackers Galaxy, 21Shares, Fidelity, Invesco, Bitwise, VanEck). — [MyInvestor – Criptomonedas](https://myinvestor.es/inversion/broker/criptomonedas/) **[snippet]**
- OCU publicó un dossier sobre "mejores brókeres para invertir en ETF en 2026"; no se pudo abrir. — [OCU – brókeres ETF 2026](https://www.ocu.org/inversiones/invertir/etf/dossier/comprar-etf-fondos-cotizados/mejores-brokeres-para-invertir-en-etf-en-2026) **[no verificado]**
- Coste del propio ETP: WisdomTree rebajó su ETP físico de bitcoin a un TER del 0,15 % en una ventana promocional que terminaba el 31-12-2025. La tarifa actual debe comprobarse. — [WisdomTree – rebaja comisión ETP bitcoin](https://www.wisdomtree.com/es/press-room/wisdomtree-reduces-physical-bitcoin-etp-fee) **[snippet]**
- Desde el 1-7-2026 sólo operan en España CASP autorizados MiCA. Entre los bancos autorizados figuran Openbank (julio de 2025), Renta 4 Banco (noviembre de 2025), Cecabank, CaixaBank y Kutxabank (marzo de 2026). Esto afecta a la compraventa de cripto "spot" en entidades españolas, no a los ETP, que son valores MiFID. — [Resumen de búsqueda sobre MiCA; fuentes: Osborne Clarke](https://www.osborneclarke.com/insights/spain-closes-micar-transitional-period-crypto-asset-service-providers); [elderecho.com](https://elderecho.com/?p=486391) **[snippet]**

### Inferences
- En España los fondos indexados traspasables (Vanguard, Amundi, Fidelity, iShares, etc.) se suelen contratar en MyInvestor, Openbank, Renta 4, Self Bank e Inversis sin comisión de suscripción. La ventaja fiscal del traspaso (sección B4) es un argumento estructural a favor de una entidad española para la parte de fondos, con independencia de la API. No he verificado la oferta concreta de cada entidad en esta sesión.
- Para un sistema de rebalanceo periódico (meses), la diferencia entre 1 € y 10 € por orden tiene poco peso con órdenes de 10.000 € (0,01 % frente a 0,1 %). Con órdenes de 1.000 € sí importa (0,1 % frente a 1 %). Los mínimos por orden en Xetra de los bancos tradicionales españoles suelen ser altos, de memoria del orden de 10–20 € (sin verificar).

### Gaps
- Tablas oficiales de tarifas (BME, Xetra, custodia y canon de mercado) para Bankinter, Renta 4, MyInvestor, Openbank, Self Bank, ING, Inversis, GVC Gaesco e Interdin: no obtenidas. Hay que descargar el "folleto de tarifas" que cada entidad registra en la CNMV/BdE.
- Disponibilidad de ETP de cripto en Bankinter, ING, Openbank y Self Bank: no verificada. Algunas entidades exigen test de conveniencia y pueden bloquear los ETN por ser productos complejos.
- Costes de órdenes de 1.000 € y 10.000 € en BME y Xetra: sin datos verificados.

## (B1) Retenciones: entidad española frente a bróker extranjero; dividendos extranjeros y doble imposición

### Takeaway
Una entidad española retiene el 19 % a cuenta sobre dividendos y sobre las ganancias por reembolso de fondos (no sobre la venta de acciones o ETF) e informa a la AEAT. Un bróker extranjero sin establecimiento en España normalmente no retiene IRPF español ni informa automáticamente a la AEAT, y el inversor debe autodeclarar todo. Para los dividendos extranjeros la deducción por doble imposición internacional (art. 80 LIRPF según mi conocimiento previo; un resultado de búsqueda citaba el art. 91.9, que en realidad corresponde a transparencia fiscal internacional, así que hay que verificarlo) se limita al impuesto efectivamente pagado en origen, hasta el tope del convenio, y a la cuota española atribuible.

### Cited Findings
- En dividendos extranjeros cobrados en un bróker español, el país de origen retiene primero y "luego el bróker español le practicará una nueva retención del 19 % sobre la cuantía resultante". — [OCU – Retenciones en origen y en España (2025)](https://www.ocu.org/inversiones/fiscalidad-y-derechos/impuestos/analisis/2025/05/como-declarar-los-dividendos-de-acciones-extranjeras) **[snippet]**
- La deducción por doble imposición internacional se consigna en la casilla 0588. Se calcula sobre el impuesto efectivamente soportado en el extranjero, con el máximo del convenio, y su límite es el menor entre el impuesto extranjero y la cuota española atribuible a esa renta. — [OCU – Dividendos extranjeros (mayo 2026)](https://www.ocu.org/inversiones/fiscalidad-y-derechos/impuestos/articulos/2026/05/dividendos-extranjeros-renta-2025-evite-pagar-dos-veces) **[snippet]**; manual AEAT: [AEAT – Ayuda modelo 100, 8.7.3](https://sede.agenciatributaria.gob.es/Sede/Ayuda/23Presentacion/100/8_7_3.html) **[snippet]**
- Los brókers no establecidos en España normalmente no comunican automáticamente los datos a la AEAT, y el inversor debe declarar por su cuenta toda la información fiscal. — [Bolsamanía – ganancias de brókeres extranjeros](https://www.bolsamania.com/declaracion-impuestos-renta/?p=14065) **[snippet]**
- Si el bróker sólo informa del neto, se recomienda pedir un certificado de retención. Si no se obtiene, el bruto se calcula como neto / (1 − tipo de retención en origen). — [Allinvestview – calculadora doble imposición](https://www.allinvestview.com/es/calculadora-doble-imposicion-dividendos/) **[snippet]**

### Inferences
- La retención española no es un coste adicional: es un pago a cuenta que se regulariza en la renta. Con un bróker extranjero el impuesto se paga igual, pero un año después (efecto de diferimiento de tesorería), a cambio de más trabajo administrativo y más riesgo de error.
- Para el backtester del proyecto: la retención en origen no recuperable (por ejemplo, EE. UU. 15 % con W-8BEN frente a un límite de deducción del 15 % del convenio, recuperable por la vía de la deducción; Francia, Alemania o Suiza con tipos en origen superiores al tope del convenio, de los que el exceso sólo se recupera reclamando en origen) debe modelarse por país. La regla de CLAUDE.md sobre retenciones de dividendos aplica directamente aquí.

### Gaps
- No se obtuvo la cita oficial del tipo de retención del 19 % (art. 101 LIRPF y RIRPF) desde la AEAT o el BOE. El dato es estable desde hace años, pero no se verificó en esta sesión.
- La "exención de 1.500 € en dividendos" que aparece en un foro de Rankia ([Rankia foro](https://www.rankia.com/foros/fiscalidad/temas/510483-tributacion-dividendos-irpf?page=7)) está **desactualizada**: esa exención se suprimió en 2015, según mi conocimiento previo. No la usen, y verifíquenlo con la AEAT.

## (B2) Modelo 720 (bienes en el extranjero > 50.000 €) y Modelo 721 (cripto custodiadas en el extranjero)

### Takeaway
El Modelo 720 sigue vigente como obligación informativa. Tras la sentencia del TJUE de 27-1-2022 (C-788/19), la Ley 5/2022 eliminó el régimen sancionador específico: ahora se aplica el general de la LGT, con multa de 20 € por dato y mínimo de 300 € con requerimiento previo, o 10 € por dato con mínimo de 150 € y máximo de 10.000 € sin requerimiento. También desapareció la imputación como ganancia no justificada sin prescripción. El Modelo 721 (cripto custodiadas por terceros en el extranjero > 50.000 € a 31-12) también sigue vigente y se presenta del 1 de enero al 31 de marzo. Con DAC8 se ampliará a "criptoactivos".

### Cited Findings
- La sentencia del TJUE de 27-1-2022 (C-788/19) declaró desproporcionado el régimen sancionador del 720, contrario a la libre circulación de capitales (art. 63 TFUE). Ley 5/2022, de 9 de marzo, modificó la DA 18ª de la LGT y se aplica el régimen general: 10 € por dato (mínimo 150 €, máximo 10.000 €) sin requerimiento previo, y 20 € por dato con requerimiento. La obligación de declarar se mantiene. — [Economist & Jurist – Hacienda modifica el 720](https://www.economistjurist.es/economia/hacienda-modifica-el-modelo-720-tras-el-correctivo-del-tjue); [Taxdown – sanciones 720](https://taxdown.es/inversion-acciones-bolsa/sanciones-modelo-720) **[snippet]**
- El Tribunal Supremo ha seguido anulando sanciones del 720 por presentación extemporánea, entre otras en una STS de 24-11-2025 (rec. 5958/2023). — [Economist & Jurist – Supremo y sanciones 720](https://www.economistjurist.es/actualidad-juridica/el-supremo-refuerza-su-jurisprudencia-sobre-las-sanciones-por-el-modelo-720) **[snippet]**
- No encontré ninguna reforma del 720 en 2026 en las búsquedas. — [resultado de búsqueda; ver EY boletín fiscal dic-2025](https://www.ey.com/content/dam/ey-unified-site/ey-com/es-es/technical/alertas-fiscal-legal/ey-boletin-actualizacion-fiscal-diciembre-2025.pdf) **[no verificado en texto completo]**
- Modelo 721: obligatorio si el valor conjunto de las monedas virtuales custodiadas por terceros en el extranjero supera 50.000 € a 31-12. Las cripto en autocustodia (por ejemplo Ledger) y las custodiadas en plataformas con sede en España quedan fuera. Plazo del 1-1 al 31-3 del año siguiente. — [INEAF – Modelo 721](https://www.ineaf.es/tribuna/modelo-721/); [OCU – Modelo 721 (feb-2026)](https://www.ocu.org/inversiones/invertir/criptomonedas/articulos/2026/02/modelo-721-paradeclarar-las-criptomonedas-en-el-extranjero) **[snippet]**
- Con la transposición de DAC8, el 721 pasará de "monedas virtuales" a "criptoactivos" en general. No he confirmado si ya está vigente para los saldos de 2026. — [INEAF – Modelo 721](https://www.ineaf.es/tribuna/modelo-721/) **[snippet]**

### Inferences
- Con un bróker extranjero y más de 50.000 € en valores, hay que presentar el 720 (umbral por bloque: valores, cuentas e inmuebles). Tras repetir la declaración en años posteriores sólo se vuelve a presentar si algún bloque varía más de 20.000 €. Esto último es conocimiento previo, no verificado en esta sesión. La carga es administrativa y moderada, y las sanciones ya no son confiscatorias.
- Los ETP de cripto son valores (no "monedas virtuales"). Si están custodiados en un bróker extranjero entran en el 720 (bloque de valores), no en el 721. Inferencia razonable que no he visto confirmada por la AEAT.

### Gaps
- Texto oficial del 720 y el 721 en la sede de la AEAT: no se pudo abrir. Las órdenes HAP/1732/2014 y HFP/886/2023 no se verificaron en esta sesión.
- Estado de la transposición de DAC8 y del nuevo modelo para 2026: sin confirmar.

## (B3) FIFO, regla de los dos meses, ETF frente a fondos traspasables, ETP de cripto

### Takeaway
Las ganancias y pérdidas por transmisión de acciones, ETF y ETP tributan en la base del ahorro. Se calculan por FIFO para valores homogéneos, restando comisiones de compra y venta. La regla antiaplicación (art. 33.5.f LIRPF) impide computar una pérdida si se recompran valores homogéneos en los dos meses anteriores o posteriores (un año si no cotizan); la pérdida se difiere hasta que se vendan esos valores. Los ETF están excluidos del régimen de traspaso sin tributar, incluidos desde 2022 los ETF extranjeros análogos. Los fondos (IIC) sí lo tienen.

### Cited Findings
- FIFO: con compras periódicas, las primeras acciones vendidas son las primeras compradas, y la ganancia es venta menos coste de adquisición menos comisiones. — [Bolsamanía](https://www.bolsamania.com/declaracion-impuestos-renta/?p=14065) / [resumen búsqueda](https://www.ocu.org/inversiones/fiscalidad-y-derechos/impuestos/articulos/2026/05/dividendos-extranjeros-renta-2025-evite-pagar-dos-veces) **[snippet]**
- Desde 2022 la exclusión del régimen de traspasos para las IIC cotizadas (ETF) se extiende a las instituciones extranjeras análogas. — [Guiafiscal – Fiscalidad de fondos 2026](https://guiafiscal.es/inversiones/fondos-de-inversion-fiscalidad-2026-guia/) **[snippet; divulgador]**
- Las IIC extranjeras sólo acceden al diferimiento si están armonizadas (UCITS) y comercializadas en España a través de entidades inscritas en el registro de la CNMV. — [Guiafiscal – glosario traspaso](https://guiafiscal.es/glosario/traspaso-fondos/) **[snippet]**; hay consultas DGT sobre qué significa comercializar "a través" de comercializadoras inscritas (art. 94.2.a.1º LIRPF), incluidos subdistribuidores: [DGT vía fiscal-impuestos.com (NFC062244)](https://www.fiscal-impuestos.com/sites/fiscal-impuestos.com/files/NFC062244.pdf); [NFC050631](https://www.fiscal-impuestos.com/sites/fiscal-impuestos.com/files/NFC050631.pdf) **[snippet]**
- El requisito de ≥500 accionistas se aplica a las IIC extranjeras con forma societaria (tipo SICAV/OEIC). Según el art. 52.1.b RIRPF, se acredita con la última comunicación anual de la comercializadora a la CNMV, y el art. 52.2 RIRPF impone al inversor una obligación de comunicación propia. Un divulgador opina que el umbral rara vez es un problema con fondos grandes. — [Guiafiscal – Fiscalidad de fondos](https://guiafiscal.es/inversiones/fondos-de-inversion-fiscalidad-guia/) **[snippet; opinión de un único divulgador]**; texto del artículo: [Supercontable – art. 94 LIRPF](https://www.supercontable.com/informacion/impuesto_renta_IRPF/Articulo_94_Ley_35-2006-_de_28_de_noviembre-_del_.html) **[no abierto]**

### Inferences
- **Implicación clave para el sistema:** con fondos indexados traspasables en una entidad española, los rebalanceos entre fondos no generan tributación (diferimiento indefinido). Con ETF, cada rebalanceo con plusvalía tributa en el ejercicio. En un sistema que rebalancea periódicamente, el backtester debe modelar este "coste fiscal de rebalanceo" de forma distinta según el vehículo. Esto favorece estructuralmente a los fondos para el núcleo indexado. El coste es que los fondos tienen valor liquidativo diario (sin intradía) y una liquidación de D+2 a D+5.
- Regla de los dos meses: el backtester debe impedir que se contabilicen pérdidas fiscales si se recompra el mismo ISIN (o uno homogéneo) en ±2 meses. Esto limita el *tax-loss harvesting* con el mismo producto. Usar un ETF distinto sobre otro índice probablemente no es "homogéneo", pero sería una interpretación a confirmar.
- ETP de cripto (ETC/ETN): son valores negociables, no IIC. Tributan como ganancia o pérdida patrimonial en la base del ahorro y no tienen acceso a traspasos. Inferencia por su naturaleza jurídica; no he encontrado un pronunciamiento DGT específico en esta sesión.

### Gaps
- Texto vigente del art. 33.5.f y del art. 94 LIRPF en el BOE: no abierto en esta sesión. Las referencias anteriores son de conocimiento previo y fuentes secundarias.
- Consulta DGT específica sobre la tributación de ETP de cripto: no encontrada.
- Tratamiento de la compensación de pérdidas (4 años, cruce del 25 % entre rendimientos del capital mobiliario y ganancias del ahorro): conocimiento previo, no verificado aquí.

## (B4) ITF 0,2 % en acciones españolas de más de 1.000 M€ y bróker extranjero

### Takeaway
El ITF (Ley 5/2020) grava al 0,2 % las adquisiciones de acciones de sociedades españolas cuya capitalización supera los 1.000 M€ a 1 de diciembre del año anterior, según la lista que publica la AEAT. Se autoliquida con el modelo 604 y su anexo, con presentación mensual. La AEAT indica que lo presenta el sujeto pasivo, salvo cuando el Reglamento obliga a otra forma de presentación. Con un bróker extranjero, el mecanismo habitual es que el depositario central (Iberclear) o el propio intermediario lo liquide. No he podido abrir la FAQ oficial para confirmar el caso del no residente.

### Cited Findings
- El ITF se presenta electrónicamente con el modelo 604, con un anexo informativo previo. — [AEAT – Modelo 604](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/GC44.shtml) **[snippet]**
- "El modelo 604 y su anexo informativo se presentará por el sujeto pasivo del Impuesto", salvo los supuestos reglamentarios. — [AEAT – FAQ ITF, declaración e ingreso](https://sede.agenciatributaria.gob.es/Sede/declaraciones-informativas-otros-impuestos-tasas/impuesto-sobre-transacciones-financieras/preguntas-frecuentes-impuesto-transacciones-financieras/declaracion-ingreso.html) **[snippet]**
- La AEAT publica anualmente la relación de sociedades españolas con capitalización > 1.000 M€. — [Fiscal-impuestos – relación de sociedades](https://www.fiscal-impuestos.com/node/40439) **[snippet]**
- Ley 5/2020 consolidada: [BOE-A-2020 (ITF) — búsqueda devolvió RD 366/2021 y otros consolidados](https://boe.es/buscar/pdf/2021/BOE-A-2021-8878-consolidado.pdf) **[no abierto]**
- La FAQ oficial del ITF (19-12-2023) no se pudo descargar: el host www3.agenciatributaria.gob.es no estaba permitido en la red de la sesión. — [AEAT – FAQs ITF PDF](https://www3.agenciatributaria.gob.es/static_files/Sede/Procedimiento_ayuda/GC44/Faq/FAQs_ITF_19_12_2023.pdf) **[no accesible]**

### Inferences
- Según la Ley 5/2020 (conocimiento previo, a verificar), el sujeto pasivo es la empresa de servicios de inversión o entidad de crédito que actúa por cuenta del adquirente, no el inversor. El inversor sólo sería sujeto pasivo en casos residuales. Iberclear actúa como canal de liquidación para sus participantes, y los intermediarios no residentes suelen cumplir a través de su custodio con acceso a Iberclear. **En la práctica, los grandes brókers extranjeros repercuten el 0,2 % al cliente**, por lo que el coste del ITF existe igual con un bróker español o extranjero. Hay que confirmar esto en la FAQ oficial.
- Para el backtester: aplicar el 0,2 % a toda compra de acción española incluida en la lista vigente a 1-12 del año anterior. Es un dato point-in-time: la lista cambia cada año y debe almacenarse con `valid_from`.

### Gaps
- Confirmación oficial de quién liquida el ITF cuando el intermediario es un bróker extranjero sin establecimiento en España y si el inversor tiene alguna obligación residual. Requiere abrir la FAQ de la AEAT.
- Exenciones (mercado primario, creadores de mercado, operaciones intradía que se liquidan por saldo neto): no verificadas en esta sesión.

## (B5) Tipos de la base del ahorro 2025–2026

### Takeaway
Desde el 1-1-2025 (Ley 7/2024), la escala total (estatal más autonómica) de la base del ahorro es: 19 % hasta 6.000 €; 21 % de 6.000 a 50.000 €; 23 % de 50.000 a 200.000 €; 27 % de 200.000 a 300.000 €; y 30 % por encima de 300.000 €, aplicado de forma progresiva por tramos. No hay cambios para 2026 según las fuentes, aunque la prensa de 2026 menciona nuevas medidas sobre intereses que deben verificarse.

### Cited Findings
- Escala 19/21/23/27/30 %, con el 30 % introducido para 2025 por la Ley 7/2024, de 20 de diciembre (antes el máximo era el 28 %). Sólo el exceso sobre 300.000 € tributa al 30 %. — [Cuatrecasas – incremento del tipo del ahorro 2025](https://www.cuatrecasas.com/es/latam/fiscalidad/art/irpf-incremento-tipo-ahorro-2025); [Raisin – tramos IRPF 2025-2026](https://www.raisin.com/es-es/tributacion/declaracion-de-la-renta/tramos-irpf/) **[snippet]**
- Algunas fuentes (por ejemplo Finect) todavía muestran el 28 % como máximo, posiblemente porque no se han actualizado. — [Finect – tramos IRPF 2026](https://www.finect.com/usuario/Josetrecet/articulos/como-funciona-renta-tramos-irpf) **[snippet]**
- El Español publicó (4-4-2026) "Es oficial: Hacienda sube impuestos a depósitos/intereses", y el 25-2-2026 sobre un "nuevo tipo del ahorro". No pude verificar el contenido: podrían ser propuestas o medidas ya aprobadas. — [El Español 2026-04-04](https://www.elespanol.com/sociedad/20260404/oficial-hacienda-sube-impuestos-depositos-irpf-intereses-renta/1003744191086_0.html); [El Español 2026-02-25](https://www.elespanol.com/sociedad/20260225/hacienda-asfixia-grandes-patrimonios-nuevo-tipo-ahorro-supere-euros/1003744143697_0.html) **[snippet; posible cambio 2026, VERIFICAR]**

### Inferences
- Para el proyecto, los parámetros fiscales deben ser datos versionados (`valid_from`), no constantes. Hay indicios de cambios en 2026.

### Gaps
- Confirmar en el BOE o la AEAT si en 2026 se aprobó algún cambio en la escala del ahorro o en el tratamiento de los intereses. Los titulares de El Español sugieren que sí, pero sin verificar.

## (B6) PRIIPs/KID y ETF estadounidenses; MiCA en España; CNMV y ETP de cripto

### Takeaway
Los minoristas de la UE no pueden comprar ETF domiciliados en EE. UU. porque carecen de KID PRIIPs en el idioma local. Sí pueden mantenerlos o venderlos, y quienes sean clasificados como profesionales MiFID quedan fuera de PRIIPs. La alternativa es usar ETF UCITS irlandeses o luxemburgueses. El periodo transitorio MiCA terminó en España el 1-7-2026 y desde entonces sólo prestan servicios cripto los CASP autorizados. No encontré una restricción específica de la CNMV a los ETP de cripto para minoristas, sólo advertencias generales de alto riesgo.

### Cited Findings
- Los ETF domiciliados en EE. UU. no suelen tener el KID que exige PRIIPs para venta a minoristas. Se pueden mantener o vender, pero no comprar más. — [JustETF – ETF domiciliados en EE. UU.](https://www.justetf.com/es/news/etf/us-domiciled-etfs.html); [El Club de Inversión – MDY/IJH](https://www.elclubdeinversion.com/ufaq/puedo-comprar-etfs-estadounidenses-de-mid-caps-como-mdy-o-ijh-desde-espana/) **[snippet]**
- DEGIRO no puede ofrecer un ETF sin KID en el idioma local. — [Finantres – DEGIRO y regla KID](https://finantresnoticias.com/plataformas-de-inversion/degiro-etfs-no-puedes-comprar-en-espana-por-regla-kid/) **[snippet]**
- Los clientes profesionales MiFID II están exentos de PRIIPs y pueden comprar ETF de EE. UU. Fuente comercial. — [Finorum – ETF estadounidenses en Europa](https://finorum.com/es/etf-estadounidenses-en-europa/) **[snippet; verificar]**; FAQ oficial: [CNMV – FAQ PRIIPs](https://cnmv.es/docportal/legislacion/faq/faq_priips.pdf) **[no abierto]**
- MiCA: el art. 143.3 del Reglamento (UE) 2023/1114 permitía hasta 18 meses de transición. España terminó aplicando el plazo completo, y desde el 1-7-2026 sólo operan entidades con autorización completa. El registro de la CNMV tenía unos 134 proveedores habilitados a 1-7-2026; otras fuentes dan 137 en el registro del BdE. — [Osborne Clarke – Spain closes MiCAR transitional period](https://www.osborneclarke.com/insights/spain-closes-micar-transitional-period-crypto-asset-service-providers); [Cuatrecasas – régimen transitorio MiCA](https://www.cuatrecasas.com/es/spain/financiero/art/mica-regimen-transitorio-novedades); [elderecho.com](https://elderecho.com/?p=486391); [CNMV – FAQ MiCA](https://www.cnmv.es/docportal/Legislacion/FAQ/FAQ_MICA.pdf) **[snippet; las cifras divergen entre fuentes]**
- La CNMV y el BdE advierten de forma general que las criptomonedas son de alto riesgo y potencialmente no aptas para pequeños ahorradores (comunicado de 2021). Las ESAs actualizaron su advertencia en octubre de 2025. La CNMV publicó el 14-7-2026 una nota sobre entidades no autorizadas que ofrecen servicios cripto. — [Legaltoday – CNMV y BdE 2021](https://www.legaltoday.com/practica-juridica/derecho-mercantil/mercantil/la-cnmv-y-el-bde-advierten-que-las-criptodivisas-son-inversiones-de-alto-riesgo-no-aptas-para-clientes-minoritas-2021-03-11/); [ESAs – advertencia actualizada (ES)](https://www.esma.europa.eu/sites/default/files/2025-10/Updated_Joint_ESAs_revised_warning_on_crypto-assets_ES.pdf); [BdE Cliente Bancario – advertencia](https://clientebancario.bde.es/pcb/es/blog/los-supervisores-advierten-a-los-consumidores-de-los-riesgos-y-la-proteccion-limitada-de-determinados-criptoactivos.html) **[snippet]**

### Inferences
- El universo del proyecto debe usar ETF UCITS (IE/LU) como vehículos, no ETF de EE. UU. Esto es así con cualquier bróker de la UE, español o extranjero, salvo clasificación como profesional, que conlleva perder protecciones.
- Los ETP de cripto son, en la práctica, productos complejos (MiFID). Es esperable un test de conveniencia y posibles bloqueos según la entidad. Inferencia, no verificada con una norma CNMV específica.

### Gaps
- No encontré ninguna advertencia o restricción específica de la CNMV sobre ETP/ETN de cripto para minoristas en 2026. No se pudieron revisar el informe anual de la CNMV 2025 ni la nota de estabilidad de julio de 2026, que aparecen en los resultados.

## (B7) Protección del inversor: FOGAIN y FGD

### Takeaway
El FOGAIN cubre hasta 100.000 € por inversor y entidad a clientes de sociedades y agencias de valores y gestoras de carteras españolas, si la entidad no puede restituir valores o efectivo. No cubre las pérdidas de mercado ni la insolvencia del emisor. Los clientes de bancos están cubiertos por el FGD, con 100.000 € para depósitos y una cobertura separada de hasta 100.000 € para valores depositados (conocimiento previo, ver Gaps). Un bróker extranjero queda cubierto por el esquema de su país, que en la UE tiene un mínimo de 20.000 €.

### Cited Findings
- FOGAIN: cobertura de 100.000 € en España frente al mínimo europeo de 20.000 €. No cubre pérdidas por evolución de mercados ni por insolvencia del emisor. — [CNMV – Ficha FOGAIN (GR14)](https://www.cnmv.es/DocPortal/Publicaciones/Fichas/GR14_FOGAIN.pdf) **[snippet]**
- El límite es de 100.000 € por inversor y entidad. Se dirige a clientes de sociedades de valores, agencias de valores y SGC. Excluye a entidades financieras y personas vinculadas. Se financia con aportaciones anuales y cumple 25 años en 2026. — [Economipedia – FOGAIN](https://economipedia.com/definiciones/fondo-de-garantia-de-inversiones-fogain.html); [Funds Society](https://www.fundssociety.com/es/?p=303138) **[snippet]**
- Con cotitulares, cada uno está protegido hasta 100.000 €. Fuente divulgativa. — [HelpMyCash – FOGAIN](https://www.helpmycash.com/invertir/fondo-de-garantia-de-inversion/) **[snippet]**
- El RD 1180/2023 reforzó la protección del inversor (contenido no verificado). — [Noticias Jurídicas – RD 1180/2023](https://noticias.juridicas.com/actualidad/noticias/18623--real-decreto-1180-2023:-proteccion-de-inversores-y-refuerzo-del-sistema-financiero/) **[snippet]**

### Inferences
- Renta 4 Banco, Bankinter, MyInvestor (Andbank España), Openbank, Self Bank, ING e Inversis son entidades de crédito, así que su cobertura sería el FGD y no el FOGAIN. GVC Gaesco Valores e Interdin (si siguen siendo sociedades o agencias de valores) estarían en el FOGAIN. Hay que comprobar el tipo de licencia actual de cada una en los registros de la CNMV y el BdE.
- En cualquier caso, los valores segregados en custodia son propiedad del cliente. El fondo cubre sobre todo el riesgo de mala gestión o fraude de la custodia, no el de quiebra ordinaria con segregación correcta.

### Gaps
- Fuente oficial del FGD (fgd.es, Banco de España) con los importes vigentes: no consultada en esta sesión. Los 100.000 € de depósitos y los 100.000 € separados para valores en entidades de crédito son conocimiento previo, a verificar.
