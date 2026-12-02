# 官方专用服务器包被下架后，怎么在云上跑起来

> 以 **Risk of Rain 2（雨中冒险2）** 为例的完整复现记录。含原理、源码级改动点、云部署、成本控制。
> 实测环境：游戏 1.5.1 / Windows Server 2022 / 阿里云 ECS 2C8G，2026-12。

---

## TL;DR

官方专用服务器 AppID `1180760` 的 depot **已被发行方抽空**（下载得到 0 文件），`steamcmd` 永远装不出东西。
绕过办法不是求官方包，而是**把零售版改造成专用服务器**：用 Mono.Cecil 在 IL 层把 `IsDedicatedServer`
强置为 `true`，再补一个版本号常量走通握手。

云上成本可以压到接近零：**不玩时不留实例，只留自定义镜像**（≈2–3 元/月），要玩再从镜像拉一台（3–5 分钟）。

---

## 1. 问题：官方包是空的

| 检查项 | 结果 |
|---|---|
| `steamcmd +app_update 1180760` | 报 `Success! App fully installed`，实际只有 `EmptySteamDepot` + `steamapps`，**0 文件 0 MB** |
| `api.steamcmd.net/v1/info/1180760` | `"download":"0","size":"0"` |
| `+download_depot 1180760 1180761` | `missing license for depot (No subscription)` |
| 商店 `appdetails?appids=1180760` | `"success": false`（已下架） |
| Steam 库「工具」分类 | 无此项 |
| `avivace/ror2-server` issue #58 | 同样报空目录（2025-11） |

所以「下载慢」「换节点」「换账号」「校验完整性」全都无效——**是发行方没有放文件**。

判断一个游戏的专用服务器能不能装，别信教程，跑这段：

```python
import json, urllib.request
appid = 1180760
with urllib.request.urlopen(f"https://api.steamcmd.net/v1/info/{appid}", timeout=25) as r:
    app = json.load(r)["data"][str(appid)]
branch = app["depots"].get("branches", {}).get("public", {})
size = sum(int(v.get("manifests", {}).get("public", {}).get("size", 0))
           for k, v in app["depots"].items() if k.isdigit() and isinstance(v, dict))
print(app["common"].get("name"), app["common"].get("type"), branch.get("buildid"), round(size/2**30, 2), "GB")
```

`size == 0` 或 `download == "0"` → 空包，别浪费时间。

---

## 2. 原理：能力一直在，只是被一个 if 挡住了

零售版里有这段逻辑（反编译可见）：

```
IsDedicatedServer = (Steam 报告的 appid == ror2DedicatedServerAppId)
```

零售版永远报告本体 `632360`，所以永远走客户端分支，**加 `-batchmode -nographics` 也不会监听端口**。

试过但无效的做法：

- 放 `steam_appid.txt = 1180760` → 无效，判断读的是 SteamAPI 运行时返回值，不是文件；
- 而且 `RoR2.dll` 启动时会自己把这个文件删掉。

有效做法：用 **Mono.Cecil** 改 IL，把这个布尔判断改成常量 `true`，并在加载完成后自动执行
`exec server_startup` 读专用服务器配置。

```
零售版 exe ──> RoR2.dll（IL 已 patch）──> IsDedicatedServer = true
                                          └─> Console.RunConfigsAfterLoad
                                                └─> exec server_startup
                                                      └─> UDP 27015 监听
```

---

## 3. 复现步骤

### 3.1 取补丁器并编译

社区项目 [albodin/RoR2Server](https://github.com/albodin/RoR2Server) 提供了 Mono.Cecil 补丁骨架。

```bash
curl -L -o ror2server.tar.gz https://codeload.github.com/albodin/RoR2Server/tar.gz/refs/heads/master
tar -xzf ror2server.tar.gz
cd RoR2Server-master/RoR2Patcher
dotnet build -c Release          # 需要 .NET SDK 8
```

> `github.com` 直连不通时用 `codeload.github.com` 或 `cdn.jsdelivr.net/gh/...`。

### 3.2 三处必须自己改的地方

原版补丁器在 1.5.1 上**编译能过、一运行就崩**：

```
InvalidProgramException: IL_0011: ldarg.0
```

| # | 现象 | 原因 | 改法 |
|---|---|---|---|
| 1 | 启动即 `InvalidProgramException` | 新版 `Console.RunConfigsAfterLoad` 变成**静态方法**，补丁仍压 `ldarg.0`（静态方法没有隐藏 this） | 注释掉 `PatchLoadStartupConfigs(assembly)` |
| 2 | `exec server_startup` 执行失败 | 插入的 IL 用 `Ldarg_0` 取实例，但 `SubmitCmd` 需要 `Console.instance` 单例 | 改取 `Ldsfld Console::instance` 再 `callvirt SubmitCmd` |
| 3 | 日志 `Could not load config`，人数/端口不生效 | 缺 `Risk of Rain 2_Data/Config/server.cfg` | 照 `templates/server.cfg` 补一份 |

打补丁（**先备份原版**）：

```bash
cp RoR2.dll RoR2.dll.orig
dotnet bin/Release/net8.0/RoR2Patcher.dll \
  --input RoR2.dll.orig --output RoR2_Patched.dll
```

成功判据：输出 `Patched 1/4/1/1/1/1/1` 之类计数，**每一项都不为 0**。某项为 0 说明对应的 hook 点
在新版里签名变了，需要重新反编译定位。

### 3.3 版本号坑（最容易卡住）

现象：服务器正常 host、端口在听，客户端一连就被踢：

```
Rejecting connection: Bad version
```

原因：专用服务器路径没有覆盖 `Application.version`，DLL 里硬编码常量 **`1.3.9`**，
而客户端读 `globalgamemanagers` 得到 `1.5.1`。两者长度相同（5 字符 / 10 字节 UTF-16），可等长替换：

```python
p = "Risk of Rain 2_Data/Managed/RoR2.dll"
d = bytearray(open(p, "rb").read())
old, new = "1.3.9".encode("utf-16-le"), "1.5.1".encode("utf-16-le")
i = d.find(old)
assert i > 0 and len(old) == len(new)
d[i:i+len(old)] = new
open(p, "wb").write(d)
```

客户端版本这样查：

```python
import re
d = open("Risk of Rain 2_Data/globalgamemanagers", "rb").read()
print([x.decode() for x in re.findall(rb"1\.\d+\.\d+", d)][:5])
```

**游戏一更新就要重做这步**，否则握手再次失败。

### 3.4 本地验证：两份目录

同一份目录里放补丁版 DLL 会让客户端也去 host，两个进程抢 27015。

```
ror2server/                              # 补丁版 DLL —— 服务器
steam/steamapps/common/Risk of Rain 2/   # 原版 DLL   —— 客户端
```

```bash
./"Risk of Rain 2.exe" -batchmode -nographics -logFile srv.log
```

三条日志都出现才算成功：

```
Hosting server...
NetworkManagerSystem.desiredHost={ hostType=Self listen=True maxPlayers=4 }
```

```bash
netstat -ano -p UDP | grep 2701        # 0.0.0.0:27015 / 27016
```

客户端**不能**用 `+connect` 启动参数（执行早于命令注册，报
`"connect" is not a recognized ConCommand`），必须进主菜单后 `Ctrl+Alt+\`` 开控制台：

```
connect "127.0.0.1:27015"
```

服务端接受玩家：

```
AddPlayerInternal(conn=..., playerControllerId=0)
Run Seed: ...
Loaded scene blackbeach
```

### 3.5 上云

Windows 云主机那一套坑（`scp` 卡死、VC++ 运行库、`start /b` 无效、SSH 默认 shell 是 cmd）
以及直接可抄的计划任务脚本，见 [`references/aliyun-ecs-windows.md`](references/aliyun-ecs-windows.md)。

传大文件只用这一种写法：

```bash
cat game.tar.gz | ssh -T user@IP "tar -xzf -"
```

---

## 4. 踩坑清单

| 坑 | 真相 | 做法 |
|---|---|---|
| `steamcmd` 报 Success 但目录空 | depot 被抽空 | 别重试，换改造路线 |
| 加 `-batchmode` 还是不监听 | `IsDedicatedServer` 判断 | 打 IL 补丁 |
| `steam_appid.txt` | 读的是运行时 appid，且 DLL 会自删该文件 | 无效，别再试 |
| 端口在听、连上被踢 | 版本号不匹配 | 改 DLL 里 `1.3.9` → 客户端版本 |
| `LoggedOn=False` / `IsValid=False` | 云上无 Steam 客户端 | **不影响直连**，走 IP socket |
| 服务器不出现在游戏内服务器列表 | 没登录 Steam 就没有大厅注册 | 只能手动 `connect` |
| `scp` 建 0 字节文件后卡死 | Windows OpenSSH 的 SFTP 子系统不兼容 | 用 `cat \| ssh "tar -xzf -"` |
| `start /b` 在 SSH 里拉不起进程 | 无交互桌面 | 计划任务（SYSTEM） |
| 计划任务跑 3 天自己停 | 默认 `ExecutionTimeLimit` = 3 天 | 显式设 0 |
| 新安全组连不通外网 | 出方向默认空 | 补出方向规则 |
| 停机还在扣费 | 系统盘停机照收 | 用镜像 + 释放实例 |

---

## 5. 成本：停机不省钱，删实例才省

按量付费 2C8G + 40G ESSD：

| 状态 | 花费 |
|---|---|
| 运行中 | ≈0.50 元/时 + 磁盘 |
| 节省停机 | **磁盘照收 ≈1 元/天 ≈30 元/月**，且**公网 IP 被释放** |
| 只留镜像 | 快照 ≈0.12 元/GB/月 → **≈2–3 元/月** |

所以：**不玩就把实例删掉，只留镜像。** 要玩时从镜像拉一台，3–5 分钟到位。

铁律：**必须先用镜像真开一台、验证服务器能自动起来，才能释放原实例**。只看镜像状态 `Available`
不算验证——镜像坏了你不试是看不出来的，而释放是不可逆的。

另一个常被忽略的限制：阿里云按量付费要求**余额 ≥ 100 元**，低于此 `RunInstances` 直接拒
（`InvalidAccountStatus.NotEnoughBalance`）。可以先 `DryRun=true` 探测，不产生实例。

---

## 6. 适用范围

**能用**：有零售版、且服务端逻辑内置在游戏本体里的游戏。文中这套只验证过 RoR2，其他游戏需要先反编译
确认 `IsDedicatedServer` 这类判断的位置。

**不该用**：官方专用服务器包正常的游戏——直接 `steamcmd +app_update` 就好，不需要改 DLL。

**用不了**：纯 P2P 无服务端的游戏（人类一败涂地、深岩银河、致命公司）。这类游戏放云上没有任何作用。

---

## 7. 仓库结构

```
.
├── README.md
├── references/
│   ├── ror2-dedicated-server.md     # 补丁细节与排查表
│   ├── aliyun-ecs-windows.md        # 云上部署与镜像省钱流程
│   └── game-server-catalog.md       # 实测可用的 AppID 与体积
├── scripts/
│   └── aliyun_ecs.py                # 阿里云 ECS 最小 CLI（纯标准库）
└── templates/
    └── server.cfg                   # 专用服务器配置模板
```

---

## 8. 免责与致谢

- 本项目**不包含任何游戏文件**，也不分发打过补丁的 DLL。使用者需自备正版游戏。
- 修改 DLL 仅在你**自己购买的游戏副本**上、为运行**自己的服务器**而做。请自行判断是否符合
  当地法律与游戏 EULA；专用服务器包下架是发行方的决策，本项目只是技术记录，不主张绕过任何授权。
- 方案骨架来自 [albodin/RoR2Server](https://github.com/albodin/RoR2Server)；
  「官方包已空」的结论参考了 [avivace/ror2-server](https://github.com/avivace/ror2-server) issue #58。
- 文中价格与体积均为 2026-12 实测，会随时间变化。

MIT License
