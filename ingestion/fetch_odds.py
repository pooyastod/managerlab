"""Download football-data.co.uk results + betting odds CSVs for the leagues in this project -> data/raw/football_data_uk/<season>/<code>.csv
Run on a machine that can reach www.football-data.co.uk (your Mac). Files already saved are skipped; the current and the previous season are always
refreshed (they change while a season is played). One request per second. The site keeps the copyright of its files: research use, do not redistribute.
Run: python -m ingestion.fetch_odds"""
import datetime, pathlib, sys, time, urllib.error, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data/raw/football_data_uk"
BASE = "https://www.football-data.co.uk/mmz4281/{s}/{code}.csv"
UA = {"User-Agent": "Mozilla/5.0 (compatible; fmap-football-analytics/1.0; personal research)"}
# code -> (country, tier) ; only the divisions this project has league results for
LEAGUES = {"E0": ("England", 1), "E1": ("England", 2), "E2": ("England", 3), "E3": ("England", 4),
           "SC0": ("Scotland", 1), "SC1": ("Scotland", 2), "SC2": ("Scotland", 3), "SC3": ("Scotland", 4),
           "D1": ("Germany", 1), "D2": ("Germany", 2), "I1": ("Italy", 1), "SP1": ("Spain", 1), "F1": ("France", 1),
           "N1": ("Netherlands", 1), "B1": ("Belgium", 1), "P1": ("Portugal", 1), "T1": ("Turkey", 1), "G1": ("Greece", 1)}

def scode(y):
    return f"{str(y)[2:]}{str(y + 1)[2:]}"

def main(first=1993, last=None):
    today = datetime.date.today(); last = last or (today.year if today.month >= 7 else today.year - 1)
    got = missing = skipped = 0
    for y in range(first, last + 1):
        d = OUT / scode(y); d.mkdir(parents=True, exist_ok=True)
        for code in LEAGUES:
            f = d / f"{code}.csv"; miss = d / f"{code}.missing"
            fresh = y >= last - 1
            if (f.exists() or miss.exists()) and not fresh: skipped += 1; continue
            try:
                data = urllib.request.urlopen(urllib.request.Request(BASE.format(s=scode(y), code=code), headers=UA), timeout=60).read()
                if len(data) < 200 or b"Date" not in data[:500]: miss.write_text("not a results file"); missing += 1
                else: f.write_bytes(data); got += 1
            except urllib.error.HTTPError as e:
                if e.code in (300, 404): miss.write_text(str(e.code)); missing += 1           # the site answers 300 for a league it has no file for
                else: print(f"  {scode(y)} {code}: HTTP {e.code}, will retry next run")
            except Exception as e:
                print(f"  {scode(y)} {code}: {type(e).__name__}, will retry next run")
            time.sleep(1.0)
        print(f"season {y}-{str(y + 1)[2:]}: done", flush=True)
    print(f"downloaded {got}, not available {missing}, already saved {skipped}")

if __name__ == "__main__": main()
