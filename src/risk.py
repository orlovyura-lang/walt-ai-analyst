def quantity(balance, price, distance, remaining, cfg):
    budget = min(balance*cfg["risk"], balance*cfg["aggregate_risk"], remaining)
    costs = (2*price+distance)*(cfg["fee"]+cfg["slippage"])
    return max(0, min(budget/(distance+costs), balance/(price*(1+cfg["fee"]))))
