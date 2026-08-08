from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from html import unescape
import re

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st


REQUEST_TIMEOUT = 30
USER_AGENT = "Mozilla/5.0 (compatible; StreamlitSurveyDashboard/1.0)"
MICHIGAN_URL = "https://www.sca.isr.umich.edu/"
PHILLY_URL_TEMPLATE = "https://www.philadelphiafed.org/surveys-and-data/regional-economic-analysis/mbos-{year}-{month:02d}"

KEY_PHILLY_INDICATORS = [
    "General Business Activity",
    "New Orders",
    "Shipments",
    "Prices Paid",
    "Prices Received",
    "Number of Employees",
]

PHILLY_ALL_INDICATORS = [
    "General Business Activity",
    "New Orders",
    "Shipments",
    "Unfilled Orders",
    "Delivery Times",
    "Inventories",
    "Prices Paid",
    "Prices Received",
    "Number of Employees",
    "Average Employee Workweek",
    "Capital Expenditures",
]

PHILLY_TXT_ALIASES = {
    "general business": "General Business Activity",
    "new orders": "New Orders",
    "shipments": "Shipments",
    "unfilled orders": "Unfilled Orders",
    "delivery times": "Delivery Times",
    "inventories": "Inventories",
    "prices paid": "Prices Paid",
    "prices received": "Prices Received",
    "number of emp": "Number of Employees",
    "avg emp wrkwk": "Average Employee Workweek",
    "capital ex": "Capital Expenditures",
}


def get_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    return session


def html_to_text(html: str) -> str:
    text = re.sub(r"<script[\s\S]*?</script>", " ", html, flags=re.IGNORECASE)
    text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text)
    return re.sub(r"\s+", " ", text).strip()


class SimpleHTMLTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._in_table = False
        self._in_row = False
        self._in_cell = False
        self._current_table: list[list[str]] = []
        self._current_row: list[str] = []
        self._current_cell_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag == "table":
            self._in_table = True
            self._current_table = []
        elif self._in_table and tag == "tr":
            self._in_row = True
            self._current_row = []
        elif self._in_row and tag in {"td", "th"}:
            self._in_cell = True
            self._current_cell_parts = []

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._current_cell_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._in_cell and tag in {"td", "th"}:
            cell_text = " ".join("".join(self._current_cell_parts).split())
            self._current_row.append(cell_text)
            self._in_cell = False
            self._current_cell_parts = []
        elif self._in_row and tag == "tr":
            if self._current_row:
                self._current_table.append(self._current_row)
            self._current_row = []
            self._in_row = False
        elif self._in_table and tag == "table":
            if self._current_table:
                self.tables.append(self._current_table)
            self._current_table = []
            self._in_table = False


def extract_html_tables(html: str) -> list[list[list[str]]]:
    parser = SimpleHTMLTableParser()
    parser.feed(html)
    return parser.tables


def shift_year_month(year: int, month: int, offset: int) -> tuple[int, int]:
    absolute_month = (year * 12) + (month - 1) + offset
    new_year = absolute_month // 12
    new_month = (absolute_month % 12) + 1
    return new_year, new_month


def third_thursday(year: int, month: int) -> date:
    first_day = date(year, month, 1)
    first_thursday_offset = (3 - first_day.weekday()) % 7
    return first_day + timedelta(days=first_thursday_offset + 14)


def next_third_thursday(after_day: date) -> date:
    candidate = third_thursday(after_day.year, after_day.month)
    if candidate > after_day:
        return candidate
    next_year, next_month = shift_year_month(after_day.year, after_day.month, 1)
    return third_thursday(next_year, next_month)


def parse_percent_string(value: str) -> float | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    match = re.search(r"[-+]?\d+(?:\.\d+)?", str(value))
    return float(match.group()) if match else None


def format_change(value: float | None, suffix: str = "") -> str:
    if value is None:
        return "n/a"
    sign = "+" if value >= 0 else ""
    return f"{sign}{value:.1f}{suffix}"


def format_percent_value(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value:.1f}%"


@st.cache_data(show_spinner=False, ttl=2 * 60 * 60)
def fetch_michigan_survey() -> dict:
    response = get_session().get(MICHIGAN_URL, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()

    html = response.text
    text = html_to_text(html)

    tables = extract_html_tables(html)
    if not tables:
        raise ValueError("Could not find the Michigan survey summary table.")

    table = pd.DataFrame(tables[0]).copy()
    latest_period = f"{str(table.iloc[0, 1]).strip()} {str(table.iloc[1, 1]).strip()}"
    previous_period = f"{str(table.iloc[0, 2]).strip()} {str(table.iloc[1, 2]).strip()}"
    year_ago_period = f"{str(table.iloc[0, 3]).strip()} {str(table.iloc[1, 3]).strip()}"

    metrics_df = table.iloc[2:].copy()
    metrics_df.columns = ["Metric", "Current", "Previous", "YearAgo", "MoM", "YoY"]
    metrics_df["Metric"] = metrics_df["Metric"].astype(str).str.strip()
    for col in ["Current", "Previous", "YearAgo"]:
        metrics_df[col] = pd.to_numeric(metrics_df[col], errors="coerce")
    metrics_df["MoM_pct"] = metrics_df["MoM"].apply(parse_percent_string)
    metrics_df["YoY_pct"] = metrics_df["YoY"].apply(parse_percent_string)

    metrics = metrics_df.set_index("Metric").to_dict("index")

    next_release_match = re.search(
        r"Next data release:\s*(.*?)\s+Surveys of Consumers Director",
        text,
        flags=re.IGNORECASE,
    )
    next_release = next_release_match.group(1).strip() if next_release_match else "Not found on source page"

    director_comment_match = re.search(
        r"Surveys of Consumers Director Joanne Hsu\s+(.*?)\s+Year-ahead inflation expectations",
        text,
        flags=re.IGNORECASE,
    )
    director_comment = director_comment_match.group(1).strip() if director_comment_match else ""

    inflation_comment_match = re.search(
        r"Year-ahead inflation expectations\s+(.*)",
        text,
        flags=re.IGNORECASE,
    )
    inflation_comment = inflation_comment_match.group(1).strip() if inflation_comment_match else ""

    one_year_match = re.search(
        r"Year-ahead inflation expectations.*?(\d+\.\d+)% this month",
        text,
        flags=re.IGNORECASE,
    )
    five_year_match = re.search(
        r"Long-run inflation expectations.*?to (\d+\.\d+)%",
        text,
        flags=re.IGNORECASE,
    )

    return {
        "source_url": MICHIGAN_URL,
        "latest_period": latest_period,
        "previous_period": previous_period,
        "year_ago_period": year_ago_period,
        "metrics_df": metrics_df,
        "metrics": metrics,
        "next_release": next_release,
        "director_comment": director_comment,
        "inflation_comment": inflation_comment,
        "one_year_inflation": float(one_year_match.group(1)) if one_year_match else None,
        "five_year_inflation": float(five_year_match.group(1)) if five_year_match else None,
    }


def normalize_row_length(row: list[str], size: int = 11) -> list[str]:
    cleaned = list(row[:size])
    if len(cleaned) < size:
        cleaned.extend([""] * (size - len(cleaned)))
    return cleaned


def normalize_indicator_name(value: str) -> str:
    lowered = value.lower().replace(".", " ").replace("&", "and")
    return re.sub(r"[^a-z]+", " ", lowered).strip()


def extract_philly_txt_url(html: str, year: int, month: int) -> str:
    txt_match = re.search(
        r'https://www\.philadelphiafed\.org/[^"\']*bos\d{4}t\.txt[^"\']*',
        html,
        flags=re.IGNORECASE,
    )
    if txt_match:
        return txt_match.group(0).replace("&amp;", "&")

    short_year = str(year)[-2:]
    return (
        f"https://www.philadelphiafed.org/-/media/FRBP/Assets/Surveys-And-Data/"
        f"MBOS/{year}/bos{month:02d}{short_year}t.txt"
    )


def parse_philly_summary_from_txt(txt: str) -> pd.DataFrame:
    rows: list[list[str]] = []
    in_summary_section = False

    for raw_line in txt.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        if "Summary of Returns" in line:
            in_summary_section = True
            continue

        if not in_summary_section:
            continue

        if line.startswith("Notes:") or line.startswith("Federal Reserve Bank of Philadelphia"):
            break

        values = re.findall(r"--|-?\d+(?:\.\d+)?", line)
        if len(values) != 10:
            continue

        first_value_match = re.search(r"--|-?\d+(?:\.\d+)?", line)
        if not first_value_match:
            continue

        raw_name = line[: first_value_match.start()].strip()
        normalized_name = normalize_indicator_name(raw_name)

        canonical_name = None
        for alias, target in PHILLY_TXT_ALIASES.items():
            if normalized_name.startswith(alias):
                canonical_name = target
                break

        if canonical_name is None:
            continue

        rows.append([canonical_name, *values])

    if not rows:
        raise ValueError("Could not parse the Philadelphia survey TXT summary.")

    summary_table = pd.DataFrame(
        rows,
        columns=[
            "Indicator",
            "Current Prev Diff",
            "Current Inc",
            "Current NoChange",
            "Current Dec",
            "Current Diff",
            "Future Prev Diff",
            "Future Inc",
            "Future NoChange",
            "Future Dec",
            "Future Diff",
        ],
    )
    return summary_table.drop_duplicates(subset=["Indicator"]).reset_index(drop=True)


@st.cache_data(show_spinner=False, ttl=2 * 60 * 60)
def fetch_philly_survey() -> dict:
    session = get_session()
    latest_html = None
    latest_url = None
    latest_year = None
    latest_month = None

    today = date.today()
    for offset in range(0, 8):
        year, month = shift_year_month(today.year, today.month, -offset)
        candidate_url = PHILLY_URL_TEMPLATE.format(year=year, month=month)
        response = session.get(candidate_url, timeout=REQUEST_TIMEOUT)
        if response.status_code == 200 and "Manufacturing Business Outlook Survey" in response.text:
            latest_html = response.text
            latest_url = candidate_url
            latest_year = year
            latest_month = month
            break

    if latest_html is None or latest_url is None or latest_year is None or latest_month is None:
        raise ValueError("Could not locate the latest Philadelphia Fed survey page.")

    text = html_to_text(latest_html)
    txt_url = extract_philly_txt_url(latest_html, latest_year, latest_month)
    txt_response = session.get(txt_url, timeout=REQUEST_TIMEOUT)
    txt_response.raise_for_status()
    summary_table = parse_philly_summary_from_txt(txt_response.text)

    for col in summary_table.columns[1:]:
        summary_table[col] = pd.to_numeric(summary_table[col], errors="coerce")

    report_match = re.search(r"([A-Za-z]+ \d{4}) Report", text)
    release_match = re.search(
        r"Released:\s*([A-Za-z]+\s+\d{1,2},\s+\d{4}),\s*at\s*8:30 a\.m\. ET",
        text,
        flags=re.IGNORECASE,
    )
    lead_match = re.search(
        r"Manufacturing activity.*?next six months\.",
        text,
        flags=re.IGNORECASE,
    )

    release_date = (
        datetime.strptime(release_match.group(1), "%B %d, %Y").date()
        if release_match
        else None
    )
    next_release_date = next_third_thursday(release_date or date.today())

    return {
        "source_url": latest_url,
        "txt_source_url": txt_url,
        "report_period": report_match.group(1) if report_match else "Latest available",
        "release_date": release_date,
        "next_release_date": next_release_date,
        "headline_comment": lead_match.group(0).strip() if lead_match else "",
        "summary_table": summary_table,
    }


def get_philly_indicator_row(df: pd.DataFrame, indicator: str) -> pd.Series:
    row = df.loc[df["Indicator"].eq(indicator)]
    if row.empty:
        raise KeyError(f"Indicator not found: {indicator}")
    return row.iloc[0]


def build_michigan_chart(michigan: dict) -> go.Figure:
    chart_df = michigan["metrics_df"].copy()
    chart_df = chart_df[chart_df["Metric"].isin(
        [
            "Index of Consumer Sentiment",
            "Current Economic Conditions",
            "Index of Consumer Expectations",
        ]
    )]

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            name=michigan["latest_period"],
            x=chart_df["Metric"],
            y=chart_df["Current"],
            marker_color="#1d4ed8",
        )
    )
    fig.add_trace(
        go.Bar(
            name=michigan["previous_period"],
            x=chart_df["Metric"],
            y=chart_df["Previous"],
            marker_color="#93c5fd",
        )
    )
    fig.update_layout(
        barmode="group",
        height=380,
        margin=dict(l=20, r=20, t=50, b=20),
        title="Michigan survey snapshot",
        yaxis_title="Index level",
        xaxis_title="",
        template="plotly_white",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
    )
    return fig


def build_philly_chart(philly: dict) -> go.Figure:
    summary = philly["summary_table"]
    chart_df = summary[summary["Indicator"].isin(KEY_PHILLY_INDICATORS)].copy()

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            name="Current diffusion index",
            x=chart_df["Indicator"],
            y=chart_df["Current Diff"],
            marker_color="#0f766e",
        )
    )
    fig.add_trace(
        go.Bar(
            name="Six-month outlook",
            x=chart_df["Indicator"],
            y=chart_df["Future Diff"],
            marker_color="#99f6e4",
        )
    )
    fig.add_hline(y=0, line_width=1.2, line_color="#111827")
    fig.update_layout(
        barmode="group",
        height=380,
        margin=dict(l=20, r=20, t=50, b=20),
        title="Philadelphia Fed manufacturing snapshot",
        yaxis_title="Diffusion index",
        xaxis_title="",
        template="plotly_white",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
    )
    return fig


def build_signal_bundle(michigan: dict) -> dict:
    sentiment = float(michigan["metrics"]["Index of Consumer Sentiment"]["Current"])
    current_conditions = float(michigan["metrics"]["Current Economic Conditions"]["Current"])
    expectations = float(michigan["metrics"]["Index of Consumer Expectations"]["Current"])
    sentiment_mom = michigan["metrics"]["Index of Consumer Sentiment"]["MoM_pct"]
    expectations_mom = michigan["metrics"]["Index of Consumer Expectations"]["MoM_pct"]
    one_year_inflation = michigan["one_year_inflation"]
    five_year_inflation = michigan["five_year_inflation"]

    hawkish_score = 0.0
    consumer_score = 0.0

    if one_year_inflation is not None:
        if one_year_inflation >= 4.5:
            hawkish_score += 1.4
        elif one_year_inflation >= 4.0:
            hawkish_score += 1.0
        elif one_year_inflation <= 3.0:
            hawkish_score -= 0.7

    if five_year_inflation is not None:
        if five_year_inflation >= 3.3:
            hawkish_score += 0.9
        elif five_year_inflation >= 3.0:
            hawkish_score += 0.4
        elif five_year_inflation <= 2.7:
            hawkish_score -= 0.4

    if sentiment >= 70:
        consumer_score += 0.7
    elif sentiment >= 60:
        consumer_score += 0.2
    elif sentiment < 55:
        consumer_score -= 0.7

    if expectations >= 70:
        consumer_score += 0.6
    elif expectations >= 60:
        consumer_score += 0.2
    elif expectations < 55:
        consumer_score -= 0.5

    if current_conditions >= 65:
        consumer_score += 0.2
    elif current_conditions < 55:
        consumer_score -= 0.2

    usd_score = (hawkish_score * 0.65) + (consumer_score * 0.35)

    if usd_score >= 1.05:
        bias_label = "Moderately USD-supportive"
    elif usd_score >= 0.35:
        bias_label = "Slightly USD-supportive"
    elif usd_score <= -1.05:
        bias_label = "Moderately USD-negative"
    elif usd_score <= -0.35:
        bias_label = "Slightly USD-negative"
    else:
        bias_label = "Mixed / range-bound"

    return {
        "sentiment": sentiment,
        "current_conditions": current_conditions,
        "expectations": expectations,
        "sentiment_mom": sentiment_mom,
        "expectations_mom": expectations_mom,
        "one_year_inflation": one_year_inflation,
        "five_year_inflation": five_year_inflation,
        "hawkish_score": hawkish_score,
        "consumer_score": consumer_score,
        "usd_score": usd_score,
        "bias_label": bias_label,
    }


def render_bullet_list(items: list[str], kind: str = "info") -> None:
    if kind == "success":
        st.success("\n".join([f"- {item}" for item in items]))
    elif kind == "warning":
        st.warning("\n".join([f"- {item}" for item in items]))
    else:
        st.info("\n".join([f"- {item}" for item in items]))


def render_plain_summary(bundle: dict, michigan: dict) -> None:
    summary_points = [
        f"Michigan consumer sentiment is `{bundle['sentiment']:.1f}` and expectations are `{bundle['expectations']:.1f}`. That still points to a cautious U.S. consumer backdrop, even if the latest month improved.",
        f"Michigan 1-year inflation expectations are `{format_percent_value(bundle['one_year_inflation'])}` and 5-year expectations are `{format_percent_value(bundle['five_year_inflation'])}`. That keeps inflation psychology important for Fed expectations and for the U.S. dollar.",
        f"Michigan current conditions are `{bundle['current_conditions']:.1f}`. That helps show whether consumers feel better right now or are only slightly less pessimistic than before.",
        f"The key FX takeaway from the Michigan survey alone is whether inflation expectations stay sticky while sentiment stays weak. That mix can keep the Fed cautious and the dollar relatively supported.",
    ]
    render_bullet_list(summary_points, kind="info")

    watch_points = []
    if bundle["one_year_inflation"] is not None and bundle["one_year_inflation"] >= 4.0:
        watch_points.append("Elevated Michigan inflation expectations raise the chance that markets keep repricing a higher-for-longer Fed path.")
    if bundle["sentiment"] < 60:
        watch_points.append("Consumers are still uneasy, so any weak payrolls or soft spending data could quickly hurt pro-growth FX trades.")
    if bundle["five_year_inflation"] is not None and bundle["five_year_inflation"] >= 3.0:
        watch_points.append("Longer-run inflation expectations staying elevated matters because it can keep markets sensitive to hawkish Fed communication.")
    watch_points.append(f"Next expected Michigan release: `{michigan['next_release']}`.")

    render_bullet_list(watch_points, kind="warning")


def render_prediction(bundle: dict, michigan: dict) -> None:
    st.subheader("Base case")
    st.markdown(
        f"""
The Michigan survey on its own is **{bundle['bias_label']}** for the next quarter. The main reason is that inflation expectations remain the most FX-relevant part of this release, while soft consumer sentiment limits how optimistic markets should be about U.S. growth.
"""
    )

    st.subheader("Why this matters for FX")
    explanation_points = [
        f"`Fed channel:` Michigan inflation expectations at `{format_percent_value(bundle['one_year_inflation'])}` for 1 year and `{format_percent_value(bundle['five_year_inflation'])}` for 5 years keep inflation credibility in focus. Sticky expectations can support front-end yields and the dollar.",
        f"`Consumer channel:` Sentiment at `{bundle['sentiment']:.1f}`, expectations at `{bundle['expectations']:.1f}`, and current conditions at `{bundle['current_conditions']:.1f}` help show whether the U.S. consumer is stabilizing or still under pressure.",
        f"`Risk channel:` If sentiment stays weak while inflation expectations stay high, markets can read that as a less friendly mix for risk appetite and a relatively steadier dollar.",
        f"`Rates channel:` This report matters most when it shifts expectations for Fed cuts, inflation persistence, or near-term Treasury yields.",
    ]
    render_bullet_list(explanation_points, kind="info")

    st.subheader("Practical FX read-through")
    if bundle["usd_score"] >= 0.45:
        fx_points = [
            "Bias favors a firmer USD if incoming U.S. inflation data stays sticky as well.",
            "`EUR/USD:` can stay vulnerable if Michigan inflation expectations remain high and Fed easing gets priced more slowly.",
            "`GBP/USD:` may struggle to extend gains unless U.K. data also improves relative to the U.S.",
            "`USD/JPY:` can stay supported by rate differentials, though broad risk-off trading can still complicate the move.",
        ]
    elif bundle["usd_score"] <= -0.45:
        fx_points = [
            "Bias leans away from USD strength if inflation expectations cool and confidence stabilizes.",
            "`EUR/USD:` could benefit if Fed pricing softens faster than euro-area pricing.",
            "`GBP/USD:` has a better chance to hold higher levels if U.S. inflation fear fades.",
            "`USD/JPY:` downside becomes more plausible if U.S. yields retreat materially.",
        ]
    else:
        fx_points = [
            "Base case is range-bound rather than trending. Markets may need confirmation from CPI, payrolls, retail sales, and FOMC communication before choosing a strong dollar direction.",
            "`EUR/USD:` likely stays headline-sensitive.",
            "`USD/JPY:` may be driven more by yield moves than by survey headlines alone.",
            "`GBP/USD:` may remain mostly driven by relative rate expectations.",
        ]
    render_bullet_list(fx_points, kind="success")

    st.subheader("What would change the view")
    invalidation_points = [
        "If Michigan inflation expectations fall sharply over the next two releases, the hawkish USD support case weakens.",
        "If Michigan sentiment and expectations recover materially while inflation expectations cool, the FX signal becomes less USD-supportive and more balanced.",
        "This Michigan-only version should still be cross-checked with CPI, payrolls, retail sales, and Fed communication.",
    ]
    render_bullet_list(invalidation_points, kind="warning")


st.title("Michigan Survey FX Sentiment")
st.caption("Auto-updating monitor for the University of Michigan Surveys of Consumers, focused on consumer sentiment, inflation expectations, and FX read-through.")

control_cols = st.columns([1, 1, 3])
with control_cols[0]:
    if st.button("Refresh survey cache", use_container_width=True):
        st.cache_data.clear()
        st.rerun()
with control_cols[1]:
    st.metric("Page refreshed", datetime.now().strftime("%Y-%m-%d %H:%M"))

with st.spinner("Loading the latest survey releases..."):
    michigan = fetch_michigan_survey()
    bundle = build_signal_bundle(michigan)

top_cols = st.columns(4)
top_cols[0].metric("Michigan period", michigan["latest_period"])
top_cols[1].metric("Michigan next expected", michigan["next_release"])
top_cols[2].metric(
    "1Y inflation expectation",
    f"{michigan['one_year_inflation']:.1f}%" if michigan["one_year_inflation"] is not None else "n/a",
)
top_cols[3].metric(
    "5Y inflation expectation",
    f"{michigan['five_year_inflation']:.1f}%" if michigan["five_year_inflation"] is not None else "n/a",
)

tab1, tab2, tab3 = st.tabs(
    ["Latest survey data", "Easy summary", "Insights & prediction"]
)

with tab1:
    st.subheader("University of Michigan")
    st.caption(f"Source: {michigan['source_url']}")

    metric_cols = st.columns(3)
    metric_cols[0].metric(
        "Consumer sentiment",
        f"{michigan['metrics']['Index of Consumer Sentiment']['Current']:.1f}",
        format_change(michigan["metrics"]["Index of Consumer Sentiment"]["MoM_pct"], "%"),
    )
    metric_cols[1].metric(
        "Current conditions",
        f"{michigan['metrics']['Current Economic Conditions']['Current']:.1f}",
        format_change(michigan["metrics"]["Current Economic Conditions"]["MoM_pct"], "%"),
    )
    metric_cols[2].metric(
        "Expectations",
        f"{michigan['metrics']['Index of Consumer Expectations']['Current']:.1f}",
        format_change(michigan["metrics"]["Index of Consumer Expectations"]["MoM_pct"], "%"),
    )

    inf_cols = st.columns(2)
    inf_cols[0].metric(
        "1Y inflation expectation",
        f"{michigan['one_year_inflation']:.1f}%" if michigan["one_year_inflation"] is not None else "n/a",
    )
    inf_cols[1].metric(
        "5Y inflation expectation",
        f"{michigan['five_year_inflation']:.1f}%" if michigan["five_year_inflation"] is not None else "n/a",
    )

    st.plotly_chart(build_michigan_chart(michigan), use_container_width=True)

    comparison_df = michigan["metrics_df"][
        ["Metric", "Current", "Previous", "YearAgo", "MoM_pct", "YoY_pct"]
    ].copy()
    comparison_df.columns = [
        "Metric",
        f"Current ({michigan['latest_period']})",
        f"Previous ({michigan['previous_period']})",
        f"Year Ago ({michigan['year_ago_period']})",
        "MoM %",
        "YoY %",
    ]
    st.markdown("### Michigan comparison table")
    st.dataframe(comparison_df, use_container_width=True, hide_index=True)

    if michigan["director_comment"]:
        st.info(michigan["director_comment"])
    if michigan["inflation_comment"]:
        st.caption(michigan["inflation_comment"])

with tab2:
    st.subheader("Plain-English readout")
    render_plain_summary(bundle, michigan)

with tab3:
    render_prediction(bundle, michigan)
    st.caption(
        "This tab gives a rule-based macro interpretation from the Michigan survey only. It is explainable by design and should be used alongside CPI, payrolls, retail sales, and Fed communication rather than on its own."
    )
