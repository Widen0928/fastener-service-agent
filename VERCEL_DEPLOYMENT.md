# Vercel 客户咨询演示部署

## 当前部署（2026-11-29）

客户入口：[https://fastener-service-agent.vercel.app](https://fastener-service-agent.vercel.app)。当前使用 Vercel Hobby 与 Vercel Marketplace 集成的 Neon Free PostgreSQL，发布方式为 Vercel CLI；GitHub 推送自动部署尚未配置。云端新数据使用 PostgreSQL 持久保存，不依赖 Mac 在线；本机 SQLite、已有对话和运行数据保留，未自动迁入云端。

首次访客免口令体验3分钟，之后输入作者私下提供的口令；口令不写入公开文档。DeepSeek 的文本与图片请求可能计费，免费托管与数据库额度不包含模型费用。

本项目的云端入口为 `pilot_server:app`。`pyproject.toml` 显式指定该入口，避免框架自动检测到本机管理应用 `server.py`。云端客户页不挂载管理端，不开放资料导入、原始目录 PDF、工单导出或管理 API。

## 运行环境与文件

- `.python-version` 选择 Python 3.12。Vercel 优先从 `pyproject.toml` 安装运行依赖；该清单与本机 `requirements.txt` 同步，并由自动化测试校验一致性。
- `vercel.json` 使用 FastAPI 预设，单次函数最长300秒；这里没有启用付费或大函数规格。
- 知识种子使用已提交的 `data/**/*.json`；客户 HTML、JS、CSS 使用 `static/pilot.*`。保持同源请求及应用的安全响应头。
- `.vercelignore` 与函数排除规则共同阻止上传 `.env*`、本机运行数据库、访客记录、虚拟环境、原始 PDF、开发测试结果及模型权重。
- `.vercel/` 是本机项目连接状态和构建结果，不提交 Git；不把其中的环境变量文件放入部署包。

## 持久化与环境变量

云端必须配置持久化的 PostgreSQL 数据库连接 `DATABASE_URL`。使用 Vercel Marketplace 中选定的免费数据库资源，并核对创建页面的方案与额度。数据库应与函数部署地域尽量接近。

本机原有 SQLite 数据库继续保留。云端首次初始化从仓库知识种子建立资料；不自动上传已有客户对话、反馈、Cookie 凭证或本机运行数据。数据库迁移和试用会话的多实例协调逻辑由应用处理。

在 Vercel 项目环境变量中配置：

| 变量 | 用途 |
| --- | --- |
| `DATABASE_URL` | PostgreSQL 持久化连接；保持机密 |
| `LLM_PROVIDER` | `deepseek` |
| `LLM_BASE_URL` | `https://api.deepseek.com` |
| `LLM_MODEL` | 使用现有已验证的模型配置 |
| `LLM_API_KEY` | 模型 Key；保持机密 |
| `FREE_MODEL_ONLY` | 使用 DeepSeek 时为 `0` |
| `PILOT_ALLOW_PAID_MODEL` | 已授权使用 DeepSeek 时为 `1`；模型费用独立计算 |
| `TEST_ACCESS_CODE` | 演示解锁口令；不写入 README 或 Git |
| `PILOT_TRIAL_ACCESS` | `1` 启用首次访客3分钟体验 |
| `PILOT_PUBLIC_ACCESS` | 采用限时体验时为 `0` |
| `SERVICE_PHONE` | 已核实且允许公开的号码，或明确不可拨打的演示占位 |
| `PILOT_DAILY_ASK_LIMIT` | 云端每日咨询请求上限，默认 `100` |
| `PILOT_DAILY_IMAGE_LIMIT` | 云端每日图片识别请求上限，默认 `20` |

未配置反馈邮箱时，维修反馈仅持久保存，不表示已发送邮件或安排维修。云端环境变量通过 Vercel 配置，不要求上传本机 `.env`。

## 云端请求与资源限制

- 默认每个 UTC 自然日最多100次咨询请求、20次图片识别请求。共享 PostgreSQL 原子计数，清除 Cookie、创建新实例或重新部署不会重置当日总计数。失败请求是否消耗计数取决于其是否已获准进入处理流程；这是请求次数控制，不是 Token 或金额硬上限。
- 云端单张图片上限3MB；本机客户入口保留5MB。云端 multipart 请求也受平台请求体限制。
- 每个访客咨询限流、创建会话限流及模型共享请求槽使用数据库协调；模型租约会过期，防止退出实例永久占用请求槽。当前云端限流窗口与本机内存滑动窗口不同。
- 云端仅部署 `pilot_server:app`。管理端仍仅用于本机，不在公网提供资料导入、原始厂家目录下载、工单导出或管理 API。
- 试用期限由服务器持久化，刷新不会重置。正确口令解锁保留当前访客身份与对话；Cookie 丢失或换浏览器仍可能重新开始体验，不构成正式用户账户或严格防重复领取机制。

## 部署与验证

先完成持久化适配及离线测试，再由项目负责人部署。新版本可先使用 Preview，检查构建日志、运行日志、数据库连接、页面和API，再发布 Production。

验收应覆盖：客户首页与静态资源、型号与购买条件记忆、刷新后的历史恢复、不同访客隔离、试用倒计时、正确/错误口令、资料来源与无依据回答、反馈持久化、图片大小限制，以及管理路径无法访问。HTTP健康检查和离线模拟测试不会验证真实模型质量；真实问答会消耗已配置的模型额度。

最新离线套件执行137项测试（4项 PostgreSQL 集成因未提供连接跳过），其余通过；另以真实 PostgreSQL 运行4项集成测试通过，32组双端离线多轮场景通过。旧对话迁移另通过12项真实 PostgreSQL 隔离检查。实际生产入口另通过49项云端冒烟检查：页面、静态资源和安全响应头，管理路径404，试用刷新不重置与到期401，错误口令401，正确口令解锁后保持访客身份和历史、轮换Cookie，不同访客隔离，以及历史与反馈在 PostgreSQL 中持久保存。检查期间模型调用为0次。这些验证不等于真实模型质量验收；本次未将付费推理接通或模拟测试成绩作为维修正确率证明。

## 已授权的本机旧对话迁移

2026-11-29已将87轮本机旧对话及关联资料（共227条原始记录）归档到同一云数据库，本机原件保留。私人恢复入口 `POST /api/history/restore` 需要有效访客身份和额外的一次性凭证，按原会话、类别和设备恢复为33段独立历史。凭证由本机维护工具生成，不在仓库、环境变量示例或公共网页公开；共享测试口令不提供全局归档访问权。身份期限与操作方式见 [LOCAL_HISTORY_MIGRATION.md](LOCAL_HISTORY_MIGRATION.md)。

## 参考

- [Vercel FastAPI 部署与自定义入口](https://vercel.com/docs/frameworks/backend/fastapi)
- [Python 依赖、版本与函数打包](https://vercel.com/docs/functions/runtimes/python)
- [部署文件排除](https://vercel.com/docs/deployments/vercel-ignore)
- [Marketplace 数据库存储](https://vercel.com/docs/marketplace-storage)
