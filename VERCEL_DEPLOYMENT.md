# Vercel 客户咨询演示部署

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

未配置反馈邮箱时，维修反馈仅持久保存，不表示已发送邮件或安排维修。云端环境变量通过 Vercel 配置，不要求上传本机 `.env`。

## 部署与验证

先完成持久化适配及离线测试，再由项目负责人部署。首次可先使用 Preview，检查构建日志、运行日志、数据库连接、页面和API，再发布 Production。

验收应覆盖：客户首页与静态资源、型号与购买条件记忆、刷新后的历史恢复、不同访客隔离、试用倒计时、正确/错误口令、资料来源与无依据回答、反馈持久化、图片大小限制，以及管理路径无法访问。HTTP健康检查和离线模拟测试不会验证真实模型质量；真实问答会消耗已配置的模型额度。

## 参考

- [Vercel FastAPI 部署与自定义入口](https://vercel.com/docs/frameworks/backend/fastapi)
- [Python 依赖、版本与函数打包](https://vercel.com/docs/functions/runtimes/python)
- [部署文件排除](https://vercel.com/docs/deployments/vercel-ignore)
- [Marketplace 数据库存储](https://vercel.com/docs/marketplace-storage)
