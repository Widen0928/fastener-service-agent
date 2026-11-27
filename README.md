# 永年紧固件设备售后助手

简体中文 | [English](README.en.md)

冷镦、搓丝、螺母攻丝、数控车床、冲床。Python + FastAPI + SQLite + scikit-learn。
5 类、46 个主题：19 条公开摘要与 27 条通用待核验知识；20 个合成资产，138 道开发练习问法。

## 运行
macOS 双击 start.command，或在本目录执行：
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn server:app --host 127.0.0.1 --port 8000
```
打开 http://127.0.0.1:8000 ，接口文档在 /docs。Ctrl+C 停止。
管理端没有登录系统，只绑定本机。客户测试使用独立口令登录；SQLite 数据位于 runtime/service.db。

## 演示
1. 选择冷镦专题，咨询“爆头怎么查”；核对知识性质和来源。
2. 选择一个现象开始诊断，补充机型/材料及发生工况。
3. 逐步反馈，测试已解决、仍未解决和转人工分支。
4. 刷新页面，点击恢复最近诊断。最后下载摘要，或带入报修申请。
5. 确认后创建工单，可更新状态和导出 CSV。
6. 切换螺母攻丝、数控车床、冲床，使用 QUESTION_BANK.md 中问题检查边界。

## 配置真实模型
复制 .env.example 为 .env，在本机编辑 LLM_API_KEY、LLM_BASE_URL、LLM_MODEL，重启服务。接口需兼容 Chat Completions 和工具调用。
离线模式是词法检索摘录与规则流程；模型模式才由模型读取资料或调用工具并生成回答。云服务通常需要 Key，本地 Ollama 不需要付费 Key。
模型模式会发送最近6轮对话、检索片段及相关演示资产到所配置服务。不要把 .env 或真实客户资料提交 GitHub。
本机 Ollama 已完成真实 RAG 和 Agent 工具调用冒烟测试；这不等于回答质量验收，不能宣称生产级智能或全部故障覆盖。

## 知识与资料导入
TXT/MD 使用 UTF-8；PDF 必须能提取文字，最大5MB/100页，不支持 OCR。
每600字符分块，步长450，保留来源页码；同类别同文件名重传替换旧片段。
新增自有资料时填写独立机型类别代码，避免把型号专属参数放进全类别通用知识。
修改内置数据后要升级 knowledge.py 的种子版本并重启；不会静默覆盖现场上传文档。

## 验证
```bash
python -m unittest discover -s tests -q
python evaluate_knowledge.py
```
知识检索结果在 knowledge_eval_report.json；这是开发集，不是独立测试，更不是维修正确率。
app.py 和 evaluate.py 是早期水泵命令行教学基线，独立保留，与当前工业演示分开。

## 文档
- AGENT_GUIDE.md：Agent 机制、业务流程、边界和学习目标。
- SOURCES.md：逐条来源及可信度。
- QUESTION_BANK.md：138 个问法和额外测试建议。
- GITHUB_REFERENCE.md：LangGraph / HelpPilot 参考文件和许可。

## Docker（可选，未实机验证）
`docker compose up --build`。通过 runtime 挂载保留数据。requirements-lock.txt 是当前 macOS Python 环境快照，跨平台安装优先用 requirements.txt。

## 当前边界
不是所有故障的完备知识库。无真实徕富设备机型手册、现场维修案例或机床控制接入。
型号不明时不能套用 Haas 报警。通用知识不能输出确定故障诊断或编造模具间隙、压力、冲程、转速。
没有语义 embedding、重排或模型审查器。由你后续的独立现场测试决定哪些知识可以升级为已验证案例。

## 新增：徕富完整产品目录
已导入29页扫描目录和51,149字符OCR；14个系列名称对照原页核对。保留原文件、页码、行坐标、识别置信度和导入报告。详见 LAIFU_IMPORT.md。产品参数OCR未逐字校对，不作为维修手册。

## 测试与目录筛选更新
侧栏可按14个冲床系列和关键词筛选OCR候选页，结果可打开原PDF。系列识别来自OCR文字匹配，需核对原页，不保证无漏检。
每次咨询保留问题、回答和引用；可标记有帮助/回答有误/资料不足，填写备注并导出测试反馈JSON。同一回答的再次反馈更新原记录，不自动把未核验纠正写进知识库。
反馈只保存在本机SQLite，导出前注意检查是否含真实客户信息。

## 官网、术语及双模型部署更新
新增7条官网摘要和15条编辑术语，详见OFFICIAL_UPDATE.md。云API/本地Ollama配置与跨电脑启动见MODEL_DEPLOYMENT.md。普通文本模型可选“模型RAG”，工具模型可选“Agent”。Windows启动脚本已提供但未在Windows实机验证。

## 聊天界面更新
采用消息气泡、固定区域输入框、等待状态和逐条来源/反馈。快捷问题点击即发送；Enter发送、Shift+Enter换行。刷新恢复最近6轮消息及引用、反馈入口、处理过程和待确认报修草稿；升级前的旧记录仅恢复文本。
增加透明关键词分流，并给Agent新增诊断主题列表、诊断指引和当前设备工单状态查询工具。规则分流不等于模型推理；已完成本机工具选择冒烟测试，更多场景仍需独立验证。
客户测试端与本机管理端已分离，外网只分享客户测试端；正式客户服务仍需进一步验证。

## 免费本地模型启动
安装 [Ollama](https://ollama.com)，安装上述 Python 依赖后，将 `.env.free.example` 复制为 `.env`，执行：
```bash
python start_free.py
```
macOS 也可双击 `start-free.command`。首次下载 `qwen3:4b` 约2.5GB，权重不在仓库中。启动器限定本地 Ollama 并关闭云调用；不产生模型 API 费用，硬件、电费和网络仍有成本。启动时基于原始权重创建 `fastener-qwen3:4b` 对话模板变体；本地最终答复另外使用JSON Schema约束，避免把冗长中间内容显示给客户。这是模板适配，不是微调。模拟测试不能代替模型质量验证。

当前已有72项自动化测试通过，覆盖程序行为和模拟模型协议，不代表现场维修正确率。Docker 与 Windows 脚本尚未实机验证。

## 客户访问与资料边界
管理端8000仍仅绑定 `127.0.0.1`。新增客户专用8001端口，通过Cloudflare临时HTTPS入口进行邀请测试，带口令、独立会话、限流与单模型请求槽；不是正式多用户账户体系或稳定托管。你的Mac需要保持运行和联网。
源码不包含本机配置、密钥、客户运行记录或模型权重。第三方摘录保留原许可；厂家目录及资料不被声明为本项目原创代码或重新授权。

## 本轮优化与真实联调
- 参考 AnythingLLM 的结构化会话存储：恢复消息时保留引用与运行ID，不重新生成答案。
- 参考 RAGFlow 的引用与空检索设计：侧栏“测试知识库检索”可独立检查命中片段，不调用模型或写入工单。
- 检索索引按内容指纹复用，最多缓存12个；导入或替换资料后自动使用新索引。30道本机开发题的中位检索耗时从每次重建约2.09ms降至缓存约0.41ms，只代表该小样本，不包含模型延迟。
- 普通工业故障追问也能沿用最近具体问题；Agent 历史同样限制上下文预算。
- Agent直接读取诊断指引也保留来源卡片，不再只有工具日志。
- 本地真实模型记录见 [local_model_validation.json](local_model_validation.json)，复测命令：`python tools/validate_local_model.py`。模型首次加载和多轮工具调用仍较慢，不能把检索耗时当作整段回答耗时。
- [本轮说明与验证](OPTIMIZATION.md)；[高星项目具体参考文件](GITHUB_REFERENCE.md)。

## 邀请家人和工厂同事测试
先启动免费本地模型，再运行 `python start_pilot.py --share` 或双击 `start-test.command`。自动生成的临时地址与口令保存在未跟踪的 `runtime/test-access.txt`，停止用 `stop-test.command`。不要把口令或实时客户记录提交GitHub。Cloudflare官方客户端需另行安装。
客户页仅提供类别选择、RAG咨询、引用、历史与反馈；不挂载管理应用，不开放资料导入、工单、导出或厂家原始PDF下载。不同登录会话隔离，反馈校验回答归属。每会话每分钟最多6次提问，本机客户模型请求一次只处理1个。
Mac管理页可导出所有客户测试问题、回答、来源及反馈（包括尚未评价的问题）。详见 [测试流程和停止方式](PILOT_TEST_GUIDE.md)。
外网合成联调记录见 [pilot_validation.json](pilot_validation.json)：HTTPS登录、真实本地推理、引用恢复、反馈、会话隔离已验证；本轮浏览器工具超时，界面视觉未验收，真实手机运营商连通性待测试者确认。记录中的联调用例不计作真实客户验证。

## DeepSeek官方API与知识扩展
可用本机 `configure-deepseek.command` 安全填写Key并授权客户测试使用官方付费API；此功能不再要求全程免费。见 [接入步骤及当前未验证范围](DEEPSEEK_SETUP.md)。用户已在本机填写Key并通过官方认证，已完成真实调用和外网切换；Key没有进入仓库。
已修复LFU标准配置检索误取同页曲线片段的问题，增加对照原页的配置条目。长回答改用完整正文而非固定三行；但本地4B实验仍有错误，见answer_quality_validation.json，不作为质量通过证明。DeepSeek复测记录已保留，系列计数等确定事实由结构化数据核对，不能把接通模型当作准确率验收。
[用DeepSeek/ChatGPT整理资料和专家案例](KNOWLEDGE_EXPANSION.md)：原文提取、人工核验、正式导入分开；未接自动联网搜索，不会把模型猜测自动变成正式知识。

## 当前实际运行与售后视频
客户测试已切换DeepSeek官方API，页面登录后显示DeepSeek。65项程序测试通过；实际外网生成与连续追问验证见 [deepseek_live_validation.json](deepseek_live_validation.json)。
官方售后专辑17篇已作为“正文未读取的官方索引”入库，页面提供直接可点击教程入口；没有声称已转写视频。另新增3条有来源且限制适用范围的维护/刀具资料摘要。完整状态见 [OFFICIAL_SERVICE_IMPORT.md](OFFICIAL_SERVICE_IMPORT.md)。

## 徕富专用客户页与图片识别
客户设备类别目录已移除，范围收敛到徕富冲床。助手根据描述/已确认图片文字初步分流，型号不明时追问。资料不足的故障问题自动请求DeepSeek通用分析，并标为“未获厂家资料验证”，无需客户点额外按钮。
支持JPG/PNG/WebP铭牌和报警图片（5MB内），先识别文字、客户修改确认，再用于RAG；原图不保存在本机数据库。已完成官方视觉API合成铭牌测试，不能当成真实现场识别准确率。72项程序测试通过，见 [功能、数据流及边界](LAIFU_PILOT_FEATURES.md)。

当前按用户要求暂停：客户外网隧道和本机管理服务已停止；配置、知识库、图片识别记录及测试数据保留。下一次启动客户测试会生成新链接。公众号文章文字正文仍未取得，官方链接保持可追溯。
