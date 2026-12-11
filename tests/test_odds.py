import pathlib
from ingestion.odds_loader import read, pick, _probs, PRE, CLOSE

def test_read_and_pick(tmp_path):
    f = tmp_path / "E0.csv"
    f.write_text("Div,Date,HomeTeam,AwayTeam,FTHG,FTAG,B365H,B365D,B365A,AvgH,AvgD,AvgA,AvgCH,AvgCD,AvgCA,,\n"
                 "E0,12/08/2023,Burnley,Man City,0,3,8.5,5.25,1.33,8.0,5.0,1.36,9.0,5.5,1.30,,\n"
                 "E0,13/08/03,Arsenal,Everton,2,1,1.5,3.8,6.5,,,,,,,,\n", encoding="latin-1")
    rows, hdr = read(f)
    assert len(rows) == 2 and rows[0]["_home"] == "Burnley" and rows[1]["_date"].year == 2003
    lab, h, d, a = pick(rows[0], hdr, PRE, fallback=True); assert lab == "market average" and h == 8.0
    assert pick(rows[0], hdr, CLOSE)[0] == "market average closing"
    lab2 = pick(rows[1], hdr, PRE, fallback=True)[0]; assert lab2 == "Bet365"
    p = _probs(2.0, 3.5, 4.0); assert abs(sum(p) - 1) < 1e-9 and p[0] > p[2]
