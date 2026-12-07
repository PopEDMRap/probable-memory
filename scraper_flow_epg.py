#!/usr/bin/env python3
"""
Actualizador automático de Grilla TV Argentina (Aire, Cable, Premium e Internacionales)
Descarga y procesa directamente los feeds XMLTV comprimidos (.xml.gz) de Open-EPG
para Argentina y señales internacionales, emparejando cada canal por ID XMLTV y nombre
visible (<display-name>) sin depender de scraping HTML.
"""

import gzip
import io
import json
import os
import re
import sys
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

AR_TZ = timezone(timedelta(hours=-3))
DIAS_SEMANA = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Accept": "*/*"
}

# Feeds XMLTV oficiales de Open-EPG (Argentina + países de señales internacionales)
OPEN_EPG_FEEDS = [
    ("Argentina", "https://www.open-epg.com/files/argentina.xml.gz"),
    ("Argentina 2", "https://www.open-epg.com/files/argentina2.xml.gz"),
    ("España", "https://www.open-epg.com/files/spain.xml.gz"),
    ("Reino Unido", "https://www.open-epg.com/files/uk.xml.gz"),
    ("Francia", "https://www.open-epg.com/files/france.xml.gz"),
    ("Italia", "https://www.open-epg.com/files/italy.xml.gz"),
    ("Alemania", "https://www.open-epg.com/files/germany.xml.gz"),
    ("Japón", "https://www.open-epg.com/files/japan.xml.gz"),
    ("Corea del Sur", "https://www.open-epg.com/files/korea.xml.gz"),
    ("Uruguay", "https://www.open-epg.com/files/uruguay.xml.gz"),
    ("Estados Unidos", "https://www.open-epg.com/files/usa.xml.gz")
]

# Nombres alternativos habituales en guías EPG para mejorar el emparejamiento automático
ALIASES_NOMBRE = {
    "america": ["america", "america tv", "america 2"],
    "telefe": ["telefe"],
    "tv_publica": ["tv publica", "television publica", "canal 7"],
    "eltrece": ["eltrece", "el trece", "canal 13"],
    "elnueve": ["el nueve", "elnueve", "canal 9"],
    "tn": ["tn", "todo noticias"],
    "a24": ["a24", "america 24"],
    "c5n": ["c5n"],
    "cronica": ["cronica", "cronica tv"],
    "canal26": ["canal 26"],
    "ln_mas": ["ln+", "ln mas", "la nacion+", "la nacion mas"],
    "ciudad_mag": ["ciudad magazine", "magazine"],
    "net_tv": ["net tv"],
    "encuentro": ["encuentro"],
    "cnn_es": ["cnn en espanol", "cnn espanol"],
    "espn_premium": ["espn premium", "fox sports premium"],
    "tnt_sports": ["tnt sports"],
    "hbo": ["hbo"],
    "hbo2": ["hbo 2", "hbo2"],
    "hbo_plus": ["hbo+", "hbo plus"],
    "hbo_mundi": ["hbo mundi"],
    "hbo_pop": ["hbo pop"],
    "hbo_xtreme": ["hbo xtreme"],
    "hbo_family": ["hbo family"],
    "hbo_signature": ["hbo signature"],
    "univ_premiere": ["universal premiere"],
    "univ_cinema": ["universal cinema"],
    "univ_crime": ["universal crime"],
    "univ_comedy": ["universal comedy"],
    "univ_reality": ["universal reality"],
    "tve": ["tve", "tve internacional", "tve america"],
    "antena3": ["antena 3", "antena 3 internacional"],
    "galicia_tv": ["galicia tv", "tvg", "tvg europa"],
    "rai_italia": ["rai italia", "rai"],
    "tv5monde": ["tv5monde", "tv5 monde"],
    "dw_es": ["dw espanol", "dw latinoamerica", "dw"],
    "cgtn_es": ["cgtn espanol", "cctv espanol"],
    "cnn_int": ["cnn international", "cnn"],
    "bbc_news": ["bbc news", "bbc world news"],
    "bloomberg": ["bloomberg", "bloomberg tv"],
    "france24": ["france 24", "france 24 espanol"],
    "nhk_world": ["nhk world", "nhk world japan"],
    "kbs_world": ["kbs world"],
    "ucl": ["ucl", "unicanal"],
    "deportv": ["deportv"],
    "tyc": ["tyc sports"],
    "espn2": ["espn 2", "espn2"],
    "espn": ["espn"],
    "espn3": ["espn 3", "espn3"],
    "fox_sports": ["fox sports"],
    "dsports": ["dsports", "directv sports"],
    "pakapaka": ["pakapaka"],
    "disney": ["disney channel"],
    "nick": ["nickelodeon"],
    "cartoon": ["cartoon network"],
    "dkids": ["discovery kids"],
    "cinear": ["cine ar", "cinear"],
    "tnt": ["tnt"],
    "warner": ["warner", "warner channel"],
    "universal": ["universal tv", "universal channel"],
    "space": ["space"],
    "discovery": ["discovery", "discovery channel"],
    "natgeo": ["nat geo", "national geographic"],
    "history": ["history", "history channel"],
    "elgourmet": ["elgourmet", "el gourmet"]
}

def normalizar_clave(texto: str) -> str:
    txt = unicodedata.normalize("NFD", texto.lower())
    txt = "".join(c for c in txt if unicodedata.category(c) != "Mn")
    txt = txt.replace("+", " plus ")
    # Quitar sufijos técnicos habituales en nombres de canales EPG
    txt = re.sub(r"\b(hd|sd|fhd|4k|ar|arg|argentina|latam|sur|america|internacional|international)\b", " ", txt)
    txt = re.sub(r"[^a-z0-9]+", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()

def parse_xmltv_time(raw_ts: str) -> datetime:
    match = re.match(r"^(\d{14})\s*([+-]\d{4})?$", raw_ts.strip())
    if not match:
        return datetime.now(AR_TZ)
    dt_naive = datetime.strptime(match.group(1), "%Y%m%d%H%M%S")
    offset_str = match.group(2)
    if offset_str:
        sign = 1 if offset_str[0] == "+" else -1
        hours = int(offset_str[1:3])
        mins = int(offset_str[3:5])
        src_tz = timezone(timedelta(hours=sign * hours, minutes=sign * mins))
        return dt_naive.replace(tzinfo=src_tz).astimezone(AR_TZ)
    return dt_naive.replace(tzinfo=AR_TZ)

def clasificar_genero(titulo: str, desc: str, cats: list) -> str:
    texto = f"{titulo} {desc} {' '.join(cats)}".lower()
    if any(k in texto for k in ["noticia", "noticiero", "informativo", "telediario", "telenoche", "síntesis", "news", "journal"]):
        return "Noticiero"
    if any(k in texto for k in ["fútbol", "liga", "torneo", "tenis", "deporte", "sport", "básquet", "boxeo", "automovilismo", "match"]):
        return "Deportivo"
    if any(k in texto for k in ["infantil", "dibujo", "animad", "kids", "cartoon", "disney", "pakapaka", "niños"]):
        return "Infantil"
    if any(k in texto for k in ["cine", "película", "film", "movie", "suspenso", "comedia", "drama", "acción", "terror", "thriller"]):
        return "Cine"
    if any(k in texto for k in ["documental", "documentary", "historia", "naturaleza", "ciencia", "viajes", "cocina", "gastronom", "japan", "biz stream"]):
        return "Documental"
    if any(k in texto for k in ["novela", "serie", "series", "ficción", "temporada", "episodio", "telenovela", "season"]):
        return "Serie / Ficción"
    return "Entretenimientos"

def construir_indice_busqueda(catalogo: dict):
    """Crea mapas rápidos por xmltv_id exacto y por nombre normalizado."""
    por_id = {}
    por_nombre = {}
    for c in catalogo["canales"]:
        if c.get("xmltv_id"):
            por_id[c["xmltv_id"].strip().lower()] = c
        claves = set()
        claves.add(normalizar_clave(c["nombre"]))
        for alias in ALIASES_NOMBRE.get(c["id"], []):
            claves.add(normalizar_clave(alias))
        for k in claves:
            if k and k not in por_nombre:
                por_nombre[k] = c
    return por_id, por_nombre

def descargar_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=45) as resp:
        raw = resp.read()
        if url.endswith(".gz") or resp.headers.get("Content-Encoding") == "gzip" or raw[:2] == b"\x1f\x8b":
            return gzip.decompress(raw)
        return raw

def procesar_feed(nombre_pais: str, url: str, por_id: dict, por_nombre: dict,
                  programas_por_canal: dict, inicio_ventana: datetime, fin_ventana: datetime) -> int:
    print(f"Descargando {nombre_pais}: {url}")
    xml_bytes = descargar_bytes(url)
    print(f"  Tamaño descomprimido ({nombre_pais}): {len(xml_bytes) // 1024} KB")

    # Mapear los channel_id internos de este archivo XML hacia nuestros canales
    mapa_local = {}
    agregados = 0

    context = ET.iterparse(io.BytesIO(xml_bytes), events=("end",))
    for _, elem in context:
        if elem.tag == "channel":
            ch_id = elem.attrib.get("id", "").strip()
            ch_id_low = ch_id.lower()
            canal_match = por_id.get(ch_id_low)

            if not canal_match:
                nombres_xml = [ch_id] + [dn.text.strip() for dn in elem.findall("display-name") if dn.text]
                for nom in nombres_xml:
                    clave = normalizar_clave(nom)
                    if clave in por_nombre:
                        canal_match = por_nombre[clave]
                        break

            if canal_match and ch_id:
                mapa_local[ch_id] = canal_match
            elem.clear()

        elif elem.tag == "programme":
            ch_id = elem.attrib.get("channel", "").strip()
            canal = mapa_local.get(ch_id)
            if canal:
                dt_start = parse_xmltv_time(elem.attrib.get("start", ""))
                dt_stop = parse_xmltv_time(elem.attrib.get("stop", ""))

                if inicio_ventana <= dt_start < fin_ventana:
                    dia_slug = DIAS_SEMANA[dt_start.weekday()]
                    hora_ini = dt_start.strftime("%H:%M")

                    # Evitar duplicados si una señal aparece en más de un feed
                    if not any(p["inicio"] == hora_ini for p in programas_por_canal[canal["id"]][dia_slug]):
                        titulo_el = elem.find("title")
                        desc_el = elem.find("desc")
                        cats_els = elem.findall("category")

                        titulo = titulo_el.text.strip() if (titulo_el is not None and titulo_el.text) else "Programación habitual"
                        desc = desc_el.text.strip() if (desc_el is not None and desc_el.text) else ""
                        cats = [c.text.strip() for c in cats_els if c.text]

                        duracion = max(15, min(360, int((dt_stop - dt_start).total_seconds() // 60))) if dt_stop > dt_start else 60
                        hora_fin = dt_stop.strftime("%H:%M") if dt_stop > dt_start else ""

                        programas_por_canal[canal["id"]][dia_slug].append({
                            "inicio": hora_ini,
                            "fin": hora_fin,
                            "duracion": duracion,
                            "titulo": titulo,
                            "genero": clasificar_genero(titulo, desc, cats),
                            "descripcion": desc
                        })
                        agregados += 1
            elem.clear()

    print(f"  Canales emparejados en {nombre_pais}: {len(mapa_local)} · Emisiones sumadas: {agregados}")
    return agregados

def main():
    with open("canales_flow.json", "r", encoding="utf-8") as f:
        catalogo = json.load(f)

    por_id, por_nombre = construir_indice_busqueda(catalogo)
    ahora = datetime.now(AR_TZ)
    inicio_ventana = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
    fin_ventana = inicio_ventana + timedelta(days=7)

    programas_por_canal = {c["id"]: {d: [] for d in DIAS_SEMANA} for c in catalogo["canales"]}
    total_emisiones = 0

    for nombre_pais, url in OPEN_EPG_FEEDS:
        try:
            total_emisiones += procesar_feed(
                nombre_pais, url, por_id, por_nombre,
                programas_por_canal, inicio_ventana, fin_ventana
            )
        except Exception as err:
            print(f"  Aviso en {nombre_pais} ({url}): {err}")

    canales_activos = sum(
        1 for c in catalogo["canales"]
        if any(programas_por_canal[c["id"]][d] for d in DIAS_SEMANA)
    )
    print(f"Resumen total: {total_emisiones} emisiones en {canales_activos} canales.")

    if total_emisiones == 0:
        print("ERROR: No se recolectaron emisiones desde Open-EPG. Se conservan los archivos actuales en data/.")
        sys.exit(1)

    os.makedirs("data", exist_ok=True)
    timestamp_str = ahora.strftime("%Y-%m-%d %H:%M ART")

    for cat in catalogo["categorias"]:
        cat_id = cat["id"]
        if cat_id == "favoritos":
            continue
        canales_cat = [c for c in catalogo["canales"] if c["categoria"] == cat_id]
        payload = {
            "categoria": cat_id,
            "actualizado": timestamp_str,
            "programacion": {}
        }
        for c in canales_cat:
            for d in DIAS_SEMANA:
                programas_por_canal[c["id"]][d].sort(key=lambda x: x["inicio"])
            payload["programacion"][c["id"]] = programas_por_canal[c["id"]]

        with open(f"data/{cat_id}.json", "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

    print("Actualización completada con éxito:", timestamp_str)

if __name__ == "__main__":
    main()
