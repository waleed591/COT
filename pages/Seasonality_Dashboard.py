import os
import pickle
from collections import OrderedDict
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf


CACHE_DIR = Path(__file__).with_name("data_cache")
CACHE_DIR.mkdir(exist_ok=True)

REFERENCE_YEAR = 2001
CALENDAR_INDEX = pd.date_range(f"{REFERENCE_YEAR}-01-01", f"{REFERENCE_YEAR}-12-31", freq="D")
MONTH_STARTS = pd.date_range(f"{REFERENCE_YEAR}-01-01", f"{REFERENCE_YEAR}-12-01", freq="MS")
MONTH_MIDS = [d + pd.Timedelta(days=max(d.days_in_month // 2 - 1, 0)) for d in MONTH_STARTS]
MONTH_LABEL_DATES = [d.strftime("%Y-%m-%d") for d in MONTH_MIDS]
MONTH_NAMES = [d.strftime("%b") for d in MONTH_STARTS]
DAY_LABELS = [d.strftime("%b %d") for d in CALENDAR_INDEX]


def fetch_data(ticker, start_date, end_date):
    cache_file = CACHE_DIR / f"{ticker}_{start_date}_{end_date}.pkl"
    if cache_file.exists():
        with open(cache_file, "rb") as f:
            return pickle.load(f)

    data = yf.download(ticker, start=start_date, end=end_date, progress=False, auto_adjust=False)
    if data.empty:
        return pd.DataFrame()

    with open(cache_file, "wb") as f:
        pickle.dump(data, f)
    return data


def get_field_series(df, field):
    if df.empty or field not in df.columns:
        return pd.Series(dtype=float)
    series = df[field]
    if isinstance(series, pd.DataFrame):
        series = series.iloc[:, 0]
    return pd.to_numeric(series, errors="coerce").dropna()


def get_close_series(df):
    return get_field_series(df, "Close")


def compute_average_price(df):
    open_vals = get_field_series(df, "Open")
    high_vals = get_field_series(df, "High")
    low_vals = get_field_series(df, "Low")
    close_vals = get_field_series(df, "Close")
    if open_vals.empty or high_vals.empty or low_vals.empty or close_vals.empty:
        return pd.Series(dtype=float)
    avg_price = (open_vals + high_vals + low_vals + close_vals) / 4.0
    return avg_price.dropna()


def get_full_years(start_date, end_date):
    start_ts = pd.Timestamp(start_date)
    end_ts = pd.Timestamp(end_date)
    years = []
    for year in range(start_ts.year, end_ts.year + 1):
        year_start = pd.Timestamp(year=year, month=1, day=1)
        year_end = pd.Timestamp(year=year, month=12, day=31)
        if start_ts <= year_start and end_ts >= year_end:
            years.append(year)
    return years


def build_daily_seasonality_curve(price_series, start_date, end_date):
    if price_series.empty:
        return pd.Series(dtype=float), pd.DataFrame()

    price_series = price_series.sort_index().dropna()
    full_years = get_full_years(start_date, end_date)
    candidate_years = full_years or sorted(price_series.index.year.unique())

    yearly_curves = {}
    for year in candidate_years:
        yearly = price_series[price_series.index.year == year]
        if len(yearly) < 20:
            continue

        full_index = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
        daily = yearly.reindex(full_index).ffill().bfill()
        daily = daily[~((daily.index.month == 2) & (daily.index.day == 29))]
        if daily.empty or daily.iloc[0] == 0:
            continue

        normalized = daily / daily.iloc[0] - 1.0
        yearly_curves[year] = normalized.to_numpy()

    if not yearly_curves:
        return pd.Series(dtype=float), pd.DataFrame()

    panel = pd.DataFrame.from_dict(yearly_curves, orient="index", columns=CALENDAR_INDEX)
    average_curve = panel.mean(axis=0, skipna=True)
    average_curve.index = CALENDAR_INDEX
    return average_curve, panel


def build_lookback_comparison_curves(price_series, end_date, lookbacks=(15, 10, 5)):
    curves = OrderedDict()
    end_ts = pd.Timestamp(end_date)
    for years in lookbacks:
        lookback_start = (end_ts - pd.DateOffset(years=years)).date()
        curve, panel = build_daily_seasonality_curve(price_series, lookback_start, end_ts.date())
        if not curve.empty:
            curves[f"{years}Y"] = {"curve": curve, "years_used": len(panel.index)}
    return curves


def get_quarterly_returns(df):
    close_series = get_close_series(df)
    if close_series.empty:
        return pd.Series(dtype=float)
    quarterly_prices = close_series.resample("QE-DEC").last()
    quarterly_returns = quarterly_prices.pct_change().dropna() * 100
    return quarterly_returns


def calculate_quarterly_returns_for_asset(df):
    q_returns = get_quarterly_returns(df)
    if q_returns.empty:
        return pd.DataFrame(), pd.DataFrame()

    quarterly_df = pd.DataFrame(
        {
            "return": q_returns,
            "year": q_returns.index.year,
            "quarter": q_returns.index.quarter,
        }
    )

    quarterly_avg = (
        quarterly_df.groupby("quarter")["return"]
        .agg(["mean", "std", "count"])
        .reset_index()
        .rename(
            columns={
                "quarter": "Quarter",
                "mean": "Avg Return (%)",
                "std": "Std Dev (%)",
                "count": "Count",
            }
        )
    )

    quarterly_df["quarter_label"] = quarterly_df["quarter"].map(lambda q: f"Q{q}")
    matrix = quarterly_df.pivot(index="year", columns="quarter_label", values="return")
    matrix = matrix.reindex(columns=["Q1", "Q2", "Q3", "Q4"])
    return quarterly_avg, matrix


def add_seasonality_styling(fig, title_text, footer_text):
    for month_start in MONTH_STARTS:
        fig.add_vline(
            x=month_start,
            line_color="rgba(0, 0, 0, 0.55)",
            line_width=1,
            line_dash="dot",
        )

    fig.add_hline(y=0, line_color="black", line_width=1.2)

    fig.update_layout(
        height=520,
        margin=dict(l=50, r=20, t=36, b=40),
        plot_bgcolor="#e8e8e8",
        paper_bgcolor="#e8e8e8",
        hovermode="x unified",
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1,
            bgcolor="rgba(255,255,255,0.65)",
        ),
        xaxis=dict(
            title="",
            tickmode="array",
            tickvals=MONTH_LABEL_DATES,
            ticktext=MONTH_NAMES,
            type="date",
            tickangle=0,
            tickfont=dict(size=13, color="black"),
            showgrid=False,
            zeroline=False,
            range=[CALENDAR_INDEX.min(), CALENDAR_INDEX.max()],
        ),
        yaxis=dict(
            title="",
            tickformat=".1%",
            gridcolor="rgba(0, 0, 0, 0.30)",
            zeroline=False,
        ),
    )

    fig.add_annotation(
        x=0.05,
        y=0.98,
        xref="paper",
        yref="paper",
        text=title_text,
        showarrow=False,
        align="left",
        font=dict(size=18, color="black"),
        bgcolor="rgba(255,255,255,0.92)",
        bordercolor="black",
        borderwidth=1,
        borderpad=6,
    )

    fig.add_annotation(
        x=0.01,
        y=0.0,
        xref="paper",
        yref="paper",
        text=footer_text,
        showarrow=False,
        xanchor="left",
        yanchor="bottom",
        font=dict(size=10, color="black"),
    )


def plot_daily_seasonality(main_name, main_curve, overlay_curves, years_used, end_date):
    if main_curve.empty:
        return None

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=main_curve.index,
            y=main_curve.values,
            mode="lines",
            name=main_name,
            line=dict(color="#4b74c9", width=2.2),
            customdata=DAY_LABELS,
            hovertemplate="%{customdata}<br>%{y:.2%}<extra>%{fullData.name}</extra>",
        )
    )

    overlay_colors = ["#d64b4b", "#2e8b57", "#8a56cc", "#d98324"]
    for idx, (name, curve) in enumerate(overlay_curves.items()):
        if curve.empty:
            continue
        fig.add_trace(
            go.Scatter(
                x=curve.index,
                y=curve.values,
                mode="lines",
                name=name,
                line=dict(color=overlay_colors[idx % len(overlay_colors)], width=2, dash="dash"),
                customdata=DAY_LABELS,
                hovertemplate="%{customdata}<br>%{y:.2%}<extra>%{fullData.name}</extra>",
            )
        )

    footer = f"Timeframe: {years_used} year(s) ending {pd.Timestamp(end_date):%m/%d/%Y}"
    add_seasonality_styling(fig, f"{main_name} Seasonality", footer)
    return fig


def plot_lookback_comparison(asset_name, lookback_curves, end_date):
    if not lookback_curves:
        return None

    fig = go.Figure()
    colors = {"15Y": "#4b74c9", "10Y": "#2e8b57", "5Y": "#d64b4b"}

    for label, payload in lookback_curves.items():
        curve = payload["curve"]
        years_used = payload["years_used"]
        fig.add_trace(
            go.Scatter(
                x=curve.index,
                y=curve.values,
                mode="lines",
                name=f"{label} avg ({years_used} yrs)",
                line=dict(color=colors.get(label, "#666666"), width=2.3),
                customdata=DAY_LABELS,
                hovertemplate="%{customdata}<br>%{y:.2%}<extra>%{fullData.name}</extra>",
            )
        )

    footer = f"Comparison window ending {pd.Timestamp(end_date):%m/%d/%Y}"
    add_seasonality_styling(fig, f"{asset_name} Seasonality: 15Y vs 10Y vs 5Y", footer)
    return fig


def plot_quarterly_bar(quarterly_avg, asset_name):
    if quarterly_avg.empty:
        return None

    quarters = [f"Q{int(q)}" for q in quarterly_avg["Quarter"]]
    returns = quarterly_avg["Avg Return (%)"]
    colors = ["#2e8b57" if r >= 0 else "#d64b4b" for r in returns]

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=quarters,
            y=returns,
            marker_color=colors,
            text=[f"{r:.2f}%" for r in returns],
            textposition="outside",
        )
    )
    fig.update_layout(
        title=f"{asset_name}: Average Quarterly Return",
        xaxis_title="Quarter",
        yaxis_title="Return (%)",
        height=430,
        template="plotly_white",
    )
    return fig


def plot_quarterly_heatmap(matrix, asset_name):
    if matrix.empty:
        return None

    fig = px.imshow(
        matrix.values,
        x=matrix.columns,
        y=matrix.index.astype(str),
        labels=dict(x="Quarter", y="Year", color="Return (%)"),
        title=f"{asset_name}: Quarterly Returns Heatmap",
        color_continuous_scale="RdYlGn",
        aspect="auto",
        text_auto=".1f",
    )
    fig.update_layout(height=430)
    return fig


def plot_quarterly_trend(matrix, asset_name):
    if matrix.empty:
        return None

    fig = go.Figure()
    colors = {"Q1": "#4b74c9", "Q2": "#2e8b57", "Q3": "#d98324", "Q4": "#b14fd6"}
    for quarter in matrix.columns:
        fig.add_trace(
            go.Scatter(
                x=matrix.index,
                y=matrix[quarter],
                mode="lines+markers",
                name=quarter,
                line=dict(width=2, color=colors.get(quarter, "#666666")),
            )
        )

    fig.update_layout(
        title=f"{asset_name}: Quarterly Performance Over Time",
        xaxis_title="Year",
        yaxis_title="Return (%)",
        height=430,
        template="plotly_white",
    )
    return fig


def plot_rolling_correlation(q_returns_main, q_returns_dxy, window_quarters, main_name):
    common_idx = q_returns_main.index.intersection(q_returns_dxy.index)
    if len(common_idx) < window_quarters:
        return None

    s1 = q_returns_main.loc[common_idx]
    s2 = q_returns_dxy.loc[common_idx]
    rolling_corr = s1.rolling(window=window_quarters).corr(s2).dropna()
    if rolling_corr.empty:
        return None

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=rolling_corr.index,
            y=rolling_corr.values,
            mode="lines+markers",
            name=f"{window_quarters}-quarter rolling correlation",
            line=dict(color="#4b74c9", width=2),
        )
    )
    fig.add_hline(y=0, line_dash="dash", line_color="gray")
    fig.add_hline(y=0.5, line_dash="dot", line_color="green")
    fig.add_hline(y=-0.5, line_dash="dot", line_color="red")
    fig.update_layout(
        title=f"{main_name} vs DXY: Rolling Correlation",
        xaxis_title="Quarter End",
        yaxis_title="Correlation",
        height=430,
        template="plotly_white",
    )
    return fig


def get_instruments():
    return OrderedDict(
        {
            "EUR/USD": "EURUSD=X",
            "GBP/USD": "GBPUSD=X",
            "USD/JPY": "JPY=X",
            "AUD/USD": "AUDUSD=X",
            "USD/CAD": "USDCAD=X",
            "USD/CHF": "USDCHF=X",
            "NZD/USD": "NZDUSD=X",
            "DXY (US Dollar Index)": "DX-Y.NYB",
            "Gold (GLD)": "GLD",
            "Silver (SLV)": "SLV",
            "Crude Oil (USO)": "USO",
            "Natural Gas (UNG)": "UNG",
            "Copper (CPER)": "CPER",
            "Agriculture (DBA)": "DBA",
            "Broad Commodities (DBC)": "DBC",
            "5-Year Treasury Yield (^FVX)": "^FVX",
            "10-Year Treasury Yield (^TNX)": "^TNX",
            "30-Year Treasury Yield (^TYX)": "^TYX",
        }
    )


def get_overlay_options():
    return OrderedDict(
        {
            "DXY": "DX-Y.NYB",
            "5Y": "^FVX",
            "10Y": "^TNX",
            "30Y": "^TYX",
        }
    )


def render_asset_section(asset_name, df_main, start_date, end_date, overlay_labels, overlay_options, data_map, show_heatmap, show_trend, show_correlation, corr_window):
    st.markdown("---")
    st.subheader(asset_name)

    average_price = compute_average_price(df_main)
    main_curve, seasonality_panel = build_daily_seasonality_curve(average_price, start_date, end_date)
    if main_curve.empty:
        st.warning(f"{asset_name}: not enough data to build the daily seasonality chart.")
        return

    overlay_curves = {}
    main_ticker = get_instruments()[asset_name]
    for label in overlay_labels:
        overlay_ticker = overlay_options[label]
        if overlay_ticker == main_ticker:
            continue
        overlay_df = data_map.get(overlay_ticker, pd.DataFrame())
        overlay_avg = compute_average_price(overlay_df)
        overlay_curve, _ = build_daily_seasonality_curve(overlay_avg, start_date, end_date)
        if not overlay_curve.empty:
            overlay_curves[label] = overlay_curve

    fig_daily = plot_daily_seasonality(
        asset_name,
        main_curve,
        overlay_curves,
        years_used=len(seasonality_panel.index),
        end_date=end_date,
    )
    if fig_daily:
        st.plotly_chart(fig_daily, use_container_width=True)

    lookback_curves = build_lookback_comparison_curves(average_price, end_date=end_date, lookbacks=(15, 10, 5))
    if lookback_curves:
        st.markdown("**Seasonality comparison: 15Y vs 10Y vs 5Y**")
        fig_lookback = plot_lookback_comparison(asset_name, lookback_curves, end_date)
        if fig_lookback:
            st.plotly_chart(fig_lookback, use_container_width=True)

    quarterly_avg, matrix = calculate_quarterly_returns_for_asset(df_main)
    if quarterly_avg.empty:
        st.warning(f"{asset_name}: not enough data for quarterly seasonality.")
        return

    best = quarterly_avg.loc[quarterly_avg["Avg Return (%)"].idxmax()]
    worst = quarterly_avg.loc[quarterly_avg["Avg Return (%)"].idxmin()]
    col1, col2, col3 = st.columns(3)
    col1.metric("Years averaged", int(len(seasonality_panel.index)))
    col2.metric("Best quarter", f"Q{int(best['Quarter'])}", f"{best['Avg Return (%)']:.2f}%")
    col3.metric("Weakest quarter", f"Q{int(worst['Quarter'])}", f"{worst['Avg Return (%)']:.2f}%")

    st.plotly_chart(plot_quarterly_bar(quarterly_avg, asset_name), use_container_width=True)

    if show_heatmap and not matrix.empty:
        fig_heat = plot_quarterly_heatmap(matrix, asset_name)
        if fig_heat:
            st.plotly_chart(fig_heat, use_container_width=True)

    if show_trend and not matrix.empty:
        fig_trend = plot_quarterly_trend(matrix, asset_name)
        if fig_trend:
            st.plotly_chart(fig_trend, use_container_width=True)

    dxy_ticker = "DX-Y.NYB"
    if show_correlation and main_ticker != dxy_ticker:
        df_dxy = data_map.get(dxy_ticker, pd.DataFrame())
        q_main = get_quarterly_returns(df_main)
        q_dxy = get_quarterly_returns(df_dxy)
        fig_corr = plot_rolling_correlation(q_main, q_dxy, corr_window, asset_name)
        if fig_corr:
            st.plotly_chart(fig_corr, use_container_width=True)
            common = q_main.index.intersection(q_dxy.index)
            if len(common) > 1:
                overall_corr = q_main.loc[common].corr(q_dxy.loc[common])
                st.caption(f"Full-period quarterly correlation with DXY: {overall_corr:.2f}")


def main():
    # Note: st.set_page_config() was removed from here because Streamlit 
    # only allows it to be called once in the main entry file (Home.py).
    st.title("Multi-Asset Quarterly Seasonality Dashboard")
    st.caption("Screenshot-style daily seasonality curves, overlays, quarterly seasonality, and DXY correlation.")

    instruments = get_instruments()
    overlay_options = get_overlay_options()

    st.sidebar.header("Asset selection")
    select_all_assets = st.sidebar.checkbox("Select all assets", value=False)
    default_assets = list(instruments.keys()) if select_all_assets else ["DXY (US Dollar Index)"]
    selected_assets = st.sidebar.multiselect(
        "Assets to analyze",
        options=list(instruments.keys()),
        default=default_assets,
    )

    st.sidebar.markdown("---")
    st.sidebar.header("Date range")
    default_end = datetime.now().date()
    default_start = default_end - timedelta(days=365 * 12)
    col1, col2 = st.sidebar.columns(2)
    start_date = col1.date_input("Start", default_start)
    end_date = col2.date_input("End", default_end)

    if start_date >= end_date:
        st.sidebar.error("Start date must be before end date.")
        return

    st.sidebar.markdown("---")
    st.sidebar.header("Overlay series")
    overlay_labels = st.sidebar.multiselect(
        "Add overlays to the daily seasonality chart",
        options=list(overlay_options.keys()),
        default=["DXY"],
    )

    st.sidebar.markdown("---")
    st.sidebar.header("Extra panels")
    show_heatmap = st.sidebar.checkbox("Quarterly heatmap", value=True)
    show_trend = st.sidebar.checkbox("Quarterly trends", value=True)
    show_correlation = st.sidebar.checkbox("Rolling correlation with DXY", value=False)
    corr_window = st.sidebar.slider("Correlation window (quarters)", min_value=2, max_value=12, value=4, step=1)

    if not selected_assets:
        st.info("Select at least one asset from the sidebar.")
        return

    if st.sidebar.button("Run analysis", type="primary"):
        requested_tickers = {instruments[name] for name in selected_assets}
        requested_tickers.update(overlay_options[label] for label in overlay_labels)
        if show_correlation:
            requested_tickers.add("DX-Y.NYB")

        data_map = {}
        progress = st.progress(0, text="Downloading market data...")
        ticker_list = sorted(requested_tickers)
        for idx, ticker in enumerate(ticker_list, start=1):
            data_map[ticker] = fetch_data(ticker, start_date, end_date)
            progress.progress(idx / len(ticker_list), text=f"Loaded {ticker}")
        progress.empty()

        for asset_name in selected_assets:
            ticker = instruments[asset_name]
            df_main = data_map.get(ticker, pd.DataFrame())
            if df_main.empty:
                st.warning(f"{asset_name}: no data retrieved.")
                continue

            render_asset_section(
                asset_name=asset_name,
                df_main=df_main,
                start_date=start_date,
                end_date=end_date,
                overlay_labels=overlay_labels,
                overlay_options=overlay_options,
                data_map=data_map,
                show_heatmap=show_heatmap,
                show_trend=show_trend,
                show_correlation=show_correlation,
                corr_window=corr_window,
            )
    else:
        st.info("Choose one or more assets, then click Run analysis.")
        st.markdown(
            """
            This version changes the main chart to a screenshot-style daily seasonality curve:

            - The line shows the average normalized path of each calendar year.
            - The x-axis shows month labels from January to December with month separators.
            - There is an extra comparison chart for `15Y`, `10Y`, and `5Y` seasonal curves.
            - Overlays can combine any of `DXY`, `5Y`, `10Y`, and `30Y`.
            - Quarterly bar, heatmap, trend, and DXY rolling correlation remain available.
            """
        )


if __name__ == "__main__":
    main()