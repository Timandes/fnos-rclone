# rclone CLI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 在当前空目录交付 x86-64 纯命令行 rclone FPK 项目和本地调试产物。

**Architecture:** 官方 ZIP 原样二进制 + fnOS 原生链接声明。Python 标准库校验锁定输入、准备 app、调用固定 fnpack 并回读 FPK。

**Tech Stack:** Python 3.9+、POSIX sh、官方 fnpack、GitHub Actions。

**Spec:** `docs/superpowers/specs/2026-12-09-rclone-cli-design.md`

## Global Constraints

- `cn.timandes.fnos.rclone` / 应用 `0.1.0` / rclone `1.76.0` / Linux amd64。
- 不自动启动服务；不修改 PATH、用户配置或权限。
- 固定输入和 SHA-256；不执行未经校验的程序。
- 不提交下载材料、生成的 FPK、签名私钥；英文 Conventional Commits，无 Co-Authored-By。
- 用户要求直接实施；当前目录为新项目，不创建项目外 worktree，不进行额外问答。

## Review Focus

- 输入损坏或锁定版本不符时，拒绝生成可用 stage。
- ZIP/TAR 路径穿越、重复路径和链接不能写出目标目录。
- ELF 错误架构或动态解释器不能进入包。
- fnpack 返回成功但未输出完整 FPK 时必须失败。
- 签名输出缺记录、包内程序或生命周期配置改变时拒绝发布。

### Task 1: 离线准备与原生应用结构

**Files:** `packages/cli/{manifest,config/*,cmd/*,ICON*.PNG}`、`upstream/*.json`、`scripts/build_cli.py`、`tests/test_build_cli.py`。

**Interfaces:** `prepare(inputs: Path, destination: Path, lock: dict) -> Path`；`verify_fpk(fpk: Path, stage: Path, signed: bool = False) -> None`。

- [x] 写测试：使用合成 ZIP/TAR/ELF 检验成功输入的产物、坏哈希、错误架构、归档越界和重复成员、已有输出路径、无服务生命周期退出码。
- [x] 运行 `python3 -m unittest discover -s tests -v`，确认缺少实现导致失败。
- [x] 实现准备与 fnOS 配置，运行测试至通过。

### Task 2: 构建入口、产物验证及工作流

**Files:** `scripts/build_cli.py`、`tests/test_build_cli.py`、`.github/workflows/*.yml`、`scripts/smoke_test.sh`。

**Interfaces:** `python3 -m scripts.build_cli fetch|prepare|build|verify`；build 消费 Task 1 的 stage，输出 FPK 和 SHA-256。

- [x] 增加回读测试：丢失 app、替换二进制、篡改 manifest、额外文件、非法成员、缺签名记录均失败。
- [x] 运行测试确认失败，再实现固定工具下载、打包、回读和签名参数。
- [x] 添加普通 CI 和受限主分支签名 CI；Linux 非 root、独立 HOME、无网络 smoke 验证。
- [x] 全套测试及 shell 语法验证通过。

### Task 3: 官方输入和本地产物验收

**Files:** `README.md`、`LICENSE`、`docs/validation/2026-12-09-local-build.md`。

- [x] 下载固定官方材料，记录官方哈希和签名来源，准备依赖版权声明。
- [x] 用固定官方 fnpack 构建 FPK 并回读，核验侧文件。
- [x] 如有本地 Linux 运行环境则执行隔离 smoke，否则明确留待 Linux CI 和 fnOS 实机验证。
- [x] 编写使用和维护说明；进行全项目独立审查，修复重要问题并重新验证。
