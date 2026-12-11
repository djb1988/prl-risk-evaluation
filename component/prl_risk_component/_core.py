"""Validated, dependency-light calculations for Portfolio Risk Labs."""
from math import isfinite

SCENARIOS = {"Broad market selloff", "Technology drawdown", "Rates shock", "Inflation shock", "Custom scenario"}

def normalize_holdings(rows):
    clean=[]
    for i,row in enumerate(rows,1):
        ticker=str(row.get("Ticker","")).strip().upper()
        try: shares=float(row["Shares"]); price=float(row["Price"])
        except (KeyError,TypeError,ValueError): raise ValueError(f"Row {i}: Shares and Price must be numeric.")
        if not ticker: raise ValueError(f"Row {i}: Ticker cannot be blank.")
        if not isfinite(shares) or not isfinite(price): raise ValueError(f"Row {i}: Shares and Price must be finite.")
        if shares<=0 or price<=0: raise ValueError(f"Row {i}: Shares and Price must be positive.")
        value=shares*price
        if not isfinite(value): raise ValueError(f"Row {i}: calculated market value is not finite.")
        sector=str(row.get("Sector") or "Unclassified").strip() or "Unclassified"
        clean.append({"Ticker":ticker,"Shares":shares,"Price":price,"Sector":sector,"Market Value":value})
    if not clean: raise ValueError("At least one valid position is required.")
    total=sum(x["Market Value"] for x in clean)
    if not isfinite(total) or total<=0: raise ValueError("Portfolio total must be finite and positive.")
    for x in clean: x["Weight"]=x["Market Value"]/total
    return clean

def concentration(weights):
    values=[float(w) for w in weights]
    if not values or any(not isfinite(w) or w<0 for w in values): raise ValueError("Weights must be non-empty and finite, non-negative.")
    total=sum(values)
    if not isfinite(total) or total<=0: raise ValueError("Weights must sum to a positive finite value.")
    return sum((w/total)**2 for w in values)

def scenario_position_shocks(sectors, scenario, shock):
    try: shock=float(shock)
    except (TypeError,ValueError): raise ValueError("Shock must be numeric between -100% and +100%.")
    if not isfinite(shock) or shock < -1 or shock > 1: raise ValueError("Shock must be between -100% and +100%.")
    if scenario=="Technology drawdown": return [shock if "tech" in str(s).lower() else shock*0.35 for s in sectors]
    if scenario=="Rates shock": return [shock if any(k in str(s).lower() for k in ("bond","fixed","treasury")) else shock*0.15 for s in sectors]
    if scenario not in SCENARIOS: raise ValueError(f"Unknown scenario: {scenario}")
    return [shock for _ in sectors]

def stress_values(market_values, sectors, scenario, shock):
    if len(market_values)!=len(sectors): raise ValueError("Market values and sectors must have equal lengths.")
    vals=[]
    for v in market_values:
        try: v=float(v)
        except (TypeError,ValueError): raise ValueError("Market values must be numeric.")
        if not isfinite(v) or v<0: raise ValueError("Market values must be finite and non-negative.")
        vals.append(v)
    return [v*s for v,s in zip(vals,scenario_position_shocks(sectors,scenario,shock))]
