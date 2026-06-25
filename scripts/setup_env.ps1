# ============================================================
# Stock Monitor 环境变量配置脚本
# 编辑下方 YOUR_* 占位符为你的真实 API Key 后运行
# 注意：此密钥请勿提交到 Git
# ============================================================

[Environment]::SetEnvironmentVariable("DEEPSEEK_API_KEY", "YOUR_DEEPSEEK_API_KEY_HERE", "User")
[Environment]::SetEnvironmentVariable("OPENAI_API_KEY", "YOUR_OPENAI_API_KEY_HERE", "User")
[Environment]::SetEnvironmentVariable("OPENAI_BASE_URL", "https://api.deepseek.com/v1", "User")
Write-Host "环境变量配置完成！请重启终端" -ForegroundColor Green
