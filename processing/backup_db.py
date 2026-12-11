"""Back up the whole database to data/backups/fm_<timestamp>.dump (pg_dump custom format, via the Docker container).
Restore: docker compose exec -T db pg_restore -U fm -d fm --clean --if-exists < data/backups/<file>.dump
Run: python -m processing.backup_db"""
import datetime as dt, os, pathlib, shutil, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parent.parent


def docker():
    for p in (shutil.which("docker"), "/usr/local/bin/docker", "/opt/homebrew/bin/docker", "/Applications/Docker.app/Contents/Resources/bin/docker"):
        if p and pathlib.Path(p).exists(): return p
    raise SystemExit("docker not found")


def main():
    out = ROOT / "data/backups"; out.mkdir(parents=True, exist_ok=True)
    f = out / f"fm_{dt.datetime.now():%Y%m%d_%H%M%S}.dump"
    with open(f, "wb") as fh:
        r = subprocess.run([docker(), "compose", "exec", "-T", "db", "pg_dump", "-U", "fm", "-Fc", "fm"], cwd=ROOT, stdout=fh, stderr=subprocess.PIPE)
    if r.returncode != 0:
        f.unlink(missing_ok=True); print(r.stderr.decode()[-2000:]); sys.exit(1)
    print(f"backup written: {f} ({f.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
