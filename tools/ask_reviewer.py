"""自动复核回路:把问题与现状发给 Gemini, 回复落 reviews/auto/

用法: python ask_reviewer.py <提示词文件> <输出文件> [模型]
密钥: 读 GEMINI_API_KEY 环境变量, 没有则读 ~/.dsh/secrets/gemini-key.txt
代理: 默认 http://127.0.0.1:7890, 可用 PROXY_URL 覆盖
"""
import json
import os
import sys
import urllib.request


def api_key():
    k = os.environ.get("GEMINI_API_KEY", "").strip()
    if k:
        return k
    p = os.path.join(os.path.expanduser("~"), ".dsh", "secrets", "gemini-key.txt")
    with open(p, encoding="utf-8") as f:
        return f.read().strip()


def main():
    prompt_file, out_file = sys.argv[1], sys.argv[2]
    model = sys.argv[3] if len(sys.argv) > 3 else "gemini-2.5-flash"
    with open(prompt_file, encoding="utf-8") as f:
        prompt = f.read()

    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           + model + ":generateContent")
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("x-goog-api-key", api_key())

    proxy = os.environ.get("PROXY_URL", "http://127.0.0.1:7890")
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"https": proxy, "http": proxy}))
    with opener.open(req, timeout=180) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    text = ""
    for cand in data.get("candidates", []):
        for part in cand.get("content", {}).get("parts", []):
            text += part.get("text", "")
    if not text:
        text = json.dumps(data, ensure_ascii=False)[:2000]

    os.makedirs(os.path.dirname(out_file), exist_ok=True)
    with open(out_file, "w", encoding="utf-8") as f:
        f.write(text)
    print("写出", out_file, len(text), "字")


if __name__ == "__main__":
    main()