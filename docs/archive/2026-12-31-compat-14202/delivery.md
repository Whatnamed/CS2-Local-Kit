# 1.42.0.2（2000955）本机交付

- 候选：`E:\CS2MOD\releases\bot-experiment\bot-daily-14202-20261231`，manifest SHA-256 `95ce07299ba8ffa54dab7bac6ac36cc1fdf5bf8caa5d6f7aced1bcb9400471d1`，114 个 payload 的目标与哈希均与前次候选一致。保留四个运行时的原 pin。
- 正式 Controller：`E:\CS2MOD\releases\controller\controller-compat-14202-20261231\payload\CS2LocalKit.App.exe`。发布源码 `ed9d5f79a5e2069cdcf30d223ca445fc0f83a14a`，408 个文件，release manifest SHA-256 `fe41b106f68e57fa47db7b43ccdaef8d7c7e3ee5b2ae70fa31fbc59f2427baef`，未发现私人数据泄漏。
- 本机正式 Controller 的 `PreviewSwitchAsync` / `ApplySwitchAsync` 执行成功（operation `3d7a072875f64ec5ba21033808275387`），旧 `33113370fa434e42b47df53e807f8a39` 精确撤回（仅保留 Steam 的新 gameinfo 与新版游戏文件），新 `7df9991d126942089dd0d93b6e61ac05` 安装 690 项事务。`ApplyDailyAsync` 恢复 `EnhancedHuman / Low`，`InspectInstalled.Valid=true`，`MatchRuntimeContract.Validate` 及 `BotHumanFixtureSidecar.Inspect` 通过，Human sidecar = ready。
- 迁移前后核对 11 个个人文件，包括全部三份 Human preset、legacy 配置、`daily-play.json`、`library.json`、活动 preset、InventorySimulator fixture 与 DLL、Low VPK，逐份 SHA-256 完全一致。五个游戏 binary 与 steam.inf 哈希也完全不变；删除 gameinfo 中新增的两条启动路径后，与 Steam 新版未经修改的文件逐字节一致。
- ByMykel 新 pin (`a1e46c7`) 的 `en`/`zh-CN` 的 `skins.json`、`stickers.json`、`music_kits.json` 已写入独立缓存，六个文件哈希核对。C# 索引 63 种装备/2,226 漆面与 110 音乐盒，双语完整；三份个人 preset 校验 0 错误。旧缓存保留。
- 自动化验证：296/296 .NET、40/40 Python 事务测试、15 项实际候选合成回环及守卫全通过。实际存档静态证据见 `E:\CS2MOD\diagnostics\compatibility\20261231-14202`。
- 未自动启动游戏，真实游戏加载、增强人机行为、各类饰品渲染、换边和 FPS 尚需用户在本地游戏中确认。旧 Controller 未覆盖，新版本从上述新路径打开。
