#!/usr/bin/env python3
"""
Actualizador automático de Grilla TV Argentina (Aire, Cable, Premium e Internacionales)
1. Descubre automáticamente los slugs reales vigentes en `https://mi.tv/ar/programacion`
   para evitar errores 404 por nombres distintos (ej. 'rai', 'tve', 'universal-channel').
2. Descarga los 7 días de la semana usando las rutas reales de mi.tv (`/lunes` .. `/domingo`).
3. Genera los archivos JSON por categoría en `data/`.
"""

import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
from datetime import datetime, timedelta, timezone

AR_TZ = timezone(timedelta(hours=-3))
DIAS_SEMANA = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Accept-Language": "es-AR,es;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
}

# Equivalencias conocidas entre nuestro catálogo y los slugs reales de mi.tv/ar
ALIASES_MITV = {
    "america": ["america-tv", "america-2", "america"],
    "telefe": ["telefe"],
    "tv_publica": ["tv-publica", "canal-7", "television-publica"],
    "eltrece": ["el-trece", "eltrece", "canal-13"],
    "elnueve": ["el-nueve", "canal-9"],
    "tn": ["tn", "todo-noticias"],
    "a24": ["a24", "america-24"],
    "c5n": ["c5n"],
    "cronica": ["cronica-tv", "cronica"],
    "canal26": ["canal-26"],
    "ln_mas": ["la-nacion-mas", "ln", "la-nacion"],
    "ciudad_mag": ["ciudad-magazine", "magazine"],
    "net_tv": ["net-tv"],
    "encuentro": ["encuentro"],
    "cnn_es": ["cnn-en-espanol", "cnn-espanol"],
    "espn_premium": ["espn-premium", "fox-sports-premium"],
    "tnt_sports": ["tnt-sports", "tnt-sports-hd"],
    "hbo": ["hbo"],
    "hbo2": ["hbo-2"],
    "hbo_plus": ["hbo-plus", "hbo-"],
    "hbo_mundi": ["hbo-mundi", "max"],
    "hbo_pop": ["hbo-pop", "max-up"],
    "hbo_xtreme": ["hbo-xtreme", "max-prime"],
    "hbo_family": ["hbo-family"],
    "hbo_signature": ["hbo-signature"],
    "univ_premiere": ["universal-premiere", "universal-cinema"],
    "univ_cinema": ["universal-cinema"],
    "univ_crime": ["universal-crime"],
    "univ_comedy": ["universal-comedy"],
    "univ_reality": ["universal-reality"],
    "tve": ["tve", "tve-internacional"],
    "antena3": ["antena-3", "antena-3-internacional"],
    "galicia_tv": ["galicia-tv", "tvg"],
    "rai_italia": ["rai", "rai-italia"],
    "tv5monde": ["tv5monde", "tv5-monde", "tv5"],
    "dw_es": ["dw-espanol", "dw-latinoamerica", "dw"],
    "cgtn_es": ["cgtn-espanol", "cctv-espanol"],
    "cnn_int": ["cnn-international", "cnn"],
    "bbc_news": ["bbc-world-news", "bbc-news", "bbc-hd-hybrid"],
    "bloomberg": ["bloomberg", "bloomberg-tv"],
    "france24": ["france-24-en-espanol", "france-24"],
    "nhk_world": ["nhk-world", "nhk"],
    "kbs_world": ["kbs-world"],
    "ucl": ["ucl", "unicanal"],
    "deportv": ["deportv", "dep-tv"],
    "tyc": ["tyc-sports"],
    "espn2": ["espn-2"],
    "espn": ["espn"],
    "espn3": ["espn-3"],
    "fox_sports": ["fox-sports"],
    "dsports": ["dsports", "directv-sports"],
    "pakapaka": ["pakapaka", "paka-paka"],
    "disney": ["disney-channel"],
    "nick": ["nickelodeon"],
    "cartoon": ["cartoon-network"],
    "dkids": ["discovery-kids"],
    "cinear": ["cine-ar", "incaa-tv"],
    "tnt": ["tnt"],
    "warner": ["warner-channel", "warner"],
    "universal": ["universal-channel", "universal-tv"],
    "space": ["space"],
    "discovery": ["discovery-channel", "discovery"],
    "natgeo": ["national-geographic", "nat-geo"],
    "history": ["history", "history-channel"],
    "elgourmet": ["el-gourmet", "elgourmet"]
}

def normalizar(txt: str) -> str:
    txt = unicodedata.normalize("NFD", txt.lower())
    txt = "".join(c for c in txt if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "-", txt).strip("-")

def limpiar_html(texto: str) -> str:
    sin_tags = re.sub(r"<[^>]+>", " ", texto)
    return re.sub(r"\s+", " ", html.unescape(sin_tags)).strip()

def fetch_url(url: str) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="ignore")

def descubrir_slugs_mitv() -> dict[str, str]:
    """Descarga la portada de mi.tv/ar/programacion y extrae todos los slugs reales disponibles."""
    disponibles = {}
    for url in ["https://mi.tv/ar/programacion", "https://mi.tv/ar/canales"]:
        try:
            page = fetch_url(url)
            # Buscar enlaces href="/ar/canales/<slug>"
            for m in re.finditer(r'''href=["']/ar/canales/([a-z0-9-]+)["']''', page, flags=re.IGNORECASE):
                slug = m.group(1).lower()
                disponibles[slug] = slug
        except Exception as err:
            print(f"Aviso descubriendo canales en {url}: {err}")
    print(f"Slugs reales detectados en mi.tv/ar: {len(disponibles)}")
    return disponibles

def resolver_slug(canal: dict, disponibles: dict[str, str]) -> str:
    candidatos = []
    if canal["id"] in ALIASES_MITV:
        candidatos.extend(ALIASES_MITV[canal["id"]])
    if canal.get("mitv_slug"):
        candidatos.append(canal["mitv_slug"])
    candidatos.append(normalizar(canal["nombre"]))

    if disponibles:
        for cand in candidatos:
            if cand in disponibles:
                return cand
        # Búsqueda parcial por prefijo si no hubo coincidencia exacta
        for cand in candidatos:
            for slug_real in disponibles:
                if slug_real.startswith(cand) or cand.startswith(slug_real):
                    return slug_real
    return candidatos[0]

def clasificar_genero(titulo: str, subtitulo: str, desc: str) -> str:
    texto = f"{titulo} {subtitulo} {desc}".lower()
    if any(k in texto for k in ["noticia", "noticiero", "informativo", "telediario", "telenoche", "síntesis", "news", "journal"]):
        return "Noticiero"
    if any(k in texto for k in ["fútbol", "liga", "torneo", "tenis", "deporte", "sport", "básquet", "boxeo", "automovilismo"]):
        return "Deportivo"
    if any(k in texto for k in ["infantil", "dibujo", "animad", "kids", "cartoon", "disney", "pakapaka", "niños"]):
        return "Infantil"
    if any(k in texto for k in ["cine", "película", "film", "suspenso", "comedia", "drama", "acción", "terror", "thriller", "western"]):
        return "Cine"
    if any(k in texto for k in ["documental", "historia", "naturaleza", "ciencia", "viajes", "cocina", "gastronom", "biografía"]):
        return "Documental"
    if any(k in texto for k in ["novela", "serie", "ficción", "temporada", "episodio", "telenovela"]):
        return "Serie / Ficción"
    return "Entretenimientos"

def parsear_pagina_mitv(html_text: str) -> list[dict]:
    programas = []
    bloques = re.findall(r"<li[^>]*>(.*?)</li>", html_text, flags=re.DOTALL | re.IGNORECASE)
    for b in bloques:
        m_time = re.search(r'''class=["'][^"']*\btime\b[^"']*["'][^>]*>(.*?)</''', b, flags=re.DOTALL | re.IGNORECASE)
        m_title = re.search(r"<h2[^>]*>(.*?)</h2>", b, flags=re.DOTALL | re.IGNORECASE)
        if not (m_time and m_title):
            continue

        hora_raw = limpiar_html(m_time.group(1))
        m_hhmm = re.search(r"(\d{1,2}:\d{2})", hora_raw)
        if not m_hhmm:
            continue
        inicio = m_hhmm.group(1).zfill(5)
        titulo = limpiar_html(m_title.group(1))
        if not titulo:
            continue

        m_sub = re.search(r'''class=["'][^"']*sub-title[^"']*["'][^>]*>(.*?)</''', b, flags=re.DOTALL | re.IGNORECASE)
        m_desc = re.search(r'''class=["'][^"']*synopsis[^"']*["'][^>]*>(.*?)</''', b, flags=re.DOTALL | re.IGNORECASE)
        subtitulo = limpiar_html(m_sub.group(1)) if m_sub else ""
        desc = limpiar_html(m_desc.group(1)) if m_desc else subtitulo

        if any(p["inicio"] == inicio for p in programas):
            continue

        programas.append({
            "inicio": inicio,
            "fin": "",
            "duracion": 60,
            "titulo": titulo,
            "genero": clasificar_genero(titulo, subtitulo, desc),
            "descripcion": desc
        })

    for i in range(len(programas)):
        h1, m1 = map(int, programas[i]["inicio"].split(":"))
        min1 = h1 * 60 + m1
        if i + 1 < len(programas):
            h2, m2 = map(int, programas[i + 1]["inicio"].split(":"))
            min2 = h2 * 60 + m2
            if min2 <= min1:
                min2 += 24 * 60
            dur = max(15, min(360, min2 - min1))
            programas[i]["fin"] = programas[i + 1]["inicio"]
            programas[i]["duracion"] = dur
        else:
            programas[i]["duracion"] = 60

    return programas

def main():
    with open("canales_flow.json", "r", encoding="utf-8") as f:
        catalogo = json.load(f)

    disponibles = descubrir_slugs_mitv()
    slugs_resueltos = {}
    for c in catalogo["canales"]:
        slugs_resueltos[c["id"]] = resolver_slug(c, disponibles)

    ahora = datetime.now(AR_TZ)
    programas_por_canal = {c["id"]: {d: [] for d in DIAS_SEMANA} for c in catalogo["canales"]}
    total_programas = 0
    canales_con_datos = set()

    for dia_slug in DIAS_SEMANA:
        print(f"Procesando día: {dia_slug}...")
        for canal in catalogo["canales"]:
            slug = slugs_resueltos[canal["id"]]
            url = f"https://mi.tv/ar/canales/{slug}/{dia_slug}"
            try:
                raw = fetch_url(url)
                lista = parsear_pagina_mitv(raw)
                if lista:
                    programas_por_canal[canal["id"]][dia_slug] = lista
                    total_programas += len(lista)
                    canales_con_datos.add(canal["id"])
            except Exception as err:
                print(f"  Sin datos en {canal['nombre']} ({slug}/{dia_slug}): {err}")
            time.sleep(0.1)

    print(f"Resumen: {total_programas} emisiones en {len(canales_con_datos)} canales.")
    if total_programas == 0:
        print("ERROR: No se recolectó ningún programa. Se conservan los datos actuales.")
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
            payload["programacion"][c["id"]] = programas_por_canal[c["id"]]

        with open(f"data/{cat_id}.json", "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

    print("Actualización finalizada con éxito:", timestamp_str)

if __name__ == "__main__":
    main()
