# 免费备用访问入口

这是固定转发到现有 Vercel 客户应用的 Node.js 服务，Neon 数据库继续由原后端使用。新入口不保存对话、模型 Key、数据库密码或共享测试口令，只转发客户页面及列出的客户 API。

配置已在仓库根目录 render.yaml 中显式指定 Free，不创建数据库或付费磁盘。该文件是部署准备，不表示服务已经上线或国内手机已经验收通过。

## Render 设置

- Public Git Repository：https://github.com/Widen0928/fastener-service-agent
- Language：Node
- Root Directory：deploy/mobile-gateway
- Region：Singapore（以创建界面可选免费地域为准）
- Build：npm ci --omit=dev --no-audit --no-fund
- Start：npm start
- Health Check：/healthz
- Instance Type：Free
- Node.js：24.22.1；只有公开配置，无需复制原 .env
- Auto Deploy：Off；公共仓库 URL 模式使用手动部署，不要求额外安装 GitHub App

免费实例空闲15分钟后休眠，重新打开可能等待约1分钟；额度与限制以 Render 当前页面为准。界面如要求付款、升级或绑定支付方式，应停止并重新评估。新入口仍需手机实际访问验证。

## 权限与数据

只允许客户页、相关静态资源及客户 API；不开放管理端、原始PDF或任意目标代理。只转发 equipment_pilot Cookie，不转发其他平台登录凭证。跨站写入先在入口拒绝，再将合法 Origin 固定改为后端地址。JSON上限16KB、图片请求体上限4MB，单图仍由原后端限制为3MB。所有响应禁止缓存。

不同域名不自动共享浏览器 Cookie。原有历史仍保存在 Neon，并按原访客身份隔离；新域名不会把所有旧记录展示给新访客。每日咨询与图片配额仍由同一个后端数据库控制，新增入口不会增加额度。

在本目录运行 npm test 验证固定目标、Cookie过滤、Origin、大小限制、重定向和HTTP适配。检查不调用模型。

## English

This zero-dependency Node gateway forwards only the existing Vercel customer application. No model keys, database credentials or shared demo code are copied. The original Vercel and Neon services remain in place.

The root render.yaml explicitly selects a Free web service and no datastore. It is a deployment proposal, not proof of publication or mobile reachability. The free instance can sleep after 15 minutes and take about one minute to wake. Stop if account setup requires a payment method or upgrade.

Cookies remain host-only and visitor-scoped. A new hostname does not automatically inherit another domain's history. The upstream service retains authorization, persistence, trial deadlines and shared quotas.

References: https://render.com/docs/free , https://render.com/docs/deploys , https://render.com/docs/node-version
