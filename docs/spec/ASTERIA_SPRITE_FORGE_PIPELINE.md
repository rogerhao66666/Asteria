# Asteria Sprite Forge — 2D 美術素材管線與雙風格規範

本文件整合 `0x0funky/agent-sprite-forge` 的 Pixel / Hi-bit / HD-2D 製作與品管規範，並對齊 [Asteria](file:///home/antigravity/Asteria) 引擎實際 Runtime 與 ModernGL GPU 渲染管線。

---

## 1. Asteria 引擎原生規格對照（Single Source of Truth）

| 項目 | Asteria Runtime 實際規格 | 管線強制規則 (`scripts/sprite_forge/`) |
|---|---|---|
| **圖片編碼** | 8-bit Straight RGBA PNG（`GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA`） | 透明像素 RGB 強制歸零（`alpha == 0 -> (0,0,0,0)`）；非 VFX 像素圖強制二值 Alpha（`0` 或 `255`） |
| **縮放採樣** | 每張表獨立 `scaling: "pixel"`（預設，`GL_NEAREST` + `0.5` texel inset）或 `"smooth"` | 所有像素素材固定 `"pixel"`；僅接受整數倍放大檢視，嚴禁先縮再放大 |
| **方向列順序** | 固定 4 方向：`Row 0 = down`, `Row 1 = left`, `Row 2 = right`, `Row 3 = up` | 4 向角色表強制依 `down/left/right/up` 輸出；8 向母表保留 `s,se,e,ne,n,nw,w,sw` 並自動切出 4 向子表 |
| **錨點 / Pivot** | 正規化 `[0..1, 0..1]`（左上為原點，`[0.5, 1.0]` 為腳底中心） | 先以統一 `anchor_px`（腳底中線）對齊整套動作，再換算單一正規化 `pivot` 與 `body_height` |
| **JSON 雙格式** | 1. **Field Legacy**: `*_sheet.json`, `*_clips.json`, `*_tileset.json`<br>2. **Canonical 封包**: `*.asset.json` + `project.asteria.json -> canonical_assets` | `asteria_sprite_forge.py` 與 `build_hd2d_vertical_slice.py` 預設雙格式同步輸出並通過 `standard_asset_codecs()` 驗證 |
| **Autotile 地形** | `AutotileSet` 支援 `edge4`（16 格 `N=1,E=2,S=4,W=8`）與 `blob8`（47 格 `NE=16,SE=32,SW=64,NW=128`） | 磚塊透過 `terrain` 與 `mask:<n>` 標籤對應，並驗證 0-px 無縫銜接 |
| **HD-2D 法線與光照** | `gpu_effects.py` 使用 **OpenGL Y-up 切線空間 Normal Map**（`R=+X, G=+Y, B=+Z`，平坦值 `128,128,255`），透過 `material.normal_asset_id` 載入，尺寸與幀座標須與 Albedo 完全一致 | Albedo 採均勻陰天固有色（不把強方向影烤死）；法線貼圖由腳本自動配對產生並以 `*_normal.png` 命名 |
| **發光 / 特效** | `Material2D.emissive_texture_id` 尚未進 Shader；發光改以 `LightSource2D` + 疊加 VFX（`blend: "add"`）+ Bloom 實現 | 點光源物件在 `.asset.json` / `canonical_entry.json` 內附帶 `asteria.LightSource2D` 與 `asteria.ShadowCaster2D` 預設參數 |

---

## 2. 雙風格美術規格規劃

### 風格 1：RPG Maker × 八方旅人風（HD-2D / Hi-bit 俯視 RPG）— *已實作第一批 10 件套*

- **基準解析度檔位**：
  - 地形磚：`32×32` px（`16×5` 模組化 Tileset，含 `edge4` 16 格石板／草地／動態水面 + 崖壁 + 木橋 + 高草 `cover`）
  - 地圖角色／NPC／怪物：`48×48` px（有效身高 `34–42` px，`4×4` 原生或 `3×4` RPG Maker MV 相容）
  - 側視戰鬥角色／Boss：`96×96` px（`6×4` / `6×3` 多動作表，有效身高 `76–82` px，含 `tell` / `hit` / `spawn_vfx` 事件幀）
  - 戰鬥特效：`96×96` px 橫向序列（`blend: "add"`，`align: "content"`，與角色本體分表）
  - 點光源與互動 Prop：`32×64`（街燈）、`48×64`（石火盆）、`48×48`（互動寶箱），4 幀微動火焰／閃爍
- **頭身比統一原則（Proportion Lock）**：
  - 地圖行走（Field `48×48`）與側視戰鬥（Battle `96×96`）**必須鎖定完全相同的 2.5 頭身帥氣 Q 版比例**（比照 RPG Maker MV/MZ `sv_actors` 與《八方旅人》），嚴禁地圖 Q 版、戰鬥突然切換成真人修長比例。
  - 所有戰鬥動作母圖皆由同一張 Q 版角色母圖延伸，搭配 **Character Anchor Template** 鎖定比例與腳底基準；揮砍／劍氣 VFX 弧面一律朝前進方向（主角面左則凸面向左 `(`）並保留四邊零裁切安全距。
- **色彩與線條規則（對齊 `agent-sprite-forge` Hi-bit）**：
  - 單一實體鎖定 **18–24 色 OKLab 色盤**（以 `learn_palette_oklab` 決定性 k-means++ 學習）。
  - 1 px 4-連通外框（`--outline auto` 於 OKLab `L=0.20–0.22` 自動由主色推導，絕不使用純黑死框）。
  - 陰天均勻固有色 Albedo + OpenGL Normal Map（角色使用 SDF Cushion + 亮度浮雕；地磚使用真實石塊／灰縫高度圖法線）。
  - 點光源閃爍頻率控制在 `0.20–0.30 Hz` 安全區間，避免頻閃不適。

### 風格 2：暗黑破壞神風（Diablo II 暗黑哥德 2.5D Isometric ARPG）— *第二階段規格*

> **引擎接軌備註**：Asteria 目前 Runtime 為正交地圖 + 4 方向移動。實作風格 2 時建議採「**母檔原生 8 向／2:1 菱形 + 轉檔腳本自動產出 Asteria 相容 4 向與測試地磚**」策略，待引擎補齊 Isometric Projection 後無痛切換。

- **基準解析度檔位**：
  - 等角地牢地磚：`64×32` px（嚴格 **2:1 Dimetric 菱形**，地面斜線每橫移 2 px 上升 1 px = `26.57°`，垂直牆高 `64–96` px）
  - 8 方向角色／怪物：`64×64` 或 `96×96` px（方向列 `s, se, e, ne, n, nw, w, sw`；對稱角色只需繪製 5 面 `s..n` 鏡像另外 3 面；同步輸出 `down/left/right/up` 4 向子表供現有 Runtime 測試）
  - 可破壞物件（木桶、骨堆、陶罐）：`48×64` px，狀態列 `intact (1f) -> hit_flash (1f) -> shatter (4f) -> rubble (1f)`
  - 裝備與藥水 Icon：`32×32` px（單張 PNG + `pack-atlas` 打包成 `icons_gothic_atlas.png` + `regions` JSON，支援 1×1 戒指／藥水、1×2 短劍／魔杖、2×3 鎧甲等 Diablo 背包格位）
- **色彩與材質規則**：
  - 低飽和暗灰石／生鏽鐵／深褐皮革基底（OKLab `L` 偏低，約 `0.15–0.65`），僅在血瓶（猩紅）、魔瓶（鈷藍）、火把／傳奇裝備（琥珀金）保留高飽和焦點色。
  - 外框採 `selective` 或深冷灰（`L=0.16`），並加重法線貼圖 `luma_strength=0.75` 以突顯濕潤石壁與金屬盔甲在低範圍點光源下的高光反差。

---

## 3. 轉檔與驗證腳本使用方式

### 單張母圖 Hi-bit 去背降採樣
```bash
python3 scripts/asteria_sprite_forge.py convert-master raw_hero.png hero_48.png \
    --cell 48x48 --body-height 42 --colors 20 --outline auto
```

### 既有 Sprite Sheet 轉 Asteria 雙格式 + OpenGL 法線貼圖
```bash
python3 scripts/asteria_sprite_forge.py convert-sheet hero_sheet.png \
    --out-dir asset_library/vertical_slices/hd2d_rpg/01_hero_field \
    --asset-id hero_field --kind character --frame-size 48x48 --colors 20 --quantize --normal
```

### 單獨為任何貼圖補生成 OpenGL Y-up Normal Map
```bash
python3 scripts/asteria_sprite_forge.py gen-normal my_sheet.png my_sheet_normal.png \
    --frame-size 48x48 --cushion 0.70 --luma 0.55
```

### 打包 Icon / Prop Shelf Atlas（相容 `autofix.repack_atlas`）
```bash
python3 scripts/asteria_sprite_forge.py pack-atlas raw_icons/ \
    --out-png icons_atlas.png --out-json icons_atlas.json --padding 2
```

### 全目錄 Asteria 引擎實載入驗證（Codecs + Loaders + Autotile + Normal Map 尺寸核對）
```bash
python3 scripts/asteria_sprite_forge.py validate asset_library/vertical_slices/hd2d_rpg
```
