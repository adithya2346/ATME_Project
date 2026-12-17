"""Public recommendation rules interface aligned with the team architecture."""

from recommend.engine import (
    RecommendationDataError,
    _rule_night_time_waste,
    _rule_predicted_peak_demand,
    _rule_unusual_spikes,
    _rule_weekend_waste,
    generate_recommendations,
)

__all__ = [
    "RecommendationDataError",
    "_rule_night_time_waste",
    "_rule_predicted_peak_demand",
    "_rule_unusual_spikes",
    "_rule_weekend_waste",
    "generate_recommendations",
]
