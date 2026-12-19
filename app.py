#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
 MÓDULO 4B: app.py
 TERMINAL SHARP: EUROPE TOP 5 QUANT — STREAMLIT CYBER-QUANT DASHBOARD
 ------------------------------------------------------------------------------
 Dashboard interactivo en tiempo real para las 5 grandes ligas europeas:
   - Selector de liga: ['Todas', 'Premier League', 'LaLiga', 'Serie A',
     'Bundesliga', 'Ligue 1'].
   - Recalibración automática de ratings ofensivos/defensivos ('xG_For' y
     'xGA_Against' aislados por liga) con los resultados finales de ESPN.
   - Pestañas:
       1. Tarjetas & Mercados (5,000 iteraciones Poisson / Dixon-Coles)
       2. Rankings_Probabilidad (MAYOR a MENOR Prob_Modelo_%)
       3. Bajas_y_Descanso (ESPN Injuries, Suspensiones y Fatiga UEFA <= 3d)
       4. Audit_Log (Registro histórico de calibración post-jornada y ratings)
================================================================================
"""

from __future__ import annotations

from typing import Any, Dict, List

import pandas as pd
import streamlit as st

try:
    import plotly.graph_objects as go
except ImportError:
    go = None

from engine_eu import N_ITERACIONES_MC, ejecutar_simulacion_jornada_eu
from resend_eu import (
    EXCEL_ATTACHMENT_FILENAME,
    PDF_ATTACHMENT_FILENAME,
    generar_excel_proyecciones_europa,
    generar_pdf_weasyprint_europa,
)
from styles import (
    inject_cyber_quant_eu_css,
    render_hero_header_eu,
    render_match_card_eu,
    render_top5_picks_box_eu,
)
from sync_espn_eu import (
    LEAGUES_CONFIG,
    cargar_audit_log_df,
    recalibrar_ratings_post_jornada,
)

st.set_page_config(
    page_title="TERMINAL SHARP: EUROPE TOP 5 QUANT",
    page_icon="⚽",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_cyber_quant_eu_css()


@st.cache_data(ttl=600, show_spinner=False)
def _cargar_pipeline_cacheado(dias_ventana: int, cache_buster: int) -> Dict[str, Any]:
    _ = cache_buster
    return ejecutar_simulacion_jornada_eu(dias_adelante=dias_ventana, n_sims=N_ITERACIONES_MC)


def _auto_calibrar_inicio_sesion() -> Dict[str, Any]:
    """
    Ejecuta automáticamente una verificación post-jornada contra ESPN al iniciar
    la sesión para recalibrar ratings xG_For / xGA_Against con los marcadores
    finales recientes que aún no figuren en Audit_Log.
    """
    if "auto_calibrated_once" not in st.session_state:
        try:
            res_cal = recalibrar_ratings_post_jornada(dias_atras=5)
            st.session_state["auto_calibrated_once"] = True
            st.session_state["last_cal_summary"] = res_cal
        except Exception:
            st.session_state["auto_calibrated_once"] = True
            st.session_state["last_cal_summary"] = {"partidos_calibrados": 0}
    return st.session_state.get("last_cal_summary", {"partidos_calibrados": 0})


def _render_heatmap_dixon_coles(r: Dict[str, Any]) -> None:
    """Renderiza la matriz 6x6 de probabilidades de marcador exacto en Plotly."""
    matriz = r["matriz_6x6"]
    etiquetas_goles = ["0", "1", "2", "3", "4", "5"]
    if go is None:
        df_m = pd.DataFrame(
            matriz,
            index=[f"{r['local']} {g}" for g in etiquetas_goles],
            columns=[f"{r['visitante']} {g}" for g in etiquetas_goles],
        )
        st.dataframe(df_m, use_container_width=True)
        return

    fig = go.Figure(
        data=go.Heatmap(
            z=matriz,
            x=[f"{r['visitante']} {g}" for g in etiquetas_goles],
            y=[f"{r['local']} {g}" for g in etiquetas_goles],
            colorscale=[
                [0.0, "#070B16"],
                [0.35, "#0F2942"],
                [0.70, "#0D9488"],
                [1.0, "#00F5D4"],
            ],
            text=[[f"{val:.1f}%" for val in fila] for fila in matriz],
            texttemplate="%{text}",
            textfont={"size": 11, "family": "JetBrains Mono"},
            hoverongaps=False,
        )
    )
    fig.update_layout(
        title=f"Malla Exacta Dixon-Coles (% Probabilidad) · Marcador Proyectado: {r['marcador_proyectado']}",
        paper_bgcolor="rgba(7,11,22,0.95)",
        plot_bgcolor="rgba(7,11,22,0.95)",
        font={"color": "#F8FAFC", "family": "Inter"},
        height=320,
        margin={"l": 20, "r": 20, "t": 42, "b": 20},
    )
    st.plotly_chart(fig, use_container_width=True, key=f"hm_{r['event_id']}_{r['partido']}")


def main() -> None:
    if "cache_buster" not in st.session_state:
        st.session_state["cache_buster"] = 1

    cal_info = _auto_calibrar_inicio_sesion()

    # ==========================================================================
    # BARRA LATERAL CYBER-QUANT
    # ==========================================================================
    with st.sidebar:
        st.markdown("### ⚽ EUROPE TOP 5 QUANT")
        st.caption("Motor Bivariado Poisson / Dixon-Coles · 5,000 Iteraciones")

        opciones_liga = [
            "Todas",
            "Premier League",
            "LaLiga",
            "Serie A",
            "Bundesliga",
            "Ligue 1",
        ]
        liga_sel = st.selectbox("🌍 Selector de Liga Europea", opciones_liga, index=0)

        dias_ventana = st.slider(
            "📅 Ventana de Calendario ESPN (días)",
            min_value=3,
            max_value=12,
            value=6,
            step=1,
        )

        solo_ev_pos = st.toggle("🔥 Filtrar solo selecciones +EV > 0%", value=False)

        badge_filtro = st.multiselect(
            "🏷️ Filtrar por Edge Badges",
            options=[
                "🛡️ LOW-XG DOG (+0.5 / X2)",
                "🔥 BTTS + OVER 2.5",
                "🪫 FATIGA ENTRE SEMANA",
            ],
            default=[],
        )

        st.divider()
        col_b1, col_b2 = st.columns(2)
        with col_b1:
            if st.button("🔄 Sync ESPN", use_container_width=True):
                st.session_state["cache_buster"] += 1
                st.rerun()
        with col_b2:
            if st.button("🧬 Recalibrar", use_container_width=True):
                res_manual = recalibrar_ratings_post_jornada(dias_atras=7)
                st.session_state["last_cal_summary"] = res_manual
                st.session_state["cache_buster"] += 1
                st.toast(
                    f"Calibración completada: {res_manual['partidos_calibrados']} partidos nuevos auditados.",
                    icon="🧬",
                )
                st.rerun()

        n_auto = int(cal_info.get("partidos_calibrados", 0))
        if n_auto > 0:
            st.success(f"Auto-calibración activa: +{n_auto} resultados ESPN integrados.")
        else:
            st.info("Ratings xG/xGA sincronizados y al día con ESPN.")

    # ==========================================================================
    # EJECUCIÓN DEL PIPELINE DE SIMULACIÓN (5,000 ITERACIONES)
    # ==========================================================================
    with st.spinner("Ejecutando ingesta ESPN multi-liga y 5,000 simulaciones Dixon-Coles..."):
        paquete = _cargar_pipeline_cacheado(dias_ventana, st.session_state["cache_buster"])

    resultados_todos: List[Dict[str, Any]] = paquete["resultados"]
    df_audit = cargar_audit_log_df()

    # Filtrado por liga y Edge Badges seleccionados
    resultados_vista = [
        r for r in resultados_todos
        if (liga_sel == "Todas" or r["liga"] == liga_sel)
        and (not badge_filtro or any(b in r["edge_badges"] for b in badge_filtro))
        and (not solo_ev_pos or float(r["mejor_pick"]["ev_pct"]) > 0.0)
    ]

    total_ev_pos = sum(1 for r in resultados_vista if float(r["mejor_pick"]["ev_pct"]) > 0.0)
    total_badges = sum(len(r["edge_badges"]) for r in resultados_vista)

    render_hero_header_eu(
        total_partidos=len(resultados_vista),
        total_ev_pos=total_ev_pos,
        total_badges=total_badges,
        timestamp_utc=paquete.get("timestamp_utc", ""),
    )

    # Botones de exportación rápida en la barra lateral una vez generado el paquete
    with st.sidebar:
        st.divider()
        st.markdown("#### 📥 Exportación Institucional")
        excel_bytes, _ = generar_excel_proyecciones_europa(
            paquete, df_audit=df_audit, guardar_en_disco=False
        )
        st.download_button(
            label="📊 Descargar Excel (4 Pestañas)",
            data=excel_bytes,
            file_name=EXCEL_ATTACHMENT_FILENAME,
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
        pdf_bytes, _ = generar_pdf_weasyprint_europa(paquete, guardar_en_disco=False)
        if pdf_bytes:
            st.download_button(
                label="📄 Descargar Briefing PDF",
                data=pdf_bytes,
                file_name=PDF_ATTACHMENT_FILENAME,
                mime="application/pdf",
                use_container_width=True,
            )

    # ==========================================================================
    # PESTAÑAS PRINCIPALES DEL DASHBOARD
    # ==========================================================================
    tab_tarjetas, tab_rankings, tab_bajas, tab_audit = st.tabs(
        [
            "🃏 Tarjetas & Mercados (5,000 Sims)",
            "📊 Rankings_Probabilidad",
            "🚑 Bajas_y_Descanso",
            "🧬 Audit_Log & Ratings",
        ]
    )

    # --------------------------------------------------------------------------
    # PESTAÑA 1: TARJETAS POR LIGA & MERCADOS COMPLETOS
    # --------------------------------------------------------------------------
    with tab_tarjetas:
        top5_vista = [
            pk for pk in paquete["top_5_picks"]
            if (liga_sel == "Todas" or pk["liga"] == liga_sel)
        ]
        render_top5_picks_box_eu(top5_vista or paquete["top_5_picks"][:5])

        if not resultados_vista:
            st.warning("No hay partidos que coincidan con los filtros seleccionados en esta ventana.")
        else:
            for lc, cfg in LEAGUES_CONFIG.items():
                if liga_sel != "Todas" and cfg["name"] != liga_sel:
                    continue
                partidos_lc = [r for r in resultados_vista if r["liga_code"] == lc]
                if not partidos_lc:
                    continue

                avg_gf = float(paquete["promedios_liga"].get(lc, cfg["default_avg_gf"]))
                st.markdown(
                    f"""
<div class="eu-league-banner" style="border-left:4px solid {cfg['accent_color']};">
  <div style="font-family:'Orbitron',sans-serif; font-size:1.05rem; font-weight:800; color:#F8FAFC;">
    <img src="{cfg['espn_league_logo']}" width="26" height="26" style="vertical-align:middle; margin-right:8px;">
    {cfg['flag']} {cfg['name'].upper()}
  </div>
  <div style="font-family:'JetBrains Mono',monospace; font-size:0.78rem; color:#CBD5E1; white-space:nowrap;">
    Media Real Aislada: <strong style="color:{cfg['accent_color']};">{avg_gf * 2:.2f} goles/partido</strong>
    ({avg_gf:.2f} xG/club) · {len(partidos_lc)} partidos
  </div>
</div>
                    """,
                    unsafe_allow_html=True,
                )

                cols = st.columns(2)
                for idx_p, r_item in enumerate(partidos_lc):
                    with cols[idx_p % 2]:
                        render_match_card_eu(r_item)
                        with st.expander(f"📐 Desglose Moneyline (ML 1X2), Hándicap Asiático, DC, O/U, BTTS & Malla — {r_item['partido']}"):
                            df_mkts = pd.DataFrame(r_item["mercados"])[
                                [
                                    "mercado",
                                    "seleccion",
                                    "prob_pct",
                                    "push_pct",
                                    "cuota_justa",
                                    "cuota_mercado",
                                    "ev_pct",
                                ]
                            ].rename(
                                columns={
                                    "mercado": "Mercado",
                                    "seleccion": "Selección",
                                    "prob_pct": "Prob_Modelo_%",
                                    "push_pct": "Push_%",
                                    "cuota_justa": "Cuota_Justa",
                                    "cuota_mercado": "Cuota_Mercado",
                                    "ev_pct": "EV_%",
                                }
                            )
                            st.dataframe(df_mkts, use_container_width=True, hide_index=True)
                            _render_heatmap_dixon_coles(r_item)

    # --------------------------------------------------------------------------
    # PESTAÑA 2: RANKINGS_PROBABILIDAD (MAYOR A MENOR Prob_Modelo_%)
    # --------------------------------------------------------------------------
    with tab_rankings:
        st.markdown("### 📊 Rankings_Probabilidad (5 Grandes Ligas Mezcladas)")
        st.caption(
            "Ordenada estrictamente de MAYOR a MENOR 'Prob_Modelo_%' combinando Moneyline ML (1X2), "
            "Doble Oportunidad (1X / X2), Hándicap Asiático, Total de Goles (O/U 2.5) y BTTS."
        )

        df_rk = paquete["df_rankings"].copy()
        if liga_sel != "Todas":
            df_rk = df_rk[df_rk["Liga"] == liga_sel].copy()
        if solo_ev_pos:
            df_rk = df_rk[df_rk["EV_%"] > 0.0].copy()

        fam_opciones = ["Todos", "ML (1X2)", "Doble Oportunidad", "Hándicap Asiático", "O/U 2.5", "BTTS"]
        fam_sel = st.segmented_control(
            "Filtrar Familia de Mercado",
            options=fam_opciones,
            default="Todos",
        ) if hasattr(st, "segmented_control") else st.radio(
            "Filtrar Familia de Mercado",
            options=fam_opciones,
            horizontal=True,
        )
        if fam_sel and fam_sel != "Todos":
            df_rk = df_rk[df_rk["Mercado"] == fam_sel].copy()

        df_rk = df_rk.sort_values(by=["Prob_Modelo_%", "EV_%"], ascending=[False, False]).reset_index(drop=True)
        df_rk["Rank"] = range(1, len(df_rk) + 1)

        st.dataframe(
            df_rk,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Prob_Modelo_%": st.column_config.ProgressColumn(
                    "Prob_Modelo_%",
                    format="%.1f%%",
                    min_value=0.0,
                    max_value=100.0,
                ),
                "EV_%": st.column_config.NumberColumn("EV_%", format="%+.2f%%"),
                "Cuota_Mercado": st.column_config.NumberColumn("Cuota_Mercado", format="%.2f"),
                "Cuota_Justa": st.column_config.NumberColumn("Cuota_Justa", format="%.2f"),
            },
        )

    # --------------------------------------------------------------------------
    # PESTAÑA 3: BAJAS CLAVE ESPN & DESCANSO ENTRE SEMANA
    # --------------------------------------------------------------------------
    with tab_bajas:
        st.markdown("### 🚑 Reporte de Bajas ESPN, Suspensiones y Fatiga UEFA (<= 3 Días)")
        df_bj = paquete["df_bajas"].copy()
        if liga_sel != "Todas":
            df_bj = df_bj[df_bj["Liga"] == liga_sel].copy()
        st.dataframe(df_bj, use_container_width=True, hide_index=True)

        recientes = paquete.get("marcadores_recientes", [])
        if recientes:
            st.markdown("#### 🏁 Marcadores Recientes Verificados en ESPN")
            df_rec = pd.DataFrame(recientes)[
                ["liga", "fecha_cst", "local", "goles_local", "goles_visitante", "visitante"]
            ].rename(
                columns={
                    "liga": "Liga",
                    "fecha_cst": "Fecha_CST",
                    "local": "Local",
                    "goles_local": "G_Local",
                    "goles_visitante": "G_Visita",
                    "visitante": "Visitante",
                }
            )
            if liga_sel != "Todas":
                df_rec = df_rec[df_rec["Liga"] == liga_sel]
            st.dataframe(df_rec, use_container_width=True, hide_index=True)

    # --------------------------------------------------------------------------
    # PESTAÑA 4: AUDIT_LOG & RECALIBRACIÓN AUTOMÁTICA DE RATINGS POR LIGA
    # --------------------------------------------------------------------------
    with tab_audit:
        st.markdown("### 🧬 Audit_Log · Historial de Calibración Post-Jornada")
        c_kpi1, c_kpi2, c_kpi3, c_btn = st.columns([1, 1, 1, 1.2])

        df_aud_view = df_audit.copy()
        if liga_sel != "Todas":
            df_aud_view = df_aud_view[df_aud_view["Liga"] == liga_sel].copy()

        total_aud = len(df_aud_view)
        hits = int((df_aud_view["Resultado_Pick"] == "HIT").sum()) if total_aud > 0 else 0
        hit_rate = (hits / total_aud * 100.0) if total_aud > 0 else 0.0
        brier_mean = (
            pd.to_numeric(df_aud_view["Brier_Score"], errors="coerce").mean()
            if total_aud > 0
            else 0.0
        )

        c_kpi1.metric("Partidos Auditados", f"{total_aud}")
        c_kpi2.metric("Hit Rate Selección Principal", f"{hit_rate:.1f}%")
        c_kpi3.metric("Brier Score Medio", f"{brier_mean:.3f}" if not pd.isna(brier_mean) else "0.000")
        with c_btn:
            if st.button("⚡ Recalibrar con Marcadores Finales ESPN", use_container_width=True):
                res_c = recalibrar_ratings_post_jornada(dias_atras=7)
                st.session_state["last_cal_summary"] = res_c
                st.session_state["cache_buster"] += 1
                st.success(f"Recalibración ejecutada: {res_c['partidos_calibrados']} partidos nuevos auditados.")
                st.rerun()

        st.dataframe(df_aud_view, use_container_width=True, hide_index=True)

        st.markdown("#### 📈 Ratings Ofensivos y Defensivos Relativos (Aislados por Liga)")
        df_st_view = paquete["df_stats"].copy()
        if liga_sel != "Todas":
            df_st_view = df_st_view[df_st_view["Liga"] == liga_sel].copy()
        df_st_view = df_st_view.sort_values(
            by=["Liga", "Atk_Rating"], ascending=[True, False]
        ).reset_index(drop=True)
        st.dataframe(df_st_view, use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
