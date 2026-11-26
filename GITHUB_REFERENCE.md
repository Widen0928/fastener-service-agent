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
