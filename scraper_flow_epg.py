#!/usr/bin/env python3
"""
Actualizador automático de Grilla TV Argentina (Aire, Cable, Premium e Internacionales - Flow)
Descarga las guías XMLTV abiertas de Argentina e Internacionales (iptv-org EPG),
cruza los IDs con `canales_flow.json` y genera archivos JSON livianos por rubro en `data/`.
"""

import json
import os
import re
import gzip
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

AR_TZ = timezone(timedelta(hours=-3))
DIAS_SEMANA = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]

# Fuentes XMLTV públicas (Argentina + señales internacionales)
XMLTV_URLS = [
    "https://iptv-org.github.io/epg/guides/ar/mi.tv.xml",
    "https://iptv-org.github.io/epg/guides/ar/directv.com.ar.xml",
    "https://iptv-org.github.io/epg/guides/ar/flow.com.ar.xml",
    "https://iptv-org.github.io/epg/guides/es/movistarplus.es.xml",
    "https://iptv-org.github.io/epg/guides/uk/sky.com.xml",
    "https://iptv-org.github.io/epg/guides/fr/programme-tv.net.xml",
    "https://iptv-org.github.io/epg/guides/it/guidatv.sky.it.xml",
    "https://iptv-org.github.io/epg/guides/de/tvspielfilm.de.xml",
    "https://iptv-org.github.io/epg/guides/jp/nhk.or.jp.xml"
]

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

def clasificar_genero(titulo: str, desc: str, cats: list[str]) -> str:
    texto = f"{titulo} {desc} {' '.join(cats)}".lower()
    if any(k in texto for k in ["news", "noticia", "noticiero", "informativo", "telediario", "journal", "telenoche", "world news"]):
        return "Noticiero"
    if any(k in texto for k in ["fútbol", "liga", "torneo", "tenis", "deporte", "sport", "espn", "tyc", "match"]):
        return "Deportivo"
    if any(k in texto for k in ["infantil", "dibujo", "animad", "kids", "cartoon", "disney", "pakapaka"]):
        return "Infantil"
    if any(k in texto for k in ["cine", "película", "film", "movie", "suspenso", "comedia", "drama", "acción", "terror", "thriller"]):
        return "Cine"
    if any(k in texto for k in ["documental", "documentary", "historia", "naturaleza", "ciencia", "viajes", "cocina", "japan", "biz stream"]):
        return "Documental"
    if any(k in texto for k in ["novela", "serie", "series", "ficción", "temporada", "episodio", "season"]):
        return "Serie / Ficción"
    return "Entretenimientos"

def descargar_xml(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (GrillaTV-Bot/2.0)"})
    with urllib.request.urlopen(req, timeout=35) as resp:
        data = resp.read()
        if url.endswith(".gz") or resp.headers.get("Content-Encoding") == "gzip":
            data = gzip.decompress(data)
        return ET.fromstring(data)

def main():
    with open("canales_flow.json", "r", encoding="utf-8") as f:
        catalogo = json.load(f)

    mapa_xmltv = {c["xmltv_id"].lower(): c for c in catalogo["canales"]}
    ahora = datetime.now(AR_TZ)
    inicio_ventana = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
    fin_ventana = inicio_ventana + timedelta(days=7)

    programas_por_canal = {c["id"]: {d: [] for d in DIAS_SEMANA} for c in catalogo["canales"]}
    fuentes_ok = 0

    for url in XMLTV_URLS:
        try:
            print(f"Descargando guía: {url}")
            root = descargar_xml(url)
            fuentes_ok += 1
            for prog in root.findall("programme"):
                ch_raw = prog.attrib.get("channel", "").lower()
                canal = mapa_xmltv.get(ch_raw)
                if not canal:
                    continue

                dt_start = parse_xmltv_time(prog.attrib.get("start", ""))
                dt_stop = parse_xmltv_time(prog.attrib.get("stop", ""))

                if not (inicio_ventana <= dt_start < fin_ventana):
                    continue

                dia_slug = DIAS_SEMANA[dt_start.weekday()]
                hora_ini = dt_start.strftime("%H:%M")
                if any(p["inicio"] == hora_ini for p in programas_por_canal[canal["id"]][dia_slug]):
                    continue

                titulo_el = prog.find("title")
                desc_el = prog.find("desc")
                cats_els = prog.findall("category")

                titulo = titulo_el.text.strip() if (titulo_el is not None and titulo_el.text) else "Programación habitual"
                desc = desc_el.text.strip() if (desc_el is not None and desc_el.text) else ""
                cats = [c.text.strip() for c in cats_els if c.text]

                duracion = max(15, int((dt_stop - dt_start).total_seconds() // 60)) if dt_stop > dt_start else 60
                hora_fin = dt_stop.strftime("%H:%M") if dt_stop > dt_start else ""

                programas_por_canal[canal["id"]][dia_slug].append({
                    "inicio": hora_ini,
                    "fin": hora_fin,
                    "duracion": duracion,
                    "titulo": titulo,
                    "genero": clasificar_genero(titulo, desc, cats),
                    "descripcion": desc
                })
        except Exception as err:
            print(f"Aviso en {url}: {err}")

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

    print("Actualización completada:", timestamp_str)

if __name__ == "__main__":
    main()
