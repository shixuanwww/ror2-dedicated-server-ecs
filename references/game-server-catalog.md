# Steam 专用服务器实测清单

> 数据来源：`api.steamcmd.net/v1/info/<appid>`，实测于 **2026-12**（除 RoR2 外全部返回真实 build 与体积）。
> ⚠️ 体积与内存会随更新变化，**用之前重跑一遍 SKILL.md 第 1 节的脚本**，不要照抄。

## 判读方法

- `type = Tool` 且名字含 Dedicated Server → 有独立服务端包，可直接 `app_update`。
- `type = Game` → 服务端就是游戏本体，照样能跑，但包体大。
- 查不到 / 只有客户端 → 大概率是纯 P2P，**没有专用服务器**。

## 可用（2C8G / 40G 盘范围内）

| 游戏 | AppID | 类型 | 包体 | 参考内存 |
|---|---|---|---|---|
| Core Keeper 地心护核者 | 1963720 | Tool | 1.01 G | ~1.5 G |
| Necesse | 1169040 | Tool | 1.85 G | ~1 G |
| Starbound 星界边境 | 211820 | Tool | 1.91 G | 1–1.5 G（Java，需 `-Xmx`） |
| V Rising | 1829350 | Tool | 1.99 G | 4–8 G |
| Terraria（TShock） | 105600 | Game | 2.36 G | 200–500 M（TShock 本体仅几十 M） |
| Barotrauma 潜渊症 | 602960 | Game | 3.82 G | 1–2 G |
| The Forest 森林 | 242760 | Tool | 5.54 G | 2–4 G |
| Valheim 英灵神殿 | 896660 | Tool | 5.95 G | 2–4 G |
| Abiotic Factor | 427410 | Game | 6.70 G | 4–6 G |
| Project Zomboid | 380870 | Tool | 7.13 G | 2–4 G |
| Raft 木筏求生 | 648800 | Game | 7.24 G | ~2 G |
| Space Engineers | 298740 | Tool | 8.23 G | 4–8 G |
| Left 4 Dead 2 | 222860 | Tool | 9.27 G | ~1 G |
| Palworld 幻兽帕鲁 | 2394010 | Tool | 10.01 G | **8–16 G，8G 不够** |
| Don't Starve Together | 343050 | Tool | 12.66 G | 1–2 G |
| Factorio 异星工厂 | 427520 | Game | 23 G | ~1 G（官方 headless 包仅几十 M，别走 Steam） |

## 超出 40G 盘或 8G 内存

| 游戏 | AppID | 包体 | 原因 |
|---|---|---|---|
| Sons of the Forest | 1326470 | 14.89 G | 内存 8 G+ |
| Satisfactory 幸福工厂 | 1690800 | 17.23 G | 盘 + 内存 |
| ARK 方舟 | 376030 | 21.43 G | 内存 8 G+ |
| Killing Floor 2 | 232130 | 29.95 G | 盘 |
| 7 Days to Die | 294420 | 33.25 G | 盘 + 内存 |
| Enshrouded | 1203620 | 48.40 G | 完全不够 |
| Vermintide 2 | 552500 | 67 G | 盘 |

## 没有专用服务器（别浪费时间）

| 游戏 | 说明 |
|---|---|
| Human Fall Flat 人类一败涂地 | 纯 P2P，云上部署毫无作用 |
| Deep Rock Galactic 深岩银河 | 只能一人当主机 |
| Lethal Company 致命公司 | 无官方服务端，靠 mod |

## 2C2G 小机器能跑什么

系统自身先占 400–600 MB，实际留给游戏约 1.4–1.6 G。

| 能跑 | 勉强（要加 swap、控人数） | 不行 |
|---|---|---|
| Terraria / Factorio / L4D2 / Necesse / DST（单 shard） | Starbound、Barotrauma、Core Keeper | Valheim、Project Zomboid、V Rising、Palworld、ARK |

⚠️ 别用突发性能实例（`t5`/`t6`）：CPU 基线 20%，积分耗尽降到 5%，会出现周期性的卡顿。
选 `ecs.e-*`（经济型）或 `ecs.g-*`（共享型）。

## 不用 Steam 的最优解

**Minecraft Java**：官方 `server.jar`，2C4G 带 10 人无压力，生态最丰富，国内朋友几乎人人有。
如果目标只是"找个能稳定多人玩的东西"，它的性价比高于上面任何一个。
