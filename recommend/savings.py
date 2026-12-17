"""Centralized energy, financial, and CO2 savings calculator for ENERGIX AI.

This module is independent of FastAPI and provides validated, reusable
calculations based on documented assumptions in ``recommend/config.py``.
"""

from __future__ import annotations

import math
from typing import Any

from recommend import config


class SavingsValidationError(ValueError):
    """Raised when a savings input, tariff, or emission factor is invalid."""


def validate_non_negative_number(value: Any, name: str) -> float:
    """Validate that ``value`` is a finite, non-negative real number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SavingsValidationError(f"'{name}' must be a numeric value.")

    numeric = float(value)
    if not math.isfinite(numeric):
        raise SavingsValidationError(f"'{name}' must be a finite number.")

    if numeric < config.MIN_NON_NEGATIVE_VALUE:
        raise SavingsValidationError(f"'{name}' must be non-negative.")

    return numeric


def calculate_energy_savings_kwh(
    excess_kwh: float,
    capture_factor: float = 1.0,
    is_load_shift_only: bool = False,
) -> float:
    """Estimate potential electricity reduction in kWh.

    Peak-load shifting moves demand across time periods rather than reducing
    total electricity consumption, so ``is_load_shift_only=True`` returns ``0.0``.
    """
    valid_excess = validate_non_negative_number(excess_kwh, "excess_kwh")
    valid_factor = validate_non_negative_number(capture_factor, "capture_factor")
    if valid_factor > config.MAX_CAPTURE_FACTOR:
        raise SavingsValidationError(
            f"'capture_factor' must be <= {config.MAX_CAPTURE_FACTOR}."
        )

    if is_load_shift_only or valid_excess == 0.0 or valid_factor == 0.0:
        return 0.0

    return round(valid_excess * valid_factor, config.SAVINGS_DECIMAL_PLACES)


def calculate_financial_savings_inr(
    saving_kwh: float,
    tariff_inr_per_kwh: float = config.ELECTRICITY_TARIFF_INR_PER_KWH,
) -> float:
    """Calculate estimated financial savings in INR: ``saving_kwh * tariff``."""
    valid_kwh = validate_non_negative_number(saving_kwh, "saving_kwh")
    valid_tariff = validate_non_negative_number(tariff_inr_per_kwh, "tariff_inr_per_kwh")
    return round(valid_kwh * valid_tariff, config.SAVINGS_DECIMAL_PLACES)


def calculate_co2_reduction_kg(
    saving_kwh: float,
    emission_factor_kg_per_kwh: float = config.CO2_EMISSION_FACTOR_KG_PER_KWH,
) -> float:
    """Calculate optional estimated CO2 reduction in kg: ``saving_kwh * emission_factor``."""
    valid_kwh = validate_non_negative_number(saving_kwh, "saving_kwh")
    valid_factor = validate_non_negative_number(
        emission_factor_kg_per_kwh, "emission_factor_kg_per_kwh"
    )
    return round(valid_kwh * valid_factor, config.SAVINGS_DECIMAL_PLACES)


def estimate_savings(
    excess_kwh: float,
    capture_factor: float = 1.0,
    tariff_inr_per_kwh: float = config.ELECTRICITY_TARIFF_INR_PER_KWH,
    is_load_shift_only: bool = False,
) -> tuple[float, float]:
    """Compute validated ``(saving_kwh, saving_inr)`` for a recommendation."""
    saving_kwh = calculate_energy_savings_kwh(
        excess_kwh=excess_kwh,
        capture_factor=capture_factor,
        is_load_shift_only=is_load_shift_only,
    )
    saving_inr = calculate_financial_savings_inr(
        saving_kwh=saving_kwh,
        tariff_inr_per_kwh=tariff_inr_per_kwh,
    )
    return saving_kwh, saving_inr
