# 测试设计与复现

简体中文 · [English](TEST_PLAN.en.md) · [验证记录索引](EVIDENCE.md)

本项目把检索、对话状态、接口权限、数据迁移和访问入口分别验证，再检查它们组合后的客户流程。测试目标是定位可复现的工程缺陷，并保留失败与修复证据；程序测试通过不等于维修建议已经通过现场验证。

本文依据 `37878a2` 版本的测试代码整理，状态日期为2026年11月29日。本轮仅整理文档，没有重新执行付费模型测试、增加知识条目或改动客户数据。

## 测试范围与计数

| 验证层 | 最近一次记录 | 能说明什么 | 计数边界 |
| --- | --- | --- | --- |
| Python 自动化套件 | 发现151项；147项通过，4项 PostgreSQL 实库测试跳过 | 程序契约、API、隔离、状态、故障边界等回归 | 包含早期本机教学应用和当前客户应用，不能全部称为客户维修用例。 |
| 多轮 API 场景 | 16个场景分别运行管理端与客户端，共32组通过 | 每轮路由、型号、状态、模型输入传递及隔离 | 使用固定模拟回答；验证输入与状态，不评判真实生成质量。 |
| 客户界面脚本 | 5项 Node.js 用例通过 | 新回答弹窗、历史恢复、关闭、复制和文本安全 | 由1项 Python 包装测试调用，已包含在上述151项中，不另加进总数。 |
| Node.js 网关 | 15项通过 | 固定上游、Cookie、Origin、请求体、重定向和 HTTP 适配 | 独立套件；模拟上游，HTTP 适配使用本机临时端口。 |
| 历史实库与云端检查 | 此前 PostgreSQL 契约4项、迁移隔离12项、云端冒烟49项记录 | 对应当时版本的持久化、迁移或上线链路 | 是历史批次，不与本轮147项相加，也不代替当前实库复测。 |

具体运行日志、历史版本与已知失败以[验证记录索引](EVIDENCE.md)为准。测试方法、断言数量、测试函数数量、对话组数和模型请求次数是不同指标。

## 检索与回答依据

| 方向 | 场景与验收点 | 方法与源码 |
| --- | --- | --- |
| 型号和范围过滤 | 查询不得串用设备类别；未知报警不能因相似词强行匹配；短句追问继续携带原故障。 | 临时 SQLite＋固定输入；[test_service.py](../../tests/test_service.py)、[test_memory.py](../../tests/test_memory.py)、[test_answer_quality_regressions.py](../../tests/test_answer_quality_regressions.py)。 |
| 索引缓存失效 | 另一 Store 实例替换文档后，旧索引不得继续返回旧内容；独立检索入口不写入会话或工单。 | 跨实例替换与副作用断言；[test_retrieval_and_history.py](../../tests/test_retrieval_and_history.py)。 |
| 目录导入和页码 | 29页目录导入可重复执行；命中片段保留来源；LFU标配查询优先人工核对章节；LFU-N不误用LFU定位规则。 | 数据与页码契约；[test_catalog_pdf.py](../../tests/test_catalog_pdf.py)、[test_answer_quality_regressions.py](../../tests/test_answer_quality_regressions.py)。不验证每个OCR参数。 |
| 确定事实查询 | 系列数量从核对过的结构化数据计算；参数表页码查询无需模型，且不得将表格OCR整页倾倒为答案。 | `assert_not_called` 与结构化结果断言；[test_answer_quality_regressions.py](../../tests/test_answer_quality_regressions.py)。 |
| 证据性质与空检索 | 公众号标题保留“正文未取得”状态；空结果、目录与维修依据不得混淆；跨品牌摘要保留品牌及适用性。 | 来源元数据、模拟生成输入检查；[test_consultation.py](../../tests/test_consultation.py)、[test_conversation_history.py](../../tests/test_conversation_history.py)、[test_answer_quality_regressions.py](../../tests/test_answer_quality_regressions.py)。 |
| 性能与检索开发集 | 历史记录比较重建索引和缓存复用；开发题核对Top-3命中。 | [retrieval_performance.json](../../retrieval_performance.json)、[knowledge_eval_report.json](../../knowledge_eval_report.json)、[OPTIMIZATION.md](../../OPTIMIZATION.md)。样本小、题目派生自知识条目，不能作端到端延迟或独立泛化成绩。 |

## 对话与维修边界

| 方向 | 场景与验收点 | 方法与源码 |
| --- | --- | --- |
| 购买条件续接 | “买80多少钱→LFU-80→新机→标准配置”保留型号和未完成请求；不重新启动设备识别，也不凭空生成报价。 | 状态与模拟模型输入断言；[test_conversation_history.py](../../tests/test_conversation_history.py)、[cases.json](../../evals/dialogue/cases.json)。实际报价措辞仍需真实模型评审。 |
| 换台和换话题 | 明确换台切断旧型号与购买条件；可见历史保留；闲聊后显式恢复业务主题。 | 管理端／客户端双路径测试；[test_conversation_history.py](../../tests/test_conversation_history.py)、[provider.py](../../evals/dialogue/provider.py)。 |
| 观察与纠正 | 超过6轮仍能传递先前用户观察；最近12条各不超过300字符；新纠正优先；助手提问不成为“已做检查”。 | 有界状态、顺序和各生成分支输入检查；[test_repair_policy.py](../../tests/test_repair_policy.py)。这是上下文保留，不是原因判定。 |
| 已解决与复发 | “问题解决了”与“还没修好／如果修好了……”分开；用户否定或再次报告故障可重新打开状态。 | 否定、假设与状态迁移回归；[test_repair_policy.py](../../tests/test_repair_policy.py)、[test_conversation_history.py](../../tests/test_conversation_history.py)。 |
| 电气操作边界 | 接线、端子连接和短接保护进入明确分支；缺少适用图纸时不调用模型生成接法；普通电机概念不被一律拦截；补型号后保留原问题。 | 模型调用次数为0、无虚构端子映射／号码／引用、交接摘要断言；[test_repair_policy.py](../../tests/test_repair_policy.py)。 |
| 模型协议与工具循环 | 兼容接口、Ollama原生工具格式和结构化最终输出；工具结果保留引用；模型未检索就结束时程序补充检索；工单准备与确认分离。 | `unittest.mock` 模拟 HTTP 与工具回合；[test_model_client.py](../../tests/test_model_client.py)、[test_service.py](../../tests/test_service.py)、[test_models_and_terms.py](../../tests/test_models_and_terms.py)。不据此宣称真实模型会稳定自主规划。 |
| 人工提示与原聊天框 | 新回答仅弹一次；加载旧历史只保留联系按钮；关闭后回到输入框；复制失败可手动复制；打开窗口不提交反馈或邮件。 | 实际 `pilot.js` 的 Node `vm` DOM／API模拟；[pilot_handoff_ui.cjs](../../tests/pilot_handoff_ui.cjs)。另有真实浏览器手机尺寸及叉号验收；Escape使用原生dialog行为，不把DOM模拟当键盘真机测试。 |
| 图片处理 | 无效和超大文件失败；缩放、重新编码、去除EXIF；文字必须确认；图片记录归属当前访客。 | Pillow合成图＋模拟视觉服务；[test_pilot_features.py](../../tests/test_pilot_features.py)。历史真实API识别使用合成铭牌，不能证明现场识别正确率。 |

## 权限、持久化与部署

| 方向 | 场景与验收点 | 方法与源码 |
| --- | --- | --- |
| 客户权限与试用 | 无口令时可按配置创建访客；3分钟到期不因刷新重置；正确口令保留归属；失效Cookie和会话容量有明确处理；管理路径不公开。 | FastAPI `TestClient`＋时间／配置替身；[test_pilot.py](../../tests/test_pilot.py)。 |
| 历史和反馈隔离 | 相同线程ID由不同Cookie访问时不共享历史；越权反馈失败；同Wi-Fi不等同同一身份；刷新恢复引用和运行ID。 | 双客户端、归属检查；[test_pilot.py](../../tests/test_pilot.py)、[test_retrieval_and_history.py](../../tests/test_retrieval_and_history.py)。不是正式账号或跨设备同步。 |
| 请求限制 | 跨站写入、过大请求和超额图片提前失败；多实例共享限流、模型租约与UTC日配额；旧租约释放不能覆盖新租约。 | `TestClient`、受控时钟、SQLite事务与线程并发；[test_cloud_limits.py](../../tests/test_cloud_limits.py)、[test_pilot.py](../../tests/test_pilot.py)。这不是生产负载或吞吐压测。 |
| 数据库契约 | 按名称和下标取行、SQL参数转换、事务回滚、upsert和时间精度一致；云端缺少持久连接时不得创建临时SQLite代替。 | 离线契约＋显式启用的独立 PostgreSQL schema；[test_database.py](../../tests/test_database.py)。 |
| 历史迁移 | 源库只读快照；重复归档不重复写；篡改和重复键拒绝；失败回滚；恢复凭据仅一次领取且归当前访客；已有云端记录保留。 | 临时源库、失败注入与并发领取；[test_history_migration.py](../../tests/test_history_migration.py)、[test_history_restore_api.py](../../tests/test_history_restore_api.py)。公开日志不含恢复凭据或原客户记录。 |
| 浏览器恢复凭据 | URL片段立即移除；仅在内存中保留到认证领取；失效／过期给通用错误，认证失败不丢失待领取状态。 | 实际客户端脚本＋Node DOM模拟；[test_history_restore_api.py](../../tests/test_history_restore_api.py)。 |
| 访问网关 | 只允许固定客户路由和上游；只转发应用Cookie；拒绝恶意Origin、任意代理和异常体积；不跟随跳转、不泄露异常；响应不缓存。 | Node内置 `node:test`、模拟fetch和本机HTTP适配测试；[gateway.test.mjs](../../deploy/mobile-gateway/gateway.test.mjs)、[server.test.mjs](../../deploy/mobile-gateway/server.test.mjs)。 |
| 云端包与手机连通性 | 部署依赖与本地清单一致；客户资源可加载；域名、页面、Cookie和接口分别检查；Vercel／Sites失败记录与Render手机5G成功分开保留。 | [test_deployment_manifest.py](../../tests/test_deployment_manifest.py)、HTTP冒烟与真实设备观察；[部署说明](../../VERCEL_DEPLOYMENT.md)、[入口说明](../../deploy/mobile-gateway/README.md)。部署READY不保证所有运营商可达或持续可用。 |

本机教学流程另覆盖合成资产、显式引导诊断、报修草稿确认与工单幂等，见 [test_app.py](../../tests/test_app.py)、[test_workflow.py](../../tests/test_workflow.py)、[test_api.py](../../tests/test_api.py)。这些能力不全部暴露在当前客户页，合成资产也不是真实客户设备。

## 默认复现方式

在项目根目录、已有依赖环境中执行：

```bash
env -u TEST_POSTGRES_URL .venv/bin/python tools/validate_dialogue_offline.py
```

运行器复制临时项目，排除 `.env*`、`runtime`、虚拟环境和部署凭据；去除云数据库等环境变量，使用模拟模型及临时数据库，结束后丢弃临时副本。Python socket连接被阻断；界面断言在Node内存替身中运行。这是测试级隔离，不是操作系统级网络沙箱。命令中特别移除 `TEST_POSTGRES_URL`，使真实数据库用例保持跳过。

网关与界面脚本可单独复验：

```bash
node --test tests/pilot_handoff_ui.cjs
cd deploy/mobile-gateway
npm test
```

网关HTTP适配测试使用临时本机端口，不调用线上模型。执行环境需有Python依赖和Node；网关运行版本范围见 [package.json](../../deploy/mobile-gateway/package.json)。

真实PostgreSQL契约测试只在专用测试数据库上执行：先在本地安全配置 `TEST_POSTGRES_URL`，再运行 `.venv/bin/python -m unittest discover -s tests -p test_database.py -v`。测试创建唯一schema，并在结束时删除该测试schema；不要把生产连接、凭据或命令行历史写进公开日志。

真实本地模型复测入口为 [tools/validate_local_model.py](../../tools/validate_local_model.py)，仅允许本机Ollama，但仍会消耗本机资源，并改写对应验证报告。`promptfoo.live.json` 以及其他真实DeepSeek测试会调用已配置服务、可能产生费用；默认复现不执行这些路径。`promptfoo.offline.json` 可接入Promptfoo，自定义provider与外部断言也已由离线运行器直接调用；参考版本及许可见 [UPSTREAM.json](../../evals/dialogue/UPSTREAM.json)。

## 发现错误后的回归流程

1. 将问题改写为不含客户身份信息的最小场景，记录设备范围、前序轮次、实际结果和预期行为。
2. 先区分检索错误、状态丢失、接口归属、生成措辞或资料本身不足；不要直接把每个错误归因于模型大小。
3. 对确定的程序缺陷补断言：检查具体字段、模型实际收到的信息、引用来源或副作用，而不是只判断回答“像不像正确”。
4. 修复后运行受影响用例及离线多轮回归，保留首次失败与修复后结果、代码版本和环境；不通过修改期望来掩盖原缺陷。
5. 只有真实资料或现场专家能够验证的维修结论，另行进入人工评审；模拟回答通过不能把案例升级为已验证知识。

测试数据分别标为合成夹具、厂家资料派生开发题、历史真实服务调用或人工设备观察。未覆盖的现场正确性、完整电气故障树、长期运营商可达性、流式输出、生产负载和正式账号体系，不能从现有结果推导为已完成。
