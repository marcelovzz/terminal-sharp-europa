#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
 MÓDULO 3: resend_eu.py
 TERMINAL SHARP: EUROPE TOP 5 QUANT
 ------------------------------------------------------------------------------
 Generador de Briefing Ejecutivo Mobile-First (HTML oscuro), PDF vía WeasyPrint
 y Libro Institucional Excel ('eu_quant_projections.xlsx') con despacho por
 la API REST de Resend:
   - Cuadro superior '🏆 TOP 5 PICKS DE EUROPA' con las mejores oportunidades
     globales de las 5 grandes ligas.
   - Tarjetas oscuras mobile-first agrupadas por liga (tipografía sans-serif
     moderna, escudos oficiales ESPN CDN, marcador proyectado decimal, bajas
     clave, días de descanso y Edge Badges con 'white-space: nowrap').
   - PDF renderizado con WeasyPrint ('Terminal_Sharp_Europa_Briefing.pdf') con
     respaldo seguro multi-plataforma.
   - Excel 'eu_quant_projections.xlsx' con encabezados estilizados, autoajuste
     y formato condicional en las 4 pestañas:
       1. 'Rankings_Probabilidad' (MAYOR a MENOR 'Prob_Modelo_%' mezclando las
          5 ligas y mercados 1X2, Doble Oportunidad, O/U 2.5 y BTTS)
       2. 'Proyecciones_Partidos'
       3. 'Bajas_y_Descanso'
       4. 'Audit_Log'
================================================================================
"""

from __future__ import annotations

import base64
import html
import io
import os
import unicodedata
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import requests
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from engine_eu import N_ITERACIONES_MC, ejecutar_simulacion_jornada_eu
from sync_espn_eu import LEAGUES_CONFIG, TZ_CST, cargar_audit_log_df

RESEND_API_URL = "https://api.resend.com/emails"
PDF_ATTACHMENT_FILENAME = "Terminal_Sharp_Europa_Briefing.pdf"
EXCEL_ATTACHMENT_FILENAME = "eu_quant_projections.xlsx"
HTML_PREVIEW_FILENAME = "eu_briefing_preview.html"

FONT_SANS = "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""))


def _safe_float(val: Any, default: float = 0.0) -> float:
    if val is None:
        return default
    try:
        if pd.isna(val):
            return default
    except Exception:
        pass
    try:
        if isinstance(val, (int, float)):
            return float(val)
        txt = str(val).strip().replace("%", "").replace("+", "").replace(",", "")
        return float(txt) if txt else default
    except Exception:
        return default


# ==============================================================================
# 1. CONSTRUCCIÓN DEL HTML MOBILE-FIRST AGRUPADO POR LIGA + TOP 5 PICKS
# ==============================================================================
def _render_edge_badge_pill(badge_txt: str) -> str:
    """Renderiza un Edge Badge con `white-space: nowrap` y paleta semántica oscura."""
    if "LOW-XG DOG" in badge_txt:
        bg, brd, col = "rgba(56,189,248,0.15)", "#38bdf8", "#7dd3fc"
    elif "BTTS + OVER" in badge_txt:
        bg, brd, col = "rgba(245,158,11,0.16)", "#f59e0b", "#fcd34d"
    elif "FATIGA" in badge_txt:
        bg, brd, col = "rgba(244,63,94,0.16)", "#f43f5e", "#fda4af"
    else:
        bg, brd, col = "rgba(0,245,212,0.14)", "#00f5d4", "#5eead4"

    return (
        f'<span style="display:inline-block; white-space:nowrap; background:{bg}; '
        f'border:1px solid {brd}; color:{col}; border-radius:999px; padding:3px 9px; '
        f'font-family:{FONT_SANS}; font-size:10.5px; font-weight:800; '
        f'letter-spacing:0.3px; margin:2px 4px 2px 0;">{_esc(badge_txt)}</span>'
    )


def _render_baja_pill(club: str, item_baja: Dict[str, Any]) -> str:
    est = str(item_baja.get("estado", "OUT")).upper()
    jug = str(item_baja.get("jugador", ""))
    pos = str(item_baja.get("posicion", ""))
    if est == "SUSP":
        bg, brd, col = "rgba(245,158,11,0.15)", "#d97706", "#fbbf24"
    elif est == "DUDA":
        bg, brd, col = "rgba(148,163,184,0.16)", "#64748b", "#cbd5e1"
    else:
        bg, brd, col = "rgba(244,63,94,0.15)", "#e11d48", "#fda4af"

    return (
        f'<span style="display:inline-block; white-space:nowrap; background:{bg}; '
        f'border:1px solid {brd}; color:{col}; border-radius:6px; padding:2px 7px; '
        f'font-family:{FONT_SANS}; font-size:10.5px; font-weight:700; margin:2px 4px 2px 0;">'
        f'{_esc(club)}: {_esc(jug)} ({_esc(pos)} · {_esc(est)})</span>'
    )


def construir_html_reporte_europa(
    paquete_sim: Dict[str, Any],
    modo_pdf: bool = False,
) -> str:
    """
    Construye el HTML oscuro Mobile-First para el correo de Resend y para el
    renderizador PDF de WeasyPrint:
      - Arriba: Cuadro '🏆 TOP 5 PICKS DE EUROPA'.
      - Cuerpo: Tarjetas oscuras agrupadas por liga ('Premier League', 'LaLiga',
        'Serie A', 'Bundesliga', 'Ligue 1') con escudos oficiales ESPN, marcador
        proyectado decimal, bajas, fatiga y mercados completos.
    """
    resultados: List[Dict[str, Any]] = paquete_sim.get("resultados", [])
    top_5_picks: List[Dict[str, Any]] = paquete_sim.get("top_5_picks", [])
    promedios_liga: Dict[str, float] = paquete_sim.get("promedios_liga", {})

    ahora_cst = datetime.now(timezone.utc).astimezone(TZ_CST).strftime("%d/%m/%Y · %H:%M CST")
    total_partidos = len(resultados)
    total_ev_pos = sum(
        1 for r in resultados if float(r["mejor_pick"]["ev_pct"]) > 0.0
    )

    # ------------------------------------------------------------------
    # CUADRO SUPERIOR: 🏆 TOP 5 PICKS DE EUROPA
    # ------------------------------------------------------------------
    filas_top5_html = ""
    for idx, pk in enumerate(top_5_picks, start=1):
        borde_inf = "border-bottom:1px solid #21262d;" if idx < len(top_5_picks) else ""
        badges_html = "".join(_render_edge_badge_pill(b) for b in pk.get("edge_badges", []))
        ev_val = float(pk["ev_pct"])
        ev_col = "#00f5d4" if ev_val > 0 else "#94a3b8"

        filas_top5_html += (
            f'<div style="padding:11px 6px; {borde_inf}">'
            f'  <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">'
            f'    <div style="font-size:13.5px; font-weight:800; color:#f8fafc;">'
            f'      <span style="color:#00f5d4; margin-right:6px;">#{idx}</span>'
            f'      <img src="{_esc(pk["logo_url"])}" alt="logo" width="20" height="20" '
            f'           style="width:20px; height:20px; vertical-align:middle; margin-right:6px; border:0;">'
            f'      <span style="display:inline-block; white-space:nowrap; background:#0d1117; border:1px solid #30363d; '
            f'           color:#94a3b8; border-radius:4px; padding:1px 6px; font-size:10px; font-weight:700; margin-right:5px;">'
            f'        {_esc(pk.get("familia", "MERCADO"))}</span>'
            f'      <span>{_esc(pk["seleccion"])}</span>'
            f'      <span style="white-space:nowrap; color:#38bdf8; font-size:12px; font-weight:700; margin-left:4px;">'
            f'        @ {pk["cuota_mercado"]:.2f}</span>'
            f'    </div>'
            f'    <div style="display:inline-block; white-space:nowrap; background:rgba(0,245,212,0.12); '
            f'         border:1px solid #00f5d4; color:{ev_col}; border-radius:6px; padding:3px 9px; '
            f'         font-size:11.5px; font-weight:800;">'
            f'      Prob: {pk["prob_pct"]:.1f}% · {ev_val:+.1f}% EV'
            f'    </div>'
            f'  </div>'
            f'  <div style="font-size:11.5px; color:#94a3b8; margin-top:4px; padding-left:24px;">'
            f'    <span style="white-space:nowrap; color:#cbd5e1; font-weight:700;">'
            f'      {_esc(pk["flag"])} {_esc(pk["liga"])}</span> · '
            f'    {_esc(pk["partido"])} ({_esc(pk["fecha_cst"])}) · '
            f'    <span style="white-space:nowrap; color:#00f5d4; font-weight:700;">'
            f'      Proy: {_esc(pk["marcador_proyectado"])}</span>'
            f'  </div>'
            + (f'  <div style="margin-top:5px; padding-left:24px;">{badges_html}</div>' if badges_html else "")
            + '</div>'
        )

    cuadro_top5_html = (
        f'<div style="background:linear-gradient(145deg,#131c2e 0%,#0f172a 100%); '
        f'border:2px solid #00f5d4; border-radius:12px; padding:16px 16px 12px 16px; '
        f'margin-bottom:24px; box-shadow:0 8px 24px rgba(0,245,212,0.10);">'
        f'  <div style="font-size:14px; font-weight:900; color:#00f5d4; letter-spacing:0.7px; '
        f'       text-transform:uppercase; border-bottom:1px solid #263248; padding-bottom:9px; margin-bottom:6px;">'
        f'    🏆 TOP 5 PICKS DE EUROPA · MEJORES OPORTUNIDADES GLOBALES (5,000 SIMS)'
        f'  </div>'
        f'  {filas_top5_html}'
        f'</div>'
    )

    # ------------------------------------------------------------------
    # SECCIONES AGRUPADAS POR CADA UNA DE LAS 5 LIGAS EUROPEAS
    # ------------------------------------------------------------------
    bloques_ligas_html = ""
    for lc, cfg in LEAGUES_CONFIG.items():
        partidos_liga = [r for r in resultados if r["liga_code"] == lc]
        if not partidos_liga:
            continue

        accent = cfg["accent_color"]
        avg_gf = float(promedios_liga.get(lc, cfg["default_avg_gf"]))
        league_logo = cfg["espn_league_logo"]

        header_liga_html = (
            f'<div style="background:#161b22; border-left:4px solid {accent}; '
            f'border-top:1px solid #30363d; border-right:1px solid #30363d; border-bottom:1px solid #30363d; '
            f'border-radius:10px; padding:11px 14px; margin:24px 0 12px 0; '
            f'display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">'
            f'  <div style="font-size:15px; font-weight:900; color:#f8fafc; letter-spacing:0.5px;">'
            f'    <img src="{_esc(league_logo)}" alt="{_esc(cfg["name"])}" width="24" height="24" '
            f'         style="width:24px; height:24px; vertical-align:middle; margin-right:8px; border:0;">'
            f'    {_esc(cfg["flag"])} {_esc(cfg["name"]).upper()}'
            f'  </div>'
            f'  <div style="white-space:nowrap; font-size:11.5px; color:#94a3b8; font-weight:600;">'
            f'    Media Liga: <b style="color:{accent};">{avg_gf * 2:.2f} goles/partido</b> · '
            f'    {len(partidos_liga)} encuentros'
            f'  </div>'
            f'</div>'
        )

        tarjetas_liga = ""
        for r in partidos_liga:
            loc = r["local"]
            vis = r["visitante"]
            mm = r["mercados_map"]
            mp = r["mejor_pick"]

            badges_partido_html = "".join(_render_edge_badge_pill(b) for b in r["edge_badges"])
            if not badges_partido_html:
                badges_partido_html = (
                    f'<span style="display:inline-block; white-space:nowrap; background:#0d1117; '
                    f'border:1px solid #30363d; color:#94a3b8; border-radius:999px; padding:2px 8px; '
                    f'font-size:10.5px; font-weight:700;">⚙️ LÍNEA EFICIENTE</span>'
                )

            # Bajas reportadas por ESPN + días de descanso
            pills_bajas: List[str] = []
            for item_b in (r.get("bajas_local") or [])[:3]:
                pills_bajas.append(_render_baja_pill(loc, item_b))
            for item_b in (r.get("bajas_visitante") or [])[:3]:
                pills_bajas.append(_render_baja_pill(vis, item_b))

            if pills_bajas:
                html_bajas = "".join(pills_bajas)
            else:
                html_bajas = (
                    '<span style="color:#94a3b8; font-size:11px;">'
                    'Sin bajas titulares críticas reportadas por ESPN</span>'
                )

            desc_loc_col = "#fda4af" if r["fatiga_local"] else "#86efac"
            desc_vis_col = "#fda4af" if r["fatiga_visitante"] else "#86efac"

            # Mercados clave con cuotas decimales y +EV (Moneyline ML 1X2 explícito + derivados)
            m_1 = mm["ML_1"]
            m_x = mm["ML_X"]
            m_2 = mm["ML_2"]
            m_1x = mm[f"{loc} o Empate (1X)"]
            m_x2 = mm[f"{vis} o Empate (X2)"]
            m_ah_hm05 = mm[f"{loc} -0.5"]
            m_ah_hm10 = mm[f"{loc} -1.0"]
            m_ah_ap05 = mm[f"{vis} +0.5"]
            m_ah_ap10 = mm[f"{vis} +1.0"]
            m_ov25 = mm["Over 2.5 Goles"]
            m_un25 = mm["Under 2.5 Goles"]
            m_btts_s = mm["BTTS - Sí"]
            m_btts_n = mm["BTTS - No"]

            def _fmt_celda_mkt(m_obj: Dict[str, Any], label_corto: str, width_pct: str = "50%") -> str:
                ev_v = float(m_obj["ev_pct"])
                c_ev = "#00f5d4" if ev_v > 0.0 else "#94a3b8"
                bg_c = "rgba(0,245,212,0.08)" if ev_v > 0.0 else "#0d1117"
                brd_c = "rgba(0,245,212,0.40)" if ev_v > 0.0 else "#262c36"
                return (
                    f'<td style="width:{width_pct}; background:{bg_c}; border:1px solid {brd_c}; '
                    f'border-radius:6px; padding:6px 8px; vertical-align:top;">'
                    f'  <div style="font-size:10.5px; color:#cbd5e1; font-weight:700;">{_esc(label_corto)}</div>'
                    f'  <div style="margin-top:2px; font-size:11.5px; font-weight:800; color:#f8fafc;">'
                    f'    <span style="white-space:nowrap;">{m_obj["prob_pct"]:.1f}%</span> · '
                    f'    <span style="white-space:nowrap; color:#38bdf8;">@{m_obj["cuota_mercado"]:.2f}</span> · '
                    f'    <span style="white-space:nowrap; color:{c_ev};">{ev_v:+.1f}% EV</span>'
                    f'  </div>'
                    f'</td>'
                )

            mp_ev = float(mp["ev_pct"])
            mp_style = (
                "background:rgba(0,245,212,0.11); border:1px solid #00f5d4; color:#00f5d4;"
                if mp_ev > 0.0
                else "background:#0d1117; border:1px solid #30363d; color:#cbd5e1;"
            )

            tarjetas_liga += (
                f'<div style="background:#161b22; border:1px solid #30363d; border-radius:12px; '
                f'padding:14px 15px; margin-bottom:14px; page-break-inside:avoid;">'
                # Cabecera fecha + badges
                f'  <div style="display:flex; justify-content:space-between; align-items:center; '
                f'       flex-wrap:wrap; gap:6px; border-bottom:1px solid #21262d; padding-bottom:8px; margin-bottom:10px;">'
                f'    <span style="white-space:nowrap; font-size:11px; font-weight:700; color:#94a3b8;">'
                f'      🕒 {_esc(r["fecha_cst"])}</span>'
                f'    <div>{badges_partido_html}</div>'
                f'  </div>'
                # Equipos + Escudos ESPN + Marcador Proyectado Decimal
                f'  <table style="width:100%; border-collapse:collapse; margin-bottom:10px;">'
                f'    <tr>'
                f'      <td style="width:38%; text-align:left; vertical-align:middle;">'
                f'        <img src="{_esc(r["logo_local"])}" alt="{_esc(loc)}" width="28" height="28" '
                f'             style="width:28px; height:28px; vertical-align:middle; margin-right:7px; border:0;">'
                f'        <span style="font-size:14px; font-weight:800; color:#f8fafc; vertical-align:middle;">'
                f'          {_esc(loc)}</span>'
                f'      </td>'
                f'      <td style="width:24%; text-align:center; vertical-align:middle;">'
                f'        <div style="display:inline-block; white-space:nowrap; background:#0d1117; '
                f'             border:1px solid {accent}; border-radius:8px; padding:5px 11px;">'
                f'          <div style="font-size:16px; font-weight:900; color:#00f5d4; letter-spacing:0.5px;">'
                f'            {_esc(r["marcador_proyectado"])}</div>'
                f'          <div style="font-size:9.5px; color:#94a3b8; font-weight:700; text-transform:uppercase;">'
                f'            xG Tot: {r["xg_total_sim"]:.2f}</div>'
                f'        </div>'
                f'      </td>'
                f'      <td style="width:38%; text-align:right; vertical-align:middle;">'
                f'        <span style="font-size:14px; font-weight:800; color:#f8fafc; vertical-align:middle;">'
                f'          {_esc(vis)}</span>'
                f'        <img src="{_esc(r["logo_visitante"])}" alt="{_esc(vis)}" width="28" height="28" '
                f'             style="width:28px; height:28px; vertical-align:middle; margin-left:7px; border:0;">'
                f'      </td>'
                f'    </tr>'
                f'  </table>'
                # Descanso + Bajas ESPN
                f'  <div style="background:#0d1117; border:1px solid #262c36; border-left:3px solid {accent}; '
                f'       border-radius:7px; padding:7px 10px; margin-bottom:10px; font-size:11px; line-height:1.5;">'
                f'    <div style="margin-bottom:3px; color:#cbd5e1;">'
                f'      <b>Descanso:</b> '
                f'      <span style="white-space:nowrap; color:{desc_loc_col}; font-weight:700;">'
                f'        {_esc(loc)}: {r["dias_descanso_local"]}d ({_esc(r["comp_previa_local"])})</span> · '
                f'      <span style="white-space:nowrap; color:{desc_vis_col}; font-weight:700;">'
                f'        {_esc(vis)}: {r["dias_descanso_visitante"]}d ({_esc(r["comp_previa_visitante"])})</span>'
                f'    </div>'
                f'    <div><b style="color:#94a3b8;">Bajas ESPN:</b> {html_bajas}</div>'
                f'  </div>'
                # Mejor Pick Destacado (compitiendo ML 1X2, DC, AH, O/U 2.5 y BTTS en igualdad)
                f'  <div style="{mp_style} border-radius:7px; padding:8px 11px; margin-bottom:9px; font-size:12px; font-weight:800;">'
                f'    🎯 PICK MODELO [{_esc(mp.get("familia", "ML"))}]: {_esc(mp["seleccion"])} '
                f'    <span style="white-space:nowrap;">@ {mp["cuota_mercado"]:.2f}</span> · '
                f'    <span style="white-space:nowrap;">Prob: {mp["prob_pct"]:.1f}%</span> · '
                f'    <span style="white-space:nowrap;">{mp_ev:+.1f}% EV</span>'
                f'  </div>'
                # Bloque Dedicado: MONEYLINE (ML 1X2) — 3 columnas con Prob %, Cuota Decimal y +EV %
                f'  <div style="font-size:10.5px; font-weight:800; color:#00f5d4; letter-spacing:0.5px; '
                f'       text-transform:uppercase; margin:4px 0 2px 4px;">'
                f'    💰 MONEYLINE (ML 1X2)'
                f'  </div>'
                f'  <table style="width:100%; border-collapse:separate; border-spacing:5px; margin-bottom:4px;">'
                f'    <tr>'
                f'      {_fmt_celda_mkt(m_1, f"ML Local (1) · {loc}", "33.33%")}'
                f'      {_fmt_celda_mkt(m_x, "ML Empate (X)", "33.33%")}'
                f'      {_fmt_celda_mkt(m_2, f"ML Visitante (2) · {vis}", "33.33%")}'
                f'    </tr>'
                f'  </table>'
                # Grid de Doble Oportunidad, Hándicap Asiático, O/U 2.5 y BTTS
                f'  <table style="width:100%; border-collapse:separate; border-spacing:5px;">'
                f'    <tr>'
                f'      {_fmt_celda_mkt(m_1x, f"Doble Oportunidad 1X ({loc})")}'
                f'      {_fmt_celda_mkt(m_x2, f"Doble Oportunidad X2 ({vis})")}'
                f'    </tr>'
                f'    <tr>'
                f'      {_fmt_celda_mkt(m_ah_hm05, f"Hándicap Asiático {loc} -0.5")}'
                f'      {_fmt_celda_mkt(m_ah_ap05, f"Hándicap Asiático {vis} +0.5")}'
                f'    </tr>'
                f'    <tr>'
                f'      {_fmt_celda_mkt(m_ah_hm10, f"Hándicap Asiático {loc} -1.0")}'
                f'      {_fmt_celda_mkt(m_ah_ap10, f"Hándicap Asiático {vis} +1.0")}'
                f'    </tr>'
                f'    <tr>'
                f'      {_fmt_celda_mkt(m_ov25, "Total Goles: Over 2.5")}'
                f'      {_fmt_celda_mkt(m_un25, "Total Goles: Under 2.5")}'
                f'    </tr>'
                f'    <tr>'
                f'      {_fmt_celda_mkt(m_btts_s, "Ambos Anotan: BTTS - Sí")}'
                f'      {_fmt_celda_mkt(m_btts_n, "Ambos Anotan: BTTS - No")}'
                f'    </tr>'
                f'  </table>'
                f'</div>'
            )

        bloques_ligas_html += header_liga_html + tarjetas_liga

    if not bloques_ligas_html:
        bloques_ligas_html = (
            '<div style="background:#161b22; border:1px solid #30363d; border-radius:12px; '
            'padding:18px; text-align:center; color:#94a3b8; font-size:13px;">'
            '0 partidos reales programados en ESPN para la ventana de fechas consultada.'
            '</div>'
        )

    page_css = (
        "@page { size: A4; margin: 10mm; background-color: #0d1117; } "
        if modo_pdf
        else ""
    )
    max_w = "740px" if modo_pdf else "640px"

    html_completo = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>TERMINAL SHARP: EUROPE TOP 5 QUANT</title>
  <style>
    {page_css}
    body {{
      margin: 0;
      padding: 0;
      background-color: #0d1117;
      color: #f0f6fc;
      font-family: {FONT_SANS};
      -webkit-font-smoothing: antialiased;
    }}
  </style>
</head>
<body style="margin:0; padding:16px 10px; background-color:#0d1117; color:#f0f6fc; font-family:{FONT_SANS};">
  <div style="max-width:{max_w}; margin:0 auto;">
    <!-- CABECERA TERMINAL SHARP -->
    <div style="background:linear-gradient(135deg,#0f172a 0%,#1e293b 100%); border:1px solid rgba(0,245,212,0.35); border-top:3px solid #00f5d4; border-radius:14px; padding:18px 18px 14px 18px; margin-bottom:18px;">
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
        <span style="display:inline-block; white-space:nowrap; background:rgba(0,245,212,0.12); border:1px solid #00f5d4; color:#00f5d4; border-radius:999px; padding:3px 10px; font-size:10.5px; font-weight:800; letter-spacing:0.8px;">
          ● POISSON BIVARIADO · DIXON-COLES · {N_ITERACIONES_MC:,} SIMS
        </span>
        <span style="white-space:nowrap; font-size:11px; color:#94a3b8; font-weight:600;">{_esc(ahora_cst)}</span>
      </div>
      <h1 style="margin:10px 0 4px 0; font-size:20px; font-weight:900; color:#f8fafc; letter-spacing:0.6px;">
        ⚽ TERMINAL SHARP: EUROPE TOP 5 QUANT
      </h1>
      <p style="margin:0; font-size:12.5px; color:#94a3b8; line-height:1.45;">
        Premier League · LaLiga · Serie A · Bundesliga · Ligue 1 | Ratings xG/xGA aislados por liga, fatiga UEFA y bajas ESPN.
      </p>
      <div style="margin-top:11px; padding-top:9px; border-top:1px solid #263248; font-size:11.5px; color:#cbd5e1;">
        <span style="white-space:nowrap; margin-right:12px;">Partidos Analizados: <b style="color:#00f5d4;">{total_partidos}</b></span>
        <span style="white-space:nowrap; margin-right:12px;">Señales +EV: <b style="color:#00f5d4;">{total_ev_pos}</b></span>
        <span style="white-space:nowrap;">Adjuntos: <b style="color:#38bdf8;">PDF + Excel 4 Pestañas</b></span>
      </div>
    </div>

    {cuadro_top5_html}
    {bloques_ligas_html}

    <div style="text-align:center; font-size:11px; color:#64748b; padding:18px 8px 8px 8px; border-top:1px solid #21262d; margin-top:20px;">
      TERMINAL SHARP: EUROPE TOP 5 QUANT · Motor Bivariado Poisson / Dixon-Coles ({N_ITERACIONES_MC:,} iteraciones por partido) · Reporte Automatizado
    </div>
  </div>
</body>
</html>"""
    return html_completo


# ==============================================================================
# 2. GENERACIÓN DE PDF CON WEASYPRINT (+ FALLBACK MULTI-PLATAFORMA)
# ==============================================================================
def _limpiar_ascii_pdf(texto: str) -> str:
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", str(texto or ""))
        if unicodedata.category(c) != "Mn"
    )
    return "".join(c if 32 <= ord(c) <= 126 else " " for c in sin_tildes)


def generar_pdf_weasyprint_europa(
    paquete_sim: Dict[str, Any],
    guardar_en_disco: bool = True,
) -> Tuple[Optional[bytes], Optional[str]]:
    """
    Renderiza el reporte PDF oscuro 'Terminal_Sharp_Europa_Briefing.pdf' usando
    WeasyPrint de forma nativa (con respaldo ReportLab / FPDF2 en caso de que el
    entorno local no disponga de binarios GTK/Pango).
    """
    html_pdf = construir_html_reporte_europa(paquete_sim, modo_pdf=True)
    pdf_bytes: Optional[bytes] = None

    # 1) Motor primario solicitado: WeasyPrint
    try:
        from weasyprint import HTML  # type: ignore

        pdf_bytes = HTML(string=html_pdf).write_pdf()
    except Exception as exc_wp:
        print(f"[INFO] WeasyPrint no disponible en este entorno ({exc_wp}); activando respaldo PDF vectorial.")

    # 2) Respaldo ReportLab si WeasyPrint no tiene librerías del SO local
    if not pdf_bytes:
        lineas_resumen: List[str] = [
            "TERMINAL SHARP: EUROPE TOP 5 QUANT - BRIEFING EJECUTIVO (5,000 SIMS)",
            "=" * 82,
            "TOP 5 PICKS DE EUROPA:",
        ]
        for idx, pk in enumerate(paquete_sim.get("top_5_picks", []), start=1):
            lineas_resumen.append(
                f" #{idx} [{pk['liga']}] {pk['partido']} (Proy {pk['marcador_proyectado']}) -> "
                f"{pk['seleccion']} @ {pk['cuota_mercado']:.2f} | Prob {pk['prob_pct']:.1f}% | EV {pk['ev_pct']:+.1f}%"
            )
        lineas_resumen.append("-" * 82)
        for r in paquete_sim.get("resultados", []):
            mp = r["mejor_pick"]
            mm = r["mercados_map"]
            ml1, mlx, ml2 = mm["ML_1"], mm["ML_X"], mm["ML_2"]
            lineas_resumen.append(
                f"[{r['liga']}] {r['fecha_cst']} | {r['partido']} | Proy: {r['marcador_proyectado']}"
            )
            lineas_resumen.append(
                f"   ML (1X2): 1={ml1['prob_pct']:.1f}% (@{ml1['cuota_mercado']:.2f}, {ml1['ev_pct']:+.1f}% EV) | "
                f"X={mlx['prob_pct']:.1f}% (@{mlx['cuota_mercado']:.2f}, {mlx['ev_pct']:+.1f}% EV) | "
                f"2={ml2['prob_pct']:.1f}% (@{ml2['cuota_mercado']:.2f}, {ml2['ev_pct']:+.1f}% EV)"
            )
            lineas_resumen.append(
                f"   Pick [{mp.get('familia', 'ML')}]: {mp['seleccion']} @ {mp['cuota_mercado']:.2f} "
                f"(Prob {mp['prob_pct']:.1f}% | EV {mp['ev_pct']:+.1f}%) | {r['edge_badges_str']}"
            )

        try:
            from reportlab.lib.pagesizes import A4  # type: ignore
            from reportlab.pdfgen import canvas  # type: ignore

            buf = io.BytesIO()
            c = canvas.Canvas(buf, pagesize=A4)
            _, height = A4
            y = height - 36
            for ln in lineas_resumen:
                if y < 36:
                    c.showPage()
                    y = height - 36
                c.setFont("Courier-Bold" if ln.startswith(("[", "TERMINAL", "TOP")) else "Courier", 8.2)
                c.drawString(28, y, _limpiar_ascii_pdf(ln)[:105])
                y -= 13
            c.save()
            pdf_bytes = buf.getvalue()
        except Exception:
            try:
                from fpdf import FPDF  # type: ignore

                pdf = FPDF(orientation="P", unit="mm", format="A4")
                pdf.set_auto_page_break(auto=True, margin=12)
                pdf.add_page()
                pdf.set_font("Courier", "B", 9)
                for ln in lineas_resumen:
                    pdf.multi_cell(0, 4.8, _limpiar_ascii_pdf(ln))
                raw_out = pdf.output()
                pdf_bytes = bytes(raw_out) if isinstance(raw_out, (bytes, bytearray)) else str(raw_out).encode("latin-1", errors="ignore")
            except Exception:
                pdf_bytes = None

    if pdf_bytes and guardar_en_disco:
        try:
            with open(PDF_ATTACHMENT_FILENAME, "wb") as f_out:
                f_out.write(pdf_bytes)
        except Exception:
            pass

    if pdf_bytes:
        return pdf_bytes, base64.b64encode(pdf_bytes).decode("utf-8")
    return None, None


# ==============================================================================
# 3. EXCEL INSTITUCIONAL 'eu_quant_projections.xlsx' (4 PESTAÑAS + FORMATO COND.)
# ==============================================================================
def _estilizar_hoja_excel_eu(ws: Any) -> None:
    """
    Aplica estilizado Cyber-Quant profesional, autoajuste de columnas, congelado
    de encabezado y formato condicional nativo de openpyxl en la pestaña dada.
    """
    max_r = ws.max_row
    max_c = ws.max_column
    if max_r < 1 or max_c < 1:
        return

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    header_fill = PatternFill(start_color="0D1117", end_color="0D1117", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="00F5D4")

    zebra_even = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    zebra_odd = PatternFill(start_color="EEF2F6", end_color="EEF2F6", fill_type="solid")

    high_prob_fill = PatternFill(start_color="D1FAE5", end_color="D1FAE5", fill_type="solid")
    high_prob_font = Font(name="Calibri", size=10, bold=True, color="065F46")

    pos_ev_fill = PatternFill(start_color="CCFBF1", end_color="CCFBF1", fill_type="solid")
    pos_ev_font = Font(name="Calibri", size=10, bold=True, color="0F766E")

    neg_ev_fill = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")
    neg_ev_font = Font(name="Calibri", size=10, bold=False, color="991B1B")

    hit_fill = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    hit_font = Font(name="Calibri", size=10, bold=True, color="166534")

    fatiga_fill = PatternFill(start_color="FFE4E6", end_color="FFE4E6", fill_type="solid")
    fatiga_font = Font(name="Calibri", size=10, bold=True, color="BE123C")

    thin_side = Side(border_style="thin", color="CBD5E1")
    header_bottom = Side(border_style="medium", color="00F5D4")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
    header_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=header_bottom)

    prob_cols: List[int] = []
    ev_cols: List[int] = []
    res_cols: List[int] = []
    fatiga_cols: List[int] = []

    ws.row_dimensions[1].height = 24
    for c_idx in range(1, max_c + 1):
        hdr = ws.cell(row=1, column=c_idx)
        txt = str(hdr.value or "").strip()
        hdr.fill = header_fill
        hdr.font = header_font
        hdr.border = header_border
        hdr.alignment = Alignment(horizontal="center", vertical="center")

        if "Prob_" in txt or (
            txt.endswith("_%")
            and "EV" not in txt
            and "Penalizacion" not in txt
            and "Vulnerabilidad" not in txt
        ):
            prob_cols.append(c_idx)
        elif "EV_" in txt or txt == "EV_%":
            ev_cols.append(c_idx)
        elif txt in ("Resultado_Pick", "Senal_Valor"):
            res_cols.append(c_idx)
        elif "Fatiga" in txt:
            fatiga_cols.append(c_idx)

    for r_idx in range(2, max_r + 1):
        ws.row_dimensions[r_idx].height = 19
        base_fill = zebra_even if (r_idx % 2 == 0) else zebra_odd
        for c_idx in range(1, max_c + 1):
            cell = ws.cell(row=r_idx, column=c_idx)
            cell.fill = base_fill
            cell.border = cell_border
            cell.font = Font(name="Calibri", size=10, color="0F172A")

            val_str = str(cell.value or "").strip()
            val_num = _safe_float(cell.value, -9999.0)

            if isinstance(cell.value, (int, float)):
                cell.alignment = Alignment(horizontal="right", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

            if c_idx in prob_cols and val_num >= 58.0:
                cell.fill = high_prob_fill
                cell.font = high_prob_font
            elif c_idx in ev_cols and val_num != -9999.0:
                if val_num > 0.0:
                    cell.fill = pos_ev_fill
                    cell.font = pos_ev_font
                elif val_num < -4.0:
                    cell.fill = neg_ev_fill
                    cell.font = neg_ev_font
            elif c_idx in res_cols and ("HIT" in val_str or "+EV" in val_str):
                cell.fill = hit_fill
                cell.font = hit_font
            elif c_idx in fatiga_cols and "SÍ" in val_str:
                cell.fill = fatiga_fill
                cell.font = fatiga_font

    # Reglas dinámicas de Formato Condicional nativo en Excel (openpyxl)
    if max_r >= 2:
        for c_idx in prob_cols:
            col_let = get_column_letter(c_idx)
            rng = f"{col_let}2:{col_let}{max_r}"
            ws.conditional_formatting.add(
                rng,
                ColorScaleRule(
                    start_type="num", start_value=25, start_color="F8FAFC",
                    mid_type="num", mid_value=55, mid_color="A7F3D0",
                    end_type="num", end_value=82, end_color="10B981",
                ),
            )
        for c_idx in ev_cols:
            col_let = get_column_letter(c_idx)
            rng = f"{col_let}2:{col_let}{max_r}"
            ws.conditional_formatting.add(
                rng,
                CellIsRule(
                    operator="greaterThan",
                    formula=["0"],
                    stopIfTrue=False,
                    fill=pos_ev_fill,
                    font=pos_ev_font,
                ),
            )

    # Autoajuste de ancho de columnas
    for c_idx in range(1, max_c + 1):
        col_let = get_column_letter(c_idx)
        max_len = max(
            len(str(ws.cell(row=r_i, column=c_idx).value or ""))
            for r_i in range(1, min(max_r + 1, 250))
        )
        ws.column_dimensions[col_let].width = max(12, min(48, max_len + 4))


def generar_excel_proyecciones_europa(
    paquete_sim: Dict[str, Any],
    df_audit: Optional[pd.DataFrame] = None,
    ruta_salida: str = EXCEL_ATTACHMENT_FILENAME,
    guardar_en_disco: bool = True,
) -> Tuple[bytes, str]:
    """
    Construye el libro Excel 'eu_quant_projections.xlsx' con las 4 pestañas
    institucionales requeridas:
      1. 'Rankings_Probabilidad' (ordenada de MAYOR a MENOR 'Prob_Modelo_%')
      2. 'Proyecciones_Partidos'
      3. 'Bajas_y_Descanso'
      4. 'Audit_Log'
    """
    df_rankings: pd.DataFrame = paquete_sim["df_rankings"].copy()
    if not df_rankings.empty and "Prob_Modelo_%" in df_rankings.columns:
        df_rankings = df_rankings.sort_values(
            by=["Prob_Modelo_%", "EV_%"], ascending=[False, False]
        ).reset_index(drop=True)
        df_rankings["Rank"] = range(1, len(df_rankings) + 1)

    df_partidos: pd.DataFrame = paquete_sim["df_partidos"].copy()
    df_bajas: pd.DataFrame = paquete_sim["df_bajas"].copy()
    df_audit_tab: pd.DataFrame = df_audit.copy() if df_audit is not None else cargar_audit_log_df()

    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df_rankings.to_excel(writer, index=False, sheet_name="Rankings_Probabilidad")
        df_partidos.to_excel(writer, index=False, sheet_name="Proyecciones_Partidos")
        df_bajas.to_excel(writer, index=False, sheet_name="Bajas_y_Descanso")
        df_audit_tab.to_excel(writer, index=False, sheet_name="Audit_Log")

        for sh_name in (
            "Rankings_Probabilidad",
            "Proyecciones_Partidos",
            "Bajas_y_Descanso",
            "Audit_Log",
        ):
            if sh_name in writer.sheets:
                _estilizar_hoja_excel_eu(writer.sheets[sh_name])

    buffer.seek(0)
    raw_bytes = buffer.getvalue()
    if guardar_en_disco:
        try:
            with open(ruta_salida, "wb") as f_xl:
                f_xl.write(raw_bytes)
        except Exception:
            pass

    return raw_bytes, base64.b64encode(raw_bytes).decode("utf-8")


# ==============================================================================
# 4. ORQUESTADOR DE ENVÍO POR RESEND (HTML + PDF WEASYPRINT + EXCEL ADJUNTO)
# ==============================================================================
def enviar_reporte_resend_europa(dias_adelante: int = 5) -> Dict[str, Any]:
    """
    Ejecuta el flujo completo de extremo a extremo:
      1. Ingesta multi-liga ESPN + 5,000 simulaciones Poisson / Dixon-Coles.
      2. Renderizado del correo HTML oscuro agrupado por liga con '🏆 TOP 5 PICKS DE EUROPA'.
      3. Renderizado del PDF vía WeasyPrint y del Excel 'eu_quant_projections.xlsx'.
      4. Envío por Resend adjuntando tanto el PDF como el Excel.
    """
    paquete_sim = ejecutar_simulacion_jornada_eu(dias_adelante=dias_adelante)
    df_audit = cargar_audit_log_df()

    html_email = construir_html_reporte_europa(paquete_sim, modo_pdf=False)
    try:
        with open(HTML_PREVIEW_FILENAME, "w", encoding="utf-8") as f_html:
            f_html.write(html_email)
    except Exception:
        pass

    _, pdf_b64 = generar_pdf_weasyprint_europa(paquete_sim, guardar_en_disco=True)
    _, excel_b64 = generar_excel_proyecciones_europa(
        paquete_sim,
        df_audit=df_audit,
        ruta_salida=EXCEL_ATTACHMENT_FILENAME,
        guardar_en_disco=True,
    )

    resultados = paquete_sim["resultados"]
    top_5 = paquete_sim["top_5_picks"]
    print(
        f"[TERMINAL SHARP EUROPA] Partidos simulados: {len(resultados)} | "
        f"Top 5 Picks: {len(top_5)} | PDF: {bool(pdf_b64)} | Excel: {bool(excel_b64)}"
    )
    for idx, pk in enumerate(top_5, start=1):
        print(
            f"  Pick #{idx}: [{pk['liga']}] {pk['partido']} ({pk['marcador_proyectado']}) -> "
            f"{pk['seleccion']} @ {pk['cuota_mercado']:.2f} | Prob: {pk['prob_pct']:.1f}% | EV: {pk['ev_pct']:+.1f}%"
        )

    resend_api_key = os.environ.get("RESEND_API_KEY", "").strip()
    to_email_raw = (
        os.environ.get("TO_EMAIL", "").strip()
        or os.environ.get("EMAIL_TO", "").strip()
        or os.environ.get("RESEND_TO_EMAIL", "").strip()
    )
    from_email = (
        os.environ.get("FROM_EMAIL", "").strip()
        or "Terminal Sharp Europa <onboarding@resend.dev>"
    )

    if not resend_api_key or not to_email_raw:
        print(
            "[DRY-RUN] RESEND_API_KEY o TO_EMAIL no configuradas en variables de entorno. "
            f"HTML, PDF y '{EXCEL_ATTACHMENT_FILENAME}' generados exitosamente en disco."
        )
        return {
            "enviado": False,
            "partidos": len(resultados),
            "top_5_picks": top_5,
            "pdf_generado": bool(pdf_b64),
            "excel_generado": bool(excel_b64),
        }

    destinatarios = [e.strip() for e in to_email_raw.split(",") if e.strip()]
    fecha_lbl = datetime.now(timezone.utc).astimezone(TZ_CST).strftime("%d/%m")
    payload: Dict[str, Any] = {
        "from": from_email,
        "to": destinatarios,
        "subject": f"⚽ TERMINAL SHARP: EUROPE TOP 5 QUANT ({fecha_lbl}) | 🏆 Top 5 Picks & 5,000 Sims",
        "html": html_email,
    }

    adjuntos: List[Dict[str, str]] = []
    if pdf_b64:
        adjuntos.append({"filename": PDF_ATTACHMENT_FILENAME, "content": pdf_b64})
    if excel_b64:
        adjuntos.append({"filename": EXCEL_ATTACHMENT_FILENAME, "content": excel_b64})
    if adjuntos:
        payload["attachments"] = adjuntos

    headers = {
        "Authorization": f"Bearer {resend_api_key}",
        "Content-Type": "application/json",
    }
    resp = requests.post(RESEND_API_URL, headers=headers, json=payload, timeout=25)
    if resp.status_code in (200, 201, 202):
        r_json = resp.json()
        print(f"[OK] Reporte Europa Top 5 enviado vía Resend. ID: {r_json.get('id')}")
        return {
            "enviado": True,
            "id": r_json.get("id"),
            "partidos": len(resultados),
            "pdf_adjunto": bool(pdf_b64),
            "excel_adjunto": bool(excel_b64),
        }

    raise RuntimeError(f"Error en Resend API (HTTP {resp.status_code}): {resp.text}")


if __name__ == "__main__":
    enviar_reporte_resend_europa()
