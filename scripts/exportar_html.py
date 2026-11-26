# -*- coding: utf-8 -*-
"""
MineData Perú - Exporta el dashboard completo a UN solo archivo HTML.

El archivo generado funciona sin internet y sin Python: trae dentro los datos
de la base SQLite y la librería de gráficos Plotly. Tiene los mismos filtros
(año, regiones, nivel de gobierno y tipo de gasto), los indicadores, la
respuesta a la pregunta problema, los 4 gráficos, la tabla de entidades,
las noticias y las conclusiones.

Uso (desde la carpeta del proyecto, en PowerShell):
    python scripts\\exportar_html.py
Resultado: MineData_Peru_dashboard.html en la carpeta del proyecto.
"""

import json
import os
import sqlite3
import sys
from datetime import date

import pandas as pd
from plotly.offline import get_plotlyjs

RUTA_BD = os.path.join("datos", "minedata.db")
RUTA_SALIDA = "MineData_Peru_dashboard.html"
TIPO_INVERSION = "Proyectos de inversión"  # Debe coincidir con cargar_bd.py


def leer_datos() -> dict:
    """Lee la base SQLite y arma un paquete de datos compacto para el HTML."""
    if not os.path.exists(RUTA_BD):
        sys.exit("ERROR: no existe datos/minedata.db. Ejecuta primero: python scripts\\cargar_bd.py")
    with sqlite3.connect(RUTA_BD) as conexion:
        regiones = pd.read_sql("SELECT ubigeo, region FROM dim_region", conexion)
        ejecucion = pd.read_sql("SELECT * FROM fact_ejecucion", conexion)
        cortes = pd.read_sql("SELECT anio, ultimo_mes, completo FROM cortes_anio", conexion)
        precios = pd.read_sql("SELECT anio, metal, precio_promedio FROM fact_precios_anual", conexion)
        noticias = pd.read_sql("SELECT * FROM noticias", conexion)

    ejecucion = ejecucion.merge(regiones, on="ubigeo")
    # Códigos cortos para que el archivo pese poco: R = regional, L = local; I = inversión, A = actividades
    ejecucion["n"] = ejecucion["nivel_gobierno"].str.upper().str.contains("REGIONAL").map({True: "R", False: "L"})
    tiene_tipo = "tipo_gasto" in ejecucion.columns
    if tiene_tipo:
        ejecucion["t"] = (ejecucion["tipo_gasto"] == TIPO_INVERSION).map({True: "I", False: "A"})
    else:
        ejecucion["t"] = "A"

    # Totales por año, mes, región, nivel y tipo (sirven para indicadores, gráficos y comparaciones)
    mensual = (ejecucion.groupby(["anio", "mes", "region", "n", "t"], as_index=False)[["pim", "devengado"]].sum())
    filas = [{"a": int(r.anio), "m": int(r.mes), "g": r.region, "n": r.n, "t": r.t,
              "p": round(float(r.pim), 2), "d": round(float(r.devengado), 2)} for r in mensual.itertuples()]

    # Totales por entidad (para la tabla de las 10 entidades con más dinero sin ejecutar)
    entidades = (ejecucion.groupby(["anio", "region", "n", "t", "ejecutora"], as_index=False)[["pim", "devengado"]].sum())
    filas_ent = [{"a": int(r.anio), "g": r.region, "n": r.n, "t": r.t, "e": str(r.ejecutora).title(),
                  "p": round(float(r.pim), 2), "d": round(float(r.devengado), 2)} for r in entidades.itertuples()]

    columnas_noticias = [c for c in ["fecha", "region", "titular", "url"] if c in noticias.columns]
    return {
        "ej": filas,
        "ent": filas_ent,
        "cortes": cortes.astype(int).to_dict(orient="records"),
        "precios": [{"anio": int(r.anio), "metal": r.metal, "precio": float(r.precio_promedio)}
                    for r in precios.itertuples()],
        "noticias": noticias[columnas_noticias].fillna("").astype(str).to_dict(orient="records"),
        "regiones": sorted(regiones["region"]),
        "tiene_tipo": tiene_tipo,
        "generado": date.today().strftime("%d/%m/%Y"),
    }


# Plantilla del HTML: estilos, estructura y la lógica del dashboard en JavaScript
PLANTILLA = r"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MineData Perú · Dashboard</title>
<style>
  :root { --fondo:#F4F2ED; --tarjeta:#FFFFFF; --texto:#1D2731; --texto2:#5B6672; --azul:#1F5F8B;
          --cobre:#C96F1A; --gris:#8A939C; --gris-claro:#E3E6EA; --rojo:#B3261E; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:"Segoe UI", Arial, sans-serif; background:var(--fondo); color:var(--texto); }
  .contenedor { display:flex; min-height:100vh; }
  aside { width:270px; flex-shrink:0; background:#FFFFFF; border-right:1px solid var(--gris-claro); padding:24px 20px;
          position:sticky; top:0; height:100vh; overflow-y:auto; }
  aside h2 { font-size:20px; margin:0 0 18px; }
  aside label.titulo { display:block; font-size:14px; font-weight:600; margin:16px 0 6px; }
  aside select { width:100%; padding:8px; border:1px solid var(--gris-claro); border-radius:8px; font-size:14px; background:#fff; }
  aside .opcion { display:flex; align-items:center; gap:8px; font-size:14px; margin:5px 0; cursor:pointer; }
  aside .nota { font-size:12px; color:var(--texto2); margin-top:20px; }
  main { flex:1; padding:28px 36px; min-width:0; }
  h1 { font-size:30px; margin:0; }
  h3 { font-size:22px; margin:28px 0 10px; }
  h4 { font-size:17px; margin:0 0 4px; }
  .sub { color:var(--texto2); margin:6px 0 16px; }
  .cap { color:var(--texto2); font-size:13px; margin:0 0 8px; }
  .aviso { background:#FFF6EE; border:1px solid var(--cobre); border-radius:8px; padding:10px 14px; font-size:14px; margin-bottom:16px; }
  .fila { display:grid; gap:16px; }
  .f3 { grid-template-columns:repeat(3, 1fr); }
  .f4 { grid-template-columns:repeat(4, 1fr); }
  .f2 { grid-template-columns:repeat(2, 1fr); margin-top:24px; }
  .tarjeta { background:var(--tarjeta); border:1px solid var(--gris-claro); border-radius:10px; padding:16px 20px; }
  .kpi-nombre { font-size:12px; font-weight:600; color:var(--texto2); text-transform:uppercase; letter-spacing:.5px; }
  .kpi-valor { font-size:34px; font-weight:700; line-height:1.2; }
  .r-valor { font-size:28px; font-weight:700; line-height:1.2; }
  .kpi-var { font-size:13px; color:var(--texto2); }
  .kpi-estado { font-size:13px; font-weight:600; margin-top:4px; }
  .resumen { background:var(--tarjeta); border-left:5px solid var(--cobre); border-radius:8px; padding:14px 18px; font-size:15px; line-height:1.55; }
  .respuesta { background:var(--tarjeta); border-left:5px solid var(--azul); border-radius:8px; padding:14px 18px; font-size:15px; line-height:1.6; margin-top:16px; }
  h1, .resumen, .respuesta { overflow-wrap:anywhere; }
  .pregunta { font-style:italic; font-size:16px; margin-bottom:12px; }
  .grafico { background:var(--tarjeta); border-radius:8px; overflow:hidden; }
  .fila > div { min-width:0; }
  #tabla { overflow-x:auto; }
  table { width:100%; border-collapse:collapse; background:var(--tarjeta); font-size:14px; border-radius:8px; overflow:hidden; }
  th, td { padding:8px 10px; border-bottom:1px solid var(--gris-claro); text-align:left; }
  th { background:#F8F8F6; font-weight:600; }
  td.num { text-align:right; font-variant-numeric:tabular-nums; }
  td.alerta { color:var(--rojo); font-weight:600; }
  ul { line-height:1.6; }
  a { color:var(--azul); }
  .pie { font-size:12px; color:var(--texto2); border-top:1px solid var(--gris-claro); margin-top:28px; padding-top:12px; line-height:1.5; }
  @media (max-width:900px) {
    .contenedor { display:block; }
    aside { width:auto; height:auto; position:static; border-right:none; border-bottom:1px solid var(--gris-claro); }
    main { padding:20px 16px; }
    .f3, .f4, .f2 { grid-template-columns:1fr; }
  }
</style>
<script>/*__PLOTLY__*/</script>
</head>
<body>
<div class="contenedor">
  <aside>
    <h2>Filtros</h2>
    <label class="titulo" for="f-anio">Año</label>
    <select id="f-anio"></select>
    <label class="titulo">Regiones</label>
    <div id="f-regiones"></div>
    <label class="titulo">Nivel de gobierno</label>
    <div id="f-nivel"></div>
    <div id="bloque-tipo">
      <label class="titulo">Tipo de gasto</label>
      <div id="f-tipo"></div>
    </div>
    <p class="nota">Meta anual de ejecución: 70 % (propuesta por el grupo, no oficial).</p>
    <p class="nota">Versión HTML independiente: funciona sin internet y sin Python.</p>
  </aside>
  <main>
    <h1>MineData Perú · ¿Se convierte el canon minero en obras?</h1>
    <p class="sub" id="subtitulo"></p>
    <div id="aviso"></div>
    <div class="fila f3" id="kpis"></div>
    <h3>Resumen ejecutivo</h3>
    <div class="resumen" id="resumen"></div>
    <h3>Respuesta a la pregunta problema</h3>
    <div class="pregunta" id="pregunta"></div>
    <div class="fila f4" id="tarjetas-r"></div>
    <div class="respuesta" id="respuesta"></div>
    <div class="fila f2">
      <div><h4 id="t-g1"></h4><p class="cap" id="c-g1"></p><div class="grafico" id="g1"></div></div>
      <div><h4 id="t-g2"></h4><p class="cap" id="c-g2"></p><div class="grafico" id="g2"></div></div>
    </div>
    <div class="fila f2">
      <div><h4 id="t-g3"></h4><p class="cap" id="c-g3"></p><div class="grafico" id="g3"></div></div>
      <div><h4 id="t-g4"></h4><p class="cap" id="c-g4"></p><div class="grafico" id="g4"></div></div>
    </div>
    <h3 id="t-tabla"></h3>
    <p class="cap" id="c-tabla"></p>
    <div id="tabla"></div>
    <h3>Noticias mineras recientes de las regiones seleccionadas</h3>
    <p class="cap">Obtenidas por web scraping de Energiminas (respetando robots.txt) · solo titular, fecha y enlace</p>
    <ul id="noticias"></ul>
    <h3>Conclusiones: ¿qué historia cuentan los datos?</h3>
    <ul id="conclusiones"></ul>
    <div class="pie" id="pie"></div>
  </main>
</div>
<script>
// ---------- Datos incrustados desde la base SQLite ----------
const D = /*__DATOS__*/;
const MESES = ["", "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
const META = 70;
const C = { tarjeta:"#FFFFFF", texto:"#1D2731", texto2:"#5B6672", azul:"#1F5F8B", azulClaro:"#B7CCDD",
            cobre:"#C96F1A", gris:"#8A939C", grisClaro:"#E3E6EA", rojo:"#B3261E" };

const ultimo = {};
D.cortes.forEach(c => { ultimo[c.anio] = c.ultimo_mes; });
const anios = D.cortes.map(c => c.anio).sort((a, b) => a - b);
const aniosCompletos = D.cortes.filter(c => c.completo === 1).map(c => c.anio);

// Estado de los filtros (empieza igual que el dashboard de Streamlit)
const estado = { anio: anios[anios.length - 1], regiones: new Set(D.regiones), nivel: "A", tipo: "T" };

// ---------- Formatos con coma decimal ----------
const miles = (v, dec) => v.toFixed(dec).replace(".", ",").replace(/\B(?=(\d{3})+(?!\d))/g, " ");
const millones = v => "S/ " + miles(v / 1e6, 1) + " M";
const porcentaje = v => v.toFixed(1).replace(".", ",") + " %";
const puntos = v => Math.abs(v).toFixed(1).replace(".", ",") + " pts";
const coma = v => v.toFixed(2).replace(".", ",");
const flecha = v => v >= 0 ? "▲" : "▼";
const escapar = t => String(t).replace(/[&<>"']/g, c => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[c]));
const etiquetaAnio = a => (ultimo[a] < 12) ? `${a} (en curso, hasta ${MESES[ultimo[a]]})` : String(a);

// ---------- Cálculos ----------
function filtrar(filas) {
  return filas.filter(r => estado.regiones.has(r.g) && (estado.nivel === "A" || r.n === estado.nivel)
                           && (estado.tipo === "T" || r.t === "I"));
}
function totales(filas) {
  let pim = 0, dev = 0;
  filas.forEach(r => { pim += r.p; dev += r.d; });
  return { pim, dev, sin: pim - dev, pct: pim ? dev / pim * 100 : 0 };
}
function porRegion(filas) {
  const g = {};
  filas.forEach(r => { g[r.g] = g[r.g] || { region: r.g, pim: 0, dev: 0 }; g[r.g].pim += r.p; g[r.g].dev += r.d; });
  return Object.values(g).map(x => ({ ...x, sin: x.pim - x.dev, pct: x.pim ? x.dev / x.pim * 100 : 0 }));
}
function precio(metal, anio) {
  const f = D.precios.find(p => p.metal === metal && p.anio === anio);
  return f ? f.precio : null;
}
function pearson(xs, ys) {
  const pares = xs.map((x, i) => [x, ys[i]]).filter(p => p[0] !== null && p[1] !== null);
  if (pares.length < 3) return null;
  const n = pares.length, mx = pares.reduce((s, p) => s + p[0], 0) / n, my = pares.reduce((s, p) => s + p[1], 0) / n;
  let sxy = 0, sxx = 0, syy = 0;
  pares.forEach(([x, y]) => { sxy += (x - mx) * (y - my); sxx += (x - mx) ** 2; syy += (y - my) ** 2; });
  return (sxx && syy) ? sxy / Math.sqrt(sxx * syy) : null;
}
function fuerza(r) {
  if (r === null) return "sin datos suficientes";
  const nivel = Math.abs(r) >= 0.7 ? "fuerte" : Math.abs(r) >= 0.4 ? "moderada" : "débil";
  return (r < 0 && Math.abs(r) >= 0.4) ? nivel + " e inversa" : nivel;
}
const textoR = r => r === null ? "—" : coma(r);

// Estilo común de los gráficos
function layoutBase(extra) {
  return Object.assign({ height: 340, paper_bgcolor: C.tarjeta, plot_bgcolor: C.tarjeta, showlegend: false,
    font: { color: C.texto, size: 13, family: "Segoe UI, Arial, sans-serif" }, separators: ", ",
    margin: { l: 60, r: 20, t: 20, b: 50 } }, extra);
}
const config = { displaylogo: false, responsive: true };

// ---------- Construcción de los filtros ----------
function crearFiltros() {
  const sel = document.getElementById("f-anio");
  anios.forEach(a => { const o = document.createElement("option"); o.value = a; o.textContent = etiquetaAnio(a); sel.appendChild(o); });
  sel.value = estado.anio;
  sel.addEventListener("change", () => { estado.anio = Number(sel.value); dibujar(); });

  const cajaReg = document.getElementById("f-regiones");
  D.regiones.forEach(g => {
    const l = document.createElement("label"); l.className = "opcion";
    l.innerHTML = `<input type="checkbox" checked> ${escapar(g)}`;
    l.querySelector("input").addEventListener("change", e => {
      if (e.target.checked) estado.regiones.add(g); else estado.regiones.delete(g);
      dibujar();
    });
    cajaReg.appendChild(l);
  });

  const radios = (id, nombre, opciones, clave) => {
    const caja = document.getElementById(id);
    opciones.forEach(([valor, texto], i) => {
      const l = document.createElement("label"); l.className = "opcion";
      l.innerHTML = `<input type="radio" name="${nombre}" ${i === 0 ? "checked" : ""}> ${texto}`;
      l.querySelector("input").addEventListener("change", () => { estado[clave] = valor; dibujar(); });
      caja.appendChild(l);
    });
  };
  radios("f-nivel", "nivel", [["A", "Ambos"], ["R", "Gobiernos regionales"], ["L", "Gobiernos locales"]], "nivel");
  if (D.tiene_tipo) radios("f-tipo", "tipo", [["T", "Todo el Rubro 18"], ["I", "Solo proyectos de inversión"]], "tipo");
  else document.getElementById("bloque-tipo").style.display = "none";
}

// ---------- Dibujo completo del dashboard ----------
function dibujar() {
  const datos = filtrar(D.ej);
  const anio = estado.anio, mesCorte = ultimo[anio] || 12, enCurso = mesCorte < 12;
  const nombreNivel = { A: "Ambos", R: "Gobiernos regionales", L: "Gobiernos locales" }[estado.nivel];
  const nombreTipo = estado.tipo === "T" ? "Todo el Rubro 18" : "Solo proyectos de inversión";
  const periodo = enCurso ? `enero–${MESES[mesCorte]}` : "año completo";
  const refAnt = enCurso ? `ene–${MESES[mesCorte].slice(0, 3)} ${anio - 1}` : String(anio - 1);

  document.getElementById("subtitulo").textContent =
    `${estado.regiones.size} regiones · Año ${anio} (${periodo}) · ${nombreNivel} · ${nombreTipo} · Ejecución de recursos del Rubro 18 (canon, sobrecanon, regalías)`;

  if (!estado.regiones.size || !datos.length) {
    document.getElementById("aviso").innerHTML = `<div class="aviso">Selecciona al menos una región con datos en la barra lateral.</div>`;
    return;
  }
  document.getElementById("aviso").innerHTML = enCurso ? `<div class="aviso"><b>Año en curso:</b> los datos de ${anio} llegan hasta ${MESES[mesCorte]}.
    Para que la comparación sea justa, todas las cifras se comparan con el mismo periodo de ${anio - 1} (enero–${MESES[mesCorte]}),
    no con el año completo. Las regiones suelen ejecutar gran parte del gasto en diciembre.</div>` : "";

  const actual = datos.filter(r => r.a === anio);
  const anterior = datos.filter(r => r.a === anio - 1 && r.m <= mesCorte);
  const tA = totales(actual), tP = totales(anterior), hayAnt = tP.pim > 0;

  // KPIs
  const varPim = hayAnt ? (tA.pim / tP.pim - 1) * 100 : 0;
  const difPct = tA.pct - tP.pct, difSin = tA.sin - tP.sin;
  let color, estadoTxt, detalle;
  if (enCurso) {
    const mejor = hayAnt && difPct >= 0;
    color = mejor ? C.azul : C.rojo;
    estadoTxt = hayAnt ? (mejor ? `✓ Mejor ritmo que ${refAnt}` : `▼ Ritmo menor que ${refAnt}`) : "Sin referencia";
    detalle = `Meta anual ${META} % (se evalúa al cierre)`;
  } else {
    const cumple = tA.pct >= META;
    color = cumple ? C.azul : C.rojo;
    estadoTxt = cumple ? "✓ Cumple la meta" : "▼ Bajo la meta";
    detalle = `Meta ${META} %`;
  }
  document.getElementById("kpis").innerHTML = `
    <div class="tarjeta"><div class="kpi-nombre">Recursos de canon disponibles (PIM)</div>
      <div class="kpi-valor">${millones(tA.pim)}</div>
      <div class="kpi-var">${hayAnt ? `${flecha(varPim)} ${porcentaje(Math.abs(varPim))} frente a ${refAnt}` : "Sin periodo anterior para comparar"}</div>
      <div class="kpi-estado" style="color:${C.texto2}">Presupuesto del Rubro 18 (${periodo})</div></div>
    <div class="tarjeta" style="border-left:5px solid ${color}"><div class="kpi-nombre">Ejecución del canon</div>
      <div class="kpi-valor">${porcentaje(tA.pct)}</div>
      <div class="kpi-var">${hayAnt ? `${flecha(difPct)} ${puntos(difPct)} frente a ${refAnt}` : "Sin periodo anterior"} · ${detalle}</div>
      <div class="kpi-estado" style="color:${color}">${estadoTxt} (devengado ÷ PIM)</div></div>
    <div class="tarjeta" style="border-left:5px solid ${C.cobre}"><div class="kpi-nombre">Dinero sin ejecutar</div>
      <div class="kpi-valor" style="color:${C.cobre}">${millones(tA.sin)}</div>
      <div class="kpi-var">${hayAnt ? `${flecha(difSin)} ${millones(Math.abs(difSin))} frente a ${refAnt}` : "Sin periodo anterior"}</div>
      <div class="kpi-estado" style="color:${C.texto2}">PIM − devengado: dinero disponible que no se gastó</div></div>`;

  // Resumen ejecutivo
  const regPrev = {};
  porRegion(anterior).forEach(x => { regPrev[x.region] = x.pct; });
  const regAct = porRegion(actual).map(x => ({ ...x, pctAnt: (x.region in regPrev) ? regPrev[x.region] : null }));
  const peor = [...regAct].sort((a, b) => a.pct - b.pct)[0];
  const mayor = [...regAct].sort((a, b) => b.sin - a.sin)[0];
  const participacion = (mayor && tA.sin) ? mayor.sin / tA.sin * 100 : 0;
  let comparacion, inicio;
  if (enCurso) {
    const lentas = regAct.filter(x => x.pctAnt !== null && x.pct < x.pctAnt).length;
    comparacion = `frente al ${porcentaje(tP.pct)} del mismo periodo de ${anio - 1}. <b>${lentas} de ${regAct.length}</b> regiones avanzan más lento que el año pasado a esta altura.`;
    inicio = `Entre enero y ${MESES[mesCorte]} de ${anio}`;
  } else {
    const bajo = regAct.filter(x => x.pct < META).length;
    comparacion = `<b>${bajo} de ${regAct.length}</b> regiones quedaron bajo la meta de ${META} %.`;
    inicio = `En ${anio}`;
  }
  document.getElementById("resumen").innerHTML = peor ? `${inicio}, las regiones seleccionadas tuvieron <b>${millones(tA.pim)}</b>
    en recursos de canon y ejecutaron el <b>${porcentaje(tA.pct)}</b>, dejando <b>${millones(tA.sin)}</b> sin gastar, ${comparacion}
    La que menos ejecutó fue <b>${escapar(peor.region)}</b> (${porcentaje(peor.pct)}) y la que más dinero tiene sin gastar es
    <b>${escapar(mayor.region)}</b>, con ${millones(mayor.sin)} (${porcentaje(participacion)} del total).` : "Sin datos para este año.";

  // Serie anual con precios del año anterior (rezago)
  const porAnio = {};
  datos.forEach(r => { porAnio[r.a] = porAnio[r.a] || { anio: r.a, pim: 0, dev: 0 }; porAnio[r.a].pim += r.p; porAnio[r.a].dev += r.d; });
  const anual = Object.values(porAnio).sort((a, b) => a.anio - b.anio).map(x => ({
    ...x, pct: x.pim ? x.dev / x.pim * 100 : 0, cobre: precio("Cobre", x.anio - 1), oro: precio("Oro", x.anio - 1),
    completo: aniosCompletos.includes(x.anio) }));
  const comp = anual.filter(x => x.completo);
  const hayOro = comp.length > 0 && comp.every(x => x.oro !== null);
  const rCobre = pearson(comp.map(x => x.cobre), comp.map(x => x.pim));
  const rOro = hayOro ? pearson(comp.map(x => x.oro), comp.map(x => x.pim)) : null;
  const rDev = pearson(comp.map(x => x.pim), comp.map(x => x.dev));
  const rPct = pearson(comp.map(x => x.pim), comp.map(x => x.pct));

  // Respuesta a la pregunta problema
  const pregunta = `¿En qué medida el aumento del precio del cobre y del oro, y del canon recibido, se traduce en más inversión pública ejecutada en las principales regiones mineras del Perú entre ${anios[0]} y ${anios[anios.length - 1]}?`;
  document.getElementById("pregunta").textContent = pregunta;
  const tarjetas = [["Cobre (año anterior) → canon", rCobre, "¿El precio del cobre explica cuánto canon llega?"],
                    ["Oro (año anterior) → canon", rOro, "¿El precio del oro explica cuánto canon llega?"],
                    ["Canon → soles ejecutados", rDev, "¿Más canon significa más dinero invertido?"],
                    ["Canon → % de ejecución", rPct, "¿Más canon significa gastar mejor?"]];
  document.getElementById("tarjetas-r").innerHTML = tarjetas.map(([nombre, r, ayuda]) => {
    const col = (r !== null && r >= 0.7) ? C.azul : ((r !== null && r <= -0.4) ? C.rojo : C.texto2);
    return `<div class="tarjeta" style="border-left:5px solid ${col}"><div class="kpi-nombre">${nombre}</div>
      <div class="r-valor" style="color:${col}">r = ${textoR(r)}</div>
      <div class="kpi-estado" style="color:${col}">Relación ${fuerza(r)}</div><div class="kpi-var">${ayuda}</div></div>`;
  }).join("");

  const partes = [];
  let corta;
  if (comp.length >= 3) {
    const p0 = comp[0].anio, p1 = comp[comp.length - 1].anio;
    const varP = (comp[comp.length - 1].pim / comp[0].pim - 1) * 100, varD = (comp[comp.length - 1].dev / comp[0].dev - 1) * 100;
    if (rOro !== null && rCobre !== null) {
      const [princ, rp, otro, ro] = rCobre >= rOro ? ["cobre", rCobre, "oro", rOro] : ["oro", rOro, "cobre", rCobre];
      partes.push(`<b>1. Precio de los metales → canon:</b> el canon disponible sigue sobre todo al precio del <b>${princ}</b> del año anterior (r = ${coma(rp)}, relación ${fuerza(rp)}); con el ${otro} la relación es ${fuerza(ro)} (r = ${coma(ro)}).`);
    } else if (rCobre !== null) {
      partes.push(`<b>1. Precio del cobre → canon:</b> relación ${fuerza(rCobre)} (r = ${coma(rCobre)}).`);
    }
    if (rDev !== null) {
      partes.push(rDev >= 0.7
        ? `<b>2. En monto, sí se traduce:</b> los años con más canon fueron también los años con más soles ejecutados (r = ${coma(rDev)}). Entre ${p0} y ${p1} los recursos crecieron ${porcentaje(varP)} y lo ejecutado ${porcentaje(varD)}.`
        : `<b>2. En monto, la relación es ${fuerza(rDev)}</b> (r = ${coma(rDev)}): más canon no siempre significó más soles ejecutados.`);
    }
    if (rPct !== null) {
      const pct0 = comp[0].pct, pct1 = comp[comp.length - 1].pct;
      if (Math.abs(rPct) < 0.7) partes.push(`<b>3. En eficiencia, no:</b> el porcentaje de ejecución no depende de cuánto dinero llegue (r = ${coma(rPct)}, relación ${fuerza(rPct)}). Pasó de ${porcentaje(pct0)} en ${p0} a ${porcentaje(pct1)} en ${p1} por razones distintas al monto recibido.`);
      else if (rPct > 0) partes.push(`<b>3. En eficiencia también:</b> los años con más canon tuvieron mejor ejecución (r = ${coma(rPct)}).`);
      else partes.push(`<b>3. En eficiencia, al revés:</b> los años con más canon tuvieron peor ejecución (r = ${coma(rPct)}).`);
    }
    const aCurso = anios[anios.length - 1];
    if (ultimo[aCurso] < 12) {
      const corte = ultimo[aCurso];
      const tc = totales(datos.filter(r => r.a === aCurso)), tp = totales(datos.filter(r => r.a === aCurso - 1 && r.m <= corte));
      if (tp.pim) {
        const vc = (tc.pim / tp.pim - 1) * 100;
        partes.push(`<b>4. Año en curso:</b> en ${aCurso} (enero–${MESES[corte]}) hay ${porcentaje(Math.abs(vc))} ${vc >= 0 ? "más" : "menos"} recursos que en el mismo periodo de ${aCurso - 1}, y se ejecuta ${tc.pct >= tp.pct ? "más rápido" : "más lento"} (${porcentaje(tc.pct)} frente a ${porcentaje(tp.pct)}).`);
      }
    }
    const montoSi = rDev !== null && rDev >= 0.7, eficNo = rPct !== null && Math.abs(rPct) < 0.7;
    corta = (montoSi && eficNo) ? "El precio de los metales determina cuánto canon llega, y más canon sí se traduce en más inversión ejecutada en soles, pero no en una mejor capacidad de gasto: cada año una parte importante queda sin ejecutar."
          : montoSi ? "Más precio de los metales y más canon se traducen en más inversión ejecutada en soles."
          : "Con los filtros elegidos, más canon no se traduce de forma clara en más inversión ejecutada.";
    document.getElementById("respuesta").innerHTML = `<b>Respuesta corta:</b> ${corta}<br><br>${partes.join("<br>")}
      <br><br><span style="color:${C.texto2};font-size:13px">Calculado con ${comp.length} años completos (${p0}–${p1}) y los filtros de región,
      nivel y tipo de gasto elegidos (no depende del año seleccionado). Con tan pocos años es una <b>asociación estadística, no una prueba de causa</b>.</span>`;
  } else {
    corta = "Se necesitan al menos tres años completos procesados para responder la pregunta.";
    document.getElementById("respuesta").textContent = corta;
  }

  // Gráfico 1: índices canon, cobre y oro
  document.getElementById("t-g1").textContent = "El canon sigue al precio de los metales con un año de rezago";
  document.getElementById("c-g1").textContent = "Índice: primer año = 100 · cobre y oro = promedio del año anterior (BCRP) · solo años completos";
  if (comp.length >= 2 && comp.every(x => x.cobre !== null)) {
    const lineas = [["Canon", comp.map(x => x.pim), C.azul, "solid", 4], ["Cobre", comp.map(x => x.cobre), C.gris, "solid", 3]];
    if (hayOro) lineas.push(["Oro", comp.map(x => x.oro), C.cobre, "dot", 3]);
    const trazas = [], finales = [];
    lineas.forEach(([nombre, vals, col, trazo, ancho]) => {
      const idx = vals.map(v => v / vals[0] * 100);
      trazas.push({ x: comp.map(x => x.anio), y: idx, mode: "lines+markers", line: { color: col, width: ancho, dash: trazo },
                    hovertemplate: `%{x}: índice %{y:.0f}<extra>${nombre}</extra>` });
      finales.push([nombre, idx[idx.length - 1], col]);
    });
    // Separa las etiquetas finales para que no se encimen
    const orden = finales.map((f, i) => i).sort((a, b) => finales[a][1] - finales[b][1]);
    const alturas = finales.map(f => f[1]);
    for (let k = 1; k < orden.length; k++) if (alturas[orden[k]] - alturas[orden[k - 1]] < 14) alturas[orden[k]] = alturas[orden[k - 1]] + 14;
    const ultimoX = comp[comp.length - 1].anio;
    Plotly.react("g1", trazas, layoutBase({
      xaxis: { dtick: 1, range: [comp[0].anio - 0.3, ultimoX + 0.9], gridcolor: C.grisClaro },
      yaxis: { rangemode: "tozero", gridcolor: C.grisClaro },
      annotations: finales.map((f, i) => ({ x: ultimoX, y: alturas[i], text: `<b>${f[0]}</b> ${f[1].toFixed(0)}`, showarrow: false,
                                            xanchor: "left", xshift: 8, font: { color: f[2] } })) }), config);
  } else {
    Plotly.purge("g1");
    document.getElementById("g1").innerHTML = `<p class="cap" style="padding:16px">Se necesitan al menos dos años completos.</p>`;
  }

  // Gráfico 2: recursos frente a ejecutado por año
  document.getElementById("t-g2").textContent = (rDev !== null && rDev >= 0.7) ? "Más canon sí se tradujo en más soles ejecutados" : "Más canon no siempre significó más soles ejecutados";
  document.getElementById("c-g2").textContent = "Recursos disponibles (PIM, azul claro) y ejecutado (devengado, azul) por año, en millones de soles · % = ejecución";
  const etiquetasX = anual.map(x => ultimo[x.anio] < 12 ? `${x.anio}<br>(ene–${MESES[ultimo[x.anio]].slice(0, 3)})` : String(x.anio));
  const maxPim = Math.max(...anual.map(x => x.pim)) / 1e6;
  Plotly.react("g2", [
    { type: "bar", x: etiquetasX, y: anual.map(x => x.pim / 1e6), marker: { color: C.azulClaro }, hovertemplate: "%{x}: S/ %{y:,.1f} M disponibles<extra></extra>" },
    { type: "bar", x: etiquetasX, y: anual.map(x => x.dev / 1e6), marker: { color: C.azul }, text: anual.map(x => porcentaje(x.pct)),
      textposition: "outside", textfont: { size: 12, color: C.texto }, hovertemplate: "%{x}: S/ %{y:,.1f} M ejecutados<extra></extra>" }
  ], layoutBase({ barmode: "group", bargap: 0.25, bargroupgap: 0.05, xaxis: { type: "category" },
                  yaxis: { ticksuffix: " M", tickformat: ",.0f", range: [0, maxPim * 1.12], gridcolor: C.grisClaro } }), config);

  // Gráfico 3: ejecución por región
  const orden = [...regAct].sort((a, b) => a.pct - b.pct);
  let colores, etiquetas;
  if (enCurso) {
    const lentas = orden.filter(x => x.pctAnt !== null && x.pct < x.pctAnt).length;
    document.getElementById("t-g3").textContent = `${lentas} de ${orden.length} regiones van más lento que en ${refAnt}`;
    document.getElementById("c-g3").textContent = `Ejecución ${anio} enero–${MESES[mesCorte]} (%) · rombo gris = avance al mismo mes de ${anio - 1}`;
    colores = orden.map(x => (x.pctAnt !== null && x.pct >= x.pctAnt) ? C.azul : C.rojo);
    etiquetas = orden.map(x => `${porcentaje(x.pct)} ${(x.pctAnt !== null && x.pct >= x.pctAnt) ? "✓" : "▼"}`);
  } else {
    const bajo = orden.filter(x => x.pct < META).length;
    document.getElementById("t-g3").textContent = `${bajo} de ${orden.length} regiones ejecutan menos que la meta`;
    document.getElementById("c-g3").textContent = `Ejecución del Rubro 18 en ${anio} (%) · línea punteada = meta de ${META} %`;
    colores = orden.map(x => x.pct >= META ? C.azul : C.rojo);
    etiquetas = orden.map(x => `${porcentaje(x.pct)} ${x.pct >= META ? "✓ cumple" : "▼"}`);
  }
  const trazas3 = [{ type: "bar", orientation: "h", x: orden.map(x => x.pct), y: orden.map(x => x.region), marker: { color: colores },
                     text: etiquetas, textposition: enCurso ? "inside" : "outside", insidetextanchor: "start",
                     textfont: { color: enCurso ? "#FFFFFF" : C.texto }, hovertemplate: "%{y}: %{x:.1f} %<extra></extra>" }];
  if (enCurso) trazas3.push({ type: "scatter", mode: "markers", x: orden.map(x => x.pctAnt), y: orden.map(x => x.region),
                              marker: { symbol: "diamond", size: 13, color: C.gris, line: { color: C.texto, width: 1 } },
                              hovertemplate: `%{y}: %{x:.1f} % a la misma fecha de ${anio - 1}<extra></extra>` });
  Plotly.react("g3", trazas3, layoutBase({ margin: { l: 90, r: 20, t: 30, b: 40 },
    xaxis: { range: [0, 115], ticksuffix: " %", gridcolor: C.grisClaro },
    shapes: enCurso ? [] : [{ type: "line", x0: META, x1: META, yref: "paper", y0: 0, y1: 1, line: { dash: "dash", color: C.texto } }],
    annotations: enCurso ? [] : [{ x: META, yref: "paper", y: 1.07, text: `Meta ${META} %`, showarrow: false }] }), config);

  // Gráfico 4: ejecutado frente a sin ejecutar
  document.getElementById("t-g4").textContent = mayor ? `${mayor.region} concentra el ${porcentaje(participacion)} del dinero sin ejecutar` : "";
  document.getElementById("c-g4").textContent = `Recursos de canon ${anio} (${periodo}) por región, en millones de soles · azul = ejecutado, cobre = sin ejecutar`;
  const orden4 = [...regAct].sort((a, b) => a.sin - b.sin);
  const maxReg = Math.max(1, ...orden4.map(x => x.pim)) / 1e6;
  Plotly.react("g4", [
    { type: "bar", orientation: "h", x: orden4.map(x => x.dev / 1e6), y: orden4.map(x => x.region), marker: { color: C.azul },
      hovertemplate: "%{y}: S/ %{x:,.1f} M ejecutados<extra></extra>" },
    { type: "bar", orientation: "h", x: orden4.map(x => x.sin / 1e6), y: orden4.map(x => x.region), marker: { color: C.cobre },
      text: orden4.map(x => millones(x.sin)), textposition: "outside", hovertemplate: "%{y}: S/ %{x:,.1f} M sin ejecutar<extra></extra>" }
  ], layoutBase({ barmode: "stack", margin: { l: 90, r: 20, t: 30, b: 40 },
                  xaxis: { ticksuffix: " M", range: [0, maxReg * 1.3], gridcolor: C.grisClaro } }), config);

  // Tabla de las 10 entidades con más dinero sin ejecutar
  const ent = {};
  filtrar(D.ent).filter(r => r.a === anio).forEach(r => {
    const k = r.e + "|" + r.g;
    ent[k] = ent[k] || { e: r.e, g: r.g, pim: 0, dev: 0 }; ent[k].pim += r.p; ent[k].dev += r.d;
  });
  const top = Object.values(ent).map(x => ({ ...x, sin: x.pim - x.dev, pct: x.pim > 0 ? x.dev / x.pim * 100 : 0 }))
    .sort((a, b) => b.sin - a.sin).slice(0, 10);
  document.getElementById("t-tabla").textContent = `10 entidades guardan ${millones(top.reduce((s, x) => s + x.sin, 0))} sin gastar`;
  document.getElementById("c-tabla").textContent = `Unidades ejecutoras con mayor saldo sin ejecutar (${anio}, ${periodo}) · ▼ = ejecución menor a 50 %`;
  document.getElementById("tabla").innerHTML = `<table><thead><tr><th>Entidad</th><th>Región</th><th>Sin ejecutar (S/ M)</th>
    <th>Ejecución</th><th>Recursos (S/ M)</th></tr></thead><tbody>${top.map(x => `<tr><td>${escapar(x.e)}</td><td>${escapar(x.g)}</td>
    <td class="num">${miles(x.sin / 1e6, 1)}</td><td class="${x.pct < 50 ? "alerta" : ""}">${x.pct < 50 ? "▼ " : ""}${porcentaje(x.pct)}</td>
    <td class="num">${miles(x.pim / 1e6, 1)}</td></tr>`).join("")}</tbody></table>`;

  // Noticias del web scraping
  const notas = D.noticias.filter(n => estado.regiones.has(n.region)).sort((a, b) => b.fecha.localeCompare(a.fecha)).slice(0, 10);
  document.getElementById("noticias").innerHTML = notas.length
    ? notas.map(n => `<li><b>${escapar(n.fecha)}</b> · ${escapar(n.region)} · <a href="${escapar(n.url)}" target="_blank" rel="noopener">${escapar(n.titular)}</a></li>`).join("")
    : "<li>No hay noticias para las regiones seleccionadas.</li>";

  // Conclusiones
  const conc = [`Respuesta a la pregunta problema: ${corta}`];
  if (peor) {
    const cuando = enCurso ? `entre enero y ${MESES[mesCorte]} de ${anio}` : `en ${anio}`;
    conc.push(`La riqueza minera no se convierte por completo en obras: ${cuando} quedaron ${millones(tA.sin)} sin ejecutar (${porcentaje(100 - tA.pct)} de los recursos).`);
    conc.push(`El problema es desigual: ${escapar(peor.region)} tiene el porcentaje de ejecución más bajo, pero en soles el mayor saldo está en ${escapar(mayor.region)}, así que el seguimiento debe priorizar ambos casos por razones distintas.`);
    if (enCurso && hayAnt) conc.push(`En ${anio} la ejecución avanza ${difPct >= 0 ? "más rápido" : "más lento"} que el año anterior a la misma fecha (${porcentaje(tA.pct)} frente a ${porcentaje(tP.pct)}); el cierre de diciembre dirá si se alcanza la meta anual de ${META} %.`);
  }
  conc.push("Limitación: con pocos años completos las correlaciones muestran asociación, no causalidad; el PIM incluye saldos de años anteriores y no solo las transferencias del año.");
  conc.push("Recomendación: como el problema no es la falta de dinero sino la capacidad de gasto, priorizar asistencia técnica y seguimiento público en las regiones y entidades con menor ejecución, empezando por las de mayor saldo sin ejecutar.");
  document.getElementById("conclusiones").innerHTML = conc.map(c => `<li>${c}</li>`).join("");
}

// Pie con fuentes y definiciones
document.getElementById("pie").innerHTML = `<b>Fuentes:</b> MEF – Plataforma de Datos Abiertos, «Presupuesto y Ejecución de Gasto» (Rubro 18: canon y sobrecanon,
  regalías, renta de aduanas y participaciones) · BCRP – API BCRPData, cotización del cobre (serie PN01652XM) y del oro (serie PN01654XM) ·
  Energiminas, noticias obtenidas por web scraping.<br><b>Definiciones:</b> Ejecución = devengado ÷ PIM. El PIM incluye los saldos de años anteriores.
  Proyectos de inversión = gasto que el MEF clasifica como «PROYECTO». r = correlación de Pearson entre años completos (1 = relación perfecta, 0 = ninguna).
  La meta anual de 70 % es una referencia propuesta por el grupo.<br><b>Cobertura:</b> ${anios.map(etiquetaAnio).join(", ")}. Generado el ${D.generado}.`;

crearFiltros();
dibujar();
</script>
</body>
</html>
"""


def main():
    datos = leer_datos()
    # Se escapa "</" para que ningún texto de los datos pueda cerrar la etiqueta <script> antes de tiempo
    datos_json = json.dumps(datos, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = PLANTILLA.replace("/*__PLOTLY__*/", get_plotlyjs()).replace("/*__DATOS__*/", datos_json)
    with open(RUTA_SALIDA, "w", encoding="utf-8") as archivo:
        archivo.write(html)
    tamano = os.path.getsize(RUTA_SALIDA) / 1e6
    print(f"Listo: {RUTA_SALIDA} ({tamano:.1f} MB)")
    print(f"  {len(datos['ej']):,} filas de ejecución, {len(datos['ent']):,} de entidades, {len(datos['noticias'])} noticias")
    print("Ábrelo con doble clic. Funciona sin internet y sin Python.")


if __name__ == "__main__":
    main()