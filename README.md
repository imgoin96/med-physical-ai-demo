# Medical Physical AI Data Infrastructure (Stealth)

A single-page static site that explains a stealth-stage B2B data infrastructure project and
lets visitors interrogate a synthetic episode of precision-procedure manipulation data.

- **Positioning** — clinical precision-procedure manipulation data, synchronized at 100 Hz,
  standardized for robot learning (LeRobot / HDF5 / Parquet) and replayed in physics
  simulation (NVIDIA Isaac).
- **No build step** — plain HTML, CSS and JavaScript. Opens from a file, deploys to GitHub
  Pages as-is.

Live: <https://imgoin96.github.io/med-physical-ai-demo/>

![Interactive procedure data viewer](preview/03-viewer-desktop.png)

## Structure

```
index.html      sections: hero · problem · data viewer · pipeline · founder · contact
styles.css      dark engineering theme, 1px hairlines, tabular numerals, responsive
app.js          scenario data generation, canvas plots, playback controls
```

## The data viewer

Three procedure scenarios can be switched from the tabs:

| id | scenario | duration | samples |
| --- | --- | --- | --- |
| `needle` | Precision Needle Insertion | 9.00 s | 901 |
| `probe` | Ultrasound Probe Guidance | 8.00 s | 801 |
| `aspiration` | Micro-Aspiration Trajectory | 7.00 s | 701 |

Each scenario is generated at 100 Hz from a seeded pseudo-random source, so the traces are
identical on every load. The viewer renders:

- an **X–Z trajectory** (depth increasing downward, entry surface at `z = 0`, target marked),
- **synchronized signals**: axial force (N) plus pitch and roll (°) on a shared time axis,
- live readouts (depth, lateral offset, force, pitch, roll, frame index) and the current
  `observation.state` vector,
- phase labels: `approach → entry → target hold → retract`.

Playback: `PLAY/PAUSE`, timeline scrub, `0.5× / 1× / 2×`. Space toggles playback while the
viewer is on screen. The episode loops automatically.

### Episode schema (as exported)

```
observation.state   [x_mm, z_mm, f_axial_n, pitch_deg, roll_deg]   float32[5] @ 100 Hz
observation.images  { tool, field }                                synchronized video
action.eef_delta    [dx_mm, dz_mm, dpitch_deg, droll_deg]          float32[4] @ 100 Hz
timestamp_sync_ms   integer, single hardware time base
phase_label         approach | entry | target_hold | retract
outcome_label       study-specific outcome tag
study_meta          { site, operator, trial } — study-scoped pseudonyms, zero PII
```

## Data notice

Every signal shown is a **representative synthetic profile**: generated for pipeline and
layout validation, de-identified, and not recorded from any patient or operator. The banner in
the viewer and the footer both state this.

## Run locally

```bash
cd projects/med-physical-ai-demo
python3 -m http.server 8000
# open http://localhost:8000
```

## Deploy (GitHub Pages)

```bash
gh repo create imgoin96/med-physical-ai-demo --public --source=. --remote=origin --push
gh api -X POST repos/imgoin96/med-physical-ai-demo/pages \
  -f 'source[branch]=main' -f 'source[path]=/'
```

Pages then serves `https://imgoin96.github.io/med-physical-ai-demo/` from the repository root.

## Contact

김가연 (Gayeon Kim) — <gayeonkim.md@gmail.com> · [open.kakao.com/o/sskYeyxh](https://open.kakao.com/o/sskYeyxh)
