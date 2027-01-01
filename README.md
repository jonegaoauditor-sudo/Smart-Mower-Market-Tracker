# Smart Mower Market Tracker

基于 Python 和 Gemini API 的智能割草机市场情报监控工具。它定期抓取 RSS 新闻源、按文章 URL 去重保存到 SQLite，并调用 Gemini 对新文章进行中文市场分析。

## 要求

- Python 3.9+
- Gemini API key（仅在发现新文章并需要分析时使用）

无需安装第三方 Python 包。请通过环境变量设置 API key，不要将密钥写入代码或提交到版本库：

```bash
export GEMINI_API_KEY="your-gemini-api-key"
```

## 使用

单次抓取和分析：

```bash
python market_tracker.py
```

每小时重复抓取：

```bash
python market_tracker.py --interval 3600
```

默认抓取有关 robotic/smart/autonomous lawn mower 的 Google News RSS 搜索结果。可重复传入 `--feed` 使用自定义 RSS 源，也可指定数据库、Gemini 模型和每次分析上限：

```bash
python market_tracker.py \
  --feed "https://example.com/news.rss" \
  --db ./data/market.sqlite3 \
  --model gemini-2.5-flash \
  --limit 20
```

也可通过 `GEMINI_MODEL` 环境变量设置默认模型。文章元数据保存在 `articles` 表，分析结果及时间保存在 `analyses` 表。已收录的文章不会重复分析；没有新文章时不调用 Gemini。RSS 源的可用性和 Google News 的覆盖范围会影响收集结果；本工具不保证新闻实时性或市场信息完整性。

运行测试：

```bash
python -m unittest -v
```
