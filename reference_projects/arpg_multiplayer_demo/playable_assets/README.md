# playable_assets — Asset Folders / 專案素材資料夾說明

RPG Maker-style standard asset layout / 採用類似 RPG Maker 的標準素材資料夾架構：

| Folder | Purpose / 用途 | Format / 格式 |
| --- | --- | --- |
| `characters/` | Map walking sprites / 地圖行走圖 | 3×4 or 4×4 PNG |
| `sv_actors/` | Side-view battle heroes / 側視戰鬥我方角色 | 9×6 or strips PNG |
| `enemies/` | Battle enemies & bosses / 戰鬥敵人與頭目 | Side-view or single PNG |
| `faces/` | Portraits & expressions / 角色頭像與表情 | 4×2 or single PNG |
| `pictures/` | Standing art, CG & overlays / 立繪、CG、事件圖 | Single PNG |
| `tilesets/` | Map tilesets & maps / 地圖圖塊與地圖 JSON | Tile PNG + JSON |
| `objects/` | Chests, doors & props / 地圖互動物件 | Single or animated PNG |
| `animations/` | Skill & hit VFX / 技能、劍氣與打擊特效 | Horizontal strip PNG |
| `battlebacks/` | Battle backgrounds & parallax / 戰鬥背景 | Background PNG |
| `icons/` | Item, skill & status icons / 圖示 | Square PNG (16/32px) |
| `system/` | UI panels, HUD & fonts / 介面與字型 | PNG / TTF / OTF |
| `audio/` | BGM / BGS / ME / SE / 音樂與音效 | OGG / WAV / MP3 |

Import built-in CC0 packs via **File ▸ Import from Asset Library…** (**檔案 ▸ 從素材庫匯入…**).
