# -*- coding: utf-8 -*-
"""
MineData Perú - Precios internacionales de metales desde la API de BCRPData.

Descarga las cotizaciones mensuales del cobre, el oro y el zinc (fuente: BCRP,
datos abiertos vía API en JSON), las limpia y guarda dos archivos:
  - datos/procesados/precios_metales_mensual.csv  (un registro por mes y metal)
  - datos/procesados/precios_metales_anual.csv    (promedio anual por metal)

Uso (desde la carpeta del proyecto, en PowerShell):
    python scripts\\extraer_bcrp.py
    python scripts\\extraer_bcrp.py --desde 2019-1 --hasta 2026-12
(por defecto descarga hasta el último mes publicado del año actual)
"""

import argparse
import csv
import os
import sys
from datetime import date

import requests

# Códigos de serie de BCRPData (cotizaciones mensuales, promedio del periodo)
SERIES = {
    "PN01652XM": {"metal": "Cobre", "unidad": "ctvs US$/lb"},
    "PN01654XM": {"metal": "Oro", "unidad": "US$/oz troy"},
    "PN01657XM": {"metal": "Zinc", "unidad": "ctvs US$/lb"},
}

# Formato de la API: /api/{codigos separados por guion}/json/{inicio}/{fin}
URL_API = "https://estadisticas.bcrp.gob.pe/estadisticas/series/api/{codigos}/json/{desde}/{hasta}"

# El BCRP nombra los meses con abreviaturas en español (por ejemplo "Ene.2019")
MESES = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6,
         "jul": 7, "ago": 8, "set": 9, "sep": 9, "oct": 10, "nov": 11, "dic": 12}


def descargar(desde: str, hasta: str) -> dict:
    """Consulta la API del BCRP y devuelve la respuesta en JSON."""
    codigos = "-".join(SERIES.keys())
    url = URL_API.format(codigos=codigos, desde=desde, hasta=hasta)
    print(f"Consultando: {url}")
    cabeceras = {"User-Agent": "MineDataPeru/1.0 (proyecto academico INTEP)"}
    respuesta = requests.get(url, timeout=60, headers=cabeceras)
    respuesta.raise_for_status()
    # El BCRP a veces responde con codificación latin-1; se fuerza antes de leer el JSON
    respuesta.encoding = respuesta.encoding or "utf-8"
    return respuesta.json()


def leer_periodo(nombre: str) -> tuple[int, int]:
    """Convierte 'Ene.2019' en (2019, 1)."""
    texto = nombre.strip().lower().replace(" ", "")
    mes_txt, anio_txt = texto.split(".")
    return int(anio_txt), MESES[mes_txt[:3]]


def a_numero(valor: str) -> float | None:
    """Convierte el valor a número; 'n.d.' o vacío se vuelve None (dato no disponible)."""
    try:
        return float(str(valor).replace(",", ""))
    except ValueError:
        return None


def transformar(datos: dict) -> list[dict]:
    """Pasa la respuesta de la API a filas: año, mes, metal, precio, unidad, código."""
    codigos = list(SERIES.keys())
    filas = []
    for periodo in datos.get("periods", []):
        anio, mes = leer_periodo(periodo["name"])
        for codigo, valor in zip(codigos, periodo.get("values", [])):
            precio = a_numero(valor)
            if precio is None:
                continue
            filas.append({
                "anio": anio,
                "mes": mes,
                "metal": SERIES[codigo]["metal"],
                "precio": round(precio, 4),
                "unidad": SERIES[codigo]["unidad"],
                "codigo_bcrp": codigo,
            })
    return filas


def promedio_anual(filas: list[dict]) -> list[dict]:
    """Calcula el precio promedio de cada metal por año."""
    grupos: dict[tuple, list[float]] = {}
    for f in filas:
        grupos.setdefault((f["anio"], f["metal"], f["unidad"]), []).append(f["precio"])
    salida = []
    for (anio, metal, unidad), precios in sorted(grupos.items()):
        salida.append({
            "anio": anio,
            "metal": metal,
            "precio_promedio": round(sum(precios) / len(precios), 4),
            "unidad": unidad,
            "meses_con_dato": len(precios),
        })
    return salida


def guardar(filas: list[dict], ruta: str) -> None:
    """Escribe una lista de diccionarios como CSV."""
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=list(filas[0].keys()))
        escritor.writeheader()
        escritor.writerows(filas)
    print(f"Guardado: {ruta} ({len(filas)} filas)")


def main():
    parser = argparse.ArgumentParser(description="Descarga precios de metales desde BCRPData.")
    parser.add_argument("--desde", default="2019-1", help="Mes inicial, formato AAAA-M (por defecto 2019-1)")
    parser.add_argument("--hasta", default=f"{date.today().year}-12",
                        help="Mes final, formato AAAA-M (por defecto diciembre del año actual)")
    parser.add_argument("--salida", default=os.path.join("datos", "procesados"), help="Carpeta de salida")
    args = parser.parse_args()

    # Se pide desde 2019 porque el canon de 2020 depende del precio de 2019 (rezago de un año)
    try:
        datos = descargar(args.desde, args.hasta)
        filas = transformar(datos)
    except Exception as error:
        # Si el BCRP no acepta meses aún no publicados, se pide hasta diciembre del año anterior
        respaldo = f"{date.today().year - 1}-12"
        print(f"Aviso: falló la consulta hasta {args.hasta} ({error}). Se reintenta hasta {respaldo}.")
        datos = descargar(args.desde, respaldo)
        filas = transformar(datos)
    if not filas:
        sys.exit("ERROR: la API no devolvió datos. Revisa la conexión o los códigos de serie.")

    guardar(filas, os.path.join(args.salida, "precios_metales_mensual.csv"))
    anual = promedio_anual(filas)
    guardar(anual, os.path.join(args.salida, "precios_metales_anual.csv"))

    # Resumen en pantalla para revisar que los valores tengan sentido
    print("\nPromedio anual:")
    for f in anual:
        nota = "" if f["meses_con_dato"] == 12 else f"  (año en curso: {f['meses_con_dato']} meses)"
        print(f"  {f['anio']}  {f['metal']:<6} {f['precio_promedio']:>10.2f} {f['unidad']}{nota}")


if __name__ == "__main__":
    main()