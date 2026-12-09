"""
Build the cleaned San Francisco analysis files for the robotaxi / Cruise-exit study.

Inputs (nothing here is typed in by hand; every number comes from these files):
  ../DATA/monthly_vmt.csv              CPUC miles per company / deployment type / month
  ../DATA/monthly_trips_by_area.csv    CPUC trip starts per county per month
  ../DATA/crash_rate_by_period.csv     CPUC crashes (CollisionsAll) per reporting period, all areas
  ../DATA/crashes_by_county.csv        CPUC crashes per county per reporting period
  ../DATA/SGO-2021-01_Incident_Reports_ADS(1).csv   NHTSA crash reports
  ../DATA/Traffic_Crashes_Resulting_in_Injury_*.csv   DataSF police-reported injury crashes
(The four CPUC files in DATA are produced from the CPUC zips by ../DATA/build_crash_rate_dataset.py.)

Outputs (this folder):
  nhtsa_sf_crashes.csv   one row per unique San Francisco crash, Jun 2022 - Dec 2024
  sf_monthly.csv         one row per company / deployment type / month
  sf_by_period.csv       one row per company / deployment type / CPUC reporting period
  human_sf_monthly.csv   DataSF injury crashes per month, Mar 2019 - Dec 2024
  human_sf_by_period.csv DataSF injury crashes per CPUC-style period, Mar 2019 - Dec 2024

Rules:
  * Window: June 2022 - December 2024. CPUC changed how crashes are reported in 2025.
  * Exit windows (Cruise's permits were suspended on 2023-10-24):
        pre         Sep 2022 - Aug 2023   (12 months, four CPUC periods)
        transition  Sep 2023 - Nov 2023   (the CPUC period containing the suspension)
        post        Dec 2023 - Nov 2024   (12 months, four CPUC periods)
        outside     every other month in the window
  * CPUC does not report miles by county. San Francisco miles = company miles x San
    Francisco's share of that month's trip starts. This is exact when the share is 100%
    and an estimate otherwise; `sf_vmt_is_estimate` says which.
  * Missing stays missing: a value the sources do not give is left blank, never set to 0.
  * NHTSA: keep the latest version of each report, merge reports of the same crash
    (`Same Incident ID`), keep San Francisco. NHTSA covers all driving (including
    testing), so its counts are kept in separate columns from the CPUC counts.
  * DataSF (human-driven comparison): one row per crash; a case number listed twice is
    kept once. Counted per month and per CPUC-style period (Dec-Feb, Mar-May, Jun-Aug,
    Sep-Nov; Dec 2024 alone, as in the CPUC data), from Mar 2019 so the pre-exit trend
    can be shown. DataSF has no vehicle type, so robotaxi crashes cannot be removed;
    `human_crashes_minus_max_overlap` subtracts every NHTSA San Francisco robotaxi crash
    with an injury in the same month (worst case: all of them are in DataSF).

Usage:  python clean_data.py
"""

from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "DATA"
NHTSA_FILE = DATA / "SGO-2021-01_Incident_Reports_ADS(1).csv"

START, END = pd.Timestamp("2022-06-01"), pd.Timestamp("2024-12-01")
# Misspellings of "San Francisco" found in the NHTSA City field (all State = CA, all filed by
# General Motors for Cruise crashes). Listed one by one so no other city can be swept in.
SF_TYPOS = {"SAN FRABCISCO": "SAN FRANCISCO", "SAN FANCISCO": "SAN FRANCISCO",
            "SAN DRANCISCO": "SAN FRANCISCO", "SANN FRANCISCO": "SAN FRANCISCO"}
KEY_MONTH = ["company", "deployment_type", "date"]
KEY_PERIOD = ["company", "deployment_type", "report_period"]


def exit_window(date: pd.Series) -> pd.Series:
    w = pd.Series("outside", index=date.index)
    w[(date >= "2022-09-01") & (date <= "2023-08-01")] = "pre"
    w[(date >= "2023-09-01") & (date <= "2023-11-01")] = "transition"
    w[(date >= "2023-12-01") & (date <= "2024-11-01")] = "post"
    return w


# ----------------------------------------------------------------------------- NHTSA
def nhtsa_crashes() -> pd.DataFrame:
    df = pd.read_csv(NHTSA_FILE, low_memory=False)
    raw_rows = len(df)
    df = df.sort_values("Report Version").drop_duplicates("Report ID", keep="last")
    latest = len(df)
    city = df["City"].astype(str).str.strip().str.upper().replace(SF_TYPOS)
    df = df[city == "SAN FRANCISCO"].copy()
    df["date"] = pd.to_datetime(df["Incident Date"], format="%b-%Y", errors="coerce")
    df = df[df["date"].between(START, END)].copy()
    sf_reports = len(df)
    df["incident_key"] = df["Same Incident ID"].fillna(df["Report ID"])
    # several companies can report one crash (e.g. Cruise and General Motors);
    # keep one row per crash, preferring the report filed by the operating company
    df["filed_by_operator"] = (df["Reporting Entity"].str.split().str[0]
                               == df["Operating Entity"].astype(str).str.split().str[0])
    df = (df.sort_values(["filed_by_operator", "Report Version"])
            .drop_duplicates("incident_key", keep="last"))
    print(f"NHTSA: {raw_rows} rows -> {latest} latest versions -> {sf_reports} SF reports "
          f"Jun 2022-Dec 2024 -> {len(df)} unique SF crashes")

    op = df["Operating Entity"].astype(str).str.split().str[0].str.rstrip(",")
    out = pd.DataFrame({
        "incident_key": df["incident_key"],
        "report_id": df["Report ID"],
        "report_version": df["Report Version"],
        "reporting_entity": df["Reporting Entity"],
        "company": op.where(op.isin(["Cruise", "Waymo", "Zoox"]), "Other"),
        "operating_entity": df["Operating Entity"],
        "date": df["date"],
        "driver_operator_type": df["Driver / Operator Type"],
        "crash_with": df["Crash With"],
        "sv_pre_crash_movement": df["SV Pre-Crash Movement"],
        "robotaxi_stopped": df["SV Pre-Crash Movement"].isin(["Stopped", "Parked"]).astype(int),
        "highest_injury": df["Highest Injury Severity Alleged"],
        "injury": df["Highest Injury Severity Alleged"]
                    .isin(["Minor", "Moderate", "Serious", "Fatality"]).astype(int),
        "roadway_type": df["Roadway Type"],
        "lighting": df["Lighting"],
        "posted_speed_limit_mph": df["Posted Speed Limit (MPH)"],
    })
    out["exit_window"] = exit_window(out["date"])
    return out.sort_values(["date", "company", "incident_key"])


# ----------------------------------------------------------------------------- CPUC monthly
def sf_monthly(crashes: pd.DataFrame) -> pd.DataFrame:
    m = pd.read_csv(DATA / "monthly_vmt.csv", parse_dates=["date"])
    m = m[m["date"].between(START, END)].copy()

    trips = pd.read_csv(DATA / "monthly_trips_by_area.csv")
    trips["date"] = pd.to_datetime(dict(year=trips["year"], month=trips["month"], day=1))
    sf = (trips[trips["area"] == "San Francisco"]
          [["company", "deployment_type", "date", "trips_start", "share_of_trip_starts"]]
          .rename(columns={"trips_start": "sf_trips_start", "share_of_trip_starts": "sf_trip_share"}))
    m = m.merge(sf, on=KEY_MONTH, how="left")

    m["sf_vmt"] = (m["total_vmt"] * m["sf_trip_share"]).round(2)
    m.loc[m["total_vmt"] == 0, "sf_vmt"] = 0.0  # no driving that month (Cruise, Nov 2023)
    m["sf_vmt_is_estimate"] = m["sf_trip_share"].lt(1)
    m.loc[m["sf_trip_share"].isna(), "sf_vmt_is_estimate"] = pd.NA

    nh = (crashes[crashes["company"].isin(["Cruise", "Waymo"])]
          .groupby(["company", "date"]).size().rename("nhtsa_sf_crashes").reset_index())
    m = m.merge(nh, on=["company", "date"], how="left")
    # NHTSA has no row for a month with no reported crash; a month the CPUC shows driving
    # in, inside the NHTSA file's coverage, therefore has 0 NHTSA crashes
    m["nhtsa_sf_crashes"] = m["nhtsa_sf_crashes"].fillna(0).astype(int)
    m["exit_window"] = exit_window(m["date"])

    cols = ["company", "deployment_type", "date", "report_period", "exit_window",
            "total_vmt", "vmt_period1", "vmt_period2", "vmt_period3",
            "total_trips", "sf_trips_start", "sf_trip_share", "sf_vmt", "sf_vmt_is_estimate",
            "nhtsa_sf_crashes", "service_areas", "is_resubmission", "source_zip", "source_file"]
    return m[cols].sort_values(KEY_MONTH)


# ----------------------------------------------------------------------------- CPUC by period
def sf_by_period(monthly: pd.DataFrame) -> pd.DataFrame:
    r = pd.read_csv(DATA / "crash_rate_by_period.csv")
    r = r[(pd.to_datetime(r["period_start"]) >= START) & (pd.to_datetime(r["period_end"]) <= END)]
    r = r[KEY_PERIOD + ["period_start", "period_end", "collisions_all", "location_report_total",
                        "location_total_matches", "severity_injury_possible", "severity_injury_minor",
                        "severity_injury_severe", "severity_fatality", "crash_files"]]
    r = r.rename(columns={"collisions_all": "cpuc_crashes_all_areas"})

    c = pd.read_csv(DATA / "crashes_by_county.csv")
    c = (c[c["county"] == "San Francisco"][KEY_PERIOD + ["collisions_all"]]
         .rename(columns={"collisions_all": "cpuc_crashes_sf"}))
    r = r.merge(c, on=KEY_PERIOD, how="left")
    # a location file that does not add up to the period total cannot be used -> blank
    bad = ~r["location_total_matches"].fillna(False).astype(bool)
    r.loc[bad, "cpuc_crashes_sf"] = pd.NA

    g = (monthly.groupby(KEY_PERIOD)
         .agg(months_with_miles=("date", "size"),
              first_month=("date", "min"), last_month=("date", "max"),
              total_vmt=("total_vmt", "sum"),
              sf_vmt=("sf_vmt", lambda s: s.sum(min_count=len(s))),
              sf_vmt_is_estimate=("sf_vmt_is_estimate", "any"),
              total_trips=("total_trips", "sum"),
              nhtsa_sf_crashes=("nhtsa_sf_crashes", "sum"),
              exit_window=("exit_window", lambda s: "/".join(sorted(s.unique()))))
         .reset_index())
    p = g.merge(r, on=KEY_PERIOD, how="outer")
    # periods with no crash have no row in the location file -> 0 when the totals agree
    p.loc[p["cpuc_crashes_sf"].isna() & (p["cpuc_crashes_all_areas"] == 0), "cpuc_crashes_sf"] = 0

    p["cpuc_sf_crashes_per_million_miles"] = (p["cpuc_crashes_sf"] / p["sf_vmt"] * 1e6).round(3)
    p["cpuc_all_areas_crashes_per_million_miles"] = (p["cpuc_crashes_all_areas"] / p["total_vmt"] * 1e6).round(3)

    notes = []
    for _, x in p.iterrows():
        n = []
        if x["months_with_miles"] < 3 and x["report_period"] != "2024-12 to 2024-12":
            n.append(f"only {int(x['months_with_miles'])} of 3 months have CPUC miles")
        if pd.isna(x["cpuc_crashes_sf"]):
            n.append(f"CPUC location file does not match the period total "
                     f"({x['location_report_total']:.0f} vs {x['cpuc_crashes_all_areas']:.0f}); "
                     "SF crash count unavailable")
        if x["sf_vmt_is_estimate"]:
            n.append("SF miles estimated from SF share of trip starts")
        if x["exit_window"] == "transition":
            n.append("contains the 2023-10-24 suspension")
        notes.append("; ".join(n))
    p["notes"] = notes

    cols = KEY_PERIOD + ["period_start", "period_end", "exit_window", "months_with_miles",
                         "first_month", "last_month",
                         "total_vmt", "sf_vmt", "sf_vmt_is_estimate", "total_trips",
                         "cpuc_crashes_all_areas", "cpuc_crashes_sf",
                         "cpuc_all_areas_crashes_per_million_miles", "cpuc_sf_crashes_per_million_miles",
                         "nhtsa_sf_crashes", "severity_injury_possible", "severity_injury_minor",
                         "severity_injury_severe", "severity_fatality", "notes", "crash_files"]
    return p[cols].sort_values(["company", "deployment_type", "period_start"])


# ----------------------------------------------------------------------------- DataSF (human-driven)
HUMAN_START = pd.Timestamp("2019-03-01")


def cpuc_period(date: pd.Series) -> pd.Series:
    """CPUC-style period label: Dec-Feb, Mar-May, Jun-Aug, Sep-Nov; Dec 2024 on its own."""
    months = date.dt.year * 12 + date.dt.month - 1
    first = months - (date.dt.month % 3)  # Mar/Jun/Sep/Dec start a period
    last = first + 2
    dec24 = date == "2024-12-01"
    last[dec24] = first[dec24]

    def label(n: pd.Series) -> pd.Series:
        return (n // 12).astype(str) + "-" + (n % 12 + 1).astype(str).str.zfill(2)

    return label(first) + " to " + label(last)


def human_crashes(robotaxi: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    path = sorted(DATA.glob("Traffic_Crashes_Resulting_in_Injury_*.csv"))[-1]
    d = pd.read_csv(path, low_memory=False)
    raw = len(d)
    d = d.drop_duplicates("case_id_pkey", keep="first")
    d["dt"] = pd.to_datetime(d["collision_datetime"], format="%Y %b %d %I:%M:%S %p", errors="coerce")
    bad_dates = d["dt"].isna().sum()
    d["date"] = d["dt"].dt.to_period("M").dt.to_timestamp()
    unique = len(d)
    d = d[d["date"].between(HUMAN_START, END)]
    print(f"DataSF ({path.name}): {raw} rows -> {unique} unique case numbers -> "
          f"{len(d)} crashes Mar 2019-Dec 2024 (unreadable dates: {bad_dates})")

    d["severe_or_fatal"] = d["collision_severity"].isin(["Injury (Severe)", "Fatal"])
    m = (d.groupby("date")
           .agg(human_crashes=("case_id_pkey", "size"),
                human_severe_or_fatal=("severe_or_fatal", "sum"),
                human_killed=("number_killed", "sum"),
                human_injured=("number_injured", "sum"))
           .reset_index())
    months = pd.DataFrame({"date": pd.date_range(HUMAN_START, END, freq="MS")})
    m = months.merge(m, on="date", how="left")
    for c in ["human_crashes", "human_severe_or_fatal", "human_killed", "human_injured"]:
        m[c] = m[c].fillna(0).astype(int)  # a month with no row in DataSF had no reported crash

    inj = (robotaxi[robotaxi["injury"] == 1].groupby("date").size()
           .rename("robotaxi_injury_crashes_nhtsa").reset_index())
    m = m.merge(inj, on="date", how="left")
    # the cleaned NHTSA crash file starts in Jun 2022; before that the overlap is not computed -> blank
    m.loc[m["date"] >= START, "robotaxi_injury_crashes_nhtsa"] = (
        m.loc[m["date"] >= START, "robotaxi_injury_crashes_nhtsa"].fillna(0))
    m["human_crashes_minus_max_overlap"] = m["human_crashes"] - m["robotaxi_injury_crashes_nhtsa"]
    m["report_period"] = cpuc_period(m["date"])
    m["exit_window"] = exit_window(m["date"])

    p = (m.groupby("report_period")
           .agg(period_start=("date", "min"), period_end=("date", "max"),
                months=("date", "size"),
                human_crashes=("human_crashes", "sum"),
                human_severe_or_fatal=("human_severe_or_fatal", "sum"),
                human_killed=("human_killed", "sum"),
                human_injured=("human_injured", "sum"),
                robotaxi_injury_crashes_nhtsa=("robotaxi_injury_crashes_nhtsa",
                                               lambda s: s.sum(min_count=len(s))),
                exit_window=("exit_window", lambda s: "/".join(sorted(s.unique()))))
           .reset_index().sort_values("period_start"))
    p["human_crashes_minus_max_overlap"] = p["human_crashes"] - p["robotaxi_injury_crashes_nhtsa"]
    p["human_crashes_per_month"] = (p["human_crashes"] / p["months"]).round(2)
    pre_avg = p.loc[p["exit_window"] == "pre", "human_crashes_per_month"].mean()
    p["index_pre_100"] = (p["human_crashes_per_month"] / pre_avg * 100).round(1)
    return m, p


def main() -> None:
    crashes = nhtsa_crashes()
    monthly = sf_monthly(crashes)
    period = sf_by_period(monthly)
    human_m, human_p = human_crashes(crashes)
    human_m.to_csv(HERE / "human_sf_monthly.csv", index=False, date_format="%Y-%m", encoding="utf-8-sig")
    human_p.to_csv(HERE / "human_sf_by_period.csv", index=False, date_format="%Y-%m", encoding="utf-8-sig")
    crashes.to_csv(HERE / "nhtsa_sf_crashes.csv", index=False, date_format="%Y-%m", encoding="utf-8-sig")
    monthly.to_csv(HERE / "sf_monthly.csv", index=False, date_format="%Y-%m", encoding="utf-8-sig")
    period.to_csv(HERE / "sf_by_period.csv", index=False, date_format="%Y-%m", encoding="utf-8-sig")

    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 20)
    print(period[["company", "deployment_type", "report_period", "exit_window", "months_with_miles",
                  "sf_vmt", "cpuc_crashes_sf", "cpuc_sf_crashes_per_million_miles",
                  "nhtsa_sf_crashes"]].to_string(index=False))


if __name__ == "__main__":
    main()
