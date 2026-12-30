# Asset Library

Free CC0 / project-original art shipped with Asteria, organized using an **RPG Maker-style
folder layout** identical to every project's `playable_assets/` directory. Every pack keeps its
own folder name and `LICENSE.txt` / readme; third-party attributions are in `THIRD_PARTY_ASSETS.md`.

| Folder | What is in it |
| --- | --- |
| `characters/` | Map walking & ARPG action sprites — heroes, NPCs (3×4 / 4×4 4-dir, 4×8 8-dir, or 16×8 8-dir ARPG) |
| `sv_actors/` | Side-view battle actor sheets (9×6 RPG Maker MV layout or action strips) |
| `enemies/` | Battle & map monster/enemy sprites |
| `faces/` | Character dialogue portraits & expression sheets (4×2 or single PNG) |
| `pictures/` | Standing art, CG, cut-ins & event picture overlays |
| `tilesets/` | Map tilesets |
| `objects/` | Interactive map objects: chests, doors, traps, props |
| `animations/` | Skill, slash, spell & hit VFX sheets |
| `battlebacks/` | Battle backgrounds & parallaxes |
| `icons/` | Item, skill, weapon & status icons |
| `items/` | Equipment & pickup sprites |
| `system/` | UI panels, HUD pieces, window skins & numbers |
| `models_3d/` | 3D source models and animations (KayKit) |
| `fonts/` | Fonts used by web/standalone exports |

A project imports pictures from here via **File ▸ Import from Asset Library…** (files are copied
into the project so every project stays self-contained). Scripts can locate any pack by name
regardless of collection folder:
`asteria.assets.library.find_pack("Asteria_Anime_Dragon_Knight")`.

## Adding Your Own Pictures to a Project

Every new project automatically creates the exact same RPG Maker-style folder layout under
`playable_assets/`:

```text
playable_assets/
├── characters/    # Map walking sprites (3×4 or 4×4 PNG)
├── sv_actors/     # Side-view battle heroes (9×6 or strips PNG)
├── enemies/       # Battle enemies & bosses
├── faces/         # Character portraits & expressions
├── pictures/      # Standing art, CG, cut-ins & event overlays
├── tilesets/      # Map tilesets & tilemap JSON
├── objects/       # Chests, doors, map props
├── animations/    # Skill & hit VFX sheets
├── battlebacks/   # Battle backgrounds & parallaxes
├── icons/         # Item, gear, skill & status icons
├── system/        # UI panels, HUD & fonts
└── audio/         # BGM / BGS / ME / SE sound files
```

Drop custom PNGs straight into the matching folder (e.g. `playable_assets/characters/my_hero.png`)
or click **Browse…** in any editor picture picker to copy a file in automatically.

---

# 素材庫（RPG Maker 標準資料夾架構）

隨引擎附贈的 CC0／專案原創素材，採用與每個專案 `playable_assets/` 完全一致的 **RPG Maker 風格
資料夾架構**；每個素材包保留各自的資料夾與授權檔，第三方來源記錄於 `THIRD_PARTY_ASSETS.md`。

| 資料夾 | 內容 |
| --- | --- |
| `characters/` | 地圖行走與 ARPG 動作圖（主角、NPC：3×4／4×4 四方向、4×8 八方向、或 16×8 全動作 ARPG） |
| `sv_actors/` | 側視戰鬥我方角色圖（9×6 RPG Maker MV 或獨立動作條） |
| `enemies/` | 戰鬥與地圖怪物／頭目圖 |
| `faces/` | 角色對話頭像與表情（4×2 或單張） |
| `pictures/` | 角色立繪、過場 CG、事件圖片與圖層 |
| `tilesets/` | 地圖圖塊（Tileset） |
| `objects/` | 地圖互動物件（寶箱、門、陷阱、裝飾） |
| `animations/` | 技能、劍氣、法術與打擊特效（VFX） |
| `battlebacks/` | 戰鬥背景與遠景（Parallax） |
| `icons/` | 道具、裝備、技能與狀態圖示 |
| `items/` | 裝備與拾取物精靈圖 |
| `system/` | 介面面板、HUD、視窗外框、數字 |
| `models_3d/` | 3D 原始模型與動畫（KayKit） |
| `fonts/` | 匯出用字型 |

在任何專案中都能透過 **檔案 ▸ 從素材庫匯入…** 挑圖（會複製進專案中保持獨立）。

## 自製素材要放哪裡？

新建專案時，編輯器會自動在 `playable_assets/` 底下建好上述標準資料夾（並附帶 `README.md` 說明）：
- 直接把自製 PNG 放進對應資料夾（例如地圖行走圖放 `playable_assets/characters/`、側視戰鬥角色放
  `playable_assets/sv_actors/`、頭像放 `playable_assets/faces/`、技能特效放 `playable_assets/animations/`），
  編輯器的選圖視窗就會自動歸類顯示。
- 也可以在選圖視窗點 **瀏覽…** 從電腦任意位置匯入，編輯器會自動複製進對應資料夾並建立動畫設定。
