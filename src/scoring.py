from .config import CONFIG


def score(evidence, *, fresh, consistent):
    weights = CONFIG["weights"]
    if not fresh or not consistent or set(evidence)!=set(weights) or sum(weights.values())!=100:
        return None
    if any(not 0<=value<=1 for value in evidence.values()):
        return None
    return round(sum(weights[key]*value for key,value in evidence.items()))
