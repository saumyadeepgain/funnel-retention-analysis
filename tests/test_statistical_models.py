import pytest
import numpy as np
from scipy.stats import chi2_contingency
from sql.data_engine import query

def test_chi_square_device_disparity():
    """
    Validates the core PM insight: Mobile vs. Desktop checkout completion disparity
    is statistically significant (rejecting H0 at alpha = 0.05).
    """
    df = query("""
    SELECT 
        device_category,
        COUNT(DISTINCT CASE WHEN has_added_to_cart = 1 AND has_checkout = 1 THEN user_pseudo_id END) AS proceeded_to_checkout,
        COUNT(DISTINCT CASE WHEN has_added_to_cart = 1 AND has_checkout = 0 THEN user_pseudo_id END) AS dropped_before_checkout
    FROM int_funnel_stages
    WHERE device_category IN ('desktop', 'mobile')
    GROUP BY device_category
    ORDER BY device_category
    """)

    assert len(df) == 2
    
    # Construct 2x2 contingency table
    contingency = [
        [df[df["device_category"] == "desktop"]["proceeded_to_checkout"].iloc[0],
         df[df["device_category"] == "desktop"]["dropped_before_checkout"].iloc[0]],
        [df[df["device_category"] == "mobile"]["proceeded_to_checkout"].iloc[0],
         df[df["device_category"] == "mobile"]["dropped_before_checkout"].iloc[0]]
    ]

    chi2, p_val, dof, expected = chi2_contingency(contingency)
    
    assert dof == 1
    assert p_val < 0.001
    assert chi2 > 100.0

def test_wilson_score_interval():
    """Validates the Wilson score confidence interval calculation."""
    def wilson_ci(k, n, z=1.96):
        if n == 0:
            return 0.0, 0.0
        p = k / n
        denominator = 1 + z**2 / n
        center = (p + z**2 / (2 * n)) / denominator
        half_width = (z * np.sqrt((p * (1 - p) + z**2 / (4 * n)) / n)) / denominator
        return max(0.0, center - half_width), min(1.0, center + half_width)

    # 485 successes out of 1000 trials (~48.5%)
    ci_low, ci_high = wilson_ci(485, 1000)
    assert 0.45 < ci_low < 0.485
    assert 0.485 < ci_high < 0.52
    assert ci_low < ci_high
