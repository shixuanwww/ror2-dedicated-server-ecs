# 阿里云 ECS（Windows）跑游戏专用服务器：操作手册

> 实测环境：`ecs.g9i.large` 2C8G / Windows Server 2022 中文 / ESSD 40G / 按量付费 + 按流量 100M。

## 1. 开实例前的三个决定

| 决定 | 建议 |
|---|---|
| Windows 还是 Linux | 游戏有原生 Linux DS 就**一定用 Linux**：2C4G 足够，磁盘省 18G，费用约为 Windows 的 1/2 |
| 计费方式 | **按量付费 + 按流量**。固定带宽会把闲置时间也计费 |
| 停止模式 | 必须是 **节省停机（StopCharging）**。普通停机照样按机时收费 |

⚠️ 改停止模式：控制台改完**要"启动→再停止"一次才生效**，只改不停，当次仍按普通停机计费。

## 2. 安全组（最容易漏的一步）

入方向至少需要：

| 协议 | 端口 | 用途 |
|---|---|---|
| ICMP | -1/-1 | ping 排障 |
| UDP | 游戏端口 + 查询端口 | 玩家连接 |
| TCP | 游戏端口 + 查询端口 | 部分游戏用 TCP 建连 |
| TCP | 22 | SSH（装完后可撤） |
| TCP | 3389 | RDP（装完后可撤） |

🔴 **新建安全组出方向默认是空的。** 不补出方向规则，实例连 Steam/微软都出不去。CLI/API 里
加"允许所有"容易被写进入方向，**出方向必须用单独的接口**（`AuthorizeSecurityGroupEgress`）。

## 3. 传文件：不要用 scp

Windows 的 OpenSSH `scp` 默认走 SFTP 子系统，会建出 0 字节文件后**永久卡住**（不报错、不超时）。
3.4G 卡了 20 分钟后才发现。

可用写法（流式解压，不落中间文件）：

```bash
cat game.tar.gz | ssh -T -i ~/.ssh/key -o StrictHostKeyChecking=no user@IP "tar -xzf -"
```

3.4G 约 8 分钟。压缩率别期待太高——游戏资源本身已压缩，3.9G → 3.4G 是正常的。

## 4. 装 SSH 服务端（Windows 镜像默认不开）

走云助手（`RunCommand`，`Type=RunPowerShellScript`）：

```powershell
Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
Set-Service sshd -StartupType Automatic
Start-Service sshd
New-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -DisplayName 'OpenSSH Server' `
  -Enabled True -Direction Inbound -Protocol TCP -Action Allow -LocalPort 22
```

公钥要写到 **`C:\ProgramData\ssh\administrators_authorized_keys`**（管理员账户专用文件），
权限只给 `Administrators` + `SYSTEM`：

```
icacls <file> /inheritance:r /grant "Administrators:F" /grant "SYSTEM:F"
```

## 5. VC++ 运行库

Windows Server 镜像里通常只有 `msvcp140_clr0400.dll`（CLR 版），Unity 游戏起不来：

```cmd
curl -L -s -o vc_redist.x64.exe https://aka.ms/vs/17/release/vc_redist.x64.exe
vc_redist.x64.exe /install /quiet /norestart
```

验证：`C:\Windows\System32\msvcp140.dll`、`vcruntime140_1.dll` 存在。

## 6. 开机自启（别用 start /b）

`start /b` 在 SSH 非交互会话里拉起的进程会立刻消失，且不留日志。

用计划任务（云助手以 SYSTEM 身份执行）：

```powershell
$action  = New-ScheduledTaskAction -Execute 'C:\game\server.exe' `
  -Argument '-batchmode -nographics -logFile C:\game\srv.log' -WorkingDirectory 'C:\game'
$trigger = New-ScheduledTaskTrigger -AtStartup
$trigger.Delay = 'PT1M'      # 等网络就绪
$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$settings  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 `
  -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable
Register-ScheduledTask -TaskName 'GameServer' -Action $action -Trigger $trigger `
  -Principal $principal -Settings $settings -Force
```

- `ExecutionTimeLimit = 0` 必须显式设，默认 3 天会自动终止。
- 验证要**真杀进程再触发**：`Stop-Process` → `Start-ScheduledTask` → 看新 PID + 端口监听。

## 7. 省钱：镜像 + 释放实例

### 为什么

| 状态 | 花费 |
|---|---|
| 运行中 | 机时费（2C8G ≈ 0.5 元/时）+ 磁盘 |
| 节省停机 | **磁盘照收**（40G ESSD ≈ 0.00105 元/GiB·时 ≈ **30 元/月**） |
| 只留镜像 | 快照费 **≈0.12 元/GB/月** ≈ **2–3 元/月** |

另外：**节省停机时会释放公网 IP**，停机保不住 IP，"留着实例保 IP"不成立。

### 流程（严格按序，不能跳）

1. `CreateImage`（InstanceId + ImageName）
   - 实例**停机**时做，约 2–3 分钟到 `Available`（不是传闻的 30 分钟）
2. 等 `DescribeImages` 的 `Status == Available`
3. **用镜像真开一台新实例**（`RunInstances` 带 `ImageId=<镜像>`）
4. 验三样：进程在 / 端口监听 / 日志有 host 成功标志
5. 五样都过，才 `DeleteInstance Force=true` 释放原实例
6. 验证实例删完后 `DescribeImages` 里镜像**仍然 `Available`**

🔴 **第 3、4 步不能省。** 只看镜像状态就释放 = 赌，赌输等于整个部署作废。

### 固定参数（重建时照抄，只换镜像 ID）

```
RegionId / ZoneId        : 与镜像同地域同可用区
InstanceType             : ecs.g9i.large
ImageId                  : <自定义镜像 ID>
SecurityGroupId          : <游戏专用安全组>
VSwitchId                : <同 VPC 交换机>
SystemDisk.Category/Size : cloud_essd / 40
InternetChargeType       : PayByTraffic
InternetMaxBandwidthOut  : 100
Amount                   : 1
```

每次只有三样会变：**InstanceId、公网 IP、系统盘 DiskId**。

### 两个硬约束

- **余额门槛**：阿里云按量付费要求余额 + 代金券 **≥ 100 元**，低于此 `RunInstances`
  报 `InvalidAccountStatus.NotEnoughBalance`。可用 `DryRun=true` 提前探，不产生实例。
- **库存**：小地域的规格可能售罄，用 `DescribeAvailableResource` 先查 `Status=Available`。

## 8. API 调用

没有 CLI 时用 `scripts/aliyun_ecs.py`（纯标准库，HMAC-SHA1 签名，AK/SK 走环境变量）：

```bash
export ALI_AK=...  ALI_SK=...
python scripts/aliyun_ecs.py describe-instances --region cn-hangzhou
python scripts/aliyun_ecs.py create-image --region cn-hangzhou --instance i-xxx --name game-template
python scripts/aliyun_ecs.py run-instances --region cn-hangzhou --zone cn-hangzhou-a \
  --type ecs.g9i.large --image m-xxx --sg sg-xxx --vswitch vsw-xxx --name game-server
python scripts/aliyun_ecs.py delete-instance --region cn-hangzhou --instance i-xxx
python scripts/aliyun_ecs.py balance
```

常见错误对照：

| 报错 | 含义 |
|---|---|
| `InvalidAccountStatus.NotEnoughBalance` | 余额不足 100 元 |
| `DryRunOperation` | **这是成功**，表示参数校验通过、可以下单 |
| `Forbidden.RAM` / 403 | RAM 用户缺该接口权限（常见：账单、EIP、RAM 自身） |
