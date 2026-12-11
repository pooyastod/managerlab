import pandas as pd, numpy as np
def load():
    m = pd.read_csv("data/matches.csv.gz", low_memory=False, parse_dates=["match_date"])
    m = m[m.canonical_match_id.isna()].copy()
    lg = m[m.competition_type == "league"]
    # a club's league (country, tier) per season, from its league matches
    t = pd.concat([lg[["season","country","tier","home_id"]].rename(columns={"home_id":"club_id"}), lg[["season","country","tier","away_id"]].rename(columns={"away_id":"club_id"})])
    t = t.groupby(["club_id","season"]).agg(country=("country","first"), tier=("tier", lambda x: x.mode().iloc[0]), n=("tier","size")).reset_index()
    return m, t
if __name__ == "__main__":
    m, t = load()
    print(t.groupby(["country","tier"]).size())
    c = m[m.competition_type != "league"]
    tt = t.set_index(["club_id","season"])
    for side in ("home","away"):
        k = pd.MultiIndex.from_arrays([c[f"{side}_id"], c.season])
        c = c.assign(**{f"{side}_country": tt.country.reindex(k).values, f"{side}_tier": tt.tier.reindex(k).values})
    x = c.dropna(subset=["home_tier","away_tier"])
    same = x[x.home_country == x.away_country]
    print("cup matches with both clubs in our leagues:", len(x), " same country:", len(same), " cross-tier:", (same.home_tier != same.away_tier).sum())
    print(same[same.home_tier != same.away_tier].groupby(["home_country"]).size())
    print("international (different countries):", (x.home_country != x.away_country).sum())
    print("cup matches with a club outside our leagues:", len(c) - len(x))
