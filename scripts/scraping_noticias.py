# -*- coding: utf-8 -*-
"""
MineData Perú - Web scraping de noticias mineras (Energiminas).

Busca noticias sobre canon y minería de las 5 regiones del proyecto en
energiminas.com y guarda solo titular, fecha, enlace y región mencionada
(no copia el contenido de las noticias, por respeto a los derechos de autor).

Buenas prácticas éticas que aplica:
  - Lee y respeta el archivo robots.txt antes de pedir cualquier página.
  - Se identifica con un User-Agent propio del proyecto.
  - Espera unos segundos entre solicitudes para no sobrecargar el sitio.

Uso (desde la carpeta del proyecto, en PowerShell):
    python scripts\\scraping_noticias.py
    python scripts\\scraping_noticias.py --paginas 2
"""

import argparse
import csv
import os
import re
import time
import unicodedata
from datetime import date
from urllib import robotparser
from urllib.parse import quote_plus, urljoin

import requests
from bs4 import BeautifulSoup

SITIO = "https://energiminas.com"
MEDIO = "Energiminas"
AGENTE = "MineDataPeru/1.0 (proyecto academico INTEP)"
PAUSA_SEGUNDOS = 3

# Regiones del proyecto y términos de búsqueda para cada una
REGIONES = ["Áncash", "Arequipa", "Moquegua", "Cajamarca", "Apurímac"]
TEMAS = ["canon", "minería"]

# Energiminas pone la fecha dentro del enlace: /2025/10/10/titulo-de-la-noticia/
PATRON_FECHA = re.compile(r"/(20\d{2})/(\d{2})/(\d{2})/[^/]+/?$")


def sin_tildes(texto: str) -> str:
    """Quita tildes y pasa a minúsculas para comparar textos."""
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii").lower()


def preparar_robots() -> robotparser.RobotFileParser:
    """Descarga y lee el robots.txt del sitio."""
    robots = robotparser.RobotFileParser()
    robots.set_url(urljoin(SITIO, "/robots.txt"))
    try:
        robots.read()
        print(f"robots.txt leído: {robots.url}")
    except Exception as error:
        print(f"Aviso: no se pudo leer robots.txt ({error}). Se continúa con cautela.")
    return robots


def url_busqueda(termino: str, pagina: int) -> str:
    """Arma la URL de búsqueda de WordPress (formato que usa Energiminas)."""
    if pagina == 1:
        return f"{SITIO}/?s={quote_plus(termino)}"
    return f"{SITIO}/page/{pagina}/?s={quote_plus(termino)}"


def extraer_noticias(html: str, base: str) -> list[dict]:
    """Saca titular, enlace y fecha de los enlaces a noticias que hay en una página."""
    sopa = BeautifulSoup(html, "html.parser")
    encontradas = {}
    # Prioriza los títulos (h1-h4) que contienen enlaces; si no hay, revisa todos los enlaces
    candidatos = sopa.select("h1 a[href], h2 a[href], h3 a[href], h4 a[href]") or sopa.find_all("a", href=True)
    for enlace in candidatos:
        url = urljoin(base, enlace["href"].strip())
        coincide = PATRON_FECHA.search(url)
        titular = " ".join(enlace.get_text(" ", strip=True).split())
        # Solo enlaces de noticias (con fecha en la URL) y con un titular real
        if not coincide or len(titular) < 25 or not url.startswith(SITIO):
            continue
        anio, mes, dia = (int(x) for x in coincide.groups())
        if url not in encontradas:
            encontradas[url] = {"fecha": date(anio, mes, dia).isoformat(), "titular": titular, "url": url}
    return list(encontradas.values())


def detectar_region(titular: str) -> str:
    """Devuelve la región que aparece en el titular, o 'General' si no menciona ninguna."""
    texto = sin_tildes(titular)
    for region in REGIONES:
        if sin_tildes(region) in texto:
            return region
    return "General"


def main():
    parser = argparse.ArgumentParser(description="Scraping de noticias mineras de Energiminas.")
    parser.add_argument("--paginas", type=int, default=1, help="Páginas de resultados por búsqueda")
    parser.add_argument("--salida", default=os.path.join("datos", "procesados", "noticias.csv"))
    args = parser.parse_args()

    robots = preparar_robots()
    sesion = requests.Session()
    sesion.headers.update({"User-Agent": AGENTE})

    noticias: dict[str, dict] = {}
    for region in REGIONES:
        for tema in TEMAS:
            termino = f"{tema} {region}"
            for pagina in range(1, args.paginas + 1):
                url = url_busqueda(termino, pagina)

                # Ética: no se pide ninguna página que robots.txt no permita
                if not robots.can_fetch(AGENTE, url):
                    print(f"Bloqueado por robots.txt, se omite: {url}")
                    continue

                try:
                    respuesta = sesion.get(url, timeout=30)
                    respuesta.raise_for_status()
                except requests.RequestException as error:
                    print(f"Error al pedir {url}: {error}")
                    break

                encontradas = extraer_noticias(respuesta.text, SITIO)
                print(f"{termino!r} página {pagina}: {len(encontradas)} noticias")
                for n in encontradas:
                    n["medio"] = MEDIO
                    n["region"] = detectar_region(n["titular"])
                    # Si el titular no nombra una región, se asigna la región buscada
                    if n["region"] == "General":
                        n["region"] = region
                    n["termino_busqueda"] = termino
                    noticias.setdefault(n["url"], n)

                # Pausa entre solicitudes para no sobrecargar el sitio
                time.sleep(PAUSA_SEGUNDOS)
                if not encontradas:
                    break

    if not noticias:
        print("No se encontraron noticias. Revisa la conexión o si el sitio cambió su estructura.")
        return

    os.makedirs(os.path.dirname(args.salida), exist_ok=True)
    columnas = ["fecha", "titular", "url", "medio", "region", "termino_busqueda"]
    filas = sorted(noticias.values(), key=lambda n: n["fecha"], reverse=True)
    with open(args.salida, "w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=columnas)
        escritor.writeheader()
        escritor.writerows(filas)

    print(f"\nGuardadas {len(filas)} noticias en {args.salida}")
    for n in filas[:5]:
        print(f"  {n['fecha']} | {n['region']:<10} | {n['titular'][:80]}")


if __name__ == "__main__":
    main()