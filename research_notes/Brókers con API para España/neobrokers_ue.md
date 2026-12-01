# Neobrókers y brókers de bajo coste de la UE con API, para un residente fiscal en España (diciembre de 2026)

Nota de método: se consultaron las fuentes el 2026-12-01. En esta sesión WebFetch no pudo resolver la mayoría de los dominios de primera mano (docs.trading212.com, support.bitpanda.com, it.scalable.capital, financemagnates.com). Por eso casi todos los hallazgos proceden de fragmentos de buscador que citan esas páginas y no de una lectura completa de la fuente primaria. Hay que tratar cada dato como "citado según el resultado de búsqueda" y volver a comprobarlo en la página oficial antes de usarlo en decisiones. No se pudo consultar ningún registro de reguladores (CNMV, BaFin, CySEC, KNF). Fecha de acceso de todas las URL: 2026-12-01.

## 1. ¿Qué bróker ofrece una API oficial (tipo, alcance, entorno demo, términos de uso de la automatización)?

### Conclusión
A diciembre de 2026, solo Trading 212 ofrece al cliente minorista una API REST de trading oficial y de autoservicio para acciones y ETF, con entorno demo separado. Sigue en beta (v0) y tiene limitaciones importantes. Scalable Capital (desde el 25-08-2026) y Bitpanda ofrecen acceso oficial mediante servidor MCP o CLI orientado a asistentes de IA. Scalable exige además aprobar manualmente cada operación, lo que impide una automatización completa. XTB cerró su xAPI el 14-03-2025. DEGIRO, Trade Republic y Lightyear no tienen API pública: solo hay librerías no oficiales obtenidas por ingeniería inversa, con riesgo de incumplir los términos de servicio. Revolut solo tiene API para cripto (Revolut X), no para acciones.

### Hallazgos citados

**Trading 212 (API pública oficial, beta v0)**
- Hay dos entornos separados: demo (paper trading) en `https://demo.trading212.com/api/v0` y real en `https://live.trading212.com/api/v0`. — [docs Trading 212 (vía búsqueda)](https://docs.trading212.com/api.md)
- La API solo está habilitada para cuentas Invest y Stocks ISA. Las cuentas CFD quedan fuera. — [docs Trading 212 – equity orders](https://docs.trading212.com/api/equity-orders)
- La documentación oficial (posiblemente desactualizada) dice que en cuenta real solo se admiten órdenes de mercado. — [docs Trading 212 – equity orders](https://docs.trading212.com/api/equity-orders). La contradice un mensaje del personal de Trading 212 en el foro: "limit, stop, and stop limit orders can now be placed via the API on real-money accounts… already live for everyone". Según ese mismo mensaje, se estaba regenerando la documentación. No se pudo confirmar la fecha del mensaje. — [Foro Trading 212 "API Update"](https://community.trading212.com/t/trading-212-api-update/87988?page=8)
- El foro también indica que en horario extendido solo se admiten órdenes de mercado. — [Foro Trading 212](https://community.trading212.com/t/trading-212-api-update/87988?page=8)
- No se pueden colocar órdenes por importe en euros, solo por cantidad de títulos. — [docs Trading 212](https://docs.trading212.com/api/equity-orders)
- Las órdenes solo se ejecutan en la divisa principal de la cuenta. — [docs Trading 212](https://docs.trading212.com/api/equity-orders)
- La documentación advierte que, en esta beta, el endpoint de órdenes "is not idempotent. Sending the same request multiple times may result in duplicate orders". — [docs Trading 212 – placeLimitOrder](https://docs.trading212.com/api/equity-orders/placelimitorder.md)
- Existe una página de límites de la API (rate limits) que no se pudo leer. — [docs Trading 212 – api limitations](https://docs.trading212.com/api/section/general-information/api-limitations)
- No hay SDK oficial de Python. Existen clientes de la comunidad (Go: kludw/t212; TS: bennycode/trading212-api). — [pkg.go.dev](https://pkg.go.dev/github.com/kludw/t212); [GitHub bennycode](https://github.com/bennycode/trading212-api)

**XTB (xAPI cerrada)**
- La ayuda oficial de XTB dice que el servicio de API en los hosts xapi.xtb.com y ws.xtb.com quedó desactivado el 14 de marzo de 2025. — [XTB Help Center](https://www.xtb.com/cy/help-center/our-platforms-2/do-you-offer-api-2); [Traders Union](https://tradersunion.com/news/brokers-news/show/4215856-xtb-ends-external-api-and/)
- Hay usuarios de Reddit que afirman que no habrá sustituto. Es una afirmación de la comunidad, no oficial. — [Reddit r/XTB (mirror)](https://axebps-redlib.hf.space/r/XTB/comments/1isak4q/xtb_killing_api)

**DEGIRO (sin API oficial)**
- DEGIRO no publica una API pública oficial. Sus apps web y móvil usan endpoints HTTP internos. — [APIs.io (tercero no afiliado)](https://apis.io/providers/degiro/)
- BrokerChooser (actualizado en mayo de 2026) dice que DEGIRO no ofrece MetaTrader ni acceso por API. — [BrokerChooser](https://brokerchooser.com/broker-reviews/degiro-review/automated-trading-systems)
- Existe la librería no oficial de Python `degiro-connector`, en PyPI y GitHub. — [PyPI degiro-connector](https://pypi.org/project/degiro-connector)
- El README de la librería npm `degiro-api` advierte que DEGIRO "could block your account if they catch you using automation scripts". — [npm degiro-api](https://www.npmjs.org/package/degiro-api)

**Trade Republic (sin API oficial)**
- `pytr` es una librería para la "private API" de Trade Republic, sin afiliación con Trade Republic Bank GmbH, y la mantiene la organización pytr-org. — [GitHub pytr-org/pytr](https://github.com/pytr-org/pytr); [PyPI pytr](https://pypi.org/project/pytr/0.3.0)
- Hay otros SDK no oficiales (`trade-republic-api`, `trade-republic` en PyPI y `trade-republic-sdk` en npm) que piden usarlos "in accordance with Trade Republic's terms of service". — [npm trade-republic-sdk](https://npmjs.com/package/trade-republic-sdk); [PyPI trade-republic](https://pypi.org/project/trade-republic/0.0.2/)

**Scalable Capital ("Agentic Investing": MCP + CLI oficiales)**
- Lanzado el 25-08-2026. Se activa en web (Perfil > Seguridad) y funciona con asistentes compatibles con MCP (ChatGPT, Claude, Grok). — [Newsroom Scalable](https://at.scalable.capital/en/newsroom/agentic-investing); [ETF Express 2026-08-25](https://etfexpress.com/2026/08/25/scalable-capital-opens-platform-to-ai-assistants-via-agentic-investing/)
- Ofrece un servidor MCP y una aplicación CLI que se instala en el equipo del usuario. Desde el primer día permite operar, crear planes de ahorro, gestionar listas de seguimiento y alertas. — [Newsroom Scalable](https://it.scalable.capital/en/newsroom/agentic-investing)
- El usuario debe aprobar explícitamente cada operación o plan de ahorro antes de su ejecución, y los agentes nunca gestionan pagos. — [Newsroom Scalable](https://at.scalable.capital/en/newsroom/agentic-investing); [Fortune 2026-08-26](https://fortune.com/2026/08/26/scalable-capital-claude-chatgpt-traders-bank-invest/)
- Según Scalable, las operaciones generadas por IA se ejecutan "at the investor's own risk" y no constituyen asesoramiento. — [Newsroom Scalable](https://at.scalable.capital/en/newsroom/agentic-investing)
- La FAQ de Scalable indica que no hay cuenta demo. — [Scalable FAQ (vía búsqueda)](https://de.scalable.capital/en/trading-faq)
- Un medio secundario afirma que Scalable publicó 39 comandos del CLI. No se ha verificado. — [haipay.net](https://www.haipay.net/news/scalable-agentic-investing-39-commands)

**Bitpanda (API del bróker y MCP oficiales; API B2B aparte)**
- Un artículo de soporte describe una "API & MCP" para el producto bróker que permite consultar saldos y operar con cripto, acciones, ETF y metales. No se pudo leer el artículo completo. — [Bitpanda Support](https://support.bitpanda.com/hc/en-us/articles/29245292945052)
- Hay un directorio de terceros que menciona un servidor MCP oficial, una "Agent Skill" y una CLI en Go (`bp`), con documentación en developers.bitpanda.com. No se ha verificado. — [APIs.io Bitpanda](https://apis.io/providers/bitpanda/)
- Bitpanda Technology Solutions es una API B2B para socios con cripto, acciones y ETF. — [Bitpanda Tech](https://www.bitpanda.com/en/tech/platform)
- Bitpanda publica términos propios para su "Advanced Trading API" (exchange de cripto). — [Bitpanda legal](https://www.bitpanda.com/en/legal/advanced-trading-api)
- Las "Bitpanda Stocks" no son acciones, sino contratos que replican el precio e incluyen dividendos. — [resultado de búsqueda citando bitpanda.com/en/stocks](https://bitpanda.com/en/stocks). En enero de 2026 Bitpanda anunció trading de acciones y ETF. No consta si son valores reales. — [The Block 2026-01-21](https://www.theblock.co/news/markets/2026-01-21-bitpanda-to-launch-stock-and-etf-trading-as-crypto-exchanges-pivot-to-full-stack-financial-apps-386505)

**Revolut (API solo para cripto)**
- Revolut X tiene una API REST de cripto (revx.revolut.com) con datos de mercado, cuenta y órdenes. Las claves pueden ser de solo lectura o de trading completo. — [Revolut Developer](https://developer.revolut.com/docs/api/revolut-x-crypto-exchange); [Revolut Help](https://help.revolut.com/help/wealth/cryptocurrencies/crypto-exchange/api-trading/question-what-api-does-revolut-x-provide/)
- Revolut X también se conecta con asistentes de IA (blog en español). — [Revolut blog ES](https://www.revolut.com/es-ES/blog/post/revolut-x-connects-with-your-ai-assistant/)
- No se encontró API pública para acciones. El backend de acciones y ETF es Upvest, una API B2B. — [Upvest](https://upvest.co/success-stories/revolut-scales-its-stocks-and-etfs-offering-to-millions-end-users-with-upvest)

**Lightyear (sin API pública)**
- No publica una API ni un portal para desarrolladores. Su app de EE. UU. en Reino Unido funcionaba sobre la Broker API de Alpaca. — [API Evangelist](https://providers.apievangelist.com/providers/lightyear/); [Alpaca blog](https://alpaca.markets/blog/lightyear-launches-commission-free-trading-app-in-the-uk-with-alpaca-broker-api)

### Inferencias
- Para un sistema Python autónomo con rebalanceo mensual, Trading 212 es el único de la lista con API oficial de trading y demo. Sus carencias pesan: es beta, las órdenes no son idempotentes (el sistema tendría que reconciliar con el endpoint de órdenes o del historial antes de reintentar), no admite órdenes por importe (hay que calcular títulos, aunque admita fracciones) y no está claro si existen órdenes limitadas en real.
- Scalable y Bitpanda permiten "semiautomatizar": el sistema propone y una persona confirma, en el caso de Scalable por diseño. Para rebalanceo mensual esto puede bastar e incluso encaja con el principio del proyecto de que el Risk Engine y la supervisión humana pueden vetar. Pero no es ejecución autónoma.
- Usar pytr o degiro-connector para operar con dinero real tiene riesgo de bloqueo de cuenta y de roturas cuando cambian los endpoints internos. Se puede considerar aceptable solo para leer la cartera, nunca para órdenes.
- Fuera de esta lista, el bróker con API oficial completa más usado desde España es Interactive Brokers (TWS/Client Portal API, con paper trading). Lo cubren otros investigadores y aquí no se ha verificado.

### Lagunas
- No se pudo leer el texto exacto de los términos de servicio sobre automatización o scraping de DEGIRO, Trade Republic, Trading 212 (condiciones de uso de la API) ni Scalable. Los dominios estaban bloqueados en la sesión.
- No se conocen los rate limits exactos de la API de Trading 212, ni si existe el endpoint de pies/planes ni el estado de las órdenes limitadas en real a diciembre de 2026.
- No se pudo confirmar el alcance exacto (lectura u operaciones, confirmación manual o no) de la API y MCP del bróker Bitpanda, ni su disponibilidad en España.
- No se sabe si el CLI de Scalable admite confirmación no interactiva (no debería, según la nota de prensa).

## 2. Entidad que presta servicio en España, regulador, pasaporte CNMV, protección del inversor y particularidades fiscales españolas

### Conclusión
DEGIRO (flatexDEGIRO Bank, BaFin, registrada en la CNMV) y Scalable Capital (banco alemán, BaFin, libre prestación) operan desde Alemania sin sucursal fiscal. Trade Republic abrió sucursal en España el 5-06-2025 y retiene IRPF al 19 % a los clientes con IBAN español. XTB opera mediante sucursal española supervisada por la CNMV desde 2008 y, según secundarias, retiene. En Trading 212 las fuentes discrepan sobre la entidad que firma con el cliente español (Chipre/CySEC o Alemania/BaFin).

### Hallazgos citados
- DEGIRO está regulada por BaFin y Bundesbank y figura en el registro de la CNMV con el nº 516. — [Finantres Noticias (secundaria)](https://finantresnoticias.com/plataformas-de-inversion/degiro-comisiones-brokers-datos-oficiales/); [Rankia](https://www.rankia.com/blog/mejores-brokers/4343391-analisis-degiro-comisiones-regulacion-mercados-opiniones)
- Scalable Capital Bank GmbH es una entidad de crédito alemana supervisada por BaFin y Bundesbank, inscrita en la CNMV en libre prestación de servicios, sin oficina en España y con IBAN alemán. — [Rankia Scalable](https://www.rankia.com/blog/mejores-brokers/5181587-scalable-capital-opiniones-comisiones-regulacion-plataforma-review); [Boglehub](https://boglehub.com/blog/scalable-capital-opinion-2026)
- Trade Republic abrió sucursal española el 5-06-2025. Desde entonces retiene el 19 % sobre intereses, dividendos y reembolsos de fondos, solo a clientes con IBAN ES, y comunica la información a la AEAT. Antes de esa fecha no había retención. — [Inversor Hispano](https://inversorhispano.com/blog/como-declarar-trade-republic-renta-2026); [Cuadrate](https://cuadrate.es/blog/trade-republic-iban-es-retencion-renta-2025); [Rankia](https://www.rankia.com/blog/mejores-brokers/6785852-como-declarar-cartera-inversion-trade-republic-hacienda). Contradicho por Zygnio ("no aplica retención"), que parece anterior a la sucursal y probablemente esté desactualizado. — [Zygnio](https://zygnio.com/blog/trade-republic-espana-opiniones-fiscalidad/)
- Trade Republic ofrece en la app un informe fiscal con retenciones, dividendos y plusvalías calculadas por FIFO. La retención en origen de los dividendos extranjeros hay que consignarla manualmente para la deducción por doble imposición. — [MiCartera](https://micartera.app/blog/informe-fiscal-trade-republic-2025-interpretar); [TaxDown](https://taxdown.es/inversion-acciones-bolsa/trade-republic-declaracion-renta-hacienda)
- XTB tiene sucursal en España desde 2008, regulada por la CNMV, con "retención automática". — [Rankia XTB](https://www.rankia.com/blog/mejores-brokers/4528210-analisis-xtb-regulacion-comisiones-productos-plataformas-opiniones); [Finect](https://www.finect.com/usuario/avillanuevae/articulos/xtb-opiniones-y-analisis-del-broker-2025)
- Trading 212: según unas fuentes, el cliente español contrata con Trading 212 Markets Ltd (CySEC 398/21, Chipre); según otras, con Trading 212 EU GmbH (BaFin). Otra reseña habla de la entidad búlgara o chipriota y de jurisdicción ajena a la CNMV. — [Finantres](https://finantres.com/trading-212-opiniones/); [Awake Trader](https://www.awaketrader.com/educacion/trading-212-espana-review); [Rankia](https://www.rankia.com/brokers/trading-212)
- Revolut ofrece acciones y ETF con backend Upvest. — [Upvest](https://upvest.co/success-stories/revolut-scales-its-stocks-and-etfs-offering-to-millions-end-users-with-upvest)

### Inferencias
- Para el sistema, que un bróker retenga en España (Trade Republic con IBAN ES, XTB) simplifica la contabilidad fiscal, pero no evita registrar los lotes FIFO de forma independiente para reconciliar.
- Las entidades bancarias alemanas (DEGIRO tras su integración en flatexDEGIRO Bank, Scalable, Trade Republic) suelen combinar la segregación de valores (MiFID) con el Fondo de Garantía de Depósitos alemán de 100.000 € para el efectivo, y las ESI con el esquema de indemnización de 20.000 €. No se ha verificado en esta sesión para cada entidad: tómese como marco general.

### Lagunas
- No se pudieron consultar los registros de la CNMV, BaFin, CySEC ni KNF para confirmar números de registro, tipo de pasaporte (sucursal o libre prestación) ni entidad contratante.
- Falta confirmar, por entidad, el esquema de indemnización (EdW alemán, ICF chipriota, FOGAIN, FGD), la garantía de depósitos y su importe.
- Entidad de Lightyear (Estonia), Bitpanda (Austria) y Revolut (Revolut Securities Europe, Lituania) para España: no verificado.
- Falta confirmar si XTB retiene sobre plusvalías o solo sobre dividendos e intereses.

## 3. Productos: acceso a BME, ETF/ETC UCITS y bolsas, ETP de cripto, fondos, fracciones y planes de ahorro

### Conclusión
Las fuentes secundarias encontradas apenas detallan la ejecución por bolsa. DEGIRO ofrece BME con tarifa propia y ETF de su "Selección Principal" cotizados en Tradegate. XTB ofrece acciones y unos 1.900–2.300 ETF. Bitpanda, como contratos, y Revolut ofrecen acciones o ETF, y cripto directa. Faltan casi todos los detalles sobre la bolsa de ejecución de las acciones españolas en Trade Republic, Scalable y Trading 212.

### Hallazgos citados
- DEGIRO: hay tarifa específica para acciones españolas (BME). La "Selección Principal" reúne más de 1.000 ETF cotizados en Tradegate. — [Finantres Noticias](https://finantresnoticias.com/plataformas-de-inversion/degiro-comisiones-brokers-datos-oficiales/); [Rankia](https://www.rankia.com/blog/mejores-brokers/4343391-analisis-degiro-comisiones-regulacion-mercados-opiniones)
- XTB: acciones y ETF; el número de ETF varía según la fuente (más de 2.300 o más de 1.900). Un comparador marca la comisión de cripto como "Gratis". No verificado. — [Rankia XTB](https://www.rankia.com/blog/mejores-brokers/4528210-analisis-xtb-regulacion-comisiones-productos-plataformas-opiniones); [Comparador Financiero](https://comparadorfinanciero.com/comparadores/brokers/xtb-broker)
- Scalable: planes de ahorro accesibles también por MCP/CLI. — [Newsroom Scalable](https://at.scalable.capital/en/newsroom/agentic-investing)
- Bitpanda: más de 10.000 acciones y ETF (web de consumo) frente a más de 2.300 para socios API. Las cifras difieren. Las acciones son contratos. — [Bitpanda stocks](https://bitpanda.com/en/stocks); [Bitpanda Tech](https://www.bitpanda.com/en/tech/platform)
- Revolut: más de 4.000 acciones en la app. — [Revolut stocks](https://www.revolut.com/stocks/)
- Trading 212 admite cuentas multidivisa. — [Trading 212 ES multi-currency](https://www.trading212.com/es/multi-currency)

### Inferencias
- Si el sistema necesita acciones españolas ejecutadas en BME (y no en un MTF alemán), hay que verificar la bolsa de ejecución de cada bróker. Muchos neobrókers alemanes ejecutan en gettex, LS Exchange o Tradegate, con spreads que el backtest debe modelar.
- Para ETP de BTC y ETH (ETC/ETN en Xetra o SIX), los brókers alemanes deberían darles acceso. No se ha verificado en esta sesión.

### Lagunas
- No hay datos verificados sobre el acceso a BME en Trade Republic, Scalable, Trading 212, Lightyear ni Revolut.
- No hay listas de ETP de cripto disponibles por bróker.
- No hay información sobre fondos de inversión (fondos UCITS no cotizados) por bróker.
- No hay detalles sobre fracciones en ETF europeos ni sobre la oferta de planes de ahorro por bróker, salvo Scalable.

## 4. Comisiones (ejemplos de 1.000 € y 10.000 € en Xetra y BME), divisa, custodia e inactividad

### Conclusión
Los datos son incompletos y proceden de comparadores. DEGIRO cobra unos 2 € por orden de acciones españolas o de EE. UU., 1 € en ETF de la Selección Principal, 0,25 % por cambio de divisa y conectividad de hasta 2,50 €/año por mercado (BME excluida). XTB cobra 0 % hasta 100.000 €/mes, después 0,2 % con mínimo de 10 €, más un 0,5 % por cambio de divisa. Scalable cobra 0,99 € por orden en el plan gratuito o 4,99 €/mes en Prime+ (órdenes de 250 € o más gratuitas). Trading 212 no cobra comisión y aplica un 0,15 % por cambio de divisa.

### Hallazgos citados
- DEGIRO: acciones de España y EE. UU. a 2 € (1 € de comisión más 1 € de tramitación); ETF de la Selección Principal a 1 € (0 € más 1 € de tramitación); otros ETF a 3 €; cambio de divisa del 0,25 %; conectividad del 0,25 % del valor con un máximo de 2,50 € por año y mercado, excluida la Bolsa de Madrid; sin custodia ni inactividad. — [Finantres Noticias](https://finantresnoticias.com/plataformas-de-inversion/degiro-comisiones-brokers-datos-oficiales/); [Rankia](https://www.rankia.com/blog/mejores-brokers/4343391-analisis-degiro-comisiones-regulacion-mercados-opiniones). Contradicho por Awake Trader para BME (0,50 € + 0,03 %) y Xetra (1 € + 0,03 %), no contrastado. — [Awake Trader](https://www.awaketrader.com/educacion/degiro-espana-review)
- XTB: 0 % en acciones y ETF hasta 100.000 €/mes de volumen; por encima, 0,2 % con mínimo de 10 €; cambio de divisa del 0,5 %; posible comisión de inactividad de 10 € tras 12 meses (una fuente). — [Rankia XTB](https://www.rankia.com/blog/mejores-brokers/4528210-analisis-xtb-regulacion-comisiones-productos-plataformas-opiniones); [Finantres XTB](https://finantres.com/xtb-opiniones/)
- Scalable: plan gratuito a 0,99 € por orden (otra fuente menciona 0,99 € o 3,99 €); Prime+ a 4,99 €/mes, con órdenes gratuitas desde 250 €. — [extraETF](https://extraetf.com/es/cuenta-valores/oferta-scalable-capital); [Rankia Scalable](https://www.rankia.com/blog/mejores-brokers/5181587-scalable-capital-opiniones-comisiones-regulacion-plataforma-review)
- Trading 212 Invest: 0 € de comisión, 0 € de custodia y 0,15 % por cambio de divisa. — [Finantres](https://finantres.com/trading-212-opiniones/); [Rankia](https://www.rankia.com/blog/mejores-brokers/7274121-trading212-vs-trade-republic-que-broker-mejor)

### Inferencias (cálculos sobre las tarifas citadas, sin verificar en la tarifa oficial)
- Orden de 1.000 € en un ETF de Xetra: DEGIRO cuesta 1 € si el ETF está en la Selección Principal, pero se ejecuta en Tradegate, no en Xetra. Fuera de ella, unos 3 € (≈0,30 %). XTB: 0 €. Scalable gratuito: 0,99 €. Trading 212: 0 €.
- Orden de 10.000 €: DEGIRO, entre 1 € y 3 €. XTB: 0 € mientras el volumen mensual sea inferior a 100.000 €. Scalable gratuito: 0,99 €. Trading 212: 0 €.
- Acción española de 1.000 € o 10.000 €: DEGIRO, unos 2 € (con el esquema alternativo, 0,80 € o 3,50 €), más el impuesto español sobre transacciones financieras del 0,2 % si la capitalización supera 1.000 M€, es decir, 2 € o 20 €, en cualquier bróker.
- En los brókers "sin comisión", el coste real está en el spread o la bolsa de ejecución y en el cambio de divisa. El backtest debe modelarlos explícitamente, como exige el proyecto.

### Lagunas
- Ninguna tarifa se verificó en la página oficial. Faltan las tarifas de Trade Republic (habitualmente 1 € por orden y planes de ahorro gratuitos; no verificado en esta sesión), Lightyear, Bitpanda y Revolut.
- Falta la bolsa de ejecución por defecto de las acciones de BME en cada bróker.

## 5. Fiscalidad española: Modelos 720 y 721 y retención

### Conclusión
Solo hay hallazgos citados sobre la retención: Trade Republic retiene con IBAN ES desde junio de 2025 y XTB retiene vía sucursal, según secundarias. Los brókers sin sucursal (DEGIRO, Scalable y, presumiblemente, Trading 212) no retienen, y el contribuyente lo declara todo.

### Hallazgos citados
- Trade Republic, sucursal en España: retención del 19 % e información a la AEAT, solo con IBAN ES. — [Inversor Hispano](https://inversorhispano.com/blog/como-declarar-trade-republic-renta-2026); [Cuadrate](https://cuadrate.es/blog/trade-republic-iban-es-retencion-renta-2025)
- XTB, sucursal de la CNMV: "retención automática". — [Finect](https://www.finect.com/usuario/avillanuevae/articulos/xtb-opiniones-y-analisis-del-broker-2025)
- Scalable opera sin oficina en España y con IBAN alemán. — [Boglehub](https://boglehub.com/blog/scalable-capital-opinion-2026)
- Las casillas del IRPF que citan las secundarias son incoherentes entre sí (intereses en la 0027 o la 032; retenciones en la 0029 o la 0597). — [MiCartera](https://micartera.app/blog/intereses-trade-republic-cuenta-remunerada-renta-2025); [Zygnio](https://zygnio.com/blog/trade-republic-espana-opiniones-fiscalidad/)

### Inferencias
- El Modelo 720 (bienes en el extranjero; valores con umbral general de 50.000 €) afectaría a los valores custodiados por entidades extranjeras sin sucursal española. La sucursal española de Trade Republic o XTB podría cambiar este análisis, según donde estén depositados los valores. No se ha verificado en esta sesión: requiere confirmación con la AEAT o un asesor.
- El Modelo 721 (criptomonedas en el extranjero) aplicaría a la cripto directa en custodios extranjeros (Bitpanda, Revolut X), no a los ETP de cripto, que son valores. No se ha verificado.

### Lagunas
- No se encontraron fuentes primarias (AEAT ni brókers) sobre el Modelo 720 y la sucursal de Trade Republic, ni sobre el Modelo 721 en Bitpanda o Revolut.
- No se ha confirmado si Trading 212, Lightyear o Revolut retienen en España.
