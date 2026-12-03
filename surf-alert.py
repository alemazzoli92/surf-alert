"""Send a daily push alert when the configured surf conditions look suitable."""

import os
import sys
from datetime import datetime

import requests


def required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise SystemExit(f"Missing required setting: {name}")
    return value


def main() -> None:
    latitude = required("SURF_LATITUDE")
    longitude = required("SURF_LONGITUDE")
    topic = required("NTFY_TOPIC")
    min_height = float(os.getenv("MIN_WAVE_HEIGHT_M", "0.7"))
    max_height = float(os.getenv("MAX_WAVE_HEIGHT_M", "2.5"))
    min_period = float(os.getenv("MIN_WAVE_PERIOD_S", "8"))
    max_wind = float(os.getenv("MAX_WIND_KMH", "20"))

    response = requests.get(
        "https://marine-api.open-meteo.com/v1/marine",
        params={
            "latitude": latitude,
            "longitude": longitude,
            "hourly": "wave_height,wave_period",
            "forecast_days": 2,
            "timezone": "auto",
        },
        timeout=30,
    )
    response.raise_for_status()
    marine = response.json()["hourly"]

    weather_response = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": latitude,
            "longitude": longitude,
            "hourly": "wind_speed_10m",
            "forecast_days": 2,
            "timezone": "auto",
        },
        timeout=30,
    )
    weather_response.raise_for_status()
    wind = weather_response.json()["hourly"]

    times = marine["time"]
    suitable = []
    for i, time in enumerate(times):
        height = marine["wave_height"][i]
        period = marine["wave_period"][i]
        wind_speed = wind["wind_speed_10m"][i]
        if (
            height is not None
            and period is not None
            and wind_speed is not None
            and min_height <= height <= max_height
            and period >= min_period
            and wind_speed <= max_wind
        ):
            suitable.append((time, height, period, wind_speed))

    if not suitable:
        print("No suitable forecast window found.")
        return

    # Report the best window: longest period, then lightest wind.
    best = max(suitable, key=lambda row: (row[2], -row[3]))
    local_time = datetime.fromisoformat(best[0]).strftime("%a %d/%m, %H:%M")
    message = (
        f"Possibile finestra da surf: {local_time} — "
        f"onde {best[1]:.1f} m, periodo {best[2]:.0f} s, "
        f"vento {best[3]:.0f} km/h.\n"
        "Previsione indicativa: controlla lo spot e le condizioni locali."
    )
    result = requests.post(
        f"https://ntfy.sh/{topic}",
        data=message.encode("utf-8"),
        headers={"Title": "Surf alert", "Priority": "default", "Tags": "ocean"},
        timeout=30,
    )
    result.raise_for_status()
    print(message)


if __name__ == "__main__":
    try:
        main()
    except requests.RequestException as exc:
        print(f"Request failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
