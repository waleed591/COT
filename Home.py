import io
import zipfile
from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
from plotly.subplots import make_subplots


st.set_page_config(
    page_title="CFTC COT Dashboard",
    page_icon="📈",
    layout="wide",
)


DATA_BASE_URL = "https://www.cftc.gov/files/dea/history/deacot{year}.zip"
REQUEST_TIMEOUT = 60


MARKET_MAP = {
    "Rates": {
        "30Y U.S. Treasury Bond": [r"^UST BOND - CHICAGO BOARD OF TRADE$"],
        "Ultra U.S. Treasury Bond": [r"^ULTRA UST BOND - CHICAGO BOARD OF TRADE$"],
        "10Y U.S. Treasury Note": [r"^UST 10Y NOTE - CHICAGO BOARD OF TRADE$"],
        "Ultra 10Y U.S. Treasury Note": [r"^ULTRA UST 10Y - CHICAGO BOARD OF TRADE$"],
        "5Y U.S. Treasury Note": [r"^UST 5Y NOTE - CHICAGO BOARD OF TRADE$"],
        "2Y U.S. Treasury Note": [r"^UST 2Y NOTE - CHICAGO BOARD OF TRADE$"],
        "Fed Funds": [r"^FED FUNDS - CHICAGO BOARD OF TRADE$"],
        "SOFR 3M": [r"^SOFR-3M - CHICAGO MERCANTILE EXCHANGE$"],
    },
    "FX": {
        "U.S. Dollar Index": [r"^USD INDEX - ICE FUTURES U\.S\.$"],
        "Euro FX": [r"^EURO FX - CHICAGO MERCANTILE EXCHANGE$"],
        "Japanese Yen": [r"^JAPANESE YEN - CHICAGO MERCANTILE EXCHANGE$"],
        "British Pound": [r"^BRITISH POUND - CHICAGO MERCANTILE EXCHANGE$"],
        "Swiss Franc": [r"^SWISS FRANC - CHICAGO MERCANTILE EXCHANGE$"],
        "Canadian Dollar": [r"^CANADIAN DOLLAR - CHICAGO MERCANTILE EXCHANGE$"],
        "Australian Dollar": [r"^AUSTRALIAN DOLLAR - CHICAGO MERCANTILE EXCHANGE$"],
        "NZ Dollar": [r"^NZ DOLLAR - CHICAGO MERCANTILE EXCHANGE$"],
        "Mexican Peso": [r"^MEXICAN PESO - CHICAGO MERCANTILE EXCHANGE$"],
    },
    "Equity Indices": {
        "E-mini S&P 500": [r"^E-MINI S&P 500 - CHICAGO MERCANTILE EXCHANGE$"],
        "NASDAQ-100 Mini": [r"^NASDAQ MINI - CHICAGO MERCANTILE EXCHANGE$"],
        "Dow Jones Mini": [r"^DJIA X \$5 - CHICAGO BOARD OF TRADE$"],
        "Russell 2000 Mini": [r"^RUSSELL E-MINI - CHICAGO MERCANTILE EXCHANGE$"],
        "Nikkei 225": [r"^NIKKEI STOCK AVERAGE - CHICAGO MERCANTILE EXCHANGE$"],
    },
    "Metals": {
        "Gold": [r"^GOLD - COMMODITY EXCHANGE INC\.$"],
        "Silver": [r"^SILVER - COMMODITY EXCHANGE INC\.$"],
        "Copper": [r"^COPPER- #1 - COMMODITY EXCHANGE INC\.$"],
        "Platinum": [r"^PLATINUM - NEW YORK MERCANTILE EXCHANGE$"],
        "Palladium": [r"^PALLADIUM - NEW YORK MERCANTILE EXCHANGE$"],
    },
    "Energy": {
        "WTI Crude Oil": [r"^WTI FINANCIAL CRUDE OIL - NEW YORK MERCANTILE EXCHANGE$"],
        "Brent Crude": [r"^BRENT LAST DAY - NEW YORK MERCANTILE EXCHANGE$"],
        "Natural Gas": [r"^NAT GAS NYME - NEW YORK MERCANTILE EXCHANGE$"],
        "RBOB Gasoline": [r"^GASOLINE RBOB - NEW YORK MERCANTILE EXCHANGE$"],
    },
    "Agriculture": {
        "Corn": [r"^CORN - CHICAGO BOARD OF TRADE$"],
        "Soybeans": [r"^SOYBEANS - CHICAGO BOARD OF TRADE$"],
        "Chicago Wheat": [r"^WHEAT-SRW - CHICAGO BOARD OF TRADE$"],
        "Kansas City Wheat": [r"^WHEAT-HRW - CHICAGO BOARD OF TRADE$"],
        "Soybean Meal": [r"^SOYBEAN MEAL - CHICAGO BOARD OF TRADE$"],
        "Soybean Oil": [r"^SOYBEAN OIL - CHICAGO BOARD OF TRADE$"],
        "Coffee": [r"^COFFEE C - ICE FUTURES U\.S\.$"],
        "Cocoa": [r"^COCOA - ICE FUTURES U\.S\.$"],
        "Sugar No. 11": [r"^SUGAR NO\. 11 - ICE FUTURES U\.S\.$"],
        "Cotton No. 2": [r"^COTTON NO\. 2 - ICE FUTURES U\.S\.$"],
    },
    "Livestock": {
        "Live Cattle": [r"^LIVE CATTLE - CHICAGO MERCANTILE EXCHANGE$"],
        "Feeder Cattle": [r"^FEEDER CATTLE - CHICAGO MERCANTILE EXCHANGE$"],
        "Lean Hogs": [r"^LEAN HOGS - CHICAGO MERCANTILE EXCHANGE$"],
    },
    "Crypto": {
        "Bitcoin": [r"^BITCOIN - CHICAGO MERCANTILE EXCHANGE$"],
        "Ether": [r"^ETHER CASH SETTLED - CHICAGO MERCANTILE EXCHANGE$"],
    },
}


SERIES_COLORS = {
    "Commercials": "#b23a48",
    "Large Specs": "#1f4e79",
    "Small Specs": "#563d7c",
    "Green Zone": "rgba(34, 197, 94, 0.90)",
    "Red Zone": "rgba(239, 68, 68, 0.90)",
    "Dark Background": "#020817",
    "Dark Grid": "rgba(148, 163, 184, 0.18)",
    "Dark Text": "#E5E7EB",
}


SCREENSHOT_CHART_COLORS = {
    "band_blue": "rgba(173, 216, 230, 1.00)",
    "band_red": "rgba(242, 199, 206, 1.00)",
    "band_neutral": "rgba(255, 255, 255, 1.00)",
    "band_border": "#36527a",
    "index_line": "#6b7280",
    "conviction_line": "#d63d62",
    "clustering_line": "#f4b000",
    "paper_bg": "#f3f4f6",
    "plot_bg": "#ffffff",
    "grid": "rgba(107, 114, 128, 0.20)",
    "text": "#111827",
}


CONVICTION_PARTICIPANTS = {
    "Commercials": {
        "legend_name": "Commercials",
        "long_positions": "Commercial Positions-Long (All)",
        "short_positions": "Commercial Positions-Short (All)",
        "long_traders": "Traders-Commercial-Long (All)",
        "short_traders": "Traders-Commercial-Short (All)",
        "color": SERIES_COLORS["Commercials"],
    },
    "Large Specs": {
        "legend_name": "Non-Commercials",
        "long_positions": "Noncommercial Positions-Long (All)",
        "short_positions": "Noncommercial Positions-Short (All)",
        "long_traders": "Traders-Noncommercial-Long (All)",
        "short_traders": "Traders-Noncommercial-Short (All)",
        "color": SERIES_COLORS["Large Specs"],
    },
}


if "show_zone_analysis" not in st.session_state:
    st.session_state["show_zone_analysis"] = False

if "show_professional_analysis" not in st.session_state:
    st.session_state["show_professional_analysis"] = False

if "show_cot_tables" not in st.session_state:
    st.session_state["show_cot_tables"] = False

if "show_conviction_clustering" not in st.session_state:
    st.session_state["show_conviction_clustering"] = False

if "show_cot_index_chart" not in st.session_state:
    st.session_state["show_cot_index_chart"] = False

if "show_noncomm_cot_index_chart" not in st.session_state:
    st.session_state["show_noncomm_cot_index_chart"] = False


# ==========================================
# PROFESSIONAL INSTITUTIONAL COT ANALYSIS
# ==========================================
def calculate_cot_index(series: pd.Series) -> float:
    if series.empty:
        return 50.0
    current_val = series.iloc[-1]
    min_val = series.min()
    max_val = series.max()
    if max_val == min_val:
        return 50.0
    return ((current_val - min_val) / (max_val - min_val)) * 100.0


def get_zone(index_pct: float) -> str:
    if index_pct <= 20:
        return "Extreme Low"
    elif index_pct <= 40:
        return "Low"
    elif index_pct <= 60:
        return "Neutral"
    elif index_pct <= 80:
        return "High"
    else:
        return "Extreme High"


def get_commercials_interpretation(index_pct: float) -> tuple[str, str, int]:
    zone = get_zone(index_pct)
    if index_pct >= 80:
        return zone, "Commercials Extremely Long", 2
    elif index_pct >= 60:
        return zone, "Commercials Net Long", 1
    elif index_pct >= 40:
        return zone, "Neutral", 0
    elif index_pct >= 20:
        return zone, "Commercials Net Short", -1
    else:
        return zone, "Commercials Extremely Short", -2


def get_large_specs_interpretation(index_pct: float) -> tuple[str, str, int]:
    zone = get_zone(index_pct)
    if index_pct >= 80:
        return zone, "Extremely Long - Overbought", -2
    elif index_pct >= 60:
        return zone, "Strong Long Position", -1
    elif index_pct >= 40:
        return zone, "Neutral", 0
    elif index_pct >= 20:
        return zone, "Short Position", 1
    else:
        return zone, "Extremely Short - Oversold", 2


def get_small_specs_interpretation(index_pct: float) -> tuple[str, str, int]:
    zone = get_zone(index_pct)
    if index_pct >= 80:
        return zone, "Extremely Long - Overbought", -2
    elif index_pct >= 60:
        return zone, "Long Position", -1
    elif index_pct >= 40:
        return zone, "Neutral", 0
    elif index_pct >= 20:
        return zone, "Short Position", 1
    else:
        return zone, "Extremely Short - Oversold", 2


def get_oi_interpretation(index_pct: float) -> tuple[str, str, float]:
    zone = get_zone(index_pct)
    if index_pct >= 80:
        return "Extreme High Participation", "Very High Conviction", 1.0
    elif index_pct >= 60:
        return "High Participation", "High Conviction", 0.5
    elif index_pct >= 40:
        return "Normal Participation", "Normal Conviction", 0.0
    elif index_pct >= 20:
        return "Low Participation", "Low Conviction", -0.5
    else:
        return "Very Low Participation", "Very Low Conviction", -1.0


def calculate_weighted_score(comm_score: int, large_score: int, small_score: int, oi_confidence: float) -> float:
    weighted = (comm_score * 0.50) + (large_score * 0.35) + (small_score * 0.05) + (oi_confidence * 0.10)
    return weighted


def calculate_strength_percentages(weighted_score: float) -> tuple[float, float]:
    bullish_strength = ((weighted_score + 2) / 4) * 100
    bearish_strength = 100 - bullish_strength
    bullish_strength = max(0, min(100, bullish_strength))
    bearish_strength = max(0, min(100, bearish_strength))
    return bullish_strength, bearish_strength


def get_overall_signal(bullish_strength: float, bearish_strength: float) -> str:
    if bullish_strength >= 80:
        return "STRONG BULLISH REVERSAL IMMINENT"
    elif bullish_strength >= 60:
        return "BULLISH WARNING"
    elif bearish_strength >= 80:
        return "STRONG BEARISH REVERSAL IMMINENT"
    elif bearish_strength >= 60:
        return "BEARISH WARNING"
    else:
        return "NEUTRAL / MIXED"


def calculate_confidence(comm_idx: float, large_idx: float, oi_idx: float) -> tuple[str, float]:
    confidence_score = 0
    if oi_idx >= 80:
        confidence_score += 2
    elif oi_idx >= 60:
        confidence_score += 1.5
    elif oi_idx >= 40:
        confidence_score += 1
    elif oi_idx >= 20:
        confidence_score += 0.5
    else:
        confidence_score += 0

    comm_extreme = abs(comm_idx - 50) / 50
    large_extreme = abs(large_idx - 50) / 50
    distance_score = (comm_extreme + large_extreme) * 2
    confidence_score += distance_score

    comm_direction = 1 if comm_idx > 50 else -1
    large_direction = 1 if large_idx > 50 else -1

    if comm_direction != large_direction:
        agreement_score = 2
    else:
        agreement_score = 1

    confidence_score += agreement_score
    confidence_pct = (confidence_score / 6) * 100

    if confidence_score >= 5:
        return "Very High", confidence_pct
    elif confidence_score >= 3.5:
        return "High", confidence_pct
    elif confidence_score >= 2:
        return "Medium", confidence_pct
    else:
        return "Low", confidence_pct
# ==========================================


@st.cache_data(show_spinner=False, ttl=6 * 60 * 60)
def fetch_cftc_year(year: int) -> pd.DataFrame:
    response = requests.get(DATA_BASE_URL.format(year=year), timeout=REQUEST_TIMEOUT)
    response.raise_for_status()

    with zipfile.ZipFile(io.BytesIO(response.content)) as zf:
        file_name = zf.namelist()[0]
        with zf.open(file_name) as handle:
            df = pd.read_csv(handle)

    df.columns = [col.strip() for col in df.columns]
    df["report_date"] = pd.to_datetime(df["As of Date in Form YYYY-MM-DD"], errors="coerce")
    df["market_name"] = df["Market and Exchange Names"].astype(str).str.upper().str.strip()

    numeric_columns = [
        "Commercial Positions-Long (All)",
        "Commercial Positions-Short (All)",
        "Noncommercial Positions-Long (All)",
        "Noncommercial Positions-Short (All)",
        "Nonreportable Positions-Long (All)",
        "Nonreportable Positions-Short (All)",
        "Open Interest (All)",
        "Traders-Total (All)",
        "Traders-Noncommercial-Long (All)",
        "Traders-Noncommercial-Short (All)",
        "Traders-Commercial-Long (All)",
        "Traders-Commercial-Short (All)",
    ]
    for column in numeric_columns:
        df[column] = pd.to_numeric(df[column], errors="coerce")

    return df


@st.cache_data(show_spinner=False, ttl=6 * 60 * 60)
def load_cftc_range(start_year: int, end_year: int) -> pd.DataFrame:
    frames = [fetch_cftc_year(year) for year in range(start_year, end_year + 1)]
    return pd.concat(frames, ignore_index=True)


def filter_market(df: pd.DataFrame, patterns: list[str]) -> pd.DataFrame:
    mask = pd.Series(False, index=df.index)
    for pattern in patterns:
        mask |= df["market_name"].str.contains(pattern, regex=True, na=False)

    filtered = df.loc[mask].copy()
    if filtered.empty:
        return filtered

    filtered = (
        filtered.groupby("report_date", as_index=False)
        .agg(
            {
                "Commercial Positions-Long (All)": "sum",
                "Commercial Positions-Short (All)": "sum",
                "Noncommercial Positions-Long (All)": "sum",
                "Noncommercial Positions-Short (All)": "sum",
                "Nonreportable Positions-Long (All)": "sum",
                "Nonreportable Positions-Short (All)": "sum",
                "Open Interest (All)": "sum",
            }
        )
        .sort_values("report_date")
        .reset_index(drop=True)
    )

    filtered["commercial_net"] = (
        filtered["Commercial Positions-Long (All)"] - filtered["Commercial Positions-Short (All)"]
    )
    filtered["large_spec_net"] = (
        filtered["Noncommercial Positions-Long (All)"] - filtered["Noncommercial Positions-Short (All)"]
    )
    filtered["small_spec_net"] = (
        filtered["Nonreportable Positions-Long (All)"] - filtered["Nonreportable Positions-Short (All)"]
    )
    filtered["commercial_net_pct_oi"] = (
        filtered["commercial_net"] / filtered["Open Interest (All)"] * 100
    ).fillna(0.0)
    filtered["large_spec_net_pct_oi"] = (
        filtered["large_spec_net"] / filtered["Open Interest (All)"] * 100
    ).fillna(0.0)
    filtered["small_spec_net_pct_oi"] = (
        filtered["small_spec_net"] / filtered["Open Interest (All)"] * 100
    ).fillna(0.0)

    return filtered


def format_signed_number(value: float, suffix: str = "") -> str:
    if pd.isna(value):
        return "n/a"
    return f"{value:,.0f}{suffix}" if suffix else f"{value:,.0f}"


def format_signed_percent(value: float) -> str:
    if pd.isna(value):
        return "n/a"
    return f"{value:+.2f}%"


def format_percent(value: float) -> str:
    if pd.isna(value):
        return "n/a"
    return f"{value:.2f}%"


def compute_zone_levels(series: pd.Series) -> dict:
    positive = series[series > 0]
    negative = series[series < 0]

    levels = {
        "positive_low": None,
        "positive_high": None,
        "positive_mid": None,
        "negative_low": None,
        "negative_high": None,
        "negative_mid": None,
    }

    if not positive.empty:
        levels["positive_low"] = float(positive.min())
        levels["positive_high"] = float(positive.max())
        levels["positive_mid"] = (levels["positive_low"] + levels["positive_high"]) / 2

    if not negative.empty:
        levels["negative_low"] = float(negative.min())
        levels["negative_high"] = float(negative.max())
        levels["negative_mid"] = (levels["negative_low"] + levels["negative_high"]) / 2

    return levels


def classify_zone_value(value: float, levels: dict) -> str:
    if value > 0 and levels["positive_mid"] is not None:
        return "green" if value >= levels["positive_mid"] else "red"
    if value < 0 and levels["negative_mid"] is not None:
        return "green" if value >= levels["negative_mid"] else "red"
    return "neutral"


def add_zone_band_shading(fig: go.Figure, levels: dict) -> None:
    if levels["positive_high"] is not None and levels["positive_mid"] is not None:
        fig.add_hrect(y0=levels["positive_mid"], y1=levels["positive_high"], fillcolor="rgba(34, 197, 94, 0.16)", line_width=0, layer="below")
    if levels["positive_low"] is not None and levels["positive_mid"] is not None:
        fig.add_hrect(y0=levels["positive_low"], y1=levels["positive_mid"], fillcolor="rgba(239, 68, 68, 0.16)", line_width=0, layer="below")
    if levels["negative_high"] is not None and levels["negative_mid"] is not None:
        fig.add_hrect(y0=levels["negative_mid"], y1=levels["negative_high"], fillcolor="rgba(34, 197, 94, 0.16)", line_width=0, layer="below")
    if levels["negative_low"] is not None and levels["negative_mid"] is not None:
        fig.add_hrect(y0=levels["negative_low"], y1=levels["negative_mid"], fillcolor="rgba(239, 68, 68, 0.16)", line_width=0, layer="below")


def add_zone_reference_lines(fig: go.Figure, levels: dict) -> None:
    zone_lines = [
        ("Positive High", levels["positive_high"], "rgba(34, 197, 94, 0.60)", "top left"),
        ("Positive Mid", levels["positive_mid"], "rgba(245, 158, 11, 0.85)", "top left"),
        ("Positive Low", levels["positive_low"], "rgba(239, 68, 68, 0.60)", "top left"),
        ("Negative High", levels["negative_high"], "rgba(34, 197, 94, 0.60)", "bottom left"),
        ("Negative Mid", levels["negative_mid"], "rgba(245, 158, 11, 0.85)", "bottom left"),
        ("Negative Low", levels["negative_low"], "rgba(239, 68, 68, 0.60)", "bottom left"),
    ]

    for label, value, color, position in zone_lines:
        if value is None:
            continue
        fig.add_hline(
            y=value, line_dash="dot", line_color=color, line_width=1.2,
            annotation_text=f"{label}: {value:,.0f}", annotation_position=position,
            annotation_font_color=SERIES_COLORS["Dark Text"],
        )


def build_net_chart(df: pd.DataFrame, units_mode: str, title: str) -> go.Figure:
    if units_mode == "Percent of open interest":
        comm_col = "commercial_net_pct_oi"
        large_col = "large_spec_net_pct_oi"
        small_col = "small_spec_net_pct_oi"
        y_title = "Net position (% of open interest)"
        hover_suffix = "%"
        hover_template = "%{x|%Y-%m-%d}<br>%{y:.2f}%<extra></extra>"
    else:
        comm_col = "commercial_net"
        large_col = "large_spec_net"
        small_col = "small_spec_net"
        y_title = "Net contracts"
        hover_suffix = ""
        hover_template = "%{x|%Y-%m-%d}<br>%{y:,.0f}<extra></extra>"

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=df["report_date"], y=df[large_col], mode="lines", name="Large Specs", line=dict(color=SERIES_COLORS["Large Specs"], width=2, shape="hv"), hovertemplate=hover_template))
    fig.add_trace(go.Scatter(x=df["report_date"], y=df[small_col], mode="lines", name="Small Specs", line=dict(color=SERIES_COLORS["Small Specs"], width=2, shape="hv"), hovertemplate=hover_template))
    fig.add_trace(go.Scatter(x=df["report_date"], y=df[comm_col], mode="lines", name="Commercials", line=dict(color=SERIES_COLORS["Commercials"], width=3, shape="hv"), hovertemplate=hover_template))
    fig.add_hline(y=0, line_width=1.5, line_color="#111827")
    fig.update_layout(title=title, height=520, hovermode="x unified", margin=dict(l=20, r=20, t=60, b=20), legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0), xaxis_title="Report date", yaxis_title=y_title, template="plotly_white")
    fig.update_xaxes(showgrid=True, gridcolor="rgba(148, 163, 184, 0.20)")
    fig.update_yaxes(showgrid=True, gridcolor="rgba(148, 163, 184, 0.20)", zeroline=False)
    return fig


def build_zone_chart(df: pd.DataFrame) -> tuple[go.Figure, dict]:
    levels = compute_zone_levels(df["commercial_net"])
    chart_df = df.copy()
    chart_df["zone_bucket"] = chart_df["commercial_net"].apply(lambda value: classify_zone_value(value, levels))
    chart_df["green_segment"] = chart_df["commercial_net"].where(chart_df["zone_bucket"] == "green")
    chart_df["red_segment"] = chart_df["commercial_net"].where(chart_df["zone_bucket"] == "red")
    chart_df["positive_area"] = chart_df["commercial_net"].clip(lower=0)
    chart_df["negative_area"] = chart_df["commercial_net"].clip(upper=0)

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=chart_df["report_date"], y=chart_df["positive_area"], mode="lines", name="Above Zero", line=dict(color=SERIES_COLORS["Green Zone"], width=0.8, shape="hv"), fill="tozeroy", fillcolor="rgba(34, 197, 94, 0.35)", hovertemplate="%{x|%Y-%m-%d}<br>%{y:,.0f}<extra></extra>"))
    fig.add_trace(go.Scatter(x=chart_df["report_date"], y=chart_df["negative_area"], mode="lines", name="Below Zero", line=dict(color=SERIES_COLORS["Red Zone"], width=0.8, shape="hv"), fill="tozeroy", fillcolor="rgba(239, 68, 68, 0.35)", hovertemplate="%{x|%Y-%m-%d}<br>%{y:,.0f}<extra></extra>"))
    fig.add_trace(go.Bar(x=chart_df["report_date"], y=chart_df["green_segment"], name="Green Zone Values", marker_color="rgba(34, 197, 94, 0.85)", hovertemplate="%{x|%Y-%m-%d}<br>%{y:,.0f}<extra></extra>"))
    fig.add_trace(go.Bar(x=chart_df["report_date"], y=chart_df["red_segment"], name="Red Zone Values", marker_color="rgba(239, 68, 68, 0.85)", hovertemplate="%{x|%Y-%m-%d}<br>%{y:,.0f}<extra></extra>"))
    fig.add_trace(go.Scatter(x=chart_df["report_date"], y=chart_df["commercial_net"], mode="lines", name="Commercial Net", line=dict(color="#f8fafc", width=1.6, shape="hv"), hovertemplate="%{x|%Y-%m-%d}<br>%{y:,.0f}<extra></extra>"))
    fig.add_hline(y=0, line_width=2, line_color="#f8fafc")
    add_zone_band_shading(fig, levels)
    add_zone_reference_lines(fig, levels)
    fig.update_layout(title="Commercials zone analysis", height=520, barmode="overlay", hovermode="x unified", margin=dict(l=20, r=20, t=60, b=20), legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0), xaxis_title="Report date", yaxis_title="Commercial net contracts", template="plotly_dark", paper_bgcolor=SERIES_COLORS["Dark Background"], plot_bgcolor=SERIES_COLORS["Dark Background"], font=dict(color=SERIES_COLORS["Dark Text"]))
    fig.update_xaxes(showgrid=True, gridcolor=SERIES_COLORS["Dark Grid"])
    fig.update_yaxes(showgrid=True, gridcolor=SERIES_COLORS["Dark Grid"], zeroline=False)
    return fig, levels


def latest_delta(series: pd.Series) -> float:
    if len(series) < 2:
        return 0.0
    return float(series.iloc[-1] - series.iloc[-2])


def latest_pct_change(series: pd.Series) -> float:
    if len(series) < 2:
        return 0.0
    previous_value = float(series.iloc[-2])
    current_value = float(series.iloc[-1])
    if previous_value == 0:
        return 0.0
    return ((current_value - previous_value) / previous_value) * 100


def calculate_rolling_index(series: pd.Series, window: int = 52, min_periods: int = 8) -> pd.Series:
    rolling_min = series.rolling(window=window, min_periods=min_periods).min()
    rolling_max = series.rolling(window=window, min_periods=min_periods).max()
    rolling_range = rolling_max - rolling_min
    index_series = ((series - rolling_min) / rolling_range) * 100
    index_series = index_series.where(rolling_range != 0, 50.0)
    return index_series.fillna(50.0)


def build_conviction_clustering_df(
    raw_df: pd.DataFrame,
    patterns: list[str],
    participant_label: str,
    start_date: date,
    end_date: date,
) -> pd.DataFrame:
    participant = CONVICTION_PARTICIPANTS[participant_label]

    mask = pd.Series(False, index=raw_df.index)
    for pattern in patterns:
        mask |= raw_df["market_name"].str.contains(pattern, regex=True, na=False)

    filtered = raw_df.loc[mask].copy()
    if filtered.empty:
        return filtered

    filtered = (
        filtered.groupby("report_date", as_index=False)
        .agg(
            {
                "Open Interest (All)": "sum",
                "Traders-Total (All)": "sum",
                participant["long_positions"]: "sum",
                participant["short_positions"]: "sum",
                participant["long_traders"]: "sum",
                participant["short_traders"]: "sum",
            }
        )
        .sort_values("report_date")
        .reset_index(drop=True)
    )

    filtered["conviction_long_pct"] = (
        filtered[participant["long_positions"]] / filtered["Open Interest (All)"] * 100
    ).fillna(0.0)
    filtered["conviction_short_pct"] = (
        filtered[participant["short_positions"]] / filtered["Open Interest (All)"] * 100
    ).fillna(0.0)
    filtered["net_conviction"] = filtered["conviction_long_pct"] - filtered["conviction_short_pct"]

    trader_total = filtered["Traders-Total (All)"].replace(0, pd.NA)
    filtered["clustering_long_pct"] = (
        filtered[participant["long_traders"]] / trader_total * 100
    ).fillna(50.0)
    filtered["clustering_short_pct"] = (
        filtered[participant["short_traders"]] / trader_total * 100
    ).fillna(50.0)
    filtered["net_clustering"] = filtered["clustering_long_pct"] - filtered["clustering_short_pct"]

    filtered["conviction_index"] = calculate_rolling_index(filtered["net_conviction"], window=52)
    filtered["clustering_index"] = calculate_rolling_index(filtered["net_clustering"], window=52)
    filtered["joint_index"] = (
        filtered["conviction_index"] + filtered["clustering_index"]
    ) / 2.0
    filtered["positive_regime"] = (
        (filtered["conviction_index"] >= 51) & (filtered["clustering_index"] >= 51)
    )
    filtered["negative_regime"] = (
        (filtered["conviction_index"] <= 49) & (filtered["clustering_index"] <= 49)
    )
    filtered["positive_extreme"] = (
        (filtered["conviction_index"] >= 95) & (filtered["clustering_index"] >= 95)
    )
    filtered["negative_extreme"] = (
        (filtered["conviction_index"] <= 5) & (filtered["clustering_index"] <= 5)
    )

    return filtered[
        (filtered["report_date"].dt.date >= start_date) & (filtered["report_date"].dt.date <= end_date)
    ].copy()


def add_regime_shading(fig: go.Figure, df: pd.DataFrame, row: int) -> None:
    def add_segments(flag_column: str, fillcolor: str) -> None:
        start_x = None
        previous_x = None
        for current_x, is_active in zip(df["report_date"], df[flag_column]):
            if bool(is_active) and start_x is None:
                start_x = current_x
            if not bool(is_active) and start_x is not None:
                fig.add_vrect(
                    x0=start_x,
                    x1=previous_x,
                    fillcolor=fillcolor,
                    opacity=0.18,
                    line_width=0,
                    row=row,
                    col=1,
                )
                start_x = None
            previous_x = current_x
        if start_x is not None and previous_x is not None:
            fig.add_vrect(
                x0=start_x,
                x1=previous_x,
                fillcolor=fillcolor,
                opacity=0.18,
                line_width=0,
                row=row,
                col=1,
            )

    add_segments("positive_regime", "rgba(59, 130, 246, 0.25)")
    add_segments("negative_regime", "rgba(239, 68, 68, 0.25)")


def get_conviction_state_label(row: pd.Series) -> str:
    if row["positive_extreme"]:
        return "Positive extreme"
    if row["negative_extreme"]:
        return "Negative extreme"
    if row["conviction_index"] >= 51 and row["clustering_index"] >= 51:
        return "Positive"
    if row["conviction_index"] <= 49 and row["clustering_index"] <= 49:
        return "Negative"
    return "Mixed"


def build_conviction_clustering_chart(participant_dfs: dict[str, pd.DataFrame]) -> go.Figure:
    primary_label = next(iter(participant_dfs))
    primary_df = participant_dfs[primary_label]

    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.07,
        row_heights=[0.40, 0.60],
        subplot_titles=(
            "Commercials and Non-Commercials rolling index",
            "Commercials and Non-Commercials net conviction and net clustering",
        ),
    )

    x_values = primary_df["report_date"]
    band_layers = [
        ("_top_cap", 100, None),
        ("_band_95_100", 95, SCREENSHOT_CHART_COLORS["band_red"]),
        ("_band_51_95", 51, SCREENSHOT_CHART_COLORS["band_blue"]),
        ("_band_49_51", 49, SCREENSHOT_CHART_COLORS["band_neutral"]),
        ("_band_5_49", 5, SCREENSHOT_CHART_COLORS["band_red"]),
        ("_band_0_5", 0, SCREENSHOT_CHART_COLORS["band_blue"]),
    ]
    for idx, (name, level, fillcolor) in enumerate(band_layers):
        fig.add_trace(
            go.Scatter(
                x=x_values,
                y=[level] * len(primary_df),
                mode="lines",
                name=name,
                line=dict(color="rgba(0,0,0,0)", width=0),
                fill="tonexty" if idx > 0 else None,
                fillcolor=fillcolor,
                hoverinfo="skip",
                showlegend=False,
            ),
            row=1,
            col=1,
        )
    for level in [95, 51, 50, 49, 5]:
        fig.add_hline(
            y=level,
            line_color=SCREENSHOT_CHART_COLORS["band_border"],
            line_width=1.2,
            row=1,
            col=1,
        )
    for midpoint, color in [
        ((51 + 95) / 2, "rgba(59, 130, 246, 0.55)"),
        ((5 + 49) / 2, "rgba(220, 38, 38, 0.55)"),
    ]:
        fig.add_hline(
            y=midpoint,
            line_color=color,
            line_width=1.0,
            line_dash="dot",
            row=1,
            col=1,
        )

    for participant_label, df in participant_dfs.items():
        participant = CONVICTION_PARTICIPANTS[participant_label]
        legend_name = participant["legend_name"]
        participant_color = participant["color"]

        fig.add_trace(
            go.Scatter(
                x=df["report_date"],
                y=df["joint_index"],
                mode="lines",
                name=f"{legend_name} Composite",
                line=dict(color=participant_color, width=2.1),
                hovertemplate=(
                    "%{x|%Y-%m-%d}"
                    f"<br>{legend_name} Composite: "
                    "%{y:.1f}"
                    "<br>Conviction Index: %{customdata[0]:.1f}"
                    "<br>Clustering Index: %{customdata[1]:.1f}"
                    "<extra></extra>"
                ),
                customdata=df[["conviction_index", "clustering_index"]].to_numpy(),
            ),
            row=1,
            col=1,
        )

        fig.add_trace(
            go.Scatter(
                x=df["report_date"],
                y=df["net_conviction"],
                mode="lines",
                name=f"{legend_name} Net Conviction",
                line=dict(color=participant_color, width=2.2),
                hovertemplate=f"%{{x|%Y-%m-%d}}<br>{legend_name} Net Conviction: %{{y:.2f}}<extra></extra>",
            ),
            row=2,
            col=1,
        )
        fig.add_trace(
            go.Scatter(
                x=df["report_date"],
                y=df["net_clustering"],
                mode="lines",
                name=f"{legend_name} Net Clustering",
                line=dict(color=participant_color, width=1.8, dash="dot"),
                hovertemplate=f"%{{x|%Y-%m-%d}}<br>{legend_name} Net Clustering: %{{y:.2f}}<extra></extra>",
            ),
            row=2,
            col=1,
        )

    fig.add_hline(
        y=0,
        line_color=SCREENSHOT_CHART_COLORS["band_border"],
        line_width=1.1,
        row=2,
        col=1,
    )

    fig.update_layout(
        height=680,
        hovermode="x unified",
        margin=dict(l=20, r=42, t=70, b=20),
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0),
        template="none",
        title="Commercials and Non-Commercials conviction and clustering",
        paper_bgcolor=SCREENSHOT_CHART_COLORS["paper_bg"],
        plot_bgcolor=SCREENSHOT_CHART_COLORS["plot_bg"],
        font=dict(color=SCREENSHOT_CHART_COLORS["text"]),
    )
    fig.update_xaxes(
        showgrid=False,
        showline=True,
        linecolor=SCREENSHOT_CHART_COLORS["band_border"],
        mirror=True,
        row=1,
        col=1,
    )
    fig.update_xaxes(
        title_text="Report date",
        showgrid=True,
        gridcolor=SCREENSHOT_CHART_COLORS["grid"],
        showline=True,
        linecolor=SCREENSHOT_CHART_COLORS["band_border"],
        mirror=True,
        row=2,
        col=1,
    )
    fig.update_yaxes(
        title_text="Rolling index (0-100)",
        range=[0, 100],
        tickmode="array",
        tickvals=[5, 49, 50, 51, 95],
        ticktext=["5%", "49%", "50%", "51%", "95%"],
        side="right",
        showgrid=False,
        zeroline=False,
        showline=True,
        linecolor=SCREENSHOT_CHART_COLORS["band_border"],
        mirror=True,
        row=1,
        col=1,
    )
    fig.update_yaxes(
        title_text="Net values",
        showgrid=True,
        gridcolor=SCREENSHOT_CHART_COLORS["grid"],
        zeroline=False,
        showline=True,
        linecolor=SCREENSHOT_CHART_COLORS["band_border"],
        mirror=True,
        row=2,
        col=1,
    )
    return fig


def build_cot_index_chart(
    df: pd.DataFrame,
    net_column: str = "commercial_net",
    participant_label: str = "Commercials",
    line_color: str = None,
) -> "tuple[go.Figure, pd.Series]":
    """Build a COT Index chart for the given participant column (0-100 scale).

    `net_column` selects which net-position column to index — e.g.
    "commercial_net" for Commercials or "large_spec_net" for Non-Commercials.
    Returns the figure AND the full COT Index series (not just the latest
    value) so callers can compute rate-of-change metrics like the N-week
    COT Movement Index.
    """
    if line_color is None:
        line_color = SERIES_COLORS.get(participant_label, SERIES_COLORS["Commercials"])

    # Calculate COT Index based on min/max in the selected date range
    net_series = df[net_column]
    min_val = net_series.min()
    max_val = net_series.max()
    range_val = max_val - min_val

    if range_val == 0:
        cot_index = pd.Series([50.0] * len(df), index=df.index)
    else:
        cot_index = ((net_series - min_val) / range_val) * 100

    fig = go.Figure()

    # Add the index as a bar chart, colored by zone
    bar_colors = [
        "#16a34a" if v >= 80 else "#dc2626" if v <= 20 else line_color
        for v in cot_index
    ]

    fig.add_trace(go.Bar(
        x=df["report_date"],
        y=cot_index,
        name=f"{participant_label} COT Index",
        marker_color=bar_colors,
        hovertemplate="%{x|%Y-%m-%d}<br>COT Index: %{y:.1f}<extra></extra>"
    ))

    # Add zone reference areas
    fig.add_hrect(y0=80, y1=100, fillcolor="rgba(34, 197, 94, 0.15)", line_width=0)
    fig.add_hrect(y0=0, y1=20, fillcolor="rgba(239, 68, 68, 0.15)", line_width=0)

    # Add reference lines (no annotation text — the y-axis ticks already label 0/20/50/80/100)
    fig.add_hline(y=80, line_dash="dot", line_color="rgba(34, 197, 94, 0.6)", line_width=1)
    fig.add_hline(y=50, line_dash="dash", line_color="rgba(148, 163, 184, 0.8)", line_width=1)
    fig.add_hline(y=20, line_dash="dot", line_color="rgba(239, 68, 68, 0.6)", line_width=1)

    # Add current value annotation
    current_value = cot_index.iloc[-1]
    current_date = df["report_date"].iloc[-1]

    fig.add_annotation(
        x=current_date,
        y=current_value,
        text=f"Current: {current_value:.1f}",
        showarrow=True,
        arrowhead=2,
        arrowsize=1,
        arrowwidth=2,
        arrowcolor=line_color,
        bgcolor="rgba(255,255,255,0.9)",
        bordercolor=line_color,
        borderwidth=1,
        borderpad=4,
    )

    # Add min/max info
    fig.add_annotation(
        x=0.02,
        y=0.98,
        text=f"Range: {min_val:,.0f} to {max_val:,.0f}",
        xref="paper",
        yref="paper",
        showarrow=False,
        bgcolor="rgba(255,255,255,0.8)",
        bordercolor="#111827",
        borderwidth=1,
        borderpad=4,
        font=dict(size=10),
    )

    fig.update_layout(
        title=f"{participant_label} COT Index (Based on Selected Date Range)",
        height=450,
        hovermode="x unified",
        margin=dict(l=20, r=20, t=60, b=20),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        xaxis_title="Report Date",
        yaxis_title="COT Index (0-100)",
        yaxis=dict(range=[0, 100], tickmode="array", tickvals=[0, 20, 50, 80, 100]),
        template="plotly_white"
    )
    fig.update_xaxes(showgrid=True, gridcolor="rgba(148, 163, 184, 0.20)")
    fig.update_yaxes(showgrid=True, gridcolor="rgba(148, 163, 184, 0.20)")

    return fig, cot_index


def calculate_cot_movement_index(cot_index: pd.Series, lookback_weeks: int = 6) -> pd.Series:
    """
    COT Movement Index (Briese rate-of-change): Current COT Index - COT Index
    `lookback_weeks` reports prior. Assumes cot_index is ordered chronologically
    (oldest -> newest) with one row per weekly CFTC report, so shifting by
    `lookback_weeks` rows approximates the standard N-week lookback.
    """
    return cot_index - cot_index.shift(lookback_weeks)


def build_cot_movement_chart(
    df: pd.DataFrame,
    cot_index: pd.Series,
    lookback_weeks: int = 6,
    surge_threshold: float = 40.0,
    participant_label: str = "Commercials",
) -> "tuple[go.Figure, float]":
    """Build the N-week COT Movement Index chart with +/- surge threshold highlighting."""

    movement_index = calculate_cot_movement_index(cot_index, lookback_weeks=lookback_weeks)

    bar_colors = [
        "#16a34a" if pd.notna(v) and v >= surge_threshold
        else "#dc2626" if pd.notna(v) and v <= -surge_threshold
        else "#94a3b8"
        for v in movement_index
    ]

    fig = go.Figure()

    fig.add_trace(go.Bar(
        x=df["report_date"],
        y=movement_index,
        name=f"{lookback_weeks}-Week {participant_label} COT Movement Index",
        marker_color=bar_colors,
        hovertemplate="%{x|%Y-%m-%d}<br>Movement: %{y:.1f}<extra></extra>",
    ))

    fig.add_hline(y=surge_threshold, line_dash="dot", line_color="rgba(34, 197, 94, 0.7)", line_width=1.5,
                  annotation_text=f"+{surge_threshold:.0f} Surge", annotation_position="right")
    fig.add_hline(y=-surge_threshold, line_dash="dot", line_color="rgba(239, 68, 68, 0.7)", line_width=1.5,
                  annotation_text=f"-{surge_threshold:.0f} Surge", annotation_position="right")
    fig.add_hline(y=0, line_color="#111827", line_width=1)

    current_movement = movement_index.iloc[-1] if not movement_index.empty else float("nan")
    current_date = df["report_date"].iloc[-1]

    if pd.notna(current_movement):
        fig.add_annotation(
            x=current_date,
            y=current_movement,
            text=f"Current: {current_movement:+.1f}",
            showarrow=True,
            arrowhead=2,
            arrowcolor="#111827",
            bgcolor="rgba(255,255,255,0.9)",
            bordercolor="#111827",
            borderwidth=1,
            borderpad=4,
        )

    fig.update_layout(
        title=f"{participant_label} {lookback_weeks}-Week COT Movement Index (Rate of Change)",
        height=350,
        hovermode="x unified",
        margin=dict(l=20, r=20, t=60, b=20),
        showlegend=False,
        xaxis_title="Report Date",
        yaxis_title="Movement Index (points)",
        template="plotly_white",
    )
    fig.update_xaxes(showgrid=True, gridcolor="rgba(148, 163, 184, 0.20)")
    fig.update_yaxes(showgrid=True, gridcolor="rgba(148, 163, 184, 0.20)")

    return fig, current_movement


st.title("CFTC COT Dashboard")
st.caption("Professional Institutional-Grade COT Analysis System | Weekly CFTC Commitments of Traders Dashboard")

with st.sidebar:
    st.header("Controls")

    asset_class = st.selectbox("Asset class", list(MARKET_MAP.keys()), index=0)
    contracts = list(MARKET_MAP[asset_class].keys())

    default_contract = "30Y U.S. Treasury Bond" if asset_class == "Rates" else contracts[0]
    contract = st.selectbox("Contract", contracts, index=contracts.index(default_contract))

    today = date.today()

    # --- UPDATED DATE RANGE SECTION ---
    st.markdown("---")
    st.subheader("Date Range")

    # The Lock/Unlock Checkbox
    auto_sync = st.checkbox("🔓 Auto-sync dates with Lookback", value=True, help="When ON, buttons update the calendar. When OFF, you can pick custom dates freely.")

    lookback = st.radio(
        "Lookback Period",
        ["1 Week", "2 Weeks", "6 Months", "1 Year", "2 Years", "3 Years", "4 Years", "5 Years", "10 Years", "Max (Since 1986)"],
        index=3, # Defaults to 1 Year
        horizontal=True
    )

    # Exact day calculations from today
    days_map = {
        "1 Week": 7,
        "2 Weeks": 14,
        "6 Months": 182,
        "1 Year": 365,
        "2 Years": 730,
        "3 Years": 1095,
        "4 Years": 1461,
        "5 Years": 1826,
        "10 Years": 3652,
        "Max (Since 1986)": 100000
    }

    days_to_subtract = days_map[lookback]
    calc_start = max(today - timedelta(days=days_to_subtract), date(1986, 1, 1))

    # If auto-sync is ON, we force the calculated dates.
    # If OFF, we pass the calculated dates as a fallback, but Streamlit will remember your manual clicks.
    start_date, end_date = st.date_input(
        "Select exact dates",
        value=(calc_start, today) if auto_sync else (calc_start, today),
        min_value=date(1986, 1, 1),
        max_value=today,
    )
    # ----------------------------------

    units_mode = st.radio(
        "Display units",
        ["Contracts", "Percent of open interest"],
        index=0,
    )

    st.markdown("---")
    st.subheader("Analysis Panels")

    show_professional = st.checkbox(
        "📊 COT Professional Analysis",
        value=st.session_state["show_professional_analysis"],
        help="Show professional institutional analysis panel above the main chart"
    )
    st.session_state["show_professional_analysis"] = show_professional

    # NEW: COT Tables Toggle
    show_tables = st.checkbox(
        " Show COT Data Tables",
        value=st.session_state["show_cot_tables"],
        help="Show historical COT data tables for Commercials and Non-Commercials"
    )
    st.session_state["show_cot_tables"] = show_tables

    show_conviction = st.checkbox(
        "🎯 Conviction & Clustering",
        value=st.session_state["show_conviction_clustering"],
        help="Show the 1-year rolling conviction and clustering panel based on the video logic."
    )
    st.session_state["show_conviction_clustering"] = show_conviction
    st.caption("This panel now plots both Commercials and Non-Commercials together.")

    if st.button("Toggle commercials-only zone analysis", use_container_width=True):
        st.session_state["show_zone_analysis"] = not st.session_state["show_zone_analysis"]

    # NEW: COT Index Chart Toggle
    show_cot_index = st.checkbox(
        "📈 COT Index Chart (Commercials)",
        value=st.session_state["show_cot_index_chart"],
        help="Show COT Index for Commercials based on selected date range (0-100 scale), plus the 6-week Movement Index (rate of change)"
    )
    st.session_state["show_cot_index_chart"] = show_cot_index

    # NEW: Non-Commercials COT Index Chart Toggle
    show_noncomm_cot_index = st.checkbox(
        "📈 COT Index Chart (Non-Commercials)",
        value=st.session_state["show_noncomm_cot_index_chart"],
        help="Show COT Index for Non-Commercials (Large Specs) based on selected date range (0-100 scale), plus the Movement Index (rate of change)"
    )
    st.session_state["show_noncomm_cot_index_chart"] = show_noncomm_cot_index

    if st.button("Refresh CFTC cache", use_container_width=True):
        st.cache_data.clear()
        st.rerun()


if isinstance(start_date, tuple):
    start_date, end_date = start_date

if start_date > end_date:
    st.error("Start date must be earlier than end date.")
    st.stop()


with st.spinner("Loading CFTC data..."):
    raw_df = load_cftc_range(max(1986, start_date.year - 1), end_date.year)

market_patterns = MARKET_MAP[asset_class][contract]
market_df = filter_market(raw_df, market_patterns)
market_df = market_df[
    (market_df["report_date"].dt.date >= start_date) & (market_df["report_date"].dt.date <= end_date)
].copy()

if market_df.empty:
    st.warning("No CFTC rows matched the selected contract and date range. Try a wider range or another contract.")
    st.stop()

latest_row = market_df.iloc[-1]
previous_date = latest_row["report_date"].date() + timedelta(days=3)
next_report_date = latest_row["report_date"].date() + timedelta(days=10)

metric_cols = st.columns(4)
metric_cols[0].metric("Latest report date", latest_row["report_date"].strftime("%Y-%m-%d"), help="COT reports are based on Tuesday positions and are generally released on Friday.")
metric_cols[1].metric("Commercial net", format_signed_number(latest_row["commercial_net"]), delta=format_signed_number(latest_delta(market_df["commercial_net"])))
metric_cols[2].metric("Large spec net", format_signed_number(latest_row["large_spec_net"]), delta=format_signed_number(latest_delta(market_df["large_spec_net"])))
metric_cols[3].metric("Small spec net", format_signed_number(latest_row["small_spec_net"]), delta=format_signed_number(latest_delta(market_df["small_spec_net"])))

sub_cols = st.columns(4)
sub_cols[0].metric("Commercial net % OI", format_signed_percent(latest_row["commercial_net_pct_oi"]))
sub_cols[1].metric("Open interest", format_signed_number(latest_row["Open Interest (All)"]))
sub_cols[2].metric("Open interest % change", format_signed_percent(latest_pct_change(market_df["Open Interest (All)"])))
sub_cols[3].metric("Approx. next report", next_report_date.strftime("%Y-%m-%d"))


# ==========================================
# PROFESSIONAL COT ANALYSIS PANEL (CONDITIONAL)
# ==========================================
if st.session_state["show_professional_analysis"]:
    comm_idx = calculate_cot_index(market_df["commercial_net"])
    large_idx = calculate_cot_index(market_df["large_spec_net"])
    small_idx = calculate_cot_index(market_df["small_spec_net"])
    oi_idx = calculate_cot_index(market_df["Open Interest (All)"])

    comm_zone, comm_interp, comm_score = get_commercials_interpretation(comm_idx)
    large_zone, large_interp, large_score = get_large_specs_interpretation(large_idx)
    small_zone, small_interp, small_score = get_small_specs_interpretation(small_idx)
    oi_zone, oi_interp, oi_confidence = get_oi_interpretation(oi_idx)

    weighted_score = calculate_weighted_score(comm_score, large_score, small_score, oi_confidence)
    bullish_strength, bearish_strength = calculate_strength_percentages(weighted_score)
    overall_signal = get_overall_signal(bullish_strength, bearish_strength)
    confidence_label, confidence_pct = calculate_confidence(comm_idx, large_idx, oi_idx)

    st.markdown("---")
    st.subheader("📊 Professional COT Analysis")

    if "BULLISH" in overall_signal:
        signal_color = "success"
    elif "BEARISH" in overall_signal:
        signal_color = "error"
    else:
        signal_color = "info"

    analysis_display = f"""
==========================================

**Lookback Period:** {lookback}  
**Report Date:** {latest_row['report_date'].strftime('%Y-%m-%d')}

==========================================

**Commercials Index:** {comm_idx:.1f}%  
Zone: {comm_zone}  
Interpretation: {comm_interp}  
Signal: {'Strong Bullish' if comm_score == 2 else 'Bullish' if comm_score == 1 else 'Neutral' if comm_score == 0 else 'Bearish' if comm_score == -1 else 'Strong Bearish'}

**Large Specs Index:** {large_idx:.1f}%  
Zone: {large_zone}  
Interpretation: {large_interp}  
Signal: {'Bearish Reversal Risk' if large_score == -2 else 'Bearish Trend' if large_score == -1 else 'Neutral' if large_score == 0 else 'Bullish Trend' if large_score == 1 else 'Bullish Reversal Risk'}

**Small Specs Index:** {small_idx:.1f}%  
Zone: {small_zone}  
Interpretation: {small_interp}

**Open Interest Index:** {oi_idx:.1f}%  
Zone: {oi_zone}  
Conviction: {oi_interp}

==========================================

**Bearish Strength:** {bearish_strength:.0f}%

**Bullish Strength:** {bullish_strength:.0f}%

**Confidence:** {confidence_pct:.0f}% ({confidence_label})

==========================================

**Overall Signal:**  
**{overall_signal}**

==========================================
"""

    if signal_color == "success":
        st.success(analysis_display)
    elif signal_color == "error":
        st.error(analysis_display)
    else:
        st.info(analysis_display)

    st.markdown("---")
# ==========================================


# ==========================================
# COT DATA TABLES (CONDITIONAL)
# ==========================================
if st.session_state["show_cot_tables"]:
    st.markdown("---")
    st.subheader("📋 Historical COT Data Tables")

    # Get the raw filtered data before aggregation
    raw_filtered = raw_df.copy()
    mask = pd.Series(False, index=raw_filtered.index)
    for pattern in market_patterns:
        mask |= raw_filtered["market_name"].str.contains(pattern, regex=True, na=False)
    raw_filtered = raw_filtered.loc[mask]

    # Aggregate by date in chronological order so w/w and 4w are calculated correctly
    table_df = (
        raw_filtered.groupby("report_date", as_index=False)
        .agg({
            "Commercial Positions-Long (All)": "sum",
            "Commercial Positions-Short (All)": "sum",
            "Noncommercial Positions-Long (All)": "sum",
            "Noncommercial Positions-Short (All)": "sum",
            "Open Interest (All)": "sum",
        })
        .sort_values("report_date")
        .reset_index(drop=True)
    )

    # Calculate net positions
    table_df["Commercial Net"] = table_df["Commercial Positions-Long (All)"] - table_df["Commercial Positions-Short (All)"]
    table_df["Noncommercial Net"] = table_df["Noncommercial Positions-Long (All)"] - table_df["Noncommercial Positions-Short (All)"]

    # --- NEW: Calculate week-over-week change for Long and Short ---
    table_df["Comm Long w/w"] = table_df["Commercial Positions-Long (All)"].diff()
    table_df["Comm Short w/w"] = table_df["Commercial Positions-Short (All)"].diff()
    table_df["Noncomm Long w/w"] = table_df["Noncommercial Positions-Long (All)"].diff()
    table_df["Noncomm Short w/w"] = table_df["Noncommercial Positions-Short (All)"].diff()

    # Calculate week-over-week and 4-week change for Net
    table_df["Comm Net w/w"] = table_df["Commercial Net"].diff()
    table_df["Noncomm Net w/w"] = table_df["Noncommercial Net"].diff()
    table_df["Comm Net 4w"] = table_df["Commercial Net"].diff(4)
    table_df["Noncomm Net 4w"] = table_df["Noncommercial Net"].diff(4)

    # Show last 10 weeks, newest first
    table_df = table_df.sort_values("report_date", ascending=False).head(10)

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("### 📊 Commercials (Smart Money)")
        # --- NEW: Added "Comm Long w/w" and "Comm Short w/w" to the selection ---
        comm_table = table_df[["report_date", "Commercial Positions-Long (All)", "Commercial Positions-Short (All)", "Comm Long w/w", "Comm Short w/w", "Commercial Net", "Comm Net w/w", "Comm Net 4w", "Open Interest (All)"]].copy()
        comm_table.columns = ["Date", "Long", "Short", "Long w/w", "Short w/w", "Net", "Net w/w", "Net 4w", "Open Int."]
        comm_table["Date"] = comm_table["Date"].dt.strftime("%d-%b")

        # Style the table
        def highlight_net(val):
            if pd.isna(val):
                return ''
            if val < 0:
                return 'color: red; font-weight: bold'
            elif val > 0:
                return 'color: green; font-weight: bold'
            return ''

        st.dataframe(
            comm_table.style.format({
                "Long": "{:,.0f}",
                "Short": "{:,.0f}",
                "Long w/w": "{:,.0f}",
                "Short w/w": "{:,.0f}",
                "Net": "{:,.0f}",
                "Net w/w": "{:,.0f}",
                "Net 4w": "{:,.0f}",
                "Open Int.": "{:,.0f}"
            # --- NEW: Added "Long w/w" and "Short w/w" to the color mapping subset ---
            }).map(highlight_net, subset=["Long w/w", "Short w/w", "Net", "Net w/w", "Net 4w"]),
            use_container_width=True,
            hide_index=True
        )

    with col2:
        st.markdown("### 📊 Non-Commercials (Large Specs)")
        # --- NEW: Added "Noncomm Long w/w" and "Noncomm Short w/w" to the selection ---
        noncomm_table = table_df[["report_date", "Noncommercial Positions-Long (All)", "Noncommercial Positions-Short (All)", "Noncomm Long w/w", "Noncomm Short w/w", "Noncommercial Net", "Noncomm Net w/w", "Noncomm Net 4w", "Open Interest (All)"]].copy()
        noncomm_table.columns = ["Date", "Long", "Short", "Long w/w", "Short w/w", "Net", "Net w/w", "Net 4w", "Open Int."]
        noncomm_table["Date"] = noncomm_table["Date"].dt.strftime("%d-%b")

        st.dataframe(
            noncomm_table.style.format({
                "Long": "{:,.0f}",
                "Short": "{:,.0f}",
                "Long w/w": "{:,.0f}",
                "Short w/w": "{:,.0f}",
                "Net": "{:,.0f}",
                "Net w/w": "{:,.0f}",
                "Net 4w": "{:,.0f}",
                "Open Int.": "{:,.0f}"
            # --- NEW: Added "Long w/w" and "Short w/w" to the color mapping subset ---
            }).map(highlight_net, subset=["Long w/w", "Short w/w", "Net", "Net w/w", "Net 4w"]),
            use_container_width=True,
            hide_index=True
        )

    st.markdown("---")
# ==========================================


main_chart_title = f"{contract} net positions"
st.plotly_chart(build_net_chart(market_df, units_mode=units_mode, title=main_chart_title), use_container_width=True)

if st.session_state["show_conviction_clustering"]:
    conviction_dfs = {}
    for participant_label in ["Commercials", "Large Specs"]:
        conviction_df = build_conviction_clustering_df(
            raw_df=raw_df,
            patterns=market_patterns,
            participant_label=participant_label,
            start_date=start_date,
            end_date=end_date,
        )
        if not conviction_df.empty:
            conviction_dfs[participant_label] = conviction_df

    st.markdown("---")
    st.subheader(" Conviction and Clustering")

    if not conviction_dfs:
        st.info("No conviction and clustering data is available for the selected contract and date range.")
    else:
        summary_cols = st.columns(4)
        commercials_latest = conviction_dfs["Commercials"].iloc[-1] if "Commercials" in conviction_dfs else None
        noncommercials_latest = conviction_dfs["Large Specs"].iloc[-1] if "Large Specs" in conviction_dfs else None

        summary_cols[0].metric(
            "Commercials Composite",
            f"{commercials_latest['joint_index']:.1f}" if commercials_latest is not None else "n/a",
        )
        summary_cols[1].metric(
            "Commercials State",
            get_conviction_state_label(commercials_latest) if commercials_latest is not None else "n/a",
        )
        summary_cols[2].metric(
            "Non-Commercials Composite",
            f"{noncommercials_latest['joint_index']:.1f}" if noncommercials_latest is not None else "n/a",
        )
        summary_cols[3].metric(
            "Non-Commercials State",
            get_conviction_state_label(noncommercials_latest) if noncommercials_latest is not None else "n/a",
        )

        st.caption(
            "The top panel now overlays both Commercials and Non-Commercials on the same zone chart. Solid lines are composite indices. In the lower panel, solid lines are net conviction and dotted lines are net clustering."
        )
        st.plotly_chart(
            build_conviction_clustering_chart(conviction_dfs),
            use_container_width=True,
        )

        with st.expander("How this panel works"):
            st.markdown(
                """
                - `Conviction` is each participant's net position share of total open interest: long % of open interest minus short % of open interest.
                - `Clustering` is each participant's net trader share relative to the market total: long traders % of total traders minus short traders % of total traders.
                - Both net series are converted into a **1-year rolling index** from `0` to `100`.
                - The top panel shows both `Commercials` and `Non-Commercials` together on the same screenshot-style zone chart.
                - For each participant, the top line is the midpoint of that participant's conviction index and clustering index.
                - When both indices for a participant are at or above `51`, that participant is in a positive regime.
                - When both indices for a participant are at or below `49`, that participant is in a negative regime.
                - When both indices for a participant are above `95` or below `5`, that participant is at an extreme.
                - In the lower panel, solid lines are net conviction and dotted lines are net clustering for each participant.
                """
            )

if st.session_state["show_zone_analysis"]:
    zone_fig, zone_levels = build_zone_chart(market_df)
    st.plotly_chart(zone_fig, use_container_width=True)

    zone_parts = []
    if zone_levels["positive_high"] is not None:
        zone_parts.append(f"Above zero: high {zone_levels['positive_high']:,.0f}, green zone down to {zone_levels['positive_mid']:,.0f}, red zone down to {zone_levels['positive_low']:,.0f}")
    if zone_levels["negative_low"] is not None:
        zone_parts.append(f"Below zero: high {zone_levels['negative_high']:,.0f}, green zone down to {zone_levels['negative_mid']:,.0f}, red zone down to {zone_levels['negative_low']:,.0f}")
    if zone_parts:
        st.info("Zone structure is always shown on both sides of zero. " + " | ".join(zone_parts))

# NEW: COT Index Chart + 6-Week Movement Index Display
if st.session_state["show_cot_index_chart"]:
    st.markdown("---")
    st.subheader("📈 Commercials COT Index Chart")

    cot_index_fig, cot_index_series = build_cot_index_chart(
        market_df, net_column="commercial_net", participant_label="Commercials"
    )
    st.plotly_chart(cot_index_fig, use_container_width=True)

    # Add interpretation
    current_index = cot_index_series.iloc[-1]
    zone = get_zone(current_index)
    interpretation = get_commercials_interpretation(current_index)[1]

    st.caption(
        f"**Current Index:** {current_index:.1f} | **Zone:** {zone} | **Signal:** {interpretation}<br>"
        f"The COT Index measures where current commercial positioning sits relative to the min/max range "
        f"of your **selected date period**. Values above 80 suggest commercials are extremely long (bullish), "
        f"while values below 20 suggest commercials are extremely short (bearish)."
    )

    # --- 6-Week COT Movement Index (rate of change) ---
    st.markdown("#### 🔄 Movement Index (Rate of Change)")

    comm_lookback_weeks = st.slider(
        "Movement lookback (weeks)", min_value=2, max_value=12, value=6, step=1,
        help="Briese's standard is 6 weeks. The Movement Index = current COT Index minus the COT Index this many weeks ago.",
        key="comm_movement_lookback",
    )

    movement_fig, current_movement = build_cot_movement_chart(
        market_df, cot_index_series, lookback_weeks=comm_lookback_weeks, surge_threshold=40.0,
        participant_label="Commercials",
    )
    st.plotly_chart(movement_fig, use_container_width=True)

    if pd.notna(current_movement):
        if current_movement >= 40:
            st.success(
                f"🚀 **+40 Surge Rule triggered** — Movement Index is {current_movement:+.1f}. "
                f"Commercials have shifted sharply more bullish over the last {comm_lookback_weeks} weeks. "
                f"This often marks the resumption of an uptrend after a correction."
            )
        elif current_movement <= -40:
            st.error(
                f"⚠️ **-40 Surge Rule triggered** — Movement Index is {current_movement:+.1f}. "
                f"Commercials have shifted sharply more bearish over the last {comm_lookback_weeks} weeks. "
                f"Watch for a potential trend reversal or reaction high."
            )
        else:
            st.caption(f"Movement Index: {current_movement:+.1f} — no surge signal (threshold is ±40).")
    else:
        st.caption("Not enough history in the selected range to compute the movement index yet.")

# NEW: Non-Commercials (Large Specs) COT Index Chart + Movement Index Display
if st.session_state["show_noncomm_cot_index_chart"]:
    st.markdown("---")
    st.subheader("📈 Non-Commercials COT Index Chart")

    noncomm_cot_index_fig, noncomm_cot_index_series = build_cot_index_chart(
        market_df, net_column="large_spec_net", participant_label="Non-Commercials"
    )
    st.plotly_chart(noncomm_cot_index_fig, use_container_width=True)

    # Add interpretation
    noncomm_current_index = noncomm_cot_index_series.iloc[-1]
    noncomm_zone = get_zone(noncomm_current_index)
    noncomm_interpretation = get_large_specs_interpretation(noncomm_current_index)[1]

    st.caption(
        f"**Current Index:** {noncomm_current_index:.1f} | **Zone:** {noncomm_zone} | **Signal:** {noncomm_interpretation}<br>"
        f"The COT Index measures where current Non-Commercial (large speculator) positioning sits relative to the "
        f"min/max range of your **selected date period**. Values above 80 suggest large specs are extremely long "
        f"(often a crowded, overbought trade), while values below 20 suggest they are extremely short (crowded, oversold)."
    )

    # --- Movement Index (rate of change) for Non-Commercials ---
    st.markdown("#### 🔄 Movement Index (Rate of Change)")

    noncomm_lookback_weeks = st.slider(
        "Movement lookback (weeks)", min_value=2, max_value=12, value=6, step=1,
        help="Briese's standard is 6 weeks. The Movement Index = current COT Index minus the COT Index this many weeks ago.",
        key="noncomm_movement_lookback",
    )

    noncomm_movement_fig, noncomm_current_movement = build_cot_movement_chart(
        market_df, noncomm_cot_index_series, lookback_weeks=noncomm_lookback_weeks, surge_threshold=40.0,
        participant_label="Non-Commercials",
    )
    st.plotly_chart(noncomm_movement_fig, use_container_width=True)

    if pd.notna(noncomm_current_movement):
        if noncomm_current_movement >= 40:
            st.success(
                f"🚀 **+40 Surge Rule triggered** — Movement Index is {noncomm_current_movement:+.1f}. "
                f"Non-Commercials have shifted sharply more bullish over the last {noncomm_lookback_weeks} weeks."
            )
        elif noncomm_current_movement <= -40:
            st.error(
                f"⚠️ **-40 Surge Rule triggered** — Movement Index is {noncomm_current_movement:+.1f}. "
                f"Non-Commercials have shifted sharply more bearish over the last {noncomm_lookback_weeks} weeks."
            )
        else:
            st.caption(f"Movement Index: {noncomm_current_movement:+.1f} — no surge signal (threshold is ±40).")
    else:
        st.caption("Not enough history in the selected range to compute the movement index yet.")


download_df = market_df[
    [
        "report_date", "Open Interest (All)", "commercial_net", "large_spec_net", "small_spec_net",
        "commercial_net_pct_oi", "large_spec_net_pct_oi", "small_spec_net_pct_oi",
    ]
].copy()
download_df.columns = [
    "report_date", "open_interest", "commercial_net", "large_spec_net", "small_spec_net",
    "commercial_net_pct_oi", "large_spec_net_pct_oi", "small_spec_net_pct_oi",
]

st.download_button(
    "Download filtered CSV",
    data=download_df.to_csv(index=False).encode("utf-8"),
    file_name=f"cftc_cot_{contract.lower().replace(' ', '_').replace('.', '').replace('/', '_')}.csv",
    mime="text/csv",
    use_container_width=True,
)

with st.expander("Professional COT Analysis Methodology"):
    st.markdown(
        """
        ### COT Index Calculation
        - Formula: `(Current Value - Min Value) / (Max Value - Min Value) × 100`
        - Calculated separately for Commercials, Large Specs, Small Specs, and Open Interest
        - Index automatically adjusts to the selected lookback period

        ### Index Zones
        - **0-20%**: Extreme Low
        - **20-40%**: Low
        - **40-60%**: Neutral
        - **60-80%**: High
        - **80-100%**: Extreme High

        ### Professional Interpretation

        **Commercials (Smart Money / Hedgers) - 50% Weight**
        - **80-100%**: Extremely Long → **Strong Bullish Signal**
        - **60-80%**: Net Long → **Bullish Bias**
        - **40-60%**: Neutral
        - **20-40%**: Net Short → **Bearish Bias**
        - **0-20%**: Extremely Short → **Strong Bearish Signal**

        **Large Specs (Trend Followers / Funds) - 35% Weight**
        - **80-100%**: Extremely Long → **Overbought / Bearish Reversal Risk**
        - **60-80%**: Bullish Trend
        - **40-60%**: Neutral
        - **20-40%**: Bearish Trend
        - **0-20%**: Extremely Short → **Oversold / Bullish Reversal Risk**

        **Small Specs - 5% Weight**
        - Same interpretation as Large Specs but much lower impact on final signal

        **Open Interest - 10% Weight (Confidence Only)**
        - **80-100%**: Extreme Participation → **Very High Conviction**
        - **60-80%**: High Participation → **High Conviction**
        - **40-60%**: Normal Participation → **Normal Conviction**
        - **20-40%**: Low Participation → **Low Conviction**
        - **0-20%**: Very Low Participation → **Very Low Conviction**

        ### Weighted Scoring System
        - Commercials: +2 (80-100), +1 (60-80), 0 (40-60), -1 (20-40), -2 (0-20)
        - Large Specs: -2 (80-100), -1 (60-80), 0 (40-60), +1 (20-40), +2 (0-20)
        - Small Specs: Same as Large Specs
        - Open Interest: +1 (80-100), +0.5 (60-80), 0 (40-60), -0.5 (20-40), -1 (0-20)

        **Weighted Score** = (Comm × 0.50) + (Large × 0.35) + (Small × 0.05) + (OI × 0.10)

        ### Bullish/Bearish Strength Conversion
        - Weighted score ranges from -2 (max bearish) to +2 (max bullish)
        - Converted to percentages: Bullish Strength % + Bearish Strength % = 100%

        ### Overall Signal Thresholds
        - **Bullish Strength ≥ 80%**: STRONG BULLISH REVERSAL IMMINENT
        - **Bullish Strength 60-79%**: BULLISH WARNING
        - **Bearish Strength ≥ 80%**: STRONG BEARISH REVERSAL IMMINENT
        - **Bearish Strength 60-79%**: BEARISH WARNING
        - **Otherwise**: NEUTRAL / MIXED

        ### Confidence Calculation
        Based on three factors (converted to percentage):
        1. **Open Interest Level** (0-2 points)
        2. **Distance from Extremes** (0-2 points) - Higher when both Commercials and Large Specs are at extremes
        3. **Agreement/Divergence** (0-2 points) - Higher when Commercials and Large Specs point in opposite directions

        **Confidence Levels:**
        - **83%+**: Very High
        - **58-82%**: High
        - **33-57%**: Medium
        - **<33%**: Low
        """
    )