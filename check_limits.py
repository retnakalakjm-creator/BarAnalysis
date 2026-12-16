import requests

KEY = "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"
r = requests.post(
    "https://api.groq.com/openai/v1/chat/completions",
    headers={"Authorization": f"Bearer {KEY}"},
    json={"model": "openai/gpt-oss-120b", "max_tokens": 5,
          "messages": [{"role": "user", "content": "hi"}]},
    timeout=30,
)
print("status:", r.status_code)
for k, v in r.headers.items():
    if "ratelimit" in k.lower():
        print(k, "=", v)