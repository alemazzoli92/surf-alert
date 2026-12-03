"""Send a daily Ostia surf alert based on agreement among three model pairs."""

import os
import sys
from datetime import datetime

import requests


MODEL_PAIRS = (
    ("DWD", "dwd_ewam", "icon_eu"),
    ("Météo-France", "meteofrance_wave", "meteofrance_arpege_europe"),
    ("ECMWF", "ecmwf_wam", "ecmwf_ifs025"),
)

MARINE_VARIABLES = (
    "wave_height,wave_period,wave_direction,"
    "swell_wave_height,swell_wave_period,swell_wave_direction,"
    "wind_wave_height,wind_wave_period,wind_wave_direction"
)
WIND_VARIABLES = "wind_speed_10m,wind_direction_10m,wind_gusts_10m"


def required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise SystemExit(f"Missing required setting: {name}")
    return value


def setting(name: str, default: str) -> float:
    # GitHub passes an empty string when an optional repository variable is absent.
    return float(os.getenv(name) or default)


def fetch_hourly(url: str, params: dict) -> dict:
    response = requests.get(url, params=params, timeout=45)
    response.raise_for_status()
    return response.json()["hourly"]


def value_at(hourly: dict, variable: str, index: int):
    values = hourly.get(variable, [])
    return values[index] if index < len(values) else None


def is_southwest_component(height, direction, min_component_height: float) -> bool:
    return (
        height is not None
        and height >= min_component_height
        and direction is not None
        and 180 <= direction <= 280
    )


def wind_limit_for_direction(direction, max_wind: float) -> float:
    # Bearings are the direction the wind comes from.
    if direction is None:
        return max_wind
    if 100 <= direction <= 160:  # Scirocco from the SE
        return 15
    if 190 <= direction <= 260:  # Libeccio from the SW
        return 25
    if 15 <= direction <= 90 or direction >= 330:  # offshore from land
        return 25
    return max_wind


def evaluate_opportunity(
    marine: dict,
    wind: dict,
    marine_index: int,
    wind_index: int,
    min_height: float,
    max_wind: float,
):
    total_height = value_at(marine, "wave_height", marine_index)
    total_period = value_at(marine, "wave_period", marine_index)
    swell_height = value_at(marine, "swell_wave_height", marine_index)
    swell_period = value_at(marine, "swell_wave_period", marine_index)
    swell_direction = value_at(marine, "swell_wave_direction", marine_index)
    wind_wave_height = value_at(marine, "wind_wave_height", marine_index)
    wind_wave_direction = value_at(marine, "wind_wave_direction", marine_index)
    wind_speed = value_at(wind, "wind_speed_10m", wind_index)
    wind_direction = value_at(wind, "wind_direction_10m", wind_index)
    wind_gust = value_at(wind, "wind_gusts_10m", wind_index)

    sea_active = (
        is_southwest_component(swell_height, swell_direction, 0.25)
        or is_southwest_component(wind_wave_height, wind_wave_direction, 0.3)
    )
    wind_limit = wind_limit_for_direction(wind_direction, max_wind)

    if (
        total_height is None
        or total_height < min_height
        or wind_speed is None
        or wind_speed > wind_limit
        or not sea_active
    ):
        return None

    return {
        "wave_height": total_height,
        "wave_period": total_period,
        "swell_height": swell_height,
        "swell_period": swell_period,
        "swell_direction": swell_direction,
        "wind_wave_height": wind_wave_height,
        "wind_wave_direction": wind_wave_direction,
        "wind_speed": wind_speed,
        "wind_direction": wind_direction,
        "wind_gust": wind_gust,
    }


def format_value(value, unit: str, precision: int = 0) -> str:
    if value is None:
        return "n/d"
    return f"{value:.{precision}f}{unit}"


def main() -> None:
    latitude = required("SURF_LATITUDE")
    longitude = required("SURF_LONGITUDE")
    topic = required("NTFY_TOPIC")
    min_height = setting("MIN_WAVE_HEIGHT_M", "0.5")
    max_wind = setting("MAX_WIND_KMH", "20")

    marine_by_model = {}
    wind_by_model = {}
    times_by_model = {}
    failed_models = []

    for label, marine_model, wind_model in MODEL_PAIRS:
        try:
            marine = fetch_hourly(
                "https://marine-api.open-meteo.com/v1/marine",
                {
                    "latitude": latitude,
                    "longitude": longitude,
                    "hourly": MARINE_VARIABLES,
                    "forecast_days": 2,
                    "timezone": "auto",
                    "cell_selection": "sea",
                    "models": marine_model,
                },
            )
            wind = fetch_hourly(
                "https://api.open-meteo.com/v1/forecast",
                {
                    "latitude": latitude,
                    "longitude": longitude,
                    "hourly": WIND_VARIABLES,
                    "forecast_days": 2,
                    "timezone": "auto",
                    "cell_selection": "sea",
                    "models": wind_model,
                },
            )
            marine_by_model[label] = marine
            wind_by_model[label] = wind
            times_by_model[label] = set(marine["time"]) & set(wind["time"])
            print(f"Loaded forecast pair: {label}")
        except (requests.RequestException, KeyError, ValueError) as exc:
            failed_models.append(label)
            print(f"Forecast pair unavailable ({label}): {exc}", file=sys.stderr)

    if not marine_by_model:
        raise SystemExit("No marine forecast model could be loaded.")

    all_times = sorted(set.union(*times_by_model.values()))
    opportunities = []
    for time in all_times:
        hits = []
        for label, _, _ in MODEL_PAIRS:
            if label not in marine_by_model or time not in times_by_model[label]:
                continue
            marine = marine_by_model[label]
            wind = wind_by_model[label]
            marine_index = marine["time"].index(time)
            wind_index = wind["time"].index(time)
            opportunity = evaluate_opportunity(
                marine, wind, marine_index, wind_index, min_height, max_wind
            )
            if opportunity is not None:
                hits.append((label, opportunity))
        if hits:
            opportunities.append((time, hits))

    if not opportunities:
        print("No model forecast a suitable Ostia window in the next 48 hours.")
        if failed_models:
            print("Unavailable model pairs: " + ", ".join(failed_models))
        return

    # Alert even on one model's signal. Prefer the strongest model agreement,
    # then the lightest wind; the period is shown but is not a filter.
    best_time, best_hits = max(
        opportunities,
        key=lambda item: (
            len(item[1]),
            -sum(hit[1]["wind_speed"] for hit in item[1]) / len(item[1]),
        ),
    )
    agreement = len(best_hits)
    labels = {1: "BASSA", 2: "INTERMEDIA", 3: "OTTIMA"}
    local_time = datetime.fromisoformat(best_time).strftime("%a %d/%m, %H:%M")
    lines = [
        f"Possibile finestra da surf a Ostia: {local_time}",
        f"Attendibilità {agreement}/3 — {labels[agreement]} (accordo tra modelli)",
    ]

    for model_label, details in best_hits:
        swell_dir = format_value(details["swell_direction"], "°")
        wind_dir = format_value(details["wind_direction"], "°")
        gust_text = format_value(details["wind_gust"], " km/h")
        swell_text = format_value(details["swell_height"], " m", 1)
        swell_period_text = format_value(details["swell_period"], " s")
        wave_period_text = format_value(details["wave_period"], " s")
        wind_wave_text = format_value(details["wind_wave_height"], " m", 1)
        wind_wave_dir = format_value(details["wind_wave_direction"], "°")
        lines.append(
            f"{model_label}: mare {details['wave_height']:.1f} m "
            f"(periodo {wave_period_text}); swell {swell_text} "
            f"/ {swell_period_text} da {swell_dir}; mare da vento "
            f"{wind_wave_text} da {wind_wave_dir}; "
            f"vento {details['wind_speed']:.0f} km/h da {wind_dir} "
            f"(raffiche {gust_text})"
        )

    lines.append(
        "Indice basato sul numero di modelli concordi, non è una probabilità verificata."
    )
    lines.append("Dati: DWD, Météo-France, ECMWF tramite Open-Meteo. Verifica il mare sul posto.")
    if failed_models:
        lines.append("Modelli non disponibili: " + ", ".join(failed_models))
    message = "\n".join(lines)

    result = requests.post(
        f"https://ntfy.sh/{topic}",
        data=message.encode("utf-8"),
        headers={"Title": f"Surf alert Ostia — attendibilità {agreement}/3", "Priority": "default", "Tags": "ocean"},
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
