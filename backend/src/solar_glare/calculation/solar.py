from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import pvlib

from solar_glare.domain.studies import AnalysisInterval, Site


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


def compute_solar_series(site: Site, interval: AnalysisInterval) -> SolarSeries:
    """Compute one solar-position/DNI row per minute; interval end is exclusive."""
    timezone = ZoneInfo(site.timezone)
    start = interval.start.astimezone(timezone)
    end = interval.end.astimezone(timezone)
    times = pd.date_range(start=start, end=end, freq="1min", inclusive="left")
    if times.empty:
        raise ValueError("The interval must include at least one full minute")

    location = pvlib.location.Location(
        latitude=site.latitude_deg,
        longitude=site.longitude_deg,
        tz=site.timezone,
        altitude=site.altitude_m,
    )
    position = pvlib.solarposition.get_solarposition(
        times,
        latitude=site.latitude_deg,
        longitude=site.longitude_deg,
        altitude=site.altitude_m,
        temperature=site.temperature_c,
        method="nrel_numpy",
    )
    clearsky_options = (
        {"linke_turbidity": site.linke_turbidity}
        if site.linke_turbidity is not None
        else {}
    )
    irradiance = location.get_clearsky(times, model="ineichen", **clearsky_options)
    data = position[["apparent_zenith", "azimuth", "apparent_elevation"]].join(
        irradiance[["dni", "ghi", "dhi"]]
    )
    data.index.name = "timestamp"
    return SolarSeries(data=data)
