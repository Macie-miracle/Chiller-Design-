"""Fitting and valve loss coefficients.

These K values are GENERIC_SAMPLE typical values in the range published in
ASHRAE Handbook - Fundamentals Ch. 22 (Table 'Fitting loss coefficients') for
screwed/welded steel fittings in turbulent flow. They are editable library
data, not manufacturer data; replace them with project data where available.
"""

GENERIC_K = {
    "elbow_90": 0.3,
    "tee_branch": 1.0,
    "tee_run": 0.2,
    "reducer": 0.1,
    "butterfly_valve": 0.5,
    "gate_valve": 0.15,
    "check_valve": 2.0,
    "strainer": 2.5,
    "entry_exit": 1.5,
}
SOURCE = "GENERIC_SAMPLE: typical K values, ASHRAE Fundamentals Ch. 22 range"


def minor_loss(k_total: float, rho: float, v: float) -> float:
    """dp = K rho v^2 / 2 (Pa)."""
    return k_total * rho * v**2 / 2.0
