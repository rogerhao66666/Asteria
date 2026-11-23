# Third-party assets

Downloaded packs live in the git-ignored `local_reference/free_assets/<pack>/`
(`download/` = original archive, `extracted/` = contents). Only files listed as
"In repo" below are committed. Verified 2026-10-09 from each pack's page and
bundled license file.

**Asset library (`asset_library/`, in repo since 2026-10-19).** The engine's shared art: any
project imports pictures from it (File > Import from Asset Library…, copied into the project's
`playable_assets/library/`), and the Full Verification build reads its art from it.

Since 2026-11-01 the packs are sorted by what they hold, `asset_library/<kind>/<pack>/`:
`characters/` (heroes and monsters alike: the Foozle character and critter packs, the KayKit
rendered sheets), `tilesets/`, `objects/` (chests, traps), `items/` (equipment, pickups),
`icons/` (the OpenGameArt icon packs), `effects/`, `ui/` (panels, HUD, numbers), `models_3d/`
(KayKit) and `fonts/`. Each pack keeps its own folder name and readme; scripts find a pack by
name (`asteria.assets.library.find_pack`). The entries below name each pack's kind folder.

- Foozle (`characters/`, `tilesets/`, `objects/`, `items/`, `effects/`, `ui/`) - 35 CC0 Foozle pixel packs from foozlecc.itch.io: PNGs,
  fonts and each pack's readme (1,300 files, 11 MB). Every other file of the download lives in
  the git-ignored `local_reference/free_assets/foozle_packs/<pack>/` (sources such as
  `.aseprite`, `.psd`, `.ai`; showreels; the packs left out). Left out: the music packs (1.3 GB,
  kept whole there; the build reads the few tracks it uses from `ASTERIA_MUSIC_ASSETS`, default
  that folder, and keeps its copies), the isometric gold mines, the vector packs,
  the Chest and Key pack and the two robot packs (high-resolution, not pixel art), and
  **Critters Tileset 2 Old Castle (`Foozle_2DT0005`), whose licence is not CC0 and forbids
  redistributing the art files** - it stays local only.
- `asset_library/icons/CC0_Ranged_Icons_HomoHikka/` - a bow (32x32, 48x48) by HomoHikka,
  "Generic Fantasy RPG Items" (https://opengameart.org/node/115091), CC0 1.0, from the "CC0
  Ranged Icons" collection (https://opengameart.org/content/cc0-ranged-icons); downloaded
  2026-10-19. The Full Verification demo's Hunter's Bow and Longbow wear it with a Lucifer
  rarity outline.
- `asset_library/icons/7Soul_496_RPG_Icons/` (added 2026-10-24, 1.9 MB) - "496 pixel art
  icons for medieval/fantasy RPG" by Henrique Lazarini (7Soul1),
  https://opengameart.org/content/496-pixel-art-icons-for-medievalfantasy-rpg, licence field
  CC0 (checked 2026-10-24; the author also calls them public domain). All 496 icons, 34x34,
  unchanged (`Readme.txt`). The Full Verification demo's added weapons (D61) wear them: every
  kind incl. books, fists and throwing weapons, which the Lucifer pack does not draw.
- `asset_library/icons/CC0_Ranged_Icons_Falco276/` - three bows and two arrows (32x32) by
  Falco276 from the same collection (drawn from openclipart.org), CC0 1.0; not used yet.
- KayKit (`asset_library/models_3d/`, rendered sheets in `characters/`; added 2026-10-23, 18 MB) - Kay Lousberg's CC0 3D chibi characters,
  tried as the Full Verification party (the demo keeps its Lucifer party unless built with
  `ASTERIA_FV_PARTY=kaykit`): `KayKit_Adventurers_2.0/` (the six free characters as
  .glb with textures, the 31 hand-held props as gltf; `License.txt` CC0 1.0, from
  https://kaylousberg.itch.io/kaykit-adventurers, "Free 2.0", 13 MB),
  `KayKit_Character_Animations_1.1/` (the eight Rig_Medium animation files, 139 clips;
  `License.txt` CC0 1.0, from https://kaylousberg.itch.io/kaykit-character-animations, "Free
  1.1", 14.9 MB) and `KayKit_Rendered_Sheets/` (the 2D battle and walking sheets
  `scripts/build_kaykit_art.py` photographs from them with Blender; derived CC0 work, see its
  README). Both source pages state "No generative AI was used". Not copied: the FBX / OBJ
  duplicates, the mannequin, the Unity folder and the sample pictures.
- `asset_library/fonts/noto_sans_tc/` (added 2026-10-23, 5.4 MB) - Noto Sans TC Regular
  (`NotoSansTC-Regular.otf`, the Traditional Chinese subset build from
  https://github.com/notofonts/noto-cjk, `Sans/SubsetOTF/TC/`), Google / Adobe, SIL Open Font
  License 1.1 (`LICENSE.txt`; the font may be bundled with and redistributed in software).
  The browser export (`python -m asteria.export_web`) ships it as the game's Chinese, Japanese
  and Korean face, since a browser offers no system fonts; set `ASTERIA_CJK_FONT` to use it
  on the desktop too.

| Pack | Author | Source URL | License | Redistribution | Commercial use | Repository inclusion | Intended usage |
|---|---|---|---|---|---|---|---|
| Ninja Adventure – Asset Pack (89 MB) | Pixel-boy, AAA | https://pixel-boy.itch.io/ninja-adventure-asset-pack | CC0 1.0 (`LICENSE.txt`) | Allowed | Allowed | **In repo**: 6 audio files (`playable_assets/audio/` of the reference demos) and, since 2026-10-19, the Full Verification demo's townsfolk, house, bed and room tiles (copied into its `playable_assets`, cut from `Actor/Character`, `Items` and `Backgrounds/Tilesets`); rest local only | Asset Pipeline, animation, VFX, audio and runtime tests (the tests/golden fixtures were cut from it earlier) |
| Kenney Roguelike/RPG Pack | Kenney | https://kenney.nl/assets/roguelike-rpg-pack | CC0 1.0 | Allowed | Allowed | Local only | Tilemap / pipeline tests |
| Kenney RPG Base | Kenney | https://kenney.nl/assets/rpg-base | CC0 1.0 | Allowed | Allowed | Local only | Tilemap / pipeline tests |
| Kenney UI Pack | Kenney | https://kenney.nl/assets/ui-pack | CC0 1.0 | Allowed | Allowed | Local only | Battle/runtime UI tests |
| Kenney UI Pack: RPG Expansion | Kenney | https://kenney.nl/assets/ui-pack-rpg-expansion | CC0 1.0 | Allowed | Allowed | Local only | Battle/runtime UI tests |
| Kenney Impact Sounds | Kenney | https://kenney.nl/assets/impact-sounds | CC0 1.0 | Allowed | Allowed | Local only | Audio runtime tests (CB6) |
| Kenney Interface Sounds | Kenney | https://kenney.nl/assets/interface-sounds | CC0 1.0 | Allowed | Allowed | Local only | Audio runtime tests (CB6) |
| Kenney UI Audio | Kenney | https://kenney.nl/assets/ui-audio | CC0 1.0 | Allowed | Allowed | Local only | Audio runtime tests (CB6) |
| Kenney RPG Audio | Kenney | https://kenney.nl/assets/rpg-audio | CC0 1.0 | Allowed | Allowed | Local only | Audio runtime tests (CB6) |
| Kenney Tiny Town | Kenney | https://kenney.nl/assets/tiny-town | CC0 1.0 | Allowed | Allowed | **Not used by the demos any more** (replaced by Lucifer tilesets); local only | Tilemap tests |
| Kenney Tiny Dungeon | Kenney | https://kenney.nl/assets/tiny-dungeon | CC0 1.0 | Allowed | Allowed | **Not used by the demos any more** (replaced by Lucifer characters); local only | Pipeline tests |
| Idylwild's Arsenal (122.9 KB, 50 weapon icons 32x32) | Idylwild | https://opengameart.org/node/171012 (also https://idylwild.itch.io/idylwilds-arsenal) | CC0 1.0 (per the OpenGameArt page) | Allowed | Allowed | **Not used by the demos any more** (weapon icons are Lucifer equipment pictures); local only | - |
| Foozle Lucifer characters (Warrior, Sorceress, Skeleton Grunt, Skeleton King, Goblin Slinger; more downloaded: Necromancer, Cultist, Goblin Beast/Berserker/Rider, Skeleton Ancient/Hunter) | Foozle (commissioned from Baldur) | https://foozlecc.itch.io/ (`Foozle_2DC0009`-`2DC0021`) | CC0 1.0 (Readme.txt of every pack) | Allowed | Allowed | **In repo** (re-cut): `reference_projects/{full_verification_demo,party_rpg_demo,complex_reference_rpg}/playable_assets/battle/*.png`, `player_field_sheet.png`, `npc_*.png`, and the packaged `party_rpg` / `basic_rpg` templates; source packs in `asset_library/characters/` and `local_reference/free_assets/foozle_packs/` | Battle and field art of the Full Verification demo |
| Foozle Lucifer Equipment, Pickups, RPG UI (panels, button, font, skill icons) | Foozle (commissioned from Baldur) | https://foozlecc.itch.io/ (`Foozle_2DS0005`, `Foozle_2DS0006`, `Foozle_UI_0002`) | CC0 1.0 (Readme.txt of every pack) | Allowed | Allowed | **In repo** (copied unmodified): `reference_projects/{full_verification_demo,party_rpg_demo,complex_reference_rpg}/playable_assets/lucifer/` and the party templates | Icons, UI skin and font of those demos |
| LPC Base Assets | Liberated Pixel Cup contributors | https://opengameart.org/content/liberated-pixel-cup-lpc-base-assets-sprites-map-tiles | CC-BY-SA 3.0 / GPL 3.0 | Allowed with attribution + share-alike | Allowed with attribution + share-alike | **Not in repo** (the field player sheet derived from `soldier.png` was replaced with a CC0 Ninja Adventure character; the bald soldier is gone) | Local only |
| Free Pixel Art Asset Pack | Xiao Su Zao Shui (xiaosuzaoshui) | https://xiaosuzaoshui.itch.io/pixel-art | Royalty-free personal/commercial use, modification allowed; **"Redistribution is prohibited"** (no resale, no inclusion in competing products) | **Not allowed** — verification status: NOT CLEARED | Allowed (in a game) | **Local only — never commit or package** | Local battle-animation tests (idle/run/attack/hurt/death) |

Rules: copy only the minimum files a test or reference project needs, record
each committed file's source in a `CREDITS.md` next to it, and keep share-alike
(CC-BY-SA) files clearly separated. Using these packs does not change the
canonical SPEC or scope; the JRPG Demo remains deferred until SPEC closure.
