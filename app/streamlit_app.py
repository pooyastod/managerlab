import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pandas as pd, plotly.express as px, plotly.graph_objects as go, streamlit as st
from analytics import stats as S
import importlib, app.data as D
D = importlib.reload(D); S = importlib.reload(S)   # pick up edits to app/data.py and analytics/stats.py without restarting Streamlit

st.set_page_config(page_title="Football Manager Analytics", page_icon="⚽", layout="wide")
st.markdown("""<style>
.block-container{padding-top:1.6rem} h1,h2,h3{letter-spacing:-.01em}
div[data-testid="stMetric"]{background:#f6f8fa;border:1px solid #e4e8ec;border-radius:10px;padding:12px 16px}
div[data-testid="stMetric"] *{color:#1f2933 !important}
div[data-testid="stMetricLabel"] *{color:#52606d !important}
.badge{display:inline-block;padding:2px 9px;border-radius:12px;font-size:.78rem;font-weight:600;margin-right:6px}
.VERIFIED{background:#cfe3ff;color:#0b3d91}.HIGH{background:#d9f2e3;color:#14633a}.MEDIUM{background:#fff1cc;color:#7a5600}.LOW{background:#fde0dd;color:#8a1f17}.NONE{background:#e9ecef;color:#495057}
</style>""", unsafe_allow_html=True)
COLORS = {"VERIFIED": "#2b6cb0", "HIGH": "#2e9e63", "MEDIUM": "#e0a526", "LOW": "#d9534f", "UNASSIGNED": "#adb5bd"}
ORDER = ["VERIFIED", "HIGH", "MEDIUM", "LOW", "UNASSIGNED"]
pct = lambda x: f"{x:.1f}%"

def badge(s: dict) -> str:
    return "".join(f"<span class='badge {k.upper()}'>{k}: {s[k.lower()]}</span>" for k in ("VERIFIED", "HIGH", "MEDIUM", "LOW"))

def stat_row(s: dict):
    if s.get("matches", 0) == 0: st.info("No matches at the selected confidence level."); return
    c = st.columns(6)
    c[0].metric("Matches", s["matches"]); c[1].metric("W-D-L", f"{s['wins']}-{s['draws']}-{s['losses']}")
    c[2].metric("Win %", pct(s["win_pct"])); c[3].metric("Points / game", f"{s['ppg']:.2f}")
    c[4].metric("Goals F-A", f"{s['goals_for']}-{s['goals_against']}"); c[5].metric("Goals / match", f"{s['avg_goals']:.2f}")
    st.markdown(badge(s) + f" <span style='color:#6c757d;font-size:.85rem'>{S.reliability(s)}</span>", unsafe_allow_html=True)

def table(df, **kw):
    fmt = {c: "{:.1f}" for c in df.columns if c.endswith("_pct")}; fmt.update({c: "{:.2f}" for c in ("ppg", "avg_goals") if c in df.columns})
    st.dataframe(df.style.format(fmt), use_container_width=True, hide_index=True, **kw)

TIER_COLORS = {1: "#c0392b", 2: "#e08e0b", 3: "#2e9d5b", 4: "#2b6cb0", 5: "#7b4bb3", 6: "#555555"}
def finish_axis(key):
    """Y axis for finish charts. Returns (mode, column, title). 'pyramid' puts every division on one scale (a tier-3 finish ranks below all tier-1 and tier-2 clubs)."""
    mode = st.radio("Vertical axis", ["Whole league pyramid", "Position within own division"], horizontal=True, key=key,
                    help="Whole pyramid: rank among all clubs of the country's divisions that season (top-flight champion = 1), so moving between divisions shows as a real rise or fall. Seasons whose higher divisions have no derived table are left out of that view.")
    return (("pyramid_rank", "Rank in the whole league pyramid (1 = top-flight champion)") if mode.startswith("Whole") else ("position", "Position within own division (1 = champion; divisions are NOT comparable)"))

def profile_line(mrow):
    """'Born 1964-05-12 | Nationality: Spain' for a managers row (Wikidata; precision unknown), or a note when nothing is on record."""
    bits = []
    if mrow is not None and pd.notna(mrow.get("date_of_birth")): bits.append(f"Born {str(mrow['date_of_birth'])[:10]}")
    if mrow is not None and pd.notna(mrow.get("nationality")): bits.append(f"Nationality: {mrow['nationality']}")
    return " | ".join(bits) if bits else "No birth date / nationality on record"
def age_on(dob, when):
    try: return int((pd.Timestamp(when) - pd.Timestamp(dob)).days // 365.25)
    except Exception: return None

# ---------------- global controls ----------------
st.sidebar.title("⚽ Manager Analytics")
page = st.sidebar.radio("Section", ["Home", "Manager Explorer", "Club Explorer", "Match Explorer", "Manager Comparison", "League Finishes", "Data Corrections", "Data Quality"])
min_conf = st.sidebar.selectbox("Include attributions of", ["HIGH + MEDIUM", "HIGH only", "HIGH + MEDIUM + LOW"], help="VERIFIED (a source names the manager for that exact match) is always included. LOW = inferred from incomplete data (overlaps, uncertain dates). Statistics are computed only from the selected levels.")
ALLOWED = {"HIGH only": ["VERIFIED", "HIGH"], "HIGH + MEDIUM": ["VERIFIED", "HIGH", "MEDIUM"], "HIGH + MEDIUM + LOW": ["VERIFIED", "HIGH", "MEDIUM", "LOW"]}[min_conf]
st.sidebar.caption("Statistics are only as complete as the manager attribution behind them. Coverage is shown beside every number.")

try:
    M = D.matches(); TM = D.team_matches()
except Exception as e:
    st.error(f"Cannot read the database: {e}"); st.stop()
ATT = TM[TM.confidence.isin(ALLOWED)].copy()
ATT = S.prep(ATT) if len(ATT) else ATT

# ---------------- Home ----------------
if page == "Home":
    st.title("Historical Football Manager Analytics")
    st.caption("Scope: men's league football, 1990 onwards, 11 countries. Manager coverage is best for England (LMA + Wikidata) and thinner elsewhere (Wikidata only): see the coverage chart before trusting a number.")
    mg, cl = D.managers(), D.clubs()
    c = st.columns(5)
    c[0].metric("Managers", f"{len(mg):,}"); c[1].metric("Clubs", f"{len(cl):,}"); c[2].metric("Matches", f"{len(M):,}")
    c[3].metric("Competitions", D.n_competitions()); c[4].metric("Seasons", f"{int(M.season.min())}–{int(M.season.max())}")
    tm = TM.copy(); tm["level"] = tm.confidence.fillna("UNASSIGNED")
    best = tm.assign(r=tm.level.map({k: i for i, k in enumerate(ORDER)})).sort_values("r").drop_duplicates(["match_id", "club_id"])
    g = best.groupby(["country", "level"]).size().unstack(fill_value=0).reindex(columns=ORDER, fill_value=0)
    share = (g.div(g.sum(axis=1), axis=0) * 100).round(1).reset_index().melt("country", var_name="level", value_name="share")
    st.subheader("Data completeness: manager attribution by country")
    fig = px.bar(share, x="share", y="country", color="level", orientation="h", color_discrete_map=COLORS, category_orders={"level": ORDER}, labels={"share": "% of team-matches", "country": ""})
    fig.update_layout(height=280, legend_title="", margin=dict(l=0, r=0, t=10, b=0)); st.plotly_chart(fig, use_container_width=True)
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Coverage by country")
        cov = M.groupby("country").agg(matches=("match_id", "size"), first_season=("season", "min"), last_season=("season", "max")).reset_index(); table(cov)
    with c2:
        st.subheader("Sources"); table(D.sources()[["source_name", "license"]])
    st.info("Unassigned means no appointment record covers the match. It is never filled with a guess.")

# ---------------- Manager Explorer ----------------
elif page == "Manager Explorer":
    st.title("Manager Explorer")
    if ATT.empty: st.warning("No attributed matches."); st.stop()
    cnt = ATT.groupby(["manager_id", "manager"]).size().reset_index(name="matches").sort_values("matches", ascending=False)
    qs = st.text_input("Search managers", placeholder="e.g. Ferguson")
    if qs: cnt = cnt[cnt.manager.str.contains(qs, case=False, na=False)]
    if cnt.empty: st.info("No manager matches that search."); st.stop()
    labels = {r.manager_id: f"{r.manager} ({r.matches} matches)" for r in cnt.itertuples()}
    mid = st.selectbox("Manager", list(labels), format_func=labels.get)
    d = ATT[ATT.manager_id == mid]; name = d.manager.iat[0]
    info = D.managers().query("manager_id == @mid").iloc[0]
    ph, hd = st.columns([1, 6])
    if pd.notna(info.image):
        ph.image(info.image, width=110); ph.caption(f"[Photo: Wikimedia Commons]({info.image_page})")
    hd.header(name)
    a = D.appointments().query("manager_id == @mid").sort_values("start_date")
    cc = st.columns(4)
    cc[0].metric("Clubs managed (in data)", a.club.nunique()); cc[1].metric("Wikidata ID", info.wikidata_id if pd.notna(info.wikidata_id) else "n/a")
    sp = S.career_span(d); cc[2].metric("First attributed match", sp[0].strftime("%d %b %Y")); cc[3].metric("Attributed span (years)", f"{sp[2]:.1f}")
    _age = age_on(info.date_of_birth, sp[0]) if pd.notna(info.date_of_birth) else None
    bio = [x for x in (f"Born {str(info.date_of_birth)[:10]} (Wikidata, precision unknown)" if pd.notna(info.date_of_birth) else None, f"age {_age} at his first attributed match" if _age is not None else None, f"Nationality: {info.nationality}" if pd.notna(info.nationality) else None) if x]
    st.caption(" | ".join(bio) if bio else "No date of birth / nationality on record for this manager.")
    stat_row(S.summarize(d))
    t1, t2, t3, t4, t5, t6, t7, t8 = st.tabs(["Career timeline", "By club", "By season", "By competition / tier", "Match history", "Appointments", "Trophies", "League finishes"])
    with t1:
        ap = a.dropna(subset=["start_date"]).copy(); ap["end_plot"] = ap.end_date.fillna(ap.start_date + pd.Timedelta(days=30))
        if len(ap):
            f = px.timeline(ap, x_start="start_date", x_end="end_plot", y="club", color="confidence", color_discrete_map=COLORS, hover_data=["role", "source", "n_records", "start_precision", "end_precision"])
            f.update_yaxes(autorange="reversed"); f.update_layout(height=120 + 40 * ap.club.nunique(), margin=dict(l=0, r=0, t=10, b=0)); st.plotly_chart(f, use_container_width=True)
            st.caption("Bars show recorded appointment periods. Open-ended periods are drawn as short stubs. Colour = confidence of the appointment record.")
    with t2: table(S.grouped(d, "club"))
    with t3:
        g = S.grouped(d, ["season"]); table(g)
        if len(g) > 1:
            f = px.line(g, x="season", y=["win_pct", "ppg"], markers=True); st.plotly_chart(f, use_container_width=True)
    with t4: table(S.grouped(d, ["country", "tier"]))
    with t5:
        h = d.sort_values("date")[["date", "season", "club", "opponent", "is_home", "gf", "ga", "res", "confidence", "method", "tier"]]
        st.dataframe(h, use_container_width=True, hide_index=True); st.download_button("Download CSV", h.to_csv(index=False), f"{name}_matches.csv")
    with t6:
        st.dataframe(a[["club", "start_date", "start_precision", "end_date", "end_precision", "role", "confidence", "source", "n_records"]], use_container_width=True, hide_index=True)
        st.caption("Overlapping records of the same spell from different sources are merged into one row (earliest start to latest end). Transfermarkt dates are first/last observed league match, so they sit inside the Wikidata/LMA dates.")
    with t7:
        tr = D.trophies(); tr = tr[tr.manager_id == mid] if len(tr) else tr
        if len(tr): st.dataframe(tr[["season", "country", "club", "achievement"]].sort_values("season"), hide_index=True); st.caption("Derived from match results (champion = top of the computed table, manager = the single VERIFIED/HIGH/MEDIUM-attributed manager in the club's last league match). Cups, European and play-off honours are not covered: no verified free source.")
        else: st.info("No league titles derived for this manager. Cups, European and play-off honours are not loaded: no verified free source.")

    with t8:
        F = D.finishes()
        if F.empty: st.info("No league tables derived yet. Build them on the League Finishes page.")
        else:
            g = d.groupby(["club_id", "club", "season", "tier"]).size().reset_index(name="matches_managed")
            x = g.merge(F[["club_id", "season", "tier", "position", "pyramid_rank", "n_clubs", "played", "points", "tie_unresolved"]], on=["club_id", "season", "tier"], how="inner")
            x["share_of_season"] = (100 * x.matches_managed / x.played).round(0).clip(upper=100)
            if x.empty: st.info("None of this manager's seasons has a derived final table (split formats, unfinished or incomplete seasons are not derived).")
            else:
                full = x[x.share_of_season >= 80]
                c = st.columns(4); c[0].metric("Seasons with a known club finish", len(x)); c[1].metric("Of which managed 80%+ of the season", len(full))
                c[2].metric("Avg finish (80%+ seasons)", f"{full.position.mean():.1f}" if len(full) else "n/a"); c[3].metric("Titles (80%+ seasons)", int(((full.position == 1) & (full.tier == 1)).sum()))
                xs = x.sort_values("season").assign(coverage=lambda z: z.share_of_season.map(lambda v: "managed 80%+ of the season" if v >= 80 else "part of the season"), label=lambda z: "T" + z.tier.astype(str))
                ycol, ytitle = finish_axis("mg_axis"); xs = xs.dropna(subset=[ycol])
                fig = go.Figure(go.Scatter(x=xs.season, y=xs[ycol], mode="lines", line=dict(color="#9aa5b1", width=1), hoverinfo="skip", showlegend=False))
                for club_, gg in xs.groupby("club"):
                    shown = False
                    for cov, g3 in gg.groupby("coverage"):
                        fig.add_trace(go.Scatter(x=g3.season, y=g3[ycol], mode="markers+text", text=g3.label, textposition="top center", name=club_, legendgroup=club_, showlegend=not shown,
                                                 marker=dict(size=13, symbol="circle" if cov.startswith("managed") else "circle-open", line=dict(width=2)),
                                                 customdata=g3[["club", "tier", "n_clubs", "points", "share_of_season", "position"]].values,
                                                 hovertemplate="%{customdata[0]} %{x}<br>division %{customdata[1]}: position %{customdata[5]} of %{customdata[2]}<br>%{customdata[3]} pts, managed %{customdata[4]:.0f}% of the season<extra></extra>"))
                seen = set()
                for tr_ in fig.data:
                    if tr_.legendgroup in seen: tr_.showlegend = False
                    elif tr_.legendgroup: seen.add(tr_.legendgroup); tr_.showlegend = True
                fig.update_yaxes(autorange="reversed", title=ytitle); fig.update_xaxes(title="Season (start year)")
                fig.update_layout(height=460, margin=dict(l=0, r=0, t=10, b=0), legend=dict(orientation="h", y=-0.2)); st.plotly_chart(fig, use_container_width=True)
                st.caption("Filled dot = managed 80%+ of that season's club matches; open dot = only part of it. T1/T2/... = division. In the pyramid view all divisions share one scale; in the 'own division' view they do not.")
                st.dataframe(x.sort_values("season")[["season", "club", "tier", "position", "n_clubs", "points", "matches_managed", "played", "share_of_season", "tie_unresolved"]]
                             .rename(columns={"n_clubs": "clubs in league", "played": "club matches", "share_of_season": "% of season managed", "tie_unresolved": "tie"}), use_container_width=True, hide_index=True)
                st.caption("The finish is the CLUB's position that season, whoever was in charge. Use the '% of season managed' column: a manager who took over mid-season gets only part of the credit. Counts only matches attributed at the confidence level selected in the sidebar.")
                st.subheader("Mid-season takeovers: where the club stood before his first game vs where it finished")
                tk = S.takeovers(ATT, M, F, int(mid))
                if tk.empty: st.info("No mid-season takeovers with a derived final table for this manager (he either started each season with the club, or the previous manager is not attributed, or the season has no derived table).")
                else:
                    tk = tk.merge(g[["club_id", "club"]].drop_duplicates(), on="club_id", how="left")
                    c = st.columns(3); c[0].metric("Mid-season takeovers", len(tk)); c[1].metric("Avg places gained by the end of the season", f"{tk.places_gained.mean():+.1f}")
                    c[2].metric("Improved / same / worse", f"{int((tk.places_gained > 0).sum())} / {int((tk.places_gained == 0).sum())} / {int((tk.places_gained < 0).sum())}")
                    fg = go.Figure(); lab = tk.club + " " + tk.season.astype(str) + "-" + (tk.season + 1).astype(str).str[-2:]
                    for r_, l_ in zip(tk.itertuples(), lab):
                        fg.add_trace(go.Scatter(x=[l_, l_], y=[r_.position_before, r_.final_position], mode="lines", line=dict(color="#2e9d5b" if r_.places_gained > 0 else "#d1453b" if r_.places_gained < 0 else "#9aa5b1", width=3), hoverinfo="skip", showlegend=False))
                    fg.add_trace(go.Scatter(x=lab, y=tk.position_before, mode="markers", name="Position before his first game", marker=dict(size=12, color="#4c78a8", symbol="circle-open", line=dict(width=2)),
                                            customdata=tk[["played_before", "n_clubs", "tier"]].values, hovertemplate="%{x}<br>before: %{y} of %{customdata[1]} after %{customdata[0]} games (tier %{customdata[2]})<extra></extra>"))
                    fg.add_trace(go.Scatter(x=lab, y=tk.final_position, mode="markers", name="Final position", marker=dict(size=12, color="#4c78a8"), hovertemplate="%{x}<br>final: %{y}<extra></extra>"))
                    fg.update_yaxes(autorange="reversed", title="League position"); fg.update_layout(height=380, margin=dict(l=0, r=0, t=10, b=0)); st.plotly_chart(fg, use_container_width=True)
                    st.dataframe(tk.assign(first_game=tk.first_game.dt.strftime("%Y-%m-%d"), season=tk.season.astype(str) + "-" + (tk.season + 1).astype(str).str[-2:])
                                   [["season", "club", "tier", "first_game", "played_before", "position_before", "final_position", "places_gained", "n_clubs", "ppg_before", "ppg_under_manager", "matches_managed", "matches_remaining"]]
                                   .rename(columns={"played_before": "games played before", "n_clubs": "clubs in league", "ppg_before": "pts/game before", "ppg_under_manager": "pts/game under him", "matches_managed": "his matches", "matches_remaining": "club matches left"}),
                                   use_container_width=True, hide_index=True, column_config={"pts/game before": st.column_config.NumberColumn(format="%.2f"), "pts/game under him": st.column_config.NumberColumn(format="%.2f")})
                    st.caption("Position before = the club's computed table (points, goal difference, goals for) over all league matches played before his first game. A takeover is counted only when the club's previous match is attributed to a different manager, so gaps in manager coverage are not mistaken for takeovers. places_gained > 0 means the club finished higher than it stood when he arrived.")

# ---------------- Club Explorer ----------------
elif page == "Club Explorer":
    st.title("Club Explorer")
    cl = D.clubs(); played = set(M.home_id) | set(M.away_id); cl = cl[cl.club_id.isin(played)].sort_values("canonical_name")
    country = st.selectbox("Country", sorted(cl.country.dropna().unique()))
    cl = cl[cl.country == country]
    cid = st.selectbox("Club", cl.club_id, format_func=lambda i: cl.set_index("club_id").canonical_name[i])
    name = cl.set_index("club_id").canonical_name[cid]
    _crest = cl.set_index("club_id").image[cid]; bc, hc = st.columns([1, 8])
    if pd.notna(_crest): bc.image(_crest, width=70); bc.caption(f"[Wikimedia Commons]({cl.set_index('club_id').image_page[cid]})")
    hc.header(name)
    mine = M[(M.home_id == cid) | (M.away_id == cid)]
    # seasons & divisions, approximate positions
    rows = []
    for (season, tier), _ in mine.groupby(["season", "tier"]):
        tab = S.standings(M[M.country == country], season, tier, S.win_points(country, season)); r = tab[tab.club == cid].iloc[0]
        rows.append(dict(season=season, tier=tier, played=r.played, points=r.points, position=r.position, of=len(tab), wins=r.wins, draws=r.draws, losses=r.losses))
    ss = pd.DataFrame(rows).sort_values("season"); ss["move"] = ""
    for i in range(1, len(ss)):
        if ss.season.iat[i] == ss.season.iat[i - 1] + 1:
            ss.iat[i, ss.columns.get_loc("move")] = "promoted" if ss.tier.iat[i] < ss.tier.iat[i - 1] else ("relegated" if ss.tier.iat[i] > ss.tier.iat[i - 1] else "")
    t1, t2, t3, t4 = st.tabs(["Seasons & divisions", "Managers", "Results", "Notes"])
    with t1:
        f = px.line(ss, x="season", y="tier", markers=True); f.update_yaxes(autorange="reversed", dtick=1, title="Division level"); st.plotly_chart(f, use_container_width=True)
        table(ss); st.caption("Positions are computed from results (points, then goal difference, then goals scored), so head-to-head tie-breaks and points deductions are not applied. Promotion/relegation is inferred from a change of tier between consecutive seasons; play-off outcomes are not modelled.")
    with t2:
        a = D.appointments().query("club_id == @cid").sort_values("start_date")
        if a.empty: st.info("No manager appointments are loaded for this club. Manager data may be missing for this club or country.")
        else:
            st.dataframe(a[["manager", "start_date", "end_date", "role", "confidence", "source"]], use_container_width=True, hide_index=True)
    with t3:
        r = TM[(TM.club_id == cid)].sort_values("date", ascending=False)[["date", "season", "tier", "opponent", "is_home", "gf", "ga", "manager", "confidence"]]
        st.dataframe(r.assign(manager=r.manager.fillna("unassigned"), confidence=r.confidence.fillna("UNASSIGNED")), use_container_width=True, hide_index=True)
    with t4: st.write(f"Matches in data: {len(mine):,}. Seasons: {int(mine.season.min())}–{int(mine.season.max())}.")

# ---------------- Match Explorer ----------------
elif page == "Match Explorer":
    st.title("Match Explorer")
    c = st.columns(4)
    country = c[0].selectbox("Country", ["All"] + sorted(M.country.unique())); mm = M if country == "All" else M[M.country == country]
    seasons = c[1].multiselect("Season", sorted(mm.season.unique(), reverse=True)); tiers = c[2].multiselect("Division level", sorted(mm.tier.unique()))
    club_q = c[3].text_input("Club contains"); mgr_q = st.text_input("Manager contains")
    x = mm
    if seasons: x = x[x.season.isin(seasons)]
    if tiers: x = x[x.tier.isin(tiers)]
    if club_q: x = x[x.home.str.contains(club_q, case=False) | x.away.str.contains(club_q, case=False)]
    a = D.attributions(); an = a.groupby(["match_id"]).apply(lambda g: g, include_groups=False).reset_index(level=0) if False else a
    hm = TM[TM.is_home][["match_id", "manager", "confidence", "method"]].rename(columns={"manager": "home_manager", "confidence": "home_conf", "method": "home_method"}).drop_duplicates("match_id")
    aw = TM[~TM.is_home][["match_id", "manager", "confidence", "method"]].rename(columns={"manager": "away_manager", "confidence": "away_conf", "method": "away_method"}).drop_duplicates("match_id")
    x = x.merge(hm, on="match_id", how="left").merge(aw, on="match_id", how="left")
    if mgr_q: x = x[x.home_manager.fillna("").str.contains(mgr_q, case=False) | x.away_manager.fillna("").str.contains(mgr_q, case=False)]
    only_un = st.checkbox("Only matches with an unassigned manager"); 
    if only_un: x = x[x.home_manager.isna() | x.away_manager.isna()]
    st.caption(f"{len(x):,} matches")
    out = x.sort_values("date", ascending=False).head(2000)
    out = out.assign(score=out.hs.astype(int).astype(str) + "-" + out.as_.astype(int).astype(str), home_manager=out.home_manager.fillna("unassigned"), away_manager=out.away_manager.fillna("unassigned"),
                     home_conf=out.home_conf.fillna("UNASSIGNED"), away_conf=out.away_conf.fillna("UNASSIGNED"))
    src = D.sources().set_index("source_id").source_name; out["result source"] = out.source_id.map(src)
    st.dataframe(out[["date", "season", "tier", "home", "score", "away", "home_manager", "home_conf", "home_method", "away_manager", "away_conf", "away_method", "result source"]], use_container_width=True, hide_index=True)
    if len(x) > 2000: st.caption("Showing the 2,000 most recent matches. Narrow the filters to see more.")

# ---------------- Manager Comparison ----------------
elif page == "Manager Comparison":
    st.title("Manager Comparison")
    if ATT.empty: st.warning("No attributed matches."); st.stop()
    cnt = ATT.groupby("manager").size().sort_values(ascending=False)
    sel = st.multiselect("Select two or more managers", list(cnt.index), default=list(cnt.index[:2]), format_func=lambda n: f"{n} ({cnt[n]})")
    if len(sel) < 2: st.info("Pick at least two managers."); st.stop()
    d = ATT[ATT.manager.isin(sel)]; MGRS = D.managers()
    rows = []
    for n in sel:
        g = d[d.manager == n]; s = S.summarize(g); sp = S.career_span(g); mr = MGRS[MGRS.manager_id == g.manager_id.iat[0]].iloc[0]
        s.update(manager=n, born=str(mr.date_of_birth)[:10] if pd.notna(mr.date_of_birth) else None, nationality=mr.nationality if pd.notna(mr.nationality) else None,
                 age_at_first_match=age_on(mr.date_of_birth, sp[0]) if pd.notna(mr.date_of_birth) else None, career_years=round(sp[2], 1), clubs=g.club.nunique()); rows.append(s)
    comp = pd.DataFrame(rows)[["manager", "born", "nationality", "age_at_first_match", "matches", "wins", "draws", "losses", "win_pct", "ppg", "goal_diff", "career_years", "clubs", "high", "medium", "low"]]
    table(comp)
    c1, c2 = st.columns(2)
    c1.plotly_chart(px.bar(comp, x="manager", y="win_pct", title="Win %", text_auto=".1f"), use_container_width=True)
    c2.plotly_chart(px.bar(comp, x="manager", y="ppg", title="Points per game", text_auto=".2f"), use_container_width=True)
    st.subheader("By club"); gc = S.grouped(d, ["manager", "club"]); st.plotly_chart(px.bar(gc, x="club", y="ppg", color="manager", barmode="group", hover_data=["matches"]), use_container_width=True)
    st.subheader("By division level"); gt = S.grouped(d, ["manager", "tier"]); gt["tier"] = gt.tier.astype(str); st.plotly_chart(px.bar(gt, x="tier", y="ppg", color="manager", barmode="group", hover_data=["matches"], labels={"tier": "Division level"}), use_container_width=True)
    st.caption("Compare with care: different clubs, eras and division levels. Points per game uses 3 points for a win everywhere, as specified.")

elif page == "League Finishes":
    st.title("League Finishes")
    F = D.finishes()
    st.caption("Final league position per club per season, DERIVED from stored match results (not copied from a source). Only seasons that are a complete double round robin "
               "are derived, so split / play-off formats and unfinished seasons are left out rather than guessed. Tie-break: points, goal difference, goals for "
               "(head-to-head not applied) and points deductions are unknown, so a position can differ from the official table; rows marked 'tie' are not settled by this rule.")
    if st.button("Rebuild league tables from results"):
        from ingestion.derive_standings import build
        r = build(D.engine()); D.finishes.clear(); st.success(f"Built {r['tables']} league tables ({r['club_seasons']:,} club-seasons); skipped {r['skipped']}: {r['skipped_reasons']}."); st.rerun()
    if F.empty:
        st.info("No league tables derived yet. Click the button above to build them from the match results."); st.stop()
    tot = M.assign(club=M.home_id)[["country", "tier", "season", "club"]].drop_duplicates()
    tot = pd.concat([tot, M.assign(club=M.away_id)[["country", "tier", "season", "club"]]]).drop_duplicates()
    c = st.columns(4); c[0].metric("Club-seasons with a final position", f"{len(F):,}"); c[1].metric("Club-seasons in the match data", f"{len(tot):,}")
    c[2].metric("Coverage", f"{100 * len(F) / max(len(tot), 1):.0f}%"); c[3].metric("Positions not settled by tie-break", f"{int(F.tie_unresolved.sum()):,}")
    st.download_button("Download all league finishes (CSV)", F.drop(columns=["competition_id"]).to_csv(index=False).encode(), "league_finishes.csv", "text/csv")
    t1, t2 = st.tabs(["By club", "By season"])
    with t1:
        country = st.selectbox("Country", sorted(F.country.unique()), key="lf_c"); fc = F[F.country == country]
        clubs = fc[["club_id", "club"]].drop_duplicates().sort_values("club"); cid = st.selectbox("Club", clubs.club_id, format_func=lambda i: clubs.set_index("club_id").club[i], key="lf_cl")
        x = fc[fc.club_id == cid].sort_values("season")
        x = x.assign(Movement=x.promoted.map({True: "promoted", False: None}).fillna(x.relegated.map({True: "relegated"})).fillna(""), tie=x.tie_unresolved.map({True: "tie", False: ""}))
        ycol, ytitle = finish_axis("lf_axis"); xp = x.dropna(subset=[ycol])
        fig = go.Figure(go.Scatter(x=xp.season, y=xp[ycol], mode="lines", line=dict(color="#9aa5b1", width=1), hoverinfo="skip", showlegend=False))
        for t_, g_ in xp.groupby("tier"):
            fig.add_trace(go.Scatter(x=g_.season, y=g_[ycol], mode="markers", name=f"Division {int(t_)}", marker=dict(size=11, color=TIER_COLORS.get(int(t_), "#555")),
                                     customdata=g_[["position", "n_clubs", "points", "tier"]].values, hovertemplate="%{x}<br>division %{customdata[3]}: position %{customdata[0]} of %{customdata[1]}, %{customdata[2]} pts<extra></extra>"))
        fig.update_yaxes(autorange="reversed", title=ytitle); fig.update_xaxes(title="Season (start year)"); fig.update_layout(height=420, margin=dict(l=0, r=0, t=10, b=0), legend=dict(orientation="h", y=-0.2))
        st.plotly_chart(fig, use_container_width=True)
        if len(xp) < len(x): st.caption(f"{len(x) - len(xp)} season(s) are missing from this view because a higher division has no derived table that season (see the table below).")
        st.dataframe(x[["season_name", "tier", "position", "pyramid_rank", "n_clubs", "played", "wins", "draws", "losses", "goals_for", "goals_against", "goal_diff", "points", "Movement", "tie"]]
                     .rename(columns={"season_name": "season", "n_clubs": "clubs in division", "pyramid_rank": "pyramid rank"}), use_container_width=True, hide_index=True)
    with t2:
        country = st.selectbox("Country", sorted(F.country.unique()), key="lf_c2"); fc = F[F.country == country]
        tier = st.selectbox("Division level", sorted(fc.tier.unique()), key="lf_t"); fc = fc[fc.tier == tier]
        season = st.selectbox("Season (start year)", sorted(fc.season.unique(), reverse=True), key="lf_s"); y = fc[fc.season == season]
        st.dataframe(y[["position", "club", "played", "wins", "draws", "losses", "goals_for", "goals_against", "goal_diff", "points", "tie_unresolved"]]
                     .rename(columns={"tie_unresolved": "tie"}), use_container_width=True, hide_index=True)

# ---------------- Data Corrections ----------------
elif page == "Data Corrections":
    from processing import decisions as DEC
    from processing import merge as MG
    from analytics.names import same_person
    from database.migrate import ensure
    st.title("Data Corrections")
    st.caption("Two different managers listed at the same club at the same time (usually an assistant or caretaker recorded as a manager). Decide one by one; every decision is saved, re-applied on each re-ingestion, and the affected matches are re-attributed immediately.")
    try: ensure(D.engine())
    except Exception as e: st.warning(f"Could not upgrade the database schema automatically: {str(e)[:120]}")
    CF = D.conflicts(); DC = D.decisions()
    for _c in ("pair_key", "club", "a_manager", "b_manager", "n_matches"):   # no conflicts left: keep the columns the page reads
        if _c not in CF: CF[_c] = pd.Series(dtype=object)
    n_nomatch = int((CF.n_matches == 0).sum()) if len(CF) else 0; CF = CF[CF.n_matches > 0] if len(CF) else CF   # a conflict with no league match in our data cannot affect any statistic
    n_merged = int((DC.action == "merge").sum()) if len(DC) else 0
    DC = DC[DC.action != "merge"] if len(DC) else DC
    done_keys = set(DC.pair_key) if len(DC) else set()
    pend = CF[~CF.pair_key.isin(done_keys)] if len(CF) else CF
    n_done = len(done_keys); n_left = len(pend); total = n_done + n_left
    c = st.columns(4); c[0].metric("Conflicts found (total)", f"{total:,}"); c[1].metric("Resolved", f"{n_done:,}"); c[2].metric("Remaining", f"{n_left:,}"); c[3].metric("Duplicate managers merged", f"{n_merged:,}")
    st.progress(n_done / total if total else 1.0)
    if n_nomatch: st.caption(f"{n_nomatch:,} more overlaps are hidden because the club has no league match in our data during them (they cannot affect any statistic). Queue is ordered by matches affected.")
    if n_left:
        sp_ = pend.assign(kind=[same_person(a, b) for a, b in zip(pend.a_manager, pend.b_manager)])
        cert = sp_[sp_.kind == "certain"]
        with st.expander(f"Duplicate managers detected: {len(cert):,} clear-cut ({int((sp_.kind == 'likely').sum()):,} more are probable)"):
            st.caption("Clear-cut = identical name once accents, punctuation and nicknames (Rafa/Rafael, Pep/Josep...) are ignored, at the same club with overlapping dates. Two different Wikidata ids or birth dates are never merged.")
            mg = D.managers().set_index("manager_id")
            def bulk(df, label, note_):
                if not len(df): return
                st.markdown(f"**{label}**"); st.dataframe(df[["club", "a_manager", "b_manager", "overlap_days"]], hide_index=True)
                if st.button(f"Merge these {len(df):,}", key="bulk_" + note_):
                    done, bad, clubs = set(), 0, set()
                    with D.engine().begin() as conn:
                        for r_ in df.itertuples():
                            a, b = int(r_.a_manager_id), int(r_.b_manager_id)
                            if a in done or b in done: continue
                            has_q = lambda m: pd.notna(mg.wikidata_id.get(m)); is_tm = lambda k: str(k).startswith("tm:")
                            a_better = has_q(a) or (not has_q(b) and not is_tm(r_.a_key)) or (not has_q(b) and is_tm(r_.b_key))
                            keep, drop = (a, b) if a_better else (b, a)
                            try: clubs |= MG.record_merge(conn, keep, drop, note_, reattr=False); done.add(drop)
                            except ValueError: bad += 1
                        DEC.reattribute(conn, clubs)
                    st.cache_data.clear(); st.success(f"Merged {len(done)} duplicates ({bad} refused by safety checks)."); st.rerun()
            bulk(cert, "Clear-cut", "auto: identical name")
            bulk(sp_[sp_.kind == "likely"], "Probable (names differ by a middle/second surname or an initial): review the list before merging", "auto: probable")
    if n_left:
        from analytics.conflicts import tm_evidence
        AT, MM = D.attributions(), D.matches()
        ver = AT[AT.confidence == "VERIFIED"].merge(MM[["match_id", "date"]], on="match_id")[["match_id", "club_id", "manager_id", "date"]]
        tmm = pd.concat([MM[["home_id", "date"]].rename(columns={"home_id": "club_id"}), MM[["away_id", "date"]].rename(columns={"away_id": "club_id"})])
        ev = pend.join(tm_evidence(pend, ver, tmm)); auto_df = ev[ev.tm_winner.notna() & pd.Series([same_person(a_, b_) is None for a_, b_ in zip(ev.a_manager, ev.b_manager)], index=ev.index)]   # likely-duplicate pairs are merged, not demoted
        with st.expander(f"Auto-resolve from Transfermarkt match data: {len(auto_df):,} of {len(pend):,} open conflicts"):
            st.caption("Same check you do by hand, using data: inside the overlap, Transfermarkt names the manager of the match for at least 80% of the club's matches, one of the two managers has 90%+ of them and the other has none. That one is the head coach; the other becomes assistant. Conflicts without such evidence stay for you.")
            if len(auto_df):
                show = auto_df.assign(head_coach=[r_.a_manager if r_.tm_winner == "a" else r_.b_manager for r_ in auto_df.itertuples()],
                                      assistant=[r_.b_manager if r_.tm_winner == "a" else r_.a_manager for r_ in auto_df.itertuples()])
                st.dataframe(show[["club", "overlap_start", "head_coach", "assistant", "tm_matches", "overlap_matches"]], hide_index=True)
                if st.button(f"Apply these {len(auto_df):,} resolutions"):
                    with D.engine().begin() as conn:
                        for r_ in auto_df.itertuples():
                            w, l = r_.tm_winner, ("b" if r_.tm_winner == "a" else "a"); rows = []
                            for side, act in ((w, "head_coach"), (l, "assistant")):
                                rows.append(dict(club_id=int(r_.club_id), manager_key=getattr(r_, f"{side}_key"), manager_id=int(getattr(r_, f"{side}_manager_id")), span_start=getattr(r_, f"{side}_start_date"), span_end=getattr(r_, f"{side}_end_date"), action=act, action_date=None))
                            DEC.record(conn, rows, r_.pair_key, f"auto: Transfermarkt names the head coach for {r_.tm_matches}/{r_.overlap_matches} matches")
                    st.cache_data.clear(); st.success("Applied."); st.rerun()
    skipped = st.session_state.setdefault("skipped", set())
    cm = D.clubs().set_index("club_id").country
    if n_left:
        ctrs = ["All"] + sorted(cm.loc[pend.club_id.unique()].dropna().unique()); f = st.selectbox("Country", ctrs)
        if f != "All": pend = pend[pend.club_id.map(cm) == f]
        queue = pend[~pend.pair_key.isin(skipped)]
        st.write(f"{len(pend):,} to review in this view ({len(pend) - len(queue)} skipped this session).")
    else: queue = pend
    if len(queue) == 0:
        st.success("Nothing left to review." if n_left == 0 else "All remaining conflicts in this view were skipped.")
        if len(skipped) and st.button("Bring back skipped"): skipped.clear(); st.rerun()
    else:
        r = queue.iloc[0]
        st.subheader(f"{r.club}: overlap {r.overlap_start:%d %b %Y} to {r.overlap_end:%d %b %Y} ({int(r.overlap_days)} days)")
        from urllib.parse import quote_plus
        y1 = int(r.overlap_end.year); q_ = f"{r.club} manager {int(r.overlap_start.year) - 2} to {y1}"
        st.link_button("🔎 Search the web for this", "https://www.google.com/search?q=" + quote_plus(q_), help=f"Opens a Google search for: {q_}")
        n_m = int(r.n_matches)
        st.caption(f"{n_m} league matches of this club fall inside the overlap and are currently ambiguous.")
        fmt = lambda d, p: "present" if pd.isna(d) else f"{d:%Y-%m-%d}" + ("" if p == "day" else f" ({p})")
        RANKC = {"VERIFIED": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}
        def score(side):
            return ((1 if r[f"{side}_role"] in ("permanent", "interim") else 0) * 10 + RANKC.get(r[f"{side}_confidence"], 0)
                    + (5 if "transfermarkt" in str(r[f"{side}_source"]).lower() else 0) + ((r[f"{side}_end_date"] if not pd.isna(r[f"{side}_end_date"]) else pd.Timestamp.today()) - r[f"{side}_start_date"]).days / 3650)
        sug = "A" if score("a") >= score("b") else "B"
        cols = st.columns(2); MGR = D.managers().set_index("manager_id").to_dict("index")
        for col, side, lab in ((cols[0], "a", "A"), (cols[1], "b", "B")):
            with col:
                st.markdown(f"#### {lab}: {r[f'{side}_manager']}" + ("  ⭐ suggested head coach" if lab == sug else ""))
                st.write(f"{fmt(r[f'{side}_start_date'], r[f'{side}_start_precision'])} to {fmt(r[f'{side}_end_date'], r[f'{side}_end_precision'])}")
                st.write(f"Role: **{r[f'{side}_role']}** | Confidence: **{r[f'{side}_confidence']}**")
                _m = MGR.get(int(r[f"{side}_manager_id"])); st.caption(profile_line(_m))
                st.caption(f"Sources: {r[f'{side}_source']} ({r[f'{side}_n_records']} record(s))")
        sim = same_person(r.a_manager, r.b_manager)
        if sim: st.info(f"These look like the **same person** ({'identical name once nicknames and accents are ignored' if sim == 'certain' else 'similar names'}).")
        note = st.text_input("Note (optional)", key="note")
        def go(decs):
            rows = []
            for side, action, ad in decs:
                rows.append(dict(club_id=int(r.club_id), manager_key=r[f"{side}_key"], manager_id=int(r[f"{side}_manager_id"]), span_start=r[f"{side}_start_date"], span_end=r[f"{side}_end_date"], action=action, action_date=ad))
            with D.engine().begin() as conn: DEC.record(conn, rows, r.pair_key, note)
            st.cache_data.clear(); st.rerun()
        b = st.columns(5)
        if b[0].button("A is the head coach", type="primary" if sug == "A" else "secondary"): go([("a", "head_coach", None), ("b", "assistant", None)])
        if b[1].button("B is the head coach", type="primary" if sug == "B" else "secondary"): go([("b", "head_coach", None), ("a", "assistant", None)])
        if b[2].button("Both are valid"): go([("a", "keep_both", None), ("b", "keep_both", None)])
        if b[3].button("Skip"): skipped.add(r.pair_key); st.rerun()
        mgb = st.columns(2)
        for col, keep_s, drop_s in ((mgb[0], "a", "b"), (mgb[1], "b", "a")):
            if col.button(f"Same person: merge, keep {keep_s.upper()}'s record", type="primary" if sim == "certain" else "secondary", key=f"mg{keep_s}"):
                try:
                    with D.engine().begin() as conn: MG.record_merge(conn, int(r[f"{keep_s}_manager_id"]), int(r[f"{drop_s}_manager_id"]), note)
                    st.cache_data.clear(); st.rerun()
                except ValueError as e: st.error(f"Not merged: {e}")
        with st.expander("Handover on a specific date"):
            hd = st.date_input("A leaves and B starts on", value=r.overlap_start.date(), min_value=r.overlap_start.date(), max_value=r.overlap_end.date())
            if st.button("Apply handover date"): go([("a", "end_on", hd), ("b", "start_on", hd)])
        st.caption("Merges cannot be undone from this page. Marking someone as assistant changes only the Wikidata/LMA records; Transfermarkt-verified matches are never altered. Only one of A or B may be head coach unless you choose 'Both are valid' (e.g. a joint role or a data-recorded caretaker overlap).")
    import importlib; from processing import research_io as RS; RS = importlib.reload(RS)
    with st.expander("Web research agents: export, review and apply their verdicts"):
        st.caption("1) Export the open conflicts and the records marked assistant. 2) Ask Claude to run the research agents (they search the web and write verdicts with evidence links). 3) Review the verdicts here and apply the confident ones. Nothing is applied without your click.")
        if st.button("Export for research"):
            with D.engine().connect() as c_: n2 = RS.export_assistants(c_)
            n1 = RS.export_conflicts(CF[~CF.pair_key.isin(done_keys)]); st.success(f"Exported {n1:,} open conflicts and {n2:,} assistant-marked records to data/processed/research/.")
        if st.session_state.get("rs_msg"): st.success(st.session_state.pop("rs_msg"))
        V = RS.load("verdicts.csv")
        if V is None: st.info("No verdicts file yet.")
        else:
            lvl = st.selectbox("Apply verdicts with confidence", ["high", "high + medium"], key="rs_lvl")
            keepv = V[(V.verdict.isin(["a_head", "b_head", "both", "same_person", "handover"])) & V.confidence.isin(["high"] if lvl == "high" else ["high", "medium"]) & V.pair_key.isin(CF.pair_key)]
            st.write(f"{len(V):,} verdicts in the file; {len(keepv):,} can be applied now to open conflicts (the rest are unknown, lower confidence or already resolved).")
            st.dataframe(keepv.merge(CF[["pair_key", "club", "a_manager", "b_manager"]], on="pair_key")[["club", "a_manager", "b_manager", "verdict", "confidence", "evidence_url"]], hide_index=True)
            if len(keepv) and st.button(f"Apply these {len(keepv):,} verdicts"):
                with D.engine().begin() as conn: res = RS.apply_conflict_verdicts(conn, CF, keepv)
                st.cache_data.clear(); st.session_state["rs_msg"] = f"Applied {res['applied']:,}; refused by safety checks {res['refused']:,}; no longer open {res['missing']:,}."; st.rerun()
        AV = RS.load("assistant_verdicts.csv")
        if AV is not None:
            bad = AV[(AV.verdict == "head_coach") & AV.confidence.isin(["high", "medium"])]
            st.write(f"Assistant audit: {len(bad):,} records marked assistant that the research says were head coaches.")
            if len(bad) and st.button(f"Restore these {len(bad):,} as non-assistant"):
                with D.engine().begin() as conn: k_ = RS.apply_assistant_verdicts(conn, bad)
                st.cache_data.clear(); st.session_state["rs_msg"] = f"Restored {k_:,} records as non-assistant."; st.rerun()
    with D.engine().connect() as _c: n_as, n_orph = DEC.assistant_counts(_c)
    with st.expander(f"Remove assistants from the database ({n_as:,} records marked)"):
        st.write(f"**{n_as:,}** appointment records are marked as assistant, and **{n_orph:,}** managers would be left with no other record and removed too. They are already ignored in attribution and conflicts; this deletes them permanently, and future re-ingestions remove them again.")
        with D.engine().connect() as _c2: sus = DEC.suspect_assistants(_c2)
        if len(sus):
            st.error(f"{len(sus):,} of the records marked assistant belong to managers that Transfermarkt names as head coach for matches of that same club. They were probably demoted because of a date overlap. They are NOT deleted by the button below. Restore them first (they go back into the conflict queue).")
            st.dataframe(sus[["manager", "club", "verified_matches"]], hide_index=True)
            if st.button("Restore these as non-assistant"):
                with D.engine().begin() as conn: k_ = DEC.restore_suspects(conn)
                st.cache_data.clear(); st.success(f"Restored {k_:,}."); st.rerun()
        st.warning("Permanent. Deleted records cannot be restored by 'Undo'. Only records you marked as assistant are touched, never 'coach_unverified' ones.")
        if n_as and st.checkbox("I understand", key="ok_purge") and st.button("Delete assistant records now"):
            with D.engine().begin() as conn: a_, m_ = DEC.purge_assistants(conn)
            st.cache_data.clear(); st.success(f"Deleted {a_:,} appointment records and {m_:,} managers."); st.rerun()
    if len(DC):
        with st.expander(f"Decisions made ({n_done})"):
            st.dataframe(DC.merge(D.clubs()[["club_id", "canonical_name"]].rename(columns={"canonical_name": "club"}), on="club_id", how="left")[["decided_at", "club", "manager_key", "action", "action_date", "note"]], hide_index=True)
            if st.button("Undo the latest decision"):
                with D.engine().begin() as conn: DEC.undo_last(conn)
                st.cache_data.clear(); st.rerun()

# ---------------- Data Quality ----------------
else:
    st.title("Data Quality")
    tm = TM.copy(); tm["level"] = tm.confidence.fillna("UNASSIGNED")
    best = tm.assign(r=tm.level.map({k: i for i, k in enumerate(ORDER)})).sort_values("r").drop_duplicates(["match_id", "club_id"])
    tot = len(best); lv = best.level.value_counts()
    c = st.columns(len(ORDER) + 1); c[0].metric("Team-matches", f"{tot:,}")
    for i, k in enumerate(ORDER): c[i + 1].metric(k.title(), pct(100 * lv.get(k, 0) / tot))
    ctry = st.selectbox("Country for the season chart", sorted(best.country.unique()), index=sorted(best.country.unique()).index("England") if "England" in set(best.country) else 0)
    eng = best[best.country == ctry]
    st.subheader(f"Attribution by season ({ctry})")
    if len(eng):
        g = eng.groupby(["season", "level"]).size().unstack(fill_value=0).reindex(columns=ORDER, fill_value=0); g = (g.div(g.sum(axis=1), axis=0) * 100).reset_index().melt("season", var_name="level", value_name="share")
        st.plotly_chart(px.bar(g, x="season", y="share", color="level", color_discrete_map=COLORS, category_orders={"level": ORDER}), use_container_width=True)
    t1, t2, t3, t4, t5, t6, t7 = st.tabs(["Unassigned matches", "Conflicts", "Missing seasons", "Duplicates", "Sources", "Score verification", "Manager profiles"])
    with t1:
        un = best[best.level == "UNASSIGNED"].groupby(["country", "club"]).size().reset_index(name="unassigned").sort_values("unassigned", ascending=False)
        st.dataframe(un.head(100), use_container_width=True, hide_index=True)
    with t2:
        cf = TM[TM.method == "overlap_conflict"]; st.write(f"{cf.match_id.nunique():,} team-matches have competing manager candidates (kept as LOW, never resolved by guessing).")
        st.dataframe(cf.groupby(["club", "season"]).size().reset_index(name="rows").sort_values("rows", ascending=False).head(50), use_container_width=True, hide_index=True)
        ap = D.appointments_raw(); st.write("Appointment confidence (raw source records):"); st.dataframe(ap.groupby(["source", "confidence"]).size().reset_index(name="appointments"), hide_index=True)
    with t3:
        rows = []
        for ctry, g in M.groupby("country"):
            have = set(g.season.astype(int)); rows.append(dict(country=ctry, missing_seasons=", ".join(str(y) for y in range(int(g.season.min()), int(g.season.max()) + 1) if y not in have) or "none"))
        st.dataframe(pd.DataFrame(rows), hide_index=True)
    with t4:
        dup = M.assign(k=M.date.astype(str) + "|" + M.home_id.astype(str) + "|" + M.away_id.astype(str)); n = dup.k.duplicated(keep=False).sum()
        st.write(f"Matches sharing date + home + away: {n:,}. (Multiple legs/play-offs in different competitions may legitimately repeat.)")
        if n: st.dataframe(dup[dup.k.duplicated(keep=False)].sort_values("k")[["date", "home", "away", "hs", "as_", "tier", "source_id"]].head(200), hide_index=True)
    with t5:
        src = M.groupby("source_id").size().rename("matches").reset_index().merge(D.sources(), on="source_id"); st.dataframe(src[["source_name", "license", "matches", "reliability_notes"]], hide_index=True)
        st.caption("Gap fills: England 2022-23 and 2025-27 from OpenFootball; France 1994-95 from the Soccerverse cache; 2025-26 / 2026-27 files for other countries from OpenFootball (the current season is incomplete). Manager data: England = LMA + Wikidata, other countries = Wikidata only.")
    with t6:
        sc = D.score_checks()
        if sc.empty: st.info("No match has its score from two independent sources yet.")
        else:
            st.write(f"{len(sc):,} league matches (top flights, 1990-2018) have scores from two sources: **{int(sc.agree.sum()):,}** agree, **{int((~sc.agree).sum()):,}** disagree. Disagreements are kept, not overwritten.")
            bad = sc[~sc.agree].merge(M[["match_id", "date", "home", "away", "hs", "as_"]], on="match_id", suffixes=("_chk", ""))
            if len(bad): st.dataframe(bad[["date", "home", "away", "hs", "as_"]], hide_index=True)
    with t7:
        mg = D.managers(); n_att = ATT.groupby("manager_id").size().rename("matches").reset_index() if len(ATT) else pd.DataFrame(columns=["manager_id", "matches"])
        mg = mg.merge(n_att, on="manager_id", how="left"); mg["matches"] = mg.matches.fillna(0).astype(int); act = mg[mg.matches > 0]
        def cov(df, col): return f"{100 * df[col].notna().mean():.0f}%" if len(df) else "n/a"
        c = st.columns(4); c[0].metric("Managers with attributed matches", f"{len(act):,}"); c[1].metric("... with birth date", cov(act, "date_of_birth")); c[2].metric("... with nationality", cov(act, "nationality")); c[3].metric("... with Wikidata ID", cov(act, "wikidata_id"))
        st.caption("Birth date and nationality come from Wikidata only (precision of the date is not captured), so managers known only from LMA or Transfermarkt have none yet. Nothing is guessed: a manager appears here until a source states it.")
        n_fill = int((act.wikidata_id.notna() & (act.date_of_birth.isna() | act.nationality.isna())).sum())
        if st.button(f"Fill from Wikidata ({n_fill:,} managers have a Wikidata ID but miss a birth date and/or nationality)", disabled=n_fill == 0):
            import importlib, ingestion.manager_profiles as _mp; fill_profiles = importlib.reload(_mp).build
            with st.spinner("Asking Wikidata, about one request per second (950 managers take roughly a minute; if Wikidata asks to slow down it waits and continues)..."):
                try: r_ = fill_profiles(D.engine())
                except Exception as e_: st.error(f"Wikidata could not be reached from this computer: {e_}"); st.stop()
            st.cache_data.clear()
            st.session_state["prof_msg"] = (f"Queried {r_['queried']:,} of {r_['total']:,} managers: added {r_['birth_dates_added']:,} birth dates and {r_['nationalities_added']:,} nationalities."
                                            + (f" Stopped early ({r_['stopped']}); everything fetched so far is saved. Press the button again later to continue." if r_["stopped"] else ""))
            st.rerun()
        if st.session_state.get("prof_msg"): st.success(st.session_state.pop("prof_msg"))
        todo = act[act.date_of_birth.isna() | act.nationality.isna()].sort_values("matches", ascending=False)
        st.write(f"{len(todo):,} managers with attributed matches are missing a birth date and/or nationality (most matches first):")
        st.dataframe(todo[["manager_id", "canonical_name", "matches", "date_of_birth", "nationality", "wikidata_id"]], use_container_width=True, hide_index=True)
        import importlib, ingestion.profile_research as _pr; _pr = importlib.reload(_pr)
        b1, b2 = st.columns(2)
        if b1.button("Export worklist for research agents"): st.session_state["prof_msg"] = f"Wrote {_pr.export(D.engine()):,} managers to data/processed/research/profile_todo.csv"; st.rerun()
        if b2.button("Apply researched profiles (high confidence, with source)"):
            r_ = _pr.apply(D.engine()); st.cache_data.clear()
            st.session_state["prof_msg"] = "No profile_verdicts.csv found yet." if r_["missing"] else f"Applied {r_['dob']:,} birth dates and {r_['nat']:,} nationalities ({r_['skipped']:,} rows skipped: not high confidence or no source)."; st.rerun()
        n_img = int(mg.image.notna().sum())
        if st.button(f"Fetch photo and badge links from Wikidata ({n_img:,} managers have a photo link so far)"):
            import ingestion.wikidata_images as _wi; _wi = importlib.reload(_wi)
            with st.spinner("Asking Wikidata for image links (about one request per second)..."):
                try: r_ = _wi.build(D.engine())
                except Exception as e_: st.error(f"Wikidata could not be reached: {e_}"); st.stop()
            st.cache_data.clear(); st.session_state["prof_msg"] = f"Checked {r_['queried']:,} rows, found {r_['found']:,} image links." + (f" Stopped early ({r_['stopped']}); press again to continue." if r_["stopped"] else ""); st.rerun()
        st.download_button("Download all managers (CSV)", mg.to_csv(index=False).encode(), "managers_profiles.csv", "text/csv")
