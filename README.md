# Job AutoPilot (简历驱动的岗位匹配与半自动投递)

这个项目实现了你描述的流程：
1. 读取简历 + 证书（毕业证、实习证明等文本内容）。
2. 通过用户提供的大模型 API Key 分析岗位关键词。
3. 自动搜索匹配岗位链接。
4. 自动生成 Cover Letter / Anschreiben。
5. 按配置自动填写网申表单、上传简历与证书（支持 `dry-run` 先演练）。

> ⚠️ 建议先使用 `--dry-run`，并确认目标网站允许自动化提交；不同网站的条款与反爬策略不同。

## 安装

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

## 配置

```bash
cp .env.example .env
cp config/application_targets.example.yaml config/application_targets.yaml
```

编辑 `.env`：
- `LLM_API_KEY`：你的模型 API key
- `LLM_BASE_URL`：兼容 OpenAI 接口的地址
- `LLM_MODEL`：模型名
- 申请人基础信息（姓名/邮箱/电话等）

编辑 `config/application_targets.yaml`：
- 每个目标页面都要填写 CSS selector（输入框/上传框/提交按钮）

## 运行

```bash
python src/job_autopilot.py \
  --resume ./data/resume.pdf \
  --cert ./data/degree.pdf ./data/internship.pdf \
  --targets config/application_targets.yaml \
  --language de \
  --dry-run
```

去掉 `--dry-run` 后，会在找到 submit selector 时尝试真正提交。

## 说明

- 文档解析：PDF / DOCX / TXT。
- 职位搜索：当前默认 DuckDuckGo HTML 结果抓取，可按需接入官方招聘 API。
- 自动投递：基于 Playwright，需要你针对各网站维护 selector。

