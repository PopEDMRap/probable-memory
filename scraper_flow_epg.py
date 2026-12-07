#!/usr/bin/env python3
"""
Actualizador automático de Grilla TV Argentina (Aire, Cable, Premium e Internacionales)
Consulta directamente la programación diaria y semanal de `mi.tv/ar/canales/<slug>/<fecha>`
para todos los canales configurados en `canales_flow.json` y genera archivos JSON livianos
por categoría dentro de `data/`. Incluye protección para no pisar datos si hay 0 resultados.
"""

import html
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

AR_TZ = timezone(timedelta(hours=-3))
DIAS_SEMANA = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "es-AR,es;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
}

def limpiar_html(texto: str) -> str:
    sin_tags = re.sub(r"<[^>]+>", " ", texto)
    return re.sub(r"\s+", " ", html.unescape(sin_tags)).strip()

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
    """Extrae los bloques de programación de una página de canal de mi.tv/ar."""
    programas = []
    # Cada emisión en mi.tv suele venir dentro de <li ...> con <span class="time">HH:MM</span> y <h2>Título</h2>
    bloques = re.findall(r"<li[^>]*>(.*?)</li>", html_text, flags=re.DOTALL | re.IGNORECASE)
    for b in bloques:
        m_time = re.search(r'class=["'][^"']*\btime\b[^"']*["'][^>]*>(.*?)</', b, flags=re.DOTALL | re.IGNORECASE)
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

        m_sub = re.search(r'class=["'][^"']*sub-title[^"']*["'][^>]*>(.*?)</', b, flags=re.DOTALL | re.IGNORECASE)
        m_desc = re.search(r'class=["'][^"']*synopsis[^"']*["'][^>]*>(.*?)</', b, flags=re.DOTALL | re.IGNORECASE)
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

    # Calcular hora de fin y duración en minutos según el programa siguiente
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

def obtener_dia_canal(slug: str, fecha_str: str) -> list[dict]:
    url = f"https://mi.tv/ar/canales/{slug}/{fecha_str}"
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read().decode("utf-8", errors="ignore")
        return parsear_pagina_mitv(raw)

def main():
    with open("canales_flow.json", "r", encoding="utf-8") as f:
        catalogo = json.load(f)

    ahora = datetime.now(AR_TZ)
    hoy = ahora.replace(hour=0, minute=0, second=0, microsecond=0)

    programas_por_canal = {c["id"]: {d: [] for d in DIAS_SEMANA} for c in catalogo["canales"]}
    total_programas = 0

    for offset in range(7):
        fecha_dt = hoy + timedelta(days=offset)
        fecha_str = fecha_dt.strftime("%Y-%m-%d")
        dia_slug = DIAS_SEMANA[fecha_dt.weekday()]
        print(f"Procesando {dia_slug} ({fecha_str})...")

        for canal in catalogo["canales"]:
            slug = canal.get("mitv_slug")
            if not slug:
                continue
            try:
                lista = obtener_dia_canal(slug, fecha_str)
                programas_por_canal[canal["id"]][dia_slug] = lista
                total_programas += len(lista)
            except Exception as err:
                print(f"  Aviso {canal['nombre']} ({fecha_str}): {err}")
            time.sleep(0.15)

    print(f"Total de emisiones recolectadas en la semana: {total_programas}")
    if total_programas == 0:
        print("ERROR: No se recolectó ningún programa. Se conservan los archivos actuales en data/ sin sobrescribir.")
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
