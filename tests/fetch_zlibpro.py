import urllib.request, ssl, json

PROXY = "http://127.0.0.1:7897"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

opener = urllib.request.build_opener(
    urllib.request.ProxyHandler({"http": PROXY, "https": PROXY})
)
opener.addheaders = [
    ("User-Agent", UA),
    ("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"),
    ("Accept-Language", "en-US,en;q=0.9,zh-CN;q=0.8"),
]

for url in ["https://zlib.pro/", "https://zlib.pro/domains"]:
    print("=" * 60)
    print(url)
    try:
        with opener.open(url, timeout=25) as r:
            html = r.read(200000).decode("utf-8", "replace")
            print(f"  status={r.status} len={len(html)}")
            print(f"  final={r.url}")
            # 抽取所有域名样式的字符串
            import re
            doms = sorted(set(re.findall(r"\b(?:[a-z0-9][a-z0-9\-]{1,30}\.)+(?:com|net|org|sk|gd|fm|se|is|li|st|to|pro|ru|gs|cc|info|site|online|xyz|me)\b", html.lower())))
            print(f"  抽到 {len(doms)} 个域名样式字符串：")
            for d in doms[:40]:
                print("    ", d)
            # 存一份原始 html
            fn = "tests/.probehome/zlibpro_home.html" if "domains" not in url else "tests/.probehome/zlibpro_domains.html"
            import os
            os.makedirs("tests/.probehome", exist_ok=True)
            open(fn, "w", encoding="utf-8").write(html)
    except Exception as e:
        print(f"  失败: {type(e).__name__}: {str(e)[:200]}")
