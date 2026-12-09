# Cleaned data: robotaxi crashes in San Francisco, Jun 2022 – Dec 2024

Built by `clean_data.py` from the NHTSA, CPUC and DataSF files in `../DATA`
(themselves built from the CPUC zips by `../DATA/build_crash_rate_dataset.py`).
No value is typed in by hand. Where a source does not give a number, the cell is blank.

## Files

| File | One row per | Use |
|---|---|---|
| `sf_by_period.csv` | company × deployment type × CPUC reporting period | Main crash-rate table |
| `sf_monthly.csv` | company × deployment type × month | Miles per month; NHTSA crashes per month |
| `nhtsa_sf_crashes.csv` | unique San Francisco crash (NHTSA) | Crash details (stopped, injury, what it hit) |
| `human_sf_by_period.csv` | CPUC-style period, Mar 2019 – Dec 2024 | Citywide human-driven injury crashes (comparison trend) |
| `human_sf_monthly.csv` | month, Mar 2019 – Dec 2024 | Same, per month |

## Exit windows (`exit_window`)
Cruise's permits were suspended on 2023-10-24. CPUC periods run Dec–Feb, Mar–May, Jun–Aug, Sep–Nov.

| Window | Months |
|---|---|
| `pre` | Sep 2022 – Aug 2023 |
| `transition` | Sep – Nov 2023 (contains the suspension) |
| `post` | Dec 2023 – Nov 2024 |
| `outside` | Jun – Aug 2022 and Dec 2024 |

## Key columns

| Column | Meaning | Source |
|---|---|---|
| `total_vmt` | Miles driven, all areas (`TotalVMTPeriod1 + 2 + 3`) | CPUC AV_Month |
| `sf_trip_share` | San Francisco's share of the month's trip starts | CPUC AV_Monthly_Tract |
| `sf_vmt` | San Francisco miles = `total_vmt × sf_trip_share` | Derived |
| `sf_vmt_is_estimate` | TRUE when the company also drove outside San Francisco that month, so `sf_vmt` is an estimate | Derived |
| `cpuc_crashes_all_areas` | `CollisionsAll` for the period | CPUC AV_Incidents_Complaints |
| `cpuc_crashes_sf` | Crashes in San Francisco census tracts | CPUC AV_Incidents_Location |
| `cpuc_sf_crashes_per_million_miles` | `cpuc_crashes_sf ÷ sf_vmt × 1,000,000` | Derived |
| `nhtsa_sf_crashes` | Unique NHTSA crash reports in San Francisco in the same months. **Covers all driving, including testing**, so it is not divided by CPUC miles | NHTSA SGO |
| `robotaxi_stopped` | 1 if `SV Pre-Crash Movement` is Stopped or Parked | NHTSA SGO |
| `injury` | 1 if `Highest Injury Severity Alleged` is Minor, Moderate, Serious or Fatality | NHTSA SGO |

## Cleaning steps
- **NHTSA:** 2,295 rows → 1,899 after keeping the latest `Report Version` of each `Report ID` →
  588 San Francisco reports in Jun 2022 – Dec 2024 → **447 unique crashes** after merging reports of
  the same crash (`Same Incident ID`, e.g. Cruise and General Motors both reporting one crash).
- **Misspelled city names:** some General Motors reports spell the city "San Frabcisco",
  "San Fancisco", "San Drancisco" or "Sann Francisco" (all State = CA). These are read as San Francisco
  (`SF_TYPOS` in `clean_data.py`). This adds one crash (Cruise, Aug 2023, report 540-6151); the other
  misspelled reports were already counted through Cruise's own report of the same crash or fall
  outside the window. "South San Francisco" is a different city and is not included.
- **CPUC:** a month filed twice keeps the resubmission. Cruise's 2024 filings (all "N/A" after its suspension) contain no driving and are dropped.
- **Checked against the raw CPUC files:** Cruise Jun–Aug 2023 = 9 crashes; Waymo Jun–Aug 2024 = 55;
  Waymo Sep–Nov 2024 = 105; Waymo June 2024 = 1,117,399.53 miles. All match.

## Human-driven comparison (DataSF)
- Source: `../DATA/Traffic_Crashes_Resulting_in_Injury_20261105.csv` (police-reported crashes with an
  injury). 66,384 rows → 66,383 after dropping one case number listed twice → **17,053 crashes**
  from Mar 2019 to Dec 2024.
- Periods follow the CPUC's (Dec–Feb, Mar–May, Jun–Aug, Sep–Nov; Dec 2024 alone), so they line up
  with `sf_by_period.csv`. Starting in Mar 2019 shows the trend before the exit.
- `index_pre_100`: crashes per month in the period ÷ the average for the `pre` window × 100.
- **Overlap with robotaxis:** DataSF has no vehicle-type field, so robotaxi crashes cannot be removed.
  `robotaxi_injury_crashes_nhtsa` counts NHTSA San Francisco robotaxi crashes with an injury in the
  same months (40 from Jun 2022 to Dec 2024), and `human_crashes_minus_max_overlap` subtracts them
  (worst case: all of them are in DataSF). Blank before Jun 2022.
- DataSF counts **injury crashes only**; robotaxi data counts any contact. Compare percent changes,
  not levels.

## Known gaps (do not fill these in)
1. **Waymo, Sep–Nov 2024: San Francisco crash count is blank.** The CPUC location file for that period
   shows 0 crashes in every tract, while the period total is 105. Use `nhtsa_sf_crashes` (94) as the
   alternative, and say so.
2. **Waymo, Jun–Jul 2023: no CPUC data.** The drivered files for Jun–Aug 2023 are empty and the
   driverless file starts in August 2023. That period has 1 month of miles (`months_with_miles` = 1).
3. **Waymo's pre-exit service mostly had a safety driver** (`deployment_type` = Drivered, Sep 2022 – May 2023).
   Only Aug 2023 is driverless in the pre window.
4. **Waymo's San Francisco miles are estimated from April 2024** (it also served Los Angeles and San Mateo
   County). San Francisco's trip share falls from 98% (Apr 2024) to 74% (Dec 2024).
5. **10 NHTSA crashes fall in months with no CPUC row** (Waymo: 5 in Jun 2023, 5 in Jul 2023). They are in
   `nhtsa_sf_crashes.csv` but not in `sf_monthly.csv` or `sf_by_period.csv`.
6. **No human-driven miles.** DataSF gives crash counts only, so the comparison assumes total driving in
   San Francisco did not change much between 2022 and 2024.
