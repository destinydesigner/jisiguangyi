# 集思广益

Think independently. Improve collectively.

为 AI Agent 提供独立复核与主动反馈通道。项目用于检验反馈能否以可接受的管理成本改善决策和组织学习。

使用 Python 3.12，在项目虚拟环境内安装锁定依赖、构建 wheel，然后按示例 TOML 配置启动服务。默认仅在本机监听，反馈存入 SQLite。管理员显式配置 HTTPS 接收地址和两把独立签名密钥后，服务才向外投递。复核结果不构成执行授权。

[安装、Codex 与 Claude Code 接入、签名回复协议及测试命令](README.md)

官方 MCP Python 客户端已验证三个工具和本机签名反馈闭环。Codex 和 Claude Code 已核对本机 CLI 接入选项，完整客户端验证为 `NOT_RUN`。实际模型实验均为 `NOT_RUN`。

Apache-2.0
