from datetime import datetime
from pathlib import Path
from google import genai
from google.genai import types

# 1. 初始化客户端
# SDK 会自动从环境变量 GEMINI_API_KEY 中读取密钥
client = genai.Client()

# 2. 准备请求配置 (可选)
config = types.GenerateContentConfig(
    temperature=0.7,
    system_instruction="你是一个专业的商业数据分析师。"
)

# 3. 调用模型
try:
    response = client.models.generate_content(
        model='gemini-3.5-flash-lite',
        contents='请简述智能割草机市场的核心增长驱动力。',
        config=config,
    )

    # 4. 输出结果并保存 Markdown
    report_text = response.text or ""
    print("AI 响应内容:")
    print(report_text)

    now = datetime.now()
    output_dir = Path(__file__).resolve().parent
    filename = f"割草机分析报告_{now.strftime('%Y%m%d_%H%M%S')}.md"
    report_path = output_dir / filename

    md_content = f"""# 智能割草机市场分析报告

- 生成时间：{now.strftime('%Y-%m-%d %H:%M:%S')}
- 模型：`gemini-3.5-flash-lite`

{report_text}
"""

    report_path.write_text(md_content, encoding="utf-8")
    print(f"已保存至：{report_path}")

except Exception as e:
    print(f"调用发生错误: {e}")