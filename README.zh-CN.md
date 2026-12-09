# 集思广益

Think independently. Improve collectively.

为 AI Agent 提供独立复核与主动反馈通道。项目用于检验反馈能否以可接受的管理成本改善决策和组织学习。

## 本地开发

在仓库根目录运行。已有 `.venv` 会直接复用。首次创建虚拟环境需要 Python 3.12。

```sh
./dev init       # 首次初始化，安装锁定依赖并以可编辑模式安装项目
./dev register   # 首次注册，向 Codex 添加 jisiguangyi-dev
./dev            # 在当前终端启动
```

另开一个本仓库终端，运行 `./dev codex`。Codex 注册只需做一次。停止时在服务终端按 Ctrl+C。修改源码后按 Ctrl+C，再运行 `./dev` 即可加载新代码。运行 `./dev test` 执行全部测试。

开发令牌保存在 Git 忽略的 `.dev/agent-token` 中，文件权限为 `0600`。服务和 Codex 启动时读取同一个令牌。开发配置默认关闭外部投递。

如果从同一台 VM 上的 Codex 桌面版或直接运行的 CLI 接入，可使用 [HTTP 凭据读取命令](README.md#development-workflow) 从同一令牌文件认证。修改本地 Codex 配置后开启新会话。

### 在 Dev VM 后台运行和查看反馈

```sh
./dev up                      # 用已有的 Zellij 启动独立后台会话
./dev status                  # 显示数据库路径并验证 MCP 握手
zellij attach jisiguangyi-dev  # 查看服务日志
./dev admin path
./dev admin list --limit 10
./dev admin show REQUEST_ID
./dev admin stats
./dev down                    # 在另一个终端停止后台会话
```

断开终端后服务继续运行。更新源码后依次执行 `./dev down` 和 `./dev up`。默认数据库为仓库内的 `.dev/jisiguangyi.sqlite3`，相对路径以 `.dev/config.toml` 所在目录为基准。前后台启动方式共用同一个文件，重启不迁移数据位置。

管理命令通过文件权限访问数据库，只读，可查看来源、请求内容、回复、状态和数量统计。创建、确认投递、首次接受回复的时间均为 UTC。服务会在启动时兼容迁移旧表，历史未知时间和尚未发生的阶段显示为 `null`。

## Release 构建

[可复现的 wheel 构建、安装和测试流程](README.md#release-workflow) 使用独立环境。Codex 和 Claude Code 均已验证本机签名反馈闭环。复核结果不构成执行授权。

[投递与回复协议、行为评估](README.md)

Apache-2.0
