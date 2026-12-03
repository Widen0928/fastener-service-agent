# 模拟售后业务流程

[中文](#流程与测试) · [English](#english)

规则引导业务流程与用户确认接口已完成线上网页验收，见[验证记录](../testing/EVIDENCE.md)。默认模型模式仍保留下述工具选择局限。

## 流程与测试

默认模式由已配置的模型选择3个白名单工具：

| 需求 | 工具 | 结果 |
| --- | --- | --- |
| 查询零件和库存 | `lookup_parts_stock` | 返回明确型号的模拟库存，不承诺实机适配，不锁定或扣减库存。 |
| 查询设备履历 | `lookup_device_history` | 返回虚构 `DEMO-` 设备及历史记录，不是真实客户案例。 |
| 准备报修信息 | `prepare_service_ticket` | 保存当前设备的模拟工单草稿，等待用户确认。 |

模型只负责选择工具及参数，访客、对话和设备上下文由服务端提供。缺参要求补充，超时返回失败；不会凭模型记忆生成库存或维修记录。

```mermaid
flowchart LR
    Q[客户业务请求] --> S[模型选工具 / 显式规则演示]
    S --> V[验证参数和当前设备]
    V --> R[读取模拟库存 / 履历]
    V --> D[保存待确认草稿]
    D --> U[用户核对并点击确认]
    U --> C[校验归属 / 上下文 / 状态]
    C --> T[保存唯一模拟工单]
```

### 两种测试模式

- **默认模型模式**：从普通咨询入口提问，由配置的模型选择工具。可能使用 DeepSeek 额度；需要单独评价真实工具选择质量。
- **规则引导模式**：[打开流程测试入口](https://fastener-mobile-gateway.onrender.com/?business_demo=1)。业务请求以确定规则选工具，不调用模型；这验证应用流程，不作为模型自主选工具的成功案例。普通咨询及图片识别仍可能调用模型，访问期限与请求额度仍适用。

当前规则引导模式已通过线上流程验证，可依次发送：

1. `LFU-80的润滑滤芯有库存吗？`
2. `查询LFU-80设备DEMO-LFU80-01的维修历史。`
3. `给LFU-80准备工单，故障：面板出现润滑提示。`
4. 核对草稿，点击“确认创建模拟工单”，查看模拟工单编号。

以上零件、设备和记录均来自 [demo_service_business.json](../../data/demo_service_business.json)。模拟工单只保存到项目数据库，不联系商家、不派单、不安排维修。`?business_demo=1` 不是取消登录、限流或付费推理保护的开关。

### 写入保护

- **用户确认**：工具定义不包含确认或创建接口；单纯说“确认”不能让模型代替点击按钮。
- **归属与对话**：草稿和工单校验服务端访客身份及 `thread`，相同 Wi-Fi 不合并记录。
- **设备切换**：上下文令牌随设备／对话变化；旧草稿卡禁用，后端也拒绝过期上下文。
- **重复操作**：请求摘要与唯一约束保证幂等，同一草稿重复确认返回原工单。
- **失败处理**：缺参、无匹配记录、超时与状态冲突分别返回明确结果，不伪造业务数据。

复现业务自动化检查：

```bash
.venv/bin/python tools/validate_business_workflow.py
.venv/bin/python -m unittest discover -s tests -p 'test_business*.py' -q
```

规则引导的完整流程已有15项检查通过，用户确认接口也单独验证。另做3题真实本地 Ollama 业务试测：库存与履历2题选对工具，工单草稿1题未选工具；应用返回 `no_tool_selected`，没有创建工单。这个小样本暴露了模型选择的局限，不能宣称三个工具已稳定可靠。模拟数据和协议检查也不代表真实商家系统已接通。

[规则重放与本地模型试测记录](../testing/artifacts/2026-12-04/business-workflow.json)保留复现命令与失败项。默认重放使用临时 SQLite、零模型调用；显式添加 `--local-model` 才运行本地模型试测，该试测因保留工单选工具失败而退出1，不应改写为全部通过。

## English

The hosted rule-guided workflow and explicit user-confirmation interface have passed browser acceptance; see [deployment evidence](../testing/EVIDENCE.en.md). Default model mode retains the tool-selection limitation described below.

The default business mode lets the configured model select three allowlisted tools: `lookup_parts_stock`, `lookup_device_history` and `prepare_service_ticket`. Stock, equipment and repair history are explicitly simulated. The model supplies arguments; the server supplies verified visitor, conversation and equipment context. Missing parameters and timeouts return explicit failures instead of invented records.

Read operations do not reserve or decrement stock. Preparing a ticket saves a draft, not a confirmed work order. The user must review the card and press **Confirm simulated ticket**. The separate endpoint checks ownership, conversation, current context and draft state before saving a unique simulated ticket. Repeat confirmations reuse the same record. Switching equipment invalidates old drafts on both the interface and the server.

Two modes are available in the code:

- **Default model mode:** ordinary business questions use the configured model to select tools and may consume DeepSeek quota. Real tool-selection quality requires its own evaluation.
- **Explicit rule-guided mode:** [business workflow entry](https://fastener-mobile-gateway.onrender.com/?business_demo=1). The specified business requests use deterministic tool selection without model calls. This validates the application flow, not model autonomy. Ordinary consultation and image recognition may still call a model; visitor access, trial deadlines and request limits remain in place.

Use the Chinese prompts above in the verified rule-guided workflow to query LFU-80 filter stock, inspect `DEMO-LFU80-01`, prepare a draft and confirm it. The fixtures are in [demo_service_business.json](../../data/demo_service_business.json). No merchant is contacted, no visit is arranged and no stock is changed.

Automated checks cover missing parameters, timeouts, duplicate submissions, user confirmation, device switches and visitor/thread isolation. Run the command above for the business test suite. The complete rule-guided flow passed 15 checks, and the user-confirmation API was checked separately. In three real local Ollama trials, stock and history requests selected the correct tools, while the ticket-draft request selected none. The application returned `no_tool_selected` without creating a ticket. This small sample exposes a selection limitation; all three tools must not be described as reliably model-driven. Mocked protocols and rule-guided checks also do not establish integration with a manufacturer's live systems.

The [replay and local-model record](../testing/artifacts/2026-12-04/business-workflow.json) preserves commands and failures. The default replay uses temporary SQLite and makes no model calls. Explicit `--local-model` runs the local model trials; the observed ticket-selection failure makes that trial exit with status 1, so it must not be reported as fully passing.
