def context(items, t):
    """Only observations available at decision time; event dates remain nullable."""
    valid = [r for r in items if 0 <= t - r["published"] < 86400 and r["observed"] <= t]
    stress = any(
        r["category"] in ("Инцидент безопасности", "Банкротство", "Ставки")
        for r in valid
    )
    return dict(
        status="news_stress" if stress else "observed" if valid else "unknown",
        items=[
            {k: r[k] for k in ("source", "category", "published", "assets", "link")}
            for r in valid[:3]
        ],
    )
