# ⚽ TERMINAL SHARP: EUROPE TOP 5 QUANT

Sistema cuantitativo integral para las **5 grandes ligas europeas** (**Premier League**, **LaLiga**, **Serie A**, **Bundesliga** y **Ligue 1**) basado en distribución **Bivariada de Poisson + Corrección Dixon-Coles** con **5,000 iteraciones Monte Carlo** por partido.

---

## 🏗️ Arquitectura Modular

| Módulo | Responsabilidad |
| :--- | :--- |
| `sync_espn_eu.py` | Conector en tiempo real con ESPN (`eng.1`, `esp.1`, `ita.1`, `ger.1`, `fra.1` + UEFA Champions/Europa/Conference League), normalizador de clubes (`0 KeyError` / `0 NaN`), ratings `xG_For` y `xGA_Against` relativos al promedio real aislado de **cada liga**, detección de bajas/suspensiones ESPN y auto-calibración post-jornada (`--calibrate`). |
| `engine_eu.py` | Motor Bivariado Poisson / Dixon-Coles de **5,000 iteraciones**, ventaja de localía específica por liga, penalización por fatiga entre semana (`<= 3 días`), marcador proyectado con 1 decimal (`2.2 - 0.8`), probabilidades y `+EV %` para **1X2**, **Doble Oportunidad (1X/X2)**, **Hándicap Asiático (-0.5, -1.0, +0.5, +1.0)**, **Over/Under 2.5** y **BTTS**, más Edge Badges automáticos. |
| `resend_eu.py` | Briefing HTML oscuro mobile-first agrupado por liga con bloque superior **🏆 TOP 5 PICKS DE EUROPA**, renderizado PDF con **WeasyPrint** y libro institucional `eu_quant_projections.xlsx` (4 pestañas con formato condicional) enviados vía Resend API. |
| `app.py` + `styles.py` | Dashboard interactivo en **Streamlit** con tema oscuro **Cyber-Quant**, selector de liga (`Todas`, `Premier League`, `LaLiga`, `Serie A`, `Bundesliga`, `Ligue 1`), tarjetas, `Rankings_Probabilidad`, `Bajas_y_Descanso`, matriz Dixon-Coles en Plotly y recalibración automática en `Audit_Log`. |
| `.github/workflows/eu_pipeline.yml` | Automatización desatendida en Ubuntu con WeasyPrint (`libgdk-pixbuf-2.0-0 libgdk-pixbuf-xlib-2.0-0`), horarios CST para viernes/sábado/domingo (reporte pre-jornada) y lunes por la mañana (auto-calibración) con `git pull --rebase origin main`. |

---

## 🏷️ Edge Badges Automáticos

- `🛡️ LOW-XG DOG (+0.5 / X2)`: `xG Total <= 2.35` y `+EV > 0%` a favor del underdog.
- `🔥 BTTS + OVER 2.5`: Ambos mercados superan el `58.0%` en las mismas 5,000 simulaciones.
- `🪫 FATIGA ENTRE SEMANA`: Club que disputó partido UEFA/copa/liga hace `<= 3` días.

---

## 🚀 Ejecución Local y Secrets de GitHub

```bash
pip install -r requirements.txt

# 1. Sincronizar cartelera, ratings aislados por liga y bajas ESPN
python sync_espn_eu.py

# 2. Ejecutar motor de 5,000 simulaciones y enviar/generar briefing Resend + PDF + Excel
python resend_eu.py

# 3. Auto-calibración post-jornada (Audit_Log)
python sync_espn_eu.py --calibrate

# 4. Lanzar Dashboard Cyber-Quant en Streamlit
streamlit run app.py
```

### Secrets recomendados en GitHub Actions (`Settings -> Secrets and variables -> Actions`)
- `RESEND_API_KEY`: API Key de Resend.
- `TO_EMAIL`: Correo(s) destinatario(s) separados por coma.
- `FROM_EMAIL` *(opcional)*: Remitente verificado en Resend (por defecto `Terminal Sharp Europa <onboarding@resend.dev>`).
