# CS2 1.42.0.1（2000951）兼容维护与增强人机恢复

本机 Steam public 为 `1.42.0.1 / 2000951 / 27045800`（`SourceRevision=11288028`，`VersionDate=Nov 30 2026`），工作基线为 `codex/compat-14201-20261124@ba02bc35fb6fb5960463b37d9ef214a5b41acfd3`。

相对 `1.42.0.1 / 2000950 / 26879581`，五个游戏二进制（`cs2.exe`、`engine2.dll`、`schemasystem.dll`、`client.dll`、`server.dll`）SHA-256 逐项一致。Steam 更新仅修改了 `steam.inf` 与 `gameinfo.gi`（移除了 `cl_interp_parallel`，并覆盖掉 `SearchPaths` 中的 MetaMod 入口），与 [GameTracking 2000951](https://github.com/SteamDatabase/GameTracking-CS2/commit/bc3f7a3218fa441ee1daf0e1f041a897c8aaf02d) 一致。通过精确受审转换 `scripts/compatibility/review-14201-2000951.json` 撤回原 Human-only 临时覆盖层 `c129944d29bc4999a2946e7dd39c8037`，同时保留 Steam `2000951` 的 `gameinfo.gi` 与 `steam.inf` 以及三层父事务和 Human 侧车。

## 底层框架取舍

- **MetaMod `2.0.0-git1494`**（[2.0.0.1494](https://github.com/alliedmodders/metamod-source/releases/tag/2.0.0.1494)，commit `551efc55`）：相对 `git1491` 包含 KHook 更新、detour 框架卸载恢复虚表及 x64 callee-saved 寄存器修复。仅采用 `metamod.2.cs2.dll` 与 `server.dll`。
- **CounterStrikeSharp `v1.0.381`**（[v1.0.381](https://github.com/roflmuffin/CounterStrikeSharp/releases/tag/v1.0.381)，commit `832d3893`）：正式版本已内置 [s2sdk #128](https://github.com/alliedmodders/s2sdk/pull/128) 的 `ISource2Server` ABI 修复、`RunThink` 槽位边界修复（#1495）及 Schema 字符数组写越界修复（#1499），取代上次自编译的 `1.0.380-local.14201`。与 `.NET 10.0.3` 宿主运行时树逐项一致，API 相对 `1.0.380` 无破坏性变更。CSS 12 月 2 日尚未正式发布的回调优化不另行自编译维护。
- **CSS gamedata 核查**：官方 `v1.0.381` 的 `CBasePlayerPawn_RemovePlayerItem` Windows 模式在当前 `server.dll` 仍命中两处（`0xb01cf0`、`0xceb370`），继续保留扩展后缀 `? ? ? ? 48 3B C3` 以唯一匹配 `0xb01cf0`，并在 `configs/core.json` 关闭 `AutoUpdateEnabled` 防止运行时覆盖。官方 `v1.0.381` 新增的 `CCSNavArea_IsValidNavMesh` Windows 签名含未通配 RIP 相对偏移，在本机 `server.dll` 命中 0 处；静态检查确认本套全部托管插件与 InventorySimulator 均未引用 NavMesh/NavArea，不臆造未验证补丁。

## 增强人机恢复（CS2-Bot-Improver v1.4.10）

基于 [CS2-Bot-Improver v1.4.10](https://github.com/ed0ard/CS2-Bot-Improver/releases/tag/v1.4.10)（`bbbad35fb7e86988aee11149ed749dc47ce3ebaa`，修复 [#259](https://github.com/ed0ard/CS2-Bot-Improver/issues/259) 启动崩溃）恢复完整日常运行底座，不直接覆盖整个上游整合包：

- **Native 模块**：采用 `BotController v0.9.2`（`6139b7f1`，含 11 月 24 日 CS2 SDK 修复、idle bot 跳过优化 `0c0209a5` 及断线/换图状态清理 `a46b15a8`）、`BotHider v0.7.2`（`49d84c51`，含 `GameFrame` 接口修复与 SDK 更新，公开 `IBotHiderApi` 与 `LocalKitMatchSetup` 完全兼容）与 `BotVision v0.4.0`（`df8f0707`，源码核实通过 `INetworkServerService::GetIGameServer()->GetGlobals()` 取时间，不调用 `ISource2Server`，含烟雾零密度与重叠弹孔修复）。
- **Managed 模块**：采用 `BotAI`（`9263804c`，已重构为 `gamedata.json` 驱动并加固回滚，含低弹药换弹阈值调整；本机 `server.dll` 静态校验 **41/41** 条 Windows 签名及 `expectedOriginal` 原始字节全部唯一匹配通过，含此前跳过的 `TBot_BombsiteSearch_UseKnownPlantedSite`）、`BotState`（`ae672d36`，已内置闪光弹发现优化 `8038f8a6` 与蹲射修复；编译验证与 `BotControllerApi 0.9.2` 兼容）、`BotRandomizer`（`028b6f74`，已内置选池缓存优化 `ded53e42`、item-view 析构修复及 773 贴纸/8 音乐盒数据）、`BotBuy`（`9898a9d9`）、`BotControllerImpl`、`BotHiderImpl`。
- **保留的本地定制**：
  - `BotAimImprover`：基于上游 `c5a2e0f4`（已改为 Schema 解析 `m_pBot`/`m_targetSpot`/`m_enemy`/`m_isEnemyVisible`，不再需要旧版 `pbot 0x1500` 硬编码补丁），重打本地 `localkit:aim:v1` capability、统一 `AimMode.HEAD => _priorityHead` 策略及 `bot.TargetSpot` 写回读验诊断。
  - `NadeSystem`：基于上游 `7605f272`（已合并此前本地 `SmokeCreate` Windows 签名修复及 `ca3b6387` 记录索引性能优化），重打本地 `localkit:nades:v1` capability 与 `NadeEvidence` 诊断，并同步上游全部 48 份地图投掷物 JSON（含更新后的 `de_dust2_molotov.json`）。上游古堡 `de_cbble` 投掷物请求 [#272](https://github.com/ed0ard/CS2-Bot-Improver/issues/272) 尚无公开更新，保留 `de_cbble` 地图支持与其他 12 张地图投掷物数据，不单独制作古堡投掷物库。
  - `LocalKitMatchSetup`：以 `CounterStrikeSharp.API 1.0.380`、新版 `BotHiderApi 0.7.2` 与更新后的 `CS2LocalKit.Core` 重新编译。
  - `Low / Medium / High` 三档 `botprofile.db` 与 `v1.4.10` 逐字节一致，继续沿用本项目确定性 VPK v2 打包与受管日常切换合约。
  - 剔除 `RoundDamageRecap`、`RayTrace`、Rush 覆盖及 `my_bot_normal_config.cfg` / `my_bot_ffa_config.cfg` 中的 `bind \ "subclass_create ..."` 绑定；合并 Valve 1.42.0.1 模式配置更新（含 `gamemode_armsrace.cfg`、`gamemode_casual.cfg`、`gamemode_deathmatch.cfg`、`gamemode_retakecasual.cfg`），启动时向 `gameinfo.gi` 的 `SearchPaths` 写入 `csgo/overrides/botprofile.vpk` 与 `csgo/addons/metamod`。

## Human 饰品与目录

- 保留 `InventorySimulator 3.3.0 + C1.1 lifecycle patch` 及原 14 条 Windows 签名（全部唯一匹配），托管反射校验确认在 `CounterStrikeSharp.API 1.0.381` 下全部 80 个类型、307 个方法解析通过。个人预设与活动 Human 侧车在迁移中无损保留。
- 饰品目录更新至 [ByMykel/CSGO-API `98090313`](https://github.com/ByMykel/CSGO-API/commit/980903137a1de328238de4d2c992b7bb072d7133)（对应本机 Steam 内容 manifest `1194238290806285559`），同步 `en` 与 `zh-CN` 的 `skins.json`、`music_kits.json` 与 `stickers.json`。2,226 个可索引漆面与 110 个音乐盒的数值 ID、双语显示与 Legacy 刀皮区分均保持一致，同步刷新 143 条枪/刀皮与 24 条音乐盒缩略图 URL 至本机图片缓存，个人预设校验 0 错误。

真实 Windows `-insecure` listen-server 启动、普通/增强切换、三档难度、Aim/Nades、阵容与 Human 饰品呈现待用户实机验收。
