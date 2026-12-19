# 科目占比云函数部署与自检（T2.2 / M2 第 5 条）

本文件说明怎样把 `cloud/subject_ratio/index.py` 部署到华为云 FunctionGraph，
部署后怎样自检，以及免费额度该怎么取证。

## 1. 为什么需要云端部署

第 2 周的科目占比按需求必须由云函数计算，后端只在云端不可用时返回
`503 {"detail": "统计暂不可用"}`，不允许本地顶替。开发期用本地替身
`local_stub.py` 承载同一份契约，但 M2 第 5 条要求"云调用处于免费额度内"，
必须有一次真实调用记录，替身替代不了。

## 2. 前置条件

| 项目 | 要求 |
|---|---|
| 华为云账号 | 已实名，FunctionGraph 服务已开通 |
| IAM 凭证 | 访问密钥 AK/SK，具备 `FunctionGraph FullAccess`（最小权限可只给函数创建/更新/调用） |
| 区域 | 与 `HW_REGION` 一致，默认 `cn-north-4`（北京四） |
| 项目 ID | 控制台「我的凭证 → API 凭证」可查，或省略由 SDK 自动获取 |
| 本地 | `huaweicloudsdkcore`、`huaweicloudsdkfunctiongraph`、`huaweicloudsdkiam` 已装入 venv |

仓库里不放任何凭证。凭证只从环境变量读，部署状态写入被 gitignore 的
`cloud/subject_ratio/.deployed.json`。

```powershell
$env:HW_AK = "<access key>"
$env:HW_SK = "<secret key>"
$env:HW_REGION = "cn-north-4"        # 可选
$env:HW_PROJECT_ID = "<project id>"  # 可选
```

## 3. 不花钱先验一遍（dry-run）

```powershell
cd D:\desktop\study-time-management
.\.venv\Scripts\python.exe cloud\subject_ratio\deploy.py --dry-run
```

实际输出：

```
打包完成：index.py → 980 字节 zip
本地冒烟通过：25+25 → 50 分钟 / 100%
dry-run 结束：未访问云端。真实部署请去掉 --dry-run 并配置 HW_AK/HW_SK
```

dry-run 做两件事：把 `index.py` 打成 zip（`index.py` 必须在压缩包顶层，
不能带目录前缀，否则 FunctionGraph 找不到 handler），再用两段 25 分钟数学记录
本地调一次 `handler`，确认打包前后的代码行为一致。不读凭证、不联网。

## 4. 真实部署

```powershell
.\.venv\Scripts\python.exe cloud\subject_ratio\deploy.py
```

脚本按函数名（默认 `study-time-subject-ratio`）走两条路：

1. `list_functions` 能查到 → `update_function_code` 只换代码，保留原有配置；
2. 查不到 → `create_function` 新建，配置为 Python 3.9、128 MB、超时 10 s、
   入口 `index.handler`、代码类型 `zip`（压缩包 base64 内联上传，不需要先传 OBS）。

成功后把函数 URN、区域、更新时间写入 `cloud/subject_ratio/.deployed.json`，
供 `verify_cloud.py` 直接读取，不用再手动粘 URN。

缺凭证时的报错是明确的，不会静默跳过：

```
缺少环境变量 HW_AK；真实部署需要华为云访问密钥
```

## 5. 部署后自检

```powershell
# 用本地替身验契约（不需要云端，随时可跑）
.\.venv\Scripts\python.exe cloud\subject_ratio\verify_cloud.py --stub --runs 5

# 用已部署的真实函数（读 .deployed.json）
.\.venv\Scripts\python.exe cloud\subject_ratio\verify_cloud.py

# 直接指定 URN
.\.venv\Scripts\python.exe cloud\subject_ratio\verify_cloud.py --urn <function-urn>
```

三组用例与本地实现逐项比对，不相符即非零退出：

| 输入 | 期望 |
|---|---|
| 两段数学 25 + 25 | 总 50 分钟，数学 50 分钟 100% |
| 数学 60 + 英语 40 | 数学 60 分钟 60%，英语 40 分钟 40% |
| 空周 | 总 0 分钟，空列表，不产生 NaN |

替身实测（`--stub --runs 5`）：

```
[PASS] 两段数学 25+25: 总 50 分钟 | 数学 50分钟 100.0% | 48 ms
[PASS] 数学60 + 英语40: 总 100 分钟 | 数学 60分钟 60.0%, 英语 40分钟 40.0% | 13 ms
[PASS] 空周: 总 0 分钟 | 空列表 | 16 ms

时延（7 次）：最小 13 ms / 中位 16 ms / 最大 48 ms
```

第一轮 48 ms 是冷启动（首次建立连接），中位 16 ms 才是稳态。

真实云端实测（2026-12-04，`verify_cloud.py --runs 3`，已部署函数）：

```
[PASS] 两段数学 25+25: 总 50 分钟 | 数学 50分钟 100.0% | 334 ms
[PASS] 数学60 + 英语40: 总 100 分钟 | 数学 60分钟 60.0%, 英语 40分钟 40.0% | 392 ms
[PASS] 空周: 总 0 分钟 | 空列表 | 1696 ms
```

三例结果与本地实现完全一致，未出现 NaN 或字段缺失。第 3 例的 1696 ms 是冷启动，
与第 1 周 hello 探针的 1914 ms 同一量级，不是函数写错。

部署坐标（记录在 `cloud/subject_ratio/.deployed.json`，该文件已 gitignore）：

| 项 | 值 |
|---|---|
| 函数名 | `study-time-subject-ratio` |
| 区域 | `cn-north-4`（北京四） |
| runtime | Python 3.9，128 MB，超时 10 s，handler `index.handler` |
| 代码形态 | `zip`（index.py 置于包根，约 990 字节） |
| URN | `urn:fss:cn-north-4:01a23f033db17a88b46c9fffa8fe09bc:function:default:study-time-subject-ratio:latest` |

真实部署踩到的一个坑：华为云 SDK 的 `InvokeFunctionResponse` 把 `status` 定义成 `int`
（函数执行状态码），而我们原先的返回体也用了 `status: "ok"`，反序列化直接
`ValueError: invalid literal for int() with base 10: 'ok'`。因为 FunctionGraph 同步调用时
函数输出本身就是响应体、外面没有信封，改为把契约字段命名为 `state` 解决，
理由写在 `docs/cloud-subject-ratio.md`。


## 6. 接进后端

函数默认没有公网调用地址，`CLOUD_FUNCTION_URL` 不能填 URN。要在控制台
「函数 → 触发器」新建一个 **APIG（API 网关）触发器**，拿到 `https://...` 的调用地址，
再写进 `backend/.env`：

```
CLOUD_FUNCTION_URL=<APIG 触发器给出的调用地址>
CLOUD_TIMEOUT_SECONDS=3
```

建触发器时注意：请求方法选 `POST`，路径与函数内 `handler` 约定一致，鉴权方式按课程演示选
`None`/`APP`（选了 APP 还要在请求头带签名，后端目前只发裸 POST）。
如果不想建触发器，就继续用 `local_stub.py`（同契约，第 2 周验收里替身部分依旧成立），
但那就回到"真实云调用未接入"，M2 第 5 条的额度取证只能靠 `verify_cloud.py` 的直连调用。

`analytics.py` 会同时用本地口径算一遍只做比对，不一致只写警告日志、
不改变返回给前端的数字——前端拿到的一直是云端结果。

## 6.1 SDK 直连模式（第 4 周采用，无需 APIG）

第 4 周接真云时发现该账号**没有 API 网关实例**：华为云 APIG 现在只提供收费的专享版，
共享版已不能新购。于是没有走 APIG 触发器，改为**后端用华为云 SDK 同步调用函数**——
函数照样跑在真云、按次计费（在函数工作流免费额度内），既不需要公网地址，
也不用为 APIG 实例付费。

`backend/app/cloud_client.py` 按 `CLOUD_MODE` 选择接入方式：

| CLOUD_MODE | 行为 | 用途 |
|---|---|---|
| `stub` | HTTP POST 到 `CLOUD_FUNCTION_URL` / `CLOUD_DAILY_SCAN_URL`（本地替身） | 开发、自动化测试（`mode.txt` 可控 ok/slow/error/badjson） |
| `sdk` | SDK `InvokeFunction` 调用 `HW_FUNCTION_URN` / `HW_DAILY_SCAN_URN` | 演示与验收，真云 |
| `auto`（默认） | 配了 URN 就走 sdk，否则走 stub | 兼容旧配置 |

`backend/.env` 中需要：

```ini
CLOUD_MODE=sdk
HW_REGION=cn-north-4
HW_PROJECT_ID=<项目 ID>
HW_FUNCTION_URN=urn:fss:cn-north-4:<project>:function:default:study-time-subject-ratio:latest
HW_DAILY_SCAN_URN=urn:fss:cn-north-4:<project>:function:default:study-time-daily-scan:latest
HW_AK=<访问密钥 ID>
HW_SK=<访问密钥>
```

注意：

- `.env` 已在 `.gitignore`，密钥只在本机文件里，仓库内没有实值；
- **跑自动化测试前把 `CLOUD_MODE` 切回 `stub`**，否则 `cloud/*/mode.txt` 的降级场景不再生效
  （测试会走真云，超时/错误分支无法模拟）；
- 切换后要重启 uvicorn 才会读到新值；
- 首次调用含冷启动：实测占比约 1.2 秒、扫描约 0.7 秒，之后稳定在 400~500 ms。

实测（2026-12-08，cn-north-4，project `01a23e8a02167b89b24e948652c1d50d`）：

```
占比   source=cloud  1266 ms（含冷启动）  数学 1 分钟 100%
扫描   source=cloud  scan_id=scan-2026-12-08  717 ms
页面   周报页占比区正常渲染「数学 1 分钟 · 100%」
```

## 7. 免费额度取证（M2 第 5 条）

做完上面两步后，在控制台取证并留档：

1. FunctionGraph 控制台 → 函数 → 监控，截「调用次数」「执行时长」；
2. 费用中心 → 账单详情，确认该服务当期消费为 0；
3. 把截图与调用时间、次数写进 M2 验收记录。

免费额度以华为云当期公告为准（写作时通常为每月百万次调用与数十万 GB·秒级别），
本系统一个学生一次统计只调一次函数，正常演示用量远低于该量级。

## 8. 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| `Unable to find handler index.handler` | zip 里多套了一层目录 | 重新打包，确保 `index.py` 在压缩包根 |
| 调用返回 `{"errorMessage": ...}` | 入参不是 `{student_id, records}` 结构 | 用 `verify_cloud.py` 的三组标准入参对照 |
| 前端一直「统计暂不可用」 | `CLOUD_FUNCTION_URL` 没改或 API 没重启 | 改 `.env` 后重启 uvicorn |
| 部署报 403 | AK/SK 权限不足或区域不匹配 | 换有 FunctionGraph 权限的凭证，核对 `HW_REGION` |
| 本地替身正常、云端不一致 | 云端跑的旧代码 | 重新 `deploy.py`（走 update 分支）后再 `verify_cloud.py` |

## 9. 安全

- AK/SK 只走环境变量，不落盘、不进 git，演示完在 IAM 里轮换一次；
- 函数不需要公网触发器，仅由后端同步调用，减少暴露面；
- 函数日志里不打印学生姓名与记录 ID，只打聚合后的科目与分钟数。
