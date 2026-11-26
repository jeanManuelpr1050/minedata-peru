# -*- coding: utf-8 -*-
"""
MineData Perú - Integración de fuentes y carga en la base de datos SQLite.

Une las tres fuentes del proyecto en datos/minedata.db:
  - Ejecución del canon (Rubro 18) del MEF: datos/procesados/ejecucion_canon_AAAA.csv
  - Precios de metales de la API del BCRP: datos/procesados/precios_metales_*.csv
  - Noticias obtenidas por web scraping:   datos/procesados/noticias.csv

Llaves comunes de integración:
  - Región (código UBIGEO del departamento) + año entre el MEF y las noticias.
  - Año entre el MEF y el BCRP, con un año de rezago: el canon del año t se
    compara con el precio promedio del cobre y del oro del año t-1.

La ejecución se guarda por mes y por tipo de gasto (proyectos de inversión o
actividades), para poder comparar un año en curso con el mismo periodo del
año anterior y para separar la inversión pública del gasto corriente.

Uso (desde la carpeta del proyecto, en PowerShell):
    python scripts\\cargar_bd.py
"""

import glob
import os
import sqlite3
import sys

import pandas as pd

CARPETA = os.path.join("datos", "procesados")
RUTA_BD = os.path.join("datos", "minedata.db")

# Dimensión de regiones: código UBIGEO de departamento y nombre con tilde
REGIONES = pd.DataFrame([
    {"ubigeo": "02", "region_mef": "ANCASH", "region": "Áncash"},
    {"ubigeo": "03", "region_mef": "APURIMAC", "region": "Apurímac"},
    {"ubigeo": "04", "region_mef": "AREQUIPA", "region": "Arequipa"},
    {"ubigeo": "06", "region_mef": "CAJAMARCA", "region": "Cajamarca"},
    {"ubigeo": "18", "region_mef": "MOQUEGUA", "region": "Moquegua"},
])

# Nombres con los que se clasifica el tipo de gasto en el dashboard
TIPO_INVERSION = "Proyectos de inversión"
TIPO_ACTIVIDAD = "Actividades (gasto corriente)"


def clasificar_tipo(valor: str) -> str:
    """El MEF marca cada gasto como PROYECTO (inversión) o ACTIVIDAD (operación y mantenimiento)."""
    texto = str(valor).upper()
    if "PROYECTO" in texto or "INVERSION" in texto or "INVERSIÓN" in texto:
        return TIPO_INVERSION
    return TIPO_ACTIVIDAD


def cargar_ejecucion() -> pd.DataFrame:
    """Lee los CSV del MEF y los agrupa por año, mes, unidad ejecutora y tipo de gasto."""
    todos = sorted(glob.glob(os.path.join(CARPETA, "ejecucion_canon_*.csv")))
    # Los archivos _PARCIAL vienen de descargas incompletas: no se mezclan con los completos
    parciales = [a for a in todos if "PARCIAL" in a.upper()]
    archivos = [a for a in todos if a not in parciales]
    for a in parciales:
        print(f"Aviso: se omite {os.path.basename(a)} (descarga incompleta). Vuelve a procesar ese año.")
    if not archivos:
        sys.exit("ERROR: no hay archivos ejecucion_canon_AAAA.csv. Ejecuta primero extraer_mef.py")
    print("Archivos del MEF encontrados:", ", ".join(os.path.basename(a) for a in archivos))

    datos = pd.concat([pd.read_csv(a, dtype=str) for a in archivos], ignore_index=True)
    for columna in ["MONTO_PIM", "MONTO_DEVENGADO"]:
        datos[columna] = pd.to_numeric(datos[columna], errors="coerce").fillna(0)
    # Si alguna fila no trae el tipo de gasto, se marca como sin dato (no se pierde la fila)
    datos["TIPO_ACT_PROY_NOMBRE"] = datos["TIPO_ACT_PROY_NOMBRE"].fillna("SIN DATO")

    llaves = ["ANO_EJE", "MES_EJE", "NIVEL_GOBIERNO_NOMBRE", "DEPARTAMENTO_EJECUTORA_NOMBRE",
              "PROVINCIA_EJECUTORA_NOMBRE", "DISTRITO_EJECUTORA_NOMBRE", "EJECUTORA_NOMBRE",
              "TIPO_ACT_PROY_NOMBRE"]
    mensual = datos.groupby(llaves, as_index=False, dropna=False)[["MONTO_PIM", "MONTO_DEVENGADO"]].sum()

    mensual = mensual.rename(columns={
        "ANO_EJE": "anio", "MES_EJE": "mes", "NIVEL_GOBIERNO_NOMBRE": "nivel_gobierno",
        "DEPARTAMENTO_EJECUTORA_NOMBRE": "region_mef", "PROVINCIA_EJECUTORA_NOMBRE": "provincia",
        "DISTRITO_EJECUTORA_NOMBRE": "distrito", "EJECUTORA_NOMBRE": "ejecutora",
        "TIPO_ACT_PROY_NOMBRE": "tipo_mef", "MONTO_PIM": "pim", "MONTO_DEVENGADO": "devengado",
    })
    mensual["anio"] = pd.to_numeric(mensual["anio"], errors="coerce").astype(int)
    mensual["mes"] = pd.to_numeric(mensual["mes"], errors="coerce").fillna(0).astype(int)
    # Clasificación simple para el filtro del dashboard: inversión o gasto corriente
    mensual["tipo_gasto"] = mensual["tipo_mef"].map(clasificar_tipo)
    # Integración con la dimensión de regiones mediante el nombre normalizado del MEF
    mensual = mensual.merge(REGIONES[["ubigeo", "region_mef"]], on="region_mef", how="inner")
    return mensual.drop(columns="region_mef")


def calcular_cortes(ejecucion: pd.DataFrame) -> pd.DataFrame:
    """Para cada año, último mes con datos; si es menor a 12, el año está en curso."""
    cortes = ejecucion.groupby("anio", as_index=False)["mes"].max().rename(columns={"mes": "ultimo_mes"})
    cortes["completo"] = (cortes["ultimo_mes"] >= 12).astype(int)
    return cortes


def cargar_precios() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Lee los precios mensuales y anuales descargados del BCRP."""
    mensual = pd.read_csv(os.path.join(CARPETA, "precios_metales_mensual.csv"))
    anual = pd.read_csv(os.path.join(CARPETA, "precios_metales_anual.csv"))
    return mensual, anual


def cargar_noticias() -> pd.DataFrame:
    """Lee las noticias del scraping y les asigna el código UBIGEO de su región."""
    ruta = os.path.join(CARPETA, "noticias.csv")
    if not os.path.exists(ruta):
        print("Aviso: no hay noticias.csv; la tabla de noticias quedará vacía.")
        return pd.DataFrame(columns=["fecha", "titular", "url", "medio", "region", "ubigeo"])
    noticias = pd.read_csv(ruta)
    noticias = noticias.merge(REGIONES[["ubigeo", "region"]], on="region", how="left")
    return noticias


def precio_rezagado(precios_anuales: pd.DataFrame, metal: str, columna: str) -> pd.DataFrame:
    """Devuelve el precio promedio de un metal corrido un año: al año t le toca el precio de t-1."""
    tabla = precios_anuales[precios_anuales["metal"] == metal][["anio", "precio_promedio"]].copy()
    tabla["anio"] = tabla["anio"] + 1
    return tabla.rename(columns={"precio_promedio": columna})


def construir_resumen(ejecucion: pd.DataFrame, precios_anuales: pd.DataFrame) -> pd.DataFrame:
    """Une MEF y BCRP: totales por región y año, con el precio del cobre y del oro del año anterior."""
    resumen = ejecucion.groupby(["anio", "ubigeo"], as_index=False)[["pim", "devengado"]].sum()
    # Monto destinado solo a proyectos de inversión (para responder la pregunta problema)
    inversion = (ejecucion[ejecucion["tipo_gasto"] == TIPO_INVERSION]
                 .groupby(["anio", "ubigeo"], as_index=False)[["pim", "devengado"]].sum()
                 .rename(columns={"pim": "pim_inversion", "devengado": "devengado_inversion"}))
    resumen = resumen.merge(inversion, on=["anio", "ubigeo"], how="left").fillna(
        {"pim_inversion": 0, "devengado_inversion": 0})
    resumen["sin_ejecutar"] = resumen["pim"] - resumen["devengado"]
    resumen["pct_ejecucion"] = (resumen["devengado"] / resumen["pim"] * 100).round(2)

    # Rezago de un año para los dos metales de la pregunta problema
    resumen = resumen.merge(precio_rezagado(precios_anuales, "Cobre", "cobre_anio_anterior"), on="anio", how="left")
    resumen = resumen.merge(precio_rezagado(precios_anuales, "Oro", "oro_anio_anterior"), on="anio", how="left")
    return resumen


def main():
    ejecucion = cargar_ejecucion()
    cortes = calcular_cortes(ejecucion)
    precios_mensual, precios_anual = cargar_precios()
    noticias = cargar_noticias()
    resumen = construir_resumen(ejecucion, precios_anual)

    # Se recrea la base desde cero en cada ejecución
    if os.path.exists(RUTA_BD):
        os.remove(RUTA_BD)
    with sqlite3.connect(RUTA_BD) as conexion:
        REGIONES.to_sql("dim_region", conexion, index=False)
        ejecucion.to_sql("fact_ejecucion", conexion, index=False)
        cortes.to_sql("cortes_anio", conexion, index=False)
        precios_mensual.to_sql("fact_precios_mensual", conexion, index=False)
        precios_anual.to_sql("fact_precios_anual", conexion, index=False)
        noticias.to_sql("noticias", conexion, index=False)
        resumen.to_sql("resumen_region_anio", conexion, index=False)
        # Índices para que el dashboard consulte rápido
        conexion.execute("CREATE INDEX idx_ejec ON fact_ejecucion (anio, mes, ubigeo)")
        conexion.execute("CREATE INDEX idx_resumen ON resumen_region_anio (anio, ubigeo)")

    print(f"\nBase de datos creada: {RUTA_BD}")
    print(f"  fact_ejecucion:        {len(ejecucion):,} filas")
    print(f"  fact_precios_mensual:  {len(precios_mensual):,} filas")
    print(f"  noticias:              {len(noticias):,} filas")

    metales = sorted(precios_anual["metal"].unique())
    print(f"\nMetales con precio del BCRP: {', '.join(metales)}")
    if "Oro" not in metales:
        print("ATENCIÓN: no hay precios del oro. Vuelve a ejecutar scripts\\extraer_bcrp.py")

    print("\nCobertura por año:")
    for _, c in cortes.iterrows():
        estado = "completo" if c["completo"] else f"EN CURSO (datos hasta el mes {c['ultimo_mes']})"
        print(f"  {c['anio']}: {estado}")

    # Revisión del tipo de gasto: muestra los valores que trae el MEF y cómo se clasificaron
    print("\nTipos de gasto encontrados en el MEF (todos los años, millones de soles):")
    tipos = ejecucion.groupby(["tipo_mef", "tipo_gasto"], as_index=False)[["pim", "devengado"]].sum()
    for _, t in tipos.iterrows():
        print(f"  {t['tipo_mef']:<25} -> {t['tipo_gasto']:<30} PIM {t['pim'] / 1e6:>10.1f}")

    print("\nResumen por región y año (millones de soles):")
    vista = resumen.merge(REGIONES[["ubigeo", "region"]], on="ubigeo")
    for _, f in vista.sort_values(["anio", "region"]).iterrows():
        print(f"  {f['anio']}  {f['region']:<10} PIM {f['pim'] / 1e6:>9.1f}  "
              f"devengado {f['devengado'] / 1e6:>9.1f}  ejecución {f['pct_ejecucion']:>6.1f} %  "
              f"inversión {f['pim_inversion'] / 1e6:>9.1f}")


if __name__ == "__main__":
    main()