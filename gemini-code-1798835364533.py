import os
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

    # 4. 输出结果
    print("AI 响应内容:")
    print(response.text)

except Exception as e:
    print(f"调用发生错误: {e}")