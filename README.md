# Vacantes diarias

Busca vacantes de finanzas, contabilidad y presupuesto en México en tres fuentes y guarda las que
están en Ciudad de México, Estado de México, Hidalgo, Tlaxcala, Puebla, son remotas o no dicen dónde:

1. La API [JSearch de OpenWeb Ninja](https://www.openwebninja.com/api/jsearch), que lee Google for Jobs
   (LinkedIn, Indeed, Glassdoor, OCC, Computrabajo, etc.). LinkedIn, OCC, Computrabajo e Indeed
   se guardan siempre con ese nombre en `portal`.
2. SerpApi con `engine=google_jobs`, también de Google for Jobs.
3. El [Portal del Empleo](https://www.empleo.gob.mx) de la STPS (`portal` = «Portal del Empleo»).

## Filtro de ubicación

- No distingue acentos ni mayúsculas y reconoce nombres en español e inglés y abreviaturas
  (CDMX, Mexico City, D.F., Edomex, Méx., State of Mexico, Hgo., Pue., Tlax.) y las principales
  alcaldías y municipios (Texcoco, Ecatepec, Naucalpan, Toluca, Pachuca, Tizayuca, Apan,
  Calpulalpan, Apizaco…).
- Un estado de fuera de la zona descarta aunque la ciudad se llame igual que una de la zona
  («Cuauhtémoc, Chih.», «Hidalgo, N.L.»).
- Las vacantes remotas pasan siempre.
- Si solo dice «México» o no trae ciudad, no se descarta: queda con `ubicacion` y `estado`
  «sin especificar» para decidir a mano.

Corre sola en GitHub Actions de lunes a viernes a las 5:00 a.m. (hora de Ciudad de México, 11:00 UTC),
con un segundo horario de respaldo a las 5:40 a.m. (11:40 UTC), porque GitHub a veces retrasa o se
salta los horarios programados. Si la primera corrida ya salió bien (`ultima_corrida_ok` en `uso.json`
tiene la fecha de hoy), la de respaldo termina sin consultar nada. También se puede ejecutar a mano
desde **Actions › Buscar vacantes › Run workflow**.

## Resultados

- [`resultados/latest.json`](resultados/latest.json): las del último día.
- `resultados/AAAA-MM-DD.json`: el historial por día.

Cada vacante trae: `puesto`, `empresa`, `ubicacion`, `estado`, `modalidad` (remoto / no remoto),
`sueldo` (si viene), `fecha_publicacion`, `portal`, `liga` (para postularse), `tambien_en`
(otros portales donde aparece, sin repetir), `extracto` y las `busquedas` que la encontraron.
Cada vacante conserva sus `fuentes` y cada consulta indica su `fuente`. El resumen y `por_fuente`
muestran las encontradas antes de filtrar (todas las revisadas en el Portal), las aceptadas en
esta corrida antes de deduplicar, el total único del día por fuente y las compartidas por JSearch y SerpApi.
En JSearch y SerpApi se prefiere la liga de LinkedIn, OCC, Computrabajo o Indeed, en ese orden.
Se quitan duplicados por puesto y empresa o por cualquier liga de la vacante, excluyendo portadas.
La consola y el resumen de GitHub comparan el conteo de LinkedIn con y sin las opciones de postulación.

Para revisar el filtro, `descartadas_detalle` trae cada vacante descartada con `puesto`, `empresa`,
`ubicacion` (el texto completo de la API), `ciudad`, `estado`, `pais` y `portal`.

## Búsquedas

Las dos API usan los mismos términos. JSearch hace una consulta por término con `country=mx`, `date_posted=3days` y una sola página:
analista presupuestal · analista financiero jr · auxiliar contable · analista contable jr ·
control presupuestal · profesor finanzas economía · analista de datos financieros ·
docente matemáticas.

SerpApi pide una página de hasta 10 resultados por término con `gl=mx` y `hl=es`.
El filtro local conserva hasta 3 días de antigüedad. Si falta la fecha o no se reconoce
en español o inglés, se conserva la vacante con fecha «sin especificar».

## Portal del Empleo

- El buscador de la portada pide hCaptcha y **no se usa**. Las páginas públicas por estado
  (`/vacantes/hidalgo`, etc.) cargan sus vacantes de un endpoint JSON (`/api/Login/busqueda/empleos`),
  ordenadas de la más nueva a la más vieja. Ese endpoint rechaza a los clientes que no son navegador,
  así que se llama desde Chromium headless (Playwright) con su identidad normal.
- Se piden las 5 entidades por turnos, 50 vacantes por página, hasta llegar a las publicadas hace más
  de 3 días. Máximo **30 peticiones por corrida** (contando la carga de la página) y **2 segundos**
  entre cada una. Nunca se consulta la búsqueda de candidatos.
- Se quedan las que tienen en el título: analista, contable, contabilidad, finanzas, presupuesto o
  auxiliar administrativo. Si una vacante no trae fecha, se guarda con fecha «sin especificar».
- `portal_empleo` registra la dirección y la fecha de consulta (lo piden los términos de uso,
  sección 10), las peticiones hechas y lo revisado por estado.
- Si el portal falla, cambia de formato o Playwright no se instala, el error queda en `errores` y la
  corrida sigue con las dos API.
- Términos de uso: [empleo.gob.mx/politicas](https://www.empleo.gob.mx/politicas) (uso personal y no
  comercial, para buscar empleo). El sitio no tiene `robots.txt`.

## Computrabajo y OCC Mundial: sin búsqueda directa

Se revisaron el 2026-11-19 y no se consultan directamente:

- **Computrabajo** (mx.computrabajo.com) responde 403 a cualquier cliente automatizado, incluido su
  propio `robots.txt`, y su aviso legal (versión de Argentina, misma empresa) prohíbe usar scripts y
  crawlers en el sitio.
- **OCC Mundial** (occ.com.mx) pone el reto anti-bots de Cloudflare a los navegadores automatizados y
  su API (`/rest?server=jobs`, la que su `robots.txt` permite) pide autorización (401).

Saltarse esos bloqueos sería evadir su protección contra bots, así que sus vacantes solo llegan por
JSearch y SerpApi (Google for Jobs).

## Límites

JSearch: máximo **8 consultas por día y 190 por ciclo**. La cuenta está en [`uso.json`](uso.json); cada
consulta se cuenta antes de enviarse y, al llegar al límite, el script ya no llama a la API.
Al correrlo a mano se puede marcar **ignorar_limite_dia** para volver a buscar el mismo día;
el límite del ciclo se respeta siempre. Cada ciclo va del 19 al 18 del mes siguiente,
en horario de la Ciudad de México (`America/Mexico_City`).

Si JSearch avisa que se agotó la cuota, se descuenta la consulta rechazada, se detiene
la búsqueda en JSearch y se registra el aviso en `errores`. El Portal del Empleo sigue corriendo.
Cuando JSearch envía encabezados de cuota, `cuota_api` guarda los últimos recibidos
y la fecha de consulta en `uso.json`. Solo sirven de referencia.

SerpApi permite aquí **10 consultas por corrida y 250 por ciclo**. Antes de buscar se consulta
gratis `account.json`. En `uso.json`, `serpapi` guarda el historial y solo cuatro datos de la cuenta
(`plan_renewal_date`, `total_searches_left`, `this_month_usage` y `searches_per_month`).
Se respeta el saldo y se toma el mayor consumo entre el local y el informado. El ciclo cambia
con la fecha de renovación. Si falta, se usa el mes calendario salvo que haya una renovación futura guardada.
Se cuenta antes de enviar y se revierte ante errores HTTP. Un 429 detiene solo SerpApi.
El respaldo omite SerpApi si `ultima_ok` es de hoy. Si JSearch agotó su cuota y SerpApi
respondió bien, también se marca `ultima_corrida_ok`. El Portal corre aunque fallen ambas API.

## Configuración

Guarda las claves solo en los secretos del repositorio `JSEARCH_API_KEY` y `SERPAPI_KEY`
(Settings › Secrets and variables › Actions). Nunca las pegues en archivos ni en mensajes de diagnóstico.
