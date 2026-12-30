from datetime import datetime, timedelta, timezone

import pandas as pd
import pvlib
from pandas.testing import assert_frame_equal

import solar_glare.calculation.solar as solar_module
from solar_glare.calculation.solar import compute_solar_series
from solar_glare.domain.studies import AnalysisInterval, Site


def test_solar_series_computes_each_minute_once_and_excludes_end():
    site = Site(latitude_deg=13.0, longitude_deg=100.0, timezone="Asia/Bangkok")
    start = datetime(2025, 3, 20, 6, 0, tzinfo=timezone(timedelta(hours=7)))
    interval = AnalysisInterval(start=start, end=start + timedelta(minutes=3))

    result = compute_solar_series(site, interval)

    assert len(result.data) == 3
    assert list(result.data.columns) == [
        "apparent_zenith",
        "azimuth",
        "apparent_elevation",
        "dni",
        "ghi",
        "dhi",
    ]
    assert result.data.index[0].minute == 0
    assert result.data.index[-1].minute == 2


def test_solar_series_uses_site_altitude_and_air_temperature():
    start = datetime(2025, 3, 20, 12, 0, tzinfo=timezone(timedelta(hours=7)))
    interval = AnalysisInterval(start=start, end=start + timedelta(minutes=1))
    sea_level = Site(
        latitude_deg=13.0,
        longitude_deg=100.0,
        timezone="Asia/Bangkok",
        altitude_m=0,
        temperature_c=12,
    )
    elevated_site = Site(
        latitude_deg=13.0,
        longitude_deg=100.0,
        timezone="Asia/Bangkok",
        altitude_m=10,
        temperature_c=25,
    )

    sea_level_row = compute_solar_series(sea_level, interval).data.iloc[0]
    elevated_row = compute_solar_series(elevated_site, interval).data.iloc[0]

    assert sea_level_row["apparent_elevation"] != elevated_row["apparent_elevation"]
    assert sea_level_row["dni"] != elevated_row["dni"]


def test_solar_series_uses_explicit_linke_turbidity():
    site = Site(
        latitude_deg=13.0,
        longitude_deg=100.0,
        timezone="Asia/Bangkok",
        altitude_m=10,
        temperature_c=25,
        linke_turbidity=3.5,
    )
    start = datetime(2025, 3, 20, 12, 0, tzinfo=timezone(timedelta(hours=7)))
    interval = AnalysisInterval(start=start, end=start + timedelta(minutes=1))
    result = compute_solar_series(site, interval).data
    location = pvlib.location.Location(
        site.latitude_deg,
        site.longitude_deg,
        tz=site.timezone,
        altitude=site.altitude_m,
    )
    expected = location.get_clearsky(
        pd.DatetimeIndex(result.index),
        model="ineichen",
        linke_turbidity=3.5,
    )["dni"].iloc[0]
    other_turbidity = location.get_clearsky(
        pd.DatetimeIndex(result.index),
        model="ineichen",
        linke_turbidity=5.0,
    )["dni"].iloc[0]

    assert result["dni"].iloc[0] == expected
    assert result["dni"].iloc[0] != other_turbidity


def test_parallel_solar_inputs_match_serial_results(monkeypatch):
    site = Site(
        latitude_deg=13.0,
        longitude_deg=100.0,
        timezone="Asia/Bangkok",
        altitude_m=10,
        temperature_c=25,
        linke_turbidity=3.5,
    )
    start = datetime(2025, 3, 20, 6, 0, tzinfo=timezone(timedelta(hours=7)))
    interval = AnalysisInterval(start=start, end=start + timedelta(minutes=30))

    solar_module._compute_solar_series_cached.cache_clear()
    monkeypatch.setattr(solar_module, "PARALLEL_SOLAR_SAMPLE_THRESHOLD", 100)
    serial = compute_solar_series(site, interval).data
    solar_module._compute_solar_series_cached.cache_clear()
    monkeypatch.setattr(solar_module, "PARALLEL_SOLAR_SAMPLE_THRESHOLD", 0)
    parallel = compute_solar_series(site, interval).data

    assert_frame_equal(parallel, serial, check_exact=True)


def test_solar_series_reuses_cached_inputs_without_exposing_mutable_cache():
    site = Site(latitude_deg=13.0, longitude_deg=100.0, timezone="Asia/Bangkok")
    start = datetime(2025, 3, 20, 6, 0, tzinfo=timezone(timedelta(hours=7)))
    interval = AnalysisInterval(start=start, end=start + timedelta(minutes=5))
    solar_module._compute_solar_series_cached.cache_clear()

    first = compute_solar_series(site, interval).data
    first.loc[first.index[0], "dni"] = -1
    second = compute_solar_series(site, interval).data

    assert second.loc[second.index[0], "dni"] != -1
    assert solar_module._compute_solar_series_cached.cache_info().hits == 1
