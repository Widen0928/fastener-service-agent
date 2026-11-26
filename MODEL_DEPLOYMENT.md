# 模型接入与换电脑部署

## 从高星项目借鉴什么
GitHub API 本次查询：Dify 161,944 stars、RAGFlow 94,760、AnythingLLM 68,665、FastGPT 30,111。星数会变化，不代表代码质量或适用性保证。
- AnythingLLM：云端 DeepSeek 与本地 Ollama 均可配置。https://github.com/Mintplex-Labs/anything-llm
- RAGFlow：通过模型服务绑定本地推理。https://github.com/infiniflow/ragflow/blob/main/docs/guides/models/deploy_local_llm.mdx
- Dify：供应商插件。https://github.com/langgenius/dify-official-plugins/blob/main/models/ollama/README.md
- FastGPT：OpenAI兼容接口配置。https://github.com/labring/FastGPT/blob/main/document/content/guide/build/general/ai_settings.en.mdx
本项目借鉴配置分离与接口适配，没有复制这些项目的源码，也不需要安装整套平台。

## 推荐：DeepSeek API
复制 `.env.deepseek.example` 为 `.env`，只在本机填写 LLM_API_KEY，重启。
已按2026-11-26官方文档配置 base=https://api.deepseek.com、model=deepseek-flash。官方文档：https://api-docs.deepseek.com/
本项目关闭该供应商的思考模式，先验证基础RAG和工具循环。云API按供应商规则收费，不等于网页免费聊天。

## 可选：本机 Ollama
单独安装 Ollama并下载支持工具的模型，例如qwen3:4b，然后复制 `.env.ollama.example` 为 `.env`。本机无需Key，但必须启动模型服务。
本次检查设备为Apple芯片、24GB内存；尚未完成本地模型安装和真实推理测试，不声称本机已经能生成回答。
只安装项目不会自动下载模型。模型权重不打包进源码。

## 三种模式
- 离线演示：词法检索与摘录，不调用模型。
- 模型RAG：检索证据后调用普通文本模型，无需工具调用支持。
- Agent：模型选择查资料、查资产或准备工单工具；创建仍需确认。
LLM配置存在不等于连接或效果验收成功；当前真实API未调用，模拟测试覆盖普通生成与工具协议。

## 换电脑
云API：安装Python依赖，复制源码和data，自行配置Key后启动；不需要显卡或模型文件。
本地模型：额外安装Ollama并下载模型，受目标电脑内存与性能影响。
macOS使用start.command；Windows使用start.bat；Docker为可选路径，尚未在本次环境验证。
迁移真实运行数据时单独备份runtime/service.db；发源码时不要附带.env、真实客户数据或运行数据库。
