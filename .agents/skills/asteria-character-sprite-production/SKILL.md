---
name: asteria-character-sprite-production
description: End-to-end playbook, pitfalls, and fixes for producing complete Asteria anime/chibi (e.g. Priconne 2.0-head SD) character packs — SV 9x6 battle sheets, 8-dir/4-dir ARPG (28x8/28x4), 4-distinct-frame field walks (5x8/5x4/3x4 MV), normal maps, faces, lightweight WebP HTML previews, and engine/template integration. Use whenever creating, fixing, or upgrading multi-direction character sprites and animations in Asteria.
---

# Asteria Character Sprite Production Playbook (Lessons Learned & Fixes)

This skill distills every failure mode, visual bug, and proven fix discovered while building the complete **Princess Connect! Re:Dive–style 2.0-head-tall chibi Black Dragon Knight** asset pack (`Asteria_Priconne_Dragon_Knight`) and integrating it across Asteria's JRPG, ARPG, and Multiplayer templates.

Use it alongside `.agents/skills/asteria-asset-production/SKILL.md` whenever generating or refining character sprite packs.

---

## 1. Master Reference & Proportions (Preventing Drift & Head-Size Jitter)

### Pitfall: Head shrinks or pops during wide attacks / jump slashes / victory
- **Why it happens**: Scaling each frame by full-sprite bounding box (`max(w, h)`) shrinks the entire character whenever a slash arc, flame wave, or raised sword widens the bbox (e.g. `swing`, `jump_slash`, `victory`, `evade`, `attack3`).
- **Proven Fix (`place_head_locked`)**:
  1. Lock character identity to **one approved Master Reference** (`1:1`, pure solid `#FFFFFF` background, thick dark ink outlines, clean cel shading, exact proportions such as 2.0-head-tall SD chibi).
  2. Scale frames strictly by **head/hair pixel width** (or matched standing `target_bh` for walk rows), NOT full-frame bbox width:
     - SV Battle (`192×192` cells): lock silver-hair / head width to `~68px`, foot baseline `y=178`.
     - ARPG / Field (`96×96` cells): lock head width to `~34–38px` (or match the row's exact standing body height `bh ≈ 88–92px`), foot baseline `y=89`.
  3. Horizontally center by **head center X**, NOT full-frame bbox center X — otherwise slash arcs shooting left push the character rightward!
  4. Never crop authored sword tips or VFX just to fit an artificial `48×48` box; use `96×96` (field/ARPG) + `render_scale` (e.g. `0.44`) and `192×192` (SV battle) with `"scaling": "smooth"`.

---

## 2. Weapon Grip, Hand Consistency & VFX Trajectory Rules (Hard Invariants)

Enforce these invariants in EVERY prompt and visual QA pass:

| Category | Required Rule | Common AI Failure to Reject Immediately |
| :--- | :--- | :--- |
| **All sword swings** (`swing`, `jump_slash`, `attack`, `attack3`) | **Fixed TWO-HANDED grip** across ALL 3 frames (wind-up → arc → follow-through). | Dropping to one hand mid-swing, "baseball bat" stance, or sword floating detached from hands. |
| **All non-swing motions** (`idle`, `walk`, `hurt`, `dodge`, `chant`, `transform`, `item`) | **Fixed ONE-HANDED grip in the SAME hand** (never swap hands!). Back/`up` view: right hand = viewer's RIGHT side. | Swapping sword to left hand in `up` view or `hurt`/`dodge`; swapping hands while drinking potion in `item` (fix: left hand drinks, right hand holds sword). |
| **Walk sword visibility** | Sword stays **continuously visible & steady** in every walk frame. | Sword blinking in/out between frames. (Only sheathe/hide in `dash` if requested, and keep `dash` pose consistent across all 8 directions.) |
| **`up` (back view) attack / flame wave** | Blade sweeps cleanly **left → right in front of the body** (partially occluded by torso). | Sword flying over the top of the head or slash arc appearing across the character's back. |
| **`down` (front view) attack** | Blade sweeps cleanly **top-right → bottom-left** in front. | Sudden vertical ground-stab or broken arc disconnected from the blade. |
| **Diagonal `attack3` (flame wave)** | Two-handed grip; flame crescent projects **IN FRONT OF the blade tip** aligned to the swing direction. | One-handed swing, flame arc overlapping the body/hilt, or broken trajectory on `up_left`/`up_right`. |
| **`left`/`right` `attack3`** | Strict side profile, two-handed grip, bold flame crescent matching front/back VFX intensity. | Turning 3/4 toward camera or faint/missing flame trail. |
| **`jump_slash`** | Clear launch → mid-air plunge (`-14px` hop) with slash trail → ground-impact shockwave VFX, consistent head size. | Static hop without visible sword swing or shrinking character. |
| **`transform` (龍炎覺醒)** | Pure 3-frame dragon-flame aura awakening, eyes open and focused, upright heroic posture. | Eyes closed, leaning backwards awkwardly, or mixing victory poses into transform slots. |
| **`chant` (ARPG & SV)** | Stationary in place (hands steady, energy orb stable—no morphing or walking/drifting forward). | Character sliding forward or orb wildly changing shape between frames. |
| **`hit` / `hurt`** | Recoil pose (not jumping!) + crisp white-crimson **hit flash** applied programmatically to mid-frame (`frame 1`). | Character jumping happily when hit. |

---

## 3. Walk Cycles — Eliminating the "Dragging / Sliding" Illusion

This was the single trickiest area in 2D character animation. Three separate root causes create the "dragging" look; **all three must be fixed together**:

### Root Cause A: AI clones Stride A into Stride B inside `1×4` walk strips
- **Symptom**: In `down_left`, `left`, and `up_left`, Frame 1 and Frame 3 both put the *same* leg in front, so the hero hops on one leg and drags the other.
- **Fix**:
  - Do **NOT** rely on a single `1×4` generation for side or diagonal strides.
  - Generate **Stride B as a standalone `1:1` image** using Stride A as the identity reference and explicitly instructing: *"Keep exact head/torso/sword/scale; ONLY reverse the legs, hip armor tassets, and free arm to the opposite wide scissor stride."*
  - Visually verify at 2× zoom that the **near leg** and **far leg** truly swap foreground/background positions!

### Root Cause B: Using standing `idle` (`col 0`) as the 4th beat (`[1, 2, 3, 0]`) or reusing one shared passing frame (`[1, 2, 3, 2]`)
- **Symptom**: `[1, 2, 3, 0]` snaps to a stiff two-feet-apart stance every half-cycle; `[1, 2, 3, 2]` works for classic 3-frame RPG Maker MV/MZ, but reusing the exact same crossing frame subtly repeats arm/leg overlap.
- **Fix — Upgrade to 4 Completely Distinct Walk Frames (`Step 1 → Cross A → Step 2 → Cross B`)**:
  1. **Step 1**: Leg A wide forward (Leg A hip armor forward), Leg B wide back (Leg B hip armor back).
  2. **Cross A** (`hop_dy = -2px`): Legs tightly crossed under torso transitioning Step 1 → Step 2; Leg B lifting/passing forward with hip armor rotating toward forward.
  3. **Step 2**: Leg B wide forward (Leg B hip armor forward), Leg A wide back (Leg A hip armor back).
  4. **Cross B** (`hop_dy = -2px`): Opposite tight crossing transitioning Step 2 → Step 1; opposite leg depth overlap, opposite arm swing, and opposite hip-armor tilt.
- **Sheet Slot Mapping (Asteria Standard)**:
  - **ARPG 8-dir (`28×8`) & 4-dir (`28×4`)**: `idle_<dir>` already uses `cols 13–15`, so store `[Cross B, Step 1, Cross A, Step 2]` in `cols 0..3` and set `walk_<dir>` to **`[r*28+1, r*28+2, r*28+3, r*28+0]`**.
  - **Field 4-dir (`5×4`) & 8-dir (`5×8`)**: Store `[Idle, Step 1, Cross A, Step 2, Cross B]` in `cols 0..4` (`idle: [r*5+0]`, `walk: [r*5+1, r*5+2, r*5+3, r*5+4]`).
  - **RPG Maker MV/MZ (`3×4`)**: Store `[Step 1, Cross A, Step 2]` (native 3-col ping-pong `0-1-2-1`).

### Root Cause C: Frozen Side-View Hip Armor Tasset (Optical Dragging Illusion)
- **Symptom**: On dark-armored characters, both legs share the same dark palette. If the large near-hip armor plate (`tasset`) stays pointed backward (`\`) in both Step 1 and Step 2, the human eye reads both silhouettes as identical ("limping / dragging")!
- **Fix**:
  - **Step 1 (Near leg BACK)**: Near hip armor plate angles **BACK-RIGHT (`\`)** over the rear near thigh; near arm swings **FORWARD**.
  - **Step 2 (Near leg FORWARD)**: Near hip armor plate pivots clearly **FORWARD-LEFT (`/`)** directly over the forward near thigh, leaving the darker rear far thigh completely uncovered behind it; near arm swings **BACK**.
  - **Prompting trick**: Image-to-image editing a backward-tasset sprite alone fails because the model preserves the backward armor pixels. Instead, pass **Image 1 = character identity ref** AND **Image 2 = forward-tilted tasset mechanical angle ref** (or start from a neutral vertical crossing frame) and explicitly command removing the plate from the rear hip and redrawing it slanted `/` over the forward thigh!

---

## 4. Background Removal, Splitting & Sheet Assembly

1. **Flood-fill + Enclosed White Pocket Cleanup**:
   - Standard border flood-fill (`flood_remove_white`) misses pure-white background triangles trapped between crossed legs, cape hems, bent arms, and flame slash arcs (`attack3_up_left`, wide scissor strides).
   - **Fix**: After border flood-fill, run a connected-component pass on pure-white pixels (`min(R,G,B) >= 242`, `max-min <= 12`, area `>= 18px`) strictly **below the head/eyes** (`y > 48%` of sprite bbox height, so eye highlights and silver hair are never touched) and clear alpha to `0` (with gentle edge feathering where appropriate).
2. **Connected-Component Splitting (`split_3_by_components`)**:
   - Never blindly slice `1×3` VFX strips (`jump_slash`, `attack3`) at fixed `W/3` vertical lines when diagonal slash arcs cross the boundary. Extract foreground connected components, merge sub-parts by horizontal centroid into 3 clusters, and crop cleanly so arcs never get chopped.
3. **5 Canonical Directions + Exact Horizontal Mirroring**:
   - Generate **5 canonical directions**: `down` (row 0), `down_left` (row 1), `left` (row 2), `up_left` (row 3), `up` (row 4).
   - Horizontally mirror for exact symmetry: `up_right ← up_left` (row 5), `right ← left` (row 6), `down_right ← down_left` (row 7).
4. **Surgical Patching (Zero Regression Guarantee)**:
   - Once motions are user-approved, **never regenerate or re-pack untouched columns**. Load the existing canonical sheet, replace ONLY the specific target cells, and assert bit-for-bit equality (`np.array_equal`) on all untouched columns before saving!
5. **Tangent-Space Normal Maps**:
   - Regenerate `*_normal.png` from every updated RGBA sheet (neutral `(128, 128, 255, 0)` on transparent pixels) so HD-2D lighting stays synced.

---

## 5. Canonical Asset Pack Layout (Asteria Standard)

Keep distinct character styles in separate folders under `asset_library/` (never overwrite an older pack when introducing a new style):

```text
asset_library/
  sv_actors/<Pack_Name>/
    dragon_knight_battle.png            # 9x6 (1728x1152), 51 used / 54 frames, 192x192 cells
    dragon_knight_battle_normal.png
    hero_battle_sheet.json
    hero_battle_clips.json              # 29 clips (17 motions x 3 frames + aliases)
    LICENSE.txt
  characters/<Pack_Name>/
    dragon_knight_arpg.png              # 28x8 (2688x768), 96x96 cells, 224 frames, 144 clips
    dragon_knight_arpg_normal.png       # cols: 0=CrossB, 1=Step1, 2=CrossA, 3=Step2,
    dragon_knight_arpg_sheet.json       #   4-6=atk, 7-9=atk3, 10-12=dash, 13-15=idle,
    dragon_knight_arpg_clips.json       #   16-18=hurt, 19-21=dodge, 22-24=chant, 25-27=transform
    dragon_knight_arpg_4dir.png         # 28x4 (2688x384) + _normal / _sheet.json / _clips.json
    dragon_knight_field.png             # 5x4 (480x384): col 0=idle, cols 1-4=4 distinct walks
    dragon_knight_field_normal.png      # + _sheet.json (20 frames) / _clips.json
    dragon_knight_field_8dir.png        # 5x8 (480x768) + _normal / _sheet.json (40) / _clips.json
    dragon_knight_field_mv.png          # 3x4 (288x384): RPG Maker MV/MZ (Step1, CrossA, Step2)
    dragon_knight_field_mv_normal.png
    LICENSE.txt
  faces/<Pack_Name>/
    dragon_knight_{neutral,happy,battle_shout,serious,surprised,hurt,sad,awakened_flame}.png
    dragon_knight_faces_hd.png          # 4x2 HD portrait sheet
    dragon_knight_faces_mv.png          # 4x2 RPG Maker MV/MZ sheet
```

---

## 6. Visual QA & Lightweight Interactive Preview Rules

1. **Mandatory 2× Contact-Sheet QA Before Showing the User**:
   - Always render a 2× zoom dark-slate QA sheet showing exact playback order (`Step1 | CrossA | Step2 | CrossB | Idle`) with foot-baseline guide lines, and **visually inspect it with `view_file`**. Never trust numeric bbox checks alone.
2. **Keep `<agent-embed>` HTML Previews Under ~3 MB**:
   - **Pitfall**: Embedding lossless base64 PNGs creates 10–15 MB HTML files that fail to load or appear blank in `<agent-embed>`.
   - **Fix**: Encode embedded preview sheets as **transparent WebP (`quality=88`, SV resized to `128×128`)** drawn onto `<canvas>` (~2.4 MB total, loads instantly). Register the HTML file via `write_to_file(..., ArtifactMetadata={"UserFacing": True, ...})`.
3. **Sync ALL Embedded URIs Together**:
   - **Pitfall**: Updating only `ARPG_URI` while leaving `FIELD4_URI` / `FIELDMV_URI` / `FIELD8_URI` stale causes the animated preview to look correct while the static sprite sheet images below show an outdated version!
   - **Fix**: Always re-encode **every** sheet URI (`SV_URI`, `ARPG_URI`, `FIELD4_URI`, `FIELDMV_URI`, `FIELD8_URI`, `FACES_URI`) freshly from disk in one pass.
4. **Add Playback Inspection Controls**:
   - Always include **Play/Pause**, **Normal (150ms) / Slow-Mo (420ms)**, **Step +1 (frame-by-frame)**, **Phase readout**, and **Dark / Arena / Checker background toggles** so the user can inspect alpha edges and every stride beat effortlessly.

---

## 7. Engine & Demo Template Integration Checklist

Whenever deploying a new character pack into Asteria projects (`starter_template`, `arpg_demo`, `arpg_multiplayer_demo`):

1. **Preserve Project-Specific Metadata**: When updating `*_sheet.json` (e.g. `200 → 224` frames for `25 → 28` cols), ALWAYS preserve each project's existing `texture_asset_id`, `scaling`, `pivot_y`, and `render_scale` (e.g. `0.44` in ARPG demos).
2. **Verify 100% Clip-Name Parity**: Confirm `set(old_clips) <= set(new_clips)` before overwriting `*_clips.json`.
3. **Sync Package Templates**: Run:
   ```bash
   .venv/bin/python scripts/sync_templates.py
   .venv/bin/python scripts/sync_templates.py --check
   ```
4. **Universal Importer Compatibility**: Asteria's `detect_walking_grid` and `import_walking_picture` support `3×4`, `4×4`, `5×4`, `4×8`, `5×8`, `6×4`, `25×4`/`28×4`, `25×8`/`28×8`, explicit `(columns, rows)`, AND companion `<stem>_sheet.json` + `<stem>_clips.json` + `<stem>_normal.png`.
5. **Run Verification Tests**:
   ```bash
   QT_QPA_PLATFORM=offscreen SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
     .venv/bin/pytest -q tests/test_asset_library.py tests/test_field_walk_smoothness.py \
     tests/test_picture_library.py tests/test_generic_character_inspector.py
   ```
