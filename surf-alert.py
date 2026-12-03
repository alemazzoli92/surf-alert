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


def setting(name: str, default: str) -> float:
    # GitHub passes an empty string when an optional repository variable is absent.
    return float(os.getenv(name) or default)


def main() -> None:
    latitude = required("SURF_LATITUDE")
    longitude = required("SURF_LONGITUDE")
    topic = required("NTFY_TOPIC")
    min_height = setting("MIN_WAVE_HEIGHT_M", "0.5")
    max_wind = setting("MAX_WIND_KMH", "20")
    max_offshore_wind = 25
    max_scirocco_wind = 15
    max_libeccio_wind = 25

    response = requests.get(
        "https://marine-api.open-meteo.com/v1/marine",
        params={
            "latitude": latitude,
            "longitude": longitude,
            "hourly": (
                "wave_height,wave_period,wave_direction,"
                "swell_wave_height,swell_wave_period,swell_wave_direction,"
                "wind_wave_height,wind_wave_period,wind_wave_direction"
            ),
            "forecast_days": 2,
            "timezone": "auto",
            "cell_selection": "sea",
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
            "hourly": "wind_speed_10m,wind_direction_10m",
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
        swell_height = marine["swell_wave_height"][i]
        swell_period = marine["swell_wave_period"][i]
        swell_direction = marine["swell_wave_direction"][i]
        wind_wave_height = marine["wind_wave_height"][i]
        wind_wave_direction = marine["wind_wave_direction"][i]
        wind_speed = wind["wind_speed_10m"][i]
        wind_direction = wind["wind_direction_10m"][i]
        # Ostia can receive active S-W swell or wind-driven waves. Wave
        # directions are bearings the waves come from. No minimum period is
        # used; period is included in the alert as context only.
        swell_active = (
            swell_height is not None
            and swell_height >= 0.25
            and swell_direction is not None
            and 180 <= swell_direction <= 280
        )
        wind_sea_active = (
            wind_wave_height is not None
            and wind_wave_height >= 0.3
            and wind_wave_direction is not None
            and 180 <= wind_wave_direction <= 280
        )

        # Local rules supplied by the surfer: Scirocco is poor at Ostia,
        # Libeccio can still produce surf, and stronger offshore wind is
        # allowed up to a higher cap. Bearings indicate where wind comes from.
        if wind_direction is None:
            wind_limit = max_wind
        elif 100 <= wind_direction <= 160:  # Scirocco, SE
            wind_limit = max_scirocco_wind
        elif 190 <= wind_direction <= 260:  # Libeccio, SW
            wind_limit = max_libeccio_wind
        elif 15 <= wind_direction <= 90 or wind_direction >= 330:  # offshore
            wind_limit = max_offshore_wind
        else:
            wind_limit = max_wind

        if (
            height is not None
            and wind_speed is not None
            and height >= min_height
            and (swell_active or wind_sea_active)
            and wind_speed <= wind_limit
        ):
            suitable.append(
                (
                    time,
                    height,
                    period,
                    wind_speed,
                    swell_height,
                    swell_period,
                    swell_direction,
                    wind_wave_height,
                    wind_wave_direction,
                    wind_direction,
                )
            )

    if not suitable:
        print("No suitable forecast window found.")
        return

    # Prefer the lightest wind, then smaller waves; period is only informative.
    best = max(suitable, key=lambda row: (-row[3], -row[1], row[2] or 0))
    local_time = datetime.fromisoformat(best[0]).strftime("%a %d/%m, %H:%M")
    total_period_text = "n/d" if best[2] is None else f"{best[2]:.0f} s"
    wind_direction_text = "n/d" if best[9] is None else f"{best[9]:.0f}°"
    swell_direction_text = "n/d" if best[6] is None else f"{best[6]:.0f}°"
    wind_wave_direction_text = "n/d" if best[8] is None else f"{best[8]:.0f}°"
    swell_height_text = "n/d" if best[4] is None else f"{best[4]:.1f} m"
    swell_period_text = "n/d" if best[5] is None else f"{best[5]:.0f} s"
    wind_wave_height_text = "n/d" if best[7] is None else f"{best[7]:.1f} m"
    message = (
        f"Possibile finestra da surf: {local_time} — "
        f"mare totale {best[1]:.1f} m (periodo {total_period_text}), "
        f"vento {best[3]:.0f} km/h.\n"
        f"Swell {swell_height_text}, periodo {swell_period_text}, "
        f"direzione {swell_direction_text}.\n"
        f"Mare da vento {wind_wave_height_text}, direzione {wind_wave_direction_text}; "
        f"vento da {wind_direction_text}.\n"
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

