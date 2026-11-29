"""Takt time."""


def takt_time(available_minutes: float, demand_units: float) -> float:
    """Available production time divided by the demand in the same period."""
    if demand_units <= 0:
        raise ValueError("demand must be positive")
    if available_minutes <= 0:
        raise ValueError("available time must be positive")
    return available_minutes / demand_units
