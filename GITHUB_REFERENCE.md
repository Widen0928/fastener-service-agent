# GitHub 借鉴与改动

参考项目：[langchain-ai/langgraph](https://github.com/langchain-ai/langgraph)，MIT。
本次 GitHub API 查询快照：45,455 stars，星数会变化。

实际阅读：[ToolNode 和 tools_condition](https://github.com/langchain-ai/langgraph/blob/main/libs/prebuilt/langgraph/prebuilt/tool_node.py)。对应原始片段及 blob SHA 保存在 references/langgraph-patterns.txt，并保留 MIT 许可。

|上游思路|本项目落点|为何简化|
|---|---|---|
|tools_condition：有 tool_calls 才进入工具分支，否则结束|service.py / Engine.ask 的显式循环|便于初学者单步跟踪消息|
|ToolNode：检查工具名并回传错误消息|只允许六个明确工具，未知工具返回 error|不执行模型任意代码|
|工具执行结果写回消息列表|role=tool 与 tool_call_id 对应|能看清模型如何使用真实查询结果|
|人参与执行流程|prepare_ticket 与 confirm 分开|写入条件由程序和用户共同控制|

应用代码独立实现；只将上游小段源代码摘录用于学习，未将整个框架复制或改名包装。
新增的业务部分：虚构设备资料、型号硬过滤、同文件替换、SQLite 工单事务与幂等、基础网页、合成评测。
没有沿用上游复杂持久化图、子智能体、检查点、并行工具调度，不声称拥有这些能力。

这不是上游项目的 fork。如果发布自己的 GitHub 仓库，保留本说明和 references 中的上游许可。

## 更接近售后业务的补充参考
[HelpPilot](https://github.com/poysa213/HelpPilot)：MIT，本次查询 10 stars，不将其视为高星生产系统。实际阅读 helppilot/graph.py；保留 blob SHA 与原始许可。
借鉴分流、检索、人工审批、结果检查、回应的分阶段思路，改造成：选择设备/症状 → 补问信息 → 分步检查 → 解决或人工接手 → 摘要报修。
本项目使用显式状态机和 SQLite，不复制其退款业务、LangGraph 检查点或模型审查器。不把上游评测成绩当成本项目成绩。

## 本轮高星项目参考（2026-11-27）

通过 GitHub API 核对仓库和实际文件；以下仅借鉴设计，不复制其应用实现。星数为查询快照，会变化。

|项目|Stars|许可|实际阅读|本项目采用|
|---|---:|---|---|---|
|[AnythingLLM](https://github.com/Mintplex-Labs/anything-llm)|68,666|MIT|[workspaceChats.js](https://github.com/Mintplex-Labs/anything-llm/blob/70956d7eee94fdd1229423788bc6abd13843431d/server/models/workspaceChats.js)|将回答结构连同提问一起持久化；本项目保存引用、运行ID、工具轨迹和待确认草稿，刷新后重建消息卡片|
|[RAGFlow](https://github.com/infiniflow/ragflow)|94,762|Apache-2.0|[Chat Configuration](https://github.com/infiniflow/ragflow/blob/862dc0e1bb91f246cf62d7571fe26ed35e2ab80a/docs/guides/chat/chat_configuration.md)|可检查的引用、类别约束和空检索提示；增加不调用模型的独立检索测试入口|

没有声称实现 RAGFlow 的向量混合检索、重排、解析平台，或 AnythingLLM 的多用户工作区体系。索引缓存为本项目独立实现：按片段ID与索引文本计算指纹，最多保留12个索引；资料变化或跨Store替换后生成新索引。

### Qwen3 与 Ollama 适配

[Ollama 原生 Chat API](https://docs.ollama.com/api/chat) 支持 `think`、工具和独立消息；[Qwen3 官方推理说明](https://github.com/QwenLM/Qwen3/blob/main/docs/source/inference/transformers.md)介绍思考开关。实测当前下载的 `qwen3:4b` 模板以开放的 `<think>` 开始，模型元数据仅声明 `[true]`，单设 `think=false` 或 `/no_think` 未得到简洁最终答复。

`tools/Modelfile.qwen3` 保留本机 Ollama 模型包的工具对话模板，在最后 assistant 前缀补齐空的思考块，创建 `fastener-qwen3:4b`。**这是推理模板适配，不是训练、微调或自研大模型**，共享原始权重，不额外下载一份。模板来源为 Ollama registry `qwen3:4b`，基础模型摘要 `359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7`；基础模型许可证从 `/api/show` 保存至 `references/QWEN3_LICENSE`。模型升级后应重新验证模板与工具协议。

模板适配单独仍不能保证最终答复简洁。本地 RAG 最终生成增加 Ollama `format` JSON Schema，限定 first_check / basis / needed_information 字符串；Agent工具结束后也进行一次带真实工具结果的结构化生成。格式不合法时显式失败，不把任意自由文本当作最终回答。此约束保证格式，不保证事实正确。

## 对话管理参考（2026-11-28）
- [LangGraph thread-scoped persistence](https://github.com/langchain-ai/langgraph/blob/main/libs/checkpoint/README.md)：以线程隔离持久状态，保存记录和发送模型上下文分开处理。
- [Dify chatbot prompt/context](https://github.com/langgenius/dify-docs/blob/main/en/cloud/use-dify/build/chatbot.mdx)：检索资料及对话变量进入生成上下文。
- [Rasa slots](https://github.com/RasaHQ/rasa/blob/3.6.x/docs/docs/domain.mdx)：保存用户已提供的信息，影响下一步追问。
本轮参考设计思想，用现有SQLite保存对话列表与用户观察字段；未复制上述代码，未安装整套框架，未蒸馏/微调DeepSeek，未新增第二个语言模型。型号未知是有效状态，不能成为咨询门槛。
