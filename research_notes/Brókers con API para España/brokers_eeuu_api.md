# Brókers estadounidenses "API-first" para un minorista residente en España (dic. 2026)

Alcance: Alpaca (incl. Alpaca Europe / WealthKernel), Tradier, TradeStation (incl. TradeStation Europe B.V.), Charles Schwab (Trader API, cuenta internacional), tastytrade, Webull (OpenAPI / Webull EU) y eToro (API pública).

**Fecha de acceso de todas las fuentes: 2026-12-01.**

**Aviso metodológico importante:** en esta sesión la descarga directa de páginas (WebFetch) estaba bloqueada por la red (alpaca.markets y api-portal.etoro.com no resolvían). Todos los hechos proceden de **fragmentos de resultados de búsqueda** que citan las URL indicadas; no se ha podido leer la página completa. Cuando la fuente es un blog o comparador y no la web oficial, se indica. Antes de usar cualquier dato para una decisión, verificar en la fuente primaria, en el registro de la CNMV y en el de ESMA (no consultados directamente).

---

## 1. ¿Aceptan residentes en España/UE (cuentas individuales)? Entidad, regulador, CNMV/pasaporte y protección del inversor

### Takeaway
Todos los brókers del alcance aceptan, en principio, residentes españoles, pero por vías muy distintas: entidades estadounidenses (SIPC, sin pasaporte UE) en Alpaca US, Tradier, Schwab y tastytrade; entidades UE con pasaporte MiFID en TradeStation Europe (AFM, NL), Webull EU (AFM, NL) y eToro (CySEC, CY). Alpaca Europe (WealthKernel Spain A.V., CNMV n.º 328) existe, pero se comercializa como infraestructura B2B ("Broker API" para fintechs), no como cuenta directa para un particular.

### Cited Findings

**Alpaca**
- Alpaca afirma que admite cuentas de bróker en vivo para "muchos" residentes no estadounidenses según el país de residencia; verificación de identidad con proveedores internacionales (ID fiscal del país de residencia, documento con foto y domicilio, selfie) — [Alpaca Learn: How to Open a Live Trading Account as a Non-US Resident](https://alpaca.markets/learn/live-trading-account-non-us); [Alpaca Support: Is Alpaca available outside the US?](https://alpaca.markets/support/is-alpaca-available-outside-the-us)
- La página oficial "Countries Alpaca is available" (actualizada feb. 2026 según el snippet) no mostraba en el fragmento la lista de países; remite a soporte para confirmar un país concreto — [Alpaca Support: countries alpaca is available](https://alpaca.markets/support/countries-alpaca-is-available)
- Alpaca eliminó el depósito mínimo de 30.000 USD para no residentes individuales (desde 1 USD); los 30.000 USD siguen aplicando a cuentas de empresa. Fuentes antiguas (foro 2020) aún mencionan el mínimo de 30.000 USD: obsoletas — [Alpaca Support: account minimum](https://alpaca.markets/support/is-there-an-account-minimum-for-live-brokerage-accounts-2); [foro Alpaca (antiguo)](https://forum.alpaca.markets/t/are-non-us-entitled-to-trade-through-alpaca-api-now-or-not-yet/4520)
- Alpaca anunció (21-abr-2026) la adquisición de WealthKernel y el lanzamiento de negociación de renta variable europea; WealthKernel opera ahora como "Alpaca Europe" — [BusinessWire 2026-04-21](https://www.businesswire.com/news/home/20260421441080/en/Alpaca-Expands-into-Europe-with-WealthKernel-Acquisition-and-Launch-of-European-Equities-Trading); [WealthKernel news](https://www.wealthkernel.com/news/alpaca-expands-into-europe-with-wealthkernel-acquisition-and-launch-of-european-equities-trading)
- WealthKernel Spain, A.V., S.L.U. está autorizada y registrada por la CNMV (n.º 328), Madrid; Alpaca Europe es también nombre comercial de WealthKernel Limited (FCA ref. 723719) — [Alpaca: Broker API for Europe](https://alpaca.markets/eu/broker); [Alpaca blog EEA passporting](https://alpaca.markets/blog/alpaca-completes-eea-passporting-to-29-countries-expanding-access-to-regulated-investment-services-across-europe/)
- Alpaca completó (7-jul-2026) el pasaporte de sus servicios regulados a 29 países del EEE desde el hub español — [BusinessWire 2026-07-07](https://www.businesswire.com/news/home/20260707116782/en/Alpaca-Completes-EEA-Passporting-to-29-Countries-Expanding-Access-to-Regulated-Investment-Services-Across-Europe); [Finance Magnates](https://www.financemagnates.com/forex/alpaca-passports-investment-services-into-29-eea-countries-from-spanish-hub/)
- Los anuncios describen servicios para "partners" (fintechs e instituciones), p. ej. Vesto en España y Andorra sobre Alpaca — [Alpaca blog: Vesto](https://alpaca.markets/blog/how-vesto-is-expanding-financial-access-in-spain-and-andorra-with-alpaca/)
- Los servicios de corretaje de valores (en EE. UU.) los presta Alpaca Clearing, miembro FINRA/SIPC — [Alpaca: Broker API for Europe](https://alpaca.markets/eu/broker)

**Tradier**
- La página oficial de países permitidos y bloqueados de Tradier incluye España entre los países donde Tradier Brokerage puede abrir cuentas — [Tradier Support: Permitted and Blocked Countries](https://support.tradier.com/kb/guide/en/permitted-and-blocked-countries-CLzSa0D1rf/Steps/4997916)
- Tradier lanzó en 2021 un onboarding digital para clientes de 75 países; >88 % de sus cuentas son domésticas (EE. UU.) — [Tradier press release](https://tradier.com/company/press/tradier-brokerage-announces-a-new-digital-onboarding-process-for-customers-of-75-countries-to-enhance-the-experience-for-the-global-active-trading-community-and-its-marketplace-of-platforms)

**TradeStation**
- TradeStation lanzó TradeStation Europe B.V. (Ámsterdam), empresa de servicios de inversión MiFID regulada por la AFM neerlandesa, disponible en los 30 países del EEE; nota de prensa de 9-10 jun. 2026 — [TradeStation press](https://www.tradestation.com/press-and-news/tradestation-expands-into-europe-unlocking-full-us-trading-experience-for-retail-and-institutional-investors/); [BusinessWire 2026-06-09](https://www.businesswire.com/news/home/20260609067154/en/TradeStation-Expands-into-Europe-Unlocking-Full-U.S.-Trading-Experience-for-Retail-and-Institutional-Investors); [Finance Magnates](https://www.financemagnates.com/forex/tradestation-takes-the-mifid-route-to-bring-europe-closer-to-wall-street/)
- Según un comparador, TradeStation Securities (EE. UU.) atiende a clientes de EE. UU., TradeStation International Ltd (Reino Unido) a internacionales, y TradeStation Europe B.V. al EEE — [Bankeronwheels (secundaria)](https://www.bankeronwheels.com/tradestation-review/)

**Charles Schwab**
- Varios comparadores (no Schwab) indican que residentes en España pueden abrir una Schwab One International; Francia, Italia y gran parte de Europa central/oriental no. Las listas de países de terceros se contradicen en algunos países (p. ej. Países Bajos) — [investingintheweb (secundaria)](https://investingintheweb.com/brokers/charles-schwab-europe/); [eupersonalfinance (secundaria)](https://www.eupersonalfinance.eu/articles/charles-schwab-europe); [savvynomad (secundaria)](https://blog.savvynomad.io/charles-schwab-international-account/)
- Schwab tiene páginas oficiales en español para abrir cuenta internacional, pero en los fragmentos no se indicaba explícitamente si España está admitida — [Schwab International: cómo abrir una cuenta](https://international.schwab.com/es/como-abrir-una-cuenta/abrir-cuenta)
- Hay informes de 2026 de custodios de EE. UU. (Fidelity, Schwab, IBKR) cerrando cuentas de no residentes/expatriados — [Aequify (secundaria)](https://www.aequify.com/blogs/us-custodians-closing-nonresident-accounts)

**tastytrade**
- tastytrade admite cuentas internacionales para clientes de "países seleccionados"; la lista se actualiza a menudo y está en su centro de ayuda; contacto accounts@tastytrade.com. Tipos: individual margen, individual efectivo y conjunta; no entidades — [tastytrade: international account](https://tastytrade.com/learn/accounts/account-types/international-account/); [tastytrade help: account types](https://tastyworks.freshdesk.com/support/solutions/articles/43000435221-account-types)
- Un comparador afirma que los clientes en España se tratan como cuentas internacionales en USD (no confirma elegibilidad) — [comparebroker.io (secundaria)](https://comparebroker.io/brokers/tastytrade-review-spain)

**Webull**
- Webull Securities (Europe) B.V., autorizada por la AFM (sept. 2024), con pasaporte EEE; el centro de ayuda de Webull EU lista Países Bajos, Alemania, España e Italia como países donde se puede abrir cuenta — [Webull EU FAQ 1087](https://www.webull.eu/help/faq/1087); [Finance Magnates: Webull enters Italy](https://www.financemagnates.com/forex/webull-enters-italy-putting-portugal-next-in-line-as-eu-footprint-reaches-four/)
- Fechas de llegada a España contradictorias: "Q2 2026" según una fuente; "agosto" según otra — [investingintheweb (secundaria)](https://investingintheweb.com/investment-apps/webull-europe/); [fintechfinder (secundaria)](https://fintechfinder.com/blog/is-webull-available-in-europe/)
- La custodia/liquidación de Webull EU la presta Upvest (las comisiones incluyen sus costes) — [investingintheweb: Webull fees (secundaria)](https://investingintheweb.com/brokers/webull-fees/)

**eToro**
- eToro (Europe) Ltd figura en el registro de la CNMV como proveedor de servicios de criptoactivos (CASP) bajo MiCA, con alta 16-01-2025 y autoridad de origen CySEC (licencia CySEC 109/10); no tiene licencia española propia, opera en España por pasaporte — [finantres (secundaria)](https://finantres.com/etoro-cnmv/); [BeInCrypto](https://es.beincrypto.com/espana-etoro-registro-cnmv-ofrecer-servicios-criptomonedas/); [TradingView/Cointelegraph](https://es.tradingview.com/news/cointelegraph:c60b6ccec09cd:0/)
- El periodo transitorio de MiCA en España terminó el 1-jul-2026 — [ahorrainversion (secundaria)](https://www.ahorrainversion.com/blog/exchange-cripto-pierde-licencia-mica-espana)

**Protección del inversor (SIPC)**
- SIPC no depende de ciudadanía ni residencia: protege a clientes de firmas miembro de SIPC; límite 500.000 USD por cliente y firma, de los que 250.000 USD en efectivo; no cubre pérdidas de mercado ni criptoactivos no registrados como valores; no protege a clientes de un bróker no-SIPC aunque use un miembro SIPC como compensador — [SIPC: What SIPC protects](https://sipc.org/for-investors/what-sipc-protects); [SIPC Investor FAQs](https://www.sipc.org/for-investors/investor-faqs); [SEC/Investor.gov bulletin](https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins/investor-bulletins/investor-bulletin-sipc-protection-part-1-sipc-basics)

### Inferences
- Para un particular español que quiera usar la **Trading API de Alpaca directamente**, la vía documentada es la cuenta internacional de la entidad estadounidense (Alpaca Securities LLC, FINRA/SIPC), no Alpaca Europe. Alpaca Europe (CNMV 328) se presenta como B2B (Broker API para partners); no encontré evidencia de que un particular pueda abrir cuenta directa con WealthKernel Spain.
- Clientes de la entidad española (vía partner) estarían en principio cubiertos por el FOGAIN (fondo español de garantía de inversiones, 100.000 €), y clientes de entidades neerlandesas (TradeStation Europe, Webull EU) por el sistema de indemnización neerlandés (ICS, 20.000 €), y de eToro Europe por el ICF chipriota (20.000 €). **Ninguna de estas cifras se ha verificado en esta sesión**: son conocimiento previo y deben comprobarse.
- Brókers de EE. UU. sin pasaporte (Tradier, Schwab, tastytrade, Alpaca US) operan con clientes españoles por iniciativa propia del cliente ("reverse solicitation"); no tienen registro CNMV. Ello implica ausencia de supervisión de conducta española/UE y de acceso al servicio de reclamaciones de la CNMV. Inferencia; no verificado en el registro CNMV.

### Gaps
- No se pudo leer la lista oficial de países de Alpaca ni confirmar si España aparece (página bloqueada).
- No se verificó directamente el registro de la CNMV (n.º 328 de WealthKernel Spain; pasaportes de TradeStation Europe B.V., Webull Securities (Europe) B.V. y eToro (Europe) Ltd como ESI) ni el de ESMA.
- tastytrade: no se encontró confirmación oficial de que España esté en la lista de países admitidos.
- Schwab: no hay confirmación de fuente primaria de que España esté admitida; sólo comparadores.
- TradeStation International Ltd (UK): no se aclaró si sigue aceptando residentes del EEE tras la creación de la entidad neerlandesa (lo lógico es que se les dirija a la B.V.).

---

## 2. Detalles oficiales de la API (REST/WebSocket, SDK Python, autenticación, límites, paper trading, claves sólo de trading)

### Takeaway
Las APIs más maduras para un sistema propio son las de Alpaca (claves API, paper trading nativo, gratis), tastytrade (OAuth, sandbox) y Schwab (OAuth, aprobación individual). eToro tiene API pública desde oct. 2025 con entorno demo y sin retiradas por API. Webull ofrece OpenAPI con SDK Python oficial que incluye Webull EU. Para TradeStation Europe no se confirmó qué API está disponible para clientes del EEE.

### Cited Findings

**Alpaca**
- La negociación de valores cotizados en EE. UU. vía API es sin comisión para cuentas individuales de efectivo; aplican tasas SEC/FINRA (TAF en ventas, CAT fee) — [Alpaca Learn non-US](https://alpaca.markets/learn/live-trading-account-non-us); [BrokerChooser Alpaca review (secundaria)](https://brokerchooser.com/broker-reviews/alpaca-trading-review)
- Plan de datos gratuito vs. plan de datos de 99 USD/mes (según blog de terceros) — [jorgai (secundaria)](https://jorgai.com/blog/alpaca-api-key-pricing)
- Alpaca Europe ofrece una "Broker API for Europe" para partners — [Alpaca EU Broker](https://alpaca.markets/eu/broker)

**Tradier**
- Tradier se posiciona como bróker con "marketplace de plataformas conectadas por API" — [PR Newswire 2021](https://prnewswire.com/news-releases/tradier-brokerage-announces-a-new-digital-onboarding-process-for-customers-of-75-countries-to-support-its-growing-global-active-trading-community-and-its-marketplace-of-api-connected-platform-301326668.html)

**TradeStation**
- La nota de prensa europea menciona herramientas en escritorio, web, móvil y "tecnologías API" para conectar plataformas de terceros, pero sin detallar una API específica para clientes del EEE — [TradeStation press](https://www.tradestation.com/press-and-news/tradestation-expands-into-europe-unlocking-full-us-trading-experience-for-retail-and-institutional-investors/)

**Schwab**
- Trader API – Individual: aplicación propia para la propia cuenta autogestionada; dar servicio a cuentas de otros requiere aprobación comercial; alta en developer.schwab.com y aprobación (1–3 días hábiles según un blog) — [mylinedchart (secundaria)](https://mylinedchart.com/resources/articles/schwab-trader-api-commercial-approval-what-the-review-evaluates); [jorgai (secundaria)](https://jorgai.com/blog/schwab-trader-api-explained-2026-what-replaced-the-td-ameritrade-and-thinkorswim-apis-what-an-app-can-do-in-your-account-and-the-7-day-rule)
- Límites de peticiones: 120 peticiones/min por endpoint según una fuente; otra dice 120 peticiones no-orden/min por app y a la vez que no hay límite publicado — fuentes contradictorias, todas de terceros — [quantvps (secundaria)](https://www.quantvps.com/blog/schwab-api-thinkorswim-guide); [aifinhub (secundaria)](https://aifinhub.io/articles/schwab-trader-api-status-2026/)
- Un blog menciona una "regla de 7 días" (expiración del refresh token OAuth, que obliga a reautenticar) — [jorgai (secundaria)](https://jorgai.com/blog/schwab-trader-api-explained-2026-what-replaced-the-td-ameritrade-and-thinkorswim-apis-what-an-app-can-do-in-your-account-and-the-7-day-rule)

**tastytrade**
- Sandbox separado en https://api.cert.tastyworks.com; las credenciales OAuth del sandbox no sirven en producción; órdenes del sandbox no llegan al mercado; una app personal sólo accede a la cuenta de su dueño; apps para terceros requieren verificación — [tastytrade Developer Docs](https://developer.tastytrade.com/docs/); [Accounts & Customers](https://developer.tastytrade.com/docs/concepts/accounts-and-customers/)
- Según un resumen de terceros, el sandbox no tiene datos de mercado y se reinicia cada 24 h — [vorplabs (secundaria)](https://vorplabs.com/agent-tools/tastytrade-mcp)
- tastytrade publica un servidor MCP oficial con flujo de órdenes condicionado a "dry-run" — [GitHub tastytrade/tastytrade-mcp](https://github.com/tastytrade/tastytrade-mcp/)
- El acceso a la API está sujeto a "elegibilidad de cuenta y API" (sin detalle por país) — [tastytrade Developer llms.txt](https://developer.tastytrade.com/llms.txt)

**Webull**
- SDK oficial `webull-openapi-python-sdk` (nueva versión) aplicable a clientes de Webull HK, US, JP, SG, TH, AU, MY, UK, BR, MX, ZA y **EU**, con documentación separada para Webull EU — [GitHub webull-inc/webull-openapi-python-sdk](https://github.com/webull-inc/webull-openapi-python-sdk/)

**eToro**
- API pública lanzada (oct. 2025, Investor Summit / 15.º aniversario) inicialmente para usuarios seleccionados; cubre datos de mercado, cartera, trading (órdenes, cancelación, SL/TP) y funciones sociales; requiere cuenta verificada — [eToro press release](https://www.etoro.com/news-and-analysis/press-releases/etoro-marks-15-years-of-social-investing-with-launch-of-public-apis-and-expansion-of-copytradertm-to-the-us/); [Finextra](https://www.finextra.com/pressarticle/107748/etoro-launches-public-apis)
- Claves creadas en Settings → Trading → API Key Management; cada clave vale para un único entorno (Real o Demo); cabeceras `x-api-key` + `x-user-key`, u OAuth (Bearer) para integraciones — [eToro Builders llms-full](https://builders.etoro.com/llms-full.txt); [GitHub pdhimate/etoro-mcp-connector (no oficial)](https://github.com/pdhimate/etoro-mcp-connector)
- Límites: por user key, ventana móvil de 1 min; 60 GET/min; 20/min para escrituras y ejecución (Real y Demo); HTTP 429 con Retry-After y X-RateLimit-* — [eToro API Docs: Rate Limits](https://api-portal.etoro.com/core/getting-started/rate-limits); [eToro Builders: Rate limits](https://builders.etoro.com/learn/rate-limits-and-429-handling)
- Entorno demo con cuentas de papel y endpoints de "Trading – Demo" — [eToro API Docs: Create an order (demo)](https://api-portal.etoro.com/api-reference/trading--demo/create-an-order)
- El changelog indica que las retiradas no están disponibles vía API pública; incluye alertas de precio y API de Copy Trading — [eToro API changelog](https://api-portal.etoro.com/changelog)
- eToro lanzó una "App Store"/portal de builders, calificada como beta en sus términos — [tradeinformer](https://tradeinformer.com/broker-news/etoro-launches-ai-trading-app-store); [builders.etoro.com](https://builders.etoro.com/)

### Inferences
- eToro cumple el requisito de "claves sólo de trading sin retiradas" por diseño (no hay endpoint de retirada). Para Alpaca, Schwab y tastytrade no se verificó si existen ámbitos de clave sin permisos de retirada; en general estas APIs no exponen retiradas a cuentas bancarias externas, pero hay que confirmarlo.
- El modelo de eToro es fuertemente orientado a CFD/producto propio y social; para un sistema de inversión a largo plazo con control de costes, hay que confirmar si las órdenes API sobre acciones se ejecutan como activo real o CFD.

### Gaps
- Alpaca: no se pudieron leer los docs (auth con API key/secret, límites ~200 req/min, paper trading, WebSocket) — conocimiento previo no verificado en esta sesión.
- Tradier y TradeStation: no se obtuvieron detalles de API (auth, límites, sandbox) en esta sesión.
- Schwab: no se confirmó si clientes de Schwab One International pueden obtener Trader API – Individual.
- tastytrade: no hay fuente sobre si clientes internacionales tienen acceso a la API.
- Webull: no se confirmó si el OpenAPI está habilitado para cuentas abiertas en España ni sus límites.

---

## 3. Acceso a productos para un residente español (PRIIPs/KID, UCITS, bolsas europeas/BME, cripto/ETP, fraccionadas)

### Takeaway
Con brókers de EE. UU. el residente español accede a acciones de EE. UU. pero, en general, no a ETFs domiciliados en EE. UU. (bloqueados por PRIIPs/KID) ni a UCITS/bolsas europeas. Alpaca Europe sí ofrece Xetra con ETFs UCITS, pero vía partners. Webull EU ofrece acciones y ETFs de la UE. Ninguna fuente confirma acceso a BME para ninguno de los siete.

### Cited Findings
- Los minoristas europeos no pueden comprar ETFs domiciliados en EE. UU. por PRIIPs (falta de KID); las acciones individuales de EE. UU. no se ven afectadas; la alternativa es el equivalente UCITS — [financialexpertclass (secundaria)](https://financialexpertclass.com/how-to-legally-buy-usa-etfs-from-europe/); [comingtospain (secundaria)](https://www.comingtospain.com/blog/how-to-invest-in-spain)
- **Schwab**: la cuenta internacional muestra un aviso "Not available to EU residents" en SCHD y otros ETFs de EE. UU.; cuenta sólo en USD; sin margen ni cortos para residentes UE (según comparadores); posibles restricciones a reinversión de dividendos en ETFs (foro antiguo, no verificado) — [investingintheweb (secundaria)](https://investingintheweb.com/brokers/charles-schwab-europe/); [Bogleheads (foro, ~2024)](https://www.bogleheads.org/forum/viewtopic.php?t=435341)
- **Alpaca Europe**: la negociación europea empezó en Xetra, con acceso a blue chips y "una amplia gama de ETFs UCITS"; Euronext y LSE presentados como próximos, estado actual no confirmado por las fuentes — [Alpaca blog](https://alpaca.markets/blog/alpaca-expands-into-europe-and-launches-european-equities-trading/); [Crowdfund Insider](https://www.crowdfundinsider.com/2026/04/274858-alpaca-expands-into-european-markets-with-wealthkernel-acquisition-and-equities-trading-launch/); [Alpaca EU Broker](https://alpaca.markets/eu/broker)
- **TradeStation Europe**: ofrece a clientes del EEE acciones, opciones, futuros y opciones sobre futuros de EE. UU. (no se mencionan productos europeos) — [Finextra](https://www.finextra.com/pressarticle/110093/tradestation-expands-into-europe); [Traders Magazine](https://www.tradersmagazine.com/xtra/tradestation-expands-into-europe/)
- **Webull EU**: comisión de acciones y ETFs de la UE (0,055 %, mín. 2 €) y de acciones de EE. UU. (1 USD por operación), lo que implica acceso a ambos; ninguna fuente confirma explícitamente ETFs UCITS — [investingintheweb: Webull fees (secundaria)](https://investingintheweb.com/brokers/webull-fees/)
- **eToro**: CASP MiCA para criptoactivos (cripto directa) vía pasaporte CySEC; el registro no implica que todo lo que aparece en la app esté regulado por MiCA — [finantrescriptomonedas (secundaria)](https://finantrescriptomonedas.com/mercado-cripto/etoro-registro-mica-cnmv-significado/)
- SIPC no cubre criptoactivos que no sean valores registrados — [SIPC: What SIPC protects](https://sipc.org/for-investors/what-sipc-protects)

### Inferences
- Los ETFs de bitcoin/ether al contado de EE. UU. son ETFs domiciliados en EE. UU.: con brókers que aplican PRIIPs estarían bloqueados para residentes UE. Los ETP cripto europeos (Xetra) serían accesibles, en teoría, por Alpaca Europe o Webull EU si los listan — no verificado.
- Para el diseño del proyecto (España como mercado principal, 25–40 %), **ninguno de estos siete brókers cubre BME** según lo encontrado: esto los descarta como bróker principal y, como mucho, los deja como complemento para EE. UU.
- Con brókers de EE. UU., la cartera de ETFs del motor de asignación (bonos, oro, etc.) tendría que construirse con acciones individuales o no podría ejecutarse; con UCITS sólo vía entidades UE.

### Gaps
- Alpaca US: no se confirmó si bloquea ETFs de EE. UU. a residentes UE, ni si ofrece cripto a no residentes, ni fraccionadas para internacionales.
- Tradier, tastytrade: no hay datos sobre restricción PRIIPs para residentes UE.
- eToro: no se confirmó en esta sesión la oferta de ETFs UCITS, acciones de BME ni si la API opera activos reales o CFD.
- Fraccionadas: sin datos verificados para ningún bróker en esta sesión.
- BME: ninguna fuente encontrada menciona acceso a BME en ninguno de los siete.

---

## 4. Comisiones relevantes para un inversor en EUR (comisiones, cambio de divisa, custodia, inactividad, datos)

### Takeaway
Los brókers de EE. UU. son baratos en comisión pero caros en fricción para un inversor en EUR: cuentas en USD, transferencias internacionales con coste y comisiones de inactividad para internacionales (Tradier 20 USD/mes). Las entidades UE (Webull EU) son más claras: 0,055 % (mín. 2 €) en UE, 1 USD en EE. UU., 0,25 % de cambio.

### Cited Findings
- **Alpaca**: sin comisión en acciones de EE. UU. para cuentas individuales de efectivo vía API; tasas regulatorias SEC/FINRA; hay comisiones de transferencias internacionales entrantes/salientes (importe no encontrado); un análisis aconseja presupuestar el coste de conversión de divisa — [Alpaca Learn non-US](https://alpaca.markets/learn/live-trading-account-non-us); [BrokerChooser (secundaria)](https://brokerchooser.com/broker-reviews/alpaca-trading-review)
- **Tradier**: transferencia internacional saliente 75 USD (doméstica 30 USD); 50 USD/año para cuentas < 2.000 USD con < 2 operaciones/año; comisión de inactividad internacional 20 USD/mes si < 2 operaciones ejecutadas al mes; sólo transferencia bancaria para internacionales — [Tradier pricing](https://brokerage.tradier.com/individuals/pricing); [BrokerChooser Tradier (secundaria)](https://brokerchooser.com/broker-reviews/tradier-review)
- **TradeStation**: clientes internacionales suelen pagar 5 USD por operación (según comparador) — [opesadvisors (secundaria)](https://opesadvisors.com/tradestation/); [TradeStation service fees](https://www.tradestation.com/pricing/service-fees/)
- **Schwab**: cuenta internacional en USD (conversión de euros en ambos sentidos); mínimos contradictorios: 25.000 USD (legado) vs. 0 USD — [savvynomad (secundaria)](https://blog.savvynomad.io/charles-schwab-international-account/); [investingintheweb (secundaria)](https://investingintheweb.com/brokers/charles-schwab-europe/)
- **Schwab Trader API – Individual**: sin coste publicado según una fuente; otra dice que no publica precio — [apis.io (secundaria)](https://apis.io/plans/charles-schwab/charles-schwab-plans-pricing/)
- **tastytrade**: cuentas internacionales en USD; dos métodos de financiación para internacionales — [comparebroker (secundaria)](https://comparebroker.io/brokers/tastytrade-review-spain); [tastytrade help: funding methods](https://tastyworks.freshdesk.com/support/solutions/articles/43000475189)
- **Webull EU**: 0,055 % (mín. 2 €) en acciones/ETFs UE; 1 USD por operación en EE. UU.; 0,25 % por cambio EUR→USD; sin custodia ni comisión de cuenta (tarifa de 4-jul-2025); una reseña da 0,10 % (outlier) — [investingintheweb: Webull fees (secundaria)](https://investingintheweb.com/brokers/webull-fees/)

### Inferences
- Para un sistema con rebalanceos periódicos y backtests con costes reales (regla del proyecto), el coste de FX (0,25 % por sentido en Webull; desconocido en el resto) puede superar con creces la comisión nominal y debe modelarse explícitamente.
- La comisión de inactividad de Tradier (20 USD/mes) penaliza una estrategia de baja rotación como la del proyecto.

### Gaps
- No se obtuvieron tarifas de FX de Alpaca, Schwab, tastytrade ni eToro; tampoco tarifas de datos de mercado en tiempo real para no profesionales internacionales.
- Comisiones de TradeStation Europe B.V. específicas para el EEE: no encontradas.
- Comisiones de eToro (spread cripto, retirada, conversión, inactividad): no buscadas con éxito en esta sesión.

---

## 5. Implicaciones fiscales en España (sin retención española, W-8BEN, Modelo 720/721, información)

### Takeaway
Con un bróker de EE. UU. se firma el W-8BEN para reducir la retención en origen de EE. UU. sobre dividendos al 15 % (convenio España–EE. UU.); no hay retención española ni información automática del bróker a Hacienda en el borrador, así que todo se autoliquida en el IRPF. La obligación de Modelo 720/721 no se ha podido verificar con fuentes en esta sesión.

### Cited Findings
- El convenio España–EE. UU. limita el impuesto de EE. UU. sobre dividendos al 15 % del bruto para residentes en España — [AEAT: folleto residentes, Estados Unidos](https://sede.agenciatributaria.gob.es/Sede/eu_es/ayuda/manuales-videos-folletos/folletos/folletos-residentes-rentas-extranjeras/estados-unidos.html)
- Sin W-8BEN en vigor, el bróker aplica la retención general del 30 % — [finantres: Modelo W-8BEN (secundaria)](https://finantres.com/modelo-w8ben/)
- El W-8BEN no elimina las obligaciones con Hacienda: los dividendos se declaran en España y puede aplicarse la deducción por doble imposición internacional — [finantres: IBKR W-8BEN (secundaria)](https://finantres.com/interactive-brokers-w8ben/?hub_page=4)
- Protocolo del convenio España–EE. UU. (en vigor 2019) — [KPMG Tax Alert](https://assets.kpmg.com/content/dam/kpmg/es/pdf/2019/07/Tax-Alert-Protocolo-CDI-ES-USA.pdf)

### Inferences (no verificadas en esta sesión; conocimiento previo)
- Bróker no residente (Alpaca US, Tradier, Schwab, tastytrade, y también entidades UE sin sucursal en España como Webull EU, TradeStation Europe, eToro Europe): no practica retención española ni envía datos al borrador de la renta; el contribuyente declara plusvalías, dividendos e intereses.
- Modelo 720: obligación informativa si el saldo conjunto de valores depositados en el extranjero supera 50.000 € a 31 de diciembre (u otros umbrales del bloque). Modelo 721: criptomonedas custodiadas por entidades en el extranjero > 50.000 €. Aplicable a eToro (cripto) y a cualquiera de los brókers extranjeros. **Verificar en la AEAT.**
- Una cuenta con la entidad española WealthKernel Spain A.V. (vía partner de Alpaca) podría implicar retención española y ausencia de Modelo 720, al ser entidad residente. Inferencia sin confirmar.
- Para fondos/ETFs: los traspasos sin tributación de fondos no aplican a ETFs; las implicaciones de PFIC sólo afectan a contribuyentes estadounidenses.

### Gaps
- No se encontraron fuentes en esta sesión sobre Modelo 720/721 aplicados a estos brókers, ni sobre el intercambio automático CRS/FATCA de cada uno.
- No se verificó si alguno de los brókers emite informe fiscal adaptado a España.

---

## 6. Riesgos: restricciones regulatorias para clientes UE y cambios de API

### Takeaway
Riesgos principales: (a) brókers de EE. UU. sin pasaporte pueden dejar de aceptar o cerrar cuentas de residentes UE (hay informes de cierres en 2026); (b) PRIIPs bloquea ETFs de EE. UU.; (c) las APIs son jóvenes o cambiantes (eToro beta/acceso selectivo; Schwab sustituyó la API de TD Ameritrade; Alpaca Europe orientada a B2B); (d) protección limitada: SIPC no cubre cripto y las entidades UE recién creadas tienen poco historial.

### Cited Findings
- Informes de 2026 sobre custodios de EE. UU. (Fidelity, Schwab, IBKR) cerrando cuentas de no residentes — [Aequify (secundaria)](https://www.aequify.com/blogs/us-custodians-closing-nonresident-accounts)
- Las listas de países de Schwab difieren entre fuentes y la elegibilidad puede cambiar; no hay lista fija publicada — [eupersonalfinance (secundaria)](https://www.eupersonalfinance.eu/articles/charles-schwab-europe)
- La lista de países de tastytrade "se actualiza a menudo" — [tastytrade international account](https://tastytrade.com/learn/accounts/account-types/international-account/)
- La Trader API de Schwab reemplazó las APIs de TD Ameritrade/thinkorswim — [jorgai (secundaria)](https://jorgai.com/blog/schwab-trader-api-explained-2026-what-replaced-the-td-ameritrade-and-thinkorswim-apis-what-an-app-can-do-in-your-account-and-the-7-day-rule)
- eToro lanzó su API "para usuarios seleccionados"; el ecosistema de builders se califica de beta — [Finextra](https://www.finextra.com/pressarticle/107748/etoro-launches-public-apis); [tradeinformer](https://tradeinformer.com/broker-news/etoro-launches-ai-trading-app-store)
- TradeStation Europe B.V. (jun. 2026) y la presencia de Webull en España (2026) son muy recientes — [TradeStation press](https://www.tradestation.com/press-and-news/tradestation-expands-into-europe-unlocking-full-us-trading-experience-for-retail-and-institutional-investors/); [Webull EU FAQ](https://www.webull.eu/help/faq/1087)
- Fin del régimen transitorio MiCA en España (1-jul-2026): los proveedores cripto sin autorización MiCA deben cesar — [ahorrainversion (secundaria)](https://www.ahorrainversion.com/blog/exchange-cripto-pierde-licencia-mica-espana)

### Inferences
- Para un sistema que debe operar años con paper trading hasta la Fase 5, depender de un bróker de EE. UU. sin pasaporte UE añade riesgo de cierre forzoso de cuenta y de liquidación en momentos inoportunos (hecho imponible no deseado).
- Resumen por bróker (inferencia sobre los hallazgos):
  - **Alpaca**: mejor API y paper trading; cuenta US para no residentes con sólo acciones de EE. UU.; Alpaca Europe (CNMV) prometedora para UCITS/Xetra pero sólo vía partner.
  - **Tradier**: acepta España; caro para cuentas pequeñas e inactivas (20 USD/mes).
  - **TradeStation**: entidad UE (AFM) nueva, sólo productos de EE. UU.; API para EEE sin confirmar.
  - **Schwab**: probablemente acepta España (no confirmado en fuente primaria), ETFs de EE. UU. bloqueados, USD, API con OAuth y reautenticación frecuente; riesgo de cierres.
  - **tastytrade**: orientado a opciones; elegibilidad de España sin confirmar.
  - **Webull EU**: entidad UE (AFM), España admitida, acciones/ETFs UE y EE. UU., SDK Python con soporte EU; la habilitación del OpenAPI para cuentas españolas está sin confirmar.
  - **eToro**: entidad UE (CySEC) con cripto MiCA y API pública con demo y sin retiradas; límites bajos (20 órdenes/min, suficiente para baja rotación); revisar si opera activos reales o CFD.

### Gaps
- No se encontraron anuncios de deprecación o cambios incompatibles recientes en las APIs de Alpaca, Tradier, TradeStation o tastytrade.
- No se verificaron sanciones o advertencias de la CNMV/ESMA sobre ninguno de estos brókers.
