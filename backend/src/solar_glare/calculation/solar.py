from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import pandas as pd
import pvlib

from solar_glare.domain.studies import AnalysisInterval, Site

PARALLEL_SOLAR_SAMPLE_THRESHOLD = 10_000


@dataclass(frozen=True)
class SolarSeries:
    """Shared per-minute solar position and clear-sky DNI for one study site."""

    data: pd.DataFrame


def compute_reference_sun_paths(
    site: Site,
    years: list[int],
) -> list[dict[str, object]]:
    timezone = ZoneInfo(site.timezone)
    paths: list[dict[str, object]] = []
    for year in sorted(set(years)):
        for month, day in ((3, 21), (6, 21), (12, 21)):
            start = datetime(year, month, day, tzinfo=timezone)
            end = start + timedelta(days=1)
            times = pd.date_range(start=start, end=end, freq="5min", inclusive="left")
            position = pvlib.solarposition.get_solarposition(
                times,
                latitude=site.latitude_deg,
                longitude=site.longitude_deg,
                altitude=site.altitude_m,
                temperature=site.temperature_c,
                method="nrel_numpy",
            )
            points: list[dict[str, object]] = []
            for timestamp, row in position.iterrows():
                elevation = float(row["apparent_elevation"])
                if elevation > 0:
                    points.append(
                        {
                            "timestamp": timestamp.isoformat(),
                            "day_of_year": int(timestamp.dayofyear),
                            "azimuth_deg": float(row["azimuth"]),
                            "elevation_deg": elevation,
                        }
                    )
            paths.append(
                {
                    "date": start.strftime("%Y-%m-%d"),
                    "points": points,
                }
            )
    return paths


@lru_cache(maxsize=2)
def _compute_solar_series_cached(
    latitude_deg: float,
    longitude_deg: float,
    timezone_name: str,
    altitude_m: float,
    temperature_c: float,
    linke_turbidity: float | None,
    start_value: datetime,
    end_value: datetime,
) -> pd.DataFrame:
    timezone = ZoneInfo(timezone_name)
    start = start_value.astimezone(timezone)
    end = end_value.astimezone(timezone)
    times = pd.date_range(start=start, end=end, freq="1min", inclusive="left")
    if times.empty:
        raise ValueError("The interval must include at least one full minute")

    location = pvlib.location.Location(
        latitude=latitude_deg,
        longitude=longitude_deg,
        tz=timezone_name,
        altitude=altitude_m,
    )
    clearsky_options = (
        {"linke_turbidity": linke_turbidity}
        if linke_turbidity is not None
        else {}
    )

    def compute_position():
        return pvlib.solarposition.get_solarposition(
            times,
            latitude=latitude_deg,
            longitude=longitude_deg,
            altitude=altitude_m,
            temperature=temperature_c,
            method="nrel_numpy",
        )

    def compute_irradiance():
        return location.get_clearsky(times, model="ineichen", **clearsky_options)

    if len(times) >= PARALLEL_SOLAR_SAMPLE_THRESHOLD:
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="solar-input") as pool:
            position_future = pool.submit(compute_position)
            irradiance_future = pool.submit(compute_irradiance)
            position = position_future.result()
            irradiance = irradiance_future.result()
    else:
        position = compute_position()
        irradiance = compute_irradiance()
    data = position[["apparent_zenith", "azimuth", "apparent_elevation"]].join(
        irradiance[["dni", "ghi", "dhi"]]
    )
    data.index.name = "timestamp"
    return data


def compute_solar_series(site: Site, interval: AnalysisInterval) -> SolarSeries:
    """Compute one cached solar-position/DNI row per minute."""
    data = _compute_solar_series_cached(
        site.latitude_deg,
        site.longitude_deg,
        site.timezone,
        site.altitude_m,
        site.temperature_c,
        site.linke_turbidity,
        interval.start,
        interval.end,
    )
    return SolarSeries(data=data.copy(deep=True))
