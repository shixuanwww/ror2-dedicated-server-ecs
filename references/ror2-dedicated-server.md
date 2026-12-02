# RoR2（Risk of Rain 2）专用服务器：零售版改造全流程

> 实测版本：游戏 1.5.1（Steam 本体 632360），2026-12 验证通过。
> 适用前提：已确认官方 DS 包 `1180760` 为空包（见 SKILL.md 第 1 节）。

## 1. 为什么官方包用不了（证据，不用再查）

| 检查项 | 结果 |
|---|---|
| `steamcmd +app_update 1180760` | 报 `Success! App fully installed`，实际只有 `EmptySteamDepot` + `steamapps`，**0 文件 0 MB** |
| `api.steamcmd.net/v1/info/1180760` | `"download":"0","size":"0"` |
| `+download_depot 1180760 1180761` | `missing license for depot (No subscription)` |
| 商店 `appdetails?appids=1180760` | `"success": false`（已下架） |
| 库里「工具」分类 | 无此项 |
| 社区仓库 issue | `avivace/ror2-server` #58 同样报空目录 |

结论：发行方把 depot 内容抽空，**不是网络/账号/配置问题**。

## 2. 原理

零售版里 `IsDedicatedServer` 由运行时 appid 比较得出：

```
IsDedicatedServer = (Steam 报告的 appid == ror2DedicatedServerAppId)
```

零售版永远返回 `632360`，所以永远走客户端逻辑。放 `steam_appid.txt=1180760` **无效**——
判断读的是 SteamAPI 返回值，不是文件；且 `RoR2.dll` 启动时会自己删掉该文件。

方案：用 **Mono.Cecil** 直接改 IL，把 `IsDedicatedServer` 强置为 `true`，并在加载后自动
`exec server_startup` 读取专用服务器配置。

## 3. 准备

```bash
# 1) 取补丁器源码（社区项目 albodin/RoR2Server）
#    国内 github.com 直连常不通，可走 codeload / jsdelivr 镜像
curl -L -o ror2server.tar.gz https://codeload.github.com/albodin/RoR2Server/tar.gz/refs/heads/master
tar -xzf ror2server.tar.gz

# 2) 需要 .NET SDK 8（不想装全局可下 zip 版，用里面的 dotnet.exe）
```

## 4. 三处必须自己改的地方（原补丁在新版上直接崩）

原版补丁器在 1.5.1 上能编译、一运行就抛：

```
InvalidProgramException: IL_0011: ldarg.0
```

| # | 问题 | 原因 | 改法 |
|---|---|---|---|
| 1 | 启动即 `InvalidProgramException` | 新版 `Console.RunConfigsAfterLoad` 变成**静态方法**，补丁仍按实例方法压 `ldarg.0`（静态方法没有隐藏 this） | 注释掉 `PatchLoadStartupConfigs(assembly)` 调用 |
| 2 | `exec server_startup` 执行时报找不到对象 | 补丁插入的 IL 用 `Ldarg_0` 取实例，但 `SubmitCmd` 是实例方法，需要 `Console.instance` 单例 | 插入的 IL 改成 `Ldsfld Console::instance` 后再 `callvirt SubmitCmd` |
| 3 | 日志 `Could not load config`，人数/端口不生效 | 缺 `Risk of Rain 2_Data/Config/server.cfg` | 按 `templates/server.cfg` 补一份 |

编译：

```bash
cd RoR2Server-master/RoR2Patcher
dotnet build -c Release
```

打补丁：

```bash
dotnet bin/Release/net8.0/RoR2Patcher.dll \
  --input "/path/to/Risk of Rain 2_Data/Managed/RoR2.dll.orig" \
  --output "/tmp/RoR2_Patched.dll"
```

成功判据：输出 `Patched 1/4/1/1/1/1/1` 这类计数，**每一项都不为 0**。若某项为 0，说明对应 hook 点
在新版里签名已变，需要重新反编译定位。

> 打补丁前**必须先备份** `RoR2.dll` 为 `RoR2.dll.orig`（客户端还要用原版）。

## 5. 版本号坑（最容易卡住的一步）

现象：服务器正常 host、端口在听，客户端一连就被拒：

```
Rejecting connection: Bad version
```

原因：专用服务器路径没有覆盖 `Application.version`，DLL 里硬编码常量 **`1.3.9`**，
而客户端读 `globalgamemanagers` 得到 `1.5.1`。

定位与替换（两者都是 5 字符 / 10 字节 UTF-16，可等长替换）：

```python
import re
p = "Risk of Rain 2_Data/Managed/RoR2.dll"
d = bytearray(open(p, "rb").read())
old, new = "1.3.9".encode("utf-16-le"), "1.5.1".encode("utf-16-le")
i = d.find(old)
assert i > 0 and len(old) == len(new), "版本串长度不等，不能直接替换"
d[i:i+len(old)] = new
open(p, "wb").write(d)
print("replaced at", i)
```

要确认客户端版本：

```python
import re
d = open("Risk of Rain 2_Data/globalgamemanagers","rb").read()
print([x.decode() for x in re.findall(rb"1\.\d+\.\d+", d)][:5])
```

**游戏一更新，这步必须重做。** 客户端升到 1.5.2，服务器还报 1.5.1，握手就再次失败。

## 6. 本地验证（两份目录，否则抢端口）

```
D:\ror2server\                                  # 补丁版 DLL —— 当服务器
D:\steam\steamapps\common\Risk of Rain 2\       # 原版 DLL  —— 当客户端
```

启动服务器：

```bash
./"Risk of Rain 2.exe" -batchmode -nographics -logFile /tmp/srv.log
```

成功日志（三行都要有）：

```
Hosting server...
NetworkManagerSystem.desiredHost={ hostType=Self listen=True maxPlayers=4 }
```

端口：`netstat -ano -p UDP | grep 2701` → `0.0.0.0:27015`、`0.0.0.0:27016`。

客户端连接：**不能在启动参数里 `+connect`**（命令注册晚于参数执行，报
`"connect" is not a recognized ConCommand`）。必须进主菜单后 `Ctrl+Alt+\`` 开控制台手输：

```
connect "127.0.0.1:27015"
```

服务端接受玩家的日志：

```
AddPlayerInternal(conn=..., playerControllerId=0)
Run Seed: ...
Loaded scene blackbeach
```

## 7. 两个"看起来是问题其实不是"的现象

| 现象 | 结论 |
|---|---|
| `steamworksServer.IsValid=False`（云上无 Steam 客户端时） | **不影响联机**，直连走 IP socket，不经 Steam 大厅 |
| 服务器 `LoggedOn=False` | 同上，不需要登录 Steam。玩家**不能**通过大厅列表/好友邀请进入，只能手动 `connect` |
| 服务器不出现在「服务器浏览器」 | 正常，没登录 Steam 就没有大厅注册 |

## 8. 排查表

| 症状 | 先查什么 |
|---|---|
| 端口不监听 | 补丁是否命中（计数）、DLL 是否真的被替换、`-batchmode -nographics` 参数是否带上 |
| 端口在听但连不上 | 版本号（`Bad version`）、云安全组入方向 UDP、本机防火墙 |
| 连上立刻被踢 | 版本号；再查 `server.cfg` 是否加载成功 |
| 启动即 `InvalidProgramException` | 第 4 节第 1、2 条 IL 改法 |
| 人数/端口配置不生效 | 缺 `server.cfg`，或 `exec server_startup` 没插入成功 |
