# Design system: control-room schematic

Audience: hackathon judges (engineers, hiring managers) and, in the story, the on-call engineer.
Primary job of the UI: make someone *see* that correlation points to the wrong lever and causation points
to the right one, in under 60 seconds, without reading a paragraph.

Source of the visual language: P&ID drawings and engineering drawing sheets (instrument bubbles,
flow lines, the title block in the corner, revision numbers), plus instrument panels (gauges, tabular readouts).
This is deliberately not the dark-mode-plus-neon dashboard, not cream-and-serif, not a card grid.

## Colour tokens (meaning first)
| Token | Hex | Meaning — use ONLY for this |
|---|---|---|
| `--film` | `#E6EBEF` | Page background (drafting film) |
| `--sheet` | `#F4F6F8` | Raised surfaces: panels, the graph sheet |
| `--ink` | `#17283A` | Text, node outlines, axes |
| `--ink-2` | `#4A5B6C` | Secondary text, gridlines at 12% opacity |
| `--cause` | `#1F4FD1` | Real causal edge, causal recommendation |
| `--corr` | `#9AA6B2` | Correlation-only edge (always dashed 4 3), the ML baseline's claims |
| `--act` | `#F2610C` | Intervention: the fix, sliders being moved, the pulse |
| `--act-ink` | `#B93D0A` | Intervention as text, and the Apply button behind white text (WCAG AA: 4.7:1 on film, 5.6:1 under white) |
| `--risk` | `#B3261E` | Failure and failure risk only |
| `--ok` | `#2A7047` | Verified "failure prevented" only |
| inferred | hatch pattern of `--ink-2` at 45°, 6px | Anything AI-inferred or low confidence; never a solid fill |

Check contrast for text (AA). Check `--cause` vs `--act` and `--risk` vs `--ok` with a colour-blind simulator;
meaning is ALSO carried by line style (solid/dashed), shape and labels, never colour alone.

## Type
- UI: **Barlow** 400/500/600 (`@fontsource/barlow`). Readings: **Barlow Semi Condensed** 500/600 with
  `font-variant-numeric: tabular-nums` (`@fontsource/barlow-semi-condensed`).
- Scale (1.25 ratio, 16px base): 12.8 / 16 / 20 / 25 / 31.25 / 39. Line height 1.45 body, 1.15 display.
- Headlines are statements in sentence case. No all-caps labels, no letter-spaced eyebrows,
  no single highlighted word in a headline. Line length under 75 characters.

## Layout (desktop 1440, works down to 1024; mobile shows a read-only summary)
```
┌──────────────────────────────────────────────────────────────────────────────┐
│ CausalTwin   [Cloud checkout ▾]  [Scenario: payment slowdown ▾]   ● Live  ❚❚  │
├───────────────────────────────────────────────┬──────────────────────────────┤
│                                               │  Failure risk  (gauge)       │
│   GRAPH SHEET (faint drafting grid)           │  78% in next 15 min          │
│   left→right schematic, ELK layered layout    ├──────────────────────────────┤
│   instrument bubbles = variables              │  What the ML model says      │
│   solid cobalt = cause, dashed grey = corr    │  vs what actually causes it  │
│                                               ├──────────────────────────────┤
│                              ┌──────────────┐ │  Recommended fix (orange)    │
│                              │ title block  │ │  [Apply fix]  [Try ML's fix] │
│                              │ rev 14, data │ ├──────────────────────────────┤
│                              │ window, conf │ │  What-if sliders             │
├──────────────────────────────┴──────────────┴─┴──────────────────────────────┤
│ TIMELINE: key signals as thin traces + event ticks (deploy, flush, campaign)  │
└──────────────────────────────────────────────────────────────────────────────┘
```
- Left-aligned everything. The graph sheet is the hero: it is the first thing seen, already showing the failing system.
- The right rail is one continuous instrument column separated by spacing and a single 1px ink-10% rule,
  not a stack of identical rounded cards with shadows. Radius: 2px on controls only; sheet and panels are square.
- The **title block** (bottom-right of the graph sheet, as on an engineering drawing) shows graph revision,
  data window, number of resamples, overall stability. It encodes real metadata, it is not decoration.

## Graph nodes (instrument bubbles)
- Measured variable: circle, 1.5px ink outline, tag text inside (e.g. `PAY LAT`), live value below in tabular figures.
- Controllable variable: circle with a horizontal bar through the middle (the P&ID "operator-accessible" cue) + small handle.
- Exogenous (cannot change: traffic, weather): circle with double outline.
- Hidden factor suggested by the engine: dashed circle with hatched fill, labelled "Hidden factor (inferred)".
- Failure node: square with `--risk` outline.
- Edge label: lag (e.g. `2 min`) and stability (`46/50`). Thickness = effect strength (3 steps only).

## Motion
- **Signature moment (only one):** on Apply fix, an orange pulse leaves the intervened node and travels
  along causal edges to the failure node. Each hop waits `lag × 350ms`. Node values tick when the pulse arrives.
  Dashed correlation edges stay completely still. The gauge then falls; a green "Failure prevented" line appears
  on the timeline at the verified moment. Total ≤ 4s.
- On "Try ML's fix": the pulse travels along the dashed correlation edge, **stops halfway and fades**,
  and the gauge does not fall. This contrast is the demo.
- Responsive motion (slider drag updates forecast band, panel expand) is allowed and short (150–200ms).
- No entrance animations on page load besides the graph drawing its edges once (600ms).
- `prefers-reduced-motion`: replace travel with sequential highlight of edges, no movement.

## Copy
- Name things the on-call engineer would: "Failure risk", "Recommended fix", "Why this fix", "How sure we are".
- Buttons say exactly what happens: "Apply fix", "Try the ML model's fix", "Reset scenario", "Inject a fault".
- Toasts reuse the verb: "Fix applied. Failure prevented in simulation."
- Abstain copy: "Not enough evidence to recommend a fix. We have no data with payment replicas above 6.
  Run a controlled test or collect more data."
- Errors name the problem and the fix, no apologies.

## Self-check before calling any UI task done
Take a screenshot (Playwright) and check: does any element look like a generic SaaS dashboard? Is colour used
for anything other than its meaning? Is there more than one attention-grabbing motion? Remove one decoration.
