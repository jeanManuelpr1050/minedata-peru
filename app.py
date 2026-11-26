# -*- coding: utf-8 -*-
"""
MineData Perú - Dashboard interactivo en Streamlit.

Pregunta problema: ¿en qué medida el aumento del precio del cobre y del oro, y
del canon recibido, se traduce en más inversión pública ejecutada en las
principales regiones mineras del Perú?

Integra la ejecución del canon (MEF), los precios del cobre y del oro (API del
BCRP) y noticias mineras (web scraping) de 5 regiones, leídos desde la base
SQLite datos/minedata.db.

Si el año elegido está en curso (por ejemplo 2026 con datos hasta octubre),
se compara con el MISMO PERIODO del año anterior, no con el año completo.

Uso (desde la carpeta del proyecto, en PowerShell):
    streamlit run app.py
"""

import os
import sqlite3
from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

RUTA_BD = os.path.join("datos", "minedata.db")
META_EJECUCION = 70.0  # Meta anual de ejecución propuesta por el grupo (no es oficial del MEF)
MESES = ["", "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
TIPO_INVERSION = "Proyectos de inversión"  # Debe coincidir con cargar_bd.py

# Paleta oficial del proyecto (Parte D del taller)
FONDO, TARJETA, TEXTO, TEXTO2 = "#F4F2ED", "#FFFFFF", "#1D2731", "#5B6672"
AZUL, COBRE, GRIS, GRIS_CLARO, ROJO = "#1F5F8B", "#C96F1A", "#8A939C", "#E3E6EA", "#B3261E"
AZUL_CLARO = "#B7CCDD"  # Azul suave para el presupuesto (PIM) detrás de lo ejecutado

st.set_page_config(page_title="MineData Perú", page_icon="⛏️", layout="wide")

# Estilos: fondo cálido, tarjetas blancas y KPIs grandes
st.markdown(f"""
<style>
  .stApp {{ background-color: {FONDO}; }}
  .tarjeta {{ background:{TARJETA}; border:1px solid {GRIS_CLARO}; border-radius:10px; padding:16px 20px; }}
  .kpi-nombre {{ font-size:13px; font-weight:600; color:{TEXTO2}; text-transform:uppercase; letter-spacing:.5px; }}
  .kpi-valor {{ font-size:38px; font-weight:700; color:{TEXTO}; line-height:1.15; }}
  .kpi-var {{ font-size:14px; color:{TEXTO2}; }}
  .kpi-estado {{ font-size:13px; font-weight:600; margin-top:4px; }}
  .r-valor {{ font-size:32px; font-weight:700; line-height:1.15; }}
  .resumen {{ background:{TARJETA}; border-left:5px solid {COBRE}; border-radius:8px; padding:14px 18px; font-size:16px; color:{TEXTO}; }}
  .respuesta {{ background:{TARJETA}; border-left:5px solid {AZUL}; border-radius:8px; padding:14px 18px; font-size:16px; color:{TEXTO}; line-height:1.55; }}
  .pregunta {{ font-size:17px; font-style:italic; color:{TEXTO}; margin-bottom:10px; }}
  .aviso {{ background:#FFF6EE; border:1px solid {COBRE}; border-radius:8px; padding:10px 14px; font-size:14px; color:{TEXTO}; }}
  .pie {{ font-size:12px; color:{TEXTO2}; }}
</style>
""", unsafe_allow_html=True)


# ---------- Carga de datos ----------
@st.cache_data
def leer_tablas():
    """Lee las tablas de la base SQLite una sola vez (Streamlit las guarda en caché)."""
    with sqlite3.connect(RUTA_BD) as conexion:
        regiones = pd.read_sql("SELECT ubigeo, region FROM dim_region", conexion)
        ejecucion = pd.read_sql("SELECT * FROM fact_ejecucion", conexion)
        cortes = pd.read_sql("SELECT * FROM cortes_anio", conexion)
        precios = pd.read_sql("SELECT * FROM fact_precios_anual", conexion)
        noticias = pd.read_sql("SELECT * FROM noticias", conexion)
    ejecucion = ejecucion.merge(regiones, on="ubigeo")
    return regiones, ejecucion, cortes, precios, noticias


if not os.path.exists(RUTA_BD):
    st.error("No se encontró datos/minedata.db. Ejecuta primero: python scripts\\cargar_bd.py")
    st.stop()

regiones, ejecucion, cortes, precios, noticias = leer_tablas()
ultimo_mes = dict(zip(cortes["anio"], cortes["ultimo_mes"]))
anios_completos = sorted(cortes.loc[cortes["completo"] == 1, "anio"])


# ---------- Utilidades de formato ----------
def millones(valor: float) -> str:
    """Formatea soles en millones con espacio de miles y coma decimal: S/ 1 234,5 M."""
    texto = f"{valor / 1e6:,.1f}".replace(",", " ").replace(".", ",")
    return f"S/ {texto} M"


def porcentaje(valor: float) -> str:
    """Formatea un porcentaje con coma decimal."""
    return f"{valor:.1f} %".replace(".", ",")


def puntos(valor: float) -> str:
    """Formatea una diferencia en puntos porcentuales con coma decimal."""
    return f"{abs(valor):.1f} pts".replace(".", ",")


def coma(valor: float, decimales: int = 2) -> str:
    """Número con coma decimal (por ejemplo una correlación: 0,91)."""
    return f"{valor:.{decimales}f}".replace(".", ",")


def flecha(variacion: float) -> str:
    """Devuelve ▲ o ▼ según el signo de la variación."""
    return "▲" if variacion >= 0 else "▼"


def totales(datos: pd.DataFrame) -> dict:
    """Calcula PIM, devengado, saldo sin ejecutar y % de ejecución de un conjunto de filas."""
    pim, dev = datos["pim"].sum(), datos["devengado"].sum()
    return {"pim": pim, "dev": dev, "sin": pim - dev, "pct": (dev / pim * 100) if pim else 0.0}


def por_region(datos: pd.DataFrame) -> pd.DataFrame:
    """Totales y % de ejecución por región."""
    tabla = datos.groupby("region", as_index=False)[["pim", "devengado"]].sum()
    tabla["sin"] = tabla["pim"] - tabla["devengado"]
    tabla["pct"] = (tabla["devengado"] / tabla["pim"] * 100).where(tabla["pim"] > 0, 0)
    return tabla


def correlacion(a: pd.Series, b: pd.Series):
    """Correlación de Pearson; devuelve None si hay menos de 3 años o si no se puede calcular."""
    validos = pd.concat([a, b], axis=1).dropna()
    if len(validos) < 3:
        return None
    r = validos.iloc[:, 0].corr(validos.iloc[:, 1])
    return None if pd.isna(r) else float(r)


def fuerza(r) -> str:
    """Traduce el valor de r a palabras."""
    if r is None:
        return "sin datos suficientes"
    nivel = "fuerte" if abs(r) >= 0.7 else "moderada" if abs(r) >= 0.4 else "débil"
    return f"{nivel} e inversa" if r < 0 and abs(r) >= 0.4 else nivel


def texto_r(r) -> str:
    """Muestra r con coma decimal o un guion si no hay dato."""
    return "—" if r is None else coma(r)


def separar_etiquetas(valores: list, minimo: float) -> list:
    """Ajusta la altura de las etiquetas al final de las líneas para que no se encimen."""
    orden = sorted(range(len(valores)), key=lambda i: valores[i])
    posiciones = list(valores)
    for k in range(1, len(orden)):
        actual, previo = orden[k], orden[k - 1]
        if posiciones[actual] - posiciones[previo] < minimo:
            posiciones[actual] = posiciones[previo] + minimo
    return posiciones


# ---------- Filtros dinámicos (barra lateral) ----------
st.sidebar.header("Filtros")
anios = sorted(ejecucion["anio"].unique())
etiquetas_anio = {a: (f"{a} (en curso, hasta {MESES[ultimo_mes[a]]})" if ultimo_mes.get(a, 12) < 12 else str(a))
                  for a in anios}
anio = st.sidebar.selectbox("Año", anios, index=len(anios) - 1, format_func=lambda a: etiquetas_anio[a])
nombres_regiones = sorted(regiones["region"])
elegidas = st.sidebar.multiselect("Regiones", nombres_regiones, default=nombres_regiones)
nivel = st.sidebar.radio("Nivel de gobierno", ["Ambos", "Gobiernos regionales", "Gobiernos locales"])

# El filtro de tipo de gasto solo aparece si la base ya se cargó con la versión nueva de cargar_bd.py
tiene_tipo = "tipo_gasto" in ejecucion.columns
if tiene_tipo:
    tipo = st.sidebar.radio("Tipo de gasto", ["Todo el Rubro 18", "Solo proyectos de inversión"],
                            help="Proyectos de inversión = obras y proyectos. Actividades = operación, "
                                 "mantenimiento y gasto corriente.")
else:
    tipo = "Todo el Rubro 18"
    st.sidebar.warning("Vuelve a ejecutar scripts\\cargar_bd.py para activar el filtro de tipo de gasto.")
st.sidebar.caption(f"Meta anual de ejecución: {META_EJECUCION:.0f} % (propuesta por el grupo, no oficial).")

if not elegidas:
    st.warning("Selecciona al menos una región en la barra lateral.")
    st.stop()

datos = ejecucion[ejecucion["region"].isin(elegidas)]
if nivel == "Gobiernos regionales":
    datos = datos[datos["nivel_gobierno"].str.contains("REGIONAL", case=False)]
elif nivel == "Gobiernos locales":
    datos = datos[datos["nivel_gobierno"].str.contains("LOCAL", case=False)]
if tipo == "Solo proyectos de inversión":
    datos = datos[datos["tipo_gasto"] == TIPO_INVERSION]

if datos.empty:
    st.warning("No hay datos con esta combinación de filtros.")
    st.stop()

# Año en curso: se compara con el mismo periodo (enero a mes de corte) del año anterior
mes_corte = int(ultimo_mes.get(anio, 12))
en_curso = mes_corte < 12
actual = datos[datos["anio"] == anio]
anterior = datos[(datos["anio"] == anio - 1) & (datos["mes"] <= mes_corte)]
t_act, t_ant = totales(actual), totales(anterior)
hay_anterior = t_ant["pim"] > 0
periodo = f"enero–{MESES[mes_corte]}" if en_curso else "año completo"
ref_ant = f"ene–{MESES[mes_corte][:3]} {anio - 1}" if en_curso else str(anio - 1)

# ---------- Serie anual (base de la respuesta a la pregunta problema) ----------
anual = datos.groupby("anio", as_index=False)[["pim", "devengado"]].sum().sort_values("anio")
anual["pct"] = (anual["devengado"] / anual["pim"] * 100).where(anual["pim"] > 0, 0)
anual["completo"] = anual["anio"].isin(anios_completos)
for metal, columna in [("Cobre", "cobre"), ("Oro", "oro")]:
    # Rezago de un año: el canon del año t se compara con el precio del metal en t-1
    precio = precios[precios["metal"] == metal][["anio", "precio_promedio"]].copy()
    precio["anio"] = precio["anio"] + 1
    anual = anual.merge(precio.rename(columns={"precio_promedio": columna}), on="anio", how="left")
completos = anual[anual["completo"]].reset_index(drop=True)
hay_oro = "oro" in completos and completos["oro"].notna().any()

r_cobre = correlacion(completos["cobre"], completos["pim"])
r_oro = correlacion(completos["oro"], completos["pim"]) if hay_oro else None
r_dev = correlacion(completos["pim"], completos["devengado"])
r_pct = correlacion(completos["pim"], completos["pct"])

# ---------- Encabezado ----------
st.markdown(f"<h1 style='color:{TEXTO};margin-bottom:0'>MineData Perú · ¿Se convierte el canon minero en obras?</h1>",
            unsafe_allow_html=True)
st.markdown(f"<p style='color:{TEXTO2}'>{len(elegidas)} regiones · Año {anio} ({periodo}) · {nivel} · {tipo} · "
            f"Ejecución de recursos del Rubro 18 (canon, sobrecanon, regalías)</p>", unsafe_allow_html=True)
if en_curso:
    st.markdown(f"""<div class="aviso"><b>Año en curso:</b> los datos de {anio} llegan hasta {MESES[mes_corte]}.
      Para que la comparación sea justa, todas las cifras se comparan con el mismo periodo de {anio - 1}
      (enero–{MESES[mes_corte]}), no con el año completo. Las regiones suelen ejecutar gran parte del gasto en diciembre.</div>""",
                unsafe_allow_html=True)
    st.write("")

# ---------- KPIs ----------
c1, c2, c3 = st.columns(3)
with c1:
    var = (t_act["pim"] / t_ant["pim"] - 1) * 100 if hay_anterior else 0
    texto_var = f"{flecha(var)} {porcentaje(abs(var))} frente a {ref_ant}" if hay_anterior else "Sin periodo anterior para comparar"
    st.markdown(f"""<div class="tarjeta"><div class="kpi-nombre">Recursos de canon disponibles (PIM)</div>
      <div class="kpi-valor">{millones(t_act['pim'])}</div><div class="kpi-var">{texto_var}</div>
      <div class="kpi-estado" style="color:{TEXTO2}">Presupuesto del Rubro 18 ({periodo})</div></div>""",
                unsafe_allow_html=True)
with c2:
    dif = t_act["pct"] - t_ant["pct"]
    if en_curso:
        # En un año en curso el estado se mide contra el ritmo del año anterior, no contra la meta anual
        mejor = hay_anterior and dif >= 0
        color = AZUL if mejor else ROJO
        estado = (f"✓ Mejor ritmo que {ref_ant}" if mejor else f"▼ Ritmo menor que {ref_ant}") if hay_anterior else "Sin referencia"
        detalle = f"Meta anual {META_EJECUCION:.0f} % (se evalúa al cierre)"
    else:
        cumple = t_act["pct"] >= META_EJECUCION
        color = AZUL if cumple else ROJO
        estado = "✓ Cumple la meta" if cumple else "▼ Bajo la meta"
        detalle = f"Meta {META_EJECUCION:.0f} %"
    texto_var = f"{flecha(dif)} {puntos(dif)} frente a {ref_ant}" if hay_anterior else "Sin periodo anterior"
    st.markdown(f"""<div class="tarjeta" style="border-left:5px solid {color}"><div class="kpi-nombre">Ejecución del canon</div>
      <div class="kpi-valor">{porcentaje(t_act['pct'])}</div><div class="kpi-var">{texto_var} · {detalle}</div>
      <div class="kpi-estado" style="color:{color}">{estado} (devengado ÷ PIM)</div></div>""", unsafe_allow_html=True)
with c3:
    dif = t_act["sin"] - t_ant["sin"]
    texto_var = f"{flecha(dif)} {millones(abs(dif))} frente a {ref_ant}" if hay_anterior else "Sin periodo anterior"
    st.markdown(f"""<div class="tarjeta" style="border-left:5px solid {COBRE}"><div class="kpi-nombre">Dinero sin ejecutar</div>
      <div class="kpi-valor" style="color:{COBRE}">{millones(t_act['sin'])}</div><div class="kpi-var">{texto_var}</div>
      <div class="kpi-estado" style="color:{TEXTO2}">PIM − devengado: dinero disponible que no se gastó</div></div>""",
                unsafe_allow_html=True)

# ---------- Resumen ejecutivo generado con los datos ----------
reg_act = por_region(actual)
reg_ant = por_region(anterior)[["region", "pct"]].rename(columns={"pct": "pct_ant"})
reg_act = reg_act.merge(reg_ant, on="region", how="left")
peor = reg_act.sort_values("pct").iloc[0] if not reg_act.empty else None
mayor_saldo = reg_act.sort_values("sin", ascending=False).iloc[0] if not reg_act.empty else None
participacion = mayor_saldo["sin"] / t_act["sin"] * 100 if (mayor_saldo is not None and t_act["sin"]) else 0

st.markdown("### Resumen ejecutivo")
if peor is not None:
    if en_curso:
        mas_lentas = int((reg_act["pct"] < reg_act["pct_ant"]).sum())
        comparacion = (f"frente al {porcentaje(t_ant['pct'])} del mismo periodo de {anio - 1}. "
                       f"<b>{mas_lentas} de {len(reg_act)}</b> regiones avanzan más lento que el año pasado a esta altura.")
        inicio = f"Entre enero y {MESES[mes_corte]} de {anio}"
    else:
        bajo_meta = int((reg_act["pct"] < META_EJECUCION).sum())
        comparacion = f"<b>{bajo_meta} de {len(reg_act)}</b> regiones quedaron bajo la meta de {META_EJECUCION:.0f} %."
        inicio = f"En {anio}"
    st.markdown(f"""<div class="resumen">{inicio}, las regiones seleccionadas tuvieron <b>{millones(t_act['pim'])}</b>
      en recursos de canon y ejecutaron el <b>{porcentaje(t_act['pct'])}</b>, dejando <b>{millones(t_act['sin'])}</b> sin gastar,
      {comparacion} La que menos ejecutó fue <b>{peor['region']}</b> ({porcentaje(peor['pct'])}) y la que más dinero
      tiene sin gastar es <b>{mayor_saldo['region']}</b>, con {millones(mayor_saldo['sin'])} ({porcentaje(participacion)} del total).</div>""",
                unsafe_allow_html=True)

st.write("")

# ---------- Respuesta a la pregunta problema ----------
primer_anio, ultimo_anio = int(min(anios)), int(max(anios))
pregunta = (f"¿En qué medida el aumento del precio del cobre y del oro, y del canon recibido, se traduce en más "
            f"inversión pública ejecutada en las principales regiones mineras del Perú entre {primer_anio} y {ultimo_anio}?")
st.markdown("### Respuesta a la pregunta problema")
st.markdown(f"<div class='pregunta'>{pregunta}</div>", unsafe_allow_html=True)

# Cuatro tarjetas con la correlación de Pearson de cada eslabón de la cadena
tarjetas_r = [
    ("Cobre (año anterior) → canon", r_cobre, "¿El precio del cobre explica cuánto canon llega?"),
    ("Oro (año anterior) → canon", r_oro, "¿El precio del oro explica cuánto canon llega?"),
    ("Canon → soles ejecutados", r_dev, "¿Más canon significa más dinero invertido?"),
    ("Canon → % de ejecución", r_pct, "¿Más canon significa gastar mejor?"),
]
columnas_r = st.columns(4)
for columna, (nombre, r, ayuda) in zip(columnas_r, tarjetas_r):
    color = AZUL if (r is not None and r >= 0.7) else (ROJO if (r is not None and r <= -0.4) else TEXTO2)
    with columna:
        st.markdown(f"""<div class="tarjeta" style="border-left:5px solid {color}"><div class="kpi-nombre">{nombre}</div>
          <div class="r-valor" style="color:{color}">r = {texto_r(r)}</div>
          <div class="kpi-estado" style="color:{color}">Relación {fuerza(r)}</div>
          <div class="kpi-var">{ayuda}</div></div>""", unsafe_allow_html=True)
st.write("")

# Texto de la respuesta, armado con los resultados (cambia si se cambian los filtros)
partes_respuesta = []
n_completos = len(completos)
if n_completos >= 3:
    p0, p1 = int(completos["anio"].iloc[0]), int(completos["anio"].iloc[-1])
    var_pim = (completos["pim"].iloc[-1] / completos["pim"].iloc[0] - 1) * 100
    var_dev = (completos["devengado"].iloc[-1] / completos["devengado"].iloc[0] - 1) * 100

    # 1) Metales -> canon
    if r_oro is not None and r_cobre is not None:
        principal, r_p, otro, r_o = ("cobre", r_cobre, "oro", r_oro) if r_cobre >= r_oro else ("oro", r_oro, "cobre", r_cobre)
        partes_respuesta.append(
            f"<b>1. Precio de los metales → canon:</b> el canon disponible sigue sobre todo al precio del <b>{principal}</b> "
            f"del año anterior (r = {coma(r_p)}, relación {fuerza(r_p)}); con el {otro} la relación es {fuerza(r_o)} "
            f"(r = {coma(r_o)}).")
    elif r_cobre is not None:
        partes_respuesta.append(f"<b>1. Precio del cobre → canon:</b> relación {fuerza(r_cobre)} (r = {coma(r_cobre)}). "
                                "No hay precios del oro en la base para compararlo.")

    # 2) Canon -> soles ejecutados (monto)
    if r_dev is not None:
        if r_dev >= 0.7:
            partes_respuesta.append(
                f"<b>2. En monto, sí se traduce:</b> los años con más canon fueron también los años con más soles "
                f"ejecutados (r = {coma(r_dev)}). Entre {p0} y {p1} los recursos crecieron {porcentaje(var_pim)} "
                f"y lo ejecutado {porcentaje(var_dev)}.")
        else:
            partes_respuesta.append(
                f"<b>2. En monto, la relación es {fuerza(r_dev)}</b> (r = {coma(r_dev)}): más canon no siempre "
                f"significó más soles ejecutados.")

    # 3) Canon -> % de ejecución (eficiencia)
    if r_pct is not None:
        pct0, pct1 = completos["pct"].iloc[0], completos["pct"].iloc[-1]
        if abs(r_pct) < 0.7:
            partes_respuesta.append(
                f"<b>3. En eficiencia, no:</b> el porcentaje de ejecución no depende de cuánto dinero llegue "
                f"(r = {coma(r_pct)}, relación {fuerza(r_pct)}). Pasó de {porcentaje(pct0)} en {p0} a "
                f"{porcentaje(pct1)} en {p1} por razones distintas al monto recibido.")
        elif r_pct > 0:
            partes_respuesta.append(f"<b>3. En eficiencia también:</b> los años con más canon tuvieron mejor ejecución "
                                    f"(r = {coma(r_pct)}).")
        else:
            partes_respuesta.append(f"<b>3. En eficiencia, al revés:</b> los años con más canon tuvieron peor ejecución "
                                    f"(r = {coma(r_pct)}): llega más dinero del que las entidades logran gastar.")

    # 4) Año en curso (si existe), comparado con el mismo periodo del año anterior
    anio_curso = max(anios)
    if ultimo_mes.get(anio_curso, 12) < 12:
        corte = int(ultimo_mes[anio_curso])
        t_c = totales(datos[datos["anio"] == anio_curso])
        t_p = totales(datos[(datos["anio"] == anio_curso - 1) & (datos["mes"] <= corte)])
        if t_p["pim"]:
            var_c = (t_c["pim"] / t_p["pim"] - 1) * 100
            ritmo = "más rápido" if t_c["pct"] >= t_p["pct"] else "más lento"
            partes_respuesta.append(
                f"<b>4. Año en curso:</b> en {anio_curso} (enero–{MESES[corte]}) hay {porcentaje(abs(var_c))} "
                f"{'más' if var_c >= 0 else 'menos'} recursos que en el mismo periodo de {anio_curso - 1}, y se ejecuta "
                f"{ritmo} ({porcentaje(t_c['pct'])} frente a {porcentaje(t_p['pct'])}).")

    # Respuesta corta en una frase
    monto_si = r_dev is not None and r_dev >= 0.7
    eficiencia_no = r_pct is not None and abs(r_pct) < 0.7
    if monto_si and eficiencia_no:
        corta = ("El precio de los metales determina cuánto canon llega, y más canon sí se traduce en más inversión "
                 "ejecutada en soles, pero no en una mejor capacidad de gasto: cada año una parte importante queda sin ejecutar.")
    elif monto_si:
        corta = "Más precio de los metales y más canon se traducen en más inversión ejecutada en soles."
    else:
        corta = "Con los filtros elegidos, más canon no se traduce de forma clara en más inversión ejecutada."
    advertencia = (f"Calculado con {n_completos} años completos ({p0}–{p1}) y los filtros de región, nivel y tipo de gasto "
                   f"elegidos (no depende del año seleccionado). Con tan pocos años es una <b>asociación estadística, "
                   f"no una prueba de causa</b>.")
    st.markdown(f"""<div class="respuesta"><b>Respuesta corta:</b> {corta}<br><br>{'<br>'.join(partes_respuesta)}
      <br><br><span style="color:{TEXTO2};font-size:13px">{advertencia}</span></div>""", unsafe_allow_html=True)
else:
    corta = "Se necesitan al menos tres años completos procesados para responder la pregunta."
    st.info(corta)

st.write("")


def estilo(figura: go.Figure, alto: int = 340, arriba: int = 10) -> go.Figure:
    """Aplica el estilo común a todos los gráficos: fondo blanco, sin leyenda lejana."""
    figura.update_layout(height=alto, plot_bgcolor=TARJETA, paper_bgcolor=TARJETA,
                         font=dict(color=TEXTO, size=13), margin=dict(l=10, r=10, t=arriba, b=10),
                         showlegend=False, separators=", ")  # coma decimal y espacio de miles
    figura.update_xaxes(gridcolor=GRIS_CLARO, zeroline=False)
    figura.update_yaxes(gridcolor=GRIS_CLARO, zeroline=False)
    return figura


# ---------- Gráfico 5: canon frente al cobre y al oro del año anterior (solo años completos) ----------
col_a, col_b = st.columns([1, 1])
with col_a:
    st.markdown("#### El canon sigue al precio de los metales con un año de rezago")
    st.caption("Índice: primer año = 100 · cobre y oro = promedio del año anterior (BCRP) · solo años completos")
    fig5 = go.Figure()
    if len(completos) >= 2 and completos["cobre"].notna().all():
        lineas = [("Canon", completos["pim"], AZUL, "solid", 4, "Recursos de canon"),
                  ("Cobre", completos["cobre"], GRIS, "solid", 3, "Cobre año anterior")]
        if hay_oro and completos["oro"].notna().all():
            lineas.append(("Oro", completos["oro"], COBRE, "dot", 3, "Oro año anterior"))
        finales = []
        for nombre, valores, color, trazo, grosor, descripcion in lineas:
            indice = valores / valores.iloc[0] * 100
            fig5.add_trace(go.Scatter(x=completos["anio"], y=indice, mode="lines+markers",
                                      line=dict(color=color, width=grosor, dash=trazo),
                                      hovertemplate=f"%{{x}}: índice %{{y:.0f}}<extra>{descripcion}</extra>"))
            finales.append((nombre, float(indice.iloc[-1]), color))
        # Etiquetas directas al final de cada línea, separadas para que no se encimen
        alturas = separar_etiquetas([f[1] for f in finales], minimo=14)
        for (nombre, valor, color), altura in zip(finales, alturas):
            fig5.add_annotation(x=completos["anio"].iloc[-1], y=altura, text=f"<b>{nombre}</b> {valor:.0f}",
                                showarrow=False, xanchor="left", xshift=8, font=dict(color=color))
        fig5.update_yaxes(rangemode="tozero")
        fig5.update_xaxes(dtick=1, range=[completos["anio"].iloc[0] - 0.3, completos["anio"].iloc[-1] + 0.9])
        st.plotly_chart(estilo(fig5), width="stretch")
    else:
        st.info("Se necesitan al menos dos años completos de datos del MEF para dibujar la tendencia. "
                "Procesa más años con extraer_mef.py y vuelve a ejecutar cargar_bd.py.")

# ---------- Gráfico 9: recursos frente a lo ejecutado en soles, por año ----------
with col_b:
    if r_dev is not None and r_dev >= 0.7:
        st.markdown("#### Más canon sí se tradujo en más soles ejecutados")
    else:
        st.markdown("#### Más canon no siempre significó más soles ejecutados")
    st.caption("Recursos disponibles (PIM, azul claro) y ejecutado (devengado, azul) por año, en millones de soles · "
               "% = ejecución")
    etiquetas_x = [f"{a}<br>(ene–{MESES[ultimo_mes[a]][:3]})" if ultimo_mes.get(a, 12) < 12 else str(a)
                   for a in anual["anio"]]
    fig9 = go.Figure()
    fig9.add_trace(go.Bar(x=etiquetas_x, y=anual["pim"] / 1e6, marker_color=AZUL_CLARO, name="Recursos (PIM)",
                          hovertemplate="%{x}: S/ %{y:,.1f} M disponibles<extra></extra>"))
    fig9.add_trace(go.Bar(x=etiquetas_x, y=anual["devengado"] / 1e6, marker_color=AZUL, name="Ejecutado",
                          text=[porcentaje(p) for p in anual["pct"]], textposition="outside",
                          textfont=dict(color=TEXTO, size=12),
                          hovertemplate="%{x}: S/ %{y:,.1f} M ejecutados<extra></extra>"))
    fig9.update_layout(barmode="group", bargap=0.25, bargroupgap=0.05)
    # Eje de categorías: así "2026 (ene–oct)" no se pierde al mezclarse con años numéricos
    fig9.update_xaxes(type="category")
    fig9.update_yaxes(ticksuffix=" M", tickformat=",.0f", range=[0, anual["pim"].max() / 1e6 * 1.12])
    st.plotly_chart(estilo(fig9), width="stretch")

# ---------- Gráfico 6: ejecución por región ----------
col_c, col_d = st.columns([1, 1])
with col_c:
    orden = reg_act.sort_values("pct")
    if en_curso:
        # Año en curso: se compara cada región con su propio avance del mismo periodo del año anterior
        lentas = int((orden["pct"] < orden["pct_ant"]).sum())
        st.markdown(f"#### {lentas} de {len(orden)} regiones van más lento que en {ref_ant}")
        st.caption(f"Ejecución {anio} enero–{MESES[mes_corte]} (%) · rombo gris = avance al mismo mes de {anio - 1}")
        colores = [AZUL if (pd.notna(a) and p >= a) else ROJO for p, a in zip(orden["pct"], orden["pct_ant"])]
        etiquetas = [f"{porcentaje(p)} {'✓' if (pd.notna(a) and p >= a) else '▼'}" for p, a in zip(orden["pct"], orden["pct_ant"])]
    else:
        lentas = int((orden["pct"] < META_EJECUCION).sum())
        st.markdown(f"#### {lentas} de {len(orden)} regiones ejecutan menos que la meta")
        st.caption(f"Ejecución del Rubro 18 en {anio} (%) · línea punteada = meta de {META_EJECUCION:.0f} %")
        colores = [AZUL if p >= META_EJECUCION else ROJO for p in orden["pct"]]
        etiquetas = [f"{porcentaje(p)} {'✓ cumple' if p >= META_EJECUCION else '▼'}" for p in orden["pct"]]
    # En año en curso las etiquetas van al INICIO de la barra para que el rombo de referencia nunca las tape
    fig6 = go.Figure(go.Bar(x=orden["pct"], y=orden["region"], orientation="h", marker_color=colores,
                            text=etiquetas, textposition="inside" if en_curso else "outside",
                            insidetextanchor="start", textfont=dict(color="#FFFFFF" if en_curso else TEXTO),
                            hovertemplate="%{y}: %{x:.1f} %<extra></extra>"))
    if en_curso:
        fig6.add_trace(go.Scatter(x=orden["pct_ant"], y=orden["region"], mode="markers",
                                  marker=dict(symbol="diamond", size=13, color=GRIS, line=dict(color=TEXTO, width=1)),
                                  hovertemplate=f"%{{y}}: %{{x:.1f}} % a la misma fecha de {anio - 1}<extra></extra>"))
    else:
        fig6.add_vline(x=META_EJECUCION, line_dash="dash", line_color=TEXTO,
                       annotation_text=f"Meta {META_EJECUCION:.0f} %", annotation_position="top")
    fig6.update_xaxes(range=[0, 115], ticksuffix=" %")
    st.plotly_chart(estilo(fig6, arriba=30), width="stretch")

# ---------- Gráfico 7: ejecutado frente a sin ejecutar ----------
with col_d:
    if mayor_saldo is not None:
        st.markdown(f"#### {mayor_saldo['region']} concentra el {porcentaje(participacion)} del dinero sin ejecutar")
    st.caption(f"Recursos de canon {anio} ({periodo}) por región, en millones de soles · azul = ejecutado, cobre = sin ejecutar")
    orden7 = reg_act.sort_values("sin")
    fig7 = go.Figure()
    fig7.add_trace(go.Bar(x=orden7["devengado"] / 1e6, y=orden7["region"], orientation="h", marker_color=AZUL,
                          hovertemplate="%{y}: S/ %{x:,.1f} M ejecutados<extra></extra>"))
    fig7.add_trace(go.Bar(x=orden7["sin"] / 1e6, y=orden7["region"], orientation="h", marker_color=COBRE,
                          text=[millones(v) for v in orden7["sin"]], textposition="outside",
                          hovertemplate="%{y}: S/ %{x:,.1f} M sin ejecutar<extra></extra>"))
    fig7.update_layout(barmode="stack")
    fig7.update_xaxes(ticksuffix=" M", range=[0, max(orden7["pim"].max(), 1) / 1e6 * 1.3])
    st.plotly_chart(estilo(fig7, arriba=30), width="stretch")

# ---------- Gráfico 8: tabla de unidades con mayor saldo ----------
tabla = actual.groupby(["ejecutora", "region"], as_index=False)[["pim", "devengado"]].sum()
tabla["sin"] = tabla["pim"] - tabla["devengado"]
tabla["pct"] = (tabla["devengado"] / tabla["pim"] * 100).where(tabla["pim"] > 0, 0)
top = tabla.sort_values("sin", ascending=False).head(10)
st.markdown(f"#### 10 entidades guardan {millones(top['sin'].sum())} sin gastar")
st.caption(f"Unidades ejecutoras con mayor saldo sin ejecutar ({anio}, {periodo}) · ▼ = ejecución menor a 50 %")
vista = pd.DataFrame({
    "Entidad": top["ejecutora"].str.title(),
    "Región": top["region"],
    "Sin ejecutar (S/ M)": top["sin"] / 1e6,
    "Ejecución": [f"▼ {porcentaje(p)}" if p < 50 else porcentaje(p) for p in top["pct"]],
    "Recursos (S/ M)": top["pim"] / 1e6,
})


def resaltar(fila):
    """Formato condicional: rojo cuando la ejecución es menor a 50 %."""
    return [f"color: {ROJO}; font-weight: 600" if (c == "Ejecución" and "▼" in str(v)) else "" for c, v in fila.items()]


formato = {"Sin ejecutar (S/ M)": lambda v: f"{v:,.1f}".replace(",", " ").replace(".", ","),
           "Recursos (S/ M)": lambda v: f"{v:,.1f}".replace(",", " ").replace(".", ",")}
st.dataframe(vista.style.apply(resaltar, axis=1).format(formato), hide_index=True, width="stretch", height=390)

# ---------- Noticias del web scraping ----------
st.markdown("### Noticias mineras recientes de las regiones seleccionadas")
st.caption("Obtenidas por web scraping de Energiminas (respetando robots.txt) · solo titular, fecha y enlace")
filtradas = noticias[noticias["region"].isin(elegidas)].sort_values("fecha", ascending=False).head(8)
if filtradas.empty:
    st.write("No hay noticias para las regiones seleccionadas.")
for _, n in filtradas.iterrows():
    st.markdown(f"- **{n['fecha']}** · {n['region']} · [{n['titular']}]({n['url']})")

# ---------- Conclusiones ----------
st.markdown("### Conclusiones: ¿qué historia cuentan los datos?")
conclusiones = [f"Respuesta a la pregunta problema: {corta}"]
if peor is not None:
    cuando = f"entre enero y {MESES[mes_corte]} de {anio}" if en_curso else f"en {anio}"
    conclusiones.append(f"La riqueza minera no se convierte por completo en obras: {cuando} quedaron "
                        f"{millones(t_act['sin'])} sin ejecutar ({porcentaje(100 - t_act['pct'])} de los recursos).")
    conclusiones.append(f"El problema es desigual: {peor['region']} tiene el porcentaje de ejecución más bajo, "
                        f"pero en soles el mayor saldo está en {mayor_saldo['region']}, así que el seguimiento "
                        f"debe priorizar ambos casos por razones distintas.")
    if en_curso and hay_anterior:
        dif = t_act["pct"] - t_ant["pct"]
        sentido = "más rápido" if dif >= 0 else "más lento"
        conclusiones.append(f"En {anio} la ejecución avanza {sentido} que el año anterior a la misma fecha "
                            f"({porcentaje(t_act['pct'])} frente a {porcentaje(t_ant['pct'])}); el cierre de diciembre "
                            f"dirá si se alcanza la meta anual de {META_EJECUCION:.0f} %.")
conclusiones.append("Limitación: con pocos años completos las correlaciones muestran asociación, no causalidad; "
                    "el PIM incluye saldos de años anteriores y no solo las transferencias del año.")
conclusiones.append("Recomendación: como el problema no es la falta de dinero sino la capacidad de gasto, priorizar "
                    "asistencia técnica y seguimiento público en las regiones y entidades con menor ejecución, "
                    "empezando por las de mayor saldo sin ejecutar.")
for texto in conclusiones:
    st.markdown(f"- {texto}")


# ---------- Exportar a HTML ----------
def construir_html() -> str:
    """Genera una versión HTML del dashboard (respaldo para la presentación)."""
    partes = [f"<html><head><meta charset='utf-8'><title>MineData Perú {anio}</title></head>"
              f"<body style='font-family:Arial;background:{FONDO};color:{TEXTO};max-width:1100px;margin:auto;padding:24px'>",
              "<h1>MineData Perú · ¿Se convierte el canon minero en obras?</h1>",
              f"<p>{', '.join(elegidas)} · Año {anio} ({periodo}) · {nivel} · {tipo}</p>",
              f"<h2>Indicadores</h2><ul><li>Recursos de canon (PIM): {millones(t_act['pim'])}</li>"
              f"<li>Ejecución: {porcentaje(t_act['pct'])}</li>"
              f"<li>Sin ejecutar: {millones(t_act['sin'])}</li></ul>",
              f"<h2>Respuesta a la pregunta problema</h2><p><i>{pregunta}</i></p>",
              "<ul>" + "".join(f"<li>{n}: r = {texto_r(r)} ({fuerza(r)})</li>" for n, r, _ in tarjetas_r) + "</ul>",
              f"<p><b>Respuesta corta:</b> {corta}</p>",
              "<p>" + "<br>".join(partes_respuesta) + "</p>"]
    primera = True
    for figura in [fig5 if fig5.data else None, fig9, fig6, fig7]:
        if figura is not None:
            partes.append(figura.to_html(full_html=False, include_plotlyjs="cdn" if primera else False))
            primera = False
    partes.append("<h2>Conclusiones</h2><ul>" + "".join(f"<li>{c}</li>" for c in conclusiones) + "</ul>")
    partes.append("<p style='font-size:12px'>Fuentes: MEF – Datos Abiertos (Rubro 18), BCRP – API BCRPData "
                  "(cobre PN01652XM, oro PN01654XM), Energiminas (web scraping). Generado el "
                  + date.today().isoformat() + ".</p></body></html>")
    return "\n".join(partes)


st.download_button("⬇️ Descargar este dashboard en HTML", data=construir_html(),
                   file_name=f"MineData_Peru_{anio}.html", mime="text/html")

# ---------- Pie: fuentes y definiciones ----------
cobertura = ", ".join(etiquetas_anio[a] for a in anios)
st.markdown("---")
st.markdown(f"""<p class="pie"><b>Fuentes:</b> MEF – Plataforma de Datos Abiertos, «Presupuesto y Ejecución de Gasto»
(Rubro 18: canon y sobrecanon, regalías, renta de aduanas y participaciones) · BCRP – API BCRPData, cotización del cobre
(serie PN01652XM) y del oro (serie PN01654XM) · Energiminas, noticias obtenidas por web scraping.<br>
<b>Definiciones:</b> Ejecución = devengado ÷ PIM. El PIM incluye los saldos de años anteriores, por lo que mide los recursos
disponibles y no solo las transferencias del año. Proyectos de inversión = gasto que el MEF clasifica como «PROYECTO»;
actividades = operación, mantenimiento y gasto corriente. r = correlación de Pearson entre años completos (1 = relación
perfecta, 0 = ninguna). La meta anual de {META_EJECUCION:.0f} % es una referencia propuesta por el grupo.
En un año en curso las cifras se comparan con el mismo periodo del año anterior.<br>
<b>Cobertura:</b> {cobertura}. Consultado el {date.today().strftime('%d/%m/%Y')}.</p>""", unsafe_allow_html=True)