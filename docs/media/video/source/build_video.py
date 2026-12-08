"""Render the Assembly Line Simulation portfolio video (1920x1080, 30 fps, H.264 + AAC).

Run from the repository root:

    python docs/media/video/source/build_video.py            # full render
    python docs/media/video/source/build_video.py --stills   # key frames only, as PNG, for review

Inputs: narration.json (script); the committed report tables (reports/tables/scenarios.json,
oee.json, validation.json) and reports (costs.md, balancing.md, vsm_current.md, A3.md) and the
README (every chart and figure on screen is read from them, and the spoken figures are checked
against them); the report figures in reports/figures (scenario throughput, Welch plot, A3); the
GitHub banner in docs/media; and assets/sa-monogram-1024.png (SA monogram).

Narration: for each scene, narration/scene_<id>.mp3 with its character timings is used when
present (ElevenLabs take). Otherwise a draft clip per cue is made with the Windows System.Speech
voice named by --draft-voice. Timing, subtitles and motion follow the takes.

Needs: Python 3.11+, Pillow, numpy, imageio-ffmpeg; IBM Plex Sans, IBM Plex Mono and Newsreader
installed (Windows font folders are searched).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import wave
from dataclasses import dataclass, field
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

SRC = Path(__file__).resolve().parent
OUT = SRC.parent
ROOT = SRC.parents[3]
REPORTS = ROOT / "reports"
TABLES = REPORTS / "tables"
FIGS = REPORTS / "figures"
MEDIA = ROOT / "docs" / "media"
CACHE = SRC / ".cache"
NARR = SRC / "narration"
FF = imageio_ffmpeg.get_ffmpeg_exe()

W, H, FPS, SR = 1920, 1080, 30, 48000
NAME = "assembly-line-simulation-portfolio"
PROJECT = "Assembly Line Simulation"

# SA Design System 2.0 (brief values; text, muted and grid from the design system tokens)
FOREST, SAGE, IVORY, BRONZE = "#06402B", "#8FAF9E", "#F6F3E8", "#C97A3A"
TEXT, MUTED, GRID, APPBG = "#2B2F2E", "#4F615A", "#E2DCCB", "#FBF9F4"
MINUS = "−"

# timing (seconds)
LEAD, GAP, TAIL, XFADE = 0.4, 0.25, 0.45, 0.4
# narration clean-up: rumble high-pass at 80 Hz, light non-local-means denoise (removes the
# clone's mic hiss in pauses without dulling speech), loudness to -16 LUFS. The denoiser is
# ffmpeg's anlmdn (s=0.0005, p=0.002, r=0.006, m=15) reimplemented in numpy (`nlmeans`), because
# anlmdn in the bundled ffmpeg 9.0.2 crashes intermittently with heap corruption on Windows.
NLM = {"s": 0.0005, "p": 0.002, "r": 0.006, "m": 15.0}


# ----------------------------------------------------------------------------- helpers
def hexrgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def mix(c1: str, c2: str, a: float) -> tuple[int, int, int]:
    """Colour c1 blended over c2 with opacity a."""
    a = max(0.0, min(1.0, a))
    x, y = hexrgb(c1), hexrgb(c2)
    return tuple(round(y[i] + (x[i] - y[i]) * a) for i in range(3))  # type: ignore[return-value]


def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (6 * t - 15) + 10)  # smootherstep


def fade(t: float, t0: float, dur: float = 0.45) -> float:
    return ease((t - t0) / dur)


def lerp(a: float, b: float, e: float) -> float:
    return a + (b - a) * e


def ffpipe(args: list, data: np.ndarray | None) -> bytes:
    """Run ffmpeg with mono float32 PCM on stdin (when data is given) or stdout (when not)."""
    cmd = [FF, "-y", "-hide_banner", "-loglevel", "error"]
    if data is not None:
        cmd += ["-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", *map(str, args)]
        stdin = data.astype(np.float32).tobytes()
    else:
        cmd += [*map(str, args), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
        stdin = None
    return subprocess.run(cmd, input=stdin, capture_output=True, check=True).stdout


def nlmeans(
    x: np.ndarray,
    s: float = NLM["s"],
    p: float = NLM["p"],
    r: float = NLM["r"],
    m: float = NLM["m"],
) -> np.ndarray:
    """Audio non-local means, as ffmpeg's anlmdn computes it (libavfilter/af_anlmdn.c).

    Each sample becomes a weighted mean of the samples within +/- r seconds whose surrounding
    patch (+/- p seconds) is similar: weight exp(-ssd * sw), sw = 65536 / (4K + 2) / sqrt(s),
    dropped when ssd * sw >= m. Checked against anlmdn's own output on the FlowForge narration:
    correlation 0.99999, residual -52 dB, same pause noise (anlmdn adds an 8 ms delay, this
    does not).
    """
    k, srch = round(p * SR), round(r * SR)
    sw = (65536.0 / (4 * k + 2)) / math.sqrt(s)
    pad = k + srch
    xp = np.concatenate([np.zeros(pad), x.astype(np.float64), np.zeros(pad)])
    n = len(xp)
    num, den = xp.copy(), np.ones(n)
    for d in range(1, srch + 1):
        c = np.concatenate([[0.0], np.cumsum((xp[: n - d] - xp[d:]) ** 2)])
        i = np.arange(k, n - d - k)
        w = np.zeros(n - d)
        ssd = (c[i + k + 1] - c[i - k]) * sw
        w[k : n - d - k] = np.where(ssd < m, np.exp(-np.minimum(ssd, m)), 0.0)
        num[: n - d] += w * xp[d:]
        den[: n - d] += w
        num[d:] += w * xp[: n - d]
        den[d:] += w
    return (num / den)[pad : pad + len(x)].astype(np.float32)


def ffrun(*args: object) -> None:
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", *map(str, args)], check=True)


_FONT_DIRS = [
    Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts",
    Path("C:/Windows/Fonts"),
    Path.home() / ".fonts",
    Path("/usr/share/fonts"),
    Path("/Library/Fonts"),
]
_font_cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def font(file: str, size: int) -> ImageFont.FreeTypeFont:
    key = (file, size)
    if key not in _font_cache:
        for d in _FONT_DIRS:
            hits = list(d.rglob(file)) if d.is_dir() else []
            if hits:
                _font_cache[key] = ImageFont.truetype(str(hits[0]), size)
                break
        else:
            sys.exit(f"Font {file} not found; install IBM Plex Sans/Mono and Newsreader.")
    return _font_cache[key]


def serif(s: int) -> ImageFont.FreeTypeFont:
    return font("Newsreader-Medium.ttf", s)


def serif_i(s: int) -> ImageFont.FreeTypeFont:
    return font("Newsreader-Italic.ttf", s)


def sans(s: int) -> ImageFont.FreeTypeFont:
    return font("IBMPlexSans-Regular.ttf", s)


def sans_m(s: int) -> ImageFont.FreeTypeFont:
    return font("IBMPlexSans-Medium.ttf", s)


def sans_sb(s: int) -> ImageFont.FreeTypeFont:
    return font("IBMPlexSans-SemiBold.ttf", s)


def mono(s: int) -> ImageFont.FreeTypeFont:
    return font("IBMPlexMono-Regular.ttf", s)


def mono_m(s: int) -> ImageFont.FreeTypeFont:
    return font("IBMPlexMono-Medium.ttf", s)


def wrap(text: str, f: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        trial = f"{cur} {w}".strip()
        if f.getlength(trial) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def tracked(d: ImageDraw.ImageDraw, xy, text, f, fill, track=0.12, anchor="l"):
    """Letter-spaced text (mono kickers). anchor: l, m or r on the x axis; y is the top."""
    x, y = xy
    total = sum(f.getlength(c) for c in text) + track * f.size * (len(text) - 1)
    x = x - total / 2 if anchor == "m" else x - total if anchor == "r" else x
    for c in text:
        d.text((x, y), c, font=f, fill=fill)
        x += f.getlength(c) + track * f.size
    return total


# ----------------------------------------------------------------------------- data
@dataclass
class Facts:
    scen: dict[str, dict]  # reports/tables/scenarios.json, by scenario key
    demand: int
    reps: int
    oee: dict  # reports/tables/oee.json
    costs: dict[str, int]  # cost per additional panel (USD) from reports/costs.md
    takt42: float
    takt47: float
    rpw_max: int
    eff_cur: float
    eff_rpw: float
    vsm_lead: float  # current-state VSM lead time (working days)
    vsm_va: float  # current-state value-added ratio (%)
    validation: dict
    readme: str
    a3: str

    def tp(self, k: str) -> float:
        return float(self.scen[k]["throughput_mean"])

    def hw(self, k: str) -> float:
        return float(self.scen[k]["throughput_half_width"])

    def lead(self, k: str) -> float:
        return float(self.scen[k]["lead_time_mean"])

    def loads(self, k: str = "A") -> list[tuple[str, int]]:
        return [(s["id"], int(s["load_min"])) for s in self.scen[k]["stations"]]

    @property
    def s3(self) -> dict:
        return self.oee["lines"]["A"]["stations"]["S3"]

    @property
    def s3_losses(self) -> list[tuple[str, float]]:
        m = self.s3["minutes_per_month"]
        return [
            ("Breakdowns", m["down"]),
            ("Rework passes", m["rework"]),
            ("Blocked by next buffer", m["blocked"]),
        ]

    @property
    def gap(self) -> float:
        return self.demand - self.tp("A")

    @property
    def dbr_lead(self) -> float:
        return float(self.oee["lines"]["A-DBR"]["lead_time_days"])


def _num(pattern: str, text: str, what: str) -> float:
    m = re.search(pattern, text, flags=re.M)
    if m is None:
        sys.exit(f"{what} not found in the reports.")
    return float(m[1].replace(",", ""))


def load_facts() -> Facts:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    sj = json.loads((TABLES / "scenarios.json").read_text(encoding="utf-8"))
    costs_md = (REPORTS / "costs.md").read_text(encoding="utf-8")
    costs = {
        k: int(v.replace(",", ""))
        for k, v in re.findall(
            r"^\| (B\+OT|[A-G]) \|.*\| US\$ ([\d,]+) \| [\d.]+ \|$", costs_md, re.M
        )
    }
    bal = (REPORTS / "balancing.md").read_text(encoding="utf-8")
    vsm = (REPORTS / "vsm_current.md").read_text(encoding="utf-8")
    return Facts(
        scen={s["key"]: s for s in sj["scenarios"]},
        demand=int(sj["demand"]),
        reps=int(sj["replications"]),
        oee=json.loads((TABLES / "oee.json").read_text(encoding="utf-8")),
        costs=costs,
        takt42=_num(r"^\| 42 \| 168 \| ([\d.]+) \|", bal, "Takt at 42"),
        takt47=_num(r"^\| 47 \| 188 \| ([\d.]+) \|", bal, "Takt at 47"),
        rpw_max=int(_num(r"^\| Largest station time \(min\) \| \d+ \| (\d+) \|", bal, "RPW max")),
        eff_cur=_num(r"^\| Balance efficiency.*\| ([\d.]+)% \| [\d.]+% \|", bal, "Efficiency"),
        eff_rpw=_num(r"^\| Balance efficiency.*\| [\d.]+% \| ([\d.]+)% \|", bal, "Efficiency"),
        vsm_lead=_num(r"^\| Lead time \| ([\d.]+) working days", vsm, "VSM lead time"),
        vsm_va=_num(
            r"^\| \*\*Value-added ratio \(headline\)\*\* \| \*\*([\d.]+)%", vsm, "VA ratio"
        ),
        validation=json.loads((TABLES / "validation.json").read_text(encoding="utf-8")),
        readme=readme,
        a3=(REPORTS / "A3.md").read_text(encoding="utf-8"),
    )


def check_narration(f: Facts) -> None:
    """The narration states these figures in words; stop if the data no longer supports them."""
    loads = dict(f.loads("A"))
    s3 = f.s3
    lost = (s3["minutes_per_month"]["down"] + s3["minutes_per_month"]["rework"]) / loads["S3"]

    def no_gain(k: str) -> bool:
        return abs(f.scen[k]["gain_vs_a"]) <= f.scen[k]["gain_half_width"]

    checks = {
        "public Boeing filing, 737 from 42 to 47": "Boeing's Q2 2026 10-Q describes the 737 moving "
        "from 42 to 47 aircraft per month" in f.readme,
        "fictional panel line, 168 to 188": "The line modeled here is fictional" in f.readme
        and f.demand == 188
        and 4 * 42 == 168
        and "from 168 to 188 panels" in f.readme,
        "illustrative line data, SimPy, failures and rework": "illustrative" in f.readme
        and "SimPy model" in f.readme
        and "Failures and repairs" in f.readme,
        "checked against queueing theory (M/M/1 covered)": all(
            r["covered"] for r in f.validation["mm1"]["rows"]
        ),
        "takt 100.5 at 47 (and 112.5 at 42 on screen)": (f.takt47, f.takt42) == (100.5, 112.5)
        and round(f.oee["takt_min"], 1) == 100.5,
        "S3 needs 104, the largest station": loads["S3"] == 104 and max(loads.values()) == 104,
        "line makes 171.7": round(f.tp("A"), 1) == 171.7,
        "S3 busy 96.2%, lead time 33.4 days (on screen)": round(s3["busy"] * 100, 1) == 96.2
        and round(f.lead("A"), 1) == 33.4,
        "breakdowns and rework: 10 of 16 missing panels": round(lost) == 10 and round(f.gap) == 16,
        "seven scenarios, 30 replications": len(f.scen) == 7 and f.reps == 30,
        "buffer (C) and standard work (D): no measurable gain": no_gain("C") and no_gain("D"),
        "rebalancing reaches 187.1 at US$ 161": round(f.tp("B"), 1) == 187.1
        and f.costs["B"] == 161,
        "A3 recommends F (shorter repairs on top), meets demand": "recommends scenario F"
        in f.readme
        and "Scenario F" in f.a3
        and f.scen["F"]["meets_demand"]
        and "MTTR -40%" in f.scen["E"]["name"],
        "US$ 336 for F, US$ 755 for a sixth station": (f.costs["F"], f.costs["G"]) == (336, 755)
        and len(f.scen["G"]["stations"]) == 6,
        "187.9 ± 0.2 for F (on screen)": (round(f.tp("F"), 1), round(f.hw("F"), 1)) == (187.9, 0.2),
        "overtime estimate US$ 173 (on screen)": f.costs["B+OT"] == 173,
        "release at the bottleneck's pace: 33 days to 2": (
            round(f.lead("A")),
            round(f.dbr_lead),
        )
        == (33, 2)
        and round(f.dbr_lead, 1) == 2.2,
        "RPW 104 to 97, efficiency 87.9% to 94.2% (on screen)": (f.rpw_max, f.eff_cur, f.eff_rpw)
        == (97, 87.9, 94.2),
        "VSM 10.4 days, 4.0% (on screen)": (f.vsm_lead, f.vsm_va) == (10.4, 4.0),
        "only the aircraft rates are public": "Only the aircraft rates are public" in f.readme,
    }
    bad = [k for k, ok in checks.items() if not ok]
    if bad:
        sys.exit(f"Narration no longer matches the data: {bad}")
    print(f"narration figures verified against the reports ({len(checks)} checks)")


# ----------------------------------------------------------------------------- audio
def draft_tts(text: str, voice: str, rate: int) -> Path:
    key = hashlib.sha1(f"{voice}|{rate}|{text}".encode()).hexdigest()[:16]
    out = CACHE / f"tts_{key}.wav"
    if out.exists():
        return out
    CACHE.mkdir(exist_ok=True)
    txt = CACHE / f"tts_{key}.txt"
    txt.write_text(text, encoding="utf-8")
    ps = (
        "Add-Type -AssemblyName System.Speech;"
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        f"$s.SelectVoice('{voice}');$s.Rate={rate};"
        f"$s.SetOutputToWaveFile('{out}');"
        f"$s.Speak([IO.File]::ReadAllText('{txt}'));$s.Dispose()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
    return out


def decode(path: Path) -> np.ndarray:
    """Decode any audio file to 48 kHz mono float32 (cached)."""
    key = hashlib.sha1(f"{path}|{path.stat().st_mtime_ns}".encode()).hexdigest()[:16]
    wav = CACHE / f"pcm_{key}.wav"
    if not wav.exists():
        CACHE.mkdir(exist_ok=True)
        ffrun("-i", path, "-ac", 1, "-ar", SR, "-sample_fmt", "s16", wav)
    with wave.open(str(wav)) as w:
        return (
            np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        )


def edge_fades(a: np.ndarray, ms: float = 25) -> np.ndarray:
    """Short raised-cosine fades so no clip starts or stops on a non-zero sample."""
    n = min(int(SR * ms / 1000), len(a) // 2)
    if n:
        r = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, n, dtype=np.float32))
        a = a.copy()
        a[:n] *= r
        a[-n:] *= r[::-1]
    return a


def trim_quiet(a: np.ndarray, thr_db: float = -50, pad: float = 0.12) -> np.ndarray:
    """Trim leading/trailing silence with a low threshold and a generous pad (draft clips)."""
    loud = np.flatnonzero(np.abs(a) > 10 ** (thr_db / 20))
    if len(loud):
        p = int(pad * SR)
        a = a[max(0, loud[0] - p) : loud[-1] + p]
    return edge_fades(a)


@dataclass
class Cue:
    id: str
    text: str
    caption: str
    start: float = 0.0
    end: float = 0.0
    show_end: float = 0.0  # subtitle end: 0.15 s after speech, never past the next cue


@dataclass
class Scene:
    id: str
    cues: list[Cue]
    start: float = 0.0
    end: float = 0.0
    segments: list[tuple[float, np.ndarray]] = field(default_factory=list)
    text: str = ""
    char_t: list[float] = field(default_factory=list)  # absolute start time of each character

    def c(self, i: int) -> float:
        """Start time of the scene's i-th cue, relative to the scene."""
        return self.cues[i].start - self.start

    def at(self, word: str) -> float:
        """Start time of the first occurrence of `word` in the scene's narration, relative."""
        return self.char_t[self.text.index(word)] - self.start


def scene_text(scene: dict) -> str:
    return " ".join(c["text"] for c in scene["cues"])


def recorded_label() -> str:
    meta = NARR / "voice.json"
    if meta.exists():
        m = json.loads(meta.read_text(encoding="utf-8"))
        return f"{m['provider']} voice '{m['voice']}' ({m['model_id']}, one take per scene)"
    return "recorded takes"


def elevenlabs_takes(
    voice_name: str, model: str, stability: float, similarity: float, speed: float
) -> None:
    """Write narration/scene_<id>.mp3 and its character timings for scenes that have no take yet.

    One continuous take per scene keeps the prosody natural; the character timestamps place the
    subtitles. The API key is read from ELEVENLABS_API_KEY and never stored. Delete a scene's
    .mp3 and .json to regenerate it.
    """
    import base64
    import urllib.error
    import urllib.request

    key = os.environ.get("ELEVENLABS_API_KEY")
    if not key:
        sys.exit("Set ELEVENLABS_API_KEY in this shell to generate ElevenLabs narration.")
    hdr = {
        "xi-api-key": key,
        "Content-Type": "application/json",
        "User-Agent": "portfolio-video/1.0",
    }

    def call(req):
        try:
            with urllib.request.urlopen(req) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            sys.exit(
                f"ElevenLabs {e.code} on {req.full_url.split('?')[0]}: "
                f"{e.read().decode(errors='replace')[:500]}"
            )

    voices = json.loads(
        call(urllib.request.Request("https://api.elevenlabs.io/v1/voices", headers=hdr))
    )["voices"]
    match = [v for v in voices if v["name"].strip().lower() == voice_name.strip().lower()]
    if not match:
        sys.exit(f"Voice {voice_name!r} not found. Voices: {[v['name'] for v in voices]}")
    vid = match[0]["voice_id"]
    scenes = json.loads((SRC / "narration.json").read_text(encoding="utf-8"))["scenes"]
    texts = [scene_text(sc) for sc in scenes]
    NARR.mkdir(exist_ok=True)
    settings = {
        "stability": stability,
        "similarity_boost": similarity,
        "style": 0.0,
        "use_speaker_boost": False,
        "speed": speed,
    }
    for i, sc in enumerate(scenes):
        mp3, js = NARR / f"scene_{sc['id']}.mp3", NARR / f"scene_{sc['id']}.json"
        if mp3.exists() and js.exists():
            continue
        body = {
            "text": texts[i],
            "model_id": model,
            "voice_settings": settings,
            "previous_text": texts[i - 1] if i else None,
            "next_text": texts[i + 1] if i + 1 < len(texts) else None,
        }
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{vid}/with-timestamps?output_format=mp3_44100_128"
        res = json.loads(
            call(
                urllib.request.Request(
                    url, data=json.dumps(body).encode(), headers=hdr, method="POST"
                )
            )
        )
        mp3.write_bytes(base64.b64decode(res["audio_base64"]))
        js.write_text(
            json.dumps({"text": texts[i], "alignment": res["alignment"]}), encoding="utf-8"
        )
        print(f"  ElevenLabs take for scene {sc['id']} written")
    (NARR / "voice.json").write_text(
        json.dumps(
            {
                "provider": "ElevenLabs",
                "voice": voice_name,
                "model_id": model,
                **settings,
                "takes": "one per scene, with character timestamps",
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def build_timeline(voice: str, rate: int) -> tuple[list[Scene], float, str]:
    spec = json.loads((SRC / "narration.json").read_text(encoding="utf-8"))
    scenes, t, sources = [], 0.0, set()
    for s in spec["scenes"]:
        cues = [Cue(c["id"], c["text"], c.get("caption", c["text"])) for c in s["cues"]]
        sc = Scene(s["id"], cues, start=t)
        t += LEAD
        mp3, js = NARR / f"scene_{s['id']}.mp3", NARR / f"scene_{s['id']}.json"
        if mp3.exists() and js.exists():
            sources.add(recorded_label())
            al = json.loads(js.read_text(encoding="utf-8"))
            text, st, en = (
                al["text"],
                al["alignment"]["character_start_times_seconds"],
                al["alignment"]["character_end_times_seconds"],
            )
            if text != scene_text(s):
                sys.exit(
                    f"Scene {s['id']}: narration.json changed; "
                    f"delete {mp3.name} and {js.name} to regenerate."
                )
            audio = decode(mp3)
            t0 = max(0.0, st[0] - 0.15)
            t1 = min(len(audio) / SR, en[-1] + 0.35)
            seg = edge_fades(audio[int(t0 * SR) : int(t1 * SR)], 30)
            pos = 0
            for cue, c in zip(cues, s["cues"], strict=True):
                i = text.index(c["text"], pos)
                j = i + len(c["text"]) - 1
                pos = j + 1
                cue.start, cue.end = t + st[i] - t0, t + en[j] - t0
            sc.text, sc.char_t = text, [t + x - t0 for x in st]
            sc.segments.append((t, seg))
            t += len(seg) / SR
        else:
            for cue, c in zip(cues, s["cues"], strict=True):
                rec = next(
                    (p for e in ("wav", "mp3", "m4a") if (p := NARR / f"{c['id']}.{e}").exists()),
                    None,
                )
                sources.add("recorded clips" if rec else f"draft ({voice})")
                seg = trim_quiet(decode(rec or draft_tts(c["text"], voice, rate)))
                cue.start, cue.end = t + 0.1, t + len(seg) / SR - 0.1
                k = len(c["text"]) + 1
                sc.char_t += [cue.start + (cue.end - cue.start) * q / k for q in range(k)]
                sc.text += c["text"] + " "
                sc.segments.append((t, seg))
                t += len(seg) / SR + GAP
            t -= GAP
        t += TAIL + float(s.get("hold", 0))
        sc.end = t
        scenes.append(sc)
    allc = [c for sc in scenes for c in sc.cues]
    for c, nxt in zip(allc, [*allc[1:], None], strict=True):
        c.show_end = c.end + 0.15 if nxt is None else min(c.end + 0.15, nxt.start - 0.04)
    return scenes, t, " + ".join(sorted(sources))


def write_narration(scenes: list[Scene], total: float) -> Path:
    buf = np.zeros(int(math.ceil(total * SR)) + SR, dtype=np.float32)
    for s in scenes:
        for t, seg in s.segments:
            i = int(round(t * SR))
            buf[i : i + len(seg)] += seg
    pcm = (np.clip(buf[: int(total * SR)], -1, 1) * 32767).astype(np.int16)
    out = CACHE / "narration_raw.wav"
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    clean = CACHE / "narration.wav"
    hp = ffpipe(["-i", out, "-af", "highpass=f=80"], None)
    den = nlmeans(np.frombuffer(hp, np.float32))
    ffpipe(["-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", SR, "-c:a", "pcm_s16le", clean], den)
    return clean


def ts(t: float, sep: str) -> str:
    ms = round(t * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02}{sep}{ms:03}"


def write_subtitles(scenes: list[Scene]) -> None:
    """SRT and VTT: at most two lines of about 46 characters; longer cues are split in time."""
    import textwrap

    srt, vtt, n = [], ["WEBVTT", ""], 0
    for c in (c for s in scenes for c in s.cues):
        lines = textwrap.wrap(c.caption, 46)
        chunks = [lines[i : i + 2] for i in range(0, len(lines), 2)]
        total = sum(len(" ".join(ch)) for ch in chunks)
        t0, span = c.start, c.show_end - c.start
        for ch in chunks:
            t1 = t0 + span * len(" ".join(ch)) / total
            n += 1
            srt += [str(n), f"{ts(t0, ',')} --> {ts(t1, ',')}", *ch, ""]
            vtt += [f"{ts(t0, '.')} --> {ts(t1, '.')}", *ch, ""]
            t0 = t1
    (OUT / f"{NAME}.en.srt").write_text("\n".join(srt), encoding="utf-8")
    (OUT / f"{NAME}.en.vtt").write_text("\n".join(vtt), encoding="utf-8")


# ----------------------------------------------------------------------------- visuals
_img_cache: dict[str, Image.Image] = {}
PAD = 600


def source(name: str) -> Image.Image:
    """A report figure or a docs/media image, padded with its own edge colour so the camera can
    leave its edges. Names: 'fig:<file stem>' or 'media:<file stem>'."""
    if name not in _img_cache:
        kind, ref = name.split(":")
        im = Image.open((MEDIA if kind == "media" else FIGS) / f"{ref}.png").convert("RGB")
        edge = im.getpixel((im.width - 4, im.height - 4))
        bg = Image.new("RGB", (im.width + 2 * PAD, im.height + 2 * PAD), edge)
        bg.paste(im, (PAD, PAD))
        _img_cache[name] = bg
    return _img_cache[name]


LOGO = Image.open(SRC / "assets" / "sa-monogram-1024.png").convert("RGBA")
LOGO = LOGO.crop(LOGO.getbbox())
_logo_cache: dict[int, Image.Image] = {}


def logo(h: int) -> Image.Image:
    if h not in _logo_cache:
        _logo_cache[h] = LOGO.resize((round(LOGO.width * h / LOGO.height), h), Image.LANCZOS)
    return _logo_cache[h]


# panel (image viewport) geometry
PX, PY, PW, PH = 688, 168, 1136, 720
LX, LW = 96, 520  # left text column


@dataclass
class Cam:
    cx: float
    cy: float
    w: float


def cam_at(a: Cam, b: Cam, e: float) -> Cam:
    return Cam(lerp(a.cx, b.cx, e), lerp(a.cy, b.cy, e), lerp(a.w, b.w, e))


def panel_view(name: str, cam: Cam, hl: list[tuple[tuple, float]]) -> Image.Image:
    """Image viewport with highlight boxes given in source pixels and opacity."""
    src = source(name)
    h = cam.w * PH / PW
    x0, y0 = cam.cx - cam.w / 2 + PAD, cam.cy - h / 2 + PAD
    view = src.resize((PW, PH), Image.BICUBIC, box=(x0, y0, x0 + cam.w, y0 + h))
    if any(a > 0 for _, a in hl):
        ov = Image.new("RGBA", (PW, PH), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        k = PW / cam.w
        for (bx0, by0, bx1, by1), a in hl:
            if a <= 0:
                continue
            r = [(bx0 + PAD - x0) * k, (by0 + PAD - y0) * k]
            r += [(bx1 + PAD - x0) * k, (by1 + PAD - y0) * k]
            od.rounded_rectangle(r, radius=10, outline=(*hexrgb(BRONZE), round(255 * a)), width=5)
        view = Image.alpha_composite(view.convert("RGBA"), ov).convert("RGB")
    return view


def frame_panel(img: Image.Image) -> None:
    ImageDraw.Draw(img).rectangle((PX - 1, PY - 1, PX + PW, PY + PH), outline=GRID, width=1)


def chrome(img: Image.Image, d: ImageDraw.ImageDraw) -> None:
    lg = logo(46)
    img.paste(lg, (LX, 52), lg)
    x = LX + lg.width + 18
    d.text((x, 50), PROJECT, font=sans_sb(23), fill=FOREST)
    tracked(d, (x, 82), "SIGNAL & STRUCTURE", mono(15), MUTED, 0.18)
    label, f = "ILLUSTRATIVE LINE DATA  ·  PUBLIC RATE ANCHOR", mono_m(16)
    wch = f.getlength(label) + 0.16 * 16 * (len(label) - 1) + 40
    d.rounded_rectangle((W - 96 - wch, 56, W - 96, 92), radius=18, outline=BRONZE, width=2)
    tracked(d, (W - 96 - wch / 2, 64), label, f, BRONZE, 0.16, anchor="m")


def kicker(d, t, t0, num, label, y=210):
    a = fade(t, t0)
    tracked(d, (LX, y), f"{num}  {label}", mono_m(18), mix(BRONZE, IVORY, a), 0.2)


def vis(t: float, t0: float, t1: float | None = None, dur: float = 0.5) -> float:
    """Opacity: fade in at t0 and, when t1 is given, fade out at t1."""
    a = fade(t, t0, dur)
    return a * (1 - fade(t, t1, 0.35)) if t1 is not None else a


def text_block(d, t, t0, xy, text, f, color, width, lh=1.22, rise=14, t1=None, bg=IVORY):
    a = vis(t, t0, t1)
    if a <= 0:
        return xy[1]
    x, y = xy
    y += (1 - fade(t, t0, 0.5)) * rise
    for line in wrap(text, f, width):
        d.text((x, y), line, font=f, fill=mix(color, bg, a))
        y += f.size * lh
    return y


def stat(d, t, t0, x, y, value, label, color=FOREST, size=64, width=LW, t1=None):
    a = vis(t, t0, t1)
    if a <= 0:
        return
    y += (1 - fade(t, t0, 0.5)) * 12
    d.text((x, y), value, font=serif(size), fill=mix(color, IVORY, a))
    yy = y + size * 1.08
    for line in wrap(label, sans(21), width):
        d.text((x, yy), line, font=sans(21), fill=mix(MUTED, IVORY, a))
        yy += 28


def caption(d: ImageDraw.ImageDraw, scenes: list[Scene], T: float) -> None:
    for s in scenes:
        for c in s.cues:
            if c.start - 0.05 <= T <= c.show_end:
                a = min(fade(T, c.start - 0.05, 0.12), 1 - fade(T, c.show_end - 0.12, 0.12))
                f = sans_m(36)
                lines = wrap(c.caption, f, 1500)
                y = 1012 - len(lines) * 46
                for ln in lines:
                    d.text((W / 2, y), ln, font=f, fill=mix(FOREST, IVORY, a), anchor="ma")
                    y += 46
                return


def card(d, box, a: float, fill=APPBG) -> None:
    d.rectangle(box, fill=mix(fill, IVORY, a), outline=mix(GRID, IVORY, a))


def dashed(d, x0, y0, x1, y1, fill, width=2, dash=10, gap=8) -> None:
    n = math.hypot(x1 - x0, y1 - y0)
    k = 0.0
    while k < n:
        e = min(k + dash, n)
        d.line(
            (
                x0 + (x1 - x0) * k / n,
                y0 + (y1 - y0) * k / n,
                x0 + (x1 - x0) * e / n,
                y0 + (y1 - y0) * e / n,
            ),
            fill=fill,
            width=width,
        )
        k += dash + gap


# ---- charts drawn from the committed tables
def station_chart(d, f: Facts, box, grow: float, hl: float, busy: float) -> None:
    """Work content per station (current line) against the takt at 42 and 47 aircraft."""
    x0, y0, x1, y1 = box
    d.text((x0, y0), "Work content per station against takt", font=serif(32), fill=FOREST)
    d.text(
        (x0, y0 + 46),
        "Mean minutes per panel, current balance. Busy time from the simulation at 47 aircraft.",
        font=sans(19),
        fill=MUTED,
    )
    st = f.oee["lines"]["A"]["stations"]
    lx, bx0, bx1 = x0, x0 + 70, x1 - 170
    ry0, ry1 = y0 + 112, y1 - 30
    step = (ry1 - ry0) / 5
    vmax = 120
    xs = lambda v: bx0 + (bx1 - bx0) * v / vmax  # noqa: E731
    for v in (0, 20, 40, 60, 80, 100, 120):
        d.line((xs(v), ry0 - 6, xs(v), ry1), fill=GRID, width=1)
        d.text((xs(v), ry1 + 6), str(v), font=mono(15), fill=MUTED, anchor="ma")
    for i, (sid, load) in enumerate(f.loads("A")):
        g = ease((grow - i * 0.06) / 0.5)
        yc = ry0 + step * (i + 0.5)
        bh = step * 0.56
        s3 = sid == "S3"
        col = mix(BRONZE, SAGE, hl) if s3 else SAGE
        d.text((lx, yc), sid, font=sans_sb(20) if s3 else sans(20), fill=TEXT, anchor="lm")
        if g > 0:
            d.rectangle((bx0, yc - bh / 2, xs(load * g), yc + bh / 2), fill=col)
            d.text((xs(load * g) - 10, yc), str(load), font=mono_m(17), fill=IVORY, anchor="rm")
        if busy > 0:
            b = st[sid]["busy"] * 100
            c = mix(BRONZE if s3 else MUTED, APPBG, busy)
            d.text(
                (x1, yc), f"busy {b:.1f}%", font=mono_m(17) if s3 else mono(17), fill=c, anchor="rm"
            )
    for tk, lab, col, dx, anc in (
        (f.takt42, "takt at 42", MUTED, 8, "ls"),
        (f.takt47, "takt at 47", FOREST, -8, "rs"),
    ):
        dashed(d, xs(tk), ry0 - 14, xs(tk), ry1, col, 2, 6, 6)
        d.text((xs(tk) + dx, ry0 - 16), f"{lab}  {tk:.1f}", font=mono(15), fill=col, anchor=anc)


def loss_chart(d, f: Facts, box, a: float) -> None:
    """Loss Pareto at S3, current line at 47 aircraft (minutes per month)."""
    if a <= 0:
        return
    x0, y0, x1, _ = box
    c = lambda col: mix(col, APPBG, a)  # noqa: E731
    d.text((x0, y0), "S3 losses, minutes per month", font=serif(28), fill=c(FOREST))
    bx0, bx1 = x0 + 270, x1 - 120
    vmax = 800
    xs = lambda v: bx0 + (bx1 - bx0) * v / vmax  # noqa: E731
    for i, (lab, v) in enumerate(f.s3_losses):
        yc = y0 + 72 + i * 42
        d.text((x0, yc), lab, font=sans(19), fill=c(TEXT), anchor="lm")
        d.rectangle((bx0, yc - 13, xs(v * ease(a)), yc + 13), fill=c(FOREST if i == 0 else SAGE))
        d.text((xs(v * ease(a)) + 10, yc), f"{v:,.0f}", font=mono_m(17), fill=c(TEXT), anchor="lm")
    tot = sum(v for _, v in f.s3_losses)
    load = dict(f.loads("A"))["S3"]
    d.text(
        (x0, y0 + 210),
        f"{tot:,.0f} min, about {tot / load:.0f} panels at {load} min each.  Gap to {f.demand}: "
        f"{f.gap:.1f} panels.",
        font=sans_m(19),
        fill=c(BRONZE),
    )


def rpw_mini(d, f: Facts, box, a: float) -> None:
    """Station times, current balance vs Ranked Positional Weight, against the 47 takt."""
    x0, y0, x1, y1 = box
    c = lambda col: mix(col, APPBG, a)  # noqa: E731
    groups = [("Current", f.loads("A"), SAGE), ("RPW", f.loads("B"), FOREST)]
    vmax = 110
    gw = (x1 - x0) / 2
    yb = lambda v: y1 - (y1 - y0 - 30) * v / vmax  # noqa: E731
    for g, (lab, loads, col) in enumerate(groups):
        gx = x0 + g * gw
        bw = (gw - 30) / len(loads)
        for i, (_, v) in enumerate(loads):
            bx = gx + 8 + i * bw
            hc = BRONZE if v == 104 else col
            d.rectangle((bx, yb(v * ease(a)), bx + bw - 6, y1), fill=c(hc))
        d.text((gx + gw / 2 - 10, y1 + 8), lab, font=mono(15), fill=c(MUTED), anchor="ma")
    dashed(d, x0, yb(f.takt47), x1, yb(f.takt47), c(TEXT), 2, 5, 5)
    d.text((x1, yb(f.takt47) - 4), f"takt {f.takt47:.1f}", font=mono(14), fill=c(TEXT), anchor="rs")


# ----------------------------------------------------------------------------- scenes
def sc_problem(img, d, s: Scene, t, f: Facts):
    chrome(img, d)
    kicker(d, t, 0.1, "01", "THE PROBLEM")
    text_block(
        d,
        t,
        s.c(0),
        (LX, 262),
        "Boeing's Q2 2026 10-Q has the 737 moving from 42 to 47 aircraft a month. The line "
        "modeled here is fictional: an electrical panel fitted four times per aircraft.",
        sans(25),
        MUTED,
        LW,
        1.4,
    )
    y = text_block(d, t, s.c(2), (LX, 540), "Which fix closes the gap", serif(48), FOREST, LW, 1.12)
    text_block(
        d,
        t,
        s.c(2) + 0.3,
        (LX, y),
        "for the least cost per extra panel?",
        serif_i(48),
        BRONZE,
        LW,
        1.12,
    )
    # the project banner first, then the ramp it asks for
    e = ease(t / 4.0)
    v = panel_view(
        "media:banner-github-1280x640", cam_at(Cam(640, 320, 1300), Cam(560, 300, 1180), e), []
    )
    img.paste(v, (PX, PY))
    sw = s.c(1) - 0.3
    b = fade(t, sw, 0.6)
    if b > 0:
        ov = Image.new("RGB", (PW, PH), FOREST)
        od = ImageDraw.Draw(ov)
        tracked(od, (56, 50), "THE RAMP-UP, PER MONTH", mono_m(17), SAGE, 0.2)
        rows = [
            ("AIRCRAFT", "42", "47", "public rate, Boeing 10-Q"),
            ("PANELS  ·  4 PER AIRCRAFT", "168", "188", "demand on the panel line"),
            ("TAKT  ·  315 H A MONTH", f"{f.takt42:.1f}", f"{f.takt47:.1f}", "minutes per panel"),
        ]
        starts = [sw + 0.3, s.at("one sixty"), s.at("one eighty") + 0.6]
        for i, (k, a0, a1, note) in enumerate(rows):
            a = fade(t, starts[i], 0.55)
            if a <= 0:
                continue
            y = 130 + i * 178 + (1 - a) * 12
            tracked(od, (92, y), k, mono_m(16), mix(BRONZE, FOREST, a), 0.2)
            od.text((92, y + 30), a0, font=serif(84), fill=mix(SAGE, FOREST, a))
            ax = 92 + serif(84).getlength(a0) + 36
            ac = mix(BRONZE, FOREST, a)
            od.line((ax, y + 82, ax + 52, y + 82), fill=ac, width=3)
            od.polygon([(ax + 60, y + 82), (ax + 46, y + 74), (ax + 46, y + 90)], fill=ac)
            od.text((ax + 92, y + 30), a1, font=serif(84), fill=mix(IVORY, FOREST, a))
            od.text((760, y + 70), note, font=sans(21), fill=mix(SAGE, FOREST, a))
        img.paste(Image.blend(img.crop((PX, PY, PX + PW, PY + PH)), ov, b), (PX, PY))
    frame_panel(img)


METHOD = [
    ("01  CURRENT STATE", "Value stream and takt"),
    ("02  BALANCING", "Ranked Positional Weight"),
    ("03  SIMULATION", "SimPy model, validated"),
]
_thumb_cache: dict[str, Image.Image] = {}


def sc_method(img, d, s: Scene, t, f: Facts):
    chrome(img, d)
    kicker(d, t, 0.1, "02", "METHOD")
    text_block(
        d,
        t,
        0.2,
        (LX, 262),
        "Current state, bottleneck, scenarios, decision.",
        serif(46),
        FOREST,
        LW,
        1.12,
    )
    text_block(
        d,
        t,
        0.7,
        (LX, 430),
        "Illustrative line data: 25 tasks with times and precedence, 5 stations with MTBF, MTTR "
        "and rework rates. Only the aircraft rates are public.",
        sans(22),
        MUTED,
        LW,
        1.4,
    )
    cw, gap = (PW - 2 * 28) / 3, 28
    bodies = [
        f"VSM at 42 aircraft: lead time {f.vsm_lead:.1f} working days, value-added ratio "
        f"{f.vsm_va:.1f}%. Takt {f.takt47:.1f} min at 47.",
        f"Five stations kept; largest station 104 to {f.rpw_max} min, balance efficiency "
        f"{f.eff_cur:.1f}% to {f.eff_rpw:.1f}%.",
        "Lognormal times, failures, rework, finite buffers. Checked with M/M/1, Little's Law and "
        f"a Welch warm-up plot; {f.reps} replications per scenario.",
    ]
    starts = [0.5, s.at("SimPy") - 0.6, s.at("failures") - 0.2]
    for i, (k, title) in enumerate(METHOD):
        a = fade(t, starts[i], 0.55)
        if a <= 0:
            continue
        x = PX + i * (cw + gap)
        y = PY + (1 - a) * 22
        card(d, (x, y, x + cw, y + PH), a)
        tracked(d, (x + 26, y + 28), k, mono_m(16), mix(BRONZE, IVORY, a), 0.18)
        yy = y + 64
        for ln in wrap(title, serif(32), cw - 52):
            d.text((x + 26, yy), ln, font=serif(32), fill=mix(FOREST, IVORY, a))
            yy += 38
        yy += 10
        for ln in wrap(bodies[i], sans(19), cw - 52):
            d.text((x + 26, yy), ln, font=sans(19), fill=mix(MUTED, IVORY, a))
            yy += 27
        vy = y + 420
        if i == 0:
            for j, (val, lab) in enumerate(
                ((f"{f.vsm_lead:.1f}", "days lead time"), (f"{f.vsm_va:.1f}%", "value added"))
            ):
                d.text((x + 26, vy + j * 130), val, font=serif(72), fill=mix(FOREST, APPBG, a))
                d.text((x + 26, vy + j * 130 + 82), lab, font=sans(19), fill=mix(MUTED, APPBG, a))
        elif i == 1:
            rpw_mini(d, f, (x + 26, vy + 10, x + cw - 26, y + PH - 60), a)
        else:
            if "welch" not in _thumb_cache:
                im = Image.open(FIGS / "welch_wip.png").convert("RGB")
                im = im.resize(
                    (int(cw - 24), round(im.height * (cw - 24) / im.width)), Image.LANCZOS
                )
                _thumb_cache["welch"] = im
            th = _thumb_cache["welch"]
            tx, ty = int(x + 12), int(vy + 20)
            region = img.crop((tx, ty, tx + th.width, ty + th.height))
            img.paste(Image.blend(region, th, a), (tx, ty))


def sc_bottleneck(img, d, s: Scene, t, f: Facts):
    chrome(img, d)
    kicker(d, t, 0.1, "03", "THE BOTTLENECK")
    load = dict(f.loads("A"))["S3"]
    stat(
        d,
        t,
        s.at("Station") - 0.1,
        LX,
        262,
        f"{load} min",
        f"S3 work content per panel (main harness and crimping), against a {f.takt47:.1f}-minute "
        "takt at 47 aircraft",
        color=BRONZE,
        size=68,
    )
    stat(
        d,
        t,
        s.c(1) + 0.1,
        LX,
        452,
        f"{f.tp('A'):.1f}",
        f"panels a month (± {f.hw('A'):.1f}) against {f.demand}. Kits pile up: lead time "
        f"{f.lead('A'):.1f} working days and growing.",
        size=68,
    )
    lost = sum(v for _, v in f.s3_losses[:2]) / load
    stat(
        d,
        t,
        s.c(2) + 0.1,
        LX,
        660,
        f"{lost:.0f} of {f.gap:.0f}",
        f"missing panels explained by S3's breakdowns and rework. S3 is busy "
        f"{f.s3['busy'] * 100:.1f}% of the time: the gap is capacity, not waste.",
        size=68,
    )
    card(d, (PX, PY, PX + PW, PY + PH), 1)
    station_chart(
        d,
        f,
        (PX + 40, PY + 32, PX + PW - 40, PY + 430),
        grow=(t - 0.2) / 1.6,
        hl=fade(t, s.at("Station")),
        busy=fade(t, s.c(1) + 0.4),
    )
    loss_chart(d, f, (PX + 40, PY + 468, PX + PW - 40, PY + PH - 20), fade(t, s.c(2) - 0.1))


def gain(v: float) -> str:
    """Signed gain with one decimal; -0.0 shows as 0.0, negatives with a true minus sign."""
    r = round(v, 1)
    return "0.0" if r == 0 else f"{r:+.1f}".replace("-", MINUS)


def sc_scenarios(img, d, s: Scene, t, f: Facts):
    chrome(img, d)
    kicker(d, t, 0.1, "04", "SCENARIOS")
    text_block(
        d,
        t,
        0.2,
        (LX, 262),
        f"Seven scenarios, {f.reps} replications each, same seeds.",
        serif(46),
        FOREST,
        LW,
        1.12,
    )
    tb = s.at("an extra") - 0.1
    for i, k in enumerate(("C", "D")):
        sc = f.scen[k]
        name = sc["name"].split(" (")[0]
        text_block(
            d,
            t,
            tb + i * 0.3,
            (LX, 436 + i * 40),
            f"{k}  {name}: {gain(sc['gain_vs_a'])} ± {sc['gain_half_width']:.1f}",
            sans(22),
            MUTED,
            LW,
            1.3,
        )
    text_block(
        d,
        t,
        tb + 0.8,
        (LX, 520),
        "No measurable gain: S3 is never blocked and almost never starved.",
        sans(20),
        MUTED,
        LW,
        1.35,
    )
    stat(
        d,
        t,
        s.c(1) + 0.1,
        LX,
        620,
        f"{f.tp('B'):.1f}",
        f"B, rebalanced (RPW): +{f.scen['B']['gain_vs_a']:.1f} panels for US$ {f.costs['B']} per "
        f"extra panel, {f.demand - f.tp('B'):.1f} short of {f.demand}",
        size=68,
    )
    e1 = ease((t - 0.2) / 2.5)
    cam = cam_at(Cam(640, 453, 1440), Cam(610, 450, 1360), e1)
    e2 = ease((t - s.c(1) + 0.2) / 1.6)
    cam = cam_at(cam, Cam(660, 420, 1300), e2)
    hl = [
        ((4, 352, 700, 486), vis(t, tb, s.c(1))),
        ((150, 272, 1124, 322), fade(t, s.c(1) + 0.6)),
    ]
    img.paste(panel_view("fig:scenarios_throughput", cam, hl), (PX, PY))
    frame_panel(img)


def sc_decision(img, d, s: Scene, t, f: Facts):
    chrome(img, d)
    kicker(d, t, 0.1, "05", "DECISION")
    stat(
        d,
        t,
        s.c(0) + 0.2,
        LX,
        262,
        f"US$ {f.costs['F']}",
        f"per extra panel for scenario F: RPW rebalancing plus 40% shorter repairs on the "
        f"crimping work, {f.tp('F'):.1f} ± {f.hw('F'):.1f} panels a month",
        size=68,
    )
    text_block(
        d,
        t,
        s.at("against") - 0.1,
        (LX, 470),
        f"Sixth station: US$ {f.costs['G']}. Rebalancing plus 1.4 h of overtime a month: "
        f"US$ {f.costs['B+OT']} (an estimate, not simulated).",
        sans(21),
        MUTED,
        LW,
        1.4,
    )
    stat(
        d,
        t,
        s.c(1) + 0.1,
        LX,
        610,
        f"{f.lead('A'):.1f} to {f.dbr_lead:.1f}",
        "working days of lead time on the current line, releasing kits at the bottleneck's pace "
        "(drum-buffer-rope) at almost no cost",
        color=BRONZE,
        size=68,
    )
    tw = s.at("three hundred") - 0.2
    t2 = s.c(1) - 0.2
    cam = cam_at(Cam(1000, 707, 2260), Cam(1500, 300, 1000), ease((t - 0.3) / 1.8))
    cam = cam_at(cam, Cam(560, 960, 1080), ease((t - tw) / 1.6))
    cam = cam_at(cam, Cam(1500, 790, 1000), ease((t - t2) / 1.6))
    hl = [
        ((1016, 196, 1944, 342), vis(t, 1.6, tw + 0.4)),
        ((64, 1018, 980, 1088), vis(t, tw + 1.2, t2 + 0.4)),
        ((1016, 824, 1944, 884), fade(t, t2 + 1.4)),
    ]
    img.paste(panel_view("fig:A3", cam, hl), (PX, PY))
    frame_panel(img)


def sc_close(img, d, s: Scene, t, f: Facts):
    a = fade(t, 0.15, 0.6)
    if a > 0:
        lg = logo(150).copy()
        lg.putalpha(lg.getchannel("A").point(lambda v: round(v * a)))
        img.paste(lg, (W // 2 - lg.width // 2, 210), lg)
    d.text((W / 2, 400), PROJECT, font=serif(96), fill=mix(FOREST, IVORY, a), anchor="ma")
    rw = 160 * ease((t - 0.4) / 0.6)
    if rw > 0:
        d.rectangle((W / 2 - rw / 2, 548, W / 2 + rw / 2, 552), fill=BRONZE)
    b = fade(t, s.c(0) + 0.6)
    tracked(
        d, (W / 2, 578), "SIGNAL & STRUCTURE", mono_m(28), mix(FOREST, IVORY, b), 0.3, anchor="m"
    )
    d.text(
        (W / 2, 640),
        "Value stream mapping, line balancing, discrete-event simulation and the Theory of "
        "Constraints for a rate ramp-up",
        font=sans(24),
        fill=mix(MUTED, IVORY, b),
        anchor="ma",
    )
    c = fade(t, s.c(1))
    d.text(
        (W / 2, 724),
        "github.com/stephanyalves-eng/p3-assembly-line-simulation",
        font=mono(22),
        fill=mix(MUTED, IVORY, c),
        anchor="ma",
    )
    d.text(
        (W / 2, 770),
        "Line, task times, failure rates and costs: illustrative. Aircraft rates: public "
        "(Boeing Q2 2026 10-Q).",
        font=sans_m(22),
        fill=mix(BRONZE, IVORY, c),
        anchor="ma",
    )


SCENES = {
    "problem": sc_problem,
    "method": sc_method,
    "bottleneck": sc_bottleneck,
    "scenarios": sc_scenarios,
    "decision": sc_decision,
    "close": sc_close,
}


def scene_frame(s: Scene, T: float, f: Facts) -> Image.Image:
    img = Image.new("RGB", (W, H), IVORY)
    d = ImageDraw.Draw(img)
    SCENES[s.id](img, d, s, T - s.start, f)
    return img


def frame(scenes: list[Scene], T: float, f: Facts, captions: bool) -> Image.Image:
    i = next((k for k, s in enumerate(scenes) if s.end > T), len(scenes) - 1)
    s = scenes[i]
    img = scene_frame(s, T, f)
    if i > 0 and T - s.start < XFADE:
        prev = scene_frame(scenes[i - 1], T, f)
        img = Image.blend(prev, img, ease((T - s.start) / XFADE))
    if captions:
        caption(ImageDraw.Draw(img), scenes, T)
    return img


# ----------------------------------------------------------------------------- outputs
def thumbnail(f: Facts) -> None:
    img = Image.new("RGB", (W, H), IVORY)
    d = ImageDraw.Draw(img)
    chrome(img, d)
    tracked(d, (LX, 222), "INDUSTRIAL OPTIMIZATION", mono_m(20), BRONZE, 0.2)
    y = 272
    for ln, fnt, col in (
        ("Ramping a line", serif(80), FOREST),
        ("from 42 to 47", serif(80), FOREST),
        ("aircraft a month", serif_i(80), BRONZE),
    ):
        d.text((LX, y), ln, font=fnt, fill=col)
        y += 90
    for i, ln in enumerate(
        (
            f"Current line: {f.tp('A'):.1f} of {f.demand} panels.",
            f"Bottleneck S3: {dict(f.loads())['S3']} min against a {f.takt47:.1f} takt.",
            f"Recommended: F, US$ {f.costs['F']} per extra panel.",
        )
    ):
        d.text((LX, y + 40 + i * 42), ln, font=sans(27), fill=MUTED)
    v = panel_view(
        "fig:scenarios_throughput",
        Cam(640, 453, 1440),
        [((112, 604, 1140, 654), 1.0)],
    )
    img.paste(v, (PX, PY))
    frame_panel(img)
    img.save(OUT / f"{NAME}-thumbnail.png", optimize=True)


def render(scenes, total, f, captions, out: Path, audio: Path) -> None:
    n = int(round(total * FPS))
    tmp = out.with_suffix(".partial.mp4")
    cmd = [
        FF,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{W}x{H}",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-i",
        str(audio),
        "-map",
        "0:v",
        "-map",
        "1:a",
        "-c:v",
        "libx264",
        "-preset",
        "slow",
        "-crf",
        "18",
        "-profile:v",
        "high",
        "-level",
        "4.1",
        "-x264-params",
        "colorprim=bt709:transfer=bt709:colormatrix=bt709",
        "-pix_fmt",
        "yuv420p",
        "-g",
        str(FPS * 2),
        "-bf",
        "2",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-colorspace",
        "bt709",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-t",
        f"{n / FPS:.3f}",
        "-movflags",
        "+faststart",
        str(tmp),
    ]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert p.stdin
    for k in range(n):
        p.stdin.write(frame(scenes, k / FPS, f, captions).tobytes())
        if k % (FPS * 5) == 0:
            print(f"  {k / FPS:5.1f}s / {total:.1f}s", flush=True)
    p.stdin.close()
    if p.wait():
        sys.exit("ffmpeg failed")
    try:
        os.replace(tmp, out)
    except PermissionError:
        sys.exit(
            f"{out.name} is open in another program; close it and rename {tmp.name} to {out.name}."
        )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--draft-voice", default="Microsoft Zira Desktop")
    ap.add_argument("--draft-rate", type=int, default=0)
    ap.add_argument(
        "--elevenlabs-voice", help="generate missing clips with this ElevenLabs voice name"
    )
    ap.add_argument("--elevenlabs-model", default="eleven_multilingual_v2")
    ap.add_argument("--stability", type=float, default=0.55)
    ap.add_argument("--similarity", type=float, default=0.7)
    ap.add_argument(
        "--speed", type=float, default=1.12, help="ElevenLabs speaking speed (0.7 to 1.2)"
    )
    ap.add_argument("--stills", action="store_true", help="write key frames to .cache/stills only")
    ap.add_argument(
        "--no-captions",
        action="store_true",
        help="also render a version without burned-in captions",
    )
    a = ap.parse_args()
    f = load_facts()
    check_narration(f)
    if a.elevenlabs_voice:
        elevenlabs_takes(a.elevenlabs_voice, a.elevenlabs_model, a.stability, a.similarity, a.speed)
    scenes, total, source = build_timeline(a.draft_voice, a.draft_rate)
    print(f"narration: {source}; duration {total:.2f} s")
    if a.stills:
        st = CACHE / "stills"
        st.mkdir(parents=True, exist_ok=True)
        for s in scenes:
            for k, T in enumerate((s.start + 0.2, (s.start + s.end) / 2, s.end - 0.1)):
                frame(scenes, T, f, True).save(st / f"{s.id}_{k}.png")
        thumbnail(f)
        return
    audio = write_narration(scenes, total)
    write_subtitles(scenes)
    thumbnail(f)
    render(scenes, total, f, True, OUT / f"{NAME}.mp4", audio)
    if a.no_captions:
        render(scenes, total, f, False, OUT / f"{NAME}-nocaptions.mp4", audio)
    (OUT / f"{NAME}.render.json").write_text(
        json.dumps(
            {
                "duration_s": round(total, 3),
                "fps": FPS,
                "size": [W, H],
                "narration": source,
                "cues": [
                    {"id": c.id, "start": round(c.start, 3), "end": round(c.end, 3)}
                    for s in scenes
                    for c in s.cues
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print("done")


if __name__ == "__main__":
    main()
