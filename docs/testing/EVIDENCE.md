# 测试日志与验证记录

简体中文 · [English](EVIDENCE.en.md) · [测试设计](TEST_PLAN.md) · [工程实现](../engineering/IMPLEMENTATION.md)

新增2026-12-04工程检查点对应`ac7dd505beb9d1111c7bc86c8d7063de72f77ccb`；检索与60条生成记录对应此前实现`dadb3ad2e11997e7208a4d4d21a0989d53696bd0`。11月29日及更早的结果保留当时范围和失败记录，不把不同阶段的测试数相加。后续文档提交不代表重新进行了模型质量测试。

## 2026-12-04 评测与工程检查点

本轮补充RAG三方案对比与本地生成抽样，并检查新增业务工具。所有问题为开发编写，未导入客户对话，没有付费模型调用。证据清单与实现文件SHA256见[本轮provenance](artifacts/2026-12-04/provenance.json)，完整方法见[150题中英评测说明](../../evals/rag/README.md)。

| 内容 | 本检查点实际结果 | 记录与限制 |
| --- | --- | --- |
| Python单元与API套件 | 发现204项，199项通过、5项PostgreSQL专用测试跳过 | [离线日志](artifacts/2026-12-04/offline-suite.log)；跳过项不能写成离线通过 |
| 双端多轮回归 | 16场景×2入口，共32组通过 | 同一[离线日志](artifacts/2026-12-04/offline-suite.log)，不把组数加到单元测试数 |
| 网关协议与HTTP适配 | 16项通过 | [网关日志](artifacts/2026-12-04/gateway-suite.log) |
| 真实PostgreSQL契约与工单 | 5项通过 | [独立运行日志](artifacts/2026-12-04/postgres-suite.log)；既有Neon非池化连接、随机独立schema，未覆盖生产记录。此前池化连接不接受测试的search_path设置，改用非池化连接后通过 |
| RAG检索开发评测 | 150题中120道有指定来源、30道资料不足；Recall@5：TF-IDF 0.8167、Vector 0.9167、Hybrid 0.9083 | [逐题JSON](artifacts/2026-12-04/rag-comparison.json)、[自动对比表](artifacts/2026-12-04/rag-comparison.md)；开发来源分组留出，不是独立现场金标或回答准确率 |
| 线上guided模拟流程 | 9项检查通过；Chrome观察到库存、履历、草稿与确认后DEMO工单号 | [合成联调结果](artifacts/2026-12-04/online-smoke.json)、[部署观察](artifacts/2026-12-04/deployment-observations.json)；0模型调用，不向真实商家建单，不代表长期可用性 |
| 上下文消融 | 相同版本的原始短句Recall@5为0.8000，带上下文为0.8167，差异来自2道题 | [原始短句记录](artifacts/2026-12-04/rag-tfidf-raw.json)，不是两个发布版本的线上提升 |
| 本地Qwen真实生成 | 固定20题×3方案，60次实际请求、60条结构化输出；输入52,996／输出8,569 Token | [全部答文](artifacts/2026-12-04/local-rag-answers.json)、[失败分析](artifacts/2026-12-04/answer-review.md)；逐条语义与维修专家复核未完成，结构化输出不等于正确回答 |

实际生成已暴露未校准表格被擅自解释、型号身份混淆、限定条件遗漏和虚构引用等失败。引用存在与措辞命中只是规则代理，不能写成语义忠实度、实际拒答成功率或维修准确率。检索查询缓存已关闭，文档缓存复用，初始化耗时单列；回答耗时受首次加载与共享提示缓存影响。60次本地生成的付费API支出为0，本地硬件与电费未计价。

检索与生成使用`dadb3ad`；204项最终离线日志使用`ac7dd50`，包含随后增加的“拒绝工单不创建草稿”回归。后续新增检查应另记结果或明确替换当前检查点，不按累计测试次数宣传。离线套件已包含RAG和业务工具测试，独立PostgreSQL运行与历史结果不重复相加。

独立PostgreSQL复现要求先安全设置既有数据库环境变量，再使用直连URL。Neon池化URL不支持测试为随机独立schema设置的`search_path`启动参数；首试池化的失败不当作成功结果，也不公开包含主机地址的原始失败trace。

```bash
TEST_POSTGRES_URL="$DATABASE_URL_UNPOOLED" .venv/bin/python -m unittest tests.test_database.PostgresContractTests tests.test_business_tools.BusinessPostgresTests -v
```

## 2026-11-29 实际复验

2026年11月29日北京时间重新执行离线运行器、网关套件和界面组件，保存控制台输出。原始记录在本机保留，公开日志仅规范化本机路径。环境为Python 3.14.7、Node v24.14.0；云端Python 3.12的部署验收另记。本次没有新增付费模型调用。

| 内容 | 结果 | 日志 |
| --- | --- | --- |
| Python单元与API套件 | 发现151项，147项通过，4项独立PostgreSQL测试跳过 | [控制台输出](artifacts/2026-11-29/offline-suite.log) |
| 双端多轮回归 | 16个场景×2个入口，32组通过 | [逐场景断言与环境](artifacts/2026-11-29/execution.json) |
| 网关协议与HTTP适配 | 15项通过 | [网关日志](artifacts/2026-11-29/gateway-suite.log) |
| 人工联系窗口脚本 | 5项组件检查通过 | [组件日志](artifacts/2026-11-29/handoff-ui.log) |

5项界面检查通过一项Python包装测试执行，已在151项内，不能重复相加。离线模拟调用不是真实模型请求。控制台的依赖弃用提示原样保留，不改写成无警告通过。

## 历史回归与失败基线

| 记录 | 结果与工程意义 | 限制 |
| --- | --- | --- |
| [初始多轮基线](artifacts/historical/baseline.offline.json) | 14个场景中13通过、1失败：换台后模型输入仍混入旧购买问题，形成后续隔离回归依据 | 日期和commit未内嵌记录；失败仍保留 |
| [历史双端离线评测](artifacts/historical/promptfoo.offline.json) | 2026-11-28 13:57北京时间，28/28组通过 | 当时为14场景×2入口，与当前32组分开 |
| [历史真实服务评测](artifacts/historical/promptfoo.live.json) | 2026-11-28 13:58北京时间，4/4组通过，实际调用13次，Token总量8,918 | 4个provider场景请求不等于4次模型调用；合成对话联调不是维修评测 |

公开副本保留场景结果、合成问题、HTTP状态、路由、预期字段与调用次数；省略绝对路径、请求标识、完整模型输入和生成回答。原始评测文件保留在本机；转换及校验值见[清单](artifacts/manifest.json)。

## 资料检索与生成实验

以下原始JSON此前已随源码保存。多数未记录运行日期和commit，不使用文件修改时间冒充执行时间。

| 原始记录 | 实际内容 | 解读边界 |
| --- | --- | --- |
| [早期教学基线](../../evaluation_report.json) | 20个合成故障码／无答案检查，20/20 | 早期水泵教学代码，不是冲床客户评测 |
| [知识检索开发集](../../knowledge_eval_report.json) | 138道派生问法，Top-3命中121道 | 不是独立泛化准确率 |
| [参考摘要检索](../../research_validation.json) | 8个自编问题Top-5检索，8/8 | 30条摘要、10组来源的局部检查 |
| [检索缓存性能](../../retrieval_performance.json) | 本机30题，重建中位2.09ms、缓存0.41ms | 仅检索部分，不是完整回答或并发延迟 |
| [本地模型冒烟](../../local_model_validation.json) | 3次RAG、工具和空证据检查 | 少量样例，不是质量基准 |
| [本地回答失败观察](../../answer_quality_validation.json) | 4个合成实验，出现计数和量规概念错误 | 保留失败，不标为回答质量通过 |
| [早期云模型实验](../../deepseek_validation.json) | 3个合成例子，首次计数说15却列14 | 后续由结构化目录直接计算；首次错误仍保留 |
| [追问与来源回归](../../deepseek_interaction_validation.json) | 三轮补充、14系列查询及公众号索引，共5步 | 区分生成步骤与确定性查询 |
| [历史HTTPS联调](../../deepseek_live_validation.json) | 2轮合成对话，实际服务调用，Token合计2,681 | 不是真实客户案例 |
| [合成铭牌识别](../../vision_validation.json) | 英文合成铭牌LFU-80，单条1.13秒 | 不代表现场图片准确率 |
| [历史公网联调](../../pilot_validation.json) | 15项接口、引用、反馈及隔离检查通过 | 当时手机与视觉未验收，保留当时状态 |

## 数据与上线观察

- [部署与人工提示摘要](artifacts/2026-11-29/deployment-observations.json)分别记录Vercel默认域名手机连接失败、Sites平台403和Render手机5G页面通过。桌面可访问和部署READY不等于手机验收。
- 真实网关链路检查过客户页、静态资源、访客建立、确定性接线分支、型号续接、历史归属、越权反馈及跨站拒绝。真实浏览器另检查390×844弹窗、叉号关闭与输入框焦点。摘要是当时操作记录，不是持续监控日志。
- [迁移说明](../../LOCAL_HISTORY_MIGRATION.md)记录只读快照、重复导入、一次领取与归属方法；此前实库检查与本轮跳过项分开，不公开真实对话归档和领取凭据。
- [本地请求日志汇总](artifacts/historical/local-pilot-access-summary.json)只保留已存日志行数和HTTP状态计数，不作为云端错误率、用户量或可用性统计。

## 公开与复现边界

[证据清单](artifacts/manifest.json)记录来源哈希、公开副本和处理方法。应用日志中的访问地址、访客标识等不公开；`.env`、口令、Cookie、数据库、恢复token、客户原始记录和个人简历均排除。原文件不删除、不覆盖。

复现命令与断言源码见[测试设计](TEST_PLAN.md)和[RAG评测说明](../../evals/rag/README.md)。这些结果不验证现场维修正确率、长期网络稳定性、生产负载或完整电气故障树。新增维修资料、表格校准与独立专家复核仍需后续维护。
