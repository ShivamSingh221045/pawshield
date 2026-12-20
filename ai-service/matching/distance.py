"""Haversine great-circle distance calculation in kilometers."""

from __future__ import annotations

import math

from weather.provider import validate_coordinates

EARTH_RADIUS_KM = 6371.0088


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return great-circle distance in kilometers between two validated coordinates."""
    a_lat, a_lon = validate_coordinates(lat1, lon1)
    b_lat, b_lon = validate_coordinates(lat2, lon2)

    phi1 = math.radians(a_lat)
    phi2 = math.radians(b_lat)
    d_phi = math.radians(b_lat - a_lat)
    d_lambda = math.radians(b_lon - a_lon)

    sin_half_phi = math.sin(d_phi / 2.0)
    sin_half_lam = math.sin(d_lambda / 2.0)
    a = sin_half_phi * sin_half_phi + math.cos(phi1) * math.cos(phi2) * sin_half_lam * sin_half_lam
    a = min(1.0, max(0.0, a))
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_KM * c
