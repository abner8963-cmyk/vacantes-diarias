#!/usr/bin/env python3
"""Busca vacantes en JSearch (OpenWeb Ninja), SerpApi y en el Portal del Empleo (STPS) y guarda las de la zona centro o remotas.

Documentación de la API: https://www.openwebninja.com/api/jsearch
Especificación usada:   https://openwebninja.s3.us-east-1.amazonaws.com/portal/openapi/jsearch.yaml
  GET https://api.openwebninja.com/jsearch/search-v2, encabezado x-api-key.
  Cada página (hasta 10 vacantes) consume un crédito, por eso num_pages = 1.

JSearch y SerpApi leen JSEARCH_API_KEY y SERPAPI_KEY del entorno y usan la biblioteca
estándar; el Portal del Empleo necesita Playwright (si falta, se registra en «errores» y se sigue).
SerpApi permite hasta 10 búsquedas por corrida y 250 por ciclo. El límite diario de 10
se puede omitir en una corrida manual.
"""
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

API_URL = "https://api.openwebninja.com/jsearch/search-v2"
CONSULTAS = [
    "analista presupuestal",
    "analista financiero jr",
    "auxiliar contable",
    "analista contable jr",
    "control presupuestal",
    "profesor finanzas economía",
    "analista de datos financieros",
    "docente matemáticas",
]
PAIS = "mx"
PUBLICADAS = "3days"
LIMITE_DIA = 8
LIMITE_CICLO = 190
TZ = ZoneInfo("America/Mexico_City")
RAIZ = Path(__file__).resolve().parent
ARCHIVO_USO = RAIZ / "uso.json"
CARPETA = RAIZ / "resultados"
LARGO_EXTRACTO = 280
PREFERIDOS = ("LinkedIn", "OCC", "Computrabajo", "Indeed")
DOMINIOS_PORTALES = {"linkedin.com": "LinkedIn", "occ.com.mx": "OCC",
                    "computrabajo.com": "Computrabajo", "indeed.com": "Indeed"}


def norm(texto):
    """Minúsculas, sin acentos ni signos: 'Méx.' -> 'mex', 'Ciudad de México' -> 'ciudad de mexico'."""
    if not texto:
        return ""
    t = unicodedata.normalize("NFKD", str(texto))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return " ".join(t.split())


SIN_ESPECIFICAR = "sin especificar"
# Nombres y abreviaturas de cada estado de la zona, ya normalizados (sin acentos, minúsculas, sin puntos).
ESTADOS = {
    "Ciudad de México": {"ciudad de mexico", "cdmx", "cd mx", "mexico city", "mexico city cdmx", "distrito federal",
                         "df", "d f", "cd de mexico", "cd mexico", "mexico df", "mexico d f", "ciudad de mexico cdmx",
                         "ciudad de mexico df", "ciudad de mexico d f"},
    "Estado de México": {"estado de mexico", "state of mexico", "mexico state", "edo de mexico", "edo mexico",
                         "edo de mex", "edo mex", "edomex", "mex", "estado de mex"},
    "Hidalgo": {"hidalgo", "hgo", "estado de hidalgo"},
    "Tlaxcala": {"tlaxcala", "tlax", "estado de tlaxcala"},
    "Puebla": {"puebla", "pue", "estado de puebla"},
}
# Los demás estados, para descartar con seguridad «Monterrey, N.L.» o «Jalisco».
FUERA = {"aguascalientes", "ags", "baja california", "b c", "bc", "baja california sur", "b c s", "bcs",
         "campeche", "camp", "chiapas", "chis", "chihuahua", "chih", "coahuila", "coahuila de zaragoza", "coah",
         "colima", "col", "durango", "dgo", "guanajuato", "gto", "guerrero", "gro", "jalisco", "jal",
         "michoacan", "michoacan de ocampo", "mich", "morelos", "mor", "nayarit", "nay", "nuevo leon", "n l", "nl",
         "oaxaca", "oax", "queretaro", "queretaro de arteaga", "qro", "quintana roo", "q r", "q roo", "qroo",
         "san luis potosi", "s l p", "slp", "sinaloa", "sin", "sonora", "son", "tabasco", "tab", "tamaulipas",
         "tamps", "tamp", "veracruz", "veracruz de ignacio de la llave", "ver", "yucatan", "yuc", "zacatecas", "zac"}
# Lo que solo dice el país: si no hay nada más, la ubicación queda «sin especificar».
SOLO_PAIS = {"mexico", "mx", "republica mexicana", "toda la republica", "toda la republica mexicana", "todo mexico"}
# Ciudades, alcaldías y municipios; se buscan como palabras completas dentro del texto
# («Toluca de Lerdo» contiene «toluca», «Naucalpan de Juárez» contiene «naucalpan»).
CIUDADES = {
    "Ciudad de México": {"ciudad de mexico", "cdmx", "mexico city", "alvaro obregon", "azcapotzalco",
                         "benito juarez", "coyoacan", "cuajimalpa", "cuauhtemoc", "gustavo a madero", "iztacalco",
                         "iztapalapa", "magdalena contreras", "miguel hidalgo", "milpa alta", "tlahuac", "tlalpan",
                         "venustiano carranza", "xochimilco", "santa fe", "polanco"},
    "Estado de México": {"toluca", "naucalpan", "tlalnepantla", "ecatepec", "texcoco", "nezahualcoyotl", "neza",
                         "atizapan", "cuautitlan", "cuautitlan izcalli", "huixquilucan", "interlomas", "metepec",
                         "tultitlan", "coacalco", "chalco", "ixtapaluca", "nicolas romero", "tecamac", "zumpango",
                         "lerma", "chimalhuacan", "zinacantepec", "tultepec", "huehuetoca", "tepotzotlan",
                         "ocoyoacac", "san mateo atenco", "chicoloapan", "ciudad satelite", "acolman"},
    "Hidalgo": {"pachuca", "mineral de la reforma", "tizayuca", "apan", "tulancingo", "tula de allende",
                "huejutla", "actopan", "ixmiquilpan", "tepeji del rio", "ciudad sahagun", "tepeapulco", "zempoala"},
    "Tlaxcala": {"tlaxcala", "calpulalpan", "apizaco", "huamantla", "chiautempan", "zacatelco", "tlaxco"},
    "Puebla": {"puebla", "cholula", "atlixco", "tehuacan", "san martin texmelucan", "huauchinango", "teziutlan",
               "cuautlancingo", "amozoc"},
}
# De la más larga a la más corta, para que «cuautitlan izcalli» gane a «cuautitlan».
_CIUDADES_ORDEN = sorted(((alias, nombre) for nombre, c in CIUDADES.items() for alias in c), key=lambda x: -len(x[0]))
PALABRAS_REMOTO = ("remoto", "remota", "remote", "home office", "desde casa", "teletrabajo",
                   "anywhere", "cualquier lugar", "trabajo a distancia")
PERIODOS = {"HOUR": "por hora", "DAY": "al día", "WEEK": "a la semana", "MONTH": "al mes", "YEAR": "al año"}


def ahora():
    return datetime.now(TZ)


# ---------- Contador de consultas ----------
def leer_uso(hoy):
    try:
        uso = json.loads(ARCHIVO_USO.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        uso = {}
    dia = hoy.date().isoformat()
    inicio = hoy.date()
    if inicio.day < 19:
        inicio = inicio.replace(day=1) - timedelta(days=1)
    ciclo = inicio.replace(day=19).isoformat()
    historial = uso.setdefault("historial", {})
    if uso.get("ciclo") != ciclo:
        uso["ciclo"] = ciclo
        uso["consultas_ciclo"] = sum(n for fecha, n in historial.items() if ciclo <= fecha <= dia)
    for campo in ("mes", "consultas_mes", "limite_mes"):
        uso.pop(campo, None)
    if uso.get("dia") != dia:
        uso["dia"], uso["consultas_dia"] = dia, 0
    uso["limite_dia"], uso["limite_ciclo"] = LIMITE_DIA, LIMITE_CICLO
    return uso


def guardar_uso(uso):
    ARCHIVO_USO.write_text(json.dumps(uso, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def ignorar_limite_dia():
    """Corrida manual con la casilla «ignorar_limite_dia»: solo se respeta el límite del ciclo."""
    return os.environ.get("IGNORAR_LIMITE_DIA", "").strip().lower() == "true"


def quedan(uso):
    ciclo = LIMITE_CICLO - uso["consultas_ciclo"]
    if ignorar_limite_dia():
        return max(0, min(len(CONSULTAS), ciclo))
    return max(0, min(LIMITE_DIA - uso["consultas_dia"], ciclo))


# ---------- API ----------
class ErrorClave(Exception):
    pass


class ErrorCuota(Exception):
    pass


def cuota_agotada(mensaje):
    texto = norm(mensaje)
    limite = r"(?:ratelimit|limite?|quota|cuota)s?"
    exceso = r"(?:exceed|reach|exhaust|deplet|agot|super|exced|alcanz|rebas)\w*"
    return ("too many requests" in texto or
            (re.search(fr"\b{limite}\b", texto) and re.search(fr"\b{exceso}", texto)))


def buscar(consulta, clave, uso):
    params = {"query": consulta, "country": PAIS, "date_posted": PUBLICADAS, "num_pages": 1}
    req = urllib.request.Request(API_URL + "?" + urllib.parse.urlencode(params),
                                 headers={"x-api-key": clave, "Accept": "application/json",
                                          "User-Agent": "vacantes-diarias/1.0"})
    try:
        respuesta = urllib.request.urlopen(req, timeout=90)
    except urllib.error.HTTPError as e:
        respuesta = e
    with respuesta as r:
        codigo = r.status
        encabezados = {k: v for k, v in (r.headers or {}).items() if re.search("rate-?limit|quota", k, re.I)}
        if encabezados:
            uso["cuota_api"] = {"consultado": ahora().isoformat(timespec="seconds"), "encabezados": encabezados}
        if codigo == 429:
            raise ErrorCuota(codigo)
        cuerpo = r.read().decode("utf-8", "replace")
    try:
        datos = json.loads(cuerpo)
    except json.JSONDecodeError:
        if codigo < 400 and not cuota_agotada(cuerpo):
            raise
        datos = cuerpo
    # Evita confundir el texto de las vacantes con un aviso de cuota.
    mensaje = datos
    if isinstance(datos, dict) and codigo < 400:
        mensaje = {k: v for k, v in datos.items() if k != "data"}
        if isinstance(datos.get("data"), dict):
            mensaje["data"] = {k: v for k, v in datos["data"].items() if k != "jobs"}
    if cuota_agotada(mensaje):
        raise ErrorCuota(codigo)
    if codigo in (401, 403):
        raise ErrorClave(f"HTTP {codigo}: la clave no es válida o no tiene acceso a JSearch. {cuerpo[:300]}")
    if codigo >= 400:
        raise RuntimeError(f"HTTP {codigo}: {cuerpo[:300]}")
    data = datos.get("data") or {}
    trabajos = data.get("jobs") if isinstance(data, dict) else data
    return trabajos or []


# ---------- SerpApi ----------
LIMITE_SERPAPI = 250
LIMITE_DIA_SERPAPI = 10


def pedir_serpapi(ruta, clave, **params):
    # La URL contiene la clave. Nunca propagar la excepción original ni el cuerpo de error.
    params["api_key"] = clave
    try:
        url = f"https://serpapi.com/{ruta}.json?" + urllib.parse.urlencode(params)
        with urllib.request.urlopen(url, timeout=90) as r:
            if r.status >= 400:
                return r.status, {}
            datos = json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, {}
    except Exception:
        return None, {}
    if not isinstance(datos, dict):
        return None, {}
    return 200, datos


def preparar_serpapi(s, clave, dia, errores):
    codigo, cuenta = pedir_serpapi("account", clave)
    if codigo != 200 or cuenta.get("error"):
        msg = f"HTTP {codigo}" if codigo else "respuesta inválida o error de red"
        errores.append({"fuente": "SerpApi", "error": f"No se pudo consultar la cuenta ({msg})."})
        if codigo in (401, 403, 429):
            return 0
        cuenta = {}

    renovacion = cuenta.get("plan_renewal_date")
    try:
        fecha = datetime.fromisoformat(renovacion.removesuffix(" UTC")) if isinstance(renovacion, str) else None
    except (ValueError, TypeError):
        fecha = None
    anterior = s.get("plan_renewal_date")
    if not fecha:
        renovacion = anterior if anterior and anterior[:10] > dia else None
    ciclo = renovacion or dia[:7]
    s.setdefault("historial", {})
    previo = s.get("ciclo") or anterior
    # Al recuperar la cuenta tras un fallo, conservar lo contado en el mes en curso.
    if previo and previo != ciclo and (anterior or previo != dia[:7]):
        s["consultas_ciclo"] = 0
    s.update(ciclo=ciclo, plan_renewal_date=renovacion, limite_ciclo=LIMITE_SERPAPI)
    for campo in ("total_searches_left", "this_month_usage", "searches_per_month"):
        valor = cuenta.get(campo)
        if type(valor) is int and valor >= 0:
            s[campo] = valor
        elif previo != ciclo or cuenta:
            s.pop(campo, None)
    s["consultas_ciclo"] = max(s.get("consultas_ciclo", 0), s.get("this_month_usage", 0))
    saldo = s.get("total_searches_left", 10)
    if not cuenta and "this_month_usage" in s:
        saldo -= s["consultas_ciclo"] - s["this_month_usage"]
    return max(0, min(10, LIMITE_SERPAPI - s["consultas_ciclo"], saldo))


def fecha_serpapi(texto, hoy):
    if not texto:
        return SIN_ESPECIFICAR
    m = re.fullmatch(r"(?:hace )?(\d+|un|una|a|an) (segundos?|seconds?|minutos?|minutes?|horas?|hours?|"
                     r"dias?|days?|semanas?|weeks?|mes(?:es)?|months?|anos?|years?)(?: ago)?", norm(texto))
    if not m:
        print(f"[SerpApi] Fecha sin reconocer: {texto}")
        return SIN_ESPECIFICAR
    cantidad, unidad = m.groups()
    n = int(cantidad) if cantidad.isdigit() else 1
    if unidad.startswith(("dia", "day")):
        dias = n
    elif unidad.startswith(("seg", "sec")):
        dias = n // 86400
    elif unidad.startswith("min"):
        dias = n // 1440
    elif unidad.startswith(("hor", "hour")):
        dias = n // 24
    else:
        return None
    if dias <= 3:
        return (hoy.date() - timedelta(days=dias)).isoformat()


def trabajo_serpapi(item, hoy):
    ext = item.get("detected_extensions") or {}
    fecha = fecha_serpapi(ext.get("posted_at"), hoy)
    if not fecha:
        return None
    opciones = [{"publisher": o.get("title"), "apply_link": o.get("link")}
                for o in item.get("apply_options") or [] if o.get("link")]
    return {
        "job_title": item.get("title"), "employer_name": item.get("company_name"),
        "job_location": item.get("location"),
        "job_publisher": re.sub(r"^a trav[ée]s de\s+", "", item.get("via") or "", flags=re.I),
        "job_apply_link": opciones[0]["apply_link"] if opciones else item.get("share_link"),
        "apply_options": opciones, "job_description": item.get("description"),
        "job_salary_string": ext.get("salary"), "job_is_remote": ext.get("work_from_home"),
        "job_posted_at": fecha,
    }


# ---------- Filtros y formato ----------
def lugar_completo(job):
    """Ubicación tal como la escribe la API, sin el portal: 'México (y 1 ubicación más) • a través de X' -> 'México (y 1 ubicación más)'."""
    t = str(job.get("job_location") or "").split("•")[0]
    return " ".join(t.split()).strip(" ,")


def lugar(job):
    """Ubicación para filtrar, sin '(y N ubicaciones más)': 'Pachuca de Soto, Hgo.' ."""
    t = re.sub(r"\(y \d+ ubicaci[oó]n(es)? m[aá]s\)", "", lugar_completo(job))
    return " ".join(t.split()).strip(" ,")


def es_remoto(job):
    if job.get("job_is_remote"):
        return True
    texto = norm(" ".join([str(job.get("job_title") or ""), lugar(job), str(job.get("job_city") or "")]))
    return any(norm(p) in texto for p in PALABRAS_REMOTO)


def _contiene(texto, alias):
    return f" {alias} " in f" {texto} "


def zona(job):
    """Devuelve el estado de la zona, SIN_ESPECIFICAR (solo dice «México» o no trae ciudad) o None (fuera de la zona).

    1. Estados: el campo job_state y cada parte de la ubicación, de la última a la primera
       («Toluca de Lerdo, Méx.» -> «mex»). Un estado de fuera descarta aunque la ciudad se llame igual
       que una de la zona («Cuauhtémoc, Chih.», «Benito Juárez, Q.R.»).
    2. Ciudades: el campo job_city y cada parte de la ubicación, buscando la ciudad como palabras completas.
    3. Si no queda nada más que el país, la ubicación está sin especificar; si trae otra ciudad, está fuera.
    """
    estado, ciudad = norm(job.get("job_state")), norm(job.get("job_city"))
    partes = [norm(p) for p in lugar(job).split(",")]
    partes = [p for p in partes if p and p not in SOLO_PAIS]
    for texto in [estado] + partes[::-1]:
        if not texto or texto in SOLO_PAIS:
            continue
        for nombre, alias in ESTADOS.items():
            if texto in alias:
                return nombre
        if texto in FUERA:
            return None
    for texto in [ciudad] + partes:
        if not texto or texto in SOLO_PAIS:
            continue
        for alias, nombre in _CIUDADES_ORDEN:
            if _contiene(texto, alias):
                return nombre
    if partes or (ciudad and ciudad not in SOLO_PAIS):
        return None
    return SIN_ESPECIFICAR


def sueldo(job):
    for k in ("job_salary_string", "job_salary"):
        if job.get(k):
            return str(job[k]).strip()
    mn, mx = job.get("job_min_salary"), job.get("job_max_salary")
    if not mn and not mx:
        return None
    f = lambda v: f"${v:,.0f}"
    rango = f"{f(mn)} – {f(mx)}" if mn and mx and mn != mx else f(mn or mx)
    periodo = PERIODOS.get(str(job.get("job_salary_period") or "").upper(), "")
    return (rango + " " + periodo).strip()


def fecha_publicacion(job):
    iso = job.get("job_posted_at_datetime_utc")
    ts = job.get("job_posted_at_timestamp")
    try:
        if iso:
            d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        elif ts:
            d = datetime.fromtimestamp(int(ts), tz=timezone.utc)
        else:
            return job.get("job_posted_at")
        return d.astimezone(TZ).strftime("%Y-%m-%d")
    except (ValueError, TypeError, OverflowError):
        return job.get("job_posted_at")


def extracto(texto):
    t = " ".join(str(texto or "").split())
    if len(t) <= LARGO_EXTRACTO:
        return t
    return t[:LARGO_EXTRACTO].rsplit(" ", 1)[0] + "…"


def liga_limpia(url):
    if not isinstance(url, str) or not url.strip():
        return ""
    try:
        p = urllib.parse.urlsplit(url)
    except ValueError:
        return ""
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if not k.lower().startswith("utm_")]
    return urllib.parse.urlunsplit((p.scheme, p.netloc.lower(), p.path.rstrip("/"), urllib.parse.urlencode(q), ""))


def nombre_portal(publisher):
    """JSearch (Google for Jobs) escribe los portales de varias formas; a los preferidos se les pone un nombre fijo."""
    n = norm(publisher)
    if "computrabajo" in n:
        return "Computrabajo"
    if re.search(r"\bocc\b|occmundial", n):
        return "OCC"
    if _contiene(n, "linkedin"):
        return "LinkedIn"
    if _contiene(n, "indeed"):
        return "Indeed"
    return publisher


def opciones(job):
    """Portales donde está publicada, como (portal, liga): primero job_publisher y luego apply_options."""
    fuentes = [(job.get("job_publisher"), job.get("job_apply_link"))]
    for opcion in job.get("apply_options") or []:
        if isinstance(opcion, dict):
            fuentes.append((opcion.get("publisher"), opcion.get("apply_link")))
    resultado = []
    for publisher, liga in fuentes:
        portal = nombre_portal(publisher)
        if portal not in PREFERIDOS and isinstance(liga, str):
            try:
                dominio = urllib.parse.urlsplit(liga).hostname or ""
            except ValueError:
                dominio = ""
            portal = next((p for d, p in DOMINIOS_PORTALES.items()
                           if dominio == d or dominio.endswith("." + d)), portal)
        resultado.append((portal, liga))
    return resultado


def prioridad(portal):
    return PREFERIDOS.index(portal) if portal in PREFERIDOS else len(PREFERIDOS)


def otros_portales(principal, portales):
    vistos = {"", norm(principal)}
    otros = []
    for portal in portales:
        clave = norm(portal)
        if clave not in vistos:
            vistos.add(clave)
            otros.append(portal)
    return otros


def convertir(job, consulta, candidatas=None):
    remoto = es_remoto(job)
    estado = zona(job)
    if estado == SIN_ESPECIFICAR:
        ubic = SIN_ESPECIFICAR
    else:
        ubic = lugar(job) or ", ".join(x for x in (job.get("job_city"), job.get("job_state")) if x) or None
    if candidatas is None:
        candidatas = opciones(job)
    portal, liga = min(((p, l) for p, l in candidatas if p in PREFERIDOS and isinstance(l, str) and l.strip()),
                       key=lambda opcion: prioridad(opcion[0]),
                       default=(nombre_portal(job.get("job_publisher")), job.get("job_apply_link")))
    return {
        "puesto": (job.get("job_title") or "").strip(),
        "empresa": (job.get("employer_name") or "").strip(),
        "ubicacion": ubic,
        "estado": estado,
        "modalidad": "remoto" if remoto else "no remoto",
        "sueldo": sueldo(job),
        "fecha_publicacion": fecha_publicacion(job),
        "portal": portal,
        "liga": liga,
        "tambien_en": otros_portales(portal, (p for p, _ in candidatas)),
        "extracto": extracto(job.get("job_description")),
        "busquedas": [consulta],
    }


class Deduplicador:
    """Mismo puesto y empresa, o misma liga = la misma vacante."""

    def __init__(self, anterior=False):
        self.lista, self.por_clave = [], {}
        self.anterior = anterior

    def agregar(self, v, ligas=()):
        v.setdefault("tambien_en", [])
        v.setdefault("fuentes", [PORTAL if v["portal"] == PORTAL else "JSearch"])
        claves = []
        if norm(v["puesto"]) and norm(v["empresa"]) not in ("", "confidencial", "empresa confidencial"):
            claves.append("pe:" + norm(v["puesto"]) + "|" + norm(v["empresa"]))
        for liga in (v["liga"], *ligas):
            limpia = liga_limpia(liga)
            if limpia:
                p = urllib.parse.urlsplit(limpia)
                if self.anterior or p.path or p.query:
                    claves.append("liga:" + limpia)
        previa = next((self.por_clave[k] for k in claves if k in self.por_clave), None)
        if previa is not None:
            for fuente in v["fuentes"]:
                if fuente not in previa["fuentes"]:
                    previa["fuentes"].append(fuente)
            for b in v["busquedas"]:
                if b not in previa["busquedas"]:
                    previa["busquedas"].append(b)
            if not self.anterior:
                for k in claves:
                    self.por_clave.setdefault(k, previa)
                portales = previa["tambien_en"] + [previa["portal"], v["portal"]] + v["tambien_en"]
                if v["liga"] and prioridad(v["portal"]) < prioridad(previa["portal"]):
                    previa["portal"], previa["liga"] = v["portal"], v["liga"]
                previa["tambien_en"] = otros_portales(previa["portal"], portales)
            return False
        for k in claves:
            self.por_clave[k] = v
        self.lista.append(v)
        return True


def contar_linkedin(aceptados):
    anterior, actual = Deduplicador(anterior=True), Deduplicador()
    for job, consulta in aceptados:
        candidatas = opciones(job)
        v = convertir(job, consulta, candidatas)
        anterior.agregar(dict(v, portal=nombre_portal(job.get("job_publisher")),
                              liga=job.get("job_apply_link"), busquedas=[consulta]))
        actual.agregar(v, (liga for _, liga in candidatas))
    return tuple(sum(v["portal"] == "LinkedIn" for v in d.lista) for d in (anterior, actual))


def descartada(job):
    """Lo necesario para revisar por qué se descartó una vacante."""
    return {
        "puesto": (job.get("job_title") or "").strip(),
        "empresa": (job.get("employer_name") or "").strip(),
        "ubicacion": lugar_completo(job) or None,
        "ciudad": job.get("job_city"),
        "estado": job.get("job_state"),
        "pais": job.get("job_country"),
        "portal": job.get("job_publisher"),
    }


def resumen_portales(vacantes):
    conteo = {}
    for v in vacantes:
        conteo[v["portal"] or "desconocido"] = conteo.get(v["portal"] or "desconocido", 0) + 1
    return dict(sorted(conteo.items(), key=lambda x: (-x[1], x[0])))


# ---------- Portal del Empleo (STPS) ----------
# El buscador de la portada pide hCaptcha; no se usa. Las páginas públicas por estado
# (www.empleo.gob.mx/vacantes/hidalgo) cargan sus vacantes de un endpoint JSON, ordenadas de la más
# nueva a la más vieja. Ese endpoint rechaza (403) a los clientes que no son navegador, por eso se llama
# desde Chromium headless (Playwright), sin cambiarle la identidad. Se pide con «que» vacío, igual que
# esas páginas, y los términos se filtran aquí. Nunca se consulta la búsqueda de candidatos.
# Términos de uso (empleo.gob.mx/politicas): uso personal y no comercial; al reproducir hay que citar
# la dirección y la fecha de consulta (sección 10), por eso se guardan en «portal_empleo».
PORTAL = "Portal del Empleo"
PORTAL_URL = "https://www.empleo.gob.mx"
PORTAL_API = "/api/Login/busqueda/empleos"
PORTAL_ENTIDADES = [("9", "Ciudad de México"), ("15", "Estado de México"), ("13", "Hidalgo"),
                    ("29", "Tlaxcala"), ("21", "Puebla")]
PORTAL_TERMINOS = {  # término -> expresión sobre el título normalizado
    "analista": r"\banalist",
    "contable": r"\bcontables?\b",
    "contabilidad": r"\bcontabilidad\b",
    "finanzas": r"\bfinanzas\b",
    "presupuesto": r"\bpresupuest",
    "auxiliar administrativo": r"\baux(iliar|ilar)?( de)? administra(tiv|cion)",
}
PORTAL_MAX_PETICIONES = 30   # contando la carga de la página
PORTAL_PAUSA = 2             # segundos entre peticiones
PORTAL_POR_PAGINA = 50       # lo mismo que piden las páginas del portal
PORTAL_DIAS = 3
_PORTAL_FETCH = """async (cuerpo) => {
  const r = await fetch('%s', {method: 'POST', body: JSON.stringify(cuerpo),
    headers: {'Content-Type': 'application/json', 'Accept': 'application/json, text/plain, */*'}});
  return {status: r.status, texto: await r.text()};
}""" % PORTAL_API


def portal_terminos(titulo):
    t = norm(titulo)
    return [termino for termino, patron in PORTAL_TERMINOS.items() if re.search(patron, t)]


def portal_fecha(item):
    f = str(item.get("fechaPublicacion") or "")[:10]  # «2026-11-18T00:00:00.000+00:00»: es la fecha, no la hora
    return f if re.fullmatch(r"\d{4}-\d{2}-\d{2}", f) else SIN_ESPECIFICAR


def portal_sueldo(item):
    mn, mx = item.get("salarioOfrecido") or 0, item.get("salarioOfrecidoMaximo") or 0
    if not mn and not mx:
        return None
    rango = f"${mn:,.0f} – ${mx:,.0f}" if mn and mx and mx > mn else f"${(mn or mx):,.0f}"
    return rango + " al mes"


def portal_liga(item):
    titulo = urllib.parse.quote(str(item.get("tituloOferta") or "").strip().upper().replace(" ", "-"), safe="-()")
    return f"{PORTAL_URL}/puesto-de-trabajo/vacante/{item['id']}-{titulo}"


def portal_convertir(item, estado, terminos):
    titulo = " ".join(str(item.get("tituloOferta") or "").split())
    descripcion = str(item.get("descripcion") or "")
    remoto = any(norm(p) in norm(titulo + " " + descripcion) for p in PALABRAS_REMOTO)
    empresa = (item.get("nombreEmpresa") or "").strip() or ("Confidencial" if item.get("confidencial") else "")
    municipio = (item.get("municipio") or item.get("ciudad") or "").strip()
    return {
        "puesto": titulo,
        "empresa": empresa,
        "ubicacion": ", ".join(x for x in (municipio, estado) if x),
        "estado": estado,
        "modalidad": "remoto" if remoto else "no remoto",
        "sueldo": portal_sueldo(item),
        "fecha_publicacion": portal_fecha(item),
        "portal": PORTAL,
        "fuentes": [PORTAL],
        "liga": portal_liga(item),
        "tambien_en": [],
        "extracto": extracto(descripcion),
        "busquedas": terminos,
    }


def buscar_portal_empleo(hoy, errores):
    """Devuelve (vacantes, resumen). Nunca lanza excepciones: los problemas van a «errores»."""
    corte = (hoy - timedelta(days=PORTAL_DIAS)).strftime("%Y-%m-%d")
    resumen = {"url": PORTAL_URL, "consultado": hoy.isoformat(timespec="seconds"), "publicadas_desde": corte,
               "terminos": list(PORTAL_TERMINOS), "peticiones": 0, "por_estado": []}
    vacantes = []

    def error(texto):
        print(f"[{PORTAL}] {texto}")
        errores.append({"fuente": PORTAL, "error": texto[:300]})

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        error("Playwright no está instalado; se omite el Portal del Empleo.")
        return vacantes, resumen
    estados = [{"entidad": e, "estado": n, "pagina": 0, "terminado": False,
                "paginas": 0, "revisadas": 0, "recientes": 0, "coinciden": 0} for e, n in PORTAL_ENTIDADES]
    try:
        with sync_playwright() as pw:
            navegador = pw.chromium.launch()
            try:
                pagina = navegador.new_page()
                resumen["peticiones"] += 1
                pagina.goto(PORTAL_URL + "/api/version", timeout=60000)  # página mínima del mismo sitio
                bloqueado = False
                while not bloqueado and resumen["peticiones"] < PORTAL_MAX_PETICIONES:
                    pendientes = [e for e in estados if not e["terminado"]]
                    if not pendientes:
                        break
                    for e in pendientes:  # por turnos, para que ningún estado se lleve todas las peticiones
                        if resumen["peticiones"] >= PORTAL_MAX_PETICIONES:
                            break
                        time.sleep(PORTAL_PAUSA)
                        resumen["peticiones"] += 1
                        cuerpo = {"que": None, "donde": {"entidad": e["entidad"]}, "items": PORTAL_POR_PAGINA,
                                  "page": e["pagina"], "orden": "fecha_publicacion desc", "filter": {}}
                        try:
                            r = pagina.evaluate(_PORTAL_FETCH, cuerpo)
                        except Exception as ex:
                            error(f"{e['estado']}, página {e['pagina'] + 1}: {ex}")
                            e["terminado"] = True
                            continue
                        if r["status"] in (401, 403, 429):
                            error(f"El portal rechazó la consulta (HTTP {r['status']}): {r['texto'][:120]}")
                            bloqueado = True
                            break
                        try:
                            datos = json.loads(r["texto"]) if r["status"] == 200 else None
                            items = datos["content"]
                            assert isinstance(items, list) and all("id" in i and "tituloOferta" in i for i in items)
                        except Exception:
                            error(f"{e['estado']}: respuesta inesperada (HTTP {r['status']}); el portal pudo cambiar. "
                                  f"{str(r.get('texto'))[:120]}")
                            e["terminado"] = True
                            continue
                        e["paginas"] += 1
                        e["revisadas"] += len(items)
                        fechas = []
                        for item in items:
                            fecha = portal_fecha(item)
                            if fecha != SIN_ESPECIFICAR:
                                fechas.append(fecha)
                                if fecha < corte:
                                    continue
                            e["recientes"] += 1
                            terminos = portal_terminos(item.get("tituloOferta"))
                            if terminos:
                                e["coinciden"] += 1
                                vacantes.append(portal_convertir(item, e["estado"], terminos))
                        e["pagina"] += 1
                        if not items or datos.get("last", True) or (fechas and min(fechas) < corte):
                            e["terminado"] = True
            finally:
                navegador.close()
    except Exception as ex:  # el navegador no arrancó, la página no cargó, etc.
        error(f"{type(ex).__name__}: {ex}")
    for e in estados:
        incompleto = not e["terminado"]
        resumen["por_estado"].append({"estado": e["estado"], "paginas": e["paginas"], "revisadas": e["revisadas"],
                                      "recientes": e["recientes"], "coinciden": e["coinciden"],
                                      **({"incompleto": True} if incompleto and e["paginas"] else {})})
    print(f"[{PORTAL}] {resumen['peticiones']} peticiones, {len(vacantes)} vacantes con los términos")
    return vacantes, resumen


def main():
    hoy = ahora()
    dia = hoy.strftime("%Y-%m-%d")
    codigo, errores, detalle = 0, [], []

    dedup = Deduplicador()
    archivo_dia = CARPETA / f"{dia}.json"
    previo = {}
    descartadas, vistas = [], set()

    def descartar(d):
        clave = norm(d["puesto"]) + "|" + norm(d["empresa"]) + "|" + norm(d["ubicacion"])
        if clave not in vistas:
            vistas.add(clave)
            descartadas.append(d)

    if archivo_dia.exists():  # segunda ejecución del mismo día: se combinan los resultados
        previo = json.loads(archivo_dia.read_text(encoding="utf-8"))
        for v in previo.get("vacantes", []):
            dedup.agregar(v)
        for d in previo.get("descartadas_detalle", []):
            descartar(d)

    aceptados = []

    def agregar_trabajos(fuente, consulta, trabajos):
        en_zona = nuevas = 0
        for job in trabajos:
            if job is None:  # fuera del plazo de SerpApi
                continue
            pais = (job.get("job_country") or "").upper()
            if not es_remoto(job) and (pais not in ("", "MX") or zona(job) is None):  # las remotas pasan siempre
                descartar(descartada(job))
                continue
            en_zona += 1
            if fuente == "JSearch":
                aceptados.append((job, consulta))
            candidatas = opciones(job)
            v = convertir(job, consulta, candidatas)
            v["fuentes"] = [fuente]
            nuevas += dedup.agregar(v, (liga for _, liga in candidatas))
        detalle.append({"fuente": fuente, "consulta": consulta, "encontradas": len(trabajos),
                        "en_zona_o_remotas": en_zona, "nuevas": nuevas})
        print(f"[{fuente} · {consulta}] {len(trabajos)} encontradas, "
              f"{en_zona} en la zona, remotas o sin especificar, {nuevas} nuevas")

    # ---- JSearch ----
    sin_cuota = False
    clave = os.environ.get("JSEARCH_API_KEY", "").strip()
    uso = leer_uso(hoy)
    disponibles = quedan(uso) if clave else 0
    if not clave:
        msg = "Falta el secreto JSEARCH_API_KEY. Agrégalo en Settings > Secrets and variables > Actions."
        print(msg)
        errores.append({"fuente": "JSearch", "error": msg})
        codigo = 1
    elif disponibles == 0:
        print(f"JSearch: límite alcanzado ({uso['consultas_dia']}/{LIMITE_DIA} hoy, "
              f"{uso['consultas_ciclo']}/{LIMITE_CICLO} este ciclo). No se consulta la API.")
    for consulta in CONSULTAS[:disponibles]:
        uso["consultas_dia"] += 1
        uso["consultas_ciclo"] += 1
        uso["historial"][dia] = uso["historial"].get(dia, 0) + 1
        guardar_uso(uso)  # se cuenta antes de enviar: el límite del ciclo nunca se rebasa
        try:
            trabajos = buscar(consulta, clave, uso)
            agregar_trabajos("JSearch", consulta, trabajos)
        except ErrorCuota as e:
            sin_cuota = True
            uso["consultas_dia"] -= 1
            uso["consultas_ciclo"] -= 1
            uso["historial"][dia] -= 1
            if not uso["historial"][dia]:
                del uso["historial"][dia]
            guardar_uso(uso)
            pendientes = disponibles - len(detalle)
            msg = f"Se agotó la cuota de JSearch (HTTP {e}). Consultas sin hacer: {pendientes} (incluida la rechazada)."
            print(f"[{consulta}] {msg}")
            detalle.append({"fuente": "JSearch", "consulta": consulta, "error": msg})
            errores.append({"fuente": "JSearch", "error": msg})
            break
        except ErrorClave as e:
            print(f"[{consulta}] {e}")
            detalle.append({"fuente": "JSearch", "consulta": consulta, "error": str(e)[:200]})
            errores.append({"fuente": "JSearch", "error": str(e)[:300]})
            break
        except Exception as e:  # red, tiempo de espera, JSON inválido
            msg = str(e)[:200]
            print(f"[{consulta}] {msg}")
            detalle.append({"fuente": "JSearch", "consulta": consulta, "error": msg})
            errores.append({"fuente": "JSearch", "error": f"{consulta}: {msg}"})
            continue
        time.sleep(1)
    jsearch_ok = any(d["fuente"] == "JSearch" and "error" not in d for d in detalle)
    guardar_uso(uso)

    # ---- SerpApi ----
    s = uso.setdefault("serpapi", {})
    s["limite_dia"] = LIMITE_DIA_SERPAPI
    historial = s.setdefault("historial", {})
    hoy_serpapi = historial.get(dia, 0)
    ignorar_dia = ignorar_limite_dia()
    llave = os.environ.get("SERPAPI_KEY", "").strip()
    respaldo = os.environ.get("GITHUB_EVENT_NAME") == "schedule" and s.get("ultima_ok") == dia
    limite = 0
    if not llave:
        codigo = 1
        errores.append({"fuente": "SerpApi", "error": "Falta el secreto SERPAPI_KEY."})
    elif not ignorar_dia and hoy_serpapi >= LIMITE_DIA_SERPAPI:
        print(f"SerpApi: límite diario alcanzado ({hoy_serpapi}/{LIMITE_DIA_SERPAPI} hoy, "
              f"{s.get('consultas_ciclo', 0)}/{LIMITE_SERPAPI} este ciclo). No se consulta la API.")
    elif not respaldo:
        limite = preparar_serpapi(s, llave, dia, errores)
        if not ignorar_dia:
            limite = min(limite, LIMITE_DIA_SERPAPI - hoy_serpapi)
    serpapi_ok = False
    for consulta in CONSULTAS[:limite]:
        historial[dia] = historial.get(dia, 0) + 1
        s["consultas_ciclo"] += 1
        guardar_uso(uso)
        estado, datos = pedir_serpapi("search", llave, engine="google_jobs", q=consulta, gl=PAIS, hl="es")
        if estado and estado >= 400:
            s["consultas_ciclo"] -= 1
            historial[dia] -= 1
            if not historial[dia]:
                del historial[dia]
            guardar_uso(uso)
        try:
            if estado != 200:
                raise ValueError
            if datos.get("error") == "Google hasn't returned any results for this query.":
                items = []
            elif datos.get("error"):
                raise ValueError
            else:
                items = datos["jobs_results"]
            # También descartar resultados que reflejen la clave en una liga o en el texto.
            contenido = json.dumps(items, ensure_ascii=False)
            if (not isinstance(items, list) or llave in contenido or
                    json.dumps(llave, ensure_ascii=False)[1:-1] in contenido or
                    urllib.parse.quote_plus(llave) in contenido):
                raise ValueError
            trabajos = [trabajo_serpapi(item, hoy) for item in items]
            agregar_trabajos("SerpApi", consulta, trabajos)
        except Exception:
            msg = {429: "Cuota agotada (HTTP 429).", 401: "Clave inválida (HTTP 401)."}.get(
                estado, f"HTTP {estado}" if estado and estado >= 400 else "Error de red o respuesta inválida.")
            detalle.append({"fuente": "SerpApi", "consulta": consulta, "error": msg})
            errores.append({"fuente": "SerpApi", "error": f"{consulta}: {msg}"})
            if estado in (401, 403, 429):
                break
            continue
        serpapi_ok = True
        s["ultima_ok"] = dia
        guardar_uso(uso)
        time.sleep(1)
    if (clave and (jsearch_ok or disponibles == 0)) or (sin_cuota and s.get("ultima_ok") == dia):
        uso["ultima_corrida_ok"] = dia
    guardar_uso(uso)

    # ---- Portal del Empleo: si falla, queda en «errores» y el resto sigue ----
    try:
        del_portal, resumen_portal = buscar_portal_empleo(hoy, errores)
    except Exception as e:  # por si acaso; buscar_portal_empleo ya atrapa sus errores
        errores.append({"fuente": PORTAL, "error": f"{type(e).__name__}: {str(e)[:250]}"})
        del_portal, resumen_portal = [], {}
    nuevas_portal = sum(dedup.agregar(v) for v in del_portal)
    if resumen_portal:
        resumen_portal["nuevas"] = nuevas_portal

    portal_ok = any(e.get("paginas") for e in resumen_portal.get("por_estado", []))
    vacantes = dedup.lista
    por_ubicacion = {}
    for d in descartadas:
        donde = d["ubicacion"] or "sin ubicación"
        por_ubicacion[donde] = por_ubicacion.get(donde, 0) + 1
    sin_especificar = sum(v["estado"] == SIN_ESPECIFICAR for v in vacantes)
    por_fuente = {}
    for fuente in ("JSearch", "SerpApi"):
        consultas = [d for d in detalle if d["fuente"] == fuente]
        por_fuente[fuente] = {
            "encontradas": sum(d.get("encontradas", 0) for d in consultas),
            "aceptadas": sum(d.get("en_zona_o_remotas", 0) for d in consultas),
            "total_dia": sum(fuente in v["fuentes"] for v in vacantes),
        }
    por_fuente[PORTAL] = {
        "encontradas": sum(e.get("revisadas", 0) for e in resumen_portal.get("por_estado", [])),
        "aceptadas": len(del_portal),
        "total_dia": sum(PORTAL in v["fuentes"] for v in vacantes),
    }
    compartidas = sum("JSearch" in v["fuentes"] and "SerpApi" in v["fuentes"] for v in vacantes)
    lineas = "".join(f"- {f}: {c['encontradas']} encontradas, {c['aceptadas']} aceptadas, "
                     f"{c['total_dia']} en el día\n" for f, c in por_fuente.items())
    por_fuente["compartidas_jsearch_serpapi"] = compartidas
    for d in previo.get("consultas", []):
        d.setdefault("fuente", "JSearch")
    salida = {
        "fecha": dia,
        "generado": hoy.isoformat(timespec="seconds"),
        "pais": PAIS,
        "publicadas": PUBLICADAS,
        "consultas": previo.get("consultas", []) + detalle,
        "portal_empleo": resumen_portal or previo.get("portal_empleo"),
        "errores": errores,
        "total": len(vacantes),
        "sin_especificar": sin_especificar,
        "por_portal": resumen_portales(vacantes),
        "por_fuente": por_fuente,
        "descartadas": len(descartadas),
        "descartadas_por_ubicacion": dict(sorted(por_ubicacion.items(), key=lambda x: (-x[1], x[0]))),
        "descartadas_detalle": descartadas,
        "vacantes": vacantes,
    }
    if jsearch_ok or serpapi_ok or portal_ok:  # si todo falló, no se tocan los resultados anteriores
        CARPETA.mkdir(exist_ok=True)
        texto = json.dumps(salida, ensure_ascii=False, indent=2) + "\n"
        archivo_dia.write_text(texto, encoding="utf-8")
        (CARPETA / "latest.json").write_text(texto, encoding="utf-8")
    else:
        codigo = 1
        print("Ninguna fuente respondió; no se modifican los resultados.")

    linkedin_anterior, linkedin_actual = contar_linkedin(aceptados)
    resumen = (f"## Vacantes del {dia}\n\n**{len(vacantes)}** vacantes en la zona, remotas o sin especificar "
               f"({sin_especificar} sin especificar) · {len(descartadas)} descartadas por ubicación · "
               f"consultas JSearch: {uso['consultas_dia']}/{LIMITE_DIA} hoy, {uso['consultas_ciclo']}/{LIMITE_CICLO} este ciclo · "
               f"consultas SerpApi: {historial.get(dia, 0)}/{LIMITE_DIA_SERPAPI} hoy, "
               f"{s.get('consultas_ciclo', 0)}/{LIMITE_SERPAPI} este ciclo · "
               f"{PORTAL}: {nuevas_portal} nuevas en {resumen_portal.get('peticiones', 0)} peticiones\n\n"
               + lineas + f"- Compartidas por JSearch y SerpApi en el día: {compartidas}\n\n"
               + "\n".join(f"- {p}: {n}" for p, n in salida["por_portal"].items()) + "\n"
               + f"\nLinkedIn (JSearch): {linkedin_anterior} con job_publisher, {linkedin_actual} con apply_options\n"
               + "".join(f"\n> ⚠️ {e['fuente']}: {e['error']}" for e in errores) + "\n")
    print(resumen)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(resumen)
    return codigo


if __name__ == "__main__":
    sys.exit(main())
