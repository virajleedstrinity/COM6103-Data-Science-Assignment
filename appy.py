from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st


st.set_page_config(
    page_title="Bedfordshire Crime | Data Investigation",
    layout="wide",
)

DATA_DIR = Path(__file__).resolve().parent
DATA_PATTERN = "????-??/????-??-bedfordshire-street.csv"
REMOVE_COLUMNS = [
    "Crime ID",
    "Context",
    "Reported by",
    "Falls within",
]
EXPECTED_LSOA_PREFIXES = (
    "Bedford ",
    "Luton ",
    "Central Bedfordshire ",
)


@st.cache_data(show_spinner="Loading Bedfordshire monthly data...")
def load_data(file_paths):
    frames = []
    for file_path in file_paths:
        try:
            frames.append(pd.read_csv(file_path))
        except (
            OSError,
            UnicodeDecodeError,
            pd.errors.EmptyDataError,
            pd.errors.ParserError,
        ) as error:
            raise ValueError(f"Unable to read {file_path}: {error}") from error

    if not frames:
        raise FileNotFoundError(
            "No Bedfordshire street crime CSV files were found."
        )

    return pd.concat(frames, ignore_index=True, sort=False)


source_files = tuple(
    str(path)
    for path in sorted(DATA_DIR.glob(DATA_PATTERN))
)

try:
    df = load_data(source_files)
except (FileNotFoundError, ValueError) as error:
    st.error(f"Unable to load the dashboard data: {error}")
    st.stop()

required_columns = {"Month", "Crime type"}
missing_columns = sorted(required_columns.difference(df.columns))
if missing_columns:
    st.error(
        "The source data is missing required columns: "
        + ", ".join(missing_columns)
    )
    st.stop()

identical_repeat_rows = int(df.duplicated(keep="first").sum())
identical_repeat_rows_without_id = 0
if "Crime ID" in df.columns:
    duplicate_mask = df.duplicated(keep="first")
    identical_repeat_rows_without_id = int(
        (duplicate_mask & df["Crime ID"].isna()).sum()
    )

df["Month"] = pd.to_datetime(
    df["Month"].astype("string"),
    format="%Y-%m",
    errors="coerce",
)
invalid_month_rows = int(df["Month"].isna().sum())
if invalid_month_rows:
    df = df.loc[df["Month"].notna()].copy()
    st.warning(
        f"{invalid_month_rows:,} rows with an invalid month were excluded "
        "from the time based analysis."
    )
df["Month"] = df["Month"].dt.strftime("%Y-%m")

for column, fallback in (
    ("Crime type", "Not recorded"),
    ("LSOA name", "Location not recorded"),
    ("Last outcome category", "Outcome not recorded"),
):
    if column not in df.columns:
        df[column] = fallback
    else:
        df[column] = df[column].fillna(fallback).astype(str)

expected_lsoa = df["LSOA name"].str.startswith(
    EXPECTED_LSOA_PREFIXES,
    na=False,
)
unmatched_lsoa_rows = int(
    (
        ~expected_lsoa
        & df["LSOA name"].ne("Location not recorded")
    ).sum()
)
unmatched_lsoa_names = int(
    df.loc[
        ~expected_lsoa
        & df["LSOA name"].ne("Location not recorded"),
        "LSOA name",
    ].nunique()
)

for column in ("Latitude", "Longitude"):
    if column not in df.columns:
        df[column] = pd.NA
    df[column] = pd.to_numeric(df[column], errors="coerce")

valid_coordinates = (
    df["Latitude"].between(-90, 90)
    & df["Longitude"].between(-180, 180)
)
df.loc[~valid_coordinates, ["Latitude", "Longitude"]] = pd.NA

available_months = sorted(df["Month"].dropna().unique().tolist())
if not available_months:
    st.error("No valid reporting months are available in the source files.")
    st.stop()

for column in REMOVE_COLUMNS:
    if column in df.columns:
        df = df.drop(columns=column)

st.title("Bedfordshire crime | data investigation")
st.markdown(
    """
    Explore **police recorded street crime reports** by month, crime type,
    and lower layer super output area (LSOA). This dashboard describes
    records in the supplied Police.uk data it does not estimate all crime
    or predict an individual's safety.
    """
)

with st.expander("Investigation questions"):
    st.markdown(
        """
        1. How do recorded report counts vary over time, and what patterns
           appear when comparing the same calendar months across years?
        2. Which recorded crime types and LSOA areas account for the most
           reports in the selected period?
        3. What outcome categories are recorded, and how often is an outcome
           missing?
        """
    )

st.sidebar.header("Explore the data")
start_month, end_month = st.sidebar.select_slider(
    "Reporting period",
    options=available_months,
    value=(available_months[0], available_months[-1]),
    help=(
        f"Local Bedfordshire files cover {available_months[0]} "
        f"to {available_months[-1]}."
    ),
)

period_df = df.loc[
    df["Month"].between(start_month, end_month)
].copy()

all_locations = sorted(period_df["LSOA name"].unique().tolist())
selected_location = st.session_state.get("location_filter", "All")
if selected_location != "All" and selected_location not in all_locations:
    st.session_state["location_filter"] = "All"
    selected_location = "All"

crime_source = period_df
if selected_location != "All":
    crime_source = period_df.loc[
        period_df["LSOA name"] == selected_location
    ]

crime_options = ["All"] + sorted(
    crime_source["Crime type"].unique().tolist()
)
if st.session_state.get("crime_filter", "All") not in crime_options:
    st.session_state["crime_filter"] = "All"

crime_filter = st.sidebar.selectbox(
    "Crime type",
    crime_options,
    key="crime_filter",
)

location_source = period_df
if crime_filter != "All":
    location_source = period_df.loc[
        period_df["Crime type"] == crime_filter
    ]

location_options = ["All"] + sorted(
    location_source["LSOA name"].unique().tolist()
)
if st.session_state.get("location_filter", "All") not in location_options:
    st.session_state["location_filter"] = "All"

location_filter = st.sidebar.selectbox(
    "LSOA area",
    location_options,
    key="location_filter",
)

filtered_df = period_df
if crime_filter != "All":
    filtered_df = filtered_df.loc[
        filtered_df["Crime type"] == crime_filter
    ]
if location_filter != "All":
    filtered_df = filtered_df.loc[
        filtered_df["LSOA name"] == location_filter
    ]

if filtered_df.empty:
    st.info("No records match these filters. Choose a different selection.")
    st.stop()

total_reports = len(filtered_df)
crime_type_count = filtered_df["Crime type"].nunique()
location_count = filtered_df.loc[
    filtered_df["LSOA name"] != "Location not recorded",
    "LSOA name",
].nunique()
outcome_recorded_pct = (
    filtered_df["Last outcome category"]
    .ne("Outcome not recorded")
    .mean()
    * 100
)
coordinate_rows = int(
    filtered_df[["Latitude", "Longitude"]].notna().all(axis=1).sum()
)

st.caption(
    f"Source: Police.uk street level crime data · Bedfordshire · "
    f"{len(source_files)} monthly files · "
    f"available period {available_months[0]} to {available_months[-1]}"
)

metric_columns = st.columns(4)
metric_columns[0].metric("Reported records", f"{total_reports:,}")
metric_columns[1].metric("Crime types", f"{crime_type_count:,}")
metric_columns[2].metric("LSOA areas represented", f"{location_count:,}")
metric_columns[3].metric(
    "Records with an outcome",
    f"{outcome_recorded_pct:.1f}%",
)
st.caption(
    "An outcome being recorded does not mean the case was solved. "
    "Counts are report totals, not population adjusted crime rates."
)
st.divider()

st.subheader("How reported counts change over time")
monthly_counts = (
    filtered_df.groupby("Month")
    .size()
    .reindex(
        [
            month
            for month in available_months
            if start_month <= month <= end_month
        ],
        fill_value=0,
    )
    .rename("Reported records")
    .rename_axis("Month")
    .reset_index()
)
monthly_counts["Month date"] = pd.to_datetime(
    monthly_counts["Month"],
    format="%Y-%m",
)

if len(monthly_counts) >= 3:
    monthly_counts["3 month average"] = (
        monthly_counts["Reported records"]
        .rolling(window=3, min_periods=3)
        .mean()
    )
    trend_data = monthly_counts.melt(
        id_vars=["Month date"],
        value_vars=["Reported records", "3 month average"],
        var_name="Measure",
        value_name="Count",
    )
else:
    trend_data = monthly_counts.rename(
        columns={"Reported records": "Count"}
    )
    trend_data["Measure"] = "Reported records"

trend_fig = px.line(
    trend_data,
    x="Month date",
    y="Count",
    color="Measure",
    markers=True,
    title="Monthly reports and trailing 3 month average",
    labels={"Month date": "Month", "Count": "Reported records"},
    color_discrete_map={
        "Reported records": "#147D78",
        "3 month average": "#D97706",
    },
)
trend_fig.update_layout(
    hovermode="x unified",
    legend_title_text="",
    yaxis_title="Reported records",
)
st.plotly_chart(
    trend_fig,
    width="stretch",
    config={"displaylogo": False},
)
st.caption(
    "The rolling average smooths short term variation it is descriptive, "
    "not a forecast. A change in reports is not proof that underlying crime "
    "or police recording changed by the same amount."
)

yearly_counts = (
    monthly_counts.assign(Year=monthly_counts["Month"].str[:4])
    .groupby("Year", as_index=False)
    .agg(
        **{
            "Reported records": ("Reported records", "sum"),
            "Source months": ("Month", "nunique"),
        }
    )
)
yearly_counts["Coverage"] = yearly_counts["Source months"].map(
    lambda count: f"{count} month(s) in selected period"
)

selected_years = sorted(monthly_counts["Month"].str[:4].unique().tolist())
matched_year_finding = None
if len(selected_years) >= 2:
    previous_year, latest_year = selected_years[-2:]
    previous_months = set(
        monthly_counts.loc[
            monthly_counts["Month"].str.startswith(previous_year),
            "Month",
        ].str[5:]
    )
    latest_months = set(
        monthly_counts.loc[
            monthly_counts["Month"].str.startswith(latest_year),
            "Month",
        ].str[5:]
    )
    matched_months = previous_months.intersection(latest_months)
    if matched_months:
        previous_total = int(
            monthly_counts.loc[
                monthly_counts["Month"].str.startswith(previous_year)
                & monthly_counts["Month"].str[5:].isin(matched_months),
                "Reported records",
            ].sum()
        )
        latest_total = int(
            monthly_counts.loc[
                monthly_counts["Month"].str.startswith(latest_year)
                & monthly_counts["Month"].str[5:].isin(matched_months),
                "Reported records",
            ].sum()
        )
        if previous_total:
            change_pct = (latest_total - previous_total) / previous_total * 100
            direction = "higher" if change_pct > 0 else "lower"
            matched_year_finding = (
                f"Across {len(matched_months)} matching calendar months, "
                f"{latest_year} had {abs(change_pct):.1f}% {direction} "
                f"reported records than {previous_year} "
                f"({latest_total:,} vs {previous_total:,})."
            )

season_columns = st.columns(2)
with season_columns[0]:
    st.markdown("#### Year totals")
    annual_fig = px.bar(
        yearly_counts,
        x="Year",
        y="Reported records",
        color="Source months",
        text="Reported records",
        hover_data={"Coverage": True, "Source months": True},
        color_continuous_scale="Teal",
        labels={
            "Year": "Calendar year",
            "Reported records": "Reported records",
            "Source months": "Months represented",
        },
    )
    annual_fig.update_traces(texttemplate="%{text:,}", textposition="outside")
    annual_fig.update_layout(
        coloraxis_showscale=False,
        yaxis_title="Reported records",
    )
    st.plotly_chart(
        annual_fig,
        width="stretch",
        config={"displaylogo": False},
    )
    st.caption(
        "Each bar covers only the selected months. A year with fewer than "
        "12 months selected is partial compare like calendar months."
    )

with season_columns[1]:
    st.markdown("#### Calendar month pattern by year")
    season_data = monthly_counts.copy()
    season_data["Year"] = season_data["Month"].str[:4]
    season_data["Calendar month"] = pd.to_datetime(
        season_data["Month"],
        format="%Y-%m",
    ).dt.month
    if season_data["Year"].nunique() > 1:
        season_fig = px.line(
            season_data,
            x="Calendar month",
            y="Reported records",
            color="Year",
            markers=True,
            labels={
                "Calendar month": "Calendar month (1 = January)",
                "Reported records": "Reported records",
            },
            color_discrete_sequence=px.colors.qualitative.Safe,
        )
        season_fig.update_layout(
            xaxis=dict(
                tickmode="array",
                tickvals=list(range(1, 13)),
                ticktext=[
                    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
                    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
                ],
            ),
            legend_title_text="Year",
            yaxis_title="Reported records",
        )
        st.plotly_chart(
            season_fig,
            width="stretch",
            config={"displaylogo": False},
        )
        st.caption(
            "Aligning calendar months helps compare like seasons. Lines may "
            "cover different numbers of months, and 2026 is partial."
        )
    else:
        st.info(
            "Select a period spanning more than one year to compare "
            "calendar month patterns."
        )

st.divider()

crime_column, outcome_column = st.columns(2)
crime_counts = (
    filtered_df["Crime type"]
    .value_counts()
    .head(10)
    .sort_values()
    .rename_axis("Crime type")
    .reset_index(name="Reported records")
)
crime_counts["Share of selection"] = (
    crime_counts["Reported records"] / total_reports * 100
)

with crime_column:
    st.subheader("Most frequently reported crime types")
    crime_fig = px.bar(
        crime_counts,
        x="Reported records",
        y="Crime type",
        orientation="h",
        text="Reported records",
        color="Reported records",
        color_continuous_scale="Teal",
        hover_data={"Share of selection": ":.1f"},
        labels={"Share of selection": "Share of selected reports (%)"},
    )
    crime_fig.update_traces(textposition="outside")
    crime_fig.update_layout(
        coloraxis_showscale=False,
        xaxis_title="Reported records",
        yaxis_title="",
    )
    st.plotly_chart(
        crime_fig,
        width="stretch",
        config={"displaylogo": False},
    )
    st.caption(
        "The chart shows counts, not rates. Only the ten most frequent "
        "categories are displayed."
    )

outcome_counts = (
    filtered_df["Last outcome category"]
    .replace("Outcome not recorded", "Not recorded")
    .value_counts()
    .sort_values()
    .rename_axis("Outcome category")
    .reset_index(name="Reported records")
)
with outcome_column:
    st.subheader("Outcome categories in the data")
    outcome_fig = px.bar(
        outcome_counts,
        x="Reported records",
        y="Outcome category",
        orientation="h",
        text="Reported records",
        color="Reported records",
        color_continuous_scale="Blues",
    )
    outcome_fig.update_traces(textposition="outside")
    outcome_fig.update_layout(
        coloraxis_showscale=False,
        xaxis_title="Reported records",
        yaxis_title="",
    )
    st.plotly_chart(
        outcome_fig,
        width="stretch",
        config={"displaylogo": False},
    )
    st.caption(
        "Outcome labels describe the category supplied in the source. "
        "They are not a measure of police effectiveness or case resolution."
    )

st.divider()
st.subheader("Where reports are recorded")
map_column, area_column = st.columns([1.3, 1])

area_counts = (
    filtered_df.loc[
        filtered_df["LSOA name"] != "Location not recorded",
        "LSOA name",
    ]
    .value_counts()
    .head(10)
    .sort_values()
    .rename_axis("LSOA area")
    .reset_index(name="Reported records")
)

with area_column:
    st.markdown("#### Highest report counts by LSOA")
    if area_counts.empty:
        st.info("No LSOA names are available for this selection.")
    else:
        area_fig = px.bar(
            area_counts,
            x="Reported records",
            y="LSOA area",
            orientation="h",
            text="Reported records",
            color="Reported records",
            color_continuous_scale="Teal",
        )
        area_fig.update_traces(textposition="outside")
        area_fig.update_layout(
            coloraxis_showscale=False,
            xaxis_title="Reported records",
            yaxis_title="",
        )
        st.plotly_chart(
            area_fig,
            width="stretch",
            config={"displaylogo": False},
        )
    st.caption(
        "Areas are ranked by raw report count. Population, visitor numbers, "
        "and differences in reporting are not accounted for, so this is not "
        "a neighbourhood risk ranking."
    )

with map_column:
    st.markdown("#### Approximate report locations")
    map_data = filtered_df.dropna(
        subset=["Latitude", "Longitude"]
    ).copy()
    if map_data.empty:
        st.info("No valid coordinates are available for these filters.")
    else:
        map_data["lat"] = map_data["Latitude"].round(2)
        map_data["lon"] = map_data["Longitude"].round(2)
        map_data = (
            map_data.groupby(["lat", "lon"], as_index=False)
            .agg(
                **{
                    "Reported records": ("Crime type", "size"),
                    "LSOA areas represented": ("LSOA name", "nunique"),
                }
            )
        )
        map_fig = px.scatter_map(
            map_data,
            lat="lat",
            lon="lon",
            size="Reported records",
            color="Reported records",
            size_max=24,
            zoom=6.5,
            center={
                "lat": float(map_data["lat"].median()),
                "lon": float(map_data["lon"].median()),
            },
            map_style="open-street-map",
            color_continuous_scale="YlOrRd",
            hover_data={
                "lat": False,
                "lon": False,
                "Reported records": ":,",
                "LSOA areas represented": True,
            },
            labels={
                "Reported records": "Reported records",
                "LSOA areas represented": "LSOA areas represented",
            },
        )
        map_fig.update_layout(
            coloraxis_showscale=False,
            margin=dict(l=0, r=0, t=10, b=0),
        )
        st.plotly_chart(
            map_fig,
            width="stretch",
            config={"displaylogo": False, "scrollZoom": True},
        )
    st.caption(
        f"{coordinate_rows:,} of {total_reports:,} selected records have "
        "usable coordinates. Coordinates are rounded to 2 decimal places "
        "before mapping points are approximate and must not be interpreted "
        "as incident addresses. The initial view is centered on the selected "
        "coordinates pan and zoom to inspect points outside it."
    )

st.divider()
most_common_crime = filtered_df["Crime type"].value_counts().idxmax()
most_common_crime_count = int(
    filtered_df["Crime type"].value_counts().max()
)
most_common_area_counts = filtered_df.loc[
    filtered_df["LSOA name"] != "Location not recorded",
    "LSOA name",
].value_counts()
if most_common_area_counts.empty:
    area_finding = "No LSOA area is recorded for these selected rows."
else:
    area_finding = (
        f"The highest count LSOA is **{most_common_area_counts.index[0]}** "
        f"({most_common_area_counts.iloc[0]:,} reports)."
    )

st.subheader("Findings for the current selection")
st.markdown(
    f"""
    - **Most frequent category:** {most_common_crime}
      ({most_common_crime_count:,} of {total_reports:,} reports).
    - **Selected period total:** {total_reports:,} reported records.
    - {area_finding}
    - **Outcome recorded:** {outcome_recorded_pct:.1f}% of selected records.
      A recorded outcome is not necessarily a solved crime.
    """
)
if matched_year_finding:
    st.caption(
        matched_year_finding
        + " This is a descriptive comparison, not a population adjusted "
        "rate or evidence of cause."
    )

with st.expander("Data, methods, limitations, and responsible use"):
    st.markdown(
        f"""
        **Data and preparation**

        - Source: [Police.uk open street level crime data](https://data.police.uk/data/),
          for Bedfordshire. This dashboard loads {len(source_files)} local
          monthly CSV files, covering {available_months[0]} to
          {available_months[-1]}.
        - The analysis uses the supplied rows as reported records. It does
          not remove identical rows: {identical_repeat_rows:,} repeated rows
          are identical across the available fields, and
          {identical_repeat_rows_without_id:,} of those have no Crime ID.
          Without an incident identifier, it is not possible to determine
          whether these are duplicate exports or separate reports with
          identical public fields. Deleting them could undercount incidents.
        - Missing crime types, LSOA names, and outcomes are labelled
          explicitly. Invalid or missing coordinates are excluded from the
          map only, not from report counts.
        - A text based quality check found {unmatched_lsoa_rows:,} rows with
          {unmatched_lsoa_names:,} LSOA names that do not begin with
          “Bedford”, “Luton”, or “Central Bedfordshire”. These rows are
          retained because that prefix check is not an authoritative
          boundary test their geography should be verified before drawing
          local conclusions.
        - Monthly totals, category counts, and area counts are descriptive
          summaries of the selected rows. The three month average smooths
          the time series display it is not a forecasting model.

        **Interpretation and limitations**

        - These are police recorded reports, not a count of all crime.
          Reporting rates, police recording practices, and later updates
          may affect the observed numbers.
        - Counts are not adjusted for population, land area, footfall, or
          reporting differences. The LSOA ranking is not a measure of
          individual or neighbourhood risk and should not be used to label
          communities or make housing decisions.
        - The latest available local data is {available_months[-1]}. A year
          with fewer than 12 available months is incomplete do not compare
          its partial year total with a complete calendar year.
        - Outcome categories can be missing or change as investigations
          proceed. “Outcome recorded” is not equivalent to “crime solved.”
        - Some records lack coordinates or an LSOA. The map rounds
          coordinates to two decimal places and shows aggregated points,
          not exact addresses.

        **Legal, ethical, equality, and diversity**

        - Use the publicly released data in line with Police.uk's source
          terms and attribution requirements. The dashboard omits the
          source Crime ID and does not display names or personal records.
        - Crime is under reported, and reporting and police activity may
          differ between communities. These data therefore cannot establish
          that one community is inherently more criminal or less safe.
        - Avoid stigmatizing areas based on raw counts. People who are less
          able or less likely to report crime may be under represented
          the dataset contains no demographic denominator with which to
          measure that bias.
        - Aggregated, rounded mapping reduces false precision, but area
          patterns still require careful contextual interpretation.
        """
    )

with st.expander("View and download selected records"):
    st.dataframe(filtered_df, width="stretch", hide_index=True)
    st.download_button(
        label="Download selected records as CSV",
        data=filtered_df.to_csv(index=False),
        file_name="bedfordshire_crime_filtered.csv",
        mime="text/csv",
    )

st.caption(
    "Source: Police.uk · Bedfordshire street level crime data. "
    "Counts represent recorded rows in the selected files."
)
