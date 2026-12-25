import json
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from tongji_cli.common import QueryUnavailable


ORIGIN = "https://f.yourtj.de"
HOST = "f.yourtj.de"
TIMEOUT = 20
USER_AGENT = "tongji-cli"


class LoginRequired(QueryUnavailable):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _PlainText(HTMLParser):
    _BLOCK_START = {"p", "br", "li", "div", "tr", "blockquote", "pre", "h1", "h2", "h3", "h4", "h5", "h6"}
    _BLOCK_END = {"p", "li", "div", "tr", "blockquote", "pre", "h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self):
        super().__init__()
        self._parts = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in {"script", "style"}:
            self._skip_depth += 1
            return
        if self._skip_depth == 0 and tag in self._BLOCK_START:
            self._parts.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in {"script", "style"}:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth == 0 and tag in self._BLOCK_END:
            self._parts.append("\n")

    def handle_data(self, data):
        if self._skip_depth == 0:
            self._parts.append(data)

    def text(self):
        lines = [line.strip() for line in "".join(self._parts).splitlines()]
        return "\n".join(line for line in lines if line)


def plain_text(value):
    if not value:
        return ""
    parser = _PlainText()
    parser.feed(str(value))
    parser.close()
    return parser.text()


def ensure_same_origin(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != HOST or parsed.port not in {None, 443}:
        raise QueryUnavailable("YourTJ 请求地址超出 f.yourtj.de 同源 HTTPS 范围")
    return url


def endpoint(path, params=None):
    clean = path if path.startswith("/") else "/" + path
    url = ORIGIN + clean
    if params:
        pairs = []
        for key, value in params.items() if isinstance(params, dict) else params:
            if value is None or value == "":
                continue
            if isinstance(value, (list, tuple)):
                for item in value:
                    if item is not None and item != "":
                        pairs.append((key, item))
            elif isinstance(value, bool):
                pairs.append((key, "true" if value else "false"))
            else:
                pairs.append((key, value))
        if pairs:
            url += "?" + urlencode(pairs, doseq=True)
    return ensure_same_origin(url)


def encode_path_segments(raw_path):
    segments = [seg for seg in raw_path.strip("/").split("/") if seg]
    if not segments or any(seg in {".", ".."} for seg in segments):
        raise QueryUnavailable("路径格式无效")
    return "/".join(quote(seg, safe="") for seg in segments)


def absolute_url(path_or_url):
    if not path_or_url:
        return ""
    raw = str(path_or_url).strip()
    if raw.startswith("/"):
        return ORIGIN + raw
    parsed = urlsplit(raw)
    if parsed.scheme in {"https", "http"}:
        return raw
    return urljoin(ORIGIN + "/", raw)


def format_credit(credit_x10):
    if credit_x10 is None:
        return None
    try:
        value = int(credit_x10)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    return round(value / 10, 1)


def format_author(author, *, is_anonymous=False):
    if not isinstance(author, dict):
        return "匿名" if is_anonymous else None
    if author.get("label"):
        return str(author["label"])
    nickname = (author.get("nickname") or "").strip()
    username = (author.get("username") or "").strip()
    if nickname and username and nickname != username:
        return f"{nickname} ({username})"
    if nickname:
        return nickname
    if username:
        return username
    return "匿名" if is_anonymous else None


def _headers_lower(headers):
    if headers is None:
        return {}
    if isinstance(headers, dict):
        return {str(k).lower(): str(v) for k, v in headers.items()}
    return {str(k).lower(): str(v) for k, v in headers.items()}


def _parse_json_bytes(raw):
    try:
        text = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else str(raw)
        return json.loads(text)
    except (UnicodeDecodeError, ValueError):
        return None


def _retry_after_hint(headers, payload=None):
    retry = headers.get("retry-after")
    if not retry and isinstance(payload, dict):
        params = payload.get("params")
        if isinstance(params, dict) and params.get("retryAfterSeconds") is not None:
            retry = str(params["retryAfterSeconds"])
    if retry and str(retry).strip():
        return f"，请在 {str(retry).strip()} 秒后重试"
    return "，请稍后重试"


def _error_code_label(payload):
    if not isinstance(payload, dict):
        return ""
    for key in ("messageCode", "msg", "message", "error"):
        val = payload.get(key)
        if val:
            return str(val)
    if "code" in payload:
        return f"code={payload['code']}"
    return ""


def _check_http_errors(status, headers, payload, *, allow_login_redirect=True):
    if status in {301, 302, 303, 307, 308}:
        location = headers.get("location", "")
        if allow_login_redirect and "/login" in urlsplit(location).path:
            raise LoginRequired("YourTJ 未登录或登录态已失效，请运行 tongji login --site yourtj")
        raise QueryUnavailable(f"YourTJ 返回未预期的跳转（HTTP {status}）")
    if status == 401:
        raise LoginRequired("YourTJ 未登录或登录态已失效，请运行 tongji login --site yourtj")
    if status == 403:
        code = _error_code_label(payload)
        if code == "auth.csrf.rejected":
            raise QueryUnavailable("YourTJ 请求被来源校验拦截（auth.csrf.rejected）")
        if code == "permission.userFrozen":
            raise QueryUnavailable("当前 YourTJ 账号处于冻结状态（permission.userFrozen）")
        suffix = f"（{code}）" if code else ""
        raise QueryUnavailable(f"YourTJ 拒绝访问该资源{suffix}")
    if status in {404, 410}:
        code = _error_code_label(payload)
        suffix = f"（{code}）" if code else ""
        raise QueryUnavailable(f"YourTJ 未找到目标内容或该内容已不可访问{suffix}")
    if status == 429:
        raise QueryUnavailable(f"YourTJ 请求触发限流（HTTP 429）{_retry_after_hint(headers, payload)}")
    if status == 503:
        raise QueryUnavailable(f"YourTJ 服务或搜索索引暂时不可用（HTTP 503）{_retry_after_hint(headers, payload)}")
    if status >= 400:
        code = _error_code_label(payload)
        suffix = f"（{code}）" if code else ""
        raise QueryUnavailable(f"YourTJ 返回 HTTP {status}{suffix}")


def unwrap_forum_envelope(status, headers, raw):
    hdrs = _headers_lower(headers)
    payload = _parse_json_bytes(raw)
    _check_http_errors(status, hdrs, payload)
    if not isinstance(payload, dict) or "code" not in payload:
        raise QueryUnavailable("YourTJ 接口未返回预期的 JSON 封包")
    if payload.get("code") != 0:
        code = _error_code_label(payload)
        if code in {"auth.required", "auth.unauthorized", "auth.token.invalid"}:
            raise LoginRequired("YourTJ 未登录或登录态已失效，请运行 tongji login --site yourtj")
        raise QueryUnavailable(f"YourTJ 接口返回错误（{code or payload.get('code')}）")
    return payload.get("result")


def unwrap_pk_envelope(status, headers, raw):
    hdrs = _headers_lower(headers)
    payload = _parse_json_bytes(raw)
    _check_http_errors(status, hdrs, payload)
    if not isinstance(payload, dict) or "code" not in payload:
        raise QueryUnavailable("YourTJ PK 接口未返回预期的 JSON 封包")
    if payload.get("code") != 0:
        code = _error_code_label(payload)
        raise QueryUnavailable(f"YourTJ PK 接口返回错误（{code or payload.get('code')}）")
    return payload.get("data")


def unwrap_page_payload(status, headers, raw):
    hdrs = _headers_lower(headers)
    payload = _parse_json_bytes(raw)
    _check_http_errors(status, hdrs, payload)
    if not isinstance(payload, dict) or "component" not in payload or "props" not in payload:
        raise QueryUnavailable("YourTJ 页面未返回预期的 PagePayload JSON 结构")
    component = str(payload.get("component") or "")
    props = payload.get("props")
    if component == "error" or (isinstance(props, dict) and props.get("code") in {"404", "403", "500"} and "title" in props and len(props) <= 5):
        title = props.get("title") if isinstance(props, dict) else ""
        code = props.get("code") if isinstance(props, dict) else ""
        msg = props.get("messageCode") if isinstance(props, dict) else ""
        detail = " / ".join(str(x) for x in (code, msg, title) if x)
        raise QueryUnavailable(f"YourTJ 页面不可访问（{detail or 'error'}）")
    if component == "login":
        raise LoginRequired("YourTJ 未登录或登录态已失效，请运行 tongji login --site yourtj")
    return payload


def public_request(method, path, *, params=None, body=None, headers=None):
    url = endpoint(path, params)
    req_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    request = Request(url, data=data, headers=req_headers, method=method)
    opener = build_opener(NoRedirect())
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            final_url = response.geturl()
            ensure_same_origin(final_url)
            return response.status, dict(response.headers.items()), response.read(), final_url
    except HTTPError as error:
        raw = b""
        try:
            raw = error.read()
        finally:
            error.close()
        return error.code, dict(error.headers.items()) if error.headers else {}, raw, url
    except (URLError, TimeoutError, OSError):
        raise QueryUnavailable("未能连接到 YourTJ（f.yourtj.de），请检查网络或稍后重试") from None


def public_api_get(path, params=None):
    url = endpoint(path, params)
    status, headers, raw, _ = public_request("GET", path, params=params)
    return unwrap_forum_envelope(status, headers, raw), url


def public_pk_get(path, params=None):
    url = endpoint(path, params)
    status, headers, raw, _ = public_request("GET", path, params=params)
    return unwrap_pk_envelope(status, headers, raw), url


def public_pk_post(path, body):
    url = endpoint(path)
    status, headers, raw, _ = public_request("POST", path, body=body)
    return unwrap_pk_envelope(status, headers, raw), url


def public_page_json(path, params=None):
    url = endpoint(path, params)
    status, headers, raw, _ = public_request(
        "GET",
        path,
        params=params,
        headers={"X-Goose-Page": "true", "Accept": "application/json"},
    )
    return unwrap_page_payload(status, headers, raw), url


def public_markdown(path):
    url = endpoint(path)
    status, headers, raw, _ = public_request(
        "GET",
        path,
        headers={"Accept": "text/markdown, text/plain;q=0.9"},
    )
    hdrs = _headers_lower(headers)
    payload = _parse_json_bytes(raw) if status >= 400 else None
    _check_http_errors(status, hdrs, payload)
    content_type = hdrs.get("content-type", "").lower()
    if content_type and not any(t in content_type for t in ("text/markdown", "text/plain")):
        raise QueryUnavailable(f"YourTJ Markdown 端点返回非预期内容类型（{content_type}）")
    try:
        return raw.decode("utf-8"), url
    except UnicodeDecodeError:
        raise QueryUnavailable("YourTJ Markdown 内容无法按 UTF-8 解码") from None


def _session_request(context, method, path, *, params=None, body=None, headers=None):
    url = endpoint(path, params)
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    kwargs = {"headers": req_headers, "timeout": TIMEOUT * 1000, "max_redirects": 0}
    if body is not None:
        kwargs["data"] = json.dumps(body, ensure_ascii=False)
        req_headers.setdefault("Content-Type", "application/json")
        req_headers.setdefault("Origin", ORIGIN)
        req_headers.setdefault("Referer", ORIGIN + "/")
    try:
        if method == "GET":
            response = context.request.get(url, **kwargs)
        elif method == "POST":
            response = context.request.post(url, **kwargs)
        else:
            raise QueryUnavailable(f"不支持的请求方法 {method}")
    except Exception as error:
        raise QueryUnavailable("通过浏览器会话请求 YourTJ 失败，请检查网络或稍后重试") from error
    try:
        status = response.status
        resp_headers = dict(response.headers)
        raw = response.body()
        return status, resp_headers, raw, url
    finally:
        response.dispose()


def session_api_get(context, path, params=None):
    status, headers, raw, url = _session_request(context, "GET", path, params=params)
    return unwrap_forum_envelope(status, headers, raw), url


def session_api_post(context, path, body):
    status, headers, raw, url = _session_request(context, "POST", path, body=body)
    return unwrap_forum_envelope(status, headers, raw), url


def session_page_json(context, path, params=None):
    status, headers, raw, url = _session_request(
        context,
        "GET",
        path,
        params=params,
        headers={"X-Goose-Page": "true", "Accept": "application/json"},
    )
    return unwrap_page_payload(status, headers, raw), url
