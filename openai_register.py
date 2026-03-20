#!/usr/bin/env python3
"""
OpenAI ChatGPT 批量注册脚本
使用 Cloudflare Emailess 接收验证码
"""

import json
import re
import sys
import time
import string
import secrets
import hashlib
import base64
import argparse
from datetime import datetime
from urllib.parse import urlencode
from dataclasses import dataclass
from typing import Any, Dict, Optional

import urllib.parse
import urllib.request
import urllib.error

from curl_cffi import requests


# ==========================================
# 配置
# ==========================================

# 你的 Emailess API 地址和域名
EMAILLESS_API = "https://textgenie-api.rwecholili.workers.dev"
EMAILLESS_DOMAIN = "textgenie.chat"


# ==========================================
# Emailess API
# ==========================================

# 常见的英文名
FIRST_NAMES = [
    "james", "john", "robert", "michael", "david", "william", "richard", "joseph",
    "thomas", "charles", "daniel", "matthew", "anthony", "mark", "donald", "steven",
    "paul", "andrew", "joshua", "kenneth", "kevin", "brian", "george", "timothy",
    "mary", "patricia", "jennifer", "linda", "elizabeth", "barbara", "susan", "jessica",
    "sarah", "karen", "lisa", "nancy", "betty", "margaret", "sandra", "ashley",
    "emma", "olivia", "ava", "sophia", "isabella", "mia", "charlotte", "amelia",
    "harper", "evelyn", "noah", "liam", "mason", "jacob", "lucas", "ethan",
    "oliver", "aiden", "elijah", "logan", "alexander", "sebastian", "jackson", "henry"
]

# 常见的姓氏
LAST_NAMES = [
    "smith", "johnson", "williams", "brown", "jones", "garcia", "miller", "davis",
    "rodriguez", "martinez", "hernandez", "lopez", "gonzalez", "wilson", "anderson",
    "thomas", "taylor", "moore", "jackson", "martin", "lee", "perez", "thompson",
    "white", "harris", "sanchez", "clark", "ramirez", "lewis", "robinson", "walker",
    "young", "allen", "king", "wright", "scott", "torres", "nguyen", "hill", "flores",
    "green", "adams", "nelson", "baker", "hall", "rivera", "campbell", "mitchell",
    "carter", "roberts", "chen", "wang", "kim", "park", "patel", "kumar", "singh"
]

# 常见的邮箱前缀模式
EMAIL_PATTERNS = [
    "{first}{last}",           # johndoe
    "{first}.{last}",          # john.doe
    "{first}_{last}",          # john_doe
    "{first}{last}{num}",      # johndoe123
    "{first}.{last}{num}",     # john.doe123
    "{f}{last}",               # jdoe
    "{f}{last}{num}",          # jdoe456
    "{first}{l}{num}",         # johnd789
    "{first}.{mid}{last}",     # john.doe2024
]


def generate_email(proxies: Any = None) -> str:
    """生成看起来像真人的邮箱地址"""
    first = secrets.choice(FIRST_NAMES)
    last = secrets.choice(LAST_NAMES)
    pattern = secrets.choice(EMAIL_PATTERNS)

    # 生成随机数字（1-999）
    num = secrets.randbelow(999) + 1

    # 随机中间字符
    mid = ''.join(secrets.choice(string.ascii_lowercase) for _ in range(secrets.randbelow(3) + 1))

    # 根据模式生成前缀
    prefix = pattern.format(
        first=first,
        last=last,
        f=first[0],
        l=last[0],
        num=num,
        mid=mid
    )

    return f"{prefix}@{EMAILLESS_DOMAIN}"


def get_verification_code(email: str, proxies: Any = None, timeout: int = 120) -> str:
    """轮询获取验证码"""
    prefix = email.split('@')[0]
    regex = r"(?<!\d)(\d{6})(?!\d)"

    print(f"[*] 正在等待邮箱 {email} 的验证码...", end="", flush=True)

    start_time = time.time()
    while time.time() - start_time < timeout:
        print(".", end="", flush=True)
        try:
            resp = requests.get(
                f"{EMAILLESS_API}/api/email",
                params={"prefix": prefix},
                headers={"Accept": "application/json"},
                proxies=proxies,
                impersonate="chrome",
                timeout=15,
            )

            if resp.status_code != 200:
                time.sleep(3)
                continue

            data = resp.json()

            if not data.get("success"):
                time.sleep(3)
                continue

            # 检查发件人
            sender = str(data.get("sender", "")).lower()
            subject = str(data.get("subject", ""))
            code = data.get("verification_code")

            # 如果 API 已经提取了验证码，直接返回
            if code:
                print(f" 抓到啦! 验证码: {code}")
                return str(code)

            # 否则从原始内容中提取（如果有的话）
            # 注：API 已经会自动提取验证码

            # 检查是否是 OpenAI 邮件
            if "openai" in sender or "openai" in subject.lower():
                time.sleep(3)
                continue

        except Exception as e:
            pass

        time.sleep(3)

    print(" 超时，未收到验证码")
    return ""


# ==========================================
# OAuth 授权
# ==========================================

AUTH_URL = "https://auth.openai.com/oauth/authorize"
TOKEN_URL = "https://auth.openai.com/oauth/token"
CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"

DEFAULT_REDIRECT_URI = "http://localhost:1455/auth/callback"
DEFAULT_SCOPE = "openid email profile offline_access"


def _b64url_no_pad(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _sha256_b64url_no_pad(s: str) -> str:
    return _b64url_no_pad(hashlib.sha256(s.encode("ascii")).digest())


def _random_state(nbytes: int = 16) -> str:
    return secrets.token_urlsafe(nbytes)


def _pkce_verifier() -> str:
    return secrets.token_urlsafe(64)


def _parse_callback_url(callback_url: str) -> Dict[str, str]:
    candidate = callback_url.strip()
    if not candidate:
        return {"code": "", "state": "", "error": "", "error_description": ""}

    if "://" not in candidate:
        if candidate.startswith("?"):
            candidate = f"http://localhost{candidate}"
        elif any(ch in candidate for ch in "/?#") or ":" in candidate:
            candidate = f"http://{candidate}"
        elif "=" in candidate:
            candidate = f"http://localhost/?{candidate}"

    parsed = urllib.parse.urlparse(candidate)
    query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
    fragment = urllib.parse.parse_qs(parsed.fragment, keep_blank_values=True)

    for key, values in fragment.items():
        if key not in query or not query[key] or not (query[key][0] or "").strip():
            query[key] = values

    def get1(k: str) -> str:
        v = query.get(k, [""])
        return (v[0] or "").strip()

    code = get1("code")
    state = get1("state")
    error = get1("error")
    error_description = get1("error_description")

    if code and not state and "#" in code:
        code, state = code.split("#", 1)

    if not error and error_description:
        error, error_description = error_description, ""

    return {
        "code": code,
        "state": state,
        "error": error,
        "error_description": error_description,
    }


def _jwt_claims_no_verify(id_token: str) -> Dict[str, Any]:
    if not id_token or id_token.count(".") < 2:
        return {}
    payload_b64 = id_token.split(".")[1]
    pad = "=" * ((4 - (len(payload_b64) % 4)) % 4)
    try:
        payload = base64.urlsafe_b64decode((payload_b64 + pad).encode("ascii"))
        return json.loads(payload.decode("utf-8"))
    except Exception:
        return {}


def _decode_jwt_segment(seg: str) -> Dict[str, Any]:
    raw = (seg or "").strip()
    if not raw:
        return {}
    pad = "=" * ((4 - (len(raw) % 4)) % 4)
    try:
        decoded = base64.urlsafe_b64decode((raw + pad).encode("ascii"))
        return json.loads(decoded.decode("utf-8"))
    except Exception:
        return {}


def _to_int(v: Any) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _generate_password(length: int = 12) -> str:
    """生成随机密码"""
    chars = string.ascii_letters + string.digits
    return ''.join(secrets.choice(chars) for _ in range(length))


def _post_form(url: str, data: Dict[str, str], timeout: int = 30) -> Dict[str, Any]:
    body = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            if resp.status != 200:
                raise RuntimeError(
                    f"token exchange failed: {resp.status}: {raw.decode('utf-8', 'replace')}"
                )
            return json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        raise RuntimeError(
            f"token exchange failed: {exc.code}: {raw.decode('utf-8', 'replace')}"
        ) from exc


@dataclass(frozen=True)
class OAuthStart:
    auth_url: str
    state: str
    code_verifier: str
    redirect_uri: str


def generate_oauth_url(
    *, redirect_uri: str = DEFAULT_REDIRECT_URI, scope: str = DEFAULT_SCOPE
) -> OAuthStart:
    state = _random_state()
    code_verifier = _pkce_verifier()
    code_challenge = _sha256_b64url_no_pad(code_verifier)

    params = {
        "client_id": CLIENT_ID,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "scope": scope,
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "prompt": "login",
        "id_token_add_organizations": "true",
        "codex_cli_simplified_flow": "true",
    }
    auth_url = f"{AUTH_URL}?{urlencode(params)}"
    return OAuthStart(
        auth_url=auth_url,
        state=state,
        code_verifier=code_verifier,
        redirect_uri=redirect_uri,
    )


def submit_callback_url(
    *,
    callback_url: str,
    expected_state: str,
    code_verifier: str,
    redirect_uri: str = DEFAULT_REDIRECT_URI,
) -> str:
    cb = _parse_callback_url(callback_url)
    if cb["error"]:
        desc = cb["error_description"]
        raise RuntimeError(f"oauth error: {cb['error']}: {desc}".strip())

    if not cb["code"]:
        raise ValueError("callback url missing ?code=")
    if not cb["state"]:
        raise ValueError("callback url missing ?state=")
    if cb["state"] != expected_state:
        raise ValueError("state mismatch")

    token_resp = _post_form(
        TOKEN_URL,
        {
            "grant_type": "authorization_code",
            "client_id": CLIENT_ID,
            "code": cb["code"],
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
        },
    )

    access_token = (token_resp.get("access_token") or "").strip()
    refresh_token = (token_resp.get("refresh_token") or "").strip()
    id_token = (token_resp.get("id_token") or "").strip()
    expires_in = _to_int(token_resp.get("expires_in"))

    claims = _jwt_claims_no_verify(id_token)
    email = str(claims.get("email") or "").strip()
    auth_claims = claims.get("https://api.openai.com/auth") or {}
    account_id = str(auth_claims.get("chatgpt_account_id") or "").strip()

    now = int(time.time())
    expired_rfc3339 = time.strftime(
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + max(expires_in, 0))
    )
    now_rfc3339 = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))

    config = {
        "id_token": id_token,
        "access_token": access_token,
        "refresh_token": refresh_token,
        "account_id": account_id,
        "last_refresh": now_rfc3339,
        "email": email,
        "type": "codex",
        "expired": expired_rfc3339,
    }

    return json.dumps(config, ensure_ascii=False, separators=(",", ":"))


# ==========================================
# 核心注册逻辑
# ==========================================

def register_account(proxy: Optional[str] = None) -> Optional[str]:
    """注册单个账户，返回配置 JSON"""
    proxies: Any = None
    if proxy:
        proxies = {"http": proxy, "https": proxy}

    s = requests.Session(proxies=proxies, impersonate="chrome")

    # 检查 IP
    try:
        trace = s.get("https://cloudflare.com/cdn-cgi/trace", timeout=10)
        trace_text = trace.text
        loc_re = re.search(r"^loc=(.+)$", trace_text, re.MULTILINE)
        loc = loc_re.group(1) if loc_re else None
        print(f"[*] 当前 IP 所在地: {loc}")
        if loc == "CN":
            print("[!] 警告: IP 在中国大陆，可能无法完成注册")
    except Exception as e:
        print(f"[Error] 网络连接检查失败: {e}")
        return None

    # 生成邮箱
    email = generate_email(proxies)
    print(f"[*] 生成邮箱: {email}")

    oauth = generate_oauth_url()
    url = oauth.auth_url

    try:
        resp = s.get(url, timeout=15)
        did = s.cookies.get("oai-did")
        print(f"[*] Device ID: {did}")

        signup_body = f'{{"username":{{"value":"{email}","kind":"email"}},"screen_hint":"signup"}}'
        sen_req_body = f'{{"p":"","id":"{did}","flow":"authorize_continue"}}'

        # Sentinel token
        sen_resp = requests.post(
            "https://sentinel.openai.com/backend-api/sentinel/req",
            headers={
                "origin": "https://sentinel.openai.com",
                "referer": "https://sentinel.openai.com/backend-api/sentinel/frame.html?sv=20260219f9f6",
                "content-type": "text/plain;charset=UTF-8",
            },
            data=sen_req_body,
            proxies=proxies,
            impersonate="chrome",
            timeout=15,
        )

        if sen_resp.status_code != 200:
            print(f"[Error] Sentinel 异常拦截，状态码: {sen_resp.status_code}")
            return None

        sen_token = sen_resp.json()["token"]
        sentinel = f'{{"p": "", "t": "", "c": "{sen_token}", "id": "{did}", "flow": "authorize_continue"}}'

        signup_resp = s.post(
            "https://auth.openai.com/api/accounts/authorize/continue",
            headers={
                "referer": "https://auth.openai.com/create-account",
                "accept": "application/json",
                "content-type": "application/json",
                "openai-sentinel-token": sentinel,
            },
            data=signup_body,
        )
        print(f"[*] 提交注册表单状态: {signup_resp.status_code}")

        # 生成密码
        password = _generate_password()
        print(f"[*] 生成密码: {password}")

        # 提交密码和邮箱
        register_body = json.dumps({
            "password": password,
            "username": email
        })

        pwd_resp = s.post(
            "https://auth.openai.com/api/accounts/user/register",
            headers={
                "referer": "https://auth.openai.com/create-account/password",
                "accept": "application/json",
                "content-type": "application/json",
            },
            data=register_body,
        )
        print(f"[*] 提交密码状态: {pwd_resp.status_code}")

        # 发送邮箱验证码
        otp_resp = s.get(
            "https://auth.openai.com/api/accounts/email-otp/send",
            headers={
                "referer": "https://auth.openai.com/create-account/password",
                "accept": "application/json",
            },
        )
        print(f"[*] 验证码发送状态: {otp_resp.status_code}")

        # 等待验证码
        code = get_verification_code(email, proxies, timeout=120)
        if not code:
            return None

        code_body = f'{{"code":"{code}"}}'
        code_resp = s.post(
            "https://auth.openai.com/api/accounts/email-otp/validate",
            headers={
                "referer": "https://auth.openai.com/email-verification",
                "accept": "application/json",
                "content-type": "application/json",
            },
            data=code_body,
        )
        print(f"[*] 验证码校验状态: {code_resp.status_code}")

        # 创建账户 - 使用随机真实姓名
        first_name = secrets.choice(FIRST_NAMES).capitalize()
        last_name = secrets.choice(LAST_NAMES).capitalize()
        birth_year = secrets.randbelow(30) + 1975  # 1975-2004
        birth_month = secrets.randbelow(12) + 1
        birth_day = secrets.randbelow(28) + 1
        birthdate = f"{birth_year}-{birth_month:02d}-{birth_day:02d}"
        create_account_body = json.dumps({
            "name": f"{first_name} {last_name}",
            "birthdate": birthdate
        })
        create_account_resp = s.post(
            "https://auth.openai.com/api/accounts/create_account",
            headers={
                "referer": "https://auth.openai.com/about-you",
                "accept": "application/json",
                "content-type": "application/json",
            },
            data=create_account_body,
        )
        create_account_status = create_account_resp.status_code
        print(f"[*] 账户创建状态: {create_account_status}")

        if create_account_status != 200:
            print(create_account_resp.text)
            return None

        # 获取授权 Cookie
        auth_cookie = s.cookies.get("oai-client-auth-session")
        if not auth_cookie:
            print("[Error] 未能获取到授权 Cookie")
            return None

        auth_json = _decode_jwt_segment(auth_cookie.split(".")[0])
        workspaces = auth_json.get("workspaces") or []
        if not workspaces:
            print("[Error] 授权 Cookie 里没有 workspace 信息")
            return None
        workspace_id = str((workspaces[0] or {}).get("id") or "").strip()
        if not workspace_id:
            print("[Error] 无法解析 workspace_id")
            return None

        select_body = f'{{"workspace_id":"{workspace_id}"}}'
        select_resp = s.post(
            "https://auth.openai.com/api/accounts/workspace/select",
            headers={
                "referer": "https://auth.openai.com/sign-in-with-chatgpt/codex/consent",
                "content-type": "application/json",
            },
            data=select_body,
        )

        if select_resp.status_code != 200:
            print(f"[Error] 选择 workspace 失败，状态码: {select_resp.status_code}")
            print(select_resp.text)
            return None

        continue_url = str((select_resp.json() or {}).get("continue_url") or "").strip()
        if not continue_url:
            print("[Error] workspace/select 响应里缺少 continue_url")
            return None

        current_url = continue_url
        for _ in range(6):
            final_resp = s.get(current_url, allow_redirects=False, timeout=15)
            location = final_resp.headers.get("Location") or ""

            if final_resp.status_code not in [301, 302, 303, 307, 308]:
                break
            if not location:
                break

            next_url = urllib.parse.urljoin(current_url, location)
            if "code=" in next_url and "state=" in next_url:
                config = submit_callback_url(
                    callback_url=next_url,
                    code_verifier=oauth.code_verifier,
                    redirect_uri=oauth.redirect_uri,
                    expected_state=oauth.state,
                )
                # 添加邮箱和密码到配置
                config_dict = json.loads(config)
                config_dict["email"] = email
                config_dict["password"] = password
                return json.dumps(config_dict, ensure_ascii=False, indent=2)
            current_url = next_url

        print("[Error] 未能在重定向链中捕获到最终的回调 URL")
        return None

    except Exception as e:
        print(f"[Error] 运行时发生错误: {e}")
        import traceback
        traceback.print_exc()
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description="OpenAI ChatGPT 批量注册脚本 (Emailess 版本)")
    parser.add_argument("-n", "--count", type=int, default=1, help="注册账户数量 (默认: 1)")
    parser.add_argument("-p", "--proxy", type=str, default=None, help="代理地址 (例如: http://127.0.0.1:7890)")
    parser.add_argument("-o", "--output", type=str, default="accounts.json", help="输出文件 (默认: accounts.json)")
    args = parser.parse_args()

    print("=" * 50)
    print("OpenAI ChatGPT 批量注册脚本")
    print(f"使用域名: {EMAILLESS_DOMAIN}")
    print("=" * 50)

    accounts = []
    success_count = 0

    for i in range(args.count):
        print(f"\n{'='*50}")
        print(f"正在注册第 {i+1}/{args.count} 个账户...")
        print("=" * 50)

        config = register_account(args.proxy)
        if config:
            account_data = json.loads(config)
            accounts.append(account_data)
            success_count += 1
            print(f"\n[✓] 账户 {i+1} 注册成功!")
            print(f"    邮箱: {account_data.get('email')}")
            print(f"    密码: {account_data.get('password')}")
        else:
            print(f"\n[✗] 账户 {i+1} 注册失败")

        # 注册间隔
        if i < args.count - 1:
            wait_time = 5
            print(f"\n等待 {wait_time} 秒后继续...")
            time.sleep(wait_time)

    # 保存结果
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(accounts, f, ensure_ascii=False, indent=2)

    print("\n" + "=" * 50)
    print(f"注册完成! 成功: {success_count}/{args.count}")
    print(f"结果已保存到: {args.output}")
    print("=" * 50)


if __name__ == "__main__":
    main()
