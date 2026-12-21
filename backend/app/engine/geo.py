"""Deterministic distance / travel-time model. Estimates only — labelled as such in every API output."""
import math

# Fictional-but-real-geography network nodes (lat, lon)
CITIES: dict[str, tuple[float, float]] = {
    "Warszawa": (52.2297, 21.0122),
    "Łódź": (51.7592, 19.4560),
    "Stryków": (51.9020, 19.6040),   # big logistics hub near Łódź (A1/A2 junction)
    "Poznań": (52.4064, 16.9252),
    "Wrocław": (51.1079, 17.0385),
    "Katowice": (50.2649, 19.0238),
    "Kraków": (50.0647, 19.9450),
    "Gdańsk": (54.3520, 18.6466),
    "Szczecin": (53.4285, 14.5528),
    "Piotrków Trybunalski": (51.4052, 19.7030),
    "Świecko": (52.3115, 14.5960),   # PL/DE border crossing (A2)
    "Berlin": (52.5200, 13.4050),
    "Leipzig": (51.3397, 12.3731),
    "Dresden": (51.0504, 13.7373),
    "Hamburg": (53.5511, 9.9937),
    "Frankfurt (Oder)": (52.3471, 14.5506),
    "Hannover": (52.3759, 9.7320),
    "Nürnberg": (49.4521, 11.0767),
}

# Polish inflected forms / alternative spellings → canonical name (for location understanding)
CITY_ALIASES: dict[str, str] = {
    "warszawa": "Warszawa", "warszawy": "Warszawa", "warszawie": "Warszawa", "warsaw": "Warszawa",
    "łódź": "Łódź", "lodz": "Łódź", "łodzi": "Łódź", "lodzi": "Łódź", "łodzią": "Łódź",
    "stryków": "Stryków", "strykow": "Stryków", "strykowa": "Stryków", "strykowie": "Stryków",
    "poznań": "Poznań", "poznan": "Poznań", "poznania": "Poznań", "poznaniu": "Poznań",
    "wrocław": "Wrocław", "wroclaw": "Wrocław", "wrocławia": "Wrocław", "wrocławiu": "Wrocław",
    "katowice": "Katowice", "katowic": "Katowice", "katowicach": "Katowice",
    "kraków": "Kraków", "krakow": "Kraków", "krakowa": "Kraków", "krakowie": "Kraków", "cracow": "Kraków",
    "gdańsk": "Gdańsk", "gdansk": "Gdańsk", "gdańska": "Gdańsk", "gdańsku": "Gdańsk",
    "szczecin": "Szczecin", "szczecina": "Szczecin", "szczecinie": "Szczecin",
    "piotrków": "Piotrków Trybunalski", "piotrkowa": "Piotrków Trybunalski", "piotrkowie": "Piotrków Trybunalski",
    "świecko": "Świecko", "swiecko": "Świecko", "świecku": "Świecko",
    "berlin": "Berlin", "berlina": "Berlin", "berlinie": "Berlin",
    "leipzig": "Leipzig", "lipsk": "Leipzig", "lipska": "Leipzig", "lipsku": "Leipzig",
    "dresden": "Dresden", "drezno": "Dresden", "drezna": "Dresden", "dreźnie": "Dresden",
    "hamburg": "Hamburg", "hamburga": "Hamburg", "hamburgu": "Hamburg",
    "frankfurt": "Frankfurt (Oder)",
    "hannover": "Hannover", "hanower": "Hannover",
    "nürnberg": "Nürnberg", "nurnberg": "Nürnberg", "nuremberg": "Nürnberg", "norymberga": "Nürnberg",
}


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def road_km(a: tuple[float, float], b: tuple[float, float], road_factor: float = 1.25) -> float:
    return round(haversine_km(a, b) * road_factor, 1)


def travel_minutes(a: tuple[float, float], b: tuple[float, float], avg_speed_kmh: float = 68.0,
                   road_factor: float = 1.25) -> int:
    km = road_km(a, b, road_factor)
    return int(math.ceil(km / avg_speed_kmh * 60))


def resolve_city(text: str | None) -> str | None:
    if not text:
        return None
    t = text.strip().lower()
    if t in CITY_ALIASES:
        return CITY_ALIASES[t]
    for k, v in CITIES.items():
        if k.lower() == t:
            return k
    return None
