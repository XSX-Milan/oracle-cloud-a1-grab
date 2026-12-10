"""向 ntfy 主题发送抢机通知或日报摘要。"""

import base64
import sys
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "td":
            self.parts.append(" ")
        elif tag == "tr":
            self.parts.append("\n")

    def text(self):
        return "\n".join(line.rstrip() for line in "".join(self.parts).strip().splitlines())


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # 只向配置的主题发送，避免重定向转发令牌或把 GET 成功当成发布成功。
        return None


def _read_setting(base, name):
    try:
        return (Path(base) / name).read_text(encoding="utf-8-sig").strip()
    except FileNotFoundError:
        return ""


def publish_ntfy(base, title, html):
    """返回 (成功与否, 说明)，主题未配置时返回 None。"""
    try:
        url = _read_setting(base, "ntfy_url")
        if not url:
            return None
        parts = urlsplit(url)
        if (parts.scheme not in ("http", "https") or not parts.hostname
                or not parts.path.strip("/") or parts.username is not None
                or parts.query or parts.fragment):
            return False, "ntfy_url 必须是完整的 HTTP(S) 主题地址"
        token = _read_setting(base, "ntfy_token")
    except (OSError, ValueError):
        return False, "无法读取或解析 ntfy 配置"

    parser = _PlainText()
    parser.feed(html)
    parser.close()
    # ntfy 的 Title 请求头支持 RFC 2047，可保留中文和 emoji。
    encoded_title = base64.b64encode(title.encode("utf-8")).decode("ascii")
    headers = {"Title": "=?UTF-8?B?%s?=" % encoded_title,
               "Content-Type": "text/plain; charset=utf-8"}
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        request = Request(url, data=parser.text().encode("utf-8"), headers=headers)
        with build_opener(_NoRedirect()).open(request, timeout=25) as response:
            return True, "HTTP %d" % response.status
    except HTTPError as exc:
        return False, "HTTP %d" % exc.code
    except (OSError, ValueError, HTTPException) as exc:
        return False, "请求失败（%s）" % type(exc).__name__


if __name__ == "__main__":
    result = publish_ntfy(*sys.argv[1:])
    if result is None:
        sys.exit("未配置 ntfy 主题")
    ok, info = result
    print("ntfy 推送%s：%s" % ("成功" if ok else "失败", info))
    sys.exit(0 if ok else 1)
