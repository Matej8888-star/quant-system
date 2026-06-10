[Environment]::SetEnvironmentVariable("DEEPSEEK_API_KEY", "YOUR_API_KEY_HERE", "User")
[Environment]::SetEnvironmentVariable("OPENAI_API_KEY", "YOUR_API_KEY_HERE", "User")
[Environment]::SetEnvironmentVariable("OPENAI_BASE_URL", "https://api.deepseek.com/v1", "User")
Write-Host "环境变量配置完成！请重启终端" -ForegroundColor Green
