#!/usr/bin/env python3
"""Re-encode site/audio/**/*.m4a to 48 kbps mono AAC so the site stays under
GitHub Pages' 1 GB limit. macOS only (afconvert). Files already small are skipped.
Run after adding new episodes and before tools/build.py.
Each new file is checked (duration, full decode) before it replaces the old one."""
import os, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "site" / "audio"
RATE = 48000

def info(p):
    out = subprocess.run(["afinfo", str(p)], capture_output=True, text=True, check=True).stdout
    return (float(re.search(r"estimated duration: ([\d.]+)", out)[1]),
            int(re.search(r"^bit rate: (\d+)", out, re.M)[1]))

def shrink(p, tmp):
    dur, rate = info(p)
    if rate <= RATE * 1.1:
        return "skip", p, 0
    new = Path(tmp) / ("__".join(p.relative_to(ROOT).parts))
    wav = new.with_suffix(".wav")
    subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", "-c", "1", "--mix",
                    "-b", str(RATE), "-s", "0", "-q", "127", str(p), str(new)], check=True)
    ndur, nrate = info(new)
    # decode the whole file at a low sample rate to prove it is readable to the end
    subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@8000", "-c", "1", str(new), str(wav)], check=True)
    decoded = (wav.stat().st_size - 44) / 16000
    wav.unlink()
    if abs(ndur - dur) > 0.5 or abs(decoded - dur) > 1.5:
        return "FAILED", p, 0
    saved = p.stat().st_size - new.stat().st_size
    staged = p.with_suffix(".tmp")
    staged.write_bytes(new.read_bytes())
    os.replace(staged, p)
    new.unlink()
    return "ok", p, saved

def main():
    files = sorted(ROOT.rglob("*.m4a"))
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(4) as ex:
        res = list(ex.map(lambda p: shrink(p, tmp), files))
    bad = [str(p) for s, p, _ in res if s == "FAILED"]
    print(f"{sum(s == 'ok' for s, *_ in res)} shrunk, {sum(s == 'skip' for s, *_ in res)} already small, "
          f"{sum(n for *_, n in res) / 1e6:.0f} MB saved")
    if bad:
        sys.exit("Left unchanged, failed the check:\n" + "\n".join(bad))

if __name__ == "__main__":
    main()
