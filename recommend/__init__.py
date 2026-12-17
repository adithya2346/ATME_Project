"""ENERGIX AI Recommendations package."""

from recommend.engine import RecommendationDataError, generate_recommendations
from recommend.savings import (
    SavingsValidationError,
    calculate_co2_reduction_kg,
    calculate_energy_savings_kwh,
    calculate_financial_savings_inr,
    estimate_savings,
)

__all__ = [
    "RecommendationDataError",
    "SavingsValidationError",
    "calculate_co2_reduction_kg",
    "calculate_energy_savings_kwh",
    "calculate_financial_savings_inr",
    "estimate_savings",
    "generate_recommendations",
]
