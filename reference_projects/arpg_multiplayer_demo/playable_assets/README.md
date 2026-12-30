# playable_assets — Project Asset Folders / 專案素材資料夾說明

This project follows an RPG Maker-style asset layout so you always know where to put custom art:
本專案採用類似 RPG Maker 的標準素材資料夾架構，自製素材直接放入對應資料夾即可在編輯器取用：

| Folder / 資料夾 | Purpose / 用途 | Format / 建議格式 |
| --- | --- | --- |
| `characters/` | Map walking sprites / 地圖行走圖（主角、NPC、地圖怪） | 3×4 (MV) or 4×4 PNG (Down, Left, Right, Up) |
| `sv_actors/` | Side-view battle heroes / 側視戰鬥我方角色 | 9×6 (MV SV Actor) or horizontal action strips PNG |
| `enemies/` | Battle enemies & bosses / 戰鬥敵人與頭目 | Side-view sheet or single PNG |
| `faces/` | Portraits & expressions / 角色對話頭像與立繪 | 4×2 face sheet or single PNG |
| `tilesets/` | Map tilesets & maps / 地圖圖塊與地圖 JSON | Tile grid PNG + `_sheet.json` / `_tileset.json` |
| `objects/` | Map objects & chests / 地圖物件（寶箱、門、裝飾） | Single or animated PNG |
| `animations/` | Skill & hit VFX / 技能、劍氣、魔法與打擊特效 | Horizontal frame strip PNG |
| `battlebacks/` | Battle backgrounds & parallax / 戰鬥背景與遠景 | Background PNG |
| `icons/` | Item, skill & status icons / 道具、技能、狀態圖示 | Square icon PNGs (e.g. 16×16 / 32×32) |
| `system/` | UI panels, HUD & fonts / 介面面板、視窗外框、字型 | PNG / TTF / OTF |
| `audio/` | BGM / BGS / ME / SE / 音樂與音效 | OGG / WAV / MP3 |

You can also import built-in CC0 packs from **File ▸ Import from Asset Library…**
(or **檔案 ▸ 從素材庫匯入…**).
