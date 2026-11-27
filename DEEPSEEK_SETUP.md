# 切换到你的DeepSeek官方API

双击 configure-deepseek.command，在本机终端粘贴API Key（不显示输入）。不要把Key发到聊天、网页或GitHub。脚本仅通过官方 /models 接口验证认证和模型可用性，不发送聊天请求；认证失败不修改配置。

成功后写入未跟踪的.env：LLM_PROVIDER=deepseek、LLM_BASE_URL=https://api.deepseek.com、LLM_MODEL=deepseek-flash、FREE_MODEL_ONLY=0、PILOT_ALLOW_PAID_MODEL=1。原Ollama配置首次保留在未跟踪的.env.local-backup。客户的提问和检索片段会发送到DeepSeek官方服务，费用由你的API账户承担。

运行中的进程不会因为修改.env而自动切换：先双击stop-test.command，重启本机管理服务，再双击start-test.command，取得新的测试链接。口令仍保留。不要再运行start-free.command来启动DeepSeek，因为它会强制本地免费模式。

管理端启动命令：
```bash
source .venv/bin/activate
python -m uvicorn server:app --host 127.0.0.1 --port 8000
```
如果8000已占用，先关闭原管理服务窗口，不要重复启动。之后可运行 tools/validate_local_model.py 的本地模型专用测试以外的自选问题测试；该脚本只允许本地Ollama，不用于验证云API。

客户端只允许显式授权的官方DeepSeek地址，浏览器不能传入模型服务地址或Key。原来的登录、6次/分钟和单请求槽保持，但这些并非账户预算上限；请自行在供应商后台查看消费。

目前状态：用户已通过本机隐藏输入完成Key配置与认证；已验证真实DeepSeek推理与外网客户端调用。未查询账户余额。此前本地模型的质量实验暴露错误，不能作为DeepSeek效果保证。

回到本地模式：停止客户测试，恢复.env.local-backup为.env，运行start-free.command，再启动客户测试。不要把任何.env或运行记录上传GitHub。

官方文档：https://api-docs.deepseek.com/ 。模型与计费以官方当前文档和你的账户为准。
