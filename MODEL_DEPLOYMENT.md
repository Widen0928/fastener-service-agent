# 模型接入与换电脑部署

## 从高星项目借鉴什么
GitHub API 本次查询：Dify 161,944 stars、RAGFlow 94,760、AnythingLLM 68,665、FastGPT 30,111。星数会变化，不代表代码质量或适用性保证。
- AnythingLLM：云端 DeepSeek 与本地 Ollama 均可配置。https://github.com/Mintplex-Labs/anything-llm
- RAGFlow：通过模型服务绑定本地推理。https://github.com/infiniflow/ragflow/blob/main/docs/guides/models/deploy_local_llm.mdx
- Dify：供应商插件。https://github.com/langgenius/dify-official-plugins/blob/main/models/ollama/README.md
- FastGPT：OpenAI兼容接口配置。https://github.com/labring/FastGPT/blob/main/document/content/guide/build/general/ai_settings.en.mdx
本项目借鉴配置分离与接口适配，没有复制这些项目的源码，也不需要安装整套平台。

## 可选：DeepSeek API（付费云接口）
复制 `.env.deepseek.example` 为 `.env`，只在本机填写 LLM_API_KEY，重启。
已按2026-11-26官方文档配置 base=https://api.deepseek.com、model=deepseek-flash。官方文档：https://api-docs.deepseek.com/
本项目关闭该供应商的思考模式，先验证基础RAG和工具循环。云API按供应商规则收费，不等于网页免费聊天。

## 当前推荐：本机 Ollama（无模型API费）
单独安装 Ollama并下载支持工具的模型，例如qwen3:4b，然后复制 `.env.ollama.example` 为 `.env`。本机无需Key，但必须启动模型服务。
本次设备为Apple芯片、24GB内存。已安装官方 Ollama v0.40.18 并下载 qwen3:4b（约2.5GB），完成本机真实生成与工具调用冒烟测试。实测基础模型模板的思考开关未得到简短答复，使用 tools/Modelfile.qwen3 创建 fastener-qwen3:4b，补齐空思考前缀；共享权重，没有训练或微调。优先用 start-free.command / python start_free.py 自动完成下载与模板创建。
只安装项目不会自动下载模型。模型权重不打包进源码。

## 三种模式
- 离线演示：词法检索与摘录，不调用模型。
- 模型RAG：检索证据后调用普通文本模型，无需工具调用支持。
- Agent：模型选择查资料、查资产或准备工单工具；创建仍需确认。
LLM配置存在不等于连接或效果验收成功；本机真实推理已测试，付费云API未调用。模型仍可能误解资料或给出超出证据的结论，不能替代现场验证。

## 换电脑
云API：安装Python依赖，复制源码和data，自行配置Key后启动；不需要显卡或模型文件。
本地模型：额外安装Ollama并下载模型，受目标电脑内存与性能影响。
macOS使用start.command；Windows使用start.bat；Docker为可选路径，尚未在本次环境验证。
迁移真实运行数据时单独备份runtime/service.db；发源码时不要附带.env、真实客户数据或运行数据库。

## 本地输出适配与复测
仅模板或思考开关仍可能产生冗长中间内容；最终采用原生接口的JSON Schema约束，输出“先查、依据、需补充”三项。格式失败会明确报错，不能因此声称事实已校验。Agent工具结束后增加一次结构化收尾，端到端耗时仍可能明显高于普通RAG。
`python tools/validate_local_model.py` 在临时数据库运行三条冒烟用例并更新 local_model_validation.json，不写真实工单。源码中不附带权重，换电脑仍需下载模型。
