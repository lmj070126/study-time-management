# 华为云 FunctionGraph POC 验收记录

## 1. 验收目的

验证「智学时光——学生学习时间管理与效率分析系统」能够从本地 Python 程序调用华为云 FunctionGraph，并正确接收云函数返回的 JSON 数据。

## 2. 云函数基本信息

| 项目 | 配置 |
|---|---|
| 函数名称 | study-time-hello |
| 云服务 | 华为云 FunctionGraph |
| 区域 | cn-north-4 |
| 运行方式 | Python 事件函数 |
| 执行入口 | index.handler |
| 配置内存 | 128 MB |
| 函数版本 | latest |
| 业务版本 | 0.1.0 |

## 3. 云端控制台测试

测试事件：

`{"name": "study-time-management"}`

实际返回结果：

```json
{
  "status": "ok",
  "message": "Hello, study-time-management!",
  "service": "study-time-management",
  "version": "0.1.0"
}
```

测试结果：

- 执行状态：成功
- 实际使用内存：35.629 MB
- 日志中的函数执行耗时：1.530 ms
- 执行摘要耗时：4.584 ms

## 4. 本地 SDK 调用测试

使用华为云 Python SDK，从本地开发环境调用 FunctionGraph。

实际结果：

- HTTP 状态码：200
- 本地往返耗时：1914.49 ms
- 返回状态：ok
- 返回内容：与云端测试一致
- 最终输出：PASS，本地调用华为云成功

**验收结论：本地与云端函数调用链路已打通。**

## 5. 安全措施

- AK/SK 在程序运行时输入，不硬编码到 Python 文件
- 不在 GitHub 中保存访问密钥和 credentials.csv
- 数据库密码、JWT密钥保存在 Git 忽略的本地环境配置中
- 正式使用时采用最小权限 IAM 凭证
- 不向公共网络暴露不必要的函数触发器

## 6. 费用与资源说明

本次使用 FunctionGraph 事件函数进行少量手动测试。

已记录内存配置和调用耗时。账户剩余免费额度及是否产生费用，需要在华为云费用中心确认，尚不能仅凭调用成功断定完全免费。

第 2 周的业务函数（`cloud/subject_ratio`）沿用同一账号同一区域，部署与取证的完整步骤
见 `docs/cloud-deploy.md`，其中第 7 节说明免费额度截图该截哪两张页面。

## 7. 第一周 T1.6 验收结论

- 云函数创建成功
- Python 代码部署成功
- 控制台测试成功
- Python SDK 本地调用成功
- JSON 返回正确
- 云端调用耗时和资源使用量已记录

**T1.6 核心技术验证通过。**

后续可在此基础上实现科目学习占比、数据统计或其他云端业务逻辑。