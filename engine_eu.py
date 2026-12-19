#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
 MÓDULO 2: engine_eu.py
 TERMINAL SHARP: EUROPE TOP 5 QUANT
 ------------------------------------------------------------------------------
 Motor Cuantitativo Bivariado Poisson + Corrección Dixon-Coles (5,000 Sims):
   - Calcula 'lambda_home' y 'lambda_away' incorporando:
       * Ratings ofensivos/defensivos relativos al promedio aislado de CADA liga.
       * Ventaja de localía específica por liga y club.
       * Ajuste por descanso corto / fatiga entre semana (<= 3 días: Champions,
         Europa League, Conference League o jornada intersemanal).
       * Penalización por bajas clave y suspensiones reportadas por ESPN.
   - Simula 5,000 iteraciones Monte Carlo acopladas a la malla Bivariada
     Poisson / Dixon-Coles y reporta el marcador proyectado con 1 decimal
     (ej. '2.2 - 0.8', jamás redondeado al entero modal '1 - 1').
   - Evalúa probabilidades y Valor Esperado (+EV % con cuotas decimales) en:
       * 1X2 (Moneyline) y Doble Oportunidad (1X / X2)
       * Hándicap Asiático (-0.5, -1.0, +0.5, +1.0 con manejo exacto de Push)
       * Total de Goles (Over / Under 2.5)
       * Ambos Equipos Anotan (BTTS - Sí / No)
   - Asigna Edge Badges automáticos:
       * '🛡️ LOW-XG DOG (+0.5 / X2)'
       * '🔥 BTTS + OVER 2.5'
       * '🪫 FATIGA ENTRE SEMANA'
================================================================================
"""

from __future__ import annotations

import bisect
import hashlib
import math
import random
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from sync_espn_eu import (
    LEAGUES_CONFIG,
    cargar_stats_base_csv,
    normalizar_club_eu,
    obtener_escudo_espn_eu,
    obtener_jornada_5_ligas_espn,
)

N_ITERACIONES_MC = 5000
MAX_GOLES_MALLA = 11  # 0..11 goles por equipo para precisión > 99.999%


# ==============================================================================
# FUNCIONES MATEMÁTICAS: POISSON BIVARIADA + DIXON-COLES (1997)
# ==============================================================================
def _bivariate_poisson_pmf(x: int, y: int, lam1: float, lam2: float, lam3: float) -> float:
    """
    Función de masa de probabilidad de Poisson Bivariada con covarianza `lam3`:
      X = U1 + U3,  Y = U2 + U3
      donde U1 ~ Pois(lam1 - lam3), U2 ~ Pois(lam2 - lam3), U3 ~ Pois(lam3).
    Preserva exactamente E[X] = lam1 y E[Y] = lam2.
    """
    l1 = max(0.01, lam1 - lam3)
    l2 = max(0.01, lam2 - lam3)
    l3 = max(0.0, lam3)

    pref = math.exp(-(l1 + l2 + l3))
    total = 0.0
    for k in range(min(x, y) + 1):
        term = (
            (l1 ** (x - k))
            * (l2 ** (y - k))
            * (l3 ** k)
            / (math.factorial(x - k) * math.factorial(y - k) * math.factorial(k))
        )
        total += term
    return pref * total


def _dixon_coles_tau(x: int, y: int, lam_h: float, lam_a: float, rho: float) -> float:
    """Factor de dependencia de marcadores bajos de Dixon & Coles (1997)."""
    if x == 0 and y == 0:
        return max(0.15, 1.0 - lam_h * lam_a * rho)
    if x == 0 and y == 1:
        return max(0.15, 1.0 + lam_h * rho)
    if x == 1 and y == 0:
        return max(0.15, 1.0 + lam_a * rho)
    if x == 1 and y == 1:
        return max(0.15, 1.0 - rho)
    return 1.0


def construir_malla_bivariada_dixon_coles(
    lam_home: float,
    lam_away: float,
    rho: float = -0.045,
    max_goles: int = MAX_GOLES_MALLA,
) -> List[List[float]]:
    """
    Construye y normaliza la matriz conjunta P(G_home = i, G_away = j) combinando
    Poisson Bivariada (covarianza de ritmo de partido) y corrección Dixon-Coles.
    """
    lam3 = min(0.085, 0.038 * min(lam_home, lam_away))
    matriz: List[List[float]] = []
    suma_total = 0.0

    for gh in range(max_goles + 1):
        fila: List[float] = []
        for ga in range(max_goles + 1):
            p_base = _bivariate_poisson_pmf(gh, ga, lam_home, lam_away, lam3)
            tau = _dixon_coles_tau(gh, ga, lam_home, lam_away, rho)
            val = max(0.0, p_base * tau)
            fila.append(val)
            suma_total += val
        matriz.append(fila)

    if suma_total > 0:
        for gh in range(max_goles + 1):
            for ga in range(max_goles + 1):
                matriz[gh][ga] /= suma_total

    return matriz


def simular_5000_iteraciones_poisson(
    matriz_conjunta: List[List[float]],
    semilla_clave: str,
    n_sims: int = N_ITERACIONES_MC,
) -> List[Tuple[int, int]]:
    """
    Ejecuta exactamente 5,000 simulaciones Monte Carlo reproducibles mediante
    muestreo por transformada inversa sobre la distribución conjunta Bivariada
    Poisson / Dixon-Coles.
    """
    pares: List[Tuple[int, int]] = []
    cdf: List[float] = []
    acum = 0.0
    n_dim = len(matriz_conjunta)

    for gh in range(n_dim):
        for ga in range(n_dim):
            p = matriz_conjunta[gh][ga]
            if p > 0:
                acum += p
                pares.append((gh, ga))
                cdf.append(acum)

    if not cdf:
        return [(1, 1)] * n_sims
    cdf[-1] = 1.0

    seed_int = int(hashlib.sha256(semilla_clave.encode("utf-8")).hexdigest()[:12], 16)
    rng = random.Random(seed_int)

    simulaciones: List[Tuple[int, int]] = []
    total_celdas = len(pares)
    for _ in range(n_sims):
        u = rng.random()
        idx = bisect.bisect_left(cdf, u)
        if idx >= total_celdas:
            idx = total_celdas - 1
        simulaciones.append(pares[idx])

    return simulaciones


# ==============================================================================
# CÁLCULO DE CUOTAS DE MERCADO Y VALOR ESPERADO (+EV %)
# ==============================================================================
def _cuota_justa(prob: float) -> float:
    """Devuelve la cuota decimal justa (No-Vig Fair Odd) dada una probabilidad [0, 1]."""
    p_clamped = max(0.005, min(0.992, prob))
    return round(1.0 / p_clamped, 2)


def _ev_estandar_pct(prob_win: float, cuota_decimal: float) -> float:
    """Calcula el +EV porcentual estándar para mercados sin push: (P * Cuota - 1) * 100."""
    return round(((prob_win * cuota_decimal) - 1.0) * 100.0, 2)


def _ev_handicap_entero_pct(prob_win: float, prob_push: float, cuota_decimal: float) -> float:
    """
    Calcula el +EV porcentual exacto para Hándicap Asiático de línea entera (-1.0 / +1.0)
    donde el empate en hándicap devuelve el stake (Push = 0 ganancia / 0 pérdida):
      EV = P(win) * (Cuota - 1) + P(push) * 0 - P(loss) * 1
    """
    prob_loss = max(0.0, 1.0 - prob_win - prob_push)
    ev = (prob_win * (cuota_decimal - 1.0)) - prob_loss
    return round(ev * 100.0, 2)


def _generar_cuotas_mercado_referencia(
    lam_h_base: float,
    lam_a_base: float,
    odds_espn: Dict[str, Any],
) -> Dict[str, float]:
    """
    Construye el libro completo de cuotas decimales de mercado para todos los
    mercados evaluados:
      - Si ESPN provee cuotas reales (1X2, O/U 2.5), las utiliza directamente y
        deriva Doble Oportunidad y Hándicap Asiático consistentes con ese precio.
      - Si ESPN aún no publica línea para un mercado específico, estima la línea
        pública de apertura usando únicamente las tasas estructurales crudas
        (`lam_h_base`, `lam_a_base`) ANTES de aplicar nuestros ajustes sharp de
        fatiga UEFA, bajas de última hora y correlación Dixon-Coles, incorporando
        margen europeo realista (vig ~4.2% en 1X2 y ~3.6% en mercados de 2 vías).
    """
    malla_publica = construir_malla_bivariada_dixon_coles(lam_h_base, lam_a_base, rho=-0.015)
    n_g = len(malla_publica)

    p1_pub = sum(malla_publica[i][j] for i in range(n_g) for j in range(n_g) if i > j)
    px_pub = sum(malla_publica[i][j] for i in range(n_g) for j in range(n_g) if i == j)
    p2_pub = sum(malla_publica[i][j] for i in range(n_g) for j in range(n_g) if i < j)

    p_ov25_pub = sum(malla_publica[i][j] for i in range(n_g) for j in range(n_g) if (i + j) >= 3)
    p_un25_pub = 1.0 - p_ov25_pub

    p_btts_si_pub = sum(malla_publica[i][j] for i in range(n_g) for j in range(n_g) if i >= 1 and j >= 1)
    p_btts_no_pub = 1.0 - p_btts_si_pub

    # Hándicaps enteros públicos (probabilidad efectiva condicionada a no-push)
    p_h_win2_pub = sum(malla_publica[i][j] for i in range(n_g) for j in range(n_g) if (i - j) >= 2)
    p_h_push1_pub = sum(malla_publica[i][j] for i in range(n_g) for j in range(n_g) if (i - j) == 1)
    p_a_win2_pub = sum(malla_publica[i][j] for i in range(n_g) for j in range(n_g) if (j - i) >= 2)
    p_a_push1_pub = sum(malla_publica[i][j] for i in range(n_g) for j in range(n_g) if (j - i) == 1)

    def _precio_con_vig(prob_raw: float, vig: float = 1.038) -> float:
        p_adj = max(0.02, min(0.96, prob_raw * vig))
        return round(max(1.04, 1.0 / p_adj), 2)

    c_1 = float(odds_espn.get("odds_1") or _precio_con_vig(p1_pub, 1.038))
    c_x = float(odds_espn.get("odds_X") or _precio_con_vig(px_pub, 1.038))
    c_2 = float(odds_espn.get("odds_2") or _precio_con_vig(p2_pub, 1.038))

    # Si ESPN publicó 1X2 real, usamos su mismo overround implícito en derivados (DC / AH)
    # para que ningún mercado sintético tenga vig artificialmente menor que el Moneyline real.
    inv_sum = (1.0 / c_1) + (1.0 / c_x) + (1.0 / c_2)
    vig_mercado_real = max(1.038, min(1.065, inv_sum))
    imp_1 = (1.0 / c_1) / inv_sum
    imp_x = (1.0 / c_x) / inv_sum
    imp_2 = (1.0 / c_2) / inv_sum

    c_1x = _precio_con_vig(imp_1 + imp_x, vig_mercado_real)
    c_x2 = _precio_con_vig(imp_2 + imp_x, vig_mercado_real)

    # AH -0.5 y +0.5 jamás superan artificialmente la cuota real de ML (1X2) ni de 1X/X2
    c_ah_h_m05 = min(c_1, _precio_con_vig(imp_1, vig_mercado_real))
    c_ah_a_m05 = min(c_2, _precio_con_vig(imp_2, vig_mercado_real))
    c_ah_h_p05 = min(c_1x, _precio_con_vig(imp_1 + imp_x, vig_mercado_real))
    c_ah_a_p05 = min(c_x2, _precio_con_vig(imp_2 + imp_x, vig_mercado_real))

    # AH -1.0 y +1.0 (cuota condicionada a resolución sin push con el mismo vig de mercado)
    eff_h_m10 = p_h_win2_pub / max(0.08, 1.0 - p_h_push1_pub)
    eff_a_p10 = 1.0 - eff_h_m10
    eff_a_m10 = p_a_win2_pub / max(0.08, 1.0 - p_a_push1_pub)
    eff_h_p10 = 1.0 - eff_a_m10

    c_ah_h_m10 = _precio_con_vig(eff_h_m10, vig_mercado_real)
    c_ah_a_p10 = _precio_con_vig(eff_a_p10, vig_mercado_real)
    c_ah_a_m10 = _precio_con_vig(eff_a_m10, vig_mercado_real)
    c_ah_h_p10 = _precio_con_vig(eff_h_p10, vig_mercado_real)

    c_ov25 = float(odds_espn.get("odds_over25") or _precio_con_vig(p_ov25_pub, 1.038))
    c_un25 = float(odds_espn.get("odds_under25") or _precio_con_vig(p_un25_pub, 1.038))
    c_btts_si = _precio_con_vig(p_btts_si_pub, 1.038)
    c_btts_no = _precio_con_vig(p_btts_no_pub, 1.038)

    return {
        "1": c_1,
        "X": c_x,
        "2": c_2,
        "1X": c_1x,
        "X2": c_x2,
        "AH_HOME_-0.5": c_ah_h_m05,
        "AH_AWAY_-0.5": c_ah_a_m05,
        "AH_HOME_+0.5": c_ah_h_p05,
        "AH_AWAY_+0.5": c_ah_a_p05,
        "AH_HOME_-1.0": c_ah_h_m10,
        "AH_AWAY_-1.0": c_ah_a_m10,
        "AH_HOME_+1.0": c_ah_h_p10,
        "AH_AWAY_+1.0": c_ah_a_p10,
        "OVER_2.5": c_ov25,
        "UNDER_2.5": c_un25,
        "BTTS_SI": c_btts_si,
        "BTTS_NO": c_btts_no,
    }


# ==============================================================================
# MOTOR DE SIMULACIÓN POR PARTIDO Y JORNADA COMPLETA
# ==============================================================================
def _indexar_stats_por_liga_y_club(df_stats: pd.DataFrame) -> Dict[Tuple[str, str], Dict[str, Any]]:
    idx: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for _, row in df_stats.iterrows():
        rd = row.to_dict()
        lc = str(rd.get("Liga_Code", "")).strip()
        eq = normalizar_club_eu(rd.get("Equipo", ""))
        rd["Equipo"] = eq
        idx[(lc, eq)] = rd
    return idx


def _obtener_perfil_club_seguro(
    liga_code: str,
    club_raw: str,
    stats_idx: Dict[Tuple[str, str], Dict[str, Any]],
    promedios_liga: Dict[str, float],
) -> Dict[str, Any]:
    """
    Recupera el perfil ofensivo/defensivo del club relativo al promedio de SU liga,
    sin posibilidad alguna de KeyError ni NaN.
    """
    canon = normalizar_club_eu(club_raw)
    cfg = LEAGUES_CONFIG.get(liga_code, LEAGUES_CONFIG["eng.1"])
    avg_gf = float(promedios_liga.get(liga_code, cfg["default_avg_gf"]))

    fila = stats_idx.get((liga_code, canon))
    if fila is None:
        # Búsqueda secundaria por nombre canónico si cambió de competición
        for (_, eq_k), val_d in stats_idx.items():
            if eq_k == canon:
                fila = dict(val_d)
                break

    if fila is None:
        return {
            "Liga_Code": liga_code,
            "Liga": cfg["name"],
            "Equipo": canon,
            "xG_For": avg_gf,
            "xGA_Against": avg_gf,
            "League_Avg_GF": avg_gf,
            "Atk_Rating": 1.0,
            "Def_Rating": 1.0,
            "Home_Adv": float(cfg["home_adv"]),
            "Jerarquia": 7.4,
        }

    xg_f = float(fila.get("xG_For", avg_gf))
    xga_a = float(fila.get("xGA_Against", avg_gf))
    if math.isnan(xg_f) or xg_f <= 0:
        xg_f = avg_gf
    if math.isnan(xga_a) or xga_a <= 0:
        xga_a = avg_gf

    return {
        "Liga_Code": liga_code,
        "Liga": cfg["name"],
        "Equipo": canon,
        "xG_For": round(xg_f, 3),
        "xGA_Against": round(xga_a, 3),
        "League_Avg_GF": round(avg_gf, 3),
        "Atk_Rating": round(xg_f / avg_gf, 4),
        "Def_Rating": round(xga_a / avg_gf, 4),
        "Home_Adv": float(fila.get("Home_Adv") or cfg["home_adv"]),
        "Jerarquia": float(fila.get("Jerarquia") or 7.5),
    }


def simular_partido_eu(
    partido: Dict[str, Any],
    stats_idx: Dict[Tuple[str, str], Dict[str, Any]],
    promedios_liga: Dict[str, float],
    n_sims: int = N_ITERACIONES_MC,
) -> Dict[str, Any]:
    """
    Ejecuta el modelo cuantitativo completo (Poisson Bivariado + Dixon-Coles +
    5,000 iteraciones Monte Carlo) para un partido de las 5 grandes ligas europeas.
    """
    lc = str(partido.get("liga_code", "eng.1"))
    cfg = LEAGUES_CONFIG.get(lc, LEAGUES_CONFIG["eng.1"])
    liga_nombre = cfg["name"]
    avg_gf_liga = float(promedios_liga.get(lc, cfg["default_avg_gf"]))

    local = normalizar_club_eu(partido.get("local"))
    visit = normalizar_club_eu(partido.get("visitante"))

    st_loc = _obtener_perfil_club_seguro(lc, local, stats_idx, promedios_liga)
    st_vis = _obtener_perfil_club_seguro(lc, visit, stats_idx, promedios_liga)

    # 1) Goles esperados estructurales base (relativos al promedio de ESTA liga)
    home_adv = 0.5 * float(cfg["home_adv"]) + 0.5 * float(st_loc["Home_Adv"])
    away_fac = float(cfg["away_factor"])

    lam_home_base = st_loc["Atk_Rating"] * st_vis["Def_Rating"] * avg_gf_liga * home_adv
    lam_away_base = st_vis["Atk_Rating"] * st_loc["Def_Rating"] * avg_gf_liga * away_fac

    # 2) Ajuste suave por descanso corto (-5% a -7%) SOLO con asimetría real (<= 3d vs >= 6d)
    dias_loc = int(partido.get("dias_descanso_local", 7))
    dias_vis = int(partido.get("dias_descanso_visitante", 7))
    comp_prev_loc = str(partido.get("comp_previa_local", liga_nombre))
    comp_prev_vis = str(partido.get("comp_previa_visitante", liga_nombre))

    fatiga_loc = (dias_loc <= 3) and (dias_vis >= 6)
    fatiga_vis = (dias_vis <= 3) and (dias_loc >= 6)

    mult_fatiga_home = 1.0
    mult_fatiga_away = 1.0
    if fatiga_loc:
        es_uefa_l = any(k in comp_prev_loc.upper() for k in ("UEFA", "CHAMPIONS", "EUROPA", "CONFERENCE"))
        mult_fatiga_home = 0.935 if es_uefa_l else 0.950  # -6.5% UEFA / -5.0% doméstica
    if fatiga_vis:
        es_uefa_v = any(k in comp_prev_vis.upper() for k in ("UEFA", "CHAMPIONS", "EUROPA", "CONFERENCE"))
        mult_fatiga_away = 0.930 if es_uefa_v else 0.945  # -7.0% UEFA / -5.5% doméstica

    # 3) Penalización por bajas clave y suspensiones de titulares (ESPN)
    pen_atk_loc = float(partido.get("pen_ataque_local", 0.0))
    pen_def_loc = float(partido.get("pen_defensa_local", 0.0))
    pen_atk_vis = float(partido.get("pen_ataque_visitante", 0.0))
    pen_def_vis = float(partido.get("pen_defensa_visitante", 0.0))

    mult_bajas_home = (1.0 - pen_atk_loc) * (1.0 + pen_def_vis)
    mult_bajas_away = (1.0 - pen_atk_vis) * (1.0 + pen_def_loc)

    lam_home = max(0.32, min(4.20, lam_home_base * mult_fatiga_home * mult_bajas_home))
    lam_away = max(0.28, min(3.85, lam_away_base * mult_fatiga_away * mult_bajas_away))

    # 4) Malla Bivariada Poisson / Dixon-Coles + 5,000 Iteraciones Monte Carlo
    rho_liga = float(cfg["dixon_coles_rho"])
    malla = construir_malla_bivariada_dixon_coles(lam_home, lam_away, rho=rho_liga)
    semilla = f"{partido.get('event_id', '')}|{lc}|{local}|{visit}|{n_sims}"
    sims = simular_5000_iteraciones_poisson(malla, semilla_clave=semilla, n_sims=n_sims)

    total_sims = float(len(sims))
    mean_home_mc = sum(gh for gh, _ in sims) / total_sims
    mean_away_mc = sum(ga for _, ga in sims) / total_sims
    xg_total_mc = mean_home_mc + mean_away_mc

    # Marcador proyectado SIEMPRE con 1 decimal (ej. '2.2 - 0.8', jamás entero modal '1 - 1')
    marcador_proyectado = f"{mean_home_mc:.1f} - {mean_away_mc:.1f}"

    # Conteos exactos sobre las MISMAS 5,000 simulaciones
    c_1 = sum(1 for gh, ga in sims if gh > ga)
    c_x = sum(1 for gh, ga in sims if gh == ga)
    c_2 = sum(1 for gh, ga in sims if gh < ga)

    c_over25 = sum(1 for gh, ga in sims if (gh + ga) >= 3)
    c_under25 = int(total_sims) - c_over25

    c_btts_si = sum(1 for gh, ga in sims if gh >= 1 and ga >= 1)
    c_btts_no = int(total_sims) - c_btts_si
    c_btts_and_over25 = sum(1 for gh, ga in sims if gh >= 1 and ga >= 1 and (gh + ga) >= 3)

    # Hándicaps Asiáticos (-0.5, -1.0, +0.5, +1.0) sobre las 5,000 simulaciones
    c_h_win_by_2plus = sum(1 for gh, ga in sims if (gh - ga) >= 2)
    c_h_win_by_1 = sum(1 for gh, ga in sims if (gh - ga) == 1)
    c_a_win_by_2plus = sum(1 for gh, ga in sims if (ga - gh) >= 2)
    c_a_win_by_1 = sum(1 for gh, ga in sims if (ga - gh) == 1)

    p_1 = c_1 / total_sims
    p_x = c_x / total_sims
    p_2 = c_2 / total_sims
    p_1x = (c_1 + c_x) / total_sims
    p_x2 = (c_2 + c_x) / total_sims

    p_over25 = c_over25 / total_sims
    p_under25 = c_under25 / total_sims
    p_btts_si = c_btts_si / total_sims
    p_btts_no = c_btts_no / total_sims
    p_btts_over25_combo = c_btts_and_over25 / total_sims

    # Probabilidades Hándicap Asiático:
    # -0.5 y +0.5 no tienen push
    p_ah_h_m05 = p_1
    p_ah_a_m05 = p_2
    p_ah_h_p05 = p_1x
    p_ah_a_p05 = p_x2

    # -1.0: gana si margen >= 2, push si margen == 1
    p_ah_h_m10_win = c_h_win_by_2plus / total_sims
    p_ah_h_m10_push = c_h_win_by_1 / total_sims
    p_ah_h_m10_eff = p_ah_h_m10_win / max(0.05, 1.0 - p_ah_h_m10_push)

    p_ah_a_m10_win = c_a_win_by_2plus / total_sims
    p_ah_a_m10_push = c_a_win_by_1 / total_sims
    p_ah_a_m10_eff = p_ah_a_m10_win / max(0.05, 1.0 - p_ah_a_m10_push)

    # +1.0: gana si gana o empata, push si pierde por exactamente 1 gol
    p_ah_h_p10_win = p_1x
    p_ah_h_p10_push = c_a_win_by_1 / total_sims
    p_ah_h_p10_eff = p_ah_h_p10_win / max(0.05, 1.0 - p_ah_h_p10_push)

    p_ah_a_p10_win = p_x2
    p_ah_a_p10_push = c_h_win_by_1 / total_sims
    p_ah_a_p10_eff = p_ah_a_p10_win / max(0.05, 1.0 - p_ah_a_p10_push)

    # 5) Cuotas decimales de mercado y cálculo de +EV %
    odds_espn = partido.get("odds_espn", {}) or {}
    cuotas = _generar_cuotas_mercado_referencia(lam_home_base, lam_away_base, odds_espn)

    mercados_detalle: List[Dict[str, Any]] = [
        # Moneyline — ML (1X2)
        {
            "familia": "ML (1X2)",
            "mercado": "Moneyline (ML 1X2)",
            "codigo_ml": "ML_1",
            "seleccion": f"ML {local} (1)",
            "equipo_ref": local,
            "prob_pct": round(p_1 * 100.0, 1),
            "push_pct": 0.0,
            "cuota_justa": _cuota_justa(p_1),
            "cuota_mercado": cuotas["1"],
            "ev_pct": _ev_estandar_pct(p_1, cuotas["1"]),
        },
        {
            "familia": "ML (1X2)",
            "mercado": "Moneyline (ML 1X2)",
            "codigo_ml": "ML_X",
            "seleccion": "ML Empate (X)",
            "equipo_ref": local,
            "prob_pct": round(p_x * 100.0, 1),
            "push_pct": 0.0,
            "cuota_justa": _cuota_justa(p_x),
            "cuota_mercado": cuotas["X"],
            "ev_pct": _ev_estandar_pct(p_x, cuotas["X"]),
        },
        {
            "familia": "ML (1X2)",
            "mercado": "Moneyline (ML 1X2)",
            "codigo_ml": "ML_2",
            "seleccion": f"ML {visit} (2)",
            "equipo_ref": visit,
            "prob_pct": round(p_2 * 100.0, 1),
            "push_pct": 0.0,
            "cuota_justa": _cuota_justa(p_2),
            "cuota_mercado": cuotas["2"],
            "ev_pct": _ev_estandar_pct(p_2, cuotas["2"]),
        },
        # Doble Oportunidad (1X / X2)
        {
            "familia": "Doble Oportunidad",
            "mercado": "Doble Oportunidad",
            "seleccion": f"{local} o Empate (1X)",
            "equipo_ref": local,
            "prob_pct": round(p_1x * 100.0, 1),
            "push_pct": 0.0,
            "cuota_justa": _cuota_justa(p_1x),
            "cuota_mercado": cuotas["1X"],
            "ev_pct": _ev_estandar_pct(p_1x, cuotas["1X"]),
        },
        {
            "familia": "Doble Oportunidad",
            "mercado": "Doble Oportunidad",
            "seleccion": f"{visit} o Empate (X2)",
            "equipo_ref": visit,
            "prob_pct": round(p_x2 * 100.0, 1),
            "push_pct": 0.0,
            "cuota_justa": _cuota_justa(p_x2),
            "cuota_mercado": cuotas["X2"],
            "ev_pct": _ev_estandar_pct(p_x2, cuotas["X2"]),
        },
        # Hándicap Asiático (-0.5, -1.0, +0.5, +1.0)
        {
            "familia": "Hándicap Asiático",
            "mercado": "Hándicap Asiático",
            "seleccion": f"{local} -0.5",
            "equipo_ref": local,
            "prob_pct": round(p_ah_h_m05 * 100.0, 1),
            "push_pct": 0.0,
            "cuota_justa": _cuota_justa(p_ah_h_m05),
            "cuota_mercado": cuotas["AH_HOME_-0.5"],
            "ev_pct": _ev_estandar_pct(p_ah_h_m05, cuotas["AH_HOME_-0.5"]),
        },
        {
            "familia": "Hándicap Asiático",
            "mercado": "Hándicap Asiático",
            "seleccion": f"{local} -1.0",
            "equipo_ref": local,
            "prob_pct": round(p_ah_h_m10_eff * 100.0, 1),
            "push_pct": round(p_ah_h_m10_push * 100.0, 1),
            "cuota_justa": _cuota_justa(p_ah_h_m10_eff),
            "cuota_mercado": cuotas["AH_HOME_-1.0"],
            "ev_pct": _ev_handicap_entero_pct(p_ah_h_m10_win, p_ah_h_m10_push, cuotas["AH_HOME_-1.0"]),
        },
        {
            "familia": "Hándicap Asiático",
            "mercado": "Hándicap Asiático",
            "seleccion": f"{local} +0.5",
            "equipo_ref": local,
            "prob_pct": round(p_ah_h_p05 * 100.0, 1),
            "push_pct": 0.0,
            "cuota_justa": _cuota_justa(p_ah_h_p05),
            "cuota_mercado": cuotas["AH_HOME_+0.5"],
            "ev_pct": _ev_estandar_pct(p_ah_h_p05, cuotas["AH_HOME_+0.5"]),
        },
        {
            "familia": "Hándicap Asiático",
            "mercado": "Hándicap Asiático",
            "seleccion": f"{local} +1.0",
            "equipo_ref": local,
            "prob_pct": round(p_ah_h_p10_eff * 100.0, 1),
            "push_pct": round(p_ah_h_p10_push * 100.0, 1),
            "cuota_justa": _cuota_justa(p_ah_h_p10_eff),
            "cuota_mercado": cuotas["AH_HOME_+1.0"],
            "ev_pct": _ev_handicap_entero_pct(p_ah_h_p10_win, p_ah_h_p10_push, cuotas["AH_HOME_+1.0"]),
        },
        {
            "familia": "Hándicap Asiático",
            "mercado": "Hándicap Asiático",
            "seleccion": f"{visit} -0.5",
            "equipo_ref": visit,
            "prob_pct": round(p_ah_a_m05 * 100.0, 1),
            "push_pct": 0.0,
            "cuota_justa": _cuota_justa(p_ah_a_m05),
            "cuota_mercado": cuotas["AH_AWAY_-0.5"],
            "ev_pct": _ev_estandar_pct(p_ah_a_m05, cuotas["AH_AWAY_-0.5"]),
        },
        {
            "familia": "Hándicap Asiático",
            "mercado": "Hándicap Asiático",
            "seleccion": f"{visit} -1.0",
            "equipo_ref": visit,
            "prob_pct": round(p_ah_a_m10_eff * 100.0, 1),
            "push_pct": round(p_ah_a_m10_push * 100.0, 1),
            "cuota_justa": _cuota_justa(p_ah_a_m10_eff),
            "cuota_mercado": cuotas["AH_AWAY_-1.0"],
            "ev_pct": _ev_handicap_entero_pct(p_ah_a_m10_win, p_ah_a_m10_push, cuotas["AH_AWAY_-1.0"]),
        },
        {
            "familia": "Hándicap Asiático",
            "mercado": "Hándicap Asiático",
            "seleccion": f"{visit} +0.5",
            "equipo_ref": visit,
            "prob_pct": round(p_ah_a_p05 * 100.0, 1),
            "push_pct": 0.0,
            "cuota_justa": _cuota_justa(p_ah_a_p05),
            "cuota_mercado": cuotas["AH_AWAY_+0.5"],
            "ev_pct": _ev_estandar_pct(p_ah_a_p05, cuotas["AH_AWAY_+0.5"]),
        },
        {
            "familia": "Hándicap Asiático",
            "mercado": "Hándicap Asiático",
            "seleccion": f"{visit} +1.0",
            "equipo_ref": visit,
            "prob_pct": round(p_ah_a_p10_eff * 100.0, 1),
            "push_pct": round(p_ah_a_p10_push * 100.0, 1),
            "cuota_justa": _cuota_justa(p_ah_a_p10_eff),
            "cuota_mercado": cuotas["AH_AWAY_+1.0"],
            "ev_pct": _ev_handicap_entero_pct(p_ah_a_p10_win, p_ah_a_p10_push, cuotas["AH_AWAY_+1.0"]),
        },
        # Total de Goles (Over/Under 2.5)
        {
            "familia": "O/U 2.5",
            "mercado": "Total de Goles (O/U 2.5)",
            "seleccion": "Over 2.5 Goles",
            "equipo_ref": local if p_1 >= p_2 else visit,
            "prob_pct": round(p_over25 * 100.0, 1),
            "push_pct": 0.0,
            "cuota_justa": _cuota_justa(p_over25),
            "cuota_mercado": cuotas["OVER_2.5"],
            "ev_pct": _ev_estandar_pct(p_over25, cuotas["OVER_2.5"]),
        },
        {
            "familia": "O/U 2.5",
            "mercado": "Total de Goles (O/U 2.5)",
            "seleccion": "Under 2.5 Goles",
            "equipo_ref": local if p_1 >= p_2 else visit,
            "prob_pct": round(p_under25 * 100.0, 1),
            "push_pct": 0.0,
            "cuota_justa": _cuota_justa(p_under25),
            "cuota_mercado": cuotas["UNDER_2.5"],
            "ev_pct": _ev_estandar_pct(p_under25, cuotas["UNDER_2.5"]),
        },
        # Ambos Equipos Anotan (BTTS - Sí / No)
        {
            "familia": "BTTS",
            "mercado": "Ambos Equipos Anotan (BTTS)",
            "seleccion": "BTTS - Sí",
            "equipo_ref": local if p_1 >= p_2 else visit,
            "prob_pct": round(p_btts_si * 100.0, 1),
            "push_pct": 0.0,
            "cuota_justa": _cuota_justa(p_btts_si),
            "cuota_mercado": cuotas["BTTS_SI"],
            "ev_pct": _ev_estandar_pct(p_btts_si, cuotas["BTTS_SI"]),
        },
        {
            "familia": "BTTS",
            "mercado": "Ambos Equipos Anotan (BTTS)",
            "seleccion": "BTTS - No",
            "equipo_ref": local if p_1 >= p_2 else visit,
            "prob_pct": round(p_btts_no * 100.0, 1),
            "push_pct": 0.0,
            "cuota_justa": _cuota_justa(p_btts_no),
            "cuota_mercado": cuotas["BTTS_NO"],
            "ev_pct": _ev_estandar_pct(p_btts_no, cuotas["BTTS_NO"]),
        },
    ]

    mkt_by_sel = {m["seleccion"]: m for m in mercados_detalle}
    # Alias directos para acceso seguro a ML Local (1), ML Empate (X) y ML Visitante (2)
    mkt_by_sel["ML_1"] = mercados_detalle[0]
    mkt_by_sel["ML_X"] = mercados_detalle[1]
    mkt_by_sel["ML_2"] = mercados_detalle[2]
    mkt_by_sel[f"{local} (1)"] = mercados_detalle[0]
    mkt_by_sel["Empate (X)"] = mercados_detalle[1]
    mkt_by_sel[f"{visit} (2)"] = mercados_detalle[2]

    # 6) EDGE BADGES AUTOMÁTICOS
    edge_badges: List[str] = []

    # Determinar quién es el underdog según cuotas de mercado 1X2 (o prob modelo si cuotas iguales)
    underdog_es_visita = cuotas["2"] >= cuotas["1"]
    if underdog_es_visita:
        ev_dog_ah05 = mkt_by_sel[f"{visit} +0.5"]["ev_pct"]
        ev_dog_dc = mkt_by_sel[f"{visit} o Empate (X2)"]["ev_pct"]
    else:
        ev_dog_ah05 = mkt_by_sel[f"{local} +0.5"]["ev_pct"]
        ev_dog_dc = mkt_by_sel[f"{local} o Empate (1X)"]["ev_pct"]

    # Badge 1: 🛡️ LOW-XG DOG (+0.5 / X2) si xG total <= 2.35 y +EV favorece al underdog
    if xg_total_mc <= 2.35 and (ev_dog_ah05 > 0.0 or ev_dog_dc > 0.0):
        edge_badges.append("🛡️ LOW-XG DOG (+0.5 / X2)")

    # Badge 2: 🔥 BTTS + OVER 2.5 si ambos superan el 58% en las mismas 5,000 simulaciones
    if (p_btts_si * 100.0) > 58.0 and (p_over25 * 100.0) > 58.0:
        edge_badges.append("🔥 BTTS + OVER 2.5")

    # Badge 3: 🪫 FATIGA ENTRE SEMANA solo cuando existe asimetría real (<= 3d vs >= 6d)
    if fatiga_loc or fatiga_vis:
        edge_badges.append("🪫 FATIGA ENTRE SEMANA")

    # Seleccionar PICK MODELO en igualdad de condiciones por mejor +EV real (cuota >= 1.45 y prob >= 45%)
    elegibles_modelo = [
        m for m in mercados_detalle
        if float(m["cuota_mercado"]) >= 1.45 and float(m["prob_pct"]) >= 45.0
    ]
    candidatos_ev_pos = [m for m in elegibles_modelo if float(m["ev_pct"]) > 0.0]
    if candidatos_ev_pos:
        mejor_pick = max(
            candidatos_ev_pos,
            key=lambda m: (
                float(m["ev_pct"]),
                1 if m["familia"] == "ML (1X2)" else 0,
                float(m["prob_pct"]),
            ),
        )
    elif elegibles_modelo:
        mejor_pick = max(
            elegibles_modelo,
            key=lambda m: (
                float(m["ev_pct"]),
                1 if m["familia"] == "ML (1X2)" else 0,
                float(m["prob_pct"]),
            ),
        )
    else:
        pool_cuota = [m for m in mercados_detalle if float(m["cuota_mercado"]) >= 1.45] or mercados_detalle
        mejor_pick = max(pool_cuota, key=lambda m: (float(m["ev_pct"]), float(m["prob_pct"])))

    # Sub-matriz 6x6 (0..5 goles) para heatmap interactivo en Streamlit
    matriz_6x6 = [
        [round(malla[i][j] * 100.0, 2) for j in range(6)]
        for i in range(6)
    ]

    fatiga_detalle: List[str] = []
    if fatiga_loc:
        fatiga_detalle.append(f"{local} ({dias_loc}d · {comp_prev_loc})")
    if fatiga_vis:
        fatiga_detalle.append(f"{visit} ({dias_vis}d · {comp_prev_vis})")

    return {
        "event_id": str(partido.get("event_id", "")),
        "liga_code": lc,
        "liga": liga_nombre,
        "flag": cfg["flag"],
        "accent_color": cfg["accent_color"],
        "fecha_cst": str(partido.get("fecha_cst", "")),
        "sort_key": int(partido.get("sort_key", 99999999)),
        "local": local,
        "visitante": visit,
        "partido": f"{local} vs {visit}",
        "logo_local": partido.get("logo_local") or obtener_escudo_espn_eu(local),
        "logo_visitante": partido.get("logo_visitante") or obtener_escudo_espn_eu(visit),
        "lambda_home": round(lam_home, 3),
        "lambda_away": round(lam_away, 3),
        "xg_home_sim": round(mean_home_mc, 2),
        "xg_away_sim": round(mean_away_mc, 2),
        "xg_total_sim": round(xg_total_mc, 2),
        "marcador_proyectado": marcador_proyectado,
        "league_avg_gf": round(avg_gf_liga, 3),
        "atk_local": st_loc["Atk_Rating"],
        "def_local": st_loc["Def_Rating"],
        "atk_visitante": st_vis["Atk_Rating"],
        "def_visitante": st_vis["Def_Rating"],
        "dias_descanso_local": dias_loc,
        "dias_descanso_visitante": dias_vis,
        "comp_previa_local": comp_prev_loc,
        "comp_previa_visitante": comp_prev_vis,
        "fatiga_local": fatiga_loc,
        "fatiga_visitante": fatiga_vis,
        "fatiga_detalle": " | ".join(fatiga_detalle) if fatiga_detalle else "Descanso completo (>= 4d)",
        "bajas_local": partido.get("bajas_local", []),
        "bajas_visitante": partido.get("bajas_visitante", []),
        "resumen_bajas_local": partido.get("resumen_bajas_local", "Sin bajas críticas"),
        "resumen_bajas_visitante": partido.get("resumen_bajas_visitante", "Sin bajas críticas"),
        "pen_ataque_local": pen_atk_loc,
        "pen_defensa_local": pen_def_loc,
        "pen_ataque_visitante": pen_atk_vis,
        "pen_defensa_visitante": pen_def_vis,
        "fuente_cuotas": str(odds_espn.get("fuente_cuotas", "Consenso Europeo")),
        "prob_1": round(p_1 * 100.0, 1),
        "prob_X": round(p_x * 100.0, 1),
        "prob_2": round(p_2 * 100.0, 1),
        "prob_ml_1": mercados_detalle[0]["prob_pct"],
        "cuota_ml_1": mercados_detalle[0]["cuota_mercado"],
        "cuota_justa_ml_1": mercados_detalle[0]["cuota_justa"],
        "ev_ml_1": mercados_detalle[0]["ev_pct"],
        "prob_ml_X": mercados_detalle[1]["prob_pct"],
        "cuota_ml_X": mercados_detalle[1]["cuota_mercado"],
        "cuota_justa_ml_X": mercados_detalle[1]["cuota_justa"],
        "ev_ml_X": mercados_detalle[1]["ev_pct"],
        "prob_ml_2": mercados_detalle[2]["prob_pct"],
        "cuota_ml_2": mercados_detalle[2]["cuota_mercado"],
        "cuota_justa_ml_2": mercados_detalle[2]["cuota_justa"],
        "ev_ml_2": mercados_detalle[2]["ev_pct"],
        "prob_1X": round(p_1x * 100.0, 1),
        "prob_X2": round(p_x2 * 100.0, 1),
        "prob_over25": round(p_over25 * 100.0, 1),
        "prob_under25": round(p_under25 * 100.0, 1),
        "prob_btts_si": round(p_btts_si * 100.0, 1),
        "prob_btts_no": round(p_btts_no * 100.0, 1),
        "prob_btts_over25_combo": round(p_btts_over25_combo * 100.0, 1),
        "cuotas": cuotas,
        "mercados": mercados_detalle,
        "mercados_map": mkt_by_sel,
        "mejor_pick": mejor_pick,
        "edge_badges": edge_badges,
        "edge_badges_str": " · ".join(edge_badges),
        "matriz_6x6": matriz_6x6,
        "n_simulaciones": n_sims,
    }


def ejecutar_simulacion_jornada_eu(
    paquete_espn: Optional[Dict[str, Any]] = None,
    dias_adelante: int = 6,
    n_sims: int = N_ITERACIONES_MC,
) -> Dict[str, Any]:
    """
    Ejecuta la ingesta multi-liga (si no se inyecta `paquete_espn`) y corre las
    5,000 simulaciones Bivariadas Poisson / Dixon-Coles para cada partido de las
    5 grandes ligas europeas.
    """
    if paquete_espn is None:
        paquete_espn = obtener_jornada_5_ligas_espn(dias_adelante=dias_adelante, consultar_bajas=True)

    df_stats: pd.DataFrame = paquete_espn["df_stats"]
    promedios_liga: Dict[str, float] = paquete_espn["promedios_liga"]
    partidos_raw: List[Dict[str, Any]] = paquete_espn["partidos"]

    stats_idx = _indexar_stats_por_liga_y_club(df_stats)
    resultados: List[Dict[str, Any]] = [
        simular_partido_eu(p, stats_idx, promedios_liga, n_sims=n_sims)
        for p in partidos_raw
    ]
    resultados.sort(key=lambda r: (r["sort_key"], r["liga"], r["partido"]))

    top_5_picks = seleccionar_top_5_picks_europa(resultados)
    df_rankings = construir_rankings_probabilidad_df(resultados)
    df_partidos = construir_proyecciones_partidos_df(resultados)
    df_bajas = construir_bajas_y_descanso_df(resultados)

    return {
        "resultados": resultados,
        "top_5_picks": top_5_picks,
        "df_rankings": df_rankings,
        "df_partidos": df_partidos,
        "df_bajas": df_bajas,
        "df_stats": df_stats,
        "promedios_liga": promedios_liga,
        "marcadores_recientes": paquete_espn.get("marcadores_recientes", []),
        "timestamp_utc": paquete_espn.get("timestamp_utc", ""),
    }


# ==============================================================================
# DATAFRAMES DE EXPORTACIÓN Y SELECCIÓN DE TOP 5 PICKS DE EUROPA
# ==============================================================================
def seleccionar_top_5_picks_europa(resultados: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Selecciona las 5 mejores oportunidades globales combinando las 5 grandes ligas
    europeas (máximo 1 pick por partido para diversificación institucional),
    priorizando +EV > 0, respaldo de probabilidad en 5,000 sims y Edge Badges.
    """
    candidatos: List[Dict[str, Any]] = []
    for res in resultados:
        for m in res["mercados"]:
            prob = float(m["prob_pct"])
            cuota_mkt = float(m["cuota_mercado"])
            ev = float(m["ev_pct"])
            # Filtro institucional: cuota >= 1.45 y probabilidad >= 45%, compitiendo en igualdad por +EV real
            if prob < 45.0 or cuota_mkt < 1.45:
                continue
            es_ml = 1 if m["familia"] == "ML (1X2)" else 0
            score_sharp = ev + (0.05 * es_ml)
            eq_ref = m.get("equipo_ref") or res["local"]
            logo_ref = res["logo_local"] if eq_ref == res["local"] else res["logo_visitante"]
            candidatos.append(
                {
                    "liga_code": res["liga_code"],
                    "liga": res["liga"],
                    "flag": res["flag"],
                    "partido": res["partido"],
                    "fecha_cst": res["fecha_cst"],
                    "marcador_proyectado": res["marcador_proyectado"],
                    "mercado": m["mercado"],
                    "familia": m["familia"],
                    "seleccion": m["seleccion"],
                    "prob_pct": prob,
                    "cuota_mercado": cuota_mkt,
                    "cuota_justa": float(m["cuota_justa"]),
                    "ev_pct": ev,
                    "logo_url": logo_ref,
                    "edge_badges": res["edge_badges"],
                    "edge_badges_str": res["edge_badges_str"],
                    "es_ev_pos": ev > 0.0,
                    "es_ml": es_ml,
                    "score_sharp": round(score_sharp, 3),
                }
            )

    positivos = [c for c in candidatos if c["es_ev_pos"]]
    pool = positivos if len(positivos) >= 5 else candidatos
    pool.sort(key=lambda x: (x["ev_pct"], x.get("es_ml", 0), x["prob_pct"]), reverse=True)

    top_5: List[Dict[str, Any]] = []
    partidos_usados = set()
    for c in pool:
        if c["partido"] not in partidos_usados:
            top_5.append(c)
            partidos_usados.add(c["partido"])
        if len(top_5) == 5:
            break

    if len(top_5) < 5:
        for c in pool:
            if c not in top_5:
                top_5.append(c)
            if len(top_5) == 5:
                break

    return top_5


def construir_rankings_probabilidad_df(resultados: List[Dict[str, Any]]) -> pd.DataFrame:
    """
    Construye la tabla maestra 'Rankings_Probabilidad' mezclando las 5 grandes ligas
    y TODOS los mercados: ML (1X2), Doble Oportunidad, Hándicap Asiático, O/U 2.5 y BTTS,
    ordenada estrictamente de MAYOR a MENOR 'Prob_Modelo_%'.
    """
    familias_incluidas = {
        "ML (1X2)",
        "Doble Oportunidad",
        "Hándicap Asiático",
        "O/U 2.5",
        "BTTS",
    }
    filas: List[Dict[str, Any]] = []

    for res in resultados:
        for m in res["mercados"]:
            if m["familia"] not in familias_incluidas:
                continue
            filas.append(
                {
                    "Rank": 0,
                    "Liga": res["liga"],
                    "Fecha_CST": res["fecha_cst"],
                    "Partido": res["partido"],
                    "Marcador_Proy": res["marcador_proyectado"],
                    "Mercado": m["familia"],
                    "Seleccion": m["seleccion"],
                    "Prob_Modelo_%": float(m["prob_pct"]),
                    "Cuota_Justa": float(m["cuota_justa"]),
                    "Cuota_Mercado": float(m["cuota_mercado"]),
                    "EV_%": float(m["ev_pct"]),
                    "Senal_Valor": "🔥 +EV SHARP" if float(m["ev_pct"]) > 0.0 else "⚪ NEUTRAL",
                    "Edge_Badges": res["edge_badges_str"] or "—",
                }
            )

    df = pd.DataFrame(filas)
    if df.empty:
        return pd.DataFrame(
            columns=[
                "Rank", "Liga", "Fecha_CST", "Partido", "Marcador_Proy",
                "Mercado", "Seleccion", "Prob_Modelo_%", "Cuota_Justa",
                "Cuota_Mercado", "EV_%", "Senal_Valor", "Edge_Badges",
            ]
        )

    df = df.sort_values(by=["Prob_Modelo_%", "EV_%"], ascending=[False, False]).reset_index(drop=True)
    df["Rank"] = range(1, len(df) + 1)
    return df


def construir_proyecciones_partidos_df(resultados: List[Dict[str, Any]]) -> pd.DataFrame:
    """
    Construye la pestaña 'Proyecciones_Partidos' incluyendo explícitamente Probabilidad,
    Cuota Decimal y +EV de ML (1X2) [ML Local (1), ML Empate (X), ML Visitante (2)],
    junto con Doble Oportunidad, Hándicap Asiático, O/U 2.5 y BTTS.
    """
    columnas_partidos = [
        "Liga", "Fecha_CST", "Local", "Visitante", "Marcador_Proy",
        "xG_Local", "xG_Visitante", "xG_Total",
        "ML_Local_1_Prob_%", "ML_Local_1_Cuota", "ML_Local_1_EV_%",
        "ML_Empate_X_Prob_%", "ML_Empate_X_Cuota", "ML_Empate_X_EV_%",
        "ML_Visita_2_Prob_%", "ML_Visita_2_Cuota", "ML_Visita_2_EV_%",
        "DC_1X_Prob_%", "DC_1X_Cuota", "DC_1X_EV_%",
        "DC_X2_Prob_%", "DC_X2_Cuota", "DC_X2_EV_%",
        "AH_Local_-0.5_Prob_%", "AH_Local_-0.5_Cuota", "AH_Local_-0.5_EV_%",
        "AH_Local_-1.0_Prob_%", "AH_Local_-1.0_Cuota", "AH_Local_-1.0_EV_%",
        "AH_Visita_+0.5_Prob_%", "AH_Visita_+0.5_Cuota", "AH_Visita_+0.5_EV_%",
        "AH_Visita_+1.0_Prob_%", "AH_Visita_+1.0_Cuota", "AH_Visita_+1.0_EV_%",
        "Over25_Prob_%", "Over25_Cuota", "Over25_EV_%",
        "Under25_Prob_%", "Under25_Cuota", "Under25_EV_%",
        "BTTS_Si_Prob_%", "BTTS_Si_Cuota", "BTTS_Si_EV_%",
        "BTTS_No_Prob_%", "BTTS_No_Cuota", "BTTS_No_EV_%",
        "Mercado_Pick_Modelo", "Mejor_Pick", "Prob_Pick_%", "Cuota_Pick", "EV_Pick_%", "Edge_Badges",
    ]
    filas: List[Dict[str, Any]] = []
    for r in resultados:
        mm = r["mercados_map"]
        loc = r["local"]
        vis = r["visitante"]
        mp = r["mejor_pick"]

        ml_1 = mm["ML_1"]
        ml_x = mm["ML_X"]
        ml_2 = mm["ML_2"]
        dc_1x = mm[f"{loc} o Empate (1X)"]
        dc_x2 = mm[f"{vis} o Empate (X2)"]
        ah_hm05 = mm[f"{loc} -0.5"]
        ah_hm10 = mm[f"{loc} -1.0"]
        ah_ap05 = mm[f"{vis} +0.5"]
        ah_ap10 = mm[f"{vis} +1.0"]
        ov25 = mm["Over 2.5 Goles"]
        un25 = mm["Under 2.5 Goles"]
        btts_s = mm["BTTS - Sí"]
        btts_n = mm["BTTS - No"]

        filas.append(
            {
                "Liga": r["liga"],
                "Fecha_CST": r["fecha_cst"],
                "Local": loc,
                "Visitante": vis,
                "Marcador_Proy": r["marcador_proyectado"],
                "xG_Local": r["xg_home_sim"],
                "xG_Visitante": r["xg_away_sim"],
                "xG_Total": r["xg_total_sim"],
                "ML_Local_1_Prob_%": ml_1["prob_pct"],
                "ML_Local_1_Cuota": ml_1["cuota_mercado"],
                "ML_Local_1_EV_%": ml_1["ev_pct"],
                "ML_Empate_X_Prob_%": ml_x["prob_pct"],
                "ML_Empate_X_Cuota": ml_x["cuota_mercado"],
                "ML_Empate_X_EV_%": ml_x["ev_pct"],
                "ML_Visita_2_Prob_%": ml_2["prob_pct"],
                "ML_Visita_2_Cuota": ml_2["cuota_mercado"],
                "ML_Visita_2_EV_%": ml_2["ev_pct"],
                "DC_1X_Prob_%": dc_1x["prob_pct"],
                "DC_1X_Cuota": dc_1x["cuota_mercado"],
                "DC_1X_EV_%": dc_1x["ev_pct"],
                "DC_X2_Prob_%": dc_x2["prob_pct"],
                "DC_X2_Cuota": dc_x2["cuota_mercado"],
                "DC_X2_EV_%": dc_x2["ev_pct"],
                "AH_Local_-0.5_Prob_%": ah_hm05["prob_pct"],
                "AH_Local_-0.5_Cuota": ah_hm05["cuota_mercado"],
                "AH_Local_-0.5_EV_%": ah_hm05["ev_pct"],
                "AH_Local_-1.0_Prob_%": ah_hm10["prob_pct"],
                "AH_Local_-1.0_Cuota": ah_hm10["cuota_mercado"],
                "AH_Local_-1.0_EV_%": ah_hm10["ev_pct"],
                "AH_Visita_+0.5_Prob_%": ah_ap05["prob_pct"],
                "AH_Visita_+0.5_Cuota": ah_ap05["cuota_mercado"],
                "AH_Visita_+0.5_EV_%": ah_ap05["ev_pct"],
                "AH_Visita_+1.0_Prob_%": ah_ap10["prob_pct"],
                "AH_Visita_+1.0_Cuota": ah_ap10["cuota_mercado"],
                "AH_Visita_+1.0_EV_%": ah_ap10["ev_pct"],
                "Over25_Prob_%": ov25["prob_pct"],
                "Over25_Cuota": ov25["cuota_mercado"],
                "Over25_EV_%": ov25["ev_pct"],
                "Under25_Prob_%": un25["prob_pct"],
                "Under25_Cuota": un25["cuota_mercado"],
                "Under25_EV_%": un25["ev_pct"],
                "BTTS_Si_Prob_%": btts_s["prob_pct"],
                "BTTS_Si_Cuota": btts_s["cuota_mercado"],
                "BTTS_Si_EV_%": btts_s["ev_pct"],
                "BTTS_No_Prob_%": btts_n["prob_pct"],
                "BTTS_No_Cuota": btts_n["cuota_mercado"],
                "BTTS_No_EV_%": btts_n["ev_pct"],
                "Mercado_Pick_Modelo": mp["familia"],
                "Mejor_Pick": f"{mp['seleccion']} @ {mp['cuota_mercado']:.2f}",
                "Prob_Pick_%": mp["prob_pct"],
                "Cuota_Pick": mp["cuota_mercado"],
                "EV_Pick_%": mp["ev_pct"],
                "Edge_Badges": r["edge_badges_str"] or "—",
            }
        )
    if not filas:
        return pd.DataFrame(columns=columnas_partidos)
    return pd.DataFrame(filas, columns=columnas_partidos)


def construir_bajas_y_descanso_df(resultados: List[Dict[str, Any]]) -> pd.DataFrame:
    """Construye la pestaña 'Bajas_y_Descanso' con impacto cuantitativo en lambda."""
    filas: List[Dict[str, Any]] = []
    for r in resultados:
        for cond, club, dias, comp_p, fatiga, res_bajas, p_atk, p_def in (
            (
                "LOCAL",
                r["local"],
                r["dias_descanso_local"],
                r["comp_previa_local"],
                r["fatiga_local"],
                r["resumen_bajas_local"],
                r["pen_ataque_local"],
                r["pen_defensa_local"],
            ),
            (
                "VISITANTE",
                r["visitante"],
                r["dias_descanso_visitante"],
                r["comp_previa_visitante"],
                r["fatiga_visitante"],
                r["resumen_bajas_visitante"],
                r["pen_ataque_visitante"],
                r["pen_defensa_visitante"],
            ),
        ):
            filas.append(
                {
                    "Liga": r["liga"],
                    "Fecha_CST": r["fecha_cst"],
                    "Partido": r["partido"],
                    "Equipo": club,
                    "Condicion": cond,
                    "Dias_Descanso": dias,
                    "Competicion_Previa": comp_p,
                    "Fatiga_Entre_Semana": "🪫 SÍ (Asimétrica <=3d vs >=6d)" if fatiga else "🟢 NO",
                    "Bajas_y_Suspensiones_ESPN": res_bajas,
                    "Penalizacion_Ataque_%": round(-p_atk * 100.0, 1),
                    "Vulnerabilidad_Defensa_%": round(p_def * 100.0, 1),
                }
            )
    if not filas:
        return pd.DataFrame(
            columns=[
                "Liga", "Fecha_CST", "Partido", "Equipo", "Condicion",
                "Dias_Descanso", "Competicion_Previa", "Fatiga_Entre_Semana",
                "Bajas_y_Suspensiones_ESPN", "Penalizacion_Ataque_%",
                "Vulnerabilidad_Defensa_%",
            ]
        )
    return pd.DataFrame(filas)


if __name__ == "__main__":
    salida = ejecutar_simulacion_jornada_eu()
    print(
        f"[ENGINE EUROPA TOP 5] Simulaciones completadas: {len(salida['resultados'])} partidos x "
        f"{N_ITERACIONES_MC:,} iteraciones."
    )
    print("\n🏆 TOP 5 PICKS DE EUROPA:")
    for idx, pk in enumerate(salida["top_5_picks"], start=1):
        print(
            f"  #{idx} [{pk['liga']}] {pk['partido']} ({pk['marcador_proyectado']}) -> "
            f"{pk['seleccion']} @ {pk['cuota_mercado']:.2f} | "
            f"Prob: {pk['prob_pct']:.1f}% | EV: {pk['ev_pct']:+.1f}% | {pk['edge_badges_str']}"
        )
