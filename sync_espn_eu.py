#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
 MÓDULO 1: sync_espn_eu.py
 TERMINAL SHARP: EUROPE TOP 5 QUANT
 ------------------------------------------------------------------------------
 Conector multi-liga en tiempo real con los endpoints públicos de ESPN para:
   - 'eng.1' (Premier League)
   - 'esp.1' (LaLiga)
   - 'ita.1' (Serie A)
   - 'ger.1' (Bundesliga)
   - 'fra.1' (Ligue 1)
   + Competiciones UEFA ('uefa.champions', 'uefa.europa', 'uefa.europa.conf')
     y copas domésticas para detección exacta de fatiga entre semana (<= 3 días).

 Funciones principales:
   1. Descarga calendario de la jornada, cuotas de mercado ESPN, marcadores
      recientes y escudos oficiales HD del CDN de ESPN.
   2. Normaliza exhaustivamente los nombres de los clubes europeos (0 KeyError,
      0 NaN) y calcula ratings ofensivos ('xG_For') y defensivos ('xGA_Against')
      estrictamente relativos al promedio real de CADA liga.
   3. Detecta bajas clave y suspensiones reportadas por ESPN en el summary de
      cada partido y calcula penalizaciones sobre 'lambda_home' / 'lambda_away'.
   4. Ejecuta auto-calibración post-jornada ('--calibrate') actualizando
      'eu_stats_completo.csv' y registrando el historial en 'eu_audit_log.csv'.
================================================================================
"""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import math
import os
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    from zoneinfo import ZoneInfo

    TZ_MONTERREY = ZoneInfo("America/Monterrey")
except Exception:
    TZ_MONTERREY = timezone(timedelta(hours=-6))

# Alias compatible con America/Monterrey (UTC-6 permanente)
TZ_CST = TZ_MONTERREY

import pandas as pd
import requests

STATS_CSV_PATH = "eu_stats_completo.csv"
AUDIT_LOG_CSV_PATH = "eu_audit_log.csv"

# ==============================================================================
# CONFIGURACIÓN DE LAS 5 GRANDES LIGAS EUROPEAS (AISLADAS POR PROMEDIO PROPIO)
# ==============================================================================
LEAGUES_CONFIG: Dict[str, Dict[str, Any]] = {
    "eng.1": {
        "code": "eng.1",
        "name": "Premier League",
        "country": "Inglaterra",
        "flag": "🏴󠁧󠁢󠁥󠁮󠁧󠁿",
        "default_avg_gf": 1.48,  # ~2.96 goles totales por partido
        "home_adv": 1.14,
        "away_factor": 0.94,
        "dixon_coles_rho": -0.045,
        "accent_color": "#38BDF8",
        "espn_league_logo": "https://a.espncdn.com/i/leaguelogos/soccer/500/23.png",
    },
    "esp.1": {
        "code": "esp.1",
        "name": "LaLiga",
        "country": "España",
        "flag": "🇪🇸",
        "default_avg_gf": 1.31,  # ~2.62 goles totales por partido
        "home_adv": 1.17,
        "away_factor": 0.92,
        "dixon_coles_rho": -0.055,
        "accent_color": "#FB7185",
        "espn_league_logo": "https://a.espncdn.com/i/leaguelogos/soccer/500/15.png",
    },
    "ita.1": {
        "code": "ita.1",
        "name": "Serie A",
        "country": "Italia",
        "flag": "🇮🇹",
        "default_avg_gf": 1.33,  # ~2.66 goles totales por partido
        "home_adv": 1.15,
        "away_factor": 0.93,
        "dixon_coles_rho": -0.050,
        "accent_color": "#3B82F6",
        "espn_league_logo": "https://a.espncdn.com/i/leaguelogos/soccer/500/12.png",
    },
    "ger.1": {
        "code": "ger.1",
        "name": "Bundesliga",
        "country": "Alemania",
        "flag": "🇩🇪",
        "default_avg_gf": 1.59,  # ~3.18 goles totales por partido
        "home_adv": 1.13,
        "away_factor": 0.95,
        "dixon_coles_rho": -0.035,
        "accent_color": "#EF4444",
        "espn_league_logo": "https://a.espncdn.com/i/leaguelogos/soccer/500/10.png",
    },
    "fra.1": {
        "code": "fra.1",
        "name": "Ligue 1",
        "country": "Francia",
        "flag": "🇫🇷",
        "default_avg_gf": 1.37,  # ~2.74 goles totales por partido
        "home_adv": 1.16,
        "away_factor": 0.93,
        "dixon_coles_rho": -0.048,
        "accent_color": "#00F5D4",
        "espn_league_logo": "https://a.espncdn.com/i/leaguelogos/soccer/500/9.png",
    },
}

LEAGUE_NAME_TO_CODE: Dict[str, str] = {
    cfg["name"]: code for code, cfg in LEAGUES_CONFIG.items()
}

# Competiciones europeas y copas para rastrear partidos entre semana (<= 3 días)
MIDWEEK_COMPETITIONS: Dict[str, str] = {
    "uefa.champions": "UEFA Champions League",
    "uefa.europa": "UEFA Europa League",
    "uefa.europa.conf": "UEFA Conference League",
    "eng.fa": "FA Cup",
    "eng.league_cup": "EFL Cup",
    "esp.copa_del_rey": "Copa del Rey",
    "ita.coppa_italia": "Coppa Italia",
    "ger.dfb_pokal": "DFB-Pokal",
    "fra.coupe_de_france": "Coupe de France",
}

ESPN_SCOREBOARD_TPL = "https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/scoreboard"
ESPN_STANDINGS_TPL = "https://site.api.espn.com/apis/v2/sports/soccer/{league}/standings"
ESPN_SUMMARY_TPL = "https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/summary?event={event_id}"
ESPN_LOGO_CDN_TPL = "https://a.espncdn.com/i/teamlogos/soccer/500/{team_id}.png"

HTTP_HEADERS = {
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) TerminalSharpQuant/2.0",
}

# ==============================================================================
# IDs OFICIALES DE ESPN CDN Y NORMALIZADOR CANÓNICO MULTI-LIGA
# ==============================================================================
ESPN_EU_TEAM_IDS: Dict[str, str] = {
    # Premier League (eng.1)
    "Arsenal": "359",
    "Aston Villa": "362",
    "Bournemouth": "349",
    "Brentford": "337",
    "Brighton & Hove Albion": "331",
    "Burnley": "379",
    "Chelsea": "363",
    "Coventry City": "388",
    "Crystal Palace": "384",
    "Everton": "368",
    "Fulham": "370",
    "Hull City": "306",
    "Ipswich Town": "373",
    "Leeds United": "357",
    "Leicester City": "375",
    "Liverpool": "364",
    "Luton Town": "301",
    "Manchester City": "382",
    "Manchester United": "360",
    "Newcastle United": "361",
    "Nottingham Forest": "393",
    "Sheffield United": "398",
    "Southampton": "376",
    "Sunderland": "366",
    "Tottenham Hotspur": "367",
    "West Ham United": "371",
    "Wolverhampton Wanderers": "380",
    # LaLiga (esp.1)
    "Alavés": "96",
    "Athletic Club": "93",
    "Atlético Madrid": "1068",
    "Barcelona": "83",
    "Celta Vigo": "85",
    "Deportivo La Coruña": "90",
    "Elche": "3751",
    "Espanyol": "88",
    "Getafe": "2922",
    "Girona": "9812",
    "Granada": "3747",
    "Las Palmas": "98",
    "Leganés": "17534",
    "Levante": "1538",
    "Málaga": "99",
    "Mallorca": "84",
    "Osasuna": "97",
    "Racing Santander": "87",
    "Rayo Vallecano": "101",
    "Real Betis": "244",
    "Real Madrid": "86",
    "Real Oviedo": "92",
    "Real Sociedad": "89",
    "Real Valladolid": "95",
    "Sevilla": "243",
    "Valencia": "94",
    "Villarreal": "102",
    # Serie A (ita.1)
    "AC Milan": "103",
    "AS Roma": "104",
    "Atalanta": "105",
    "Bologna": "107",
    "Cagliari": "2925",
    "Como": "2572",
    "Cremonese": "4050",
    "Empoli": "2574",
    "Fiorentina": "109",
    "Frosinone": "4057",
    "Genoa": "3263",
    "Hellas Verona": "119",
    "Inter Milan": "110",
    "Juventus": "111",
    "Lazio": "112",
    "Lecce": "113",
    "Monza": "4007",
    "Napoli": "114",
    "Parma": "115",
    "Pisa": "3956",
    "Salernitana": "3240",
    "Sassuolo": "3997",
    "Torino": "239",
    "Udinese": "118",
    "Venezia": "17530",
    # Bundesliga (ger.1)
    "Bayer Leverkusen": "131",
    "Bayern Munich": "132",
    "Borussia Dortmund": "124",
    "Borussia Mönchengladbach": "268",
    "Eintracht Frankfurt": "125",
    "FC Augsburg": "3841",
    "FC Heidenheim": "6418",
    "FC Köln": "122",
    "FC St. Pauli": "270",
    "FSV Mainz 05": "2950",
    "Hamburger SV": "127",
    "Holstein Kiel": "7884",
    "RB Leipzig": "11420",
    "SC Freiburg": "126",
    "SC Paderborn 07": "3307",
    "Schalke 04": "133",
    "SV Darmstadt 98": "3812",
    "SV Elversberg": "10388",
    "TSG Hoffenheim": "7911",
    "Union Berlin": "598",
    "VfB Stuttgart": "134",
    "VfL Bochum": "121",
    "VfL Wolfsburg": "138",
    "Werder Bremen": "137",
    # Ligue 1 (fra.1)
    "AS Monaco": "174",
    "AS Saint-Étienne": "178",
    "Angers": "7868",
    "Auxerre": "172",
    "Clermont Foot": "3171",
    "FC Nantes": "165",
    "Le Havre": "3236",
    "Le Mans": "2697",
    "Lille": "166",
    "Lorient": "273",
    "Metz": "177",
    "Montpellier": "274",
    "OGC Nice": "2502",
    "Olympique Lyonnais": "167",
    "Olympique Marseille": "176",
    "Paris FC": "6851",
    "Paris Saint-Germain": "160",
    "RC Lens": "175",
    "RC Strasbourg": "180",
    "Stade Brestois": "6997",
    "Stade Rennais": "169",
    "Stade de Reims": "179",
    "Toulouse": "173",
    "Troyes": "170",
}

# Cache dinámico en memoria para escudos reportados directamente por ESPN API
_DYNAMIC_LOGO_CACHE: Dict[str, str] = {}

# Mapeo exhaustivo de variantes ESPN / abreviaturas / nombres locales -> Canónico
CLUB_ALIASES_RAW: Dict[str, str] = {
    # --- PREMIER LEAGUE ---
    "arsenal": "Arsenal",
    "arsenal fc": "Arsenal",
    "aston villa": "Aston Villa",
    "villa": "Aston Villa",
    "afc bournemouth": "Bournemouth",
    "bournemouth": "Bournemouth",
    "brentford": "Brentford",
    "brentford fc": "Brentford",
    "brighton": "Brighton & Hove Albion",
    "brighton and hove albion": "Brighton & Hove Albion",
    "brighton hove albion": "Brighton & Hove Albion",
    "burnley": "Burnley",
    "burnley fc": "Burnley",
    "chelsea": "Chelsea",
    "chelsea fc": "Chelsea",
    "crystal palace": "Crystal Palace",
    "palace": "Crystal Palace",
    "everton": "Everton",
    "everton fc": "Everton",
    "fulham": "Fulham",
    "fulham fc": "Fulham",
    "ipswich": "Ipswich Town",
    "ipswich town": "Ipswich Town",
    "leeds": "Leeds United",
    "leeds united": "Leeds United",
    "leeds utd": "Leeds United",
    "leicester": "Leicester City",
    "leicester city": "Leicester City",
    "liverpool": "Liverpool",
    "liverpool fc": "Liverpool",
    "luton": "Luton Town",
    "luton town": "Luton Town",
    "man city": "Manchester City",
    "manchester city": "Manchester City",
    "mcfc": "Manchester City",
    "man united": "Manchester United",
    "man utd": "Manchester United",
    "manchester united": "Manchester United",
    "manchester utd": "Manchester United",
    "mufc": "Manchester United",
    "newcastle": "Newcastle United",
    "newcastle united": "Newcastle United",
    "newcastle utd": "Newcastle United",
    "nottm forest": "Nottingham Forest",
    "nottingham forest": "Nottingham Forest",
    "nottingham": "Nottingham Forest",
    "forest": "Nottingham Forest",
    "sheffield united": "Sheffield United",
    "sheffield utd": "Sheffield United",
    "southampton": "Southampton",
    "sunderland": "Sunderland",
    "sunderland afc": "Sunderland",
    "tottenham": "Tottenham Hotspur",
    "tottenham hotspur": "Tottenham Hotspur",
    "spurs": "Tottenham Hotspur",
    "west ham": "West Ham United",
    "west ham united": "West Ham United",
    "west ham utd": "West Ham United",
    "wolves": "Wolverhampton Wanderers",
    "wolverhampton": "Wolverhampton Wanderers",
    "wolverhampton wanderers": "Wolverhampton Wanderers",
    # --- LALIGA ---
    "alaves": "Alavés",
    "deportivo alaves": "Alavés",
    "cd alaves": "Alavés",
    "athletic": "Athletic Club",
    "athletic club": "Athletic Club",
    "athletic bilbao": "Athletic Club",
    "athletic club bilbao": "Athletic Club",
    "atletico": "Atlético Madrid",
    "atletico madrid": "Atlético Madrid",
    "atletico de madrid": "Atlético Madrid",
    "club atletico de madrid": "Atlético Madrid",
    "atleti": "Atlético Madrid",
    "barcelona": "Barcelona",
    "fc barcelona": "Barcelona",
    "barca": "Barcelona",
    "celta": "Celta Vigo",
    "celta vigo": "Celta Vigo",
    "rc celta": "Celta Vigo",
    "celta de vigo": "Celta Vigo",
    "elche": "Elche",
    "elche cf": "Elche",
    "espanyol": "Espanyol",
    "rcd espanyol": "Espanyol",
    "espanyol barcelona": "Espanyol",
    "getafe": "Getafe",
    "getafe cf": "Getafe",
    "girona": "Girona",
    "girona fc": "Girona",
    "granada": "Granada",
    "granada cf": "Granada",
    "las palmas": "Las Palmas",
    "ud las palmas": "Las Palmas",
    "leganes": "Leganés",
    "cd leganes": "Leganés",
    "levante": "Levante",
    "levante ud": "Levante",
    "mallorca": "Mallorca",
    "rcd mallorca": "Mallorca",
    "osasuna": "Osasuna",
    "ca osasuna": "Osasuna",
    "rayo": "Rayo Vallecano",
    "rayo vallecano": "Rayo Vallecano",
    "betis": "Real Betis",
    "real betis": "Real Betis",
    "real betis balompie": "Real Betis",
    "real madrid": "Real Madrid",
    "real madrid cf": "Real Madrid",
    "oviedo": "Real Oviedo",
    "real oviedo": "Real Oviedo",
    "real sociedad": "Real Sociedad",
    "la real": "Real Sociedad",
    "valladolid": "Real Valladolid",
    "real valladolid": "Real Valladolid",
    "real valladolid cf": "Real Valladolid",
    "sevilla": "Sevilla",
    "sevilla fc": "Sevilla",
    "valencia": "Valencia",
    "valencia cf": "Valencia",
    "villarreal": "Villarreal",
    "villarreal cf": "Villarreal",
    # --- SERIE A ---
    "milan": "AC Milan",
    "ac milan": "AC Milan",
    "roma": "AS Roma",
    "as roma": "AS Roma",
    "atalanta": "Atalanta",
    "atalanta bc": "Atalanta",
    "bologna": "Bologna",
    "bologna fc": "Bologna",
    "bologna fc 1909": "Bologna",
    "cagliari": "Cagliari",
    "cagliari calcio": "Cagliari",
    "como": "Como",
    "como 1907": "Como",
    "cremonese": "Cremonese",
    "us cremonese": "Cremonese",
    "empoli": "Empoli",
    "empoli fc": "Empoli",
    "fiorentina": "Fiorentina",
    "acf fiorentina": "Fiorentina",
    "genoa": "Genoa",
    "genoa cfc": "Genoa",
    "verona": "Hellas Verona",
    "hellas verona": "Hellas Verona",
    "inter": "Inter Milan",
    "inter milan": "Inter Milan",
    "internazionale": "Inter Milan",
    "fc internazionale": "Inter Milan",
    "fc internazionale milano": "Inter Milan",
    "juventus": "Juventus",
    "juve": "Juventus",
    "juventus fc": "Juventus",
    "lazio": "Lazio",
    "ss lazio": "Lazio",
    "lecce": "Lecce",
    "us lecce": "Lecce",
    "monza": "Monza",
    "ac monza": "Monza",
    "napoli": "Napoli",
    "ssc napoli": "Napoli",
    "parma": "Parma",
    "parma calcio": "Parma",
    "parma calcio 1913": "Parma",
    "pisa": "Pisa",
    "pisa sc": "Pisa",
    "pisa sporting club": "Pisa",
    "salernitana": "Salernitana",
    "us salernitana 1919": "Salernitana",
    "sassuolo": "Sassuolo",
    "us sassuolo": "Sassuolo",
    "torino": "Torino",
    "torino fc": "Torino",
    "udinese": "Udinese",
    "udinese calcio": "Udinese",
    "venezia": "Venezia",
    "venezia fc": "Venezia",
    # --- BUNDESLIGA ---
    "leverkusen": "Bayer Leverkusen",
    "bayer leverkusen": "Bayer Leverkusen",
    "bayer 04 leverkusen": "Bayer Leverkusen",
    "bayern": "Bayern Munich",
    "bayern munich": "Bayern Munich",
    "bayern munchen": "Bayern Munich",
    "fc bayern munich": "Bayern Munich",
    "fc bayern munchen": "Bayern Munich",
    "dortmund": "Borussia Dortmund",
    "borussia dortmund": "Borussia Dortmund",
    "bvb": "Borussia Dortmund",
    "gladbach": "Borussia Mönchengladbach",
    "monchengladbach": "Borussia Mönchengladbach",
    "m gladbach": "Borussia Mönchengladbach",
    "borussia monchengladbach": "Borussia Mönchengladbach",
    "borussia m gladbach": "Borussia Mönchengladbach",
    "frankfurt": "Eintracht Frankfurt",
    "eintracht frankfurt": "Eintracht Frankfurt",
    "augsburg": "FC Augsburg",
    "fc augsburg": "FC Augsburg",
    "heidenheim": "FC Heidenheim",
    "fc heidenheim": "FC Heidenheim",
    "1 fc heidenheim": "FC Heidenheim",
    "1 fc heidenheim 1846": "FC Heidenheim",
    "koln": "FC Köln",
    "fc koln": "FC Köln",
    "1 fc koln": "FC Köln",
    "cologne": "FC Köln",
    "fc cologne": "FC Köln",
    "st pauli": "FC St. Pauli",
    "fc st pauli": "FC St. Pauli",
    "mainz": "FSV Mainz 05",
    "mainz 05": "FSV Mainz 05",
    "fsv mainz 05": "FSV Mainz 05",
    "1 fsv mainz 05": "FSV Mainz 05",
    "hamburg": "Hamburger SV",
    "hamburger sv": "Hamburger SV",
    "hsv": "Hamburger SV",
    "holstein kiel": "Holstein Kiel",
    "kiel": "Holstein Kiel",
    "leipzig": "RB Leipzig",
    "rb leipzig": "RB Leipzig",
    "rasenballsport leipzig": "RB Leipzig",
    "freiburg": "SC Freiburg",
    "sc freiburg": "SC Freiburg",
    "darmstadt": "SV Darmstadt 98",
    "sv darmstadt 98": "SV Darmstadt 98",
    "hoffenheim": "TSG Hoffenheim",
    "tsg hoffenheim": "TSG Hoffenheim",
    "tsg 1899 hoffenheim": "TSG Hoffenheim",
    "union berlin": "Union Berlin",
    "1 fc union berlin": "Union Berlin",
    "fc union berlin": "Union Berlin",
    "stuttgart": "VfB Stuttgart",
    "vfb stuttgart": "VfB Stuttgart",
    "bochum": "VfL Bochum",
    "vfl bochum": "VfL Bochum",
    "vfl bochum 1848": "VfL Bochum",
    "wolfsburg": "VfL Wolfsburg",
    "vfl wolfsburg": "VfL Wolfsburg",
    "werder bremen": "Werder Bremen",
    "sv werder bremen": "Werder Bremen",
    "bremen": "Werder Bremen",
    # --- LIGUE 1 ---
    "monaco": "AS Monaco",
    "as monaco": "AS Monaco",
    "saint etienne": "AS Saint-Étienne",
    "st etienne": "AS Saint-Étienne",
    "as saint etienne": "AS Saint-Étienne",
    "angers": "Angers",
    "angers sco": "Angers",
    "auxerre": "Auxerre",
    "aj auxerre": "Auxerre",
    "clermont": "Clermont Foot",
    "clermont foot": "Clermont Foot",
    "clermont foot 63": "Clermont Foot",
    "nantes": "FC Nantes",
    "fc nantes": "FC Nantes",
    "le havre": "Le Havre",
    "le havre ac": "Le Havre",
    "lille": "Lille",
    "losc": "Lille",
    "losc lille": "Lille",
    "lille osc": "Lille",
    "lorient": "Lorient",
    "fc lorient": "Lorient",
    "metz": "Metz",
    "fc metz": "Metz",
    "montpellier": "Montpellier",
    "montpellier hsc": "Montpellier",
    "nice": "OGC Nice",
    "ogc nice": "OGC Nice",
    "lyon": "Olympique Lyonnais",
    "olympique lyonnais": "Olympique Lyonnais",
    "ol": "Olympique Lyonnais",
    "marseille": "Olympique Marseille",
    "olympique marseille": "Olympique Marseille",
    "olympique de marseille": "Olympique Marseille",
    "om": "Olympique Marseille",
    "paris fc": "Paris FC",
    "psg": "Paris Saint-Germain",
    "paris saint germain": "Paris Saint-Germain",
    "paris sg": "Paris Saint-Germain",
    "lens": "RC Lens",
    "rc lens": "RC Lens",
    "racing club de lens": "RC Lens",
    "strasbourg": "RC Strasbourg",
    "rc strasbourg": "RC Strasbourg",
    "rc strasbourg alsace": "RC Strasbourg",
    "strasbourg alsace": "RC Strasbourg",
    "brest": "Stade Brestois",
    "stade brestois": "Stade Brestois",
    "stade brestois 29": "Stade Brestois",
    "rennes": "Stade Rennais",
    "stade rennais": "Stade Rennais",
    "stade rennais fc": "Stade Rennais",
    "reims": "Stade de Reims",
    "stade de reims": "Stade de Reims",
    "toulouse": "Toulouse",
    "toulouse fc": "Toulouse",
    "coventry": "Coventry City",
    "coventry city": "Coventry City",
    "hull": "Hull City",
    "hull city": "Hull City",
    "deportivo": "Deportivo La Coruña",
    "deportivo la coruna": "Deportivo La Coruña",
    "rc deportivo": "Deportivo La Coruña",
    "racing santander": "Racing Santander",
    "real racing club": "Racing Santander",
    "malaga": "Málaga",
    "malaga cf": "Málaga",
    "frosinone": "Frosinone",
    "frosinone calcio": "Frosinone",
    "hamburg sv": "Hamburger SV",
    "sv elversberg": "SV Elversberg",
    "elversberg": "SV Elversberg",
    "sc paderborn 07": "SC Paderborn 07",
    "paderborn": "SC Paderborn 07",
    "schalke": "Schalke 04",
    "schalke 04": "Schalke 04",
    "fc schalke 04": "Schalke 04",
    "le mans": "Le Mans",
    "le mans fc": "Le Mans",
    "troyes": "Troyes",
    "estac troyes": "Troyes",
}


def limpiar_clave_texto(texto: Any) -> str:
    """Normaliza tildes, diéresis, signos y espacios para cruces deterministas."""
    raw = str(texto or "").strip().lower()
    raw = raw.replace("&", " and ").replace("ø", "o").replace("ß", "ss").replace("œ", "oe")
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", raw) if unicodedata.category(c) != "Mn"
    )
    limpio = "".join(c if (c.isalnum() or c.isspace()) else " " for c in sin_tildes)
    return " ".join(limpio.split())


_NORMALIZED_ALIASES: Dict[str, str] = {
    limpiar_clave_texto(k): v for k, v in CLUB_ALIASES_RAW.items()
}
for _canon_club in ESPN_EU_TEAM_IDS:
    _NORMALIZED_ALIASES[limpiar_clave_texto(_canon_club)] = _canon_club


def normalizar_club_eu(nombre: Any) -> str:
    """
    Resuelve cualquier variante de nombre de ESPN, apuestas o CSV al nombre
    canónico estándar sin producir jamás KeyError ni cadena vacía.
    """
    raw = str(nombre or "").strip()
    if not raw:
        return "Club Europeo"

    key = limpiar_clave_texto(raw)
    if key in _NORMALIZED_ALIASES:
        return _NORMALIZED_ALIASES[key]

    # Eliminar prefijos/sufijos genéricos (FC, CF, AC, SC, AFC, 1899, 04, etc.)
    tokens_ruido = {
        "fc", "cf", "afc", "sc", "ac", "as", "ss", "ssc", "us", "ud", "cd",
        "rc", "rcd", "ca", "sv", "vfb", "vfl", "tsg", "fsv", "1", "04", "05",
        "1846", "1848", "1899", "1907", "1909", "1913", "1919", "29", "63",
        "calcio", "club", "de", "foot", "futbol",
    }
    tokens_utiles = [t for t in key.split() if t not in tokens_ruido]
    key_reducida = " ".join(tokens_utiles)
    if key_reducida in _NORMALIZED_ALIASES:
        return _NORMALIZED_ALIASES[key_reducida]

    # Búsqueda por coincidencia de subconjunto de tokens
    if tokens_utiles:
        mejor_canon: Optional[str] = None
        mejor_score = 0.0
        set_q = set(tokens_utiles)
        for alias_k, canon_v in _NORMALIZED_ALIASES.items():
            alias_tokens = {t for t in alias_k.split() if t not in tokens_ruido}
            if not alias_tokens:
                continue
            inter = len(set_q & alias_tokens)
            if inter > 0:
                score = inter / max(len(set_q), len(alias_tokens))
                if score > mejor_score:
                    mejor_score = score
                    mejor_canon = canon_v
        if mejor_canon and mejor_score >= 0.60:
            return mejor_canon

    return raw


def obtener_escudo_espn_eu(
    nombre_club: str,
    espn_team_id: Optional[str] = None,
    logo_url_api: Optional[str] = None,
) -> str:
    """
    Devuelve el escudo oficial PNG 500x500 del CDN de ESPN para un club europeo.
    Prioriza la URL oficial devuelta por ESPN API, luego el ID de ESPN y finalmente
    el diccionario verificado de los clubes europeos.
    """
    canon = normalizar_club_eu(nombre_club)

    if logo_url_api and str(logo_url_api).startswith("http"):
        _DYNAMIC_LOGO_CACHE[canon] = str(logo_url_api).strip()
        return _DYNAMIC_LOGO_CACHE[canon]

    if canon in _DYNAMIC_LOGO_CACHE:
        return _DYNAMIC_LOGO_CACHE[canon]

    tid = str(espn_team_id or "").strip()
    if tid.isdigit():
        url = ESPN_LOGO_CDN_TPL.format(team_id=tid)
        _DYNAMIC_LOGO_CACHE[canon] = url
        return url

    mapped_id = ESPN_EU_TEAM_IDS.get(canon, "")
    if mapped_id:
        return ESPN_LOGO_CDN_TPL.format(team_id=mapped_id)

    return "https://a.espncdn.com/i/leaguelogos/soccer/500/2.png"


def _american_to_decimal(odd_val: Any) -> Optional[float]:
    """Convierte momios americanos (-125, +160, 'EVEN') o decimales a cuota decimal limpia."""
    if odd_val is None:
        return None
    txt = str(odd_val).strip().upper()
    if not txt or txt in ("NONE", "NAN", "N/A", "OFF"):
        return None
    if txt in ("EVEN", "EV", "PK"):
        return 2.00
    try:
        val = float(txt.replace(",", ""))
    except ValueError:
        return None
    if math.isnan(val) or val == 0:
        return None
    # Si ya viene en formato decimal europeo (ej. 1.85, 2.40, 3.60)
    if 1.01 <= val <= 35.0 and "+" not in txt and "-" not in txt:
        return round(val, 2)
    if val >= 100:
        return round(1.0 + (val / 100.0), 2)
    if val <= -100:
        return round(1.0 + (100.0 / abs(val)), 2)
    return None


def _parse_iso_utc(iso_str: str) -> Optional[datetime]:
    """Parsea timestamp ISO-8601 de ESPN (ej. '2026-12-19T15:00Z') a datetime UTC."""
    if not iso_str:
        return None
    txt = str(iso_str).strip()
    try:
        if txt.endswith("Z"):
            txt = txt[:-1] + "+00:00"
        dt = datetime.fromisoformat(txt)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def formatear_fecha_cst(dt_utc: Optional[datetime]) -> Tuple[int, str]:
    """Convierte un datetime UTC ('event[\"date\"]') a 'America/Monterrey' (UTC-6) legible."""
    if dt_utc is None:
        return 99999999, "POR DEFINIR CST"
    dt_mty = dt_utc.astimezone(TZ_MONTERREY)
    dias_es = ["LUN", "MAR", "MIÉ", "JUE", "VIE", "SÁB", "DOM"]
    dia_lbl = dias_es[dt_mty.weekday()]
    sort_key = int(dt_mty.strftime("%Y%m%d%H%M"))
    return sort_key, f"{dia_lbl} {dt_mty.strftime('%d/%m · %H:%M')} CST"


def _extraer_url_logo_team_obj(team_obj: Dict[str, Any]) -> Optional[str]:
    """Extrae el escudo oficial de ESPN desde `team['logo']` (scoreboard) o `team['logos']` (standings)."""
    direct_logo = team_obj.get("logo")
    if direct_logo and str(direct_logo).startswith("http"):
        return str(direct_logo).strip()
    logos = team_obj.get("logos", []) or []
    if logos and isinstance(logos[0], dict):
        href = logos[0].get("href")
        if href and str(href).startswith("http"):
            return str(href).strip()
    return None


def _http_get_json(url: str, params: Optional[Dict[str, Any]] = None, timeout: float = 8.0) -> Optional[Dict[str, Any]]:
    """Realiza GET resiliente contra ESPN API devolviendo dict JSON o None si falla."""
    try:
        resp = requests.get(url, params=params, headers=HTTP_HEADERS, timeout=timeout)
        if resp.status_code == 200:
            return resp.json()
    except Exception:
        return None
    return None


def _http_get_scoreboard_fecha(comp_code: str, fecha_ymd: str, timeout: float = 8.0) -> Tuple[List[Dict[str, Any]], str, int]:
    """
    Consulta explícitamente `.../scoreboard?dates=YYYYMMDD` para una fecha en
    'America/Monterrey' (UTC-6), devolviendo `(events, url_consultada, status_code)`.
    Nota: ESPN Soccer rechaza rangos con guion en algunos entornos (HTTP 400),
    mientras que `?dates=YYYYMMDD` responde HTTP 200 con la cartelera exacta.
    """
    url_full = f"{ESPN_SCOREBOARD_TPL.format(league=comp_code)}?dates={fecha_ymd}"
    try:
        resp = requests.get(url_full, headers=HTTP_HEADERS, timeout=timeout)
        status = int(resp.status_code)
        if status == 200:
            payload = resp.json()
            eventos = payload.get("events", []) or []
            return eventos, url_full, status
        print(f"[ERROR ESPN] {comp_code} devolvió HTTP {status} al consultar {url_full}")
        return [], url_full, status
    except Exception as exc:
        print(f"[ERROR ESPN] Excepción de red en {url_full}: {exc}")
        return [], url_full, 0


# ==============================================================================
# 1. INGESTA DE STANDINGS Y RATINGS RELATIVOS AISLADOS POR LIGA
# ==============================================================================
def cargar_stats_base_csv(ruta_csv: str = STATS_CSV_PATH) -> pd.DataFrame:
    """Carga el CSV maestro de ratings europeos garantizando tipos limpios sin NaN."""
    if os.path.exists(ruta_csv):
        df = pd.read_csv(ruta_csv)
    else:
        df = pd.DataFrame(
            columns=[
                "Liga_Code", "Liga", "Equipo", "ESPN_ID", "PJ",
                "xG_For", "xGA_Against", "League_Avg_GF",
                "Atk_Rating", "Def_Rating", "Home_Adv", "Jerarquia",
            ]
        )

    df["Equipo"] = df["Equipo"].apply(normalizar_club_eu)
    for col, default_v in (
        ("PJ", 15.0),
        ("xG_For", 1.38),
        ("xGA_Against", 1.38),
        ("League_Avg_GF", 1.38),
        ("Atk_Rating", 1.0),
        ("Def_Rating", 1.0),
        ("Home_Adv", 1.15),
        ("Jerarquia", 7.5),
    ):
        if col not in df.columns:
            df[col] = default_v
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(default_v)

    return df


def _extraer_tabla_standings_liga(liga_code: str) -> List[Dict[str, Any]]:
    """
    Descarga la clasificación oficial de ESPN para `liga_code` y extrae PJ, GF, GC,
    ID y escudo oficial de cada club de ESA liga exclusivamente.
    """
    url = ESPN_STANDINGS_TPL.format(league=liga_code)
    data = _http_get_json(url, timeout=8.0)
    if not data:
        return []

    entries: List[Dict[str, Any]] = []
    # ESPN puede anidar entries en children[0].standings.entries o standings.entries
    bloques = data.get("children", [])
    if bloques:
        for ch in bloques:
            st = ch.get("standings", {})
            if isinstance(st, dict) and st.get("entries"):
                entries.extend(st.get("entries", []))
    elif isinstance(data.get("standings"), dict):
        entries.extend(data["standings"].get("entries", []))

    filas_liga: List[Dict[str, Any]] = []
    for ent in entries:
        team_obj = ent.get("team", {}) or {}
        raw_name = team_obj.get("displayName") or team_obj.get("name") or team_obj.get("shortDisplayName")
        if not raw_name:
            continue
        canon_name = normalizar_club_eu(raw_name)
        tid = str(team_obj.get("id", "")).strip()
        logos = team_obj.get("logos", []) or []
        logo_href = logos[0].get("href") if logos and isinstance(logos[0], dict) else None
        obtener_escudo_espn_eu(canon_name, espn_team_id=tid, logo_url_api=logo_href)

        stats_map: Dict[str, float] = {}
        for st_item in ent.get("stats", []) or []:
            nm = str(st_item.get("name", "")).strip()
            val = st_item.get("value")
            if nm and val is not None:
                try:
                    stats_map[nm] = float(val)
                except (TypeError, ValueError):
                    pass

        pj = stats_map.get("gamesPlayed", 0.0)
        gf = stats_map.get("pointsFor", stats_map.get("goalsFor", 0.0))
        ga = stats_map.get("pointsAgainst", stats_map.get("goalsAgainst", 0.0))
        if pj > 0:
            filas_liga.append(
                {
                    "Liga_Code": liga_code,
                    "Liga": LEAGUES_CONFIG[liga_code]["name"],
                    "Equipo": canon_name,
                    "ESPN_ID": tid or ESPN_EU_TEAM_IDS.get(canon_name, ""),
                    "PJ": int(pj),
                    "GF": float(gf),
                    "GA": float(ga),
                }
            )
    return filas_liga


def sincronizar_ratings_5_ligas(
    guardar_csv: bool = True,
    ruta_csv: str = STATS_CSV_PATH,
) -> Tuple[pd.DataFrame, Dict[str, float]]:
    """
    Sincroniza las 5 grandes ligas europeas en paralelo desde ESPN Standings,
    calculando 'xG_For', 'xGA_Against', 'Atk_Rating' y 'Def_Rating' de forma
    100% AISLADA respecto al promedio real ('League_Avg_GF') de CADA liga
    (sin mezclar jamás Bundesliga con Serie A o LaLiga).
    """
    df_base = cargar_stats_base_csv(ruta_csv)
    base_idx: Dict[Tuple[str, str], Dict[str, Any]] = {}
    base_by_team: Dict[str, Dict[str, Any]] = {}
    for _, row in df_base.iterrows():
        r_d = row.to_dict()
        eq = normalizar_club_eu(r_d["Equipo"])
        lc = str(r_d.get("Liga_Code", "")).strip()
        r_d["Equipo"] = eq
        base_idx[(lc, eq)] = r_d
        base_by_team[eq] = r_d

    standings_por_liga: Dict[str, List[Dict[str, Any]]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        fut_map = {
            pool.submit(_extraer_tabla_standings_liga, lc): lc
            for lc in LEAGUES_CONFIG
        }
        for fut in concurrent.futures.as_completed(fut_map):
            lc = fut_map[fut]
            try:
                standings_por_liga[lc] = fut.result()
            except Exception:
                standings_por_liga[lc] = []

    promedios_reales_liga: Dict[str, float] = {}
    filas_actualizadas: List[Dict[str, Any]] = []
    equipos_procesados_por_liga: Dict[str, Set[str]] = {lc: set() for lc in LEAGUES_CONFIG}

    # Contracción Bayesiana (prior_k = 6 partidos) para estabilizar xG_For / xGA_Against
    prior_k = 6.0

    for lc, cfg in LEAGUES_CONFIG.items():
        filas_api = standings_por_liga.get(lc, [])
        total_gf = sum(x["GF"] for x in filas_api)
        total_pj = sum(x["PJ"] for x in filas_api)

        if total_pj >= 20 and total_gf > 0:
            avg_gf_liga = round(max(0.95, min(2.15, total_gf / total_pj)), 3)
        else:
            avg_gf_liga = float(cfg["default_avg_gf"])
        promedios_reales_liga[lc] = avg_gf_liga

        for item in filas_api:
            eq = item["Equipo"]
            equipos_procesados_por_liga[lc].add(eq)
            pj = max(1, int(item["PJ"]))
            prev = base_idx.get((lc, eq)) or base_by_team.get(eq) or {}

            prior_xgf = float(prev.get("xG_For", avg_gf_liga))
            prior_xga = float(prev.get("xGA_Against", avg_gf_liga))
            home_adv_club = float(prev.get("Home_Adv", cfg["home_adv"]))
            jerarquia_club = float(prev.get("Jerarquia", 7.6))

            # Mezcla empírica entre tasa real de goles ESPN en la liga y prior estructural
            xg_for = ((item["GF"] + prior_k * prior_xgf) / (pj + prior_k))
            xga_against = ((item["GA"] + prior_k * prior_xga) / (pj + prior_k))

            xg_for = round(max(0.55, min(3.25, xg_for)), 3)
            xga_against = round(max(0.50, min(2.85, xga_against)), 3)

            # Ratings estrictamente relativos al promedio real de ESTA liga
            atk_rel = round(xg_for / avg_gf_liga, 4)
            def_rel = round(xga_against / avg_gf_liga, 4)

            filas_actualizadas.append(
                {
                    "Liga_Code": lc,
                    "Liga": cfg["name"],
                    "Equipo": eq,
                    "ESPN_ID": str(item["ESPN_ID"] or prev.get("ESPN_ID", ESPN_EU_TEAM_IDS.get(eq, ""))),
                    "PJ": pj,
                    "xG_For": xg_for,
                    "xGA_Against": xga_against,
                    "League_Avg_GF": avg_gf_liga,
                    "Atk_Rating": atk_rel,
                    "Def_Rating": def_rel,
                    "Home_Adv": round(home_adv_club, 3),
                    "Jerarquia": round(jerarquia_club, 2),
                }
            )

        # Preservar clubes de la base CSV que no hayan aparecido (ascensos/respaldo offline)
        for (b_lc, b_eq), prev in base_idx.items():
            if b_lc == lc and b_eq not in equipos_procesados_por_liga[lc]:
                xg_f = round(float(prev.get("xG_For", avg_gf_liga)), 3)
                xga_a = round(float(prev.get("xGA_Against", avg_gf_liga)), 3)
                filas_actualizadas.append(
                    {
                        "Liga_Code": lc,
                        "Liga": cfg["name"],
                        "Equipo": b_eq,
                        "ESPN_ID": str(prev.get("ESPN_ID", ESPN_EU_TEAM_IDS.get(b_eq, ""))),
                        "PJ": int(float(prev.get("PJ", 15))),
                        "xG_For": xg_f,
                        "xGA_Against": xga_a,
                        "League_Avg_GF": avg_gf_liga,
                        "Atk_Rating": round(xg_f / avg_gf_liga, 4),
                        "Def_Rating": round(xga_a / avg_gf_liga, 4),
                        "Home_Adv": round(float(prev.get("Home_Adv", cfg["home_adv"])), 3),
                        "Jerarquia": round(float(prev.get("Jerarquia", 7.5)), 2),
                    }
                )

    df_out = pd.DataFrame(filas_actualizadas)
    if guardar_csv and not df_out.empty:
        try:
            df_out.to_csv(ruta_csv, index=False, encoding="utf-8")
        except Exception:
            pass

    return df_out, promedios_reales_liga


# ==============================================================================
# 2. RASTREO DE PARTIDOS RECIENTES, CHAMPIONS / EUROPA LEAGUE Y DÍAS DE DESCANSO
# ==============================================================================
def _consultar_eventos_por_fechas_mty(
    comp_code: str,
    fechas_ymd: List[str],
) -> Tuple[List[Dict[str, Any]], List[Tuple[str, int]]]:
    """
    Consulta el endpoint `scoreboard` de ESPN iterando explícitamente cada fecha
    `?dates=YYYYMMDD` calculada en zona horaria 'America/Monterrey' (UTC-6),
    deduplicando eventos por `id` y registrando `(url, status_code)` de cada llamada.
    """
    eventos_unicos: List[Dict[str, Any]] = []
    vistos: Set[str] = set()
    trazas_http: List[Tuple[str, int]] = []

    for ymd in fechas_ymd:
        evs, url_c, st_code = _http_get_scoreboard_fecha(comp_code, ymd, timeout=8.0)
        trazas_http.append((url_c, st_code))
        for ev in evs:
            ev_id = str(ev.get("id", "")).strip()
            if ev_id and ev_id not in vistos:
                vistos.add(ev_id)
                eventos_unicos.append(ev)

    return eventos_unicos, trazas_http


def obtener_historial_reciente_y_fatiga(
    now_utc: Optional[datetime] = None,
) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Escanea los últimos 9 días en 'America/Monterrey' (UTC-6) para las 5 grandes
    ligas + Champions League, Europa League, Conference League y Copas domésticas:
      1. Registra la fecha exacta del último partido real jugado por cada club
         europeo y la competición previa.
      2. Devuelve los marcadores recientes reales verificados de las 5 ligas.
    """
    ref_utc = now_utc or datetime.now(timezone.utc)
    hoy_mty = ref_utc.astimezone(TZ_MONTERREY).date()
    fechas_pasadas_ymd = [
        (hoy_mty - timedelta(days=d)).strftime("%Y%m%d") for d in range(0, 10)
    ]

    todas_competiciones: Dict[str, str] = {
        lc: cfg["name"] for lc, cfg in LEAGUES_CONFIG.items()
    }
    todas_competiciones.update(MIDWEEK_COMPETITIONS)

    tareas: List[Tuple[str, str]] = [
        (c_code, ymd)
        for c_code in todas_competiciones
        for ymd in fechas_pasadas_ymd
    ]

    eventos_por_comp: Dict[str, List[Dict[str, Any]]] = {c: [] for c in todas_competiciones}
    vistos_por_comp: Dict[str, Set[str]] = {c: set() for c in todas_competiciones}

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        fut_map = {
            pool.submit(_http_get_scoreboard_fecha, c_code, ymd, 7.0): c_code
            for c_code, ymd in tareas
        }
        for fut in concurrent.futures.as_completed(fut_map):
            c_code = fut_map[fut]
            try:
                evs, _, _ = fut.result()
            except Exception:
                evs = []
            for ev in evs:
                eid = str(ev.get("id", "")).strip()
                if eid and eid not in vistos_por_comp[c_code]:
                    vistos_por_comp[c_code].add(eid)
                    eventos_por_comp[c_code].append(ev)

    ultimo_partido_club: Dict[str, Dict[str, Any]] = {}
    marcadores_recientes: List[Dict[str, Any]] = []

    for c_code, eventos in eventos_por_comp.items():
        comp_nombre = todas_competiciones[c_code]
        es_uefa_o_copa = c_code in MIDWEEK_COMPETITIONS

        for ev in eventos:
            comps = ev.get("competitions", []) or []
            if not comps:
                continue
            comp = comps[0]
            status_type = (comp.get("status", {}) or {}).get("type", {}) or {}
            completed = bool(status_type.get("completed")) or str(status_type.get("state", "")).lower() == "post"
            if not completed:
                continue

            dt_ev = _parse_iso_utc(ev.get("date") or comp.get("date") or "")
            if dt_ev is None or dt_ev > ref_utc:
                continue

            competitors = comp.get("competitors", []) or []
            if len(competitors) < 2:
                continue

            home_c = next((x for x in competitors if x.get("homeAway") == "home"), competitors[0])
            away_c = next((x for x in competitors if x.get("homeAway") == "away"), competitors[1])

            h_team = home_c.get("team", {}) or {}
            a_team = away_c.get("team", {}) or {}
            h_name = normalizar_club_eu(h_team.get("displayName") or h_team.get("name"))
            a_name = normalizar_club_eu(a_team.get("displayName") or a_team.get("name"))

            h_logo = obtener_escudo_espn_eu(
                h_name,
                espn_team_id=str(h_team.get("id", "")),
                logo_url_api=_extraer_url_logo_team_obj(h_team),
            )
            a_logo = obtener_escudo_espn_eu(
                a_name,
                espn_team_id=str(a_team.get("id", "")),
                logo_url_api=_extraer_url_logo_team_obj(a_team),
            )

            try:
                g_home = int(float(home_c.get("score", 0)))
                g_away = int(float(away_c.get("score", 0)))
            except (TypeError, ValueError):
                g_home, g_away = 0, 0

            for club_n, rival_n, gf_c, ga_c in (
                (h_name, a_name, g_home, g_away),
                (a_name, h_name, g_away, g_home),
            ):
                prev_reg = ultimo_partido_club.get(club_n)
                if prev_reg is None or dt_ev > prev_reg["dt_utc"]:
                    ultimo_partido_club[club_n] = {
                        "dt_utc": dt_ev,
                        "competicion": comp_nombre,
                        "comp_code": c_code,
                        "es_uefa_o_copa": es_uefa_o_copa,
                        "rival": rival_n,
                        "marcador": f"{gf_c}-{ga_c}",
                    }

            if c_code in LEAGUES_CONFIG:
                sort_k, fecha_lbl = formatear_fecha_cst(dt_ev)
                marcadores_recientes.append(
                    {
                        "event_id": str(ev.get("id", "")),
                        "liga_code": c_code,
                        "liga": comp_nombre,
                        "dt_utc": dt_ev,
                        "fecha_cst": fecha_lbl,
                        "sort_key": sort_k,
                        "local": h_name,
                        "visitante": a_name,
                        "goles_local": g_home,
                        "goles_visitante": g_away,
                        "logo_local": h_logo,
                        "logo_visitante": a_logo,
                    }
                )

    marcadores_recientes.sort(key=lambda x: x["sort_key"], reverse=True)
    return ultimo_partido_club, marcadores_recientes


# ==============================================================================
# 3. DETECCIÓN DE BAJAS CLAVE / SUSPENSIONES REPORTADAS POR ESPN
# ==============================================================================
def _clasificar_impacto_posicion(pos_raw: str) -> Tuple[str, float, float]:
    """
    Clasifica la posición de un jugador ausente y asigna la penalización sobre:
      - `pen_ataque`: reducción porcentual de lambda propio (ej. -0.075 = -7.5% xG)
      - `pen_defensa`: incremento porcentual del lambda rival (ej. +0.060 = +6.0% xGA)
    """
    p = str(pos_raw or "").strip().upper()
    if p in ("F", "FW", "ST", "CF", "LW", "RW", "SS", "FORWARD", "STRIKER"):
        return "FW", 0.075, 0.005
    if p in ("AM", "CAM", "LM", "RM", "W"):
        return "AM", 0.060, 0.015
    if p in ("M", "MF", "CM", "MIDFIELDER"):
        return "MF", 0.045, 0.030
    if p in ("DM", "CDM"):
        return "DM", 0.025, 0.050
    if p in ("G", "GK", "GOALKEEPER"):
        return "GK", 0.000, 0.075
    if p in ("D", "DF", "CB", "LB", "RB", "LWB", "RWB", "DEFENDER"):
        return "DF", 0.010, 0.055
    return "TIT", 0.040, 0.030


def extraer_bajas_espn_partido(
    liga_code: str,
    event_id: str,
    local_canon: str,
    visit_canon: str,
) -> Dict[str, Dict[str, Any]]:
    """
    Consulta el endpoint `summary?event={event_id}` de ESPN para detectar bajas
    confirmadas (lesiones y suspensiones por tarjetas) y calcular la penalización
    cuantitativa de titulares de impacto sobre `lambda_home` y `lambda_away`.
    """
    resultado_vacio = {
        local_canon: {
            "bajas": [],
            "pen_ataque": 0.0,
            "pen_defensa": 0.0,
            "resumen": "Plantilla titular sin bajas críticas reportadas",
        },
        visit_canon: {
            "bajas": [],
            "pen_ataque": 0.0,
            "pen_defensa": 0.0,
            "resumen": "Plantilla titular sin bajas críticas reportadas",
        },
    }
    if not event_id:
        return resultado_vacio

    url = ESPN_SUMMARY_TPL.format(league=liga_code, event_id=event_id)
    data = _http_get_json(url, timeout=5.5)
    if not data:
        return resultado_vacio

    bajas_por_club: Dict[str, List[Dict[str, Any]]] = {
        local_canon: [],
        visit_canon: [],
    }

    # 1) Bloque estructurado `injuries` del summary de ESPN
    for inj_team_block in data.get("injuries", []) or []:
        t_obj = inj_team_block.get("team", {}) or {}
        t_name = normalizar_club_eu(t_obj.get("displayName") or t_obj.get("name"))
        if t_name not in bajas_por_club:
            continue
        for item in inj_team_block.get("injuries", []) or []:
            ath = item.get("athlete", {}) or {}
            nombre_j = str(ath.get("displayName") or ath.get("shortName") or item.get("name") or "").strip()
            if not nombre_j:
                continue
            pos_obj = ath.get("position", {}) or {}
            pos_abbr = pos_obj.get("abbreviation") or pos_obj.get("name") or "MF"
            status_raw = str(item.get("status") or item.get("type", {}).get("description") or "Out").strip()
            det_raw = str(item.get("details", {}).get("type") or item.get("shortComment") or status_raw).strip()

            st_upper = status_raw.upper()
            det_upper = det_raw.upper()
            if any(k in st_upper or k in det_upper for k in ("SUSP", "RED CARD", "YELLOW", "BAN")):
                etiqueta = "SUSP"
                factor_certeza = 1.0
            elif any(k in st_upper for k in ("DOUBT", "QUESTION", "GTD", "DAY-TO-DAY")):
                etiqueta = "DUDA"
                factor_certeza = 0.50
            else:
                etiqueta = "OUT"
                factor_certeza = 1.0

            rol_corto, p_atk, p_def = _clasificar_impacto_posicion(pos_abbr)
            bajas_por_club[t_name].append(
                {
                    "jugador": nombre_j,
                    "posicion": rol_corto,
                    "estado": etiqueta,
                    "motivo": det_raw[:48],
                    "pen_atk": round(p_atk * factor_certeza, 4),
                    "pen_def": round(p_def * factor_certeza, 4),
                }
            )

    # 2) Revisar también `rosters` si hay jugadores suspendidos/ausentes marcados en pre-partido
    for rost_block in data.get("rosters", []) or []:
        t_obj = rost_block.get("team", {}) or {}
        t_name = normalizar_club_eu(t_obj.get("displayName") or t_obj.get("name"))
        if t_name not in bajas_por_club or bajas_por_club[t_name]:
            continue
        for entry in rost_block.get("roster", []) or []:
            if entry.get("injured") or entry.get("suspended"):
                ath = entry.get("athlete", {}) or {}
                nombre_j = str(ath.get("displayName") or "").strip()
                if not nombre_j:
                    continue
                pos_obj = ath.get("position", {}) or {}
                rol_corto, p_atk, p_def = _clasificar_impacto_posicion(
                    pos_obj.get("abbreviation") or "MF"
                )
                etiqueta = "SUSP" if entry.get("suspended") else "OUT"
                bajas_por_club[t_name].append(
                    {
                        "jugador": nombre_j,
                        "posicion": rol_corto,
                        "estado": etiqueta,
                        "motivo": "Suspendido" if etiqueta == "SUSP" else "Lesión",
                        "pen_atk": p_atk,
                        "pen_def": p_def,
                    }
                )

    salida: Dict[str, Dict[str, Any]] = {}
    for club_n in (local_canon, visit_canon):
        lista_b = bajas_por_club.get(club_n, [])
        # Priorizar las bajas de mayor impacto ofensivo/defensivo (máx 4 titulares contabilizados)
        lista_b.sort(key=lambda x: (x["pen_atk"] + x["pen_def"]), reverse=True)
        top_bajas = lista_b[:4]
        pen_atk_total = min(0.22, sum(x["pen_atk"] for x in top_bajas))
        pen_def_total = min(0.18, sum(x["pen_def"] for x in top_bajas))

        if lista_b:
            resumen_txt = ", ".join(
                f"{b['jugador']} ({b['posicion']} · {b['estado']})" for b in lista_b[:3]
            )
            if len(lista_b) > 3:
                resumen_txt += f" +{len(lista_b) - 3}"
        else:
            resumen_txt = "Sin bajas titulares críticas reportadas"

        salida[club_n] = {
            "bajas": lista_b[:5],
            "pen_ataque": round(pen_atk_total, 4),
            "pen_defensa": round(pen_def_total, 4),
            "resumen": resumen_txt,
        }

    return salida


# ==============================================================================
# 4. EXTRACCIÓN DE CUOTAS DE MERCADO ESPN Y CARTELERA MULTI-LIGA
# ==============================================================================
def _extraer_cuotas_espn_comp(comp: Dict[str, Any]) -> Dict[str, Any]:
    """
    Extrae cuotas decimales reales desde `competition['odds']` de ESPN si están
    disponibles (1X2 Moneyline, Over/Under y Hándicap/Spread).
    """
    odds_list = comp.get("odds", []) or []
    if not odds_list or not isinstance(odds_list[0], dict):
        return {"fuente_cuotas": "Modelo Calibrado (Sin línea ESPN publicada)"}

    od = odds_list[0]
    provider = (od.get("provider", {}) or {}).get("name") or "ESPN Market"

    home_od = od.get("homeTeamOdds", {}) or {}
    away_od = od.get("awayTeamOdds", {}) or {}
    draw_od = od.get("drawOdds", {}) or {}

    c_1 = _american_to_decimal(home_od.get("moneyLine") or od.get("homeMoneyLine"))
    c_2 = _american_to_decimal(away_od.get("moneyLine") or od.get("awayMoneyLine"))
    c_x = _american_to_decimal(draw_od.get("moneyLine") or od.get("drawMoneyLine"))

    ou_line = od.get("overUnder")
    c_over = _american_to_decimal(od.get("overOdds"))
    c_under = _american_to_decimal(od.get("underOdds"))

    # También revisar estructura anidada `moneyline` / `total` de ESPN v2
    ml_nested = od.get("moneyline", {}) or {}
    if isinstance(ml_nested, dict):
        if not c_1:
            c_1 = _american_to_decimal((ml_nested.get("home", {}) or {}).get("close", {}).get("odds"))
        if not c_2:
            c_2 = _american_to_decimal((ml_nested.get("away", {}) or {}).get("close", {}).get("odds"))
        if not c_x:
            c_x = _american_to_decimal((ml_nested.get("draw", {}) or {}).get("close", {}).get("odds"))

    tot_nested = od.get("total", {}) or {}
    if isinstance(tot_nested, dict):
        if not c_over:
            c_over = _american_to_decimal((tot_nested.get("over", {}) or {}).get("close", {}).get("odds"))
        if not c_under:
            c_under = _american_to_decimal((tot_nested.get("under", {}) or {}).get("close", {}).get("odds"))
        if ou_line is None:
            ou_line = (tot_nested.get("over", {}) or {}).get("close", {}).get("line")

    out: Dict[str, Any] = {"fuente_cuotas": str(provider)}
    if c_1 and c_1 > 1.01:
        out["odds_1"] = c_1
    if c_x and c_x > 1.01:
        out["odds_X"] = c_x
    if c_2 and c_2 > 1.01:
        out["odds_2"] = c_2
    if ou_line is not None:
        try:
            ln_f = float(str(ou_line).replace("o", "").replace("u", "").strip())
            if abs(ln_f - 2.5) < 0.05:
                if c_over:
                    out["odds_over25"] = c_over
                if c_under:
                    out["odds_under25"] = c_under
        except ValueError:
            pass
    return out


def obtener_jornada_5_ligas_espn(
    dias_adelante: int = 5,
    incluir_en_juego_y_hoy: bool = True,
    consultar_bajas: bool = True,
) -> Dict[str, Any]:
    """
    Ejecuta la ingesta 100% REAL multi-liga desde ESPN (SIN datos mock ni fallback):
      1. Ratings actualizados por liga ('eu_stats_completo.csv') con promedios aislados.
      2. Historial de descanso y detección de partidos UEFA/Copa entre semana.
      3. Consulta explícita `?dates=YYYYMMDD` en zona horaria 'America/Monterrey'
         (UTC-6) para cada una de las 5 ligas ('eng.1', 'esp.1', 'ita.1', 'ger.1',
         'fra.1'), extrayendo equipos reales, fecha UTC convertida a Monterrey,
         escudos reales `team['logo']` y cuotas reales `competitions[0]['odds']`.
      4. Si ESPN falla o devuelve 0 partidos en la ventana solicitada para una liga,
         imprime la URL consultada y el status code sin inventar jamás partidos.
    """
    now_utc = datetime.now(timezone.utc)
    now_mty = now_utc.astimezone(TZ_MONTERREY)
    hoy_mty = now_mty.date()

    inicio_offset = 0 if incluir_en_juego_y_hoy else 1
    fin_offset = max(1, int(dias_adelante))
    # Incluimos +1 día UTC extra en la consulta para cubrir partidos nocturnos en Monterrey
    # y luego filtramos exactamente por la fecha local en 'America/Monterrey' (UTC-6).
    fecha_min_mty = hoy_mty + timedelta(days=inicio_offset)
    fecha_max_mty = hoy_mty + timedelta(days=fin_offset)
    fechas_consulta_ymd = [
        (fecha_min_mty + timedelta(days=d)).strftime("%Y%m%d")
        for d in range(0, (fecha_max_mty - fecha_min_mty).days + 2)
    ]

    df_stats, promedios_liga = sincronizar_ratings_5_ligas(guardar_csv=True)
    ultimo_partido_club, marcadores_recientes = obtener_historial_reciente_y_fatiga(now_utc=now_utc)

    eventos_por_liga: Dict[str, List[Dict[str, Any]]] = {}
    trazas_por_liga: Dict[str, List[Tuple[str, int]]] = {}

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        fut_map = {
            pool.submit(_consultar_eventos_por_fechas_mty, lc, fechas_consulta_ymd): lc
            for lc in LEAGUES_CONFIG
        }
        for fut in concurrent.futures.as_completed(fut_map):
            lc = fut_map[fut]
            try:
                evs, trazas = fut.result()
            except Exception as exc:
                print(f"[ERROR ESPN] Fallo inesperado consultando {lc}: {exc}")
                evs, trazas = [], []
            eventos_por_liga[lc] = evs
            trazas_por_liga[lc] = trazas

    partidos_raw: List[Dict[str, Any]] = []
    seen_event_ids: Set[str] = set()

    print(
        f"[ESPN SCOREBOARD] Ventana America/Monterrey (UTC-6): "
        f"{fecha_min_mty.strftime('%Y-%m-%d')} -> {fecha_max_mty.strftime('%Y-%m-%d')}"
    )

    for lc, cfg in LEAGUES_CONFIG.items():
        partidos_liga_actual: List[Dict[str, Any]] = []

        for ev in eventos_por_liga.get(lc, []):
            ev_id = str(ev.get("id", "")).strip()
            if not ev_id or ev_id in seen_event_ids:
                continue

            comps = ev.get("competitions", []) or []
            if not comps:
                continue
            comp = comps[0]
            st_type = (comp.get("status", {}) or {}).get("type", {}) or {}
            state_str = str(st_type.get("state", "pre")).lower()
            completed = bool(st_type.get("completed")) or state_str == "post"
            if completed:
                continue

            dt_kickoff = _parse_iso_utc(ev.get("date") or comp.get("date") or "")
            if dt_kickoff is None:
                continue

            fecha_local_mty = dt_kickoff.astimezone(TZ_MONTERREY).date()
            if fecha_local_mty < fecha_min_mty or fecha_local_mty > fecha_max_mty:
                continue

            competitors = comp.get("competitors", []) or []
            if len(competitors) < 2:
                continue

            home_c = next((x for x in competitors if x.get("homeAway") == "home"), None)
            away_c = next((x for x in competitors if x.get("homeAway") == "away"), None)
            if home_c is None or away_c is None:
                continue

            seen_event_ids.add(ev_id)

            h_team = home_c.get("team", {}) or {}
            a_team = away_c.get("team", {}) or {}
            local_canon = normalizar_club_eu(h_team.get("displayName") or h_team.get("name"))
            visit_canon = normalizar_club_eu(a_team.get("displayName") or a_team.get("name"))

            logo_local = obtener_escudo_espn_eu(
                local_canon,
                espn_team_id=str(h_team.get("id", "")),
                logo_url_api=_extraer_url_logo_team_obj(h_team),
            )
            logo_visit = obtener_escudo_espn_eu(
                visit_canon,
                espn_team_id=str(a_team.get("id", "")),
                logo_url_api=_extraer_url_logo_team_obj(a_team),
            )

            sort_k, fecha_cst = formatear_fecha_cst(dt_kickoff)

            prev_loc = ultimo_partido_club.get(local_canon)
            prev_vis = ultimo_partido_club.get(visit_canon)
            if prev_loc and dt_kickoff > prev_loc["dt_utc"]:
                dias_loc = max(1, int(round((dt_kickoff - prev_loc["dt_utc"]).total_seconds() / 86400.0)))
                comp_prev_loc = str(prev_loc["competicion"])
            else:
                dias_loc = 7
                comp_prev_loc = cfg["name"]

            if prev_vis and dt_kickoff > prev_vis["dt_utc"]:
                dias_vis = max(1, int(round((dt_kickoff - prev_vis["dt_utc"]).total_seconds() / 86400.0)))
                comp_prev_vis = str(prev_vis["competicion"])
            else:
                dias_vis = 7
                comp_prev_vis = cfg["name"]

            odds_espn = _extraer_cuotas_espn_comp(comp)

            partidos_liga_actual.append(
                {
                    "event_id": ev_id,
                    "liga_code": lc,
                    "liga": cfg["name"],
                    "dt_utc": dt_kickoff,
                    "fecha_cst": fecha_cst,
                    "sort_key": sort_k,
                    "local": local_canon,
                    "visitante": visit_canon,
                    "logo_local": logo_local,
                    "logo_visitante": logo_visit,
                    "estado_partido": state_str.upper(),
                    "goles_local_real": None,
                    "goles_visitante_real": None,
                    "dias_descanso_local": dias_loc,
                    "dias_descanso_visitante": dias_vis,
                    "comp_previa_local": comp_prev_loc,
                    "comp_previa_visitante": comp_prev_vis,
                    "odds_espn": odds_espn,
                }
            )

        partidos_liga_actual.sort(key=lambda x: x["sort_key"])
        n_encontrados = len(partidos_liga_actual)
        if n_encontrados > 0:
            print(
                f"  [OK] {cfg['name']} ({lc}): {n_encontrados} partidos reales encontrados en ESPN."
            )
        else:
            trazas_txt = ", ".join(
                f"{u} [HTTP {st}]" for u, st in trazas_por_liga.get(lc, [])
            )
            print(
                f"  [0 PARTIDOS] {cfg['name']} ({lc}): 0 partidos encontrados en ESPN | "
                f"URLs consultadas: {trazas_txt or 'sin respuesta'}"
            )

        partidos_raw.extend(partidos_liga_actual)

    partidos_raw.sort(key=lambda x: x["sort_key"])

    if not partidos_raw:
        print(
            "[ESPN SCOREBOARD] 0 partidos encontrados en las 5 ligas para la ventana solicitada. "
            "No se utilizarán datos mock ni partidos de respaldo."
        )

    # Consultar bajas clave y suspensiones en paralelo para los partidos reales encontrados
    if consultar_bajas and partidos_raw:
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
            fut_bajas = {
                pool.submit(
                    extraer_bajas_espn_partido,
                    p["liga_code"],
                    p["event_id"],
                    p["local"],
                    p["visitante"],
                ): p
                for p in partidos_raw
            }
            for fut in concurrent.futures.as_completed(fut_bajas):
                p_ref = fut_bajas[fut]
                try:
                    info_b = fut.result()
                except Exception:
                    info_b = {}
                b_loc = info_b.get(p_ref["local"], {})
                b_vis = info_b.get(p_ref["visitante"], {})
                p_ref["bajas_local"] = b_loc.get("bajas", [])
                p_ref["bajas_visitante"] = b_vis.get("bajas", [])
                p_ref["resumen_bajas_local"] = b_loc.get("resumen", "Sin bajas titulares críticas reportadas")
                p_ref["resumen_bajas_visitante"] = b_vis.get("resumen", "Sin bajas titulares críticas reportadas")
                p_ref["pen_ataque_local"] = float(b_loc.get("pen_ataque", 0.0))
                p_ref["pen_defensa_local"] = float(b_loc.get("pen_defensa", 0.0))
                p_ref["pen_ataque_visitante"] = float(b_vis.get("pen_ataque", 0.0))
                p_ref["pen_defensa_visitante"] = float(b_vis.get("pen_defensa", 0.0))
    else:
        for p_ref in partidos_raw:
            p_ref.setdefault("bajas_local", [])
            p_ref.setdefault("bajas_visitante", [])
            p_ref.setdefault("resumen_bajas_local", "Sin bajas titulares críticas reportadas")
            p_ref.setdefault("resumen_bajas_visitante", "Sin bajas titulares críticas reportadas")
            p_ref.setdefault("pen_ataque_local", 0.0)
            p_ref.setdefault("pen_defensa_local", 0.0)
            p_ref.setdefault("pen_ataque_visitante", 0.0)
            p_ref.setdefault("pen_defensa_visitante", 0.0)

    return {
        "df_stats": df_stats,
        "promedios_liga": promedios_liga,
        "partidos": partidos_raw,
        "marcadores_recientes": marcadores_recientes[:35],
        "timestamp_utc": now_utc.strftime("%Y-%m-%d %H:%M UTC"),
    }


# ==============================================================================
# 5. AUTO-CALIBRACIÓN POST-JORNADA Y AUDIT_LOG (LUNES POR LA MAÑANA / DASHBOARD)
# ==============================================================================
def cargar_audit_log_df(ruta_audit: str = AUDIT_LOG_CSV_PATH) -> pd.DataFrame:
    """Carga el historial de calibración `eu_audit_log.csv`."""
    cols = [
        "Event_ID", "Fecha_Calibracion", "Liga_Code", "Liga", "Partido",
        "Marcador_Proy", "Marcador_Real", "Mercado_Eval", "Pick_Principal",
        "Prob_Modelo_%", "Resultado_Pick", "Brier_Score",
        "Delta_xG_Local", "Delta_xG_Visita", "Notas",
    ]
    if os.path.exists(ruta_audit):
        try:
            df = pd.read_csv(ruta_audit)
            for c in cols:
                if c not in df.columns:
                    df[c] = ""
            return df[cols]
        except Exception:
            pass
    return pd.DataFrame(columns=cols)


def recalibrar_ratings_post_jornada(
    dias_atras: int = 5,
    ruta_stats: str = STATS_CSV_PATH,
    ruta_audit: str = AUDIT_LOG_CSV_PATH,
) -> Dict[str, Any]:
    """
    Descarga los resultados finales de ESPN de los últimos `dias_atras` días en las
    5 ligas europeas, compara con la expectativa pre-partido del modelo, recalibra
    los ratings ofensivos ('xG_For') y defensivos ('xGA_Against') manteniendo la
    normalización aislada por liga, y registra cada partido auditado en 'Audit_Log'.
    """
    now_utc = datetime.now(timezone.utc)
    df_stats, promedios_liga = sincronizar_ratings_5_ligas(guardar_csv=False, ruta_csv=ruta_stats)
    _, marcadores_recientes = obtener_historial_reciente_y_fatiga(now_utc=now_utc)

    cutoff_utc = now_utc - timedelta(days=max(1, dias_atras))
    recientes_ventana = [m for m in marcadores_recientes if m["dt_utc"] >= cutoff_utc]

    df_audit = cargar_audit_log_df(ruta_audit)
    auditados_ids: Set[str] = set(df_audit["Event_ID"].astype(str).tolist())

    # Indexar stats por (liga_code, equipo)
    stats_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for _, row in df_stats.iterrows():
        rd = row.to_dict()
        stats_map[(str(rd["Liga_Code"]), normalizar_club_eu(rd["Equipo"]))] = rd

    nuevas_filas_audit: List[Dict[str, Any]] = []
    alpha_kalman = 0.085  # Paso de aprendizaje suave post-jornada
    fecha_cal_str = now_utc.astimezone(TZ_CST).strftime("%Y-%m-%d %H:%M CST")

    for m in sorted(recientes_ventana, key=lambda x: x["sort_key"]):
        ev_id = str(m.get("event_id", "")).strip()
        if not ev_id or ev_id in auditados_ids:
            continue

        lc = m["liga_code"]
        cfg = LEAGUES_CONFIG[lc]
        avg_gf = float(promedios_liga.get(lc, cfg["default_avg_gf"]))
        loc = normalizar_club_eu(m["local"])
        vis = normalizar_club_eu(m["visitante"])

        st_loc = stats_map.get((lc, loc), {
            "Liga_Code": lc, "Liga": cfg["name"], "Equipo": loc,
            "ESPN_ID": ESPN_EU_TEAM_IDS.get(loc, ""), "PJ": 15,
            "xG_For": avg_gf, "xGA_Against": avg_gf, "League_Avg_GF": avg_gf,
            "Atk_Rating": 1.0, "Def_Rating": 1.0, "Home_Adv": cfg["home_adv"], "Jerarquia": 7.5,
        })
        st_vis = stats_map.get((lc, vis), {
            "Liga_Code": lc, "Liga": cfg["name"], "Equipo": vis,
            "ESPN_ID": ESPN_EU_TEAM_IDS.get(vis, ""), "PJ": 15,
            "xG_For": avg_gf, "xGA_Against": avg_gf, "League_Avg_GF": avg_gf,
            "Atk_Rating": 1.0, "Def_Rating": 1.0, "Home_Adv": cfg["home_adv"], "Jerarquia": 7.5,
        })

        # Expectativa Poisson pre-partido
        lam_h = max(0.40, min(3.80, float(st_loc["Atk_Rating"]) * float(st_vis["Def_Rating"]) * avg_gf * float(st_loc.get("Home_Adv", cfg["home_adv"]))))
        lam_a = max(0.35, min(3.40, float(st_vis["Atk_Rating"]) * float(st_loc["Def_Rating"]) * avg_gf * float(cfg["away_factor"])))

        # Probabilidades rápidas 1X2 Poisson para evaluación Brier
        p_1, p_x, p_2 = 0.0, 0.0, 0.0
        for gh in range(9):
            ph = (lam_h ** gh) * math.exp(-lam_h) / math.factorial(gh)
            for ga in range(9):
                pa = (lam_a ** ga) * math.exp(-lam_a) / math.factorial(ga)
                p_cell = ph * pa
                if gh > ga:
                    p_1 += p_cell
                elif gh == ga:
                    p_x += p_cell
                else:
                    p_2 += p_cell
        norm_s = p_1 + p_x + p_2 or 1.0
        p_1, p_x, p_2 = p_1 / norm_s, p_x / norm_s, p_2 / norm_s

        g_loc = int(m["goles_local"])
        g_vis = int(m["goles_visitante"])
        o_1 = 1.0 if g_loc > g_vis else 0.0
        o_x = 1.0 if g_loc == g_vis else 0.0
        o_2 = 1.0 if g_loc < g_vis else 0.0

        brier = ((p_1 - o_1) ** 2 + (p_x - o_x) ** 2 + (p_2 - o_2) ** 2) / 3.0

        # Selección principal pre-partido para auditoría
        if p_1 >= 0.56:
            mkt_ev, pick_ev, prob_ev, hit_ev = "ML (1X2)", f"ML {loc} (1)", p_1 * 100.0, (g_loc > g_vis)
        elif p_2 >= 0.54:
            mkt_ev, pick_ev, prob_ev, hit_ev = "ML (1X2)", f"ML {vis} (2)", p_2 * 100.0, (g_vis > g_loc)
        elif (p_1 + p_x) >= (p_2 + p_x):
            mkt_ev, pick_ev, prob_ev, hit_ev = "Doble Oportunidad", f"{loc} 1X", (p_1 + p_x) * 100.0, (g_loc >= g_vis)
        else:
            mkt_ev, pick_ev, prob_ev, hit_ev = "Doble Oportunidad", f"{vis} X2", (p_2 + p_x) * 100.0, (g_vis >= g_loc)

        # Innovación / error residual acotado para evitar sobreajuste por goleadas atípicas
        err_h = max(-2.0, min(2.0, g_loc - lam_h))
        err_a = max(-2.0, min(2.0, g_vis - lam_a))
        delta_loc = round(alpha_kalman * err_h * 0.45, 3)
        delta_vis = round(alpha_kalman * err_a * 0.45, 3)

        st_loc["xG_For"] = round(max(0.55, min(3.25, float(st_loc["xG_For"]) + delta_loc)), 3)
        st_loc["xGA_Against"] = round(max(0.50, min(2.85, float(st_loc["xGA_Against"]) + round(alpha_kalman * err_a * 0.35, 3))), 3)
        st_vis["xG_For"] = round(max(0.55, min(3.25, float(st_vis["xG_For"]) + delta_vis)), 3)
        st_vis["xGA_Against"] = round(max(0.50, min(2.85, float(st_vis["xGA_Against"]) + round(alpha_kalman * err_h * 0.35, 3))), 3)

        stats_map[(lc, loc)] = st_loc
        stats_map[(lc, vis)] = st_vis
        auditados_ids.add(ev_id)

        nuevas_filas_audit.append(
            {
                "Event_ID": ev_id,
                "Fecha_Calibracion": fecha_cal_str,
                "Liga_Code": lc,
                "Liga": cfg["name"],
                "Partido": f"{loc} vs {vis}",
                "Marcador_Proy": f"{lam_h:.1f} - {lam_a:.1f}",
                "Marcador_Real": f"{g_loc} - {g_vis}",
                "Mercado_Eval": mkt_ev,
                "Pick_Principal": pick_ev,
                "Prob_Modelo_%": round(prob_ev, 1),
                "Resultado_Pick": "HIT" if hit_ev else "MISS",
                "Brier_Score": round(brier, 4),
                "Delta_xG_Local": f"{delta_loc:+.3f}",
                "Delta_xG_Visita": f"{delta_vis:+.3f}",
                "Notas": f"Auto-calibración ESPN ({m['fecha_cst']})",
            }
        )

    # Re-normalizar ratings relativos estrictamente dentro de cada liga
    filas_stats_final: List[Dict[str, Any]] = []
    for lc, cfg in LEAGUES_CONFIG.items():
        clubes_lc = [v for (k_lc, _), v in stats_map.items() if k_lc == lc]
        if not clubes_lc:
            continue
        avg_lc = float(promedios_liga.get(lc, cfg["default_avg_gf"]))
        for c_row in clubes_lc:
            c_row["League_Avg_GF"] = round(avg_lc, 3)
            c_row["Atk_Rating"] = round(float(c_row["xG_For"]) / avg_lc, 4)
            c_row["Def_Rating"] = round(float(c_row["xGA_Against"]) / avg_lc, 4)
            filas_stats_final.append(c_row)

    df_stats_new = pd.DataFrame(filas_stats_final)
    if not df_stats_new.empty:
        df_stats_new.to_csv(ruta_stats, index=False, encoding="utf-8")

    if nuevas_filas_audit:
        df_audit_new = pd.concat([pd.DataFrame(nuevas_filas_audit), df_audit], ignore_index=True)
        df_audit_new.to_csv(ruta_audit, index=False, encoding="utf-8")
    else:
        df_audit_new = df_audit

    return {
        "partidos_calibrados": len(nuevas_filas_audit),
        "total_audit_log": len(df_audit_new),
        "promedios_liga": promedios_liga,
        "df_stats": df_stats_new,
        "df_audit": df_audit_new,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="TERMINAL SHARP: EUROPE TOP 5 ESPN SYNC")
    parser.add_argument(
        "--calibrate",
        action="store_true",
        help="Ejecuta la auto-calibración post-jornada con resultados finales de ESPN y actualiza Audit_Log.",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=6,
        help="Ventana de días hacia adelante para descargar calendario (default: 6).",
    )
    args = parser.parse_args()

    if args.calibrate:
        res_cal = recalibrar_ratings_post_jornada(dias_atras=6)
        print(
            f"[CALIBRACIÓN EUROPA TOP 5] Partidos nuevos calibrados: {res_cal['partidos_calibrados']} | "
            f"Registros Audit_Log: {res_cal['total_audit_log']}"
        )
        for lc, avg_v in res_cal["promedios_liga"].items():
            print(f"  - {LEAGUES_CONFIG[lc]['name']} ({lc}): Promedio GF/equipo = {avg_v:.3f}")
    else:
        paquete = obtener_jornada_5_ligas_espn(dias_adelante=args.days, consultar_bajas=True)
        print(
            f"[SYNC ESPN EUROPA TOP 5] Timestamp: {paquete['timestamp_utc']} | "
            f"Partidos reales activos: {len(paquete['partidos'])} | "
            f"Clubes indexados: {len(paquete['df_stats'])}"
        )
        for lc, avg_v in paquete["promedios_liga"].items():
            partidos_lc = [p for p in paquete["partidos"] if p["liga_code"] == lc]
            print(f"  - {LEAGUES_CONFIG[lc]['name']} ({lc}): {len(partidos_lc)} partidos | Media GF/club = {avg_v:.3f}")
            for p_item in partidos_lc:
                print(f"      * {p_item['fecha_cst']} | {p_item['local']} vs {p_item['visitante']} (ID {p_item['event_id']})")


if __name__ == "__main__":
    main()
