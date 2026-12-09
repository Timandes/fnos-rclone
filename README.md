# rclone（飞牛 fnOS 命令行包）

面向 **x86-64 飞牛 fnOS** 的第三方离线应用包，使用官方 **rclone 1.76.0** Linux amd64 二进制。应用版本为 **0.1.0**，应用 ID 为 `cn.timandes.fnos.rclone`。

本包仅提供命令行入口，不配置图形界面、后台服务或定时任务。rclone 上游二进制的完整命令集保留，用户仍可自行运行 `serve`、`rcd` 等命令。安装不联网，不添加 APT 源，不修改用户配置。

结构参考 [Timandes/fnos-pbs-client-cli](https://github.com/Timandes/fnos-pbs-client-cli)。本项目不是 rclone 或飞牛官方发布。

[更新记录](ChangeLog.md) · [0.1.0 飞牛发布资料](docs/release/0.1.0.md)

## 安装与使用

从 [GitHub Releases](https://github.com/Timandes/fnos-rclone/releases) 下载对应版本的签名 FPK 和 SHA-256 校验文件，在飞牛应用中心选择「手动安装」导入 FPK。也可从 [Build signed FPK](https://github.com/Timandes/fnos-rclone/actions/workflows/sign-fpk.yml) 最近成功的 main 运行下载测试 Artifact。应用 0.1.0 已在 x86-64 fnOS 1.2.0800 验证安装、命令链接和卸载；详见[实机与 CI 验收记录](docs/validation/2026-12-09-github-nas11.md)。签名不等于通过飞牛商店审核，系统仍可能显示第三方应用提示。

本地构建的 `dist/local-debug/cn.timandes.fnos.rclone.fpk` 是 `--nosign` 调试包，仅用于本地测试，请勿作为正式发行包分发。

安装使用飞牛原生 [`usr-local-linker.bin`](https://developer.fnnas.com/docs/core-concepts/resource/) 注册原命令名 `rclone`，预期系统入口为 `/usr/local/bin/rclone`：

```sh
rclone version
rclone config
rclone listremotes
```

如果 shell 的 PATH 不含 `/usr/local/bin`，可直接使用应用内路径：

```sh
/var/apps/cn.timandes.fnos.rclone/target/bin/rclone version
```

程序按当前调用者身份运行，不自动提权。配置遵循 [rclone 官方规则](https://rclone.org/docs/#config-config-file)，可用以下命令确认位置或指定独立配置：

```sh
rclone config file
rclone --config /absolute/path/to/rclone.conf listremotes
```

应用不会把个人凭据存入安装目录，升级和卸载脚本不会迁移或删除调用者的配置、缓存及同步数据。使用其他账户或 `sudo` 运行时，应明确配置路径和文件权限。

`rclone mount` 仍需系统 FUSE、相应的辅助程序与权限；本包不安装 FUSE、不自动挂载。云端授权、定时同步及服务管理由用户自行配置。更新通过应用包升级进行，避免以 `selfupdate` 改变已锁定和验证的包内程序。

## 构建

支持 macOS arm64 和 Linux x86-64 构建主机，需 Python 3.9 或更高版本。只使用 Python 标准库和官方 fnpack **1.3.4**，无需 root。macOS 构建主机不能直接运行包内 Linux ELF。

在项目根目录运行：

```sh
# 首次下载官方固定材料；已存在但哈希不符的输入会被拒绝，不会覆盖。
python3 -m scripts.build_cli fetch

# 使用本地 inputs 离线构建，输出目录必须不存在。
python3 -m scripts.build_cli build --output dist/debug

# 从 FPK 中读回内容，与重新准备的 stage 比较。
python3 -m scripts.build_cli verify dist/debug/cn.timandes.fnos.rclone.fpk

cd dist/debug
shasum -a 256 -c cn.timandes.fnos.rclone.fpk.sha256
# Linux 也可用 sha256sum --check cn.timandes.fnos.rclone.fpk.sha256
```

`fetch` 是唯一联网步骤。也可按 `upstream/*.lock.json` 的原始文件名把所列材料预先放入 `inputs/`，随后直接离线构建。构建不使用系统已有的 rclone，也不执行上游安装脚本。

只准备应用目录时：

```sh
python3 -m scripts.build_cli prepare --destination dist/cli-stage
```

锁定文件固定了官方 ZIP、vendor 源码归档、签名 `SHA256SUMS`、rclone 与 Go 许可证，以及主机对应的 fnpack 下载地址和 SHA-256。初次引入版本时已核对官方 Release 元数据并验证校验清单签名，见[本地验收记录](docs/validation/2026-12-09-local-build.md)。每次构建校验固定哈希及清单条目；不会自动跟随 latest，也不在每次构建重新查询密钥或撤销状态。升级上游版本时需要重新审查并更新锁定记录。

准备过程拒绝路径穿越、重复归档成员、链接、特殊文件和非静态 x86-64 ELF。打包后对比全部应用文件的内容和权限、两份资源配置、manifest、图标、生命周期脚本以及 `app.tgz` 的原生校验值。fnpack 返回成功但没有生成正确产物也会失败。

## 测试与验收

```sh
python3 -m unittest discover -s tests -v
for script in packages/cli/cmd/* scripts/smoke_test.sh; do sh -n "$script"; done
```

单元测试使用合成 ZIP/TAR/ELF，检查打包边界；这些 ELF 头不能执行，不代表已经验证真实 Linux 运行。真实 FPK 已在 macOS 上构建和回读，见[验收记录](docs/validation/2026-12-09-local-build.md)。

Linux x86-64 上，以普通账户、独立环境运行真实程序的本地 smoke 测试：

```sh
python3 -m scripts.build_cli prepare --destination dist/cli-stage
env -i PATH=/usr/bin:/bin \
  /bin/sh scripts/smoke_test.sh "$PWD/dist/cli-stage/app/bin/rclone"
```

该脚本只使用临时配置和临时本地目录，验证版本、空配置、本地 copy/sync/check、删除传播、中文及空格路径、环境变量定义的 local remote。GitHub Actions 已在无网络、非 root、只读 Linux 容器里执行通过，NAS-11 普通账户通过正式安装的命令链接运行也已通过。

应用中心安装、全局命令链接、卸载以及真实 DNS/TLS 访问已经过 NAS-11 验证。跨版本升级和用户所需云端的真实授权、传输仍需分别验收；现有测试只使用空配置和临时本地数据。

## 签名和 GitHub Actions

`CLI FPK` 工作流在 PR、main/develop/release 分支推送、手动触发或 Release 正式发布时运行测试、固定输入校验、隔离 Linux smoke、调试打包与回读；不上传未签名调试产物。

发布 GitHub Release 后，同一工作流等待上述验证通过，再由 `publish` 任务使用官方 fnpack 构建签名包并上传到该 Release。标签必须是 `v` 加 manifest 中的应用版本，例如 `v0.1.0`；不一致时在签名前失败。发布只上传 `cn.timandes.fnos.rclone.fpk` 和 `.fpk.sha256`，不覆盖已经存在的同名附件。

`Build signed FPK` 在 main 推送或 main 手动触发时执行同样的测试，并使用 GitHub `fpk-release` 环境中的：

- `FNPACK_CERT_B64`：官方开发者证书文件的 Base64。
- `FNPACK_KEY_B64`：匹配私钥文件的 Base64。

main 签名工作流上传 FPK 和 SHA-256 到 Artifact，保留 30 天，运行摘要提供下载链接；Release 工作流直接上传正式附件。新仓库需要自行配置这两项机密；本项目不会读取其他项目的私钥。签名环境应只允许受信任的 main 分支及发行标签，本仓库配置为 main 和 `v*` 标签。

本地已有官方证书时，可指定文件路径：

```sh
python3 -m scripts.build_cli build --output dist/signed \
  --key /private/path/developer.key --cert /private/path/developer.crt
python3 -m scripts.build_cli verify --signed dist/signed/cn.timandes.fnos.rclone.fpk
```

签名检查要求 fnpack 原生 `META-INF/signature.json`、`checksums.json`、`developer.crt` 为非空普通文件；这是结构检查，不替代密码学验签。脚本不输出原始 fnpack 签名日志。真实 CI 签名、测试产物上传和 fnOS 安装已验证。

## 许可证

原创打包代码采用 [MIT](LICENSE)。rclone 保持其上游 [MIT 许可证](https://rclone.org/licence/)，Go 运行时和依赖保持各自许可证。

FPK 包含 `licenses/rclone-COPYING`、`licenses/Go-LICENSE`、固定官方 vendor 归档中的许可证和版权文件，以及 `third-party/upstream.json` 中的版本、来源与哈希。上游文档位于 `share/doc/rclone/`。依赖声明包含上游 vendor 归档的所有匹配项，不声称这些依赖全部参与了本次 Linux 构建。源码和 vendor 归档的固定下载入口可在锁定文件中找到。
