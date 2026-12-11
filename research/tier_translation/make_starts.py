"""Starting XIs cut from the Transfermarkt export's game_lineups.csv -> starts.csv.gz (used by player_tables.py).
Run inside data/raw/player_scores/ (or with the tm symlink):  python3 make_starts.py [path/to/game_lineups.csv] [path/to/starts.csv.gz]"""
import sys, pandas as pd
src = sys.argv[1] if len(sys.argv) > 1 else "tm/game_lineups.csv"
out = sys.argv[2] if len(sys.argv) > 2 else "tm/starts.csv.gz"
cols = ["game_id", "player_id", "club_id", "position", "team_captain"]
parts = [c.loc[c.type == "starting_lineup", cols] for c in pd.read_csv(src, usecols=cols + ["type"], chunksize=500_000)]
s = pd.concat(parts, ignore_index=True)
s.to_csv(out, index=False)
print("starting line-up rows:", len(s))
