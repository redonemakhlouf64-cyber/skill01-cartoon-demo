# skill01-demo — "The Lost Ball"

SKILL 01 (cinematic 3D cartoon production) demo: a 36 s, 9:16, 3D cartoon
short rendered entirely with Blender 4.5.17 on GitHub Actions (sharded CPU
Cycles), with procedurally generated SFX + music.

**Story:** Mia bounces her ball on a village street — it escapes and rolls
away; Sam chases it down the street, grabs it near a tree, and both wave.

| | |
|---|---|
| Duration / fps | 36.000 s @ 30 fps (1080 frames) |
| Resolution | 1080×1920 (9:16) — `final` preset; `preview` = 540×960 |
| Engine | Cycles CPU, 16 spp + OIDN denoise, AgX Punchy |
| Characters | 2 (Mia, Sam) + ball prop, round white heads, bold shirts |
| Set | persistent `StreetSet` (road, sidewalks, 10 houses, hedges, 6 trees, fence) |
| Cameras | 1 `CameraRig`, 8 shots (establish / medium / low-angle / side-dolly / close / crane) |
| Audio | procedural SFX (steps, bounces, whoosh, pop, impact) + I–V–vi–IV music bed, shot-synced, `mix.wav` 36 s |
| Tests | 45 mock-bpy tests, run locally **and** on CI before rendering |

## Layout

```
.github/workflows/render.yml    dispatch-only sharded render (+ storyboard gate)
.github/scripts/install_blender.sh   pinned, checksum-verified Blender 4.5.17
scripts/scene_kit.py            reusable kit (characters, set, cameras, lights, cycles)
scripts/build_demo.py           the story: 8 shots, 1080 frames
scripts/render_plan.py          shard splitter (CI matrix)
scripts/finalize.py             PNG concat + audio mux + sha256
scripts/sound_gen.py            procedural SFX/music (stdlib)
scripts/build_mix.py            shot-timed audio timeline
scripts/qc_video.py             ffprobe/ebur128 QC report
tests/test_production.py        45 tests, no Blender needed
audio/                          generated wavs + final 36 s mix.wav
```

## Run

```bash
# local tests (no Blender needed)
python3 -m unittest discover -s tests -v

# storyboard gate (renders 3 stills per shot as artifacts)
gh workflow run render.yml -f preset=preview -f shards=4

# final render (24 parallel shards -> final-video-final-<run> artifact)
gh workflow run render.yml -f preset=final -f shards=24

# QC a downloaded master
python3 scripts/qc_video.py demo_final.mp4 --target-duration 36.0 \
    --target-fps 30 --target-size 1080x1920 --out qc_report.json
```

Canonical toolkit lives in the skill:
`VIDEO-INTELLIGENCE/.opencode/skills/skill-01/production/` — fix bugs there
first, then re-vendor.
