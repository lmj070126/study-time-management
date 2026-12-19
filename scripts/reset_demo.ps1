<#
.SYNOPSIS
  已禁用旧版彻底复位（保护真实学习数据）。
.DESCRIPTION
  旧实现会删除所有非 [DEMO] 任务、学习记录和全部勋章。
  需要演示数据时使用独立本地演示库，并按 README 执行 reset_demo_min.ps1。
#>
$ErrorActionPreference = "Stop"
throw "旧彻底复位已禁用：不会执行任何数据库写入。请在独立演示库使用 reset_demo_min.ps1，或新建独立演示环境。"
