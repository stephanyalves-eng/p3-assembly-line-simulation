# Portfolio video: sources and rendering

Builds `../assembly-line-simulation-portfolio.mp4`, its subtitles (`.en.srt`, `.en.vtt`), the
1920x1080 thumbnail and `../assembly-line-simulation-portfolio.render.json` (cue timings and the
narration source). The script, with the source of every figure, is
`../assembly-line-simulation-portfolio-script.md`.

## Files

| File | Role |
|---|---|
| `narration.json` | Script: scenes and cues. One cue is one subtitle. `caption` overrides the subtitle text (for example "171.7" for "one seventy-one point seven"). |
| `build_video.py` | Checks the spoken figures against the reports, builds the timeline from the takes, draws every frame (Pillow) and encodes with ffmpeg. |
| `narration/scene_<id>.mp3` + `.json` | One ElevenLabs take per scene with its character timestamps (voice "Stephany's clone", `eleven_multilingual_v2`, speed 1.12). `voice.json` records the settings. |
| `assets/sa-monogram-1024.png` | Official SA monogram (C2), rasterized unmodified from `sa-monogram-c2-forest.svg` (identical to this repository's `docs/media/sa-mark-light.svg`); same file as in the other portfolio videos. |
| `.cache/` | Decoded audio, review stills and intermediate files (ignored by git). |

Visual inputs: the GitHub banner (`docs/media/banner-github-1280x640.png`) and three report figures
in `reports/figures/` (scenario throughput, Welch plot, A3). The ramp-up figures, the station bars
against takt, the busy times, the S3 loss Pareto and the RPW comparison are drawn from
`reports/tables/scenarios.json`, `oee.json` and `reports/balancing.md`, not from images.

## Requirements

- Python 3.11 or later with Pillow, numpy and imageio-ffmpeg (ffmpeg comes with imageio-ffmpeg).
- Fonts installed: IBM Plex Sans, IBM Plex Mono and Newsreader.
- Windows, for the draft voice only (System.Speech). Recorded takes work anywhere.
- The committed reports. Regenerate them first (`python -m src.scenarios`, `python -m src.oee`, ...)
  if the model changed; the build stops when a spoken figure no longer matches them.

## Narration with ElevenLabs

Set the key in your own shell (it is read from the environment and never written to disk), then
generate the missing takes and render in one step:

```powershell
$env:ELEVENLABS_API_KEY = [Environment]::GetEnvironmentVariable('ELEVENLABS_API_KEY','User')
python docs/media/video/source/build_video.py --elevenlabs-voice "Stephany's clone"
```

Each scene is read as one continuous take (endpoint `with-timestamps`, `mp3_44100_128`), so the
voice keeps its rhythm across sentences; the character timestamps place each subtitle and time
the on-screen highlights. Options: `--elevenlabs-model` (default `eleven_multilingual_v2`),
`--stability` (0.55), `--similarity` (0.7), `--speed` (1.12); style 0, speaker boost off.
Existing takes are kept; delete `narration/scene_<id>.mp3` and `.json` to regenerate a scene. If a
scene's text in `narration.json` changes, the build stops until its take is regenerated.

## Rendering

```powershell
python docs/media/video/source/build_video.py              # video, subtitles, thumbnail
python docs/media/video/source/build_video.py --stills     # review frames in .cache/stills
python docs/media/video/source/build_video.py --no-captions # also a version without burned-in captions
```

Timing follows the takes: each scene adds 0.4 s before its take and 0.45 s after it, with 0.4 s
crossfades and 30 ms fades at every audio edge. Subtitles end before the next one starts.

Audio clean-up: high-pass at 80 Hz, a light non-local-means denoiser that removes the voice
clone's microphone hiss in pauses, and loudness normalization to −16 LUFS (true peak −1.5 dB).
The denoiser is ffmpeg's `anlmdn` (s=0.0005, p=0.002, r=0.006, m=15) reimplemented in numpy
(`nlmeans`), because `anlmdn` in the bundled ffmpeg crashes intermittently with heap corruption on
Windows; the port matches `anlmdn`'s output (correlation 0.99999 on the FlowForge SLP narration).

The MP4 uses `+faststart` for web playback. The render writes `*.partial.mp4` and then replaces
the final file; close any player that has the MP4 open first.
