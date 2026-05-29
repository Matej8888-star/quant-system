"""Chan theory scoring factors."""
def compute_chan_factors(signal: dict, sq: dict, divergence: dict | None) -> dict:
    """Compute Chan theory sub-scores (0-100 scale)."""
    factors = {}

    # Signal type bonus
    type_map = {"BP3": 100, "BP2": 80, "BP1": 65, "BP3_LATE": 50, "NONE": 0}
    factors["signal_type_score"] = type_map.get(signal.get("type", "NONE"), 0)

    # Signal confidence
    factors["signal_confidence"] = signal.get("confidence", 0) * 100

    # Structure quality
    factors["structure_quality"] = sq.get("total", 0)

    # Divergence bonus
    factors["divergence_score"] = 0
    if divergence and divergence.get("type") == "bottom":
        factors["divergence_score"] = divergence.get("strength", 0) * 100

    # Weighted combination
    factors["chan_total"] = round(
        factors["signal_type_score"] * 0.30
        + factors["signal_confidence"] * 0.25
        + factors["structure_quality"] * 0.30
        + factors["divergence_score"] * 0.15
    )
    return factors
