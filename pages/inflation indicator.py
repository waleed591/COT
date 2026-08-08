import io
from datetime import date

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st


st.set_page_config(
    page_title="Inflation Indicators",
    page_icon="🧾",
    layout="wide",
)


# ==========================================
# DATA SOURCE CONFIG (no API key required)
# ==========================================
# All series pulled from FRED's keyless CSV download endpoint. FRED mirrors the
# underlying BLS (CPI, PPI, employment), BEA (PCE, GDP), and Census (retail sales)
# series under the same IDs those agencies publish, plus survey/market expectations
# data — one reliable, key-free data path covers everything.
FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
REQUEST_TIMEOUT = 30

FRED_SERIES = {
    # Prices
    "cpi_headline_sa": "CPIAUCSL",
    "cpi_headline_nsa": "CPIAUCNS",
    "cpi_core_sa": "CPILFESL",
    "cpi_core_nsa": "CPILFENS",
    "ppi_headline_sa": "WPSFD49207",
    "ppi_headline_nsa": "WPUFD49207",
    "ppi_core_sa": "WPSFD4131",
    "ppi_core_nsa": "WPUFD4131",
    "pce_headline": "PCEPI",
    "pce_core": "PCEPILFE",
    # Expectations
    "mich_expectations": "MICH",
    "breakeven_5y": "T5YIE",
    "breakeven_10y": "T10YIE",
    # Retail sales
    "retail_headline": "RSAFS",   # Advance Retail Sales: Retail & Food Services, SA
    "retail_ex_food": "RSXFS",    # Retail Trade Sales (excludes food services), SA
    # Employment / NFP
    "nfp": "PAYEMS",                    # Total Nonfarm Payrolls, SA (thousands)
    "unemployment_rate": "UNRATE",      # Civilian Unemployment Rate, SA
    "avg_hourly_earnings": "CES0500000003",  # Avg Hourly Earnings, Total Private, SA
    # GDP
    "real_gdp": "GDPC1",                       # Real GDP, quarterly, SAAR level
    "real_gdp_growth": "A191RL1Q225SBEA",      # Real GDP % chg from preceding period, SAAR
}

CHART_COLORS = {
    "headline": "#1f4e79",
    "core": "#b23a48",
    "secondary": "#563d7c",
    "tertiary": "#c98a1e",
    "positive": "#15803d",
    "negative": "#b91c1c",
    "grid": "rgba(148, 163, 184, 0.20)",
}


# ==========================================
# FRED FETCHER (keyless CSV endpoint)
# ==========================================
@st.cache_data(show_spinner=False, ttl=12 * 60 * 60)
def fetch_fred_series(series_id: str) -> pd.DataFrame:
    url = FRED_CSV_URL.format(series_id=series_id)
    response = requests.get(url, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()

    df = pd.read_csv(io.StringIO(response.text))
    df.columns = [col.strip() for col in df.columns]
    date_col = df.columns[0]
    value_col = df.columns[1]

    df = df.rename(columns={date_col: "date", value_col: "value"})
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    # FRED marks missing observations with "." — coerce turns these (and any other
    # non-numeric footnote characters) into NaN instead of raising.
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df = df.dropna(subset=["date"]).sort_values("date").reset_index(drop=True)
    return df


def safe_fetch_fred_series(series_id: str, label: str) -> pd.DataFrame:
    try:
        return fetch_fred_series(series_id)
    except Exception as exc:  # noqa: BLE001
        st.warning(f"Could not load FRED series '{label}' ({series_id}): {exc}")
        return pd.DataFrame(columns=["date", "value"])


# ==========================================
# TRANSFORM HELPERS
# ==========================================
def build_yoy_mom_frame(nsa_df: pd.DataFrame, sa_df: pd.DataFrame) -> pd.DataFrame:
    """Combines an NSA index (for YoY %) and an SA index (for MoM %) into one tidy frame."""
    merged = pd.merge(
        nsa_df.rename(columns={"value": "index_nsa"}),
        sa_df.rename(columns={"value": "index_sa"}),
        on="date",
        how="outer",
    ).sort_values("date").reset_index(drop=True)

    merged["yoy_pct"] = merged["index_nsa"].pct_change(12) * 100
    merged["mom_pct"] = merged["index_sa"].pct_change(1) * 100
    return merged


def build_yoy_frame(sa_df: pd.DataFrame, periods: int = 12) -> pd.DataFrame:
    """For series where only one (SA) series is used for both YoY and MoM/QoQ."""
    out = sa_df.rename(columns={"value": "index_sa"}).copy()
    out["yoy_pct"] = out["index_sa"].pct_change(periods) * 100
    out["mom_pct"] = out["index_sa"].pct_change(1) * 100
    return out


def latest_value(df: pd.DataFrame, col: str) -> float:
    if df.empty or col not in df.columns:
        return float("nan")
    valid = df[col].dropna()
    return float(valid.iloc[-1]) if not valid.empty else float("nan")


def latest_delta(df: pd.DataFrame, col: str) -> float:
    if df.empty or col not in df.columns:
        return float("nan")
    valid = df[col].dropna()
    if len(valid) < 2:
        return float("nan")
    return float(valid.iloc[-1] - valid.iloc[-2])


def fmt_pct(value: float) -> str:
    return "n/a" if pd.isna(value) else f"{value:.2f}%"


def fmt_pct_delta(value: float) -> str:
    return "n/a" if pd.isna(value) else f"{value:+.2f} pp"


def fmt_jobs(value: float) -> str:
    return "n/a" if pd.isna(value) else f"{value:+,.0f}K jobs"


def fmt_jobs_delta(value: float) -> str:
    return "n/a" if pd.isna(value) else f"{value:+,.0f}K vs prior month"


# ==========================================
# CHART BUILDERS
# (each series-df passed in must already carry a single column named "value")
# ==========================================
def build_dual_line_chart(
    df1: pd.DataFrame, name1: str, color1: str,
    df2: pd.DataFrame, name2: str, color2: str,
    title: str, y_title: str, pct_hover: bool = True,
) -> go.Figure:
    hover_fmt = "%{y:.2f}%" if pct_hover else "%{y:,.1f}"
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=df1["date"], y=df1["value"], mode="lines", name=name1,
            line=dict(color=color1, width=2.4),
            hovertemplate="%{x|%Y-%m}<br>" + hover_fmt + "<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=df2["date"], y=df2["value"], mode="lines", name=name2,
            line=dict(color=color2, width=2.0, dash="dot"),
            hovertemplate="%{x|%Y-%m}<br>" + hover_fmt + "<extra></extra>",
        )
    )
    fig.update_layout(
        title=title, height=440, hovermode="x unified",
        margin=dict(l=20, r=20, t=60, b=20),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        xaxis_title="Date", yaxis_title=y_title,
        template="plotly_white",
    )
    fig.update_xaxes(showgrid=True, gridcolor=CHART_COLORS["grid"])
    fig.update_yaxes(showgrid=True, gridcolor=CHART_COLORS["grid"], zeroline=True, zerolinecolor="#111827")
    return fig


def build_bar_chart(df: pd.DataFrame, value_col: str, title: str, y_title: str, unit: str = "%") -> go.Figure:
    plot_df = df.dropna(subset=[value_col])
    colors = [CHART_COLORS["positive"] if v >= 0 else CHART_COLORS["negative"] for v in plot_df[value_col]]
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=plot_df["date"], y=plot_df[value_col], marker_color=colors,
            hovertemplate="%{x|%Y-%m}<br>%{y:.2f}" + unit + "<extra></extra>",
        )
    )
    fig.add_hline(y=0, line_width=1.5, line_color="#111827")
    fig.update_layout(
        title=title, height=420,
        margin=dict(l=20, r=20, t=60, b=20),
        xaxis_title="Date", yaxis_title=y_title,
        template="plotly_white",
    )
    fig.update_xaxes(showgrid=True, gridcolor=CHART_COLORS["grid"])
    fig.update_yaxes(showgrid=True, gridcolor=CHART_COLORS["grid"], zeroline=False)
    return fig


def build_expectations_chart(mich_df: pd.DataFrame, be5_df: pd.DataFrame, be10_df: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=mich_df["date"], y=mich_df["value"], mode="lines", name="U. Michigan 1-Yr Expected Inflation",
            line=dict(color=CHART_COLORS["headline"], width=2.4),
            hovertemplate="%{x|%Y-%m}<br>%{y:.2f}%<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=be5_df["date"], y=be5_df["value"], mode="lines", name="5-Yr Breakeven (market-implied)",
            line=dict(color=CHART_COLORS["core"], width=1.6),
            hovertemplate="%{x|%Y-%m-%d}<br>%{y:.2f}%<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=be10_df["date"], y=be10_df["value"], mode="lines", name="10-Yr Breakeven (market-implied)",
            line=dict(color=CHART_COLORS["secondary"], width=1.6, dash="dot"),
            hovertemplate="%{x|%Y-%m-%d}<br>%{y:.2f}%<extra></extra>",
        )
    )
    fig.update_layout(
        title="Inflation Expectations: Survey-based vs. Market-implied",
        height=440, hovermode="x unified",
        margin=dict(l=20, r=20, t=60, b=20),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        xaxis_title="Date", yaxis_title="Expected inflation (%)",
        template="plotly_white",
    )
    fig.update_xaxes(showgrid=True, gridcolor=CHART_COLORS["grid"])
    fig.update_yaxes(showgrid=True, gridcolor=CHART_COLORS["grid"])
    return fig


def style_delta_table(styled_df, cols):
    def highlight(val):
        if pd.isna(val):
            return ""
        if val < 0:
            return "color: #b91c1c; font-weight: bold"
        elif val > 0:
            return "color: #15803d; font-weight: bold"
        return ""
    return styled_df.map(highlight, subset=cols)


def render_table(df: pd.DataFrame, cols: list, headers: list, pct_cols: list, n_rows: int = 12):
    table_df = df[cols].dropna(subset=[cols[0]]).sort_values(cols[0], ascending=False).head(n_rows).copy()
    table_df.columns = headers
    date_header = headers[0]
    table_df[date_header] = pd.to_datetime(table_df[date_header]).dt.strftime("%Y-%m")

    fmt_map = {h: "{:.2f}%" for h in headers if h in pct_cols}
    st.dataframe(
        style_delta_table(table_df.style.format(fmt_map), [h for h in headers if h in pct_cols]),
        use_container_width=True,
        hide_index=True,
    )


# ==========================================
# DATA LOADING
# ==========================================
@st.cache_data(show_spinner=False, ttl=12 * 60 * 60)
def load_raw_series() -> dict:
    raw = {}
    for key, series_id in FRED_SERIES.items():
        raw[key] = safe_fetch_fred_series(series_id, key)
    return raw


def build_all_frames(cutoff_date: pd.Timestamp) -> dict:
    raw = load_raw_series()
    frames = {}

    cpi_frame = build_yoy_mom_frame(raw["cpi_headline_nsa"], raw["cpi_headline_sa"])
    cpi_frame["core_index_nsa"] = pd.merge(cpi_frame[["date"]], raw["cpi_core_nsa"], on="date", how="left")["value"]
    cpi_frame["core_index_sa"] = pd.merge(cpi_frame[["date"]], raw["cpi_core_sa"], on="date", how="left")["value"]
    cpi_frame["core_yoy_pct"] = cpi_frame["core_index_nsa"].pct_change(12) * 100
    cpi_frame["core_mom_pct"] = cpi_frame["core_index_sa"].pct_change(1) * 100
    frames["cpi"] = cpi_frame[cpi_frame["date"] >= cutoff_date].reset_index(drop=True)

    ppi_frame = build_yoy_mom_frame(raw["ppi_headline_nsa"], raw["ppi_headline_sa"])
    ppi_frame["core_index_nsa"] = pd.merge(ppi_frame[["date"]], raw["ppi_core_nsa"], on="date", how="left")["value"]
    ppi_frame["core_index_sa"] = pd.merge(ppi_frame[["date"]], raw["ppi_core_sa"], on="date", how="left")["value"]
    ppi_frame["core_yoy_pct"] = ppi_frame["core_index_nsa"].pct_change(12) * 100
    ppi_frame["core_mom_pct"] = ppi_frame["core_index_sa"].pct_change(1) * 100
    frames["ppi"] = ppi_frame[ppi_frame["date"] >= cutoff_date].reset_index(drop=True)

    pce_h = build_yoy_frame(raw["pce_headline"])
    frames["pce_headline"] = pce_h[pce_h["date"] >= cutoff_date].reset_index(drop=True)
    pce_c = build_yoy_frame(raw["pce_core"])
    frames["pce_core"] = pce_c[pce_c["date"] >= cutoff_date].reset_index(drop=True)

    frames["mich"] = raw["mich_expectations"][raw["mich_expectations"]["date"] >= cutoff_date].reset_index(drop=True)
    frames["be5"] = raw["breakeven_5y"][raw["breakeven_5y"]["date"] >= cutoff_date].reset_index(drop=True)
    frames["be10"] = raw["breakeven_10y"][raw["breakeven_10y"]["date"] >= cutoff_date].reset_index(drop=True)

    # Retail sales
    retail_frame = pd.merge(
        raw["retail_headline"].rename(columns={"value": "headline_level"}),
        raw["retail_ex_food"].rename(columns={"value": "exfood_level"}),
        on="date", how="outer",
    ).sort_values("date").reset_index(drop=True)
    retail_frame["headline_yoy"] = retail_frame["headline_level"].pct_change(12) * 100
    retail_frame["headline_mom"] = retail_frame["headline_level"].pct_change(1) * 100
    retail_frame["exfood_yoy"] = retail_frame["exfood_level"].pct_change(12) * 100
    retail_frame["exfood_mom"] = retail_frame["exfood_level"].pct_change(1) * 100
    frames["retail"] = retail_frame[retail_frame["date"] >= cutoff_date].reset_index(drop=True)

    # Employment / NFP
    nfp_frame = raw["nfp"].rename(columns={"value": "level"}).copy()
    nfp_frame["change_thousands"] = nfp_frame["level"].diff(1)
    nfp_frame["yoy_pct"] = nfp_frame["level"].pct_change(12) * 100
    frames["nfp"] = nfp_frame[nfp_frame["date"] >= cutoff_date].reset_index(drop=True)

    unrate_frame = raw["unemployment_rate"].rename(columns={"value": "rate"}).copy()
    unrate_frame["change_pp"] = unrate_frame["rate"].diff(1)
    frames["unrate"] = unrate_frame[unrate_frame["date"] >= cutoff_date].reset_index(drop=True)

    wage_frame = raw["avg_hourly_earnings"].rename(columns={"value": "level"}).copy()
    wage_frame["yoy_pct"] = wage_frame["level"].pct_change(12) * 100
    frames["wages"] = wage_frame[wage_frame["date"] >= cutoff_date].reset_index(drop=True)

    # GDP
    gdp_growth_frame = raw["real_gdp_growth"].rename(columns={"value": "qoq_saar"}).copy()
    frames["gdp_growth"] = gdp_growth_frame[gdp_growth_frame["date"] >= cutoff_date].reset_index(drop=True)

    real_gdp_frame = raw["real_gdp"].rename(columns={"value": "level"}).copy()
    real_gdp_frame["yoy_pct"] = real_gdp_frame["level"].pct_change(4) * 100
    frames["real_gdp"] = real_gdp_frame[real_gdp_frame["date"] >= cutoff_date].reset_index(drop=True)

    return frames


# ==========================================
# INSIGHT ENGINE (rule-based, no external calls / no API key)
# ==========================================
def generate_insights(frames: dict) -> list:
    cpi_yoy = latest_value(frames["cpi"], "yoy_pct")
    core_cpi_yoy = latest_value(frames["cpi"], "core_yoy_pct")
    ppi_yoy = latest_value(frames["ppi"], "yoy_pct")
    retail_yoy = latest_value(frames["retail"], "headline_yoy")
    nfp_change = latest_value(frames["nfp"], "change_thousands")
    unrate = latest_value(frames["unrate"], "rate")
    unrate_delta = latest_delta(frames["unrate"], "rate")
    wage_yoy = latest_value(frames["wages"], "yoy_pct")
    gdp_growth = latest_value(frames["gdp_growth"], "qoq_saar")

    insights = []

    # 1) Labor market pace
    if not pd.isna(nfp_change):
        if nfp_change >= 200:
            insights.append(("success", "💪 Labor market: robust hiring",
                f"Payrolls rose {nfp_change:+,.0f}K last month — a pace historically associated with a tight labor "
                "market, which tends to support wage growth and consumer spending (and can add to demand-pull inflation)."))
        elif nfp_change >= 100:
            insights.append(("info", "🙂 Labor market: moderate hiring",
                f"Payrolls rose {nfp_change:+,.0f}K last month — a moderate, steady pace, consistent with an economy "
                "expanding without obviously overheating the labor market."))
        elif nfp_change >= 0:
            insights.append(("warning", "🐌 Labor market: hiring is slowing",
                f"Payrolls rose only {nfp_change:+,.0f}K last month — a soft print that, if it persists, could signal "
                "cooling demand and reduce upward pressure on wages and prices."))
        else:
            insights.append(("error", "⚠️ Labor market: payrolls contracted",
                f"Payrolls fell {nfp_change:+,.0f}K last month. Job losses are typically an early recession signal "
                "and usually precede a slowdown in consumer spending and inflation."))

    # 2) Real wage growth vs inflation
    if not pd.isna(wage_yoy) and not pd.isna(cpi_yoy):
        real_wage = wage_yoy - cpi_yoy
        if real_wage > 0:
            insights.append(("success", "💵 Real wages are rising",
                f"Wage growth ({wage_yoy:.1f}% YoY) is outpacing headline CPI ({cpi_yoy:.1f}% YoY) by "
                f"{real_wage:.1f} points, so purchasing power is improving — this tends to support continued "
                "consumer spending, which can in turn keep demand-pull inflation pressure alive."))
        else:
            insights.append(("warning", "📉 Real wages are falling",
                f"Wage growth ({wage_yoy:.1f}% YoY) is trailing headline CPI ({cpi_yoy:.1f}% YoY) by "
                f"{abs(real_wage):.1f} points, so purchasing power is being squeezed — consumers may pull back "
                "spending, which historically helps cool inflation over time."))

    # 3) Real retail sales growth vs inflation
    if not pd.isna(retail_yoy) and not pd.isna(cpi_yoy):
        real_retail = retail_yoy - cpi_yoy
        if real_retail > 0.5:
            insights.append(("success", "🛍️ Consumer demand looks resilient in real terms",
                f"Retail sales growth ({retail_yoy:.1f}% YoY) is running ahead of inflation ({cpi_yoy:.1f}% YoY), "
                "meaning real (inflation-adjusted) spending is growing. Resilient demand can keep inflation stickier."))
        elif real_retail < -0.5:
            insights.append(("warning", "🛒 Real retail spending is contracting",
                f"Retail sales growth ({retail_yoy:.1f}% YoY) is not keeping pace with inflation ({cpi_yoy:.1f}% YoY), "
                "so real spending is shrinking — a classic sign that demand-side inflation pressure is easing."))
        else:
            insights.append(("info", "🛍️ Real retail spending is roughly flat",
                f"Retail sales growth ({retail_yoy:.1f}% YoY) is tracking close to inflation ({cpi_yoy:.1f}% YoY), "
                "implying real consumer demand is neither a strong tailwind nor headwind for inflation right now."))

    # 4) PPI leading CPI (cost-push channel)
    if not pd.isna(ppi_yoy) and not pd.isna(cpi_yoy):
        gap = ppi_yoy - cpi_yoy
        if gap > 1:
            insights.append(("warning", "🏭 Producer costs are outrunning consumer prices",
                f"PPI ({ppi_yoy:.1f}% YoY) is running {gap:.1f} points above CPI ({cpi_yoy:.1f}% YoY). Producer "
                "prices often lead consumer prices, so this can signal further cost-push pressure still working "
                "its way into CPI over the coming months."))
        elif gap < -1:
            insights.append(("success", "🏭 Producer cost pressure is cooling faster than CPI",
                f"PPI ({ppi_yoy:.1f}% YoY) is running {abs(gap):.1f} points below CPI ({cpi_yoy:.1f}% YoY), "
                "suggesting input-cost pressures are easing and may relieve upward pressure on consumer prices ahead, "
                "though it can also reflect margin compression at the producer level."))
        else:
            insights.append(("info", "🏭 Producer and consumer prices are moving in tandem",
                f"PPI ({ppi_yoy:.1f}% YoY) and CPI ({cpi_yoy:.1f}% YoY) are close together, suggesting no major "
                "near-term cost-push shift building in the pipeline."))

    # 5) Growth vs inflation (stagflation / overheating check)
    if not pd.isna(gdp_growth) and not pd.isna(cpi_yoy):
        if gdp_growth < 1.0 and cpi_yoy > 3.0:
            insights.append(("error", "⚠️ Stagflation-style combination",
                f"GDP growth ({gdp_growth:.1f}% QoQ annualized) is soft while inflation ({cpi_yoy:.1f}% YoY) stays "
                "elevated — a combination that limits the Fed's options, since cutting rates to support growth "
                "risks reigniting inflation, and hiking further risks weakening growth more."))
        elif gdp_growth >= 2.0 and cpi_yoy <= 2.5:
            insights.append(("success", "✅ 'Soft landing' style combination",
                f"GDP growth ({gdp_growth:.1f}% QoQ annualized) remains solid while inflation ({cpi_yoy:.1f}% YoY) "
                "is near target — historically a favorable backdrop where growth doesn't require aggressive "
                "policy tightening."))
        else:
            insights.append(("info", "📊 Mixed growth/inflation signal",
                f"GDP growth ({gdp_growth:.1f}% QoQ annualized) and inflation ({cpi_yoy:.1f}% YoY) don't point clearly "
                "to either overheating or stagflation risk right now — a middle-of-the-road backdrop."))

    # 6) Unemployment trend (Phillips curve tension)
    if not pd.isna(unrate) and not pd.isna(unrate_delta):
        if unrate_delta > 0.1:
            insights.append(("info", "📈 Unemployment is ticking up",
                f"The unemployment rate rose to {unrate:.1f}%. A loosening labor market is typically disinflationary "
                "over time, since it tends to slow wage growth."))
        elif unrate_delta < -0.1:
            insights.append(("info", "📉 Unemployment is ticking down",
                f"The unemployment rate fell to {unrate:.1f}%. A tightening labor market can add upward pressure on "
                "wages, and eventually on prices, if it persists."))

    # 7) Fed's actual target check
    core_pce_yoy = latest_value(frames["pce_core"], "yoy_pct")
    if not pd.isna(core_pce_yoy):
        gap_to_target = core_pce_yoy - 2.0
        if gap_to_target > 0.3:
            insights.append(("warning", "🎯 Still above the Fed's 2% target",
                f"Core PCE — the Fed's preferred gauge — is at {core_pce_yoy:.1f}% YoY, {gap_to_target:.1f} points "
                "above the Fed's 2% target, which argues for the Fed staying cautious on cutting rates."))
        elif gap_to_target < -0.3:
            insights.append(("info", "🎯 Running below the Fed's 2% target",
                f"Core PCE is at {core_pce_yoy:.1f}% YoY, below the Fed's 2% target — historically a setting where "
                "the Fed has more room to support growth."))
        else:
            insights.append(("success", "🎯 Near the Fed's 2% target",
                f"Core PCE is at {core_pce_yoy:.1f}% YoY, close to the Fed's 2% target."))

    return insights


INSIGHT_ICON_FN = {"success": st.success, "info": st.info, "warning": st.warning, "error": st.error}


# ==========================================
# FLOWCHART SVG
# ==========================================
FLOWCHART_SVG = """
<svg viewBox="0 0 1180 640" xmlns="http://www.w3.org/2000/svg" style="width:100%; height:auto; font-family: -apple-system, Segoe UI, Roboto, sans-serif;">
  <defs>
    <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 0 L 10 5 L 0 10 z" fill="#334155"></path>
    </marker>
    <marker id="arrowDashed" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 0 L 10 5 L 0 10 z" fill="#94a3b8"></path>
    </marker>
  </defs>

  <!-- Row 1: growth engine chain -->
  <rect x="30" y="60" width="190" height="72" rx="10" fill="#1f4e79"></rect>
  <text x="125" y="90" text-anchor="middle" fill="#ffffff" font-size="15" font-weight="700">GDP Growth</text>
  <text x="125" y="110" text-anchor="middle" fill="#dbeafe" font-size="11">Economic output</text>

  <rect x="270" y="60" width="210" height="72" rx="10" fill="#1f4e79"></rect>
  <text x="375" y="90" text-anchor="middle" fill="#ffffff" font-size="15" font-weight="700">Labor Market</text>
  <text x="375" y="110" text-anchor="middle" fill="#dbeafe" font-size="11">NFP &amp; Unemployment Rate</text>

  <rect x="530" y="60" width="180" height="72" rx="10" fill="#1f4e79"></rect>
  <text x="620" y="90" text-anchor="middle" fill="#ffffff" font-size="15" font-weight="700">Wages</text>
  <text x="620" y="110" text-anchor="middle" fill="#dbeafe" font-size="11">Avg Hourly Earnings</text>

  <rect x="760" y="60" width="220" height="72" rx="10" fill="#1f4e79"></rect>
  <text x="870" y="90" text-anchor="middle" fill="#ffffff" font-size="15" font-weight="700">Consumer Spending</text>
  <text x="870" y="110" text-anchor="middle" fill="#dbeafe" font-size="11">Retail Sales (~68% of GDP)</text>

  <path d="M 220 96 L 264 96" stroke="#334155" stroke-width="2.4" marker-end="url(#arrow)" fill="none"></path>
  <path d="M 480 96 L 524 96" stroke="#334155" stroke-width="2.4" marker-end="url(#arrow)" fill="none"></path>
  <path d="M 710 96 L 754 96" stroke="#334155" stroke-width="2.4" marker-end="url(#arrow)" fill="none"></path>

  <!-- Feedback: Consumer spending back to GDP -->
  <path d="M 870 56 C 870 15, 125 15, 125 56" stroke="#94a3b8" stroke-width="2" stroke-dasharray="6,5" marker-end="url(#arrowDashed)" fill="none"></path>
  <text x="500" y="26" text-anchor="middle" fill="#64748b" font-size="11" font-style="italic">consumption is ~68% of GDP — feeds growth right back</text>

  <!-- Row 2: costs + inflation -->
  <rect x="30" y="270" width="220" height="72" rx="10" fill="#c98a1e"></rect>
  <text x="140" y="300" text-anchor="middle" fill="#ffffff" font-size="15" font-weight="700">Producer Costs (PPI)</text>
  <text x="140" y="320" text-anchor="middle" fill="#fff7e6" font-size="11">Input / production costs</text>

  <rect x="410" y="260" width="280" height="92" rx="10" fill="#b23a48"></rect>
  <text x="550" y="296" text-anchor="middle" fill="#ffffff" font-size="17" font-weight="700">INFLATION</text>
  <text x="550" y="318" text-anchor="middle" fill="#fde8ea" font-size="11">CPI / Core CPI / PCE</text>
  <text x="550" y="334" text-anchor="middle" fill="#fde8ea" font-size="11">Consumer price growth</text>

  <path d="M 870 132 L 870 210 C 870 250, 700 260, 645 270" stroke="#334155" stroke-width="2.4" marker-end="url(#arrow)" fill="none"></path>
  <text x="800" y="220" text-anchor="middle" fill="#475569" font-size="11">demand-pull</text>

  <path d="M 250 306 L 404 300" stroke="#334155" stroke-width="2.4" marker-end="url(#arrow)" fill="none"></path>
  <text x="330" y="290" text-anchor="middle" fill="#475569" font-size="11">cost-push</text>

  <!-- Row 3: expectations + policy -->
  <rect x="230" y="470" width="250" height="72" rx="10" fill="#563d7c"></rect>
  <text x="355" y="500" text-anchor="middle" fill="#ffffff" font-size="15" font-weight="700">Inflation Expectations</text>
  <text x="355" y="520" text-anchor="middle" fill="#ece5f5" font-size="11">Michigan survey / breakevens</text>

  <rect x="650" y="470" width="250" height="72" rx="10" fill="#0f766e"></rect>
  <text x="775" y="500" text-anchor="middle" fill="#ffffff" font-size="15" font-weight="700">Fed Policy</text>
  <text x="775" y="520" text-anchor="middle" fill="#d3f4ef" font-size="11">Interest rate decisions</text>

  <path d="M 480 340 C 460 400, 400 440, 370 466" stroke="#334155" stroke-width="2.4" marker-end="url(#arrow)" fill="none"></path>
  <path d="M 620 340 C 660 400, 720 440, 760 466" stroke="#334155" stroke-width="2.4" marker-end="url(#arrow)" fill="none"></path>

  <!-- Feedback: expectations to wages -->
  <path d="M 300 466 C 250 420, 400 200, 590 136" stroke="#94a3b8" stroke-width="2" stroke-dasharray="6,5" marker-end="url(#arrowDashed)" fill="none"></path>
  <text x="270" y="380" text-anchor="middle" fill="#64748b" font-size="11" font-style="italic" transform="rotate(-70 270 380)">expectations shape wage demands</text>

  <!-- Feedback: fed policy to GDP growth -->
  <path d="M 800 466 C 1050 380, 1050 60, 226 60" stroke="#94a3b8" stroke-width="2" stroke-dasharray="6,5" marker-end="url(#arrowDashed)" fill="none"></path>
  <text x="1040" y="260" text-anchor="middle" fill="#64748b" font-size="11" font-style="italic" transform="rotate(90 1040 260)">rate hikes cool growth &amp; hiring</text>

  <!-- Legend -->
  <rect x="30" y="580" width="16" height="16" fill="#334155"></rect>
  <text x="52" y="593" font-size="12" fill="#334155">Direct / leading relationship</text>
  <line x1="260" y1="588" x2="290" y2="588" stroke="#94a3b8" stroke-width="2" stroke-dasharray="6,5"></line>
  <text x="298" y="593" font-size="12" fill="#334155">Feedback loop (lagged effect)</text>
</svg>
"""


# ==========================================
# PAGE HEADER + CONTROLS
# ==========================================
st.title("US Inflation Indicators Dashboard")
st.caption("Prices, growth, and labor market data — sourced from FRED's keyless endpoint, no API key required.")

with st.sidebar:
    st.header("Inflation Controls")

    lookback_years = st.select_slider(
        "History to display",
        options=[3, 5, 10, 15, 20],
        value=10,
    )

    st.markdown("---")
    if st.button("🔄 Refresh Data", use_container_width=True, help="Clears the cache and re-pulls fresh data from FRED."):
        st.cache_data.clear()
        st.rerun()

    st.caption("Data source: FRED keyless CSV endpoint (mirrors BLS CPI/PPI/employment, BEA PCE/GDP, and Census retail sales).")

today = date.today()
cutoff_date = pd.Timestamp(today) - pd.DateOffset(years=lookback_years)

with st.spinner("Loading inflation, growth, and labor market data from FRED..."):
    frames = build_all_frames(cutoff_date)

tab_data, tab_flow = st.tabs(["📊 Indicators Dashboard", "🔗 Relationships & Insights"])


# ==========================================
# TAB 1: INDICATORS DASHBOARD
# ==========================================
with tab_data:

    st.subheader("📌 Latest Snapshot — Prices")
    snap_cols = st.columns(4)
    snap_cols[0].metric("CPI (headline) YoY", fmt_pct(latest_value(frames["cpi"], "yoy_pct")),
                         delta=fmt_pct_delta(latest_delta(frames["cpi"], "yoy_pct")))
    snap_cols[1].metric("Core CPI YoY", fmt_pct(latest_value(frames["cpi"], "core_yoy_pct")),
                         delta=fmt_pct_delta(latest_delta(frames["cpi"], "core_yoy_pct")))
    snap_cols[2].metric("PCE (headline) YoY — Fed's gauge", fmt_pct(latest_value(frames["pce_headline"], "yoy_pct")),
                         delta=fmt_pct_delta(latest_delta(frames["pce_headline"], "yoy_pct")))
    snap_cols[3].metric("Core PCE YoY — Fed's 2% target", fmt_pct(latest_value(frames["pce_core"], "yoy_pct")),
                         delta=fmt_pct_delta(latest_delta(frames["pce_core"], "yoy_pct")))

    snap_cols2 = st.columns(4)
    snap_cols2[0].metric("PPI (final demand) YoY", fmt_pct(latest_value(frames["ppi"], "yoy_pct")),
                          delta=fmt_pct_delta(latest_delta(frames["ppi"], "yoy_pct")))
    snap_cols2[1].metric("Core PPI YoY", fmt_pct(latest_value(frames["ppi"], "core_yoy_pct")),
                          delta=fmt_pct_delta(latest_delta(frames["ppi"], "core_yoy_pct")))
    snap_cols2[2].metric("U. Michigan 1-Yr Expected Inflation", fmt_pct(latest_value(frames["mich"], "value")),
                          delta=fmt_pct_delta(latest_delta(frames["mich"], "value")))
    snap_cols2[3].metric("10-Yr Breakeven Inflation Rate", fmt_pct(latest_value(frames["be10"], "value")),
                          delta=fmt_pct_delta(latest_delta(frames["be10"], "value")))

    st.subheader("📌 Latest Snapshot — Growth & Labor")
    snap_cols3 = st.columns(5)
    snap_cols3[0].metric("Nonfarm Payrolls (NFP)", fmt_jobs(latest_value(frames["nfp"], "change_thousands")))
    snap_cols3[1].metric("Unemployment Rate", fmt_pct(latest_value(frames["unrate"], "rate")),
                          delta=fmt_pct_delta(latest_delta(frames["unrate"], "rate")))
    snap_cols3[2].metric("Wage Growth YoY", fmt_pct(latest_value(frames["wages"], "yoy_pct")),
                          delta=fmt_pct_delta(latest_delta(frames["wages"], "yoy_pct")))
    snap_cols3[3].metric("Retail Sales YoY", fmt_pct(latest_value(frames["retail"], "headline_yoy")),
                          delta=fmt_pct_delta(latest_delta(frames["retail"], "headline_yoy")))
    snap_cols3[4].metric("Real GDP Growth (QoQ SAAR)", fmt_pct(latest_value(frames["gdp_growth"], "qoq_saar")))

    st.caption(
        "CPI/PPI YoY figures use not-seasonally-adjusted (NSA) index levels, MoM figures use seasonally-adjusted (SA) "
        "levels — matching BLS's own convention. GDP growth is the standard quarter-over-quarter, seasonally-adjusted "
        "annualized rate (SAAR) reported in the news."
    )
    st.markdown("---")

    # ---------------- CPI ----------------
    st.subheader("🛒 Consumer Price Index (CPI)")
    st.caption("Source: FRED — CPIAUCSL / CPIAUCNS (headline), CPILFESL / CPILFENS (core)")
    if frames["cpi"].dropna(subset=["yoy_pct"]).empty:
        st.info("No CPI data available for the selected range.")
    else:
        st.plotly_chart(
            build_dual_line_chart(
                frames["cpi"][["date", "yoy_pct"]].rename(columns={"yoy_pct": "value"}), "CPI Headline YoY %", CHART_COLORS["headline"],
                frames["cpi"][["date", "core_yoy_pct"]].rename(columns={"core_yoy_pct": "value"}), "Core CPI YoY %", CHART_COLORS["core"],
                title="CPI: Headline vs. Core (Year-over-Year % Change)", y_title="Year-over-year % change",
            ), use_container_width=True,
        )
        cpi_tbl = frames["cpi"].rename(columns={"yoy_pct": "headline_yoy", "mom_pct": "headline_mom",
                                                  "core_yoy_pct": "core_yoy", "core_mom_pct": "core_mom"})
        render_table(cpi_tbl, ["date", "headline_yoy", "headline_mom", "core_yoy", "core_mom"],
                     ["Date", "Headline YoY", "Headline MoM", "Core YoY", "Core MoM"],
                     ["Headline YoY", "Headline MoM", "Core YoY", "Core MoM"])
    st.markdown("---")

    # ---------------- PPI ----------------
    st.subheader("🏭 Producer Price Index (PPI)")
    st.caption("Source: FRED — WPSFD49207 / WPUFD49207 (final demand), WPSFD4131 / WPUFD4131 (core final demand)")
    if frames["ppi"].dropna(subset=["yoy_pct"]).empty:
        st.info("No PPI data available for the selected range.")
    else:
        st.plotly_chart(
            build_dual_line_chart(
                frames["ppi"][["date", "yoy_pct"]].rename(columns={"yoy_pct": "value"}), "PPI Final Demand YoY %", CHART_COLORS["headline"],
                frames["ppi"][["date", "core_yoy_pct"]].rename(columns={"core_yoy_pct": "value"}), "Core PPI YoY %", CHART_COLORS["core"],
                title="PPI: Final Demand Headline vs. Core (Year-over-Year % Change)", y_title="Year-over-year % change",
            ), use_container_width=True,
        )
        ppi_tbl = frames["ppi"].rename(columns={"yoy_pct": "headline_yoy", "mom_pct": "headline_mom",
                                                  "core_yoy_pct": "core_yoy", "core_mom_pct": "core_mom"})
        render_table(ppi_tbl, ["date", "headline_yoy", "headline_mom", "core_yoy", "core_mom"],
                     ["Date", "Headline YoY", "Headline MoM", "Core YoY", "Core MoM"],
                     ["Headline YoY", "Headline MoM", "Core YoY", "Core MoM"])
    st.markdown("---")

    # ---------------- PCE ----------------
    st.subheader("💳 Personal Consumption Expenditures (PCE) — Fed's Preferred Gauge")
    st.caption("Source: FRED — PCEPI (headline), PCEPILFE (core)")
    if frames["pce_headline"].dropna(subset=["yoy_pct"]).empty:
        st.info("No PCE data available for the selected range.")
    else:
        st.plotly_chart(
            build_dual_line_chart(
                frames["pce_headline"][["date", "yoy_pct"]].rename(columns={"yoy_pct": "value"}), "PCE Headline YoY %", CHART_COLORS["headline"],
                frames["pce_core"][["date", "yoy_pct"]].rename(columns={"yoy_pct": "value"}), "Core PCE YoY %", CHART_COLORS["core"],
                title="PCE: Headline vs. Core (Year-over-Year % Change)", y_title="Year-over-year % change",
            ), use_container_width=True,
        )
        pce_merged = pd.merge(
            frames["pce_headline"][["date", "yoy_pct", "mom_pct"]].rename(columns={"yoy_pct": "headline_yoy", "mom_pct": "headline_mom"}),
            frames["pce_core"][["date", "yoy_pct", "mom_pct"]].rename(columns={"yoy_pct": "core_yoy", "mom_pct": "core_mom"}),
            on="date", how="outer",
        ).sort_values("date")
        render_table(pce_merged, ["date", "headline_yoy", "headline_mom", "core_yoy", "core_mom"],
                     ["Date", "Headline YoY", "Headline MoM", "Core YoY", "Core MoM"],
                     ["Headline YoY", "Headline MoM", "Core YoY", "Core MoM"])
    st.markdown("---")

    # ---------------- Retail Sales ----------------
    st.subheader("🛍️ Retail Sales")
    st.caption("Source: FRED — RSAFS (retail & food services, headline), RSXFS (retail trade, ex food services)")
    if frames["retail"].dropna(subset=["headline_yoy"]).empty:
        st.info("No retail sales data available for the selected range.")
    else:
        st.plotly_chart(
            build_dual_line_chart(
                frames["retail"][["date", "headline_yoy"]].rename(columns={"headline_yoy": "value"}), "Retail Sales (Headline) YoY %", CHART_COLORS["headline"],
                frames["retail"][["date", "exfood_yoy"]].rename(columns={"exfood_yoy": "value"}), "Retail Trade (Ex Food Svcs) YoY %", CHART_COLORS["core"],
                title="Retail Sales: Headline vs. Ex-Food-Services (Year-over-Year % Change)", y_title="Year-over-year % change",
            ), use_container_width=True,
        )
        retail_tbl = frames["retail"].rename(columns={"headline_yoy": "headline_yoy_r", "headline_mom": "headline_mom_r",
                                                        "exfood_yoy": "exfood_yoy_r", "exfood_mom": "exfood_mom_r"})
        render_table(retail_tbl, ["date", "headline_yoy_r", "headline_mom_r", "exfood_yoy_r", "exfood_mom_r"],
                     ["Date", "Headline YoY", "Headline MoM", "Ex-Food YoY", "Ex-Food MoM"],
                     ["Headline YoY", "Headline MoM", "Ex-Food YoY", "Ex-Food MoM"])
    st.markdown("---")

    # ---------------- Employment / NFP ----------------
    st.subheader("👷 Employment / Nonfarm Payrolls (NFP)")
    st.caption("Source: FRED — PAYEMS (Nonfarm Payrolls), UNRATE (Unemployment Rate), CES0500000003 (Avg Hourly Earnings)")
    if frames["nfp"].dropna(subset=["change_thousands"]).empty:
        st.info("No employment data available for the selected range.")
    else:
        st.plotly_chart(
            build_bar_chart(frames["nfp"], "change_thousands", "Monthly Change in Nonfarm Payrolls",
                             "Jobs added/lost (thousands)", unit="K"),
            use_container_width=True,
        )
        st.plotly_chart(
            build_dual_line_chart(
                frames["unrate"][["date", "rate"]].rename(columns={"rate": "value"}), "Unemployment Rate %", CHART_COLORS["secondary"],
                frames["wages"][["date", "yoy_pct"]].rename(columns={"yoy_pct": "value"}), "Wage Growth YoY %", CHART_COLORS["tertiary"],
                title="Unemployment Rate vs. Wage Growth", y_title="Percent",
            ), use_container_width=True,
        )
        nfp_tbl = frames["nfp"].rename(columns={"change_thousands": "nfp_change", "yoy_pct": "nfp_yoy"})
        nfp_tbl["nfp_change_display"] = nfp_tbl["nfp_change"]
        col_a, col_b = st.columns(2)
        with col_a:
            st.markdown("**Nonfarm Payrolls**")
            table_a = nfp_tbl[["date", "nfp_change", "nfp_yoy"]].dropna(subset=["nfp_change"]).sort_values("date", ascending=False).head(12).copy()
            table_a.columns = ["Date", "Monthly Change (K)", "YoY %"]
            table_a["Date"] = pd.to_datetime(table_a["Date"]).dt.strftime("%Y-%m")
            st.dataframe(
                table_a.style.format({"Monthly Change (K)": "{:+,.0f}", "YoY %": "{:.2f}%"}),
                use_container_width=True, hide_index=True,
            )
        with col_b:
            st.markdown("**Unemployment & Wages**")
            merged_ew = pd.merge(
                frames["unrate"][["date", "rate", "change_pp"]],
                frames["wages"][["date", "yoy_pct"]].rename(columns={"yoy_pct": "wage_yoy"}),
                on="date", how="outer",
            ).sort_values("date", ascending=False).head(12).copy()
            merged_ew.columns = ["Date", "Unemployment Rate", "Chg (pp)", "Wage YoY"]
            merged_ew["Date"] = pd.to_datetime(merged_ew["Date"]).dt.strftime("%Y-%m")
            st.dataframe(
                merged_ew.style.format({"Unemployment Rate": "{:.1f}%", "Chg (pp)": "{:+.1f}", "Wage YoY": "{:.2f}%"}),
                use_container_width=True, hide_index=True,
            )
    st.markdown("---")

    # ---------------- GDP ----------------
    st.subheader("📈 GDP & Economic Growth")
    st.caption("Source: FRED — A191RL1Q225SBEA (Real GDP QoQ SAAR growth rate), GDPC1 (Real GDP level, for YoY)")
    if frames["gdp_growth"].dropna(subset=["qoq_saar"]).empty:
        st.info("No GDP data available for the selected range.")
    else:
        st.plotly_chart(
            build_bar_chart(frames["gdp_growth"], "qoq_saar", "Real GDP Growth (Quarter-over-Quarter, Annualized)",
                             "% change, SAAR", unit="%"),
            use_container_width=True,
        )
        if not frames["real_gdp"].dropna(subset=["yoy_pct"]).empty:
            fig_gdp_yoy = go.Figure()
            fig_gdp_yoy.add_trace(go.Scatter(
                x=frames["real_gdp"]["date"], y=frames["real_gdp"]["yoy_pct"], mode="lines", name="Real GDP YoY %",
                line=dict(color=CHART_COLORS["headline"], width=2.4),
                hovertemplate="%{x|%Y-%m}<br>%{y:.2f}%<extra></extra>",
            ))
            fig_gdp_yoy.update_layout(
                title="Real GDP: Year-over-Year % Change", height=400,
                margin=dict(l=20, r=20, t=60, b=20), xaxis_title="Date", yaxis_title="YoY % change",
                template="plotly_white",
            )
            fig_gdp_yoy.update_xaxes(showgrid=True, gridcolor=CHART_COLORS["grid"])
            fig_gdp_yoy.update_yaxes(showgrid=True, gridcolor=CHART_COLORS["grid"], zeroline=True, zerolinecolor="#111827")
            st.plotly_chart(fig_gdp_yoy, use_container_width=True)

        gdp_tbl = pd.merge(
            frames["gdp_growth"][["date", "qoq_saar"]],
            frames["real_gdp"][["date", "yoy_pct"]].rename(columns={"yoy_pct": "gdp_yoy"}),
            on="date", how="outer",
        ).sort_values("date")
        render_table(gdp_tbl, ["date", "qoq_saar", "gdp_yoy"], ["Date", "QoQ SAAR", "YoY"], ["QoQ SAAR", "YoY"], n_rows=8)
    st.markdown("---")

    # ---------------- Expectations ----------------
    st.subheader("🔮 Inflation Expectations")
    st.caption("Source: FRED — MICH (U. Michigan Survey), T5YIE / T10YIE (market-implied Treasury breakeven rates)")
    if frames["mich"].dropna(subset=["value"]).empty and frames["be5"].dropna(subset=["value"]).empty:
        st.info("No inflation expectations data available for the selected range.")
    else:
        st.plotly_chart(build_expectations_chart(frames["mich"], frames["be5"], frames["be10"]), use_container_width=True)
        exp_merged = pd.merge(
            frames["mich"][["date", "value"]].rename(columns={"value": "mich_1yr"}),
            frames["be5"][["date", "value"]].rename(columns={"value": "breakeven_5yr"}),
            on="date", how="outer",
        )
        exp_merged = pd.merge(
            exp_merged, frames["be10"][["date", "value"]].rename(columns={"value": "breakeven_10yr"}),
            on="date", how="outer",
        ).sort_values("date")
        render_table(exp_merged, ["date", "mich_1yr", "breakeven_5yr", "breakeven_10yr"],
                     ["Date", "U. Michigan 1-Yr", "5-Yr Breakeven", "10-Yr Breakeven"],
                     ["U. Michigan 1-Yr", "5-Yr Breakeven", "10-Yr Breakeven"], n_rows=15)
        st.info(
            "**Reading this panel:** the Michigan survey reflects what consumers *say* they expect; breakeven rates "
            "reflect what bond markets are *pricing in*. When the two diverge sharply, it can signal a gap between "
            "consumer sentiment and market pricing of future inflation."
        )
    st.markdown("---")

    # ---------------- Download ----------------
    st.subheader("⬇️ Download Combined Dataset")
    combined = frames["cpi"][["date", "yoy_pct", "core_yoy_pct"]].rename(columns={"yoy_pct": "cpi_headline_yoy", "core_yoy_pct": "cpi_core_yoy"})
    combined = pd.merge(combined, frames["ppi"][["date", "yoy_pct", "core_yoy_pct"]].rename(columns={"yoy_pct": "ppi_headline_yoy", "core_yoy_pct": "ppi_core_yoy"}), on="date", how="outer")
    combined = pd.merge(combined, frames["pce_headline"][["date", "yoy_pct"]].rename(columns={"yoy_pct": "pce_headline_yoy"}), on="date", how="outer")
    combined = pd.merge(combined, frames["pce_core"][["date", "yoy_pct"]].rename(columns={"yoy_pct": "pce_core_yoy"}), on="date", how="outer")
    combined = pd.merge(combined, frames["retail"][["date", "headline_yoy"]].rename(columns={"headline_yoy": "retail_sales_yoy"}), on="date", how="outer")
    combined = pd.merge(combined, frames["nfp"][["date", "change_thousands", "yoy_pct"]].rename(columns={"change_thousands": "nfp_change_k", "yoy_pct": "nfp_yoy"}), on="date", how="outer")
    combined = pd.merge(combined, frames["unrate"][["date", "rate"]].rename(columns={"rate": "unemployment_rate"}), on="date", how="outer")
    combined = pd.merge(combined, frames["wages"][["date", "yoy_pct"]].rename(columns={"yoy_pct": "wage_growth_yoy"}), on="date", how="outer")
    combined = pd.merge(combined, frames["gdp_growth"][["date", "qoq_saar"]].rename(columns={"qoq_saar": "gdp_growth_qoq_saar"}), on="date", how="outer")
    combined = pd.merge(combined, frames["mich"][["date", "value"]].rename(columns={"value": "mich_1yr_expectation"}), on="date", how="outer")
    combined = combined.sort_values("date")

    st.download_button(
        "Download combined dataset (CSV)", data=combined.to_csv(index=False).encode("utf-8"),
        file_name="us_inflation_indicators.csv", mime="text/csv", use_container_width=True,
    )

    with st.expander("About the data sources and methodology"):
        st.markdown(
            """
            ### Source (no API key needed)
            All series are pulled from [FRED's](https://fred.stlouisfed.org/) keyless CSV download endpoint
            (`fredgraph.csv`). FRED mirrors the BLS's CPI/PPI/employment series, the BEA's PCE/GDP series, and
            the Census Bureau's retail sales series under the same IDs those agencies publish, plus survey- and
            market-based expectations data — one reliable, key-free data path covers everything. Results are
            cached for 12 hours; click **"🔄 Refresh Data"** to force a fresh pull.

            ### Why NSA for YoY and SA for MoM?
            BLS convention: seasonally-adjusted (SA) series are best for comparing one month to the next,
            while not-seasonally-adjusted (NSA) series are used for year-over-year comparisons.

            ### A note on series IDs
            These are the standard, widely-published identifiers for these measures. If FRED ever renames or
            retires one, update the `FRED_SERIES` dictionary near the top of this file — no other code changes needed.
            """
        )


# ==========================================
# TAB 2: RELATIONSHIPS & INSIGHTS
# ==========================================
with tab_flow:
    st.subheader("How These Indicators Connect")
    st.caption(
        "A simplified map of how growth, the labor market, wages, and consumer spending feed into inflation — "
        "and how inflation feeds back into Fed policy and expectations."
    )
    st.markdown(FLOWCHART_SVG, unsafe_allow_html=True)

    with st.expander("How to read each relationship"):
        st.markdown(
            """
            - **GDP Growth → Labor Market:** A growing economy generally leads businesses to hire more,
              pushing payrolls up and unemployment down.
            - **Labor Market → Wages:** A tighter labor market (low unemployment, strong hiring) gives workers
              more bargaining power, pushing wage growth higher.
            - **Wages → Consumer Spending:** Rising incomes typically translate into higher retail spending.
            - **Consumer Spending → Inflation (demand-pull):** When spending grows faster than the economy's
              capacity to supply goods and services, prices tend to rise.
            - **Consumer Spending → GDP (feedback):** Consumer spending is roughly two-thirds of GDP, so it
              directly feeds back into growth — closing the loop.
            - **Producer Costs (PPI) → Inflation (cost-push):** Rising input and production costs get passed
              through to consumers; PPI often moves ahead of CPI by weeks to months.
            - **Inflation → Inflation Expectations:** What inflation is *now* shapes what consumers and markets
              expect it to be *later*.
            - **Inflation Expectations → Wages (feedback):** If workers expect higher future inflation, they
              tend to demand higher wages — which can make inflation more persistent (a wage-price spiral risk).
            - **Inflation → Fed Policy:** The Fed raises rates to cool inflation, or cuts them to support growth.
            - **Fed Policy → GDP Growth (feedback):** Higher rates raise borrowing costs, which slows spending,
              hiring, and growth — closing the loop back to the top of the chart.
            """
        )

    st.markdown("---")
    st.subheader("🧭 Live Read: What Today's Numbers Suggest")
    st.caption("Auto-generated from the latest values loaded above — no external AI calls, just rule-based comparisons.")

    insights = generate_insights(frames)
    if not insights:
        st.info("Not enough data loaded yet to generate insights. Try refreshing or widening the lookback window.")
    else:
        for level, title, text in insights:
            INSIGHT_ICON_FN[level](f"**{title}**\n\n{text}")

    st.caption(
        "These are mechanical, rule-based reads off the latest data points — useful as a starting point for your "
        "own analysis, not investment or policy advice."
    )