# Brókers europeos con API oficial para un minorista residente en España (Saxo, Swissquote, Exante, Freedom24 y otros UE) — situación a diciembre de 2026

> **Nota de método (importante para quien redacte el informe):** fecha de consulta de todas las fuentes: **2026-12-01**. En esta sesión el proxy de red **no permitió abrir** las webs oficiales de los brókers (developer.saxo, developer.saxobank.com, home.saxo, support.exante.eu, freedom24.com, swissquote.com no resolvían). Casi todos los datos vienen por tanto de **resultados del buscador** (fragmentos de páginas oficiales y de terceros), no de una lectura completa de cada página. Cada dato lleva su URL, pero los que proceden sólo de un fragmento deben tratarse como **"pendiente de verificar en la fuente"**. Para cerrar las lagunas hay que permitir esos dominios y volver a consultarlos. Las cifras de comisiones vienen sobre todo de webs de comparación (fuente secundaria) y cambian a menudo.

## 1. Tipo de API, condiciones de acceso para minoristas, SDK, autenticación, límites, demo y credenciales sólo para operar

### Takeaway
Saxo es el único de la lista con una API REST + streaming documentada y en autoservicio para clientes minoristas directos, pero no da refresh tokens a minoristas, lo que obliga a volver a iniciar sesión a mano y complica que el sistema funcione solo. Exante sólo abre la API real (HTTP/FIX) por encima de unos 50.000 €. Para la API de valores de Swissquote no consta acceso para particulares (su FIX con mínimo de 50.000 USD se presenta como de forex/CFD). Freedom24 tiene API Tradernet con claves HMAC, pero la documentación es pobre y los SDK que se encontraron son de terceros o de autoría no confirmada.

### Cited Findings

**Saxo Bank (OpenAPI)**
- Los clientes minoristas directos de Saxo pueden usar la OpenAPI "para uso personal" (p. ej., herramientas propias de análisis de cartera, exportar saldos y posiciones). — [Saxo Support: Can I use OpenAPI for personal use](https://saxobank.zendesk.com/hc/en-us/articles/4416505486481-Can-I-use-OpenAPI-for-personal-use) (fragmento del buscador, 2026-12-01)
- Para tener credenciales de aplicación LIVE hace falta: ser cliente directo minorista o profesional, tener la cuenta real con fondos y haber creado antes al menos una aplicación SIM (simulación) para pruebas. La solicitud se hace en el portal de desarrolladores, da respuesta inmediata pero puede pedir más información o requerir "evaluación y aprobación de Saxo Bank", y exige aceptar unos términos para desarrolladores. — [developer.saxobank.com: direct clients request for OpenAPI credentials (live)](https://developer.saxobank.com/openapi/learn/direct-clients-request-for-openapi-application-credentials-for-the-live-environ); [developer.saxo: writing an OpenAPI application](https://www.developer.saxo/openapi/learn/writing-an-openapi-application) (fragmentos, 2026-12-01)
- **Refresh tokens no disponibles para minoristas:** "we are not able to offer this option to retail clients due to regulatory requirements". — [developer.saxobank.com (misma página que arriba)](https://developer.saxobank.com/openapi/learn/direct-clients-request-for-openapi-application-credentials-for-the-live-environ) (fragmento, 2026-12-01). **Pendiente de verificar en la página completa** cómo encaja esto con la documentación general de OAuth.
- La documentación general de OAuth describe refresh tokens que rotan (cada refresh invalida el anterior). Los ejemplos muestran access token de 1.200 s y refresh token de 2.400–3.600 s (son ejemplos, no política). Existen los flujos Authorization Code (con PKCE) y Certificate Based Authentication (CBA). — [developer.saxo: OAuth Authorization Code Grant PKCE](https://www.developer.saxo/openapi/learn/oauth-authorization-code-grant-pkce); [developer.saxo: certificate based authentication](https://www.developer.saxo/openapi/learn/certificate-based-authentication); [Saxo Support: CBA for my app](https://saxobank.zendesk.com/hc/en-us/articles/4416637197457-Can-Certificate-Based-Authentication-CBA-be-enabled-for-my-app) (fragmentos, 2026-12-01)
- Saxo recomienda autenticar la app "al menos una vez por semana" para que la autorización sea estable. — [Saxo Support: invalidate access/refresh token](https://saxobank.zendesk.com/hc/en-us/articles/4417696479761-How-can-I-invalidate-an-access-refresh-token) (fragmento, 2026-12-01)
- Límites de peticiones: 1 orden por segundo por sesión (una entrada con dos órdenes relacionadas cuenta como una), rechazo de operaciones de orden idénticas en una ventana de 15 s, cabeceras `X-RateLimit-*`, HTTP 429 al exceder el límite, y Akamai puede bloquear IP con mala reputación. — [developer.saxo: rate limiting](https://www.developer.saxo/openapi/learn/rate-limiting) (fragmento, 2026-12-01)
- 120 peticiones/minuto por sesión y grupo de servicio, y 10.000.000/día por aplicación. Esta cifra sale de una página del **entorno de pruebas** de Saxo. — [wlc1-developerportal.tst.saxobank.com: rate limiting](https://wlc1-developerportal.tst.saxobank.com/openapi/learn/rate-limiting) (fragmento, 2026-12-01). Hay que confirmarla en producción.
- En 2025 Saxo informó a los usuarios de OpenAPI de nuevos requisitos de alta en Client Management Service (afecta sobre todo a socios e intermediarios). — [FX News Group](https://fxnewsgroup.com/forex-news/retail-forex/saxo-informs-its-openapi-users-of-new-onboarding-requirements-in-client-management-service/) (sólo el titular, 2026-12-01)
- Hay un entorno SIM con API. Es requisito previo para la app live. — [developer.saxo: writing an OpenAPI application](https://www.developer.saxo/openapi/learn/writing-an-openapi-application) (fragmento, 2026-12-01)

**Exante**
- API: FIX 4.4 (ligeramente adaptado) y HTTP API (REST + streaming HTTP) con cotizaciones en tiempo real e históricas, datos de cuenta, órdenes y operaciones. — [Exante Support: API for automated trading](https://support.exante.eu/en/articles/114036-api-for-automated-trading); [Exante Support: FIX connection](https://support.exante.eu/articles/114039-fix-connection) (fragmentos, 2026-12-01)
- El servicio API real sólo está disponible con un valor de cuenta superior a 50.000 EUR/GBP o equivalente. Las credenciales demo se dan sin ese umbral, una vez aprobada la cuenta. — [Exante Support: API for automated trading](https://support.exante.eu/en/articles/114036-api-for-automated-trading); [Exante Support: HTTP API access and API keys management](https://support.exante.eu/en/articles/234193-http-api-access-and-api-keys-management) (fragmentos, 2026-12-01)
- Los accesos FIX y Web API son gratuitos, pero el precio del FIX live "se discute con el Account Manager". — [Exante Support: API for automated trading](https://support.exante.eu/en/articles/114036-api-for-automated-trading) (fragmento, 2026-12-01). Hay una contradicción interna (¿gratis o negociado?) que conviene aclarar.
- Depósito mínimo de cuenta individual: 10.000 € según reseñas (algunas dicen 10.000 USD). — [TradingBrokers](https://tradingbrokers.com/reviews/exante-review/); [Traders Union](https://tradersunion.com/brokers/fond/view/exante/) (secundarias, 2026-12-01)
- Una página propia de Exante describe a la firma como "not a retail broker". — [exante.eu/agent-spec](https://exante.eu/agent-spec) (fragmento, 2026-12-01)

**Swissquote**
- La API de valores y criptos es REST "sin coste adicional", compatible con OpenWealth, con fraccionadas en una selección de valores. Va dirigida a gestores de activos e instituciones (integración con PMS, reporting de clientes), no a particulares en autoservicio. — [Swissquote: Securities & cryptos via API (institucional)](https://swissquote.com/en/institutional/solutions/technology/apis/securities-cryptos); [Swissquote: APIs](https://www.swissquote.com/en/institutional/solutions/technology/apis) (fragmentos, 2026-12-01)
- FIX API para particulares: "la única condición es un depósito mínimo de 50.000 USD". La página está dentro de *forex-cfds*. — [Swissquote: FIX API (private, forex/CFDs)](https://www.swissquote.com/private/trade/platforms/forex-cfds/fix-api); [en.swissquote.com FIX API](https://en.swissquote.com/forex/platforms/fix-api) (fragmentos, 2026-12-01)
- Un hilo de foro de 2024 (anécdota, puede estar desfasado) dice que el FIX se concede inicialmente sólo a traders profesionales. — referido en el resultado del buscador junto a [forum.portfolio-performance.info](https://forum.portfolio-performance.info/t/swissquote-als-kursquelle/28938) (no verificado, 2026-12-01)

**Freedom24 (Freedom Finance Europe) – Tradernet API**
- La API Tradernet usa peticiones firmadas a `/api/{command}` con un par de claves HMAC-SHA256. Las claves van ligadas al dominio o "cabinet": una clave de tradernet.com no sirve en freedom24.com. El WebSocket se autentica con un SID de sesión (login/contraseña), no con las claves API. Sin SID sólo hay cotizaciones demo. Las sesiones SID duran unas 2 semanas con persistencia local. — README del SDK PHP [packagist tradernet/sdk](https://packagist.org/packages/tradernet/sdk) (fuente de terceros o no confirmada, 2026-12-01)
- SDK Python `tradernet-sdk` en PyPI con interfaz síncrona y asíncrona (websocket) y utilidades de pandas y opciones. Desde la versión 2.0.0 se eliminó la autenticación por contraseña (sólo claves pública y privada). — [PyPI tradernet-sdk](https://pypi.org/project/tradernet-sdk/) (fragmento del buscador, la página no cargó, 2026-12-01). También existe `tradernet-api` (MIT, terceros) con órdenes, stop-loss y take-profit. — [PyPI tradernet-api 1.1.0](https://pypi.org/project/tradernet-api/1.1.0/)
- Hay contradicción: el README PHP dice que el WebSocket requiere SID por login/contraseña, y el de `tradernet-sdk` ≥2.0 dice que la contraseña está desactivada. — mismas fuentes. Pendiente de aclarar en la documentación oficial (tradernet.com/tradernet-api, no accesible).

**Otros (Tiger, moomoo, Capital.com)**
- Tiger Open API admite "todos los tipos de cuenta abiertos en Tiger Brokers", incluidas las de paper trading, sin comisiones adicionales por órdenes vía API. — [Tiger OpenAPI docs: Introduction](https://quant.itigerup.com/openapi/en/cpp/overview/introduction.html) (fragmento, 2026-12-01)
- Las páginas que dicen que "Tiger está disponible para residentes en España" son contenido SEO con plantilla, sin fiabilidad. — p. ej. [spaindigitalbank.com/tiger-brokers](https://www.spaindigitalbank.com/tiger-brokers) (baja calidad)
- moomoo OpenAPI: las noticias de 2026 tratan de Japón (acciones de EE. UU., HK y China A). Fuentes de terceros dicen que moomoo **no está disponible en la UE**. — [hdknr blog 2026-03](https://hdknr.github.io/blogs/posts/2026/03/moomoo-openapi/); [investingintheweb: moomoo countries](https://investingintheweb.com/investment-apps/moomoo-countries/) (secundarias, 2026-12-01)

### Inferences
- **Saxo y el funcionamiento desatendido:** si se confirma que los minoristas no tienen refresh token, el access token caduca (del orden de minutos u horas) y hay que repetir el login interactivo. Para un rebalanceo **mensual** esto puede asumirse como "login manual el día del rebalanceo + ejecución supervisada", y encaja bien con el modo semiautomático y la revisión humana del proyecto. Lo que no permite es un demonio que funcione solo 24/7.
- Con rebalanceo mensual, los límites de Saxo (1 orden/s, 120 peticiones/min) no restringen nada.
- Exante sólo es viable por encima de unos 50.000 €. Swissquote, en la práctica, no ofrece API de acciones para particulares UE.
- Freedom24: la API existe, pero el SDK oficial, el entorno demo y los permisos sólo de operar no están documentados con fuentes fiables. Riesgo operativo alto para un sistema automatizado.
- **Credenciales sólo para operar, sin retirada:** en ninguna fuente aparece un permiso explícito "trade-only". En Saxo la OpenAPI no parece exponer retiradas a minoristas, pero no lo he verificado.

### Gaps
- Página completa de Saxo sobre el acceso live para minoristas: duración exacta del token (¿24 h?), si la app live tiene algún coste o saldo mínimo concreto, y si la OpenAPI permite transferencias de efectivo. Los dominios estaban bloqueados.
- SDK oficial de Python de Saxo: no encontré ninguno oficial (hay ejemplos en GitHub de SaxoBank, sin verificar).
- Exante: scopes de las claves (lectura/operativa), duración del JWT, límites de peticiones. No verificado.
- Freedom24: documentación oficial de la API, límites de peticiones, entorno demo con API y si las claves pueden restringirse a sólo operar. No verificado.
- Capital.com: no investigado con fuentes (sin resultados útiles). Por lo que sé, su API es de CFD y queda fuera del alcance. **No verificado.**

## 2. Entidad, regulador, pasaporte CNMV y protección del inversor

### Takeaway
Saxo opera en España desde Dinamarca en libre prestación de servicios (sin sucursal, según el resultado). Freedom24 opera desde Chipre (CySEC CIF 275/15, ICF 20.000 €). Exante opera mediante entidades de CySEC (165/12) y MFSA (IS/52182), con 20.000 € de compensación. Swissquote sirve a la UE desde Swissquote Bank Europe S.A. (Luxemburgo, garantía FGDL). Ninguno de estos datos se pudo contrastar directamente en el registro de la CNMV.

### Cited Findings
- Saxo Bank A/S figura en la CNMV en régimen de libre prestación de servicios, con supervisión principal en Dinamarca. — [Rankia: Saxo Bank opiniones 2026](https://www.rankia.com/blog/mejores-brokers/5371864-analisis-saxo-bank-opiniones-productos-comisiones-mucho-mas); [Traders Union](https://tradersunion.com/brokers/fond/view/saxo_bank/) (secundarias, 2026-12-01)
- Freedom24 = Freedom Finance Europe Ltd, CySEC CIF 275/15. ICF hasta 20.000 €. Una fuente dice que cubre el 90 % de la reclamación hasta ese tope (sin contrastar). — [northern.finance](https://northern.finance/en/review/freedom24/); [financialexpertclass](https://financialexpertclass.com/is-freedom24-safe/) (secundarias, 2026-12-01)
- Exante: marca de XNT Ltd. EXT Ltd (CySEC 165/12, ICF hasta 20.000 €) y XNT Ltd (MFSA IS/52182, ICS hasta 20.000 €). También tiene entidades FCA (Reino Unido) y SFC (Hong Kong). Un agregador dice que los residentes UE suelen darse de alta en la entidad CySEC. — [Exante Support: What is EXANTE](https://support.exante.eu/en/articles/114018-what-is-exante); [FastBull BrokersView](https://www.fastbull.com/id/brokersview/brokers/exante) (2026-12-01)
- Swissquote Bank Europe (Luxemburgo) figura como cubierta por el FGDL. — resultado del buscador citando [fx-brokers.com](https://www.fx-brokers.com/broker-reviews/swissquote-review/) (secundaria, 2026-12-01)

### Inferences
- Para un patrimonio relevante, la protección de 20.000 € (CySEC/MFSA) es baja frente a los 20.000 € del FCI español o a una entidad bancaria. Saxo es un banco danés (garantía de depósitos danesa para el efectivo, por lo que sé hasta 100.000 €, **no verificado aquí**). Los valores deberían estar segregados, pero no lo he verificado.

### Gaps
- Consulta directa en el registro de la CNMV de cada entidad (dominio no consultado o no accesible).
- Importes y alcance de la garantía de depósitos danesa y de la FGDL. Custodia y subcustodios.

## 3. Productos para un minorista español

### Takeaway
No pude verificar con fuentes primarias la cobertura de productos (BME, ETF UCITS en Xetra/LSE/SIX, ETP de BTC/ETH, fondos traspasables, fraccionadas) de ningún bróker. Sólo consta que Saxo cotiza BME y Xetra (por las tarifas) y que Swissquote ofrece fraccionadas vía API institucional.

### Cited Findings
- Saxo publica tarifas para BME y Xetra, así que ofrece ambos mercados. — [BrokerChooser: Saxo fees 2026](https://brokerchooser.com/broker-reviews/saxo-bank-review/saxo-bank-fees); [Rankia](https://www.rankia.com/blog/mejores-brokers/5371864-analisis-saxo-bank-opiniones-productos-comisiones-mucho-mas) (secundarias, 2026-12-01)
- La API de Swissquote cubre acciones, ETF, opciones, futuros, estructurados, fondos y criptos, con fraccionadas en una selección. — [Swissquote APIs](https://www.swissquote.com/en/institutional/solutions/technology/apis) (fragmento, 2026-12-01)
- Hay un análisis en español de los ETF disponibles en Saxo. — [finantres: ETF Saxo Bank](https://finantres.com/etf-saxo-bank/) (no leído en detalle)

### Inferences
- Los brókers extranjeros sin presencia como comercializador en España normalmente **no permiten traspasos de fondos con diferimiento fiscal**. Es una inferencia y no está verificada para ninguno.

### Gaps
- Disponibilidad de ETP cripto, fondos traspasables, fraccionadas y acciones de EE. UU. por bróker. Sin fuentes primarias accesibles.

## 4. Comisiones con ejemplos (1.000 € y 10.000 € en Xetra y BME, FX, custodia, inactividad, datos)

### Takeaway
Las únicas tarifas que se pudieron recoger son las de Saxo (secundarias): Xetra 0,08 % con mínimo de 3 € y BME 0,12 % con mínimo de 5 € en la cuenta Classic, más una custodia del 0,15 %/año + 25 % de IVA danés para residentes UE. Freedom24 tiene planes con cuota por orden y por acción. No hay datos fiables de Exante ni de Swissquote.

### Cited Findings
- Saxo Classic: Xetra 0,08 % (mín. 3 €), BME 0,12 % (mín. 5 €). VIP en Xetra: 0,03 % (mín. 3 €). Otras webs dan cifras distintas. — [BrokerChooser: Saxo fees 2026](https://brokerchooser.com/broker-reviews/saxo-bank-review/saxo-bank-fees); [Rankia](https://www.rankia.com/blog/mejores-brokers/5371864-analisis-saxo-bank-opiniones-productos-comisiones-mucho-mas) (secundarias, 2026-12-01)
- Custodia de Saxo en acciones y ETF: 0,15 % (Classic), 0,12 % (Platinum), 0,09 % (VIP) anual, más el 25 % de IVA danés para residentes UE. Una fuente dice que no se cobra si se activa el préstamo de valores. — [BrokerChooser: Saxo fees 2026](https://brokerchooser.com/broker-reviews/saxo-bank-review/saxo-bank-fees) (secundaria, 2026-12-01)
- Freedom24: un plan del 0,5 % + cargos por acción y por orden. Otro, "Smart EUR", desde 2 € por orden + 0,02 € por acción. Retirada por transferencia: 7 €. Varias reseñas dicen que no hay comisión de custodia ni de inactividad. — [investingintheweb](https://investingintheweb.com/reviews/freedom24-review/); [p2p-game](https://p2p-game.com/en/freedom24-review/) (secundarias con afiliación, 2026-12-01)

### Inferences (cálculos propios con las tarifas anteriores, sin verificar)
- Saxo Classic Xetra: 1.000 € → máx(0,8 €; 3 €) = **3 €** (0,30 %). 10.000 € → **8 €** (0,08 %).
- Saxo Classic BME: 1.000 € → máx(1,2 €; 5 €) = **5 €** (0,50 %). 10.000 € → **12 €** (0,12 %). A esto se suman los cánones de BME y, en compras de empresas españolas de más de 1.000 M€, el ITF del 0,2 % (2 € / 20 €).
- Custodia de Saxo sobre una cartera de 100.000 €: 0,15 % × 1,25 = **~187,5 €/año** (0,1875 %). Es un coste recurrente importante frente a brókers sin custodia, y debe entrar en el backtest.
- Freedom24 Smart EUR: una compra de 1.000 € de un ETF a 100 € (10 acciones) ≈ 2 € + 0,20 € = **~2,2 €**. No verificado.

### Gaps
- Tarifas oficiales de Exante (comisión por mercado, custodia, cambio de divisa) y de Swissquote Europe.
- Margen de cambio de divisa, datos de mercado en tiempo real vía API (Saxo cobra suscripciones de bolsa, no verificado) e inactividad, para todos.

## 5. Fiscalidad española (retenciones, informe fiscal, Modelo 720/721)

### Takeaway
Saxo aplica retención en origen sobre dividendos según el país del emisor, no la retención española del 19 %, y avisa de que la diferencia se paga a Hacienda. Ninguno de estos brókers actúa como retenedor español. Si los activos en el extranjero superan 50.000 €, aplica el Modelo 720.

### Cited Findings
- Saxo: "como bróker con sede social en Dinamarca, Saxo Bank aplica una retención sobre los dividendos (que puede variar en función del país de origen)". Si el tipo de retención español es mayor, el cliente paga la diferencia. Cada dividendo y su retención aparecen en el extracto "Dividendos por acción". — [ProRealTime/Saxo: tax declaration (ES)](https://www.prorealtime.com/es/saxo/tax-declaration) (fragmento, 2026-12-01)
- Consulta de la DGT sobre una entidad intermediaria que ofrecía cuentas de Saxo a clientes españoles y que podía presentar el 720 de forma potestativa para eximir a los clientes. Es un caso concreto, no una regla general. — [fiscal-impuestos.com: NFC060821](https://www.fiscal-impuestos.com/sites/fiscal-impuestos.com/files/NFC060821.pdf) (2026-12-01)
- Hay una orden ministerial de 2026 (BOE-A-2026-13573, 23-06-2026) entre los resultados. No verifiqué su contenido ni si afecta a los modelos informativos. — [BOE](https://www.boe.es/boe/dias/2026/06/23/pdfs/BOE-A-2026-13573.pdf)

### Inferences
- Con un bróker extranjero, el usuario tiene que declarar él mismo las ganancias y los dividendos (casillas de doble imposición) y presentar el 720 por encima de 50.000 € (y el 721 si tiene cripto directa en custodios extranjeros, no si son ETP). El sistema debería generar su propio informe fiscal con las ventas FIFO.

### Gaps
- Si Saxo, Exante, Freedom24 o Swissquote emiten un informe fiscal adaptado a España. No verificado.
- Contenido de BOE-A-2026-13573.

## 6. Limitaciones y riesgos conocidos de las API

### Takeaway
Los riesgos principales son: en Saxo, que el minorista no tiene refresh token (no hay operación desatendida), los límites de órdenes y el bloqueo de IP por Akamai. En Exante, el umbral de 50.000 € y que no se presenta como bróker minorista. En Swissquote, que no hay API de valores para particulares. En Freedom24, la documentación débil o contradictoria, SDK posiblemente no oficiales y una protección de sólo 20.000 €. moomoo no está en la UE, y la elegibilidad española de Tiger no está confirmada.

### Cited Findings
- Saxo: sin refresh token para minoristas por motivos regulatorios. Akamai puede rechazar IP de mala reputación, y las IP compartidas (VPS o nube) tienen más riesgo. — [developer.saxobank.com](https://developer.saxobank.com/openapi/learn/direct-clients-request-for-openapi-application-credentials-for-the-live-environ); [developer.saxo: rate limiting](https://www.developer.saxo/openapi/learn/rate-limiting) (fragmentos, 2026-12-01)
- Exante: API live sólo por encima de 50.000 €. Se describe como "not a retail broker". — [Exante Support](https://support.exante.eu/en/articles/114036-api-for-automated-trading); [exante.eu/agent-spec](https://exante.eu/agent-spec)
- Swissquote: el FIX con mínimo de 50.000 USD está enmarcado en forex/CFD. Hay un informe anecdótico de que sólo se da a profesionales. — [Swissquote FIX API](https://www.swissquote.com/private/trade/platforms/forex-cfds/fix-api)
- Freedom24 / Tradernet: autenticación contradictoria entre SDK y claves ligadas al dominio. — [packagist tradernet/sdk](https://packagist.org/packages/tradernet/sdk); [PyPI tradernet-sdk](https://pypi.org/project/tradernet-sdk/)

### Inferences
- Para este proyecto (Python, rebalanceo mensual, paper trading hasta la Fase 5), **Saxo** parece la alternativa a IBKR más documentada: tiene SIM con API y la operativa mensual supervisada encaja con la falta de refresh token. A cambio, la custodia (0,15 % + IVA) es cara. Exante sólo tiene sentido con más de 50.000 € y, aun así, la protección es de 20.000 €. Las demás opciones no parecen aptas o no están verificadas.

### Gaps
- Historial de caídas e incidencias y avisos de deprecación de cada API. No se encontraron fuentes.
- Para cerrar el informe hay que permitir en la red los dominios developer.saxo, developer.saxobank.com, home.saxo, support.exante.eu, exante.eu, swissquote.com, freedom24.com, tradernet.com y cnmv.es, y volver a consultarlos.
