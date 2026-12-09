# rclone 本地构建验收

日期：2026-12-09（Asia/Shanghai）。

## 产物

- 应用 ID：`cn.timandes.fnos.rclone`；应用版本 `0.1.0`。
- 上游：官方 rclone `1.76.0`，Linux amd64。
- 工具：官方 fnpack `1.3.4`，macOS arm64。
- 调试 FPK：`dist/local-debug/cn.timandes.fnos.rclone.fpk`，33,072,139 字节。
- FPK SHA-256：`b841c1cd69cb7d5f4ffc45ed86f93f36e372fca3c18355c6d140d5286e53dc09`。
- 包内 rclone SHA-256：`62e4d3e5432f2c685f1834b8bb342058ff0611c99d048aeb44bb8d8fd611527e`，与官方 ZIP 中原文件逐字节一致。
- `licenses/` 包含 310 份声明文件（rclone、Go 和 vendor 归档中的依赖文件）。

## 来源核验

[官方发行 v1.76.0](https://github.com/rclone/rclone/releases/tag/v1.76.0) 的 GitHub 资产 digest 与下载文件 SHA-256 一致：

- Linux amd64 ZIP：`b00f00b3266c3764413afe599d3ec316f6f43b3e0ea8a0bc1d186d2133e46df7`。
- vendor 归档：`7706e9d6b11971a096406a1e876db3946c73f11a64327a7457545443b13f4cc0`。
- SHA256SUMS：`70bb995ce08e93222b3ea894c81173e2dd30237d47371d7a6721e7f062cc3796`。

从 [rclone.org/KEYS](https://rclone.org/KEYS) 读取公开密钥，对照[官方签名文档](https://rclone.org/release_signing/)中的指纹 `FBF737ECE9F8AB18604BD2AC93935E02FF3B54FA`。在项目临时目录使用 Python 3.11、PGPy 0.6.0 和 cryptography 45.0.7，签名验证返回 True。PGPy 提示不检查撤销和部分密钥状态；这里只据此记录指纹匹配密钥的签名数学验证结果，结合 HTTPS 官方渠道和 GitHub Release digest 固定输入。临时依赖和密钥材料不进入仓库或 FPK。

fnpack macOS arm64 下载文件哈希与已核验的兄弟项目锁定记录一致；Linux amd64 工具固定相同 1.3.4 版本，留待 CI 下载后核验。

## 本地已验证

- 16 项 unittest 通过；最初观察到缺少实现及后续新行为缺失的失败，再实现到通过。
- 官方 fnpack `build --nosign` 生成真实 FPK，构建后回读验证全部内容和文件权限。
- 独立 `verify` 命令从锁定输入重新生成 stage，回读验证通过。
- 从 FPK 读出的 rclone 与官方 ZIP 中的程序逐字节一致。
- SHA-256 侧文件校验通过。

独立审查发现签名工作流的 `umask 077` 会传递到准备目录，使 `app/bin` 成为 0700；原先只比较文件权限的回读检查没有拦截。新增回归测试复现后，准备过程显式设置所有应用目录为 0755，FPK 回读检查同时拒绝其他目录权限。真实工具构建进一步发现 fnpack 自己创建的外层暂存目录仍继承 umask，因此给 fnpack 子进程单独设置 umask 022，保持父进程和已写入的私钥文件权限不变。在相同私密 umask 下用真实 fnpack 另行构建 `dist/umask-debug/` 并回读验证；该项不使用签名私钥，不代表实际签名流程已跑通。

## 尚未验证

- 本机是 macOS arm64，未直接运行 Linux x86-64 ELF。已提供无真实凭据和远端依赖的 Linux smoke 脚本及 CI 步骤，尚未执行。
- 尚未在 fnOS 实机安装；系统链接、应用中心升级和卸载生命周期待实机验收。
- 未使用官方证书实际签名，未运行远端 GitHub Actions，未创建或推送远端仓库，未发布 Release。

该产物是本地未签名调试包，不应作为正式发行包分发。
