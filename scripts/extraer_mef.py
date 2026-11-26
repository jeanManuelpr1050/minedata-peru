# -*- coding: utf-8 -*-
"""
MineData Perú - Extracción de la ejecución del canon (Rubro 18) desde Datos Abiertos del MEF.

El CSV anual del MEF pesa varios GB porque trae TODO el gasto del Estado.
Este script lo lee mientras se descarga (en streaming), fila por fila, y solo
conserva las filas del Rubro 18 de las 5 regiones del proyecto. Nunca guarda
el archivo grande en el disco: al final queda un CSV pequeño y ya agregado.

Si la conexión con el servidor se corta, el script se reconecta y continúa
desde el byte exacto donde quedó (no empieza de nuevo). Si aun así no logra
terminar, guarda lo que alcanzó a procesar y avisa que el resultado es parcial.

Uso (desde la carpeta del proyecto, en PowerShell):
    python scripts\\extraer_mef.py 2024
    python scripts\\extraer_mef.py 2025 --url "https://fs.datosabiertos.mef.gob.pe/datastorefiles/2025-Gasto-Mensual.csv"
    python scripts\\extraer_mef.py 2024 --archivo "C:\\ruta\\2024-Gasto.csv"   (si ya lo descargaste)
"""

import argparse
import csv
import os
import sys
import time
import unicodedata

import requests

# Permite leer campos muy largos (algunos nombres de proyectos son enormes)
csv.field_size_limit(10_000_000)

# URL base del servidor de archivos de Datos Abiertos del MEF
URL_BASE = "https://fs.datosabiertos.mef.gob.pe/datastorefiles/"

# Regiones del proyecto, escritas como aparecen en el CSV del MEF (sin tildes)
REGIONES = {"ANCASH", "AREQUIPA", "MOQUEGUA", "CAJAMARCA", "APURIMAC"}

# Código del Rubro 18: Canon y sobrecanon, regalías, renta de aduanas y participaciones
RUBRO_CANON = "18"

# Nivel de gobierno que se descarta: E = gobierno nacional (solo interesan regiones y municipios)
NIVEL_EXCLUIDO = "E"

# Reintentos si se corta la conexión
MAX_REINTENTOS = 15
ESPERA_REINTENTO = 10  # segundos

# Columnas que se usan para agrupar el resultado
LLAVES = [
    "ANO_EJE",
    "MES_EJE",
    "NIVEL_GOBIERNO_NOMBRE",
    "DEPARTAMENTO_EJECUTORA_NOMBRE",
    "PROVINCIA_EJECUTORA_NOMBRE",
    "DISTRITO_EJECUTORA_NOMBRE",
    "EJECUTORA_NOMBRE",
    "TIPO_ACT_PROY_NOMBRE",
]

# Columnas de montos que se suman
MONTOS = ["MONTO_PIA", "MONTO_PIM", "MONTO_CERTIFICADO", "MONTO_DEVENGADO", "MONTO_GIRADO"]


def nombre_archivo_por_defecto(anio: int) -> str:
    """Devuelve el nombre del CSV del MEF según el año (2025 en adelante viene como 'Mensual')."""
    if anio >= 2025:
        return f"{anio}-Gasto-Mensual.csv"
    return f"{anio}-Gasto.csv"


class LectorRemoto:
    """
    Entrega el CSV remoto línea por línea y se reconecta si la descarga se corta.

    Lleva la cuenta de los bytes ya entregados; al reconectar pide al servidor
    solo el resto del archivo (cabecera HTTP Range), así el lector CSV no nota
    el corte y no se repite ni se pierde ninguna fila.
    """

    def __init__(self, url: str):
        self.url = url
        self.bytes_entregados = 0
        self.completo = False
        self.sesion = requests.Session()
        # identity: se pide el archivo sin comprimir para que los bytes coincidan al reanudar
        self.sesion.headers.update({"User-Agent": "MineDataPeru/1.0 (proyecto academico INTEP)",
                                    "Accept-Encoding": "identity"})

    def _abrir(self):
        """Abre la conexión desde el byte donde se quedó la lectura."""
        cabeceras = {}
        if self.bytes_entregados > 0:
            cabeceras["Range"] = f"bytes={self.bytes_entregados}-"
        respuesta = self.sesion.get(self.url, stream=True, timeout=120, headers=cabeceras)
        respuesta.raise_for_status()
        if self.bytes_entregados > 0 and respuesta.status_code != 206:
            raise RuntimeError("El servidor no permite reanudar la descarga (no responde a Range).")
        return respuesta

    def __iter__(self):
        reintentos = 0
        while True:
            try:
                respuesta = self._abrir()
                pendiente = b""
                for bloque in respuesta.iter_content(chunk_size=1024 * 1024):
                    pendiente += bloque
                    # Se entregan solo líneas completas; el resto espera al siguiente bloque
                    *lineas, pendiente = pendiente.split(b"\n")
                    for linea in lineas:
                        self.bytes_entregados += len(linea) + 1
                        yield (linea + b"\n").decode("utf-8", errors="replace")
                    reintentos = 0  # la conexión avanza bien: se reinicia el contador
                # Última línea del archivo (si no termina en salto de línea)
                if pendiente:
                    self.bytes_entregados += len(pendiente)
                    yield pendiente.decode("utf-8", errors="replace")
                self.completo = True
                return
            except (requests.RequestException, ConnectionError, OSError) as error:
                reintentos += 1
                if reintentos > MAX_REINTENTOS:
                    print(f"\nNo se pudo reconectar después de {MAX_REINTENTOS} intentos: {error}")
                    return
                gb = self.bytes_entregados / 1e9
                print(f"  Conexión cortada en {gb:.2f} GB ({type(error).__name__}). "
                      f"Reintento {reintentos}/{MAX_REINTENTOS} en {ESPERA_REINTENTO} s...")
                time.sleep(ESPERA_REINTENTO)


def normalizar(texto: str) -> str:
    """Pasa a mayúsculas y quita tildes, para que 'Áncash' y 'ANCASH' coincidan."""
    sin_tildes = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return sin_tildes.strip().upper()


def a_numero(valor: str) -> float:
    """Convierte un monto del CSV a número; si viene vacío o mal formado, devuelve 0."""
    try:
        return float(valor) if valor else 0.0
    except ValueError:
        return 0.0


def guardar(acumulado: dict, anio: int, carpeta_salida: str, parcial: bool) -> str:
    """Escribe el resultado agregado en un CSV pequeño."""
    os.makedirs(carpeta_salida, exist_ok=True)
    sufijo = "_PARCIAL" if parcial else ""
    ruta_salida = os.path.join(carpeta_salida, f"ejecucion_canon_{anio}{sufijo}.csv")
    with open(ruta_salida, "w", encoding="utf-8", newline="") as salida:
        escritor = csv.writer(salida)
        escritor.writerow(LLAVES + MONTOS)
        for llave, sumas in sorted(acumulado.items()):
            escritor.writerow(list(llave) + [round(s, 2) for s in sumas])
    return ruta_salida


def procesar(anio: int, url: str | None, archivo: str | None, carpeta_salida: str) -> str:
    """Lee el CSV del MEF, filtra el Rubro 18 de las 5 regiones y guarda el resultado agregado."""
    remoto = None
    if archivo:
        fuente = open(archivo, "r", encoding="utf-8", errors="replace", newline="")
    else:
        remoto = LectorRemoto(url)
        fuente = remoto
    lector = csv.reader(fuente)

    # La primera fila trae los nombres de las columnas
    encabezado = next(lector)
    posicion = {nombre: i for i, nombre in enumerate(encabezado)}
    faltantes = [c for c in LLAVES + MONTOS + ["RUBRO", "NIVEL_GOBIERNO"] if c not in posicion]
    if faltantes:
        sys.exit(f"ERROR: el archivo no tiene estas columnas esperadas: {faltantes}")

    i_rubro = posicion["RUBRO"]
    i_nivel = posicion["NIVEL_GOBIERNO"]
    i_depto = posicion["DEPARTAMENTO_EJECUTORA_NOMBRE"]
    i_llaves = [posicion[c] for c in LLAVES]
    i_montos = [posicion[c] for c in MONTOS]

    # Diccionario de acumulados: llave de agrupación -> lista de sumas de montos
    acumulado: dict[tuple, list[float]] = {}
    total_filas = 0
    filas_utiles = 0
    inicio = time.time()

    try:
        for fila in lector:
            total_filas += 1

            # Muestra el avance cada millón de filas
            if total_filas % 1_000_000 == 0:
                minutos = (time.time() - inicio) / 60
                print(f"  {total_filas:,} filas leídas | {filas_utiles:,} útiles | {minutos:.1f} min")

            # Se ignoran filas incompletas
            if len(fila) < len(encabezado):
                continue

            # Filtros: Rubro 18, nivel regional o local y una de las 5 regiones
            if fila[i_rubro] != RUBRO_CANON:
                continue
            if fila[i_nivel] == NIVEL_EXCLUIDO:
                continue
            depto = normalizar(fila[i_depto])
            if depto not in REGIONES:
                continue
            fila[i_depto] = depto

            filas_utiles += 1
            llave = tuple(fila[i] for i in i_llaves)
            sumas = acumulado.setdefault(llave, [0.0] * len(MONTOS))
            for k, i in enumerate(i_montos):
                sumas[k] += a_numero(fila[i])
    except (KeyboardInterrupt, csv.Error, ValueError) as error:
        # Cualquier corte inesperado: se guarda lo avanzado en vez de perderlo
        print(f"\nLectura interrumpida ({type(error).__name__}). Se guarda lo procesado hasta ahora.")

    if archivo:
        fuente.close()

    parcial = (remoto is not None and not remoto.completo)
    ruta_salida = guardar(acumulado, anio, carpeta_salida, parcial)

    # Resumen por región para revisar que las cifras tengan sentido
    print("\nResumen por región (millones de soles):")
    print(f"{'Región':<12}{'PIM':>12}{'Devengado':>12}{'% ejec.':>10}")
    for region in sorted(REGIONES):
        pim = sum(s[1] for k, s in acumulado.items() if k[3] == region)
        dev = sum(s[3] for k, s in acumulado.items() if k[3] == region)
        porcentaje = (dev / pim * 100) if pim else 0
        print(f"{region:<12}{pim / 1e6:>12.1f}{dev / 1e6:>12.1f}{porcentaje:>9.1f}%")

    # Cuántos meses distintos aparecen (ayuda a revisar si el PIM viene repetido por mes)
    meses = sorted({k[1] for k in acumulado}, key=lambda m: int(m) if m.isdigit() else 0)
    print(f"\nMeses presentes en los datos: {', '.join(meses) if meses else 'ninguno'}")

    minutos = (time.time() - inicio) / 60
    print(f"\nListo: {total_filas:,} filas leídas, {filas_utiles:,} útiles, {minutos:.1f} minutos.")
    if parcial:
        print("ATENCIÓN: la descarga no terminó completa; el resultado es PARCIAL.")
    print(f"Archivo guardado en: {ruta_salida}")
    return ruta_salida


def main():
    parser = argparse.ArgumentParser(description="Filtra el Rubro 18 del CSV de gasto del MEF.")
    parser.add_argument("anio", type=int, help="Año a procesar, por ejemplo 2024")
    parser.add_argument("--url", help="URL del CSV (si no se da, se arma con el año)")
    parser.add_argument("--archivo", help="Ruta a un CSV ya descargado (en vez de descargar)")
    parser.add_argument("--salida", default=os.path.join("datos", "procesados"),
                        help="Carpeta donde se guarda el resultado")
    args = parser.parse_args()

    url = None
    if not args.archivo:
        url = args.url or URL_BASE + nombre_archivo_por_defecto(args.anio)
        print(f"Leyendo en streaming: {url}")
        print("Esto puede tardar bastante: el archivo pesa varios GB. No cierres la ventana.\n")

    procesar(args.anio, url, args.archivo, args.salida)


if __name__ == "__main__":
    main()