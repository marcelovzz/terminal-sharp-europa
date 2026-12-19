#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
 MÓDULO 4A: styles.py
 TERMINAL SHARP: EUROPE TOP 5 QUANT
 ------------------------------------------------------------------------------
 Sistema visual Cyber-Quant UI (Glassmorphism oscuro, Orbitron, JetBrains Mono,
 Inter, tarjetas de partido con escudos oficiales ESPN CDN, marcador decimal,
 Edge Badges con white-space: nowrap y spotlight de Top 5 Picks de Europa).
================================================================================
"""

from __future__ import annotations

import html
from typing import Any, Dict, List

import streamlit as st


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""))


def inject_cyber_quant_eu_css() -> None:
    """Inyecta la hoja de estilos Cyber-Quant para las 5 grandes ligas europeas."""
    st.markdown(
        """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500;600;700;800&family=Orbitron:wght@600;700;800;900&display=swap');

:root {
    --bg-void: #050811;
    --bg-panel: rgba(13, 20, 38, 0.84);
    --bg-card: rgba(16, 24, 44, 0.88);
    --neon-cyan: #00F5D4;
    --neon-blue: #38BDF8;
    --neon-emerald: #10B981;
    --neon-amber: #F59E0B;
    --neon-crimson: #F43F5E;
    --text-primary: #F8FAFC;
    --text-secondary: #94A3B8;
    --border-glass: rgba(0, 245, 212, 0.24);
}

.stApp {
    background-color: var(--bg-void);
    background-image:
        radial-gradient(circle at 10% 10%, rgba(0, 245, 212, 0.08) 0%, transparent 38%),
        radial-gradient(circle at 88% 12%, rgba(56, 189, 248, 0.08) 0%, transparent 40%),
        radial-gradient(circle at 50% 92%, rgba(139, 92, 246, 0.06) 0%, transparent 45%),
        linear-gradient(180deg, #050811 0%, #080E1C 50%, #050811 100%);
    color: var(--text-primary);
    font-family: 'Inter', sans-serif;
}

section[data-testid="stSidebar"] {
    background: rgba(8, 13, 26, 0.95) !important;
    border-right: 1px solid rgba(0, 245, 212, 0.20);
}

h1, h2, h3, .font-orbitron {
    font-family: 'Orbitron', sans-serif !important;
    letter-spacing: 0.05em;
}

button[data-baseweb="tab"] {
    font-family: 'Orbitron', sans-serif !important;
    font-size: 0.84rem !important;
    font-weight: 800 !important;
    letter-spacing: 0.05em !important;
    color: #94A3B8 !important;
    background: rgba(11, 18, 35, 0.72) !important;
    border-radius: 10px 10px 0 0 !important;
    padding: 10px 18px !important;
    margin-right: 6px !important;
}

button[data-baseweb="tab"][aria-selected="true"] {
    color: #00F5D4 !important;
    background: rgba(0, 245, 212, 0.14) !important;
    border-bottom: 3px solid #00F5D4 !important;
}

.eu-hero-header {
    background: linear-gradient(135deg, rgba(11, 18, 35, 0.95) 0%, rgba(18, 29, 54, 0.88) 100%);
    border: 1px solid rgba(0, 245, 212, 0.32);
    border-radius: 16px;
    padding: 20px 24px;
    margin-bottom: 18px;
    box-shadow: 0 12px 34px rgba(0, 0, 0, 0.55), 0 0 24px rgba(0, 245, 212, 0.07);
    position: relative;
    overflow: hidden;
}

.eu-hero-header::before {
    content: "";
    position: absolute;
    top: 0; left: 0; right: 0; height: 3px;
    background: linear-gradient(90deg, #00F5D4, #38BDF8, #FB7185, #EF4444, #00F5D4);
}

.eu-syndicate-pill {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    white-space: nowrap;
    background: rgba(0, 245, 212, 0.11);
    border: 1px solid rgba(0, 245, 212, 0.38);
    color: #00F5D4;
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.74rem;
    font-weight: 700;
    padding: 4px 12px;
    border-radius: 999px;
    text-transform: uppercase;
}

.eu-hero-title {
    font-family: 'Orbitron', sans-serif;
    font-size: 1.72rem;
    font-weight: 900;
    color: #F8FAFC;
    margin: 8px 0 4px 0;
    letter-spacing: 0.06em;
}

.eu-telemetry-bar {
    display: flex;
    gap: 10px;
    flex-wrap: wrap;
    margin-top: 14px;
    padding-top: 12px;
    border-top: 1px solid rgba(148, 163, 184, 0.16);
}

.eu-telemetry-item {
    white-space: nowrap;
    background: rgba(5, 8, 17, 0.78);
    border: 1px solid rgba(148, 163, 184, 0.24);
    border-radius: 8px;
    padding: 5px 11px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.75rem;
    color: #CBD5E1;
}

.eu-telemetry-item strong {
    color: #00F5D4;
}

.eu-top5-box {
    background: linear-gradient(150deg, rgba(14, 23, 43, 0.96) 0%, rgba(9, 14, 28, 0.96) 100%);
    border: 2px solid #00F5D4;
    border-radius: 14px;
    padding: 16px 18px;
    margin-bottom: 22px;
    box-shadow: 0 10px 28px rgba(0, 245, 212, 0.09);
}

.eu-league-banner {
    background: rgba(16, 24, 44, 0.92);
    border: 1px solid rgba(148, 163, 184, 0.22);
    border-radius: 12px;
    padding: 11px 16px;
    margin: 20px 0 12px 0;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px;
}

.eu-match-card {
    background: linear-gradient(160deg, rgba(17, 25, 45, 0.94) 0%, rgba(11, 16, 30, 0.96) 100%);
    border: 1px solid rgba(148, 163, 184, 0.22);
    border-radius: 14px;
    padding: 16px;
    margin-bottom: 14px;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.42);
}

.eu-badge-nowrap {
    display: inline-block;
    white-space: nowrap;
    border-radius: 999px;
    padding: 3px 10px;
    font-family: 'Inter', sans-serif;
    font-size: 0.72rem;
    font-weight: 800;
    margin: 2px 5px 2px 0;
}

.eu-score-box {
    display: inline-block;
    white-space: nowrap;
    background: #070B16;
    border: 1px solid rgba(0, 245, 212, 0.45);
    border-radius: 10px;
    padding: 6px 14px;
    text-align: center;
}

.eu-score-num {
    font-family: 'JetBrains Mono', monospace;
    font-size: 1.25rem;
    font-weight: 800;
    color: #00F5D4;
}
</style>
        """,
        unsafe_allow_html=True,
    )


def render_hero_header_eu(
    total_partidos: int,
    total_ev_pos: int,
    total_badges: int,
    timestamp_utc: str,
) -> None:
    """Renderiza el encabezado maestro Cyber-Quant con telemetría en vivo."""
    st.markdown(
        f"""
<div class="eu-hero-header">
  <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
    <span class="eu-syndicate-pill">● BIVARIATE POISSON · DIXON-COLES · 5,000 ITERACIONES</span>
    <span style="white-space:nowrap; font-family:'JetBrains Mono',monospace; font-size:0.75rem; color:#94A3B8;">
      SYNC ESPN: {_esc(timestamp_utc)}
    </span>
  </div>
  <div class="eu-hero-title">⚽ TERMINAL SHARP: EUROPE TOP 5 QUANT</div>
  <div style="color:#94A3B8; font-size:0.90rem;">
    Premier League · LaLiga · Serie A · Bundesliga · Ligue 1 — Ratings xG/xGA aislados por liga, fatiga UEFA entre semana y bajas ESPN.
  </div>
  <div class="eu-telemetry-bar">
    <span class="eu-telemetry-item">Partidos Jornada: <strong>{total_partidos}</strong></span>
    <span class="eu-telemetry-item">Simulaciones Totales: <strong>{total_partidos * 5000:,}</strong></span>
    <span class="eu-telemetry-item">Oportunidades +EV: <strong>{total_ev_pos}</strong></span>
    <span class="eu-telemetry-item">Edge Badges Activos: <strong>{total_badges}</strong></span>
  </div>
</div>
        """,
        unsafe_allow_html=True,
    )


def _badge_html(badge_txt: str) -> str:
    if "LOW-XG DOG" in badge_txt:
        style = "background:rgba(56,189,248,0.16); border:1px solid #38BDF8; color:#7DD3FC;"
    elif "BTTS + OVER" in badge_txt:
        style = "background:rgba(245,158,11,0.16); border:1px solid #F59E0B; color:#FCD34D;"
    elif "FATIGA" in badge_txt:
        style = "background:rgba(244,63,94,0.16); border:1px solid #F43F5E; color:#FDA4AF;"
    else:
        style = "background:rgba(0,245,212,0.14); border:1px solid #00F5D4; color:#5EEAD4;"
    return f'<span class="eu-badge-nowrap" style="{style}">{_esc(badge_txt)}</span>'


def render_top5_picks_box_eu(top_5_picks: List[Dict[str, Any]]) -> None:
    """Renderiza el cuadro superior '🏆 TOP 5 PICKS DE EUROPA'."""
    if not top_5_picks:
        return

    filas_html = ""
    for idx, pk in enumerate(top_5_picks, start=1):
        borde = "border-bottom:1px solid rgba(148,163,184,0.15);" if idx < len(top_5_picks) else ""
        badges = "".join(_badge_html(b) for b in pk.get("edge_badges", []))
        filas_html += (
            f'<div style="padding:10px 4px; {borde}">'
            f'  <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">'
            f'    <div style="font-size:0.95rem; font-weight:800; color:#F8FAFC;">'
            f'      <span style="color:#00F5D4; font-family:\'JetBrains Mono\',monospace; margin-right:6px;">#{idx}</span>'
            f'      <img src="{_esc(pk["logo_url"])}" width="22" height="22" style="vertical-align:middle; margin-right:7px;">'
            f'      <span style="display:inline-block; white-space:nowrap; background:#070B16; border:1px solid rgba(148,163,184,0.3); '
            f'           color:#94A3B8; border-radius:5px; padding:1px 6px; font-family:\'JetBrains Mono\',monospace; font-size:0.72rem; margin-right:6px;">'
            f'        {_esc(pk.get("familia", "ML (1X2)"))}</span>'
            f'      <span>{_esc(pk["seleccion"])}</span>'
            f'      <span style="white-space:nowrap; color:#38BDF8; font-family:\'JetBrains Mono\',monospace; font-size:0.84rem; margin-left:6px;">'
            f'        @ {pk["cuota_mercado"]:.2f}</span>'
            f'    </div>'
            f'    <div style="white-space:nowrap; background:rgba(0,245,212,0.13); border:1px solid #00F5D4; '
            f'         color:#00F5D4; border-radius:7px; padding:3px 10px; font-family:\'JetBrains Mono\',monospace; '
            f'         font-size:0.80rem; font-weight:800;">'
            f'      Prob: {pk["prob_pct"]:.1f}% · {pk["ev_pct"]:+.1f}% EV'
            f'    </div>'
            f'  </div>'
            f'  <div style="font-size:0.80rem; color:#94A3B8; margin-top:4px; padding-left:28px;">'
            f'    <strong style="color:#CBD5E1; white-space:nowrap;">{_esc(pk["flag"])} {_esc(pk["liga"])}</strong> · '
            f'    {_esc(pk["partido"])} ({_esc(pk["fecha_cst"])}) · '
            f'    <span style="white-space:nowrap; color:#00F5D4; font-weight:700;">Proy: {_esc(pk["marcador_proyectado"])}</span>'
            f'    {(" · " + badges) if badges else ""}'
            f'  </div>'
            f'</div>'
        )

    st.markdown(
        f"""
<div class="eu-top5-box">
  <div style="font-family:'Orbitron',sans-serif; font-size:0.95rem; font-weight:900; color:#00F5D4; letter-spacing:0.06em; border-bottom:1px solid rgba(0,245,212,0.24); padding-bottom:8px; margin-bottom:6px;">
    🏆 TOP 5 PICKS DE EUROPA · MEJORES OPORTUNIDADES GLOBALES (5,000 SIMS)
  </div>
  {filas_html}
</div>
        """,
        unsafe_allow_html=True,
    )


def render_match_card_eu(r: Dict[str, Any]) -> None:
    """Renderiza la tarjeta oscura Cyber-Quant de un partido europeo."""
    loc = r["local"]
    vis = r["visitante"]
    accent = r.get("accent_color", "#00F5D4")
    mp = r["mejor_pick"]
    mm = r["mercados_map"]

    badges_html = "".join(_badge_html(b) for b in r.get("edge_badges", []))
    if not badges_html:
        badges_html = (
            '<span class="eu-badge-nowrap" style="background:rgba(148,163,184,0.12); '
            'border:1px solid rgba(148,163,184,0.3); color:#94A3B8;">⚙️ LÍNEA EFICIENTE</span>'
        )

    desc_loc_c = "#FDA4AF" if r["fatiga_local"] else "#86EFAC"
    desc_vis_c = "#FDA4AF" if r["fatiga_visitante"] else "#86EFAC"

    bajas_pills: List[str] = []
    for eq_n, lista_b in ((loc, r.get("bajas_local") or []), (vis, r.get("bajas_visitante") or [])):
        for b in lista_b[:3]:
            bajas_pills.append(
                f'<span class="eu-badge-nowrap" style="background:rgba(244,63,94,0.14); '
                f'border:1px solid rgba(244,63,94,0.48); color:#FDA4AF; font-size:0.70rem;">'
                f'{_esc(eq_n)}: {_esc(b.get("jugador"))} ({_esc(b.get("posicion"))} · {_esc(b.get("estado"))})</span>'
            )
    bajas_txt = "".join(bajas_pills) if bajas_pills else '<span style="color:#94A3B8;">Sin bajas titulares críticas reportadas por ESPN</span>'

    m_1 = mm["ML_1"]
    m_x = mm["ML_X"]
    m_2 = mm["ML_2"]
    m_1x = mm[f"{loc} o Empate (1X)"]
    m_x2 = mm[f"{vis} o Empate (X2)"]
    m_ah_h = mm[f"{loc} -0.5"]
    m_ah_a = mm[f"{vis} +0.5"]
    m_ov = mm["Over 2.5 Goles"]
    m_un = mm["Under 2.5 Goles"]
    m_bt = mm["BTTS - Sí"]
    m_btn = mm["BTTS - No"]

    def _ml_box(titulo: str, m_obj: Dict[str, Any]) -> str:
        ev_v = float(m_obj["ev_pct"])
        brd = "rgba(0,245,212,0.45)" if ev_v > 0.0 else "rgba(148,163,184,0.18)"
        bg = "rgba(0,245,212,0.08)" if ev_v > 0.0 else "#070B16"
        c_ev = "#00F5D4" if ev_v > 0.0 else "#94A3B8"
        return (
            f'<div style="background:{bg}; border:1px solid {brd}; border-radius:8px; padding:7px 9px;">'
            f'  <div style="color:#CBD5E1; font-size:0.70rem; font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">{_esc(titulo)}</div>'
            f'  <div style="margin-top:3px; color:#F8FAFC; font-weight:800; font-size:0.76rem; white-space:nowrap;">'
            f'    {m_obj["prob_pct"]:.1f}% · <span style="color:#38BDF8;">@{m_obj["cuota_mercado"]:.2f}</span> · '
            f'    <span style="color:{c_ev};">{ev_v:+.1f}% EV</span>'
            f'  </div>'
            f'</div>'
        )

    ml_row_html = (
        _ml_box(f"ML LOCAL (1) · {loc}", m_1)
        + _ml_box("ML EMPATE (X)", m_x)
        + _ml_box(f"ML VISITA (2) · {vis}", m_2)
    )

    mp_ev = float(mp["ev_pct"])
    mp_border = "#00F5D4" if mp_ev > 0 else "rgba(148,163,184,0.3)"
    mp_bg = "rgba(0,245,212,0.10)" if mp_ev > 0 else "rgba(7,11,22,0.8)"

    st.markdown(
        f"""
<div class="eu-match-card" style="border-top:3px solid {accent};">
  <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px; border-bottom:1px solid rgba(148,163,184,0.14); padding-bottom:8px; margin-bottom:12px;">
    <span style="white-space:nowrap; font-family:'JetBrains Mono',monospace; font-size:0.76rem; color:#94A3B8;">
      {_esc(r["flag"])} {_esc(r["liga"])} · 🕒 {_esc(r["fecha_cst"])}
    </span>
    <div>{badges_html}</div>
  </div>

  <div style="display:flex; justify-content:space-between; align-items:center; gap:10px; margin-bottom:12px;">
    <div style="flex:1; display:flex; align-items:center; gap:9px;">
      <img src="{_esc(r["logo_local"])}" width="34" height="34" style="width:34px; height:34px;">
      <div>
        <div style="font-size:1.0rem; font-weight:800; color:#F8FAFC;">{_esc(loc)}</div>
        <div style="font-size:0.73rem; color:{desc_loc_c}; white-space:nowrap;">
          Descanso: {r["dias_descanso_local"]}d ({_esc(r["comp_previa_local"])})
        </div>
      </div>
    </div>

    <div class="eu-score-box">
      <div class="eu-score-num">{_esc(r["marcador_proyectado"])}</div>
      <div style="font-size:0.68rem; color:#94A3B8; font-weight:700;">xG TOTAL: {r["xg_total_sim"]:.2f}</div>
    </div>

    <div style="flex:1; display:flex; align-items:center; justify-content:flex-end; gap:9px; text-align:right;">
      <div>
        <div style="font-size:1.0rem; font-weight:800; color:#F8FAFC;">{_esc(vis)}</div>
        <div style="font-size:0.73rem; color:{desc_vis_c}; white-space:nowrap;">
          Descanso: {r["dias_descanso_visitante"]}d ({_esc(r["comp_previa_visitante"])})
        </div>
      </div>
      <img src="{_esc(r["logo_visitante"])}" width="34" height="34" style="width:34px; height:34px;">
    </div>
  </div>

  <div style="background:rgba(7,11,22,0.78); border:1px solid rgba(148,163,184,0.16); border-radius:8px; padding:7px 11px; margin-bottom:10px; font-size:0.77rem;">
    <strong style="color:#CBD5E1;">Bajas / Suspensiones ESPN:</strong> {bajas_txt}
  </div>

  <div style="background:{mp_bg}; border:1px solid {mp_border}; border-radius:8px; padding:8px 12px; margin-bottom:10px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
    <span style="font-size:0.84rem; font-weight:800; color:#F8FAFC;">
      🎯 PICK MODELO [{_esc(mp.get("familia", "ML (1X2)"))}]: <span style="color:#00F5D4;">{_esc(mp["seleccion"])}</span>
      <span style="white-space:nowrap; color:#38BDF8;">@ {mp["cuota_mercado"]:.2f}</span>
    </span>
    <span style="white-space:nowrap; font-family:'JetBrains Mono',monospace; font-size:0.80rem; font-weight:800; color:#00F5D4;">
      Prob: {mp["prob_pct"]:.1f}% · {mp_ev:+.1f}% EV
    </span>
  </div>

  <div style="font-family:'Orbitron',sans-serif; font-size:0.68rem; font-weight:800; color:#00F5D4; letter-spacing:0.06em; margin:4px 0 5px 2px;">
    💰 MONEYLINE (ML 1X2)
  </div>
  <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(155px, 1fr)); gap:6px; font-family:'JetBrains Mono',monospace; margin-bottom:8px;">
    {ml_row_html}
  </div>

  <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(145px, 1fr)); gap:6px; font-family:'JetBrains Mono',monospace; font-size:0.73rem;">
    <div style="background:#070B16; border:1px solid rgba(148,163,184,0.16); border-radius:7px; padding:6px 8px;">
      <div style="color:#94A3B8;">DOBLE OPORT. (1X / X2)</div>
      <div style="color:#F8FAFC; font-weight:700; white-space:nowrap;">1X: {m_1x["prob_pct"]:.1f}% (@{m_1x["cuota_mercado"]:.2f})</div>
      <div style="color:#CBD5E1; font-weight:600; white-space:nowrap;">X2: {m_x2["prob_pct"]:.1f}% (@{m_x2["cuota_mercado"]:.2f})</div>
    </div>
    <div style="background:#070B16; border:1px solid rgba(148,163,184,0.16); border-radius:7px; padding:6px 8px;">
      <div style="color:#94A3B8;">HÁNDICAP ASIÁTICO</div>
      <div style="color:#F8FAFC; font-weight:700; white-space:nowrap;">-0.5: {m_ah_h["prob_pct"]:.1f}% (@{m_ah_h["cuota_mercado"]:.2f})</div>
      <div style="color:#CBD5E1; font-weight:600; white-space:nowrap;">+0.5: {m_ah_a["prob_pct"]:.1f}% (@{m_ah_a["cuota_mercado"]:.2f})</div>
    </div>
    <div style="background:#070B16; border:1px solid rgba(148,163,184,0.16); border-radius:7px; padding:6px 8px;">
      <div style="color:#94A3B8;">TOTAL GOLES (O/U 2.5)</div>
      <div style="color:#00F5D4; font-weight:700; white-space:nowrap;">O2.5: {m_ov["prob_pct"]:.1f}% (@{m_ov["cuota_mercado"]:.2f} | {m_ov["ev_pct"]:+.1f}%)</div>
      <div style="color:#CBD5E1; font-weight:600; white-space:nowrap;">U2.5: {m_un["prob_pct"]:.1f}% (@{m_un["cuota_mercado"]:.2f} | {m_un["ev_pct"]:+.1f}%)</div>
    </div>
    <div style="background:#070B16; border:1px solid rgba(148,163,184,0.16); border-radius:7px; padding:6px 8px;">
      <div style="color:#94A3B8;">AMBOS ANOTAN (BTTS)</div>
      <div style="color:#38BDF8; font-weight:700; white-space:nowrap;">Sí: {m_bt["prob_pct"]:.1f}% (@{m_bt["cuota_mercado"]:.2f} | {m_bt["ev_pct"]:+.1f}%)</div>
      <div style="color:#CBD5E1; font-weight:600; white-space:nowrap;">No: {m_btn["prob_pct"]:.1f}% (@{m_btn["cuota_mercado"]:.2f} | {m_btn["ev_pct"]:+.1f}%)</div>
    </div>
  </div>
</div>
        """,
        unsafe_allow_html=True,
    )
