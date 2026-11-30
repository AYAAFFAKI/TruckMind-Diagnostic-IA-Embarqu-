"""geo.py — Géométrie simple (projection équirectangulaire) pour l'écart au trajet."""
import math


def _k(it):
    lat0 = math.radians((it["lat_depart"] + it["lat_arrivee"]) / 2)
    return 111.32 * math.cos(lat0), 110.57   # km par degré (lon, lat)


def decaler_position(lat, lon, it, ecart_km):
    """Décale (lat, lon) de `ecart_km` perpendiculairement à la route."""
    if not ecart_km:
        return lat, lon
    kx, ky = _k(it)
    dx = (it["lon_arrivee"] - it["lon_depart"]) * kx
    dy = (it["lat_arrivee"] - it["lat_depart"]) * ky
    n = math.hypot(dx, dy) or 1.0
    px, py = -dy / n, dx / n
    return lat + py * ecart_km / ky, lon + px * ecart_km / kx


def ecart_au_trajet_km(lat, lon, it):
    """Distance (km) entre la position et le segment origine → destination."""
    kx, ky = _k(it)
    ax, ay = it["lon_depart"] * kx, it["lat_depart"] * ky
    bx, by = it["lon_arrivee"] * kx, it["lat_arrivee"] * ky
    px, py = lon * kx, lat * ky
    dx, dy = bx - ax, by - ay
    d2 = dx * dx + dy * dy or 1.0
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / d2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))
