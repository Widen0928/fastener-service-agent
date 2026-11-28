# 免费手机访问入口

[打开客户咨询演示](https://fastener-mobile-gateway.onrender.com)

2026-11-29：Render Free 服务已上线，部署代码为 `35a76e8`。项目持有人已在手机5G网络打开实际咨询页面；这确认本次页面可达，不代表所有网络持续可用或维修回答准确性验收。15项网关离线测试，以及线上登录、访客隔离、反馈归属、确定性目录查询验证通过，本次未调用模型。

这是固定转发到现有 Vercel 客户应用的 Node.js 服务：**手机 → Render Free → Vercel Hobby → Neon Free PostgreSQL**。Vercel 和 Neon 继续使用。新入口不保存对话、模型 Key、数据库密码或共享测试口令，只转发客户页面及列出的客户 API。

## Render 设置

- Git Provider：GitHub；`Widen0928/fastener-service-agent` 已按项目持有人要求公开，Render GitHub App 仍仅授权此仓库
- Branch：main
- Language：Node
- Root Directory：deploy/mobile-gateway
- Region：Singapore
- Build：npm ci --omit=dev --no-audit --no-fund
- Start：npm start
- Health Check：/healthz
- Instance Type：Free（$0/月）
- Node.js：24.22.1；仅公开版本配置，无需复制原 .env
- Auto Deploy：Off；更新代码后手动部署

仓库根目录 `render.yaml` 显式指定 Free，不创建数据库、付费磁盘或其他付费资源。本次创建过程中未绑定信用卡；项目持有人要求不添加支付方式或付费资源。

免费实例空闲15分钟后休眠，重新打开可能等待约1分钟；每个工作区每月共享750小时免费实例时长。没有支付方式时，流量超额会暂停免费服务，构建额度耗尽会停止当月新构建。免费套餐并非永久或无限量承诺，也不能保证始终秒开。若后续平台要求付款或绑卡，不按本方案继续升级。限制以 [Render 官方说明](https://render.com/docs/free)为准。托管免费不代表 DeepSeek API 调用免费。

## 权限与数据

只允许客户页、相关静态资源及客户 API；不开放管理端、原始PDF或任意目标代理。只转发 equipment_pilot Cookie，不转发其他平台登录凭证。跨站写入先在入口拒绝，再将合法 Origin 固定改为后端地址。JSON上限16KB、图片请求体上限4MB，单图仍由原后端限制为3MB。所有响应禁止缓存。

不同域名不自动共享浏览器 Cookie。原有历史仍保存在 Neon，并按原访客身份隔离；新域名不会自动继承 Vercel 访客身份，也不会把所有旧记录展示给新访客。每日咨询与图片配额仍由同一个后端数据库控制，新增入口不会增加额度。

原 [Vercel 地址](https://fastener-service-agent.vercel.app)仍可在可达网络使用。此前测试手机无法连接该域名，Sites 试验入口又出现平台403拦截；当前推荐上方 Render 链接。

在本目录运行 `npm test` 验证固定目标、Cookie过滤、Origin、大小限制、重定向和HTTP适配。检查不调用模型。

## English

[Open the customer demo](https://fastener-mobile-gateway.onrender.com)

As of November 29, 2026, the Render Free service is live from commit `35a76e8`. The project owner opened the actual consultation page on a phone over 5G. This confirms page access on that network, not continuous availability everywhere or repair-answer accuracy. Fifteen offline gateway tests and live login, isolation, feedback-ownership and deterministic catalogue checks passed without model calls.

The request path is **phone → Render Free gateway → Vercel Hobby backend → Neon Free PostgreSQL**. This zero-dependency Node gateway forwards only the existing Vercel customer application. No model keys, database credentials or shared demo code are copied. The original Vercel and Neon services remain in place.

The GitHub repository is public at the owner's request and connected through the Render GitHub App, still authorized only for this repository. The service uses the settings above: Node, Singapore, Free, the `deploy/mobile-gateway` root directory, and manual deployment with auto-deploy off. The root `render.yaml` explicitly selects a Free web service and creates no datastore or paid disk. No credit card was added during setup; the owner's constraint forbids adding a payment method or paid resource.

Free instances sleep after 15 idle minutes and may take about one minute to wake. A workspace shares 750 free instance hours per month. Without a payment method, bandwidth overage suspends free services and exhausted build minutes stop new builds for the month. Free availability is subject to provider limits and is not promised forever. Stop if a later step requires payment or a card. Free hosting does not make DeepSeek inference free. See [Render free-plan limits](https://render.com/docs/free).

Cookies remain host-only and visitor-scoped. A new hostname does not automatically inherit another domain's identity or history. The upstream service retains authorization, persistence, trial deadlines and shared quotas. The original [Vercel address](https://fastener-service-agent.vercel.app) remains available on networks that can reach it.

References: [Render deploys](https://render.com/docs/deploys), [Node versions](https://render.com/docs/node-version).
