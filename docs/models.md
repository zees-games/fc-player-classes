<p align="right"><a href="../README.md">← Back to README</a></p>

How a class body goes from a source model to the CDN. The source models are private and never committed. The recipe lives in gs-player-char's `tools/avatar_prep/`, and its `docs/avatar-prep.md` explains the numbers.

## 1. Prepare

| Step | Command (from gs-player-char) | Output |
|---|---|---|
| Slim, rename bones, cut hidden skin, decimate to the LOD budgets | `blender -b --factory-startup --python tools/avatar_prep/prep_avatar.py -- tools/avatar_prep/<name>.json <source.glb> <out>` | `<out>/<name>_lod0..2.glb`, fp arms |
| Re-rig onto the kit skeleton, one GLB with meshes `LOD0`..`LOD2` | `blender -b --factory-startup --python tools/avatar_prep/kit_rig.py -- <kit body.glb> <out> <name> tools/avatar_prep/<name>.json` | `<out>/<name>_kit.glb`, `<out>/<name>_kit.webp.glb` |
| Render the LOD lineup for review | `blender -b --python tools/avatar_prep/render.py -- <out> <name> <png prefix>` | `<prefix>_tex.png`, `<prefix>_gib.png` |

`docs/img/*_lods.jpg` are three panels from `tools/doc_shots.py` (full body, head, back). Re-shoot them whenever a body changes.

## 2. Stage, pin, publish

| Step | Command (from this repo) |
|---|---|
| Copy the kit GLBs in under the manifest's file names | `python3 tools/models.py stage <out>` |
| Write sizes and hashes into `classes.json` | `python3 tools/models.py pin` |
| Check everything, including the staged files (`check_arms.py`: each elbow is one blended sleeve; `check_marks.py`: armbands end before the elbow's blend, the helmet band goes all round, hands draw the glove tile; `check_look.py`: trunk, head and gloves are not near black and the trunk has no near black patches, needs numpy and Pillow; `check_armpit.py`: no hole under either shoulder that shows the inside of the body) | `python3 tools/models.py check --files` |
| Publish to the store and rewrite `content.lock.json` | `tools/publish.sh <version> --token-file <creator token>` |

`stage` also runs `tools/fix_fingers.py`: the kit skeleton has no ring finger, so prepared bodies skin it (and every finger at LOD1 and LOD2) to the palm bone, which never curls.

`stage` then runs `tools/fix_proportions.py`: the kit limbs read as sticks head on, so it pushes vertices away from their bones (upper arm, forearm and thigh about 1.2x, shin 1.22x, trunk 1.08x wide (not the neck: its flat skin core would jut out), feet 1.16x wide) at every LOD. The skeleton, hands, head and clips do not change, and the file is marked so a second run does nothing. The published 0.1.2 files are valid `stage` input for this.

`tools/publish.sh` runs the check, `fix_fingers.py --check` and `fix_proportions.py --check` first, then gs-cloud's `publish_pack.sh` (set `GS_CLOUD` when gs-cloud is not beside this repo). Use `X.Y.Z-dev.N` versions on the dev site. Commit `classes.json` and `content.lock.json` together.

## 3. How Fatal Contact uses them

FC looks up each team body by file name, `<body_id>.glb`, in its team-body folders. It chooses the bodies with the `team_bodies` setting (`fc_swat,fc_military`). The kit skeleton means FC's people clips, aim, crouch and gib roles work on these bodies unchanged. Until FC fetches this pack itself, put the fetched files in one of its team-body folders.

## 4. Fix the parts of a finished body

`tools/fix_parts.py` post-processes a finished kit GLB when the private source model is not at hand: `blender -b --factory-startup --python tools/fix_parts.py -- <swat|military> <kit body.glb> <out dir>`. It uses four modules beside it: `parts_tiles.py` (the painted atlas strip), `parts_builder.py` (the mesh builder), `parts_arms.py` (sleeves, elbows, SWAT's trunk) and `side_markers.py` (the armbands and the back patch). It grows the atlas by a painted 256-row tile strip (old UVs rescaled, old pixels kept), replaces the torn SWAT head shards with a hood, a fitted helmet, NVG and ear cups, rebuilds the SWAT chest pouches and the military front pouches, puts coyote tan gloves on both bodies' hands, cuts rings across the SWAT elbows and blends the two arm bones over them (the kit's one long triangle opened a dark slit), brings what stands off SWAT's trunk 45% of the way back to its core and its hip pouches in (it read squat), gives the military body a smaller head on a round neck, a camo collar, side-dyed sleeves that are one tube per arm bending at the elbow and a camo back at the sleeves' scale, eases the side tint off the military boots, adds side markers (armbands cut from the sleeve's own faces, lifted 2 mm and hemmed, so they bend with it at every LOD; a helmet band all the way round, level over the SWAT brow and dropped at the back; and a hemmed back patch with a chevron, laid on the pack or vest; their vertex colour is pure green, drawn in the side's full colour by gs-player-char's team shader), lifts the SWAT carrier off near-black, moves the kit's near-black vest, pouch and bag cloth to a grey-green weave (it drew as a smooth navy block), lifts the dark end of SWAT's whole atlas (skin, face and glove tiles excepted: it drew near black in shade), swaps the bag's sliver straps for two solid webbing straps, eases the side dye off the SWAT waist, closes the military head with a skin-coloured core behind its thin face shell (its texel, like the neck's and brow's, is the face's median by brightness), moves the bare-skin triangles left at the military armpits onto camo, closes each sleeveless armhole with a ball on the shoulder joint and two plugs on the trunk (the ball and the upper plug at sleeve size, so no lump swings out over the shoulder when the arms come down; the lower plug shuts the jacket's side under the armpit), rebuilds LOD1's trousers from LOD0's and both LOD2s from that LOD1 (welded, then collapsed; the unwelded kit LODs cracked down the trouser sides and fell apart into shards), keeping the face (and SWAT's rebreather) out of the LOD2 collapse, and writes the JPEG and WebP GLBs for `stage`. The input is the kit GLB from before `fix_parts`, not its own output. Then `stage`, `pin`, `check --files`, `publish.sh` as in section 2.

`tools/patch_bodies.py` mends bodies that `fix_parts` has already made: `blender -b --factory-startup --python tools/patch_bodies.py -- <swat|military> <in.glb> <out dir>`. It lifts the dark end of the atlas, gives SWAT an open face (the goggle visor and brow bar go, and the face tile is `tools/face_swat.png`) and shuts the military underarms. Run it once: the lifts add up. `fix_parts` makes the same face for a new build. Then `stage`, `pin`, `check --files`, `publish.sh`.
