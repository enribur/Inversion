# Interactive Brokers (IBKR) y Lynx como brókers con API para un residente en España (dic. 2026)

> **Aviso de método (leer primero).** Fecha de acceso de todas las fuentes: **2026-12-01**.
> En esta sesión **WebFetch no pudo abrir** `www.interactivebrokers.com` ni `www.interactivebrokers.ie` (el dominio no resuelve desde la red de la sesión). Por eso, **ninguna página oficial de IBKR se leyó completa**. Los datos atribuidos a URLs de IBKR vienen de **fragmentos y resúmenes del buscador** sobre esas URLs, no de una lectura directa. Hay que contrastarlos antes de tomar decisiones de dinero o de diseño. Lo que viene de blogs y comparadores se marca como fuente secundaria. Lo que sale de mi conocimiento previo y no pude verificar va en "Gaps" o se marca **[NO VERIFICADO]**.

## 1. API: interfaces oficiales, librerías Python, autenticación, límites, macOS, permisos y paper trading

### Takeaway
IBKR ofrece TWS API (por socket, vía TWS o IB Gateway), Web API (REST, que para cuentas individuales se autentica con el Client Portal Gateway) y FIX. Ninguna permite a un particular operar sin intervención humana de forma totalmente limpia: TWS/Gateway exigen un reinicio diario y un login con 2FA más o menos semanal, y la Web API para individuos se apoya en una sesión de navegador con 2FA y caducidad corta. Con un rebalanceo mensual esto es manejable, pero habría que diseñar el sistema contando con que **una persona confirma el 2FA en cada ejecución**.

### Cited Findings
**APIs oficiales**
- La TWS API permite desarrollar en C++, C#, Java, Python, ActiveX, RTD o DDE. Antes hay que habilitar la conexión en TWS en Configure → API o en Global Configuration — [IBKR ES, Soluciones API](https://www.interactivebrokers.com/es/trading/ib-api.php) (vía buscador); [IBKR TWS API docs, configuración](https://www.interactivebrokers.com/docs/tws-api/doc/tws-settings/tws-configuration-for-api-use/introduction)
- Web API, individuos: OAuth 2.0 "no está disponible para estructuras de cuenta Individual" y está pensado para instituciones con licencia. A los clientes retail les toca el **Client Portal Gateway**, "un pequeño programa Java" que enruta peticiones web locales con autenticación. Se entra con usuario y contraseña de IBKR y **2FA obligatorio** — [IBKR Web API, OAuth 2.0](https://www.interactivebrokers.com/docs/web-api/authentication/oauth-2/introduction); [IBKR Web API, Authentication](https://www.interactivebrokers.com/docs/web-api/authentication/introduction.md) (vía buscador)
- OAuth 1.0a, según la documentación oficial, es para asesores financieros con licencia, organizaciones, IBrokers y terceros. **Contradicción:** la wiki de la librería no oficial `ibind` sostiene que "parece posible usar OAuth 1.0a en cuentas individuales" a pesar de lo que dicen la web y algunos agentes de soporte — [IBKR OAuth 1.0a](https://www.interactivebrokers.com/docs/web-api/authentication/oauth-1a/introduction); [ibind wiki](https://github.com/Voyz/ibind/wiki/OAuth-1.0a)
- La sesión de la Web API caduca si no recibe peticiones en 5 minutos, así que hacen falta keepalives (`/tickle`). El endpoint de "re-authenticate" figura como **Deprecated** y en su lugar se usa la inicialización de sesión. El changelog del 29-oct-2026 dice que se actualizó la documentación para recalcar que hay que inicializar la sesión, y que el Gateway "bloquea correctamente" las cuentas LITE y las órdenes fraccionarias desde el 30-oct-2026 — [IBKR Web API Auth FAQ](https://www.interactivebrokers.com/docs/web-api/web-api-v-1-0-documentation/authentication/authentication-frequently-asked-questions); [Changelog 2026-10-29](https://www.interactivebrokers.com/docs/web-api/changelog/2026/10/29.md) (vía buscador, no leído entero)
- Un mismo usuario solo puede tener **una sesión de brokerage activa a la vez** en todas las plataformas IB. Si el script entra, echa a la app móvil o a TWS, y al revés — [IBKR Web API Trading](https://www.interactivebrokers.com/campus/ibkr-api-page/web-api-trading/) (vía buscador)
- FIX/CTCI solo sirve para enviar órdenes, no da datos de mercado (según la documentación API de Lynx, que es la misma infraestructura) — [LYNX API Documentation](https://api.lynx.academy/UsingThirdPartyPrograms?id=how-do-i-report-a-problem-to-the-api-support-team)

**Librerías Python**
- `ib_insync` ya no se actualiza. La propia documentación de la TWS API de IBKR remite a `ib_async`, la continuación mantenida por la comunidad (proyecto *ib-api-reloaded*), y aclara que IBKR no da soporte de código para ninguna de las dos — resumen del buscador sobre docs de IBKR; [fintegrationfs, ib_insync→ib_async](https://www.fintegrationfs.com/post/ib-insync-to-ib-async-python-3-14) (secundaria)
- Un blog de proveedor afirma que el script clásico con `ib_insync` falla en Python 3.14. **No verificado**. El proyecto usa Python 3.12, así que no le afecta directamente — [fintegrationfs](https://www.fintegrationfs.com/post/ib-insync-to-ib-async-python-3-14)
- La librería oficial `ibapi` viene con la descarga de la TWS API. No pude leer la página de descarga para confirmar la versión actual — ver Gaps.

**Funcionamiento desatendido**
- TWS e IB Gateway necesitan un **reinicio diario**. Con auto-restart, el Gateway vuelve a arrancar y recupera la sesión sin pedir login, pero el cliente API pierde la conexión y tiene que reconectarse solo. Además hace falta un **login semanal con 2FA** — [newyorkcityservers](https://newyorkcityservers.com/blog/interactive-brokers-vps-tws-ib-gateway); [fintegrationfs, headless Gateway](https://www.fintegrationfs.com/post/headless-ib-gateway-docker) (secundarias)
- IBC (la herramienta de la comunidad para automatizar el login) tiene `ReloginAfterSecondFactorAuthenticationTimeout=yes`, que reintenta el login si se pasa la ventana del 2FA. La documentación de ib_insync sobre IBC tiene unos 5 años — [ib_insync ibcontroller](https://ib-insync.readthedocs.io/_modules/ib_insync/ibcontroller.html)
- La documentación API de Lynx dice que "por motivos de seguridad no se admite el arranque automático de TWS o LYNX Gateway" — [LYNX API Documentation](https://api.lynx.academy/UsingThirdPartyPrograms?id=how-do-i-report-a-problem-to-the-api-support-team) (resumen del buscador)

**Límites de ritmo (pacing)**
- TWS API: las peticiones por segundo no pueden superar las líneas de datos de mercado / 2. Con las 100 líneas por defecto salen **50 peticiones/s**. Tres infracciones cortan la sesión API, y TWS avisa con el error 100 — [IBKR TWS API, Pacing](https://www.interactivebrokers.com/docs/tws-api/doc/pacing-limitations) (vía buscador)
- Datos históricos: es infracción repetir una petición idéntica en menos de 15 s, lanzar 6 o más peticiones del mismo contrato/exchange/tick en 2 s, o superar 60 peticiones en 10 min. Las de BID_ASK cuentan doble. Para barras de 1 min o más, los límites "se han levantado", aunque IBKR pide prudencia — [IBKR historical limitations](https://interactivebrokers.github.io/tws-api/historical_limitations.html); [docs TWS](https://www.interactivebrokers.com/docs/tws-api/doc/market-data-historical/historical-data-limitations/introduction)
- Web API: límite global de **10 peticiones/s**. Si se supera, devuelve HTTP 429 — [IBKR Web API pacing](https://www.interactivebrokers.com/docs/web-api/trading/usage-and-availability/pacing-limitations.md) (vía buscador)

**macOS / Apple Silicon**
- Hay proyectos no oficiales que manejan IB Gateway en macOS. Uno lista IB Gateway 10.44 como versión probada, con puertos 4001 (real) y 4002 (paper) en Gateway y 7496/7497 en TWS — [ibkr-gateway-rs (GitHub)](https://github.com/ArtixZ/ibkr-gateway-rs)
- No encontré ninguna fuente oficial de IBKR que confirme el soporte nativo para Apple Silicon. TWS y Gateway son aplicaciones Java con instalador para macOS. Esto viene de conocimiento general **[NO VERIFICADO para dic. 2026]**.

**Permisos restringidos y usuario secundario**
- Una guía de terceros recomienda crear un usuario aparte para la API en Settings → Users & Access Rights → Add User, con permisos de **trading y lectura de cuenta, y sin funding ni banca**. Otra guía habla de un "secondary user", hasta dos por persona, para separar las credenciales de la API del login principal — [fintrens, guía API IBKR](https://fintrens.com/api-guide/interactive-brokers/) (secundaria). **No encontré confirmación oficial** de que ese usuario pueda limitarse exactamente a "trading sin retiradas".
- En Gateway/TWS se puede activar "Read-Only API" (Configuration → Settings → API → Settings). Para enviar órdenes hay que desmarcarlo — resumen del buscador (fuentes de terceros).

**Paper trading**
- Todas las cuentas IBKR tienen una cuenta paper asociada, que replica los permisos de trading, los datos de mercado y la divisa base de la cuenta real. Tiene su propio usuario, así que se puede usar para la API sin chocar con la sesión real — [IBKR Campus, Requesting a Paper Trading Account](https://www.interactivebrokers.com/campus/trading-lessons/request-paper-trading-account/) (vía buscador)

### Inferences
- Para un rebalanceo **mensual**, la vía más sólida parece ser la **TWS API con IB Gateway más `ib_async`**, con un humano confirmando el 2FA en el móvil el día de la ejecución, y no intentar un funcionamiento 24/7 desatendido. Esto encaja con la regla del proyecto de no usar dinero real hasta la Fase 5 y con tener a una persona en el bucle.
- La Web API para individuos depende del Client Portal Gateway, con caducidad de 5 min y 2FA. No ofrece ninguna ventaja clara de automatización frente a TWS API, y la ruta OAuth "limpia" está reservada a instituciones (salvo lo que dice la wiki no oficial).
- La regla de una sesión por usuario obliga a tener un usuario API aparte si se quiere seguir usando la app móvil.
- Los límites de pacing no condicionan una estrategia mensual. Sí condicionan descargar históricos amplios de IBKR, y eso es un argumento para no usar IBKR como fuente principal de datos históricos point-in-time.

### Gaps
- Versión actual de `ibapi` y de IB Gateway (stable/latest) en dic. 2026: no pude abrir interactivebrokers.github.io ni la página de descargas.
- Frecuencia oficial del 2FA obligatorio en Gateway (semanal o diaria) según IBKR: solo hay fuentes secundarias.
- Lista oficial de permisos configurables de un usuario secundario (trading sí, retiradas no): sin fuente oficial.
- Soporte oficial de Apple Silicon: sin fuente oficial.
- Historial de incidencias o caídas de la API: no encontré fuentes fiables en esta búsqueda.

## 2. Lynx: entidad, acceso API para clientes españoles y comisiones frente a IBKR

### Takeaway
Lynx B.V. (Países Bajos, AFM) es un *introducing broker* que pasa las órdenes a Interactive Brokers Ireland, que ejecuta y custodia. Ofrece la TWS API y el Gateway (documentación propia en api.lynx.academy), pero cobra comisiones claramente más altas que IBKR y puede cobrar inactividad. Para un sistema propio con API no aporta ventajas técnicas: es el mismo motor, más caro.

### Cited Findings
- Lynx actúa como intermediario que transmite órdenes a Interactive Brokers Ireland, que las ejecuta y custodia. Lynx B.V. está autorizada por la AFM neerlandesa y figura en el registro de la CNMV en régimen de libre prestación de servicios — resumen del buscador sobre [Rankia, LYNX](https://www.rankia.com/brokers/lynx) y [Finantres, Lynx opiniones](https://finantres.com/lynx-opiniones/) (secundarias; registro CNMV no consultado directamente)
- Un PDF de precios de Lynx (versión irlandesa/"IE", 2025-08-01) da como dirección de LYNX B.V. Za Hanspaulkou 879/8, Praga, lo que indica oficinas en varios países — [Lynx List of Prices and Services (PDF)](https://lynx-car-compliance-documents-production.s3.amazonaws.com/IE/archive/PL_List_of_Prices_and_Services___2025-08-01T13_25_21_158Z.pdf) (no abierto, solo visto en el buscador)
- **API:** Lynx ofrece la TWS API conectada a TWS o a LYNX Gateway (aplicaciones Java con login seguro y 2FA opcional) y tiene ejemplos en GitHub (`lynxbroker/API-examples`). No admite el arranque automático de TWS/Gateway — [LYNX API Documentation](https://api.lynx.academy/UsingThirdPartyPrograms?id=how-do-i-report-a-problem-to-the-api-support-team); [lynxbroker/API-examples](https://github.com/lynxbroker/API-examples/blob/master/Java/request_market_data/src/TWSConnection.java); [Lynx TWS](https://www.lynxbroker.com/service/software/trader-workstation/)
- **Comisiones Xetra (Lynx):** 0,14 %, mínimo 5,80 € y máximo 99 € — [Finantres](https://finantres.com/lynx-opiniones/) (secundaria, 2026)
- **Comisiones BME (Lynx):** 0,09 %, mínimo 6 € y máximo 45 €, según una guía **antigua** de Rankia que puede estar desfasada — [Rankia, LYNX](https://www.rankia.com/brokers/lynx)
- **Inactividad (Lynx):** las fuentes no coinciden. Rankia (página de hace unos 1.600 días) da 5 $/mes. BrokerChooser habla de un máximo de 5 €/mes calculado como 5 € menos las comisiones del mes, con exención para carteras de más de 100.000 € — [Rankia](https://www.rankia.com/brokers/lynx); [BrokerChooser, Lynx review](https://brokerchooser.com/broker-reviews/lynx-review)
- Según Finantres, las comisiones de Lynx en acciones y ETF suelen ser más altas que las de MEXEM, otro introducing broker de IBKR — [Finantres, LYNX vs MEXEM](https://finantres.com/lynx-vs-mexem/) (secundaria)

### Inferences
- Como la custodia final es de IBKR Ireland, la protección del inversor debería ser en lo sustancial la de IBIE (sección 3). Hay que confirmarlo en el contrato de Lynx.
- Con 10.000 € en Xetra, Lynx costaría unos 14 € frente a unos 5 € en IBKR tiered (sección 5). Para un sistema multiactivo con rebalanceos mensuales, la diferencia se acumula sin aportar ninguna ventaja de API.
- Lynx podría tener sentido solo si se valora el soporte en español o la atención local. Para automatizar, IBKR directo es superior en coste y en documentación.

### Gaps
- No pude acceder a lynxbroker.es ni a su tarifa vigente para España en dic. 2026, así que las cifras de BME y de inactividad pueden estar desfasadas.
- No confirmé si Lynx España cobra los datos de mercado igual que IBKR o con recargo.
- No encontré confirmación de si Lynx permite usuarios secundarios con permisos restringidos ni la Web API (Client Portal), además de la TWS API.

## 3. Entidad, regulación y protección del inversor para residentes en España

### Takeaway
Los clientes del EEE, incluidos los residentes en España, son atendidos por **Interactive Brokers Ireland Limited (IBIE)**, regulada por el Banco Central de Irlanda y adherida al Investor Compensation Scheme irlandés (ICCL): **90 % de la pérdida con un máximo de 20.000 €** por inversor. La protección principal es la segregación de activos. El SIPC estadounidense no debería aplicarse a clientes de IBIE (pendiente de verificar).

### Cited Findings
- IBIE está adherida al Investor Compensation Scheme de The Investor Compensation Company DAC (ICCL), que protege las inversiones cubiertas de los reclamantes elegibles **hasta 20.000 €**. Paga el **90 % de la pérdida** con un tope de 20.000 € por inversor y no cubre a instituciones ni a clientes profesionales — [IBKR FAQ, How is my IBKR Ireland account protected?](https://www.interactivebrokers.com/support/faq/content/126537062); [IBIE Client Protection](https://interactivebrokers.ie/en/general/security-investor-protection.php) (vía buscador)
- La cobertura protege frente a la quiebra de la firma, no frente a pérdidas de valor de mercado — mismas fuentes.
- El dinero de los clientes está segregado en cuentas bancarias o de custodia especiales, designadas en exclusiva para los clientes de IBIE, y se concilia al menos a diario — [IBIE Client Protection](https://www.interactivebrokers.ie/en/index.php?f=56735) (vía buscador)
- Varias fuentes repiten que los clientes del EEE están con Interactive Brokers Ireland Limited, regulada por el Banco Central de Irlanda, pero **ninguna menciona la CNMV ni el pasaporte** — resumen del buscador sobre [redinversora](https://redinversora.com/recursos/brokers/interactive-brokers) y [awaketrader](https://www.awaketrader.com/educacion/ibkr-espana-review) (secundarias)
- Hay páginas de IBKR sobre la migración de cuentas IBLUX (Luxemburgo) a IBIE y sobre el cierre o traspaso de cuentas IBUK, lo que confirma que IBKR ha consolidado entidades europeas en IBIE — [IBKR FAQ, IBUK Account Closure](https://www.interactivebrokers.com/support/faq/content/1136194318); [IBKR KB, IBLUX→IBIE](https://ibkb.interactivebrokers.com/fr/tag/account-structures?page=1)
- CapTrader (otro introducing broker de IBKR) tiene una página sobre el fondo de garantía de depósitos para IBIE — [CapTrader, deposit insurance IBIE](https://www.captrader.com/en/payment-transactions/deposit-insurance/deposit-insurance-eu-ibie/) (no abierta)

### Inferences
- 20.000 € de compensación es poco para una cartera seria. La protección real depende de la segregación y de que los valores estén custodiados a nombre de los clientes. Conviene que el Risk Engine o la documentación del proyecto traten el **riesgo de contraparte del bróker** como un riesgo explícito, por ejemplo con un límite de patrimonio por bróker.
- Los valores comprados por clientes de IBIE suelen custodiarse a través de subcustodios o de la matriz estadounidense (estructura ómnibus). No pude verificarlo para dic. 2026.

### Gaps
- Número de registro y estado en la CNMV (libre prestación o sucursal) de IBIE: no pude consultar cnmv.es.
- Número de registro en el Banco Central de Irlanda: no consultado.
- Si el SIPC (o el seguro "excess SIPC" de Lloyd's) se aplica a los valores de clientes de IBIE custodiados en EE. UU.: sin fuente. Por lo que sé, el SIPC no cubre a clientes de IBIE **[NO VERIFICADO]**.
- En qué tipos de bancos o fondos monetarios se deposita el efectivo de clientes de IBIE: la página oficial no se pudo leer.

## 4. Productos disponibles para un minorista residente en España

### Takeaway
Hay acceso a BME, Xetra, Euronext, LSE, SIX y EE. UU. (acciones). Los **ETF domiciliados en EE. UU. están bloqueados por PRIIPs/KID** para minoristas de la UE, así que la alternativa son los ETF UCITS equivalentes. Desde el 31-mar-2026, IBIE ofrece **cripto al contado bajo MiCA** a clientes individuales del EEE (11 activos, entre ellos BTC y ETH). No encontré fuentes sobre fondos traspasables españoles ni sobre acciones fraccionadas para la UE.

### Cited Findings
- **PRIIPs:** los productos PRIIPs incluyen ETF, opciones, futuros, CFD y estructurados. Los emisores de ETF de EE. UU. normalmente no publican KID, y el bróker tiene que bloquear la operativa en un PRIIP sin KID. IBKR señala que muchos emisores estadounidenses tienen ETF equivalentes emitidos por sus entidades europeas. Las alternativas son el UCITS equivalente, un CFD sobre el ETF (sin propiedad del fondo) o solicitar la condición de cliente profesional. La restricción **sigue vigente en 2026** — [IBKR FAQ, PRIIPs regulation](https://www.interactivebrokers.com/support/faq/content/priips-regulation-1136192471) (vía buscador); [financialexpertclass](https://financialexpertclass.com/how-to-legally-buy-usa-etfs-from-europe/) (secundaria)
- Los ETF de Bitcoin estadounidenses (por ejemplo IBIT) no se pueden comprar desde España por esta misma razón — [satsintel](https://www.satsintel.io/blog/etf-bitcoin-espana-como-invertir-ibit-alternativas) (secundaria; título visto en el buscador)
- **Cripto al contado en el EEE:** IBKR lanzó la negociación de criptoactivos para inversores individuales del EEE el **31-mar-2026** a través de Interactive Brokers Ireland Limited, autorizada bajo MiCA. Activos citados: BTC, ETH, LTC, BCH, LINK, SOL, ADA, XRP, DOGE, AVAX y SUI. Comisiones del 0,12–0,18 %, sin cargos de custodia, operativa 24/7 y ejecución y custodia con Zero Hash (posiblemente "zerohash europe") — [news.bitcoin.com](https://news.bitcoin.com/interactive-brokers-launches-crypto-trading-for-individual-investors-in-europe/); [CoinCentral](https://coincentral.com/interactive-brokers-launches-crypto-trading-for-retail-investors-in-europe/); [cryptomist](https://www.cryptomist.io/articles/interactive-brokers-adds-bitcoin-trading-in-eea) (secundarias). **Contradicción:** una de ellas fecha el lanzamiento en abril de 2026, y una guía de datawallet dice que los clientes de la entidad irlandesa solo tienen ETP/ETN/futuros, cosa que parece desfasada — [datawallet](https://www.datawallet.com/crypto/buy-crypto-interactive-brokers)
- IBIE aparece listada como VASP/proveedor de criptoactivos en un registro de terceros — [thebanks.eu](https://thebanks.eu/vasps/interactive-brokers-ireland-475015) (secundaria)
- **Fondos traspasables españoles y fraccionadas:** no encontré nada en los resultados — ver Gaps. El changelog de la Web API (oct-2026) indica que el Gateway "bloquea correctamente" las **órdenes fraccionarias** enviadas por la API. Eso sugiere que las fraccionadas no se pueden enviar por la Web API — [Changelog 2026-10-29](https://www.interactivebrokers.com/docs/web-api/changelog/2026/10/29.md) (vía buscador)

### Inferences
- El universo de ETF del proyecto tiene que construirse **solo con UCITS** (Xetra, Euronext, LSE, SIX) para bonos, oro (ETC) y renta variable. Encaja con la capa multiactivo del diseño.
- El bloque cripto (fase posterior, §17 del diseño) podría ejecutarse en el mismo bróker vía IBIE/MiCA, pero queda por verificar si la cripto se puede operar **por API** en IBIE y qué comisión exacta aplica.
- Hay que dar por hecho que no habrá **fraccionadas por API**: el rebalanceo debe redondear a acciones enteras y gestionar el error de seguimiento resultante.
- Los fondos traspasables españoles (con diferimiento fiscal) casi con seguridad **no** se pueden traspasar con IBIE, que no es comercializadora española **[NO VERIFICADO]**. Esto tiene consecuencias fiscales en un horizonte de años: los ETF no son traspasables en IRPF.

### Gaps
- Si los fondos de inversión de IBKR (Mutual Fund Marketplace) están disponibles para clientes de IBIE en España y si admiten traspasos con diferimiento fiscal: sin fuente.
- Disponibilidad de ETP de Bitcoin/Ethereum europeos (por ejemplo en Xetra o SIX) para residentes en España en IBKR: sin fuente directa. Por lo que sé, están disponibles porque tienen KID, pero **[NO VERIFICADO]**.
- Si la cripto de IBIE es accesible por la TWS API o la Web API: sin fuente.
- Disponibilidad y condiciones de fraccionadas para clientes de IBIE: sin fuente fiable.

## 5. Comisiones con ejemplos concretos

### Takeaway
Según fuentes secundarias, IBKR **tiered** en Europa cobra **0,05 % (mín. 1,25 €, máx. 29 €)** más las tasas de bolsa y compensación. IBKR **fixed** en BME cobra **0,05 % (mín. 3 €)** con SmartRouting. A eso se suma el **ITF del 0,2 %** en compras de españolas de más de 1.000 M€, que pesa más que la propia comisión. Los datos de mercado no profesionales son baratos para BME (~3,75 €/mes) y más caros para Xetra (~16,25 €/mes). El interés sobre el EUR se paga solo por encima de 10.000 € (~1,9 % en nov-2026).

### Cited Findings
- **IBKR tiered, Europa:** 0,05 % del valor de la operación (mín. 1,25 €; máx. 29 € por orden en las principales bolsas en euros, como Xetra y Euronext), más tasas de bolsa y compensación — [eupersonalfinance, IBKR fees Europe](https://www.eupersonalfinance.eu/articles/interactive-brokers-fees-europe) (secundaria)
- Las tasas de bolsa de Xetra son "unos céntimos por orden" — misma fuente.
- **IBKR fixed, BME:** 0,05 % del importe con SmartRouting, mínimo 3 € por orden. Otra fuente da 0,10 % con mínimo 4 € para enrutamiento directo — resumen del buscador sobre [Finantres, comisiones IBKR](https://finantres.com/comisiones-interactive-brokers/) y [Rankia](https://www.rankia.com/blog/mejores-brokers/4652044-analisis-interactive-brokers-regulacion-mercados-comisiones-mucho-mas) (secundarias). La tabla oficial de IBKR que devolvió el buscador estaba **mal etiquetada** (mezclaba Noruega y España) y no es fiable — [IBKR commissions Europe (co.jp mirror)](https://www.interactivebrokers.co.jp/en/pricing/commissions-stocks-europe.php?re=europe)
- **Datos de mercado (no profesional):** BME (MEFF) N1 a 3,75 €/mes y Xetra N1 a 16,25 €/mes. Las cuentas tienen que generar un mínimo de 35 USD/mes en comisiones por usuario suscrito (según el resumen del buscador; condición de exención o requisito por confirmar) — [IBKR ES, Cuotas de datos de mercado](https://www.interactivebrokers.com/es/pricing/market-data-pricing.php) (vía buscador)
- **FX:** según una fuente, la conversión al contado cuesta 0,002 % y la conversión automática añade un 0,03 % al tipo. Otra describe un "0,03 % (2 pb, mín. 2 $)". Las fuentes no coinciden — [quantroutine, funding IBKR from Europe](https://quantroutine.com/brokers/interactive-brokers-currency-conversion-guide/); [quantroutine, IBKR review](https://quantroutine.com/brokers/interactive-brokers/) (secundarias)
- **Custodia:** ninguna — [theboursereport](https://theboursereport.com/interactive-brokers-review-europe/) (secundaria)
- **Inactividad (IBKR):** ninguna fuente confirma explícitamente que no haya comisión para cuentas de la UE en 2026 — ver Gaps.
- **Interés sobre efectivo en EUR:** no se paga por los primeros 10.000 €. El tipo completo exige un NAV ≥ 100.000 USD y las cuentas menores cobran un tipo proporcional. Cifras: 1,887 % (benchmark − 0,5 %, página del 18-nov-2026), 1,99 % (14-nov-2026) y ~1,954 % (17-nov-2026) — [Lynx, IBKR credit rates](https://www.lynxbroker.com/info/ibkr-credit-rates/); [BrokerChooser, EUR cash interest](https://brokerchooser.com/invest-long-term/learn/eur-cash-interest-at-interactive-brokers) (secundarias)
- **Lynx:** Xetra al 0,14 % (mín. 5,80 €, máx. 99 €) y BME al 0,09 % (mín. 6 €, máx. 45 €; dato antiguo) — ver sección 2.

**Ejemplos calculados** (aritmética propia con las tarifas citadas arriba; sin tasas de bolsa ni compensación, que en Xetra son de céntimos; el ITF solo en compras de españolas > 1.000 M€):

| Orden | IBKR tiered (0,05 %, mín 1,25 €) | IBKR fixed (0,05 %, mín 3 €) | Lynx | ITF (0,2 %, solo compras BME > 1.000 M€) |
|---|---|---|---|---|
| 1.000 € Xetra | 1,25 € (+tasas) | 3,00 € **[fixed Xetra NO VERIFICADO; asumo el mismo esquema que BME]** | 5,80 € | n/a |
| 10.000 € Xetra | 5,00 € (+tasas) | 5,00 € **[NO VERIFICADO]** | 14,00 € | n/a |
| 1.000 € BME | 1,25 € (+tasas BME) **[aplicar el tiered a BME no está verificado]** | 3,00 € | 6,00 € (dato antiguo) | 2,00 € |
| 10.000 € BME | 5,00 € (+tasas BME) | 5,00 € | 9,00 € (dato antiguo) | 20,00 € |

### Inferences
- En compras de grandes españolas, el **ITF (0,2 %) es el coste dominante**, cuatro veces la comisión de IBKR. El backtester tiene que modelarlo, como ya exige CLAUDE.md.
- Con un rebalanceo mensual de pocas órdenes, el mínimo de 35 USD/mes ligado a los datos de mercado puede no alcanzarse. Conviene usar datos de un proveedor independiente o datos diferidos, o asumir ese coste mínimo. Hay que verificar si es un requisito o una condición de exención.
- La comisión de 10.000 € es casi la misma en tiered y en fixed. En órdenes pequeñas gana el tiered por su mínimo más bajo.

### Gaps
- La tabla oficial vigente de comisiones de IBKR para BME y Xetra (fixed y tiered, con tasas de bolsa) no se pudo leer: todas las cifras son secundarias.
- Comisión de inactividad de IBKR para IBIE en 2026: sin confirmar (creo que la eliminaron en 2021, **[NO VERIFICADO]**).
- Coste exacto de los datos de mercado de Euronext, LSE y SIX para no profesionales: sin datos.
- Mínimo de la conversión FX (2 USD o no): contradictorio.

## 6. Fiscalidad española

### Takeaway
IBIE **no retiene IRPF ni informa a Hacienda**: todo se declara a mano con el informe anual. Si a 31-dic los saldos en el extranjero superan 50.000 € hay que presentar el **Modelo 720** (y el **721** para la cripto custodiada en el extranjero, a verificar). Con el **W-8BEN**, los dividendos de EE. UU. tributan al 15 % en origen en vez del 30 %.

### Cited Findings
- IBKR no retiene IRPF ni informa a Hacienda. Las plusvalías, dividendos e intereses se declaran manualmente a partir del informe anual — resumen del buscador sobre [redinversora, declarar IBKR](https://redinversora.com/blog/como-declarar-ibkr-hacienda-renta-2025) y [WealthMaia](https://www.wealthmaia.com/es/blog/como-declarar-interactive-brokers-renta) (secundarias)
- Modelo 720: IBKR Ireland cuenta como entidad extranjera. Si los valores y el efectivo superan 50.000 € a 31-dic, se presenta entre el 1-ene y el 31-mar. El bróker no envía datos del 720 a la administración española — [modelo-720.com](https://modelo-720.com/modelo-720/interactive-brokers); [redinversora](https://redinversora.com/recursos/brokers/interactive-brokers) (secundarias)
- W-8BEN: con el formulario, la retención en EE. UU. es del 15 % por el convenio EE. UU.–España; sin él, del 30 %. Se renueva cada 3 años — [WealthMaia](https://www.wealthmaia.com/es/blog/como-declarar-interactive-brokers-renta) (secundaria)
- Aviso de calidad: varias de estas fuentes son blogs comerciales que se contradicen en algunos puntos (una menciona una entidad húngara, otra niega las cuentas multidivisa) — resumen del buscador.

### Inferences
- El sistema debería generar su propio registro fiscal (FIFO por valor, conversión a EUR con el tipo de cada operación, dividendos brutos y retenciones en origen) en lugar de depender solo del informe de IBKR. Así se cumple también la regla de separar hechos de estimaciones.
- Si se usa la cripto de IBIE, probablemente se active el Modelo 721 (cripto en custodia extranjera > 50.000 €). **[NO VERIFICADO]**
- El ITF lo liquida el intermediario en la compra, y el backtester ya lo tiene que incluir.

### Gaps
- Formato y contenido exactos del informe fiscal de IBKR para España (si hay un "informe fiscal español" específico o solo los Activity Statements): sin fuente oficial.
- Si IBIE recauda el ITF español y lo ingresa por cuenta del cliente: sin fuente en esta búsqueda.
- Aplicación del 721 a la cripto de IBIE (custodiada por Zero Hash Europe): sin fuente.

## 7. Riesgos: cambios de API, caídas y restricciones de cuenta

### Takeaway
Los riesgos más documentados son cambios recurrentes en la autenticación de la Web API (endpoint deprecado, bloqueo de fraccionadas en oct-2026), la dependencia de una librería comunitaria (`ib_insync` abandonada en favor de `ib_async`), las restricciones regulatorias de producto (PRIIPs) y la consolidación de entidades (IBUK e IBLUX hacia IBIE). No encontré fuentes fiables sobre caídas concretas.

### Cited Findings
- Re-authenticate de la Web API, deprecado. En oct-2026 cambió el comportamiento del Gateway para cuentas LITE y órdenes fraccionarias — [Changelog 2026-10-29](https://www.interactivebrokers.com/docs/web-api/changelog/2026/10/29.md); [Web API Auth FAQ](https://www.interactivebrokers.com/docs/web-api/web-api-v-1-0-documentation/authentication/authentication-frequently-asked-questions) (vía buscador)
- Hay otro changelog de la Web API en mar-2026 (contenido no leído) — [Changelog 2026-03-12](https://www.interactivebrokers.com/docs/web-api/changelog/2026/3/12)
- `ib_insync` ya no se mantiene y IBKR no da soporte a librerías de terceros — ver sección 1.
- Infringir tres veces los límites de pacing cierra la sesión API — [IBKR Pacing](https://www.interactivebrokers.com/docs/tws-api/doc/pacing-limitations) (vía buscador)
- IBKR ha migrado cuentas IBLUX a IBIE y ha cerrado o traspasado cuentas IBUK — [IBKR FAQ IBUK](https://www.interactivebrokers.com/support/faq/content/1136194318); [IBKR KB IBLUX→IBIE](https://ibkb.interactivebrokers.com/fr/tag/account-structures?page=1)
- Los ETF de EE. UU. están bloqueados para minoristas de la UE desde 2018 y sigue así en 2026 — [Slowinver](https://slowinver.com/cuidado-interactive-brokers-bloquea-los-etfs-a-europa/); [IBKR PRIIPs FAQ](https://www.interactivebrokers.com/support/faq/content/priips-regulation-1136192471)

### Inferences
- Para el proyecto: encapsular la capa de ejecución tras una interfaz propia (un adaptador por bróker), fijar versiones de `ib_async` y de Gateway, y escribir tests de reconexión. Un fallo de la API debe hacer que el sistema **se abstenga** (no operar) en lugar de reintentar a ciegas, en línea con la regla "si faltan datos, el sistema se abstiene".
- La concentración en un solo bróker (IBKR o Lynx, que es el mismo custodio) es un riesgo operativo y de contraparte que conviene documentar.

### Gaps
- No encontré informes fiables de caídas de IBKR en 2025–2026 ni estadísticas de disponibilidad.
- No encontré casos documentados de cuentas de residentes en España restringidas o cerradas por IBIE.
- **Para completar esta ficha hay que permitir en la red de la sesión `www.interactivebrokers.com`, `www.interactivebrokers.ie`, `interactivebrokers.github.io`, `www.lynxbroker.es` y `www.cnmv.es`** y volver a verificar comisiones, el registro CNMV y la protección del inversor con las páginas oficiales.
