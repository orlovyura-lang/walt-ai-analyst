def settlement(side, entry, exit_price, qty, funding, cfg):
    gross = side*(exit_price-entry)*qty
    turnover = (entry+exit_price)*qty
    fees = turnover*cfg["fee"]
    slip = turnover*cfg["slippage"]
    return gross-fees-slip-funding, fees, slip
