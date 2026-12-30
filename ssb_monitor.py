import os
import re
import json
import time
import sys
import base64
import subprocess
import hashlib
from datetime import datetime, timezone, timedelta
import requests

API = "https://zwdt.sh.gov.cn/smzy/shspacelife/bzf/getProjectList"
NOTICE_API = "https://zwdt.sh.gov.cn/smzy/shspacelife/bzf/getNotice"
QNAJ_API = "https://zwdt.sh.gov.cn/smzy/shspacelife/bzf/getProjectList_qnaj"
PD_API = "https://pdrcgy.pudong.gov.cn/api/rcaj/fwcx/getProjectAndHouse.html"
PD_PAGE = "https://pdrcgy.pudong.gov.cn/api/rcaj/fwcx.html?index=0"

WEBHOOK = os.environ.get("WECOM_WEBHOOK", "")
SERVERCHAN_KEY = os.environ.get("SERVERCHAN_SENDKEY", "")
SERVERCHAN_HEARTBEAT = os.environ.get("SERVERCHAN_HEARTBEAT", "0").lower() in ("1", "true", "yes")

COOKIE = os.environ.get("SSB_COOKIE", "")
SB_COOKIES = [c.strip() for c in [os.environ.get("SSB_COOKIE", ""), os.environ.get("SSB_COOKIE2", "")] if c.strip()]
ACTIVE_COOKIE = SB_COOKIES[0] if SB_COOKIES else ""
DISTRICT_ID = os.environ.get("SSB_DISTRICT_ID", "")
DISTRICT_NAME = os.environ.get("SSB_DISTRICT_NAME", "全市")
PD_COOKIE = os.environ.get("PD_COOKIE", "")
PD_CSRF = os.environ.get("PD_CSRF", "")
PD_USER = os.environ.get("PD_USER", "")
PD_PASS = os.environ.get("PD_PASS", "")
PD_ENC_KEY = os.environ.get("PD_ENC_KEY", "")
PD_LOGIN_PAGE = "https://pdrcgy.pudong.gov.cn/api/security/login.html"
PD_CAPTCHA = "https://pdrcgy.pudong.gov.cn/captcha.jpg"
PD_LOGIN_POST = "https://pdrcgy.pudong.gov.cn/login?z=1"
PD_RSA_PUB = (
    "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQCdkNw/RMcJV84k3PrPWxakctTy"
    "k3vYz4iHwpdq1PxKIIko54c+c2gyNtYaYZjwUmTf1dRvOGelhYLJSr9vx0MQCND"
    "bGWLX1MVUoZWIPw1Le1okyq7WukaPp0y1fpDqLKc7l4UcImTc8S2YynKefXmRBV"
    "W323rD2APrIkobq91aNwIDAQAB"
)
PD_REMEMBER_KEY = "__pd_remember__"

KEYWORDS = [k.strip() for k in os.environ.get(
    "SSB_KEYWORDS", "森兰,中铁,桂竹,海上,西派,海华智,万安里").split(",") if k.strip()]

STATE = os.environ.get("SSB_STATE", "ssb_state.json")
PAGE_SIZE = 500
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ACCOUNT_FILE = os.path.join(BASE_DIR, "data", "sb_account.json")
PD_HX_FILE = os.path.join(BASE_DIR, "data", "pd_hxphotos.json")
PD_HXT_FILE = os.path.join(BASE_DIR, "data", "pd_hxt.json")
PD_PHOTO_DIR = os.path.join(BASE_DIR, "data", "pdphoto")
PD_PHOTO_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".gif")
FORCE_HEARTBEAT = os.environ.get("SSB_FORCE_HEARTBEAT", "").lower() in ("1", "true", "yes")
SUPPRESS_PUSH = False

IGNORE = {
    "4594": "森兰星遇公寓(新展城店)",
    "3025": "城家高级公寓（森兰洲海路地铁站店）",
}
EXTRA_IGNORE = set()

PUSH = {"total_change": True, "district_change": False, "districts": [], "keywords": []}

ERR_SB = "__err_sb__"
ERR_PD = "__err_pd__"
FAIL_SB = "__fail_sb__"
FAIL_PD = "__fail_pd__"
NEXT_SB = "__next_sb__"
NEXT_PD = "__next_pd__"
NOTIFY_TOTAL = "__notify_total__"
NOTICE_KEY = "__notices__"
HEARTBEAT_KEY = "__last_heartbeat_hour__"
HB_BASELINE_KEY = "__hb_baseline__"
SCOPE_KEY = "__scope__"
PD_PROJECTS_KEY = "__pd_projects__"
HEARTBEAT_HOURS = set(range(8, 21)) | {22}
QUIET_START, QUIET_END = 0, 8
SCHED_START, SCHED_END, SCHED_EXTRA = 8, 19, {20, 21, 22, 0}
SCHED_STEP = 20
REPORT_START, REPORT_END = 8, 23
REPORT_STEP = 30
DAY_START, DAY_END, DAY_STEP, NIGHT_STEP, BACKUP_PING_MIN, SWITCH_BACK_HOUR = 8, 21, 5, 20, 20, 0

try:
    sys.path.insert(0, BASE_DIR)
    import config as _cfgmod
    _c = _cfgmod.load()
    if _c.get("wecom_webhook"):
        WEBHOOK = _c["wecom_webhook"]
    if _c.get("serverchan_key"):
        SERVERCHAN_KEY = _c["serverchan_key"]
    if _c.get("keywords"):
        KEYWORDS = _c["keywords"]
    if _c.get("ignore"):
        IGNORE = _c["ignore"]
    if isinstance(_c.get("push"), dict):
        PUSH = _c["push"]
    if _c.get("district_id"):
        DISTRICT_ID = _c["district_id"]
    if _c.get("district_name"):
        DISTRICT_NAME = _c["district_name"]
    if _c.get("heartbeat_hours"):
        HEARTBEAT_HOURS = set(int(h) for h in _c["heartbeat_hours"])
    QUIET_START = int(_c.get("quiet_start", 0))
    QUIET_END = int(_c.get("quiet_end", 8))
    SCHED_START = int(_c.get("sched_start", 8))
    SCHED_END = int(_c.get("sched_end", 19))
    SCHED_STEP = int(_c.get("sched_step", 20))
    SCHED_EXTRA = set(int(h) for h in _c.get("sched_extra_hours", [20, 21, 22, 0]))
    DAY_START = int(_c.get("day_start", 8))
    DAY_END = int(_c.get("day_end", 21))
    DAY_STEP = int(_c.get("day_step", 5))
    NIGHT_STEP = int(_c.get("night_step", 10))
    REPORT_STEP = int(_c.get("report_step", 30))
    BACKUP_PING_MIN = int(_c.get("backup_ping_min", 20))
    SWITCH_BACK_HOUR = int(_c.get("switch_back_hour", 0))
    REPORT_START = int(_c.get("report_start", 8))
    REPORT_END = int(_c.get("report_end", 23))
except Exception:
    pass

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36 "
    "MicroMessenger/7.0.20 MiniProgramEnv/Mac"
)

HEADERS = {
    "Content-Type": "application/x-www-form-urlencoded",
    "Origin": "https://zwdt.sh.gov.cn",
    "Referer": "https://zwdt.sh.gov.cn/smzy/sh_zf_onething_mobile/rent-house/assurance-find",
    "User-Agent": UA,
    "Cookie": COOKIE,
}


class AuthError(Exception):
    pass


class RateLimitError(Exception):
    pass


class PdAuthError(Exception):
    pass


def _headers(cookie):
    h = dict(HEADERS)
    if cookie:
        h["Cookie"] = cookie
    return h


def _fetch_all_cookie(ck):
    param = {
        "districtId": DISTRICT_ID, "doorType": "", "rentHigh": "", "rentLow": "",
        "searchWord": "", "street": [], "supplyWay": "",
        "ringRdId": "", "orderBy": "", "isAsc": True,
    }
    out = []
    page = 1
    while True:
        data = {"params": json.dumps(
            {"pageNo": page, "pageSize": PAGE_SIZE, "param": param},
            ensure_ascii=False,
        )}
        r = requests.post(API, headers=_headers(ck), data=data, timeout=25)
        r.raise_for_status()
        j = r.json()
        if "data" not in j:
            msg = str(j.get("message") or j.get("url") or j)
            if "查询次数" in msg or "上限" in msg:
                raise RateLimitError(msg)
            raise AuthError(msg)
        inner = j["data"]
        if isinstance(inner, str):
            inner = json.loads(inner)
        d = inner["data"]
        res = d.get("results", [])
        out.extend(res)
        record_usage(1, len(res))
        if page * PAGE_SIZE >= d.get("totalCount", 0):
            break
        page += 1
    return out


def fetch_all():
    global ACTIVE_COOKIE
    errs = []
    n = len(SB_COOKIES)
    acct = read_account()
    try:
        pref = int(acct.get("preferred", 0)) % n if n else 0
    except Exception:
        pref = 0
    order = [pref] + [i for i in range(n) if i != pref]
    ok = acct.get("ok")
    if not isinstance(ok, dict):
        ok = {}
    active = acct.get("active", 0)
    if not isinstance(active, int):
        active = 0
    for idx in order:
        ck = SB_COOKIES[idx]
        try:
            out = _fetch_all_cookie(ck)
            if idx != pref:
                print("随申办：主号不可用，切换到账号", idx + 1)
                pref = idx
            ACTIVE_COOKIE = ck
            active = idx
            ok[str(idx)] = True
            write_account({"preferred": pref, "active": active, "ok": ok,
                           "checked_at": now_bj().isoformat(timespec="seconds")})
            return out
        except (RateLimitError, AuthError) as e:
            ok[str(idx)] = False
            errs.append(e)
            write_account({"preferred": pref, "active": active, "ok": ok,
                           "checked_at": now_bj().isoformat(timespec="seconds")})
            continue
    if errs:
        raise errs[-1]
    raise AuthError("未配置任何随申办 Cookie")


def _ping_cookie(ck):
    """单次最小访问，仅用于备用账号保活（不翻页、不取预告/青年）"""
    param = {"districtId": "", "doorType": "", "rentHigh": "", "rentLow": "",
             "searchWord": "", "street": [], "supplyWay": "", "ringRdId": "", "orderBy": "", "isAsc": True}
    data = {"params": json.dumps({"pageNo": 1, "pageSize": 1, "param": param}, ensure_ascii=False)}
    r = requests.post(API, headers=_headers(ck), data=data, timeout=20)
    r.raise_for_status()
    j = r.json()
    record_usage(1, 0)
    return "data" in j


def keepalive_backups():
    """对非当前活跃账号按 BACKUP_PING_MIN 分钟做一次最小访问，保持会话不过期"""
    if BACKUP_PING_MIN and now_bj().minute % BACKUP_PING_MIN != 0:
        return
    for ck in SB_COOKIES:
        if ck == ACTIVE_COOKIE:
            continue
        try:
            if _ping_cookie(ck):
                print("备用账号保活 OK")
            else:
                print("备用账号保活：会话可能失效（被要求登录）")
        except Exception as e:
            print("备用账号保活失败：", type(e).__name__, str(e)[:60])


def fetch_qnaj():
    param = {"districtId": DISTRICT_ID, "doorType": "", "rentHigh": "", "rentLow": "",
             "searchWord": "", "street": [], "supplyWay": "", "ringRdId": "", "orderBy": "", "isAsc": True}
    ids = set()
    page = 1
    while True:
        data = {"params": json.dumps({"pageNo": page, "pageSize": PAGE_SIZE, "param": param}, ensure_ascii=False)}
        r = requests.post(QNAJ_API, headers=_headers(ACTIVE_COOKIE), data=data, timeout=25)
        r.raise_for_status()
        j = r.json()
        if "data" not in j:
            msg = str(j.get("message") or j.get("url") or j)
            if "查询次数" in msg or "上限" in msg:
                raise RateLimitError(msg)
            raise AuthError(msg)
        inner = j["data"]
        if isinstance(inner, str):
            inner = json.loads(inner)
        d = inner["data"]
        res = d.get("results", [])
        for it in res:
            ids.add(str(it.get("projectId")))
        record_usage(1, len(res))
        if page * PAGE_SIZE >= d.get("totalCount", 0):
            break
        page += 1
    return ids


def _notice_upcoming(items):
    today = now_bj().strftime("%Y-%m-%d")
    out = []
    for x in items or []:
        d = str(x.get("planSupplyDate") or x.get("supply_date") or "")[:10]
        if d and d < today:
            continue
        out.append(x)
    return out


def fetch_notice():
    body = json.dumps({"pageNo": 1, "pageSize": 100, "param": {"noticeId": ""}}, ensure_ascii=False)
    cookies = []
    for ck in [ACTIVE_COOKIE] + SB_COOKIES + [COOKIE]:
        ck = (ck or "").strip()
        if ck and ck not in cookies:
            cookies.append(ck)
    if not cookies:
        cookies = [""]
    last_err = None
    for ck in cookies:
        headers = {
            "Origin": "https://zwdt.sh.gov.cn",
            "Referer": "https://zwdt.sh.gov.cn/smzy/sh_zf_onething_mobile/rent-house/assurance-find",
            "User-Agent": UA,
            "Cookie": ck,
        }
        try:
            r = requests.post(NOTICE_API, headers=headers, files={"params": (None, body)}, timeout=25)
            r.raise_for_status()
            j = r.json()
        except Exception as e:
            last_err = AuthError(str(e))
            continue
        if "data" not in j:
            msg = str(j.get("message") or j.get("url") or j)
            if "查询次数" in msg or "上限" in msg:
                raise RateLimitError(msg)
            last_err = AuthError(msg)
            continue
        inner = j["data"]
        if isinstance(inner, str):
            inner = json.loads(inner)
        res = inner["data"].get("results", [])
        record_usage(1, len(res))
        return res
    raise last_err or AuthError("预告登录失效")


def _enc(s):
    if not PD_ENC_KEY or not s:
        return s
    from cryptography.fernet import Fernet
    return Fernet(PD_ENC_KEY.encode()).encrypt(s.encode()).decode()


def _dec(s):
    if not s:
        return ""
    if not PD_ENC_KEY:
        return s
    try:
        from cryptography.fernet import Fernet
        return Fernet(PD_ENC_KEY.encode()).decrypt(s.encode()).decode()
    except Exception:
        return ""


_OCR = None


def _ocr():
    global _OCR
    if _OCR is None:
        try:
            import ddddocr
        except ImportError:
            subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "ddddocr"])
            import ddddocr
        _OCR = ddddocr.DdddOcr(show_ad=False)
    return _OCR


def pd_login():
    from cryptography.hazmat.primitives.serialization import load_der_public_key
    from cryptography.hazmat.primitives.asymmetric import padding
    pub = load_der_public_key(base64.b64decode(PD_RSA_PUB))
    enc_pw = base64.b64encode(pub.encrypt(PD_PASS.encode(), padding.PKCS1v15())).decode()
    ocr = _ocr()
    try:
        ocr.set_ranges("0123456789")
    except Exception:
        pass
    s = requests.Session()
    for _ in range(6):
        page = s.get(PD_LOGIN_PAGE, headers={"user-agent": UA}, timeout=25, allow_redirects=False)
        m = re.search(r'name="_csrf"\s+content="([^"]+)"', page.text or "")
        csrf = m.group(1) if m else ""
        img = s.get(PD_CAPTCHA, headers={"user-agent": UA}, timeout=25).content
        code = ocr.classification(img)
        if len(code) != 5 or not code.isdigit():
            print(f"  PD验证码识别为 {code!r}，跳过重取")
            continue
        data = {"username": PD_USER, "password": enc_pw, "yzm": code, "captcha": code,
                "source": "", "remember-me": "true", "_csrf": csrf}
        H = {"X-CSRF-TOKEN": csrf, "X-Requested-With": "XMLHttpRequest",
             "Referer": PD_LOGIN_PAGE, "Origin": "https://pdrcgy.pudong.gov.cn", "user-agent": UA}
        r = s.post(PD_LOGIN_POST, data=data, headers=H, allow_redirects=False, timeout=25)
        loc = r.headers.get("location", "")
        print(f"  PD登录尝试 验证码={code!r} -> {r.status_code} {loc}")
        if r.status_code in (301, 302, 303) and "login.html" not in loc:
            print("  PD登录成功")
            return dict(s.cookies)
        if "a=2" in loc:
            raise PdAuthError("账号密码不匹配（请检查 PD_USER / PD_PASS）")
        if "a=3" in loc:
            raise PdAuthError("该账号已在其他地方登录")
    raise PdAuthError("验证码多次未识别")


PD_HX_TTL = 6 * 3600
PD_HXT_RECHECK_SEC = int(os.environ.get("PD_HXT_RECHECK_SEC", str(6 * 3600)))
PD_HXT_FULL_RECHECK_SEC = int(os.environ.get("PD_HXT_FULL_RECHECK_SEC", str(24 * 3600)))

def _pd_img_ok(session, path):
    try:
        r = session.get("https://pdrcgy.pudong.gov.cn/file",
                        params={"op": "2", "bean": "rcajImg", "path": path},
                        headers={"user-agent": UA, "referer": "https://pdrcgy.pudong.gov.cn/"},
                        timeout=15, stream=True)
        if r.status_code != 200:
            return False
        head = r.raw.read(16) or b""
        r.close()
        return (head.startswith(b"\xff\xd8") or head.startswith(b"\x89PNG")
                or head.startswith(b"GIF8") or head.startswith(b"RIFF"))
    except Exception:
        return False


def _sync_pd_hxphotos(session, csrf, project_ids):
    """从明珠“房源列表”(type=3)聚合 项目+户型 -> house_photo；6 小时缓存。"""
    try:
        cache = json.load(open(PD_HX_FILE))
    except Exception:
        cache = {}
    if cache.get("data") and time.time() - float(cache.get("ts") or 0) < PD_HX_TTL:
        return cache.get("data") or {}
    ids = {str(x) for x in (project_ids or [])}
    headers = {
        "accept": "application/json, text/javascript, */*; q=0.01",
        "content-type": "application/json;charset=UTF-8",
        "origin": "https://pdrcgy.pudong.gov.cn",
        "referer": PD_PAGE,
        "user-agent": UA,
        "x-csrf-token": csrf,
        "x-requested-with": "XMLHttpRequest",
    }
    data = {}
    prev = cache.get("data") or {}
    prev_valid = {(pid, ft, path) for pid, groups in prev.items()
                  for ft, paths in groups.items() for path in paths}
    try:
        for pg in range(1, 31):
            body = {
                "checkdDicData": {"xm_pq": [], "xm_qy": [], "xm_dtx": "", "xm_dtz": [],
                                  "xm_kfs": [], "xm_kzts": [], "xm_zt": [], "xm_fylx": []},
                "xm_input": "", "tj_input": "", "type": 3,
                "page_param": {"PAGE": pg, "LIMIT": 500}, "qyzs": None,
            }
            r = session.post(PD_API, headers=headers, json=body, timeout=30)
            if r.status_code != 200:
                break
            j = r.json()
            rows = []
            for k in ("house1", "house2", "house3", "house4"):
                rows += j.get(k) or []
            uniq = {}
            for row in rows:
                hid = row.get("informationId")
                if hid:
                    uniq[hid] = row
            if not uniq:
                break
            for row in uniq.values():
                pid = str(row.get("projectId"))
                if pid not in ids:
                    continue
                ft = (row.get("flatType") or "户型").strip() or "户型"
                hp = row.get("house_photo") or ""
                if not isinstance(hp, str):
                    continue
                for path in [x.strip() for x in hp.split(",") if x.strip()]:
                    low = path.lower()
                    if path.endswith("//") or path.startswith("null/") or low.endswith(".jgp"):
                        continue
                    parts = path.split("/", 2)
                    if len(parts) >= 3 and parts[0] == parts[1] == pid:
                        path = parts[0] + "/" + parts[2]
                    lst = data.setdefault(pid, {}).setdefault(ft, [])
                    if path not in lst and len(lst) < 8:
                        if (pid, ft, path) not in prev_valid and not _pd_img_ok(session, path):
                            continue
                        lst.append(path)
        if data:
            os.makedirs(os.path.dirname(PD_HX_FILE), exist_ok=True)
            tmp = PD_HX_FILE + ".tmp"
            with open(tmp, "w") as f:
                json.dump({"ts": time.time(), "data": data}, f, ensure_ascii=False)
            os.replace(tmp, PD_HX_FILE)
            return data
    except Exception as e:
        print("PD 房源图同步失败：", e)
    return cache.get("data") or {}


def _pd_img_ext(data):
    if not data:
        return ""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8"):
        return ".jpg"
    if data.startswith(b"GIF87a") or data.startswith(b"GIF89a"):
        return ".gif"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return ".webp"
    return ""


def _pd_preload_images(paths):
    """只补齐本地缺失的明珠图片；已存在则不发请求。"""
    if not paths:
        return
    os.makedirs(PD_PHOTO_DIR, exist_ok=True)
    for path in sorted(set(paths)):
        key = hashlib.md5(path.encode("utf-8")).hexdigest()
        if any(os.path.exists(os.path.join(PD_PHOTO_DIR, key + ext))
               and os.path.getsize(os.path.join(PD_PHOTO_DIR, key + ext)) > 0
               for ext in PD_PHOTO_EXTS):
            continue
        try:
            r = requests.get("https://pdrcgy.pudong.gov.cn/file",
                             params={"op": "2", "bean": "rcajImg", "path": path},
                             headers={"user-agent": UA}, timeout=30)
            if r.status_code != 200 or not r.content:
                continue
            ext = _pd_img_ext(r.content)
            if not ext:
                continue
            with open(os.path.join(PD_PHOTO_DIR, key + ext), "wb") as f:
                f.write(r.content)
            time.sleep(0.2)
        except Exception:
            continue


def _sync_pd_hxt(session, project_ids):
    """项目集合变化时拉新项目；空户型图项目定期复查，发现后续补图后更新并预下载。"""
    try:
        cache = json.load(open(PD_HXT_FILE))
    except Exception:
        cache = {}
    ids = sorted({str(x) for x in (project_ids or []) if x})
    if not ids:
        return cache.get("data") or {}
    old_ids = cache.get("ids")
    old_data = cache.get("data") or {}
    old_checked = cache.get("checked") if isinstance(cache.get("checked"), dict) else {}
    old_ts = float(cache.get("ts") or 0)
    now = time.time()
    due = []
    for pid in ids:
        if pid not in old_data:
            due.append(pid)
            continue
        last = float(old_checked.get(pid) or old_ts or 0)
        interval = PD_HXT_FULL_RECHECK_SEC if old_data.get(pid) else PD_HXT_RECHECK_SEC
        if now - last >= interval:
            due.append(pid)
    if old_ids == ids and old_data and not due:
        return old_data

    data = {}
    checked = {}
    fetched = 0
    preload = []
    reassess = set(due)
    for pid in ids:
        if pid not in reassess and pid in old_data:
            data[pid] = old_data[pid]
            checked[pid] = old_checked.get(pid) or old_ts or now
            continue
        try:
            r = session.get("https://pdrcgy.pudong.gov.cn/api/rcaj/getProjectDetail.html",
                            params={"id": pid},
                            headers={"user-agent": UA, "x-requested-with": "XMLHttpRequest",
                                     "referer": PD_PAGE},
                            timeout=20)
            rows = (r.json().get("rows") or []) if r.status_code == 200 else []
            hxt = (rows[0].get("hxt") or "") if rows else ""
            if not isinstance(hxt, str):
                hxt = ""
            paths = []
            for path in [x.strip() for x in hxt.split(",") if x.strip()]:
                low = path.lower()
                if path.endswith("//") or path.startswith("null/") or low.endswith(".jgp"):
                    continue
                parts = path.split("/", 2)
                if len(parts) >= 3 and parts[0] == parts[1] == pid:
                    path = parts[0] + "/" + parts[2]
                if path not in paths:
                    paths.append(path)
            data[pid] = paths
            checked[pid] = time.time()
            if paths:
                preload.extend(paths)
            fetched += 1
        except Exception:
            data[pid] = old_data.get(pid) or []
            checked[pid] = time.time()

    if preload:
        _pd_preload_images(preload)
    all_paths = set()
    for paths in data.values():
        all_paths.update(paths)

    os.makedirs(os.path.dirname(PD_HXT_FILE), exist_ok=True)
    tmp = PD_HXT_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"ts": time.time(), "ids": ids, "data": data, "checked": checked}, f, ensure_ascii=False)
    os.replace(tmp, PD_HXT_FILE)
    print(f"PD 户型图静态更新：项目 {len(ids)}，拉取/复查项目 {fetched}，图片路径 {len(all_paths)}")
    return data


def _pd_request(session):
    page = session.get(PD_PAGE, headers={"accept": "text/html", "user-agent": UA},
                       timeout=25, allow_redirects=False)
    if page.status_code != 200:
        raise PdAuthError(f"页面异常 {page.status_code}")
    m = re.search(r'name="_csrf"\s+content="([^"]+)"', page.text or "")
    csrf = m.group(1) if m else PD_CSRF
    if not csrf:
        raise PdAuthError("未取到 CSRF")
    body = {
        "checkdDicData": {"xm_pq": [], "xm_qy": [], "xm_dtx": "", "xm_dtz": [],
                          "xm_kfs": [], "xm_kzts": [], "xm_zt": [], "xm_fylx": []},
        "xm_input": "", "tj_input": "", "type": 2,
        "page_param": {"PAGE": 1, "LIMIT": 500}, "qyzs": None,
    }
    headers = {
        "accept": "application/json, text/javascript, */*; q=0.01",
        "content-type": "application/json;charset=UTF-8",
        "origin": "https://pdrcgy.pudong.gov.cn",
        "referer": "https://pdrcgy.pudong.gov.cn/api/rcaj/fwcx.html?index=0",
        "user-agent": UA,
        "x-csrf-token": csrf,
        "x-requested-with": "XMLHttpRequest",
    }
    r = session.post(PD_API, headers=headers, json=body, timeout=25, allow_redirects=False)
    if r.status_code in (301, 302, 303, 307, 308):
        raise PdAuthError("重定向到登录页")
    if r.status_code == 403:
        raise PdAuthError("403（会话或 CSRF 失效）")
    r.raise_for_status()
    try:
        j = r.json()
    except Exception:
        raise PdAuthError("非 JSON 响应（可能未登录）")
    if not isinstance(j, dict) or not any(k in j for k in ("project1", "project2", "project3")):
        raise PdAuthError("响应结构异常")
    seen = {}
    for k in ("project1", "project2", "project3"):
        for it in (j.get(k) or []):
            seen[str(it["projectId"])] = it
    items = list(seen.values())
    try:
        hx = _sync_pd_hxt(session, [it.get("projectId") for it in items])
    except Exception:
        hx = {}
    return items, hx


def fetch_pd(state):
    if not (PD_USER or PD_COOKIE):
        return None
    s = requests.Session()
    rm = _dec(state.get(PD_REMEMBER_KEY, ""))
    if rm:
        s.cookies.set("remember-me", rm)
    if PD_COOKIE and not rm:
        for part in PD_COOKIE.split(";"):
            if "=" in part:
                k, v = part.strip().split("=", 1)
                s.cookies.set(k, v)
    try:
        raw, hx = _pd_request(s)
    except PdAuthError as e:
        print("PD 会话失效：", e)
        if not (PD_USER and PD_PASS):
            raise
        ck = pd_login()
        rm2 = ck.get("remember-me")
        if rm2:
            state[PD_REMEMBER_KEY] = _enc(rm2)
        s2 = requests.Session()
        for k, v in ck.items():
            s2.cookies.set(k, v)
        raw, hx = _pd_request(s2)
    for it in raw:
        _paths = (hx or {}).get(str(it.get("projectId"))) or []
        it["hxphotos"] = {"户型图": _paths} if _paths else {}
    return raw


def load_state():
    if os.path.exists(STATE):
        with open(STATE) as f:
            return json.load(f)
    return {}


def save_state(s):
    with open(STATE, "w") as f:
        json.dump(s, f, ensure_ascii=False, indent=2)


def read_account():
    try:
        if os.path.exists(ACCOUNT_FILE):
            return json.load(open(ACCOUNT_FILE))
    except Exception:
        pass
    return {}


def write_account(d):
    try:
        os.makedirs(os.path.dirname(ACCOUNT_FILE), exist_ok=True)
        json.dump(d, open(ACCOUNT_FILE, "w"), ensure_ascii=False)
    except Exception:
        pass


def project_items(state):
    return {k: v for k, v in state.items() if not str(k).startswith("__")}


def match_keyword(name):
    return [k for k in KEYWORDS if k in (name or "")]


def is_keyword(name):
    return bool(match_keyword(name))


def star(name):
    return "⭐" if is_keyword(name) else "・"


def _kw_map(cur_all, word):
    m = {}
    for it in cur_all:
        name = it.get("projectName") or it.get("name") or ""
        if word in name:
            pid = str(it.get("projectId") or it.get("id"))
            if pid in IGNORE or pid in EXTRA_IGNORE:
                continue
            online = it.get("onlineFlatNum")
            if online is None:
                online = it.get("online") or 0
            m[pid] = {"online": online, "name": name,
                      "addr": it.get("projectLocation") or it.get("addr") or "",
                      "tel": it.get("projectTel") or it.get("tel") or ""}
    return m


def _pd_kw_map(pd_items, word):
    m = {}
    for it in pd_items or []:
        name = it.get("villageProjectName") or it.get("name") or ""
        if word in name:
            pid = str(it.get("projectId") or it.get("id"))
            if ("pd:" + pid) in IGNORE or ("pd:" + pid) in EXTRA_IGNORE:
                continue
            kz = it.get("kzts")
            if kz is None:
                kz = 0
            m[pid] = {"online": kz, "name": name,
                      "addr": it.get("LOCATION") or it.get("addr") or "",
                      "tel": it.get("lxdh") or it.get("tel") or ""}
    return m


def _pd_projects(pd_items):
    m = {}
    for it in pd_items or []:
        pid = str(it.get("projectId") or it.get("id"))
        if ("pd:" + pid) in IGNORE or ("pd:" + pid) in EXTRA_IGNORE:
            continue
        kz = it.get("kzts")
        m[pid] = {"name": it.get("villageProjectName") or it.get("name") or "",
                  "kzts": (0 if kz is None else kz),
                  "addr": it.get("LOCATION") or it.get("addr") or "",
                  "tel": it.get("lxdh") or it.get("tel") or "",
                  "status": it.get("projectStatusName") or it.get("status") or ""}
    return m


def _ssb_projects(cur_all):
    m = {}
    for it in cur_all:
        pid = str(it.get("projectId") or it.get("id"))
        if pid in IGNORE:
            continue
        online = it.get("onlineFlatNum")
        if online is None:
            online = it.get("online") or 0
        m[pid] = {"name": it.get("projectName") or it.get("name") or "",
                  "district": it.get("districtName") or it.get("district") or "未知",
                  "online": online,
                  "addr": it.get("projectLocation") or it.get("addr") or "",
                  "tel": it.get("projectTel") or it.get("tel") or ""}
    return m


def _notice_map(notice):
    m = {}
    for n in notice or []:
        nid = str(n.get("noticeId") or n.get("id"))
        m[nid] = {"name": n.get("projectName") or n.get("name") or "",
                  "addr": n.get("projectAddress") or n.get("addr") or "",
                  "supply_date": n.get("planSupplyDate") or n.get("supply_date") or "",
                  "rent": n.get("planRentLevel") or n.get("rent") or "",
                  "tel": n.get("contact") or n.get("tel") or "",
                  "org": n.get("orgName") or n.get("org") or ""}
    return m


def project_snapshot(cur_all, pd_items=None, notice=None, push_cfg=None):
    cfg = PUSH if push_cfg is None else push_cfg
    dists = {}
    for it in cur_all:
        d = it.get("districtName") or it.get("district") or "未知"
        dists[d] = dists.get(d, 0) + 1
    ssb_words = [(r.get("word") or "").strip() for r in cfg.get("keywords", []) if (r.get("word") or "").strip()]
    pd_words = [(r.get("word") or "").strip() for r in cfg.get("pd_keywords", []) if (r.get("word") or "").strip()]
    return {
        "total": len(cur_all),
        "districts": dists,
        "projects": _ssb_projects(cur_all),
        "keywords": {w: _kw_map(cur_all, w) for w in ssb_words},
        "notice": _notice_map(notice),
        "pd": {
            "total": len(pd_items or []),
            "projects": _pd_projects(pd_items),
            "keywords": {w: _pd_kw_map(pd_items, w) for w in pd_words},
        },
    }


def _drop_ignored(m):
    return {p: v for p, v in (m or {}).items() if p not in IGNORE and p not in EXTRA_IGNORE and ("pd:" + p) not in IGNORE and ("pd:" + p) not in EXTRA_IGNORE}


def _fmt_detail(*parts):
    parts = [p for p in parts if p]
    return ("　" + " ｜ ".join(parts)) if parts else ""


def _rule_lines(rule, now, old, cap=8):
    out = []
    new_ids = [p for p in now if p not in old]
    gone_ids = [p for p in old if p not in now]
    cnt_ids = [p for p in now if p in old and now[p]["online"] != old[p]["online"]]
    if rule.get("new") and new_ids:
        out.append("  🆕 新增：")
        for p in new_ids[:cap]:
            v = now[p]
            out.append(f"   · {v['name']}（{v['online']} 套）" + _fmt_detail(
                f"地址：{v['addr']}" if v.get("addr") else "",
                f"电话：{v['tel']}" if v.get("tel") else ""))
        if len(new_ids) > cap:
            out.append(f"   …等共 {len(new_ids)} 个")
    if rule.get("updown") and gone_ids:
        out.append("  ❌ 下架：")
        for p in gone_ids[:cap]:
            v = old[p]
            out.append(f"   · {v['name']}" + _fmt_detail(
                f"地址：{v['addr']}" if v.get("addr") else "",
                f"电话：{v['tel']}" if v.get("tel") else ""))
        if len(gone_ids) > cap:
            out.append(f"   …等共 {len(gone_ids)} 个")
    if rule.get("count") and cnt_ids:
        out.append("  🔢 数量变动：")
        for p in cnt_ids[:cap]:
            v = now[p]
            out.append(f"   · {v['name']} {old[p]['online']}→{v['online']}")
        if len(cnt_ids) > cap:
            out.append(f"   …等共 {len(cnt_ids)} 个")
    return out


def build_push_digest(cur_all, pd_items, notice, baseline, push_cfg=None):
    """生成与上次心跳基线的对比摘要；返回 (lines, 本快照)"""
    cfg = PUSH if push_cfg is None else push_cfg
    cur = project_snapshot(cur_all, pd_items, notice, cfg)
    baseline = baseline or {}
    has_kw = "keywords" in baseline
    has_pd = "pd" in baseline
    lines = []
    if cfg.get("total_change"):
        old = baseline.get("total")
        if old is None:
            lines.append(f"随申办总项目数：{cur['total']} 个")
        elif old != cur["total"]:
            lines.append(f"随申办总项目数：{old} → {cur['total']}（{cur['total'] - old:+d}）")

    if cfg.get("new_projects"):
        oldp = baseline.get("projects")
        nowp = cur["projects"]
        if oldp is not None:
            new_ids = [p for p in nowp if p not in oldp]
            gone_ids = [p for p in oldp if p not in nowp]
            if new_ids or gone_ids:
                lines.append("【随申办·项目增减】")
                for p in new_ids[:8]:
                    v = nowp[p]
                    lines.append(f"  🆕 新增：{v['name']}（{v['district']}，在线 {v['online']} 套）" + _fmt_detail(
                        f"地址：{v['addr']}" if v.get("addr") else "", f"电话：{v['tel']}" if v.get("tel") else ""))
                if len(new_ids) > 8:
                    lines.append(f"  …等共 {len(new_ids)} 个新增")
                for p in gone_ids[:8]:
                    v = oldp[p]
                    lines.append(f"  ❌ 下线：{v['name']}（{v.get('district', '')}）" + _fmt_detail(
                        f"地址：{v['addr']}" if v.get("addr") else ""))
                if len(gone_ids) > 8:
                    lines.append(f"  …等共 {len(gone_ids)} 个下线")

    if cfg.get("district_change"):
        curp = cur["projects"]
        oldp_all = baseline.get("projects")
        for d in cfg.get("districts", []):
            now_ids = {p for p, v in curp.items() if v["district"] == d}
            if oldp_all is None:
                lines.append(f"{d}：{len(now_ids)} 个项目")
                continue
            old_ids = {p for p, v in oldp_all.items() if v.get("district") == d}
            new_ids = sorted(now_ids - old_ids)
            gone_ids = sorted(old_ids - now_ids)
            if not new_ids and not gone_ids:
                continue
            lines.append(f"【行政区·{d}】{len(old_ids)} → {len(now_ids)}（{len(now_ids) - len(old_ids):+d}）")
            for p in new_ids[:8]:
                v = curp[p]
                lines.append(f"  🆕 上线：{v['name']}（在线 {v['online']} 套）" + _fmt_detail(
                    f"地址：{v['addr']}" if v.get("addr") else "",
                    f"电话：{v['tel']}" if v.get("tel") else ""))
            if len(new_ids) > 8:
                lines.append(f"  …等共 {len(new_ids)} 个上线")
            for p in gone_ids[:8]:
                v = oldp_all[p]
                lines.append(f"  ❌ 下线：{v['name']}" + _fmt_detail(
                    f"地址：{v['addr']}" if v.get("addr") else "",
                    f"电话：{v['tel']}" if v.get("tel") else ""))
            if len(gone_ids) > 8:
                lines.append(f"  …等共 {len(gone_ids)} 个下线")

    for rule in (cfg.get("keywords", []) if has_kw else []):
        if rule.get("ignore"):
            continue
        w = (rule.get("word") or "").strip()
        if not w:
            continue
        sub = _rule_lines(rule, cur["keywords"].get(w, {}), _drop_ignored((baseline.get("keywords") or {}).get(w, {})))
        if sub:
            lines.append(f"【随申办·词条「{w}」】")
            lines += sub

    if cfg.get("notice"):
        curn = cur["notice"]
        oldn = baseline.get("notice")
        if oldn is not None:
            new_ids = [n for n in curn if n not in oldn]
            gone_ids = [n for n in oldn if n not in curn]
            if new_ids or gone_ids:
                lines.append("【随申办·供应预告】")
                for nid in new_ids[:8]:
                    v = curn[nid]
                    lines.append(f"  📢 新增：{v['name']}" + _fmt_detail(
                        f"地址：{v['addr']}" if v.get("addr") else "",
                        f"计划供应日：{v['supply_date']}" if v.get("supply_date") else "",
                        f"租金：{v['rent']}" if v.get("rent") else "",
                        f"电话：{v['tel']}" if v.get("tel") else ""))
                if len(new_ids) > 8:
                    lines.append(f"  …等共 {len(new_ids)} 条")
                for nid in gone_ids[:8]:
                    v = oldn[nid]
                    lines.append(f"  ➖ 移除：{v['name']}" + _fmt_detail(
                        f"地址：{v['addr']}" if v.get("addr") else "",
                        f"电话：{v['tel']}" if v.get("tel") else ""))
                if len(gone_ids) > 8:
                    lines.append(f"  …等共 {len(gone_ids)} 条移除")

    pd_lines = []
    if cfg.get("pd_updown") and has_pd:
        oldp = _drop_ignored((baseline.get("pd") or {}).get("projects") or {})
        nowp = cur["pd"]["projects"]
        new_ids = [p for p in nowp if p not in oldp]
        gone_ids = [p for p in oldp if p not in nowp]
        if new_ids or gone_ids:
            pd_lines.append("【明珠在线·上下线】")
            for p in new_ids[:8]:
                v = nowp[p]
                pd_lines.append(f"  🆕 上架：{v['name']}（可租 {v['kzts']} 套）" + _fmt_detail(
                    f"地址：{v['addr']}" if v.get("addr") else "",
                    f"电话：{v['tel']}" if v.get("tel") else "",
                    f"状态：{v['status']}" if v.get("status") else ""))
            if len(new_ids) > 8:
                pd_lines.append(f"  …等共 {len(new_ids)} 个上架")
            for p in gone_ids[:8]:
                v = oldp[p]
                pd_lines.append(f"  ❌ 下架：{v['name']}" + _fmt_detail(
                    f"地址：{v['addr']}" if v.get("addr") else "",
                    f"电话：{v['tel']}" if v.get("tel") else ""))
            if len(gone_ids) > 8:
                pd_lines.append(f"  …等共 {len(gone_ids)} 个下架")

    for rule in (cfg.get("pd_keywords", []) if has_pd else []):
        if rule.get("ignore"):
            continue
        w = (rule.get("word") or "").strip()
        if not w:
            continue
        sub = _rule_lines(rule, cur["pd"]["keywords"].get(w, {}), _drop_ignored(((baseline.get("pd") or {}).get("keywords") or {}).get(w, {})))
        if sub:
            pd_lines.append(f"【明珠·词条「{w}」】")
            pd_lines += sub
    if pd_lines:
        lines.append("")
        lines += pd_lines
    return lines, cur


def send_test_heartbeat(ssb_items, pd_items, notice_items=None):
    """按当前配置立即发送一条测试心跳（供后台按钮调用）"""
    baseline = load_state().get(HB_BASELINE_KEY)
    digest, snap = build_push_digest(ssb_items, pd_items, notice_items or [], baseline)
    lines = ["【房源监控 · 推送测试】", f"时间：{now_bj().strftime('%Y-%m-%d %H:%M')}",
             f"随申办项目 {snap['total']} ｜ 明珠在线 {len(pd_items or [])} ｜ 供应预告 {len(notice_items or [])}"]
    if digest:
        lines.append("\n━━ 变动 ━━")
        lines += digest
    else:
        lines.append("（当前设置下暂无可推送的变动）")
    msg = "\n".join(lines)
    push(msg)
    return msg


def now_bj():
    return datetime.now(timezone(timedelta(hours=8)))


USAGE_FILE = os.path.join(BASE_DIR, "data", "usage.json")


def record_usage(nreq=0, nrec=0, src="ssb"):
    try:
        path = USAGE_FILE if src == "ssb" else os.path.join(BASE_DIR, "data", "usage_pd.json")
        d = {}
        if os.path.exists(path):
            d = json.load(open(path))
        today = now_bj().strftime("%Y-%m-%d")
        e = d.setdefault(today, {"req": 0, "rec": 0})
        e["req"] += nreq
        e["rec"] += nrec
        json.dump(d, open(path, "w"))
    except Exception:
        pass


REPORT_DIR = os.path.join(BASE_DIR, "data")


def _map_ssb(items, qnaj_ids=None):
    qn = qnaj_ids or set()
    return [{"id": r.get("projectId"), "name": r.get("projectName"),
             "district": r.get("districtName") or "未知", "online": r.get("onlineFlatNum") or 0,
             "total": r.get("totalFlatNum") or 0, "rent_low": r.get("rentLow"), "rent_high": r.get("rentHigh"),
             "addr": r.get("projectLocation"), "tel": r.get("projectTel"),
             "house_type": r.get("houseTypeName"), "door_type": r.get("rentDoorTypeName"),
             "supply_start": r.get("concentRateSupplyStartDay"), "supply_end": r.get("concentRateSupplyEndDay"),
             "accept_start": r.get("concentRateAcceptStartDay"), "accept_end": r.get("concentRateAcceptEndDay"),
             "intro": r.get("projectIntroduction"),
             "qnaj": str(r.get("projectId")) in qn} for r in (items or [])]


def _map_pd(items):
    return [{"id": r.get("projectId"), "name": r.get("villageProjectName"), "district": "浦东新区",
             "kzts": r.get("kzts") or 0, "status": r.get("projectStatusName"), "addr": r.get("LOCATION"),
             "tel": r.get("lxdh"), "price": r.get("price_range"), "metro": r.get("metro_subway") or [],
             "zone": r.get("zoneName"), "supply_date": r.get("supplyDate"), "release_time": r.get("releaseTime"),
             "fylx": r.get("xmfyzts") or [], "hxphotos": r.get("hxphotos") or {}} for r in (items or [])]


def _map_notice(items):
    return [{"id": r.get("noticeId"), "name": r.get("projectName"), "addr": r.get("projectAddress"),
             "rent": r.get("planRentLevel"), "supply_date": r.get("planSupplyDate"), "tel": r.get("contact"),
             "org": r.get("orgName"), "intro": r.get("introduction")} for r in (items or [])]


def write_report(cur, pd, notice, qnaj_ids=None, daily=False):
    try:
        path = os.path.join(REPORT_DIR, "current.json")
        prev = {}
        if os.path.exists(path):
            try:
                prev = json.load(open(path))
            except Exception:
                prev = {}
        stale = {"ssb": cur is None, "pd": pd is None, "notice": notice is None}
        snap = {"date": now_bj().strftime("%Y-%m-%d"), "generated_at": now_bj().isoformat(timespec="seconds"),
                "ssb": _map_ssb(cur, qnaj_ids) if cur is not None else prev.get("ssb", []),
                "pd": _map_pd(pd) if pd is not None else prev.get("pd", []),
                "notice": _map_notice(notice) if notice is not None else prev.get("notice", []),
                "stale": stale}
        os.makedirs(REPORT_DIR, exist_ok=True)
        json.dump(snap, open(path, "w"), ensure_ascii=False)
        if daily and cur is not None:
            json.dump(snap, open(os.path.join(REPORT_DIR, snap["date"] + ".json"), "w"), ensure_ascii=False, indent=1)
        tag = "" if not any(stale.values()) else "（部分沿用上次有效数据：" + ",".join(k for k, v in stale.items() if v) + "）"
        print(f"已更新报表：随申办 {len(snap['ssb'])} / 明珠 {len(snap['pd'])} / 预告 {len(snap['notice'])}{tag}")
    except Exception as e:
        print("写报表失败：", repr(e))


def in_quiet_hours():
    h = now_bj().hour
    return QUIET_START <= h < QUIET_END


def send_wecom(text):
    try:
        r = requests.post(WEBHOOK, json={"msgtype": "text", "text": {"content": text}}, timeout=15)
        print("WeCom响应:", r.text[:200])
    except Exception as e:
        print("WeCom推送异常:", repr(e))


def send_serverchan(text):
    lines = text.splitlines()
    title = (lines[0] if lines else "房源监控")[:32].strip() or "房源监控"
    key = SERVERCHAN_KEY
    if key.startswith("sctp"):
        m = re.match(r"sctp(\d+)t", key)
        if not m:
            print("Server酱 SendKey 格式错误")
            return
        url = f"https://{m.group(1)}.push.ft07.com/send/{key}.send"
    else:
        url = f"https://sctapi.ftqq.com/{key}.send"
    try:
        r = requests.post(url, data={"title": title, "desp": text}, timeout=15)
        print("Server酱响应:", r.text[:200])
    except Exception as e:
        print("Server酱推送失败：", repr(e))


def _limit_bytes(s, n=1900):
    b = s.encode("utf-8")
    if len(b) <= n:
        return s
    return b[:n].decode("utf-8", "ignore") + "\n…（内容过多已省略）"


def send_serverchan_key(key, text):
    key = (key or "").strip()
    if not key:
        return False
    text = _limit_bytes(text)
    title = (text.splitlines()[0] if text else "房源提醒")[:32].strip() or "房源提醒"
    if key.startswith("sctp"):
        m = re.match(r"sctp(\d+)t", key)
        url = f"https://{m.group(1)}.push.ft07.com/send/{key}.send" if m else f"https://sctapi.ftqq.com/{key}.send"
    else:
        url = f"https://sctapi.ftqq.com/{key}.send"
    try:
        return requests.post(url, data={"title": title, "desp": text}, timeout=15).ok
    except Exception:
        return False


def send_wecom_key(target, text):
    target = (target or "").strip()
    if not target:
        return False
    text = _limit_bytes(text, 1800)
    try:
        return requests.post(target, json={"msgtype": "text", "text": {"content": text}}, timeout=15).ok
    except Exception:
        return False


def push_users(cur_all, pd_items, notice):
    """抓取每5分钟；普通用户只在20分钟整点触发推送(≤6/天)，admin每5分钟可推且不限次。"""
    global EXTRA_IGNORE
    try:
        import users as _U
    except Exception:
        return
    bj = now_bj()
    minute_stamp = bj.strftime("%Y-%m-%d %H:%M")
    tick20 = (bj.minute % 20 == 0)
    try:
        users_map = _U.load_users()
    except Exception:
        return
    for email, u in list(users_map.items()):
        pc = u.get("push") or {}
        key = (pc.get("serverchan") or "").strip()
        wc = (pc.get("wecom") or "").strip()
        hours = pc.get("hours") or []
        if not key and not wc:
            continue
        is_admin = (u.get("role") == "admin")
        if not is_admin and not tick20:
            continue
        if u.get("last_push_minute") == minute_stamp:
            continue
        cfg = pc.get("content")
        if not cfg and is_admin:
            cfg = PUSH
        cfg = cfg or {}
        EXTRA_IGNORE = set(str(k) for k in (cfg.get("ignore") or {}).keys())
        baseline = u.get("push_baseline")
        if not isinstance(baseline, dict) or "total" not in baseline:
            try:
                _, snap0 = build_push_digest(cur_all, pd_items, notice, None, cfg)
                _U.update_user(email, push_baseline=snap0)
            except Exception:
                pass
            EXTRA_IGNORE = set()
            continue
        try:
            digest, snap = build_push_digest(cur_all, pd_items, notice, baseline, cfg)
        except Exception as e:
            print("用户摘要生成失败:", email, repr(e))
            EXTRA_IGNORE = set()
            continue
        EXTRA_IGNORE = set()
        heartbeat = (bj.minute == 0 and bj.hour in hours)
        if not digest and not heartbeat:
            continue
        body = (f"时间：{bj.strftime('%Y-%m-%d %H:%M')}\n"
                f"随申办项目 {len(cur_all)} ｜ 明珠在线 {len(pd_items or [])} ｜ 供应预告 {len(notice or [])}")
        if digest:
            body += "\n\n━━ 变动 ━━\n" + "\n".join(digest)
        else:
            body += "\n（按你的设置本轮暂无可推送的变动）"
        if not is_admin:
            ok, n = _U.push_take(email, 6)
            if not ok:
                print(f"用户推送已达上限: {email}")
                continue
        else:
            n = 0
        text = "【房源监控 · 定时推送】\n" + body
        sent = False
        if key:
            sent = send_serverchan_key(key, text) or sent
        if wc:
            sent = send_wecom_key(wc, text) or sent
        if sent:
            _U.update_user(email, last_push_minute=minute_stamp, push_baseline=snap)
            print(f"用户推送已发送: {email}" + ("" if is_admin else f" ({n}/6)"))


def push(text, heartbeat=False):
    text = _limit_bytes(text)
    if SUPPRESS_PUSH:
        print("[静默-不推送] " + text.splitlines()[0][:60])
        return
    sent = False
    if WEBHOOK:
        send_wecom(text)
        sent = True
    if SERVERCHAN_KEY and (not heartbeat or SERVERCHAN_HEARTBEAT):
        send_serverchan(text)
        sent = True
    if not sent:
        try:
            import users as _U
            for _email, _u in _U.load_users().items():
                if _u.get("role") == "admin":
                    _k = (_u.get("push") or {}).get("serverchan") or ""
                    if _k:
                        send_serverchan_key(_k, text)
                        sent = True
        except Exception:
            pass
    if not sent:
        print("[no channel] " + text)


def diff(state, cur):
    cur_map = {str(it["projectId"]): it for it in cur}
    old = project_items(state)
    new, inc, dec, gone, renamed = [], [], [], [], []
    for pid, it in cur_map.items():
        if pid in IGNORE:
            continue
        online = it.get("onlineFlatNum") or 0
        prev = old.get(pid)
        if prev is None:
            new.append((it, None, online))
        else:
            po = prev.get("online", 0)
            if online > po:
                inc.append((it, po, online))
            elif online < po:
                dec.append((it, po, online))
            oldname = prev.get("name")
            if oldname and (it.get("projectName") or "") != oldname:
                renamed.append((it, oldname))
    for pid, prev in old.items():
        if pid in IGNORE:
            continue
        if pid not in cur_map:
            gone.append(prev)
    return new, inc, dec, gone, renamed


def update_state(state, cur):
    for k in list(state.keys()):
        if not str(k).startswith("__"):
            del state[k]
    for it in cur:
        state[str(it["projectId"])] = {
            "online": it.get("onlineFlatNum") or 0,
            "total": it.get("totalFlatNum") or 0,
            "name": it.get("projectName"),
        }


def pd_diff(state, cur):
    old = state.get(PD_PROJECTS_KEY, {})
    cur_map = {str(it["projectId"]): it for it in cur}
    new, gone, renamed = [], [], []
    for pid, it in cur_map.items():
        if pid not in old:
            new.append(it)
        else:
            oldname = old[pid].get("name")
            if oldname and (it.get("villageProjectName") or "") != oldname:
                renamed.append((it, oldname))
    for pid, prev in old.items():
        if pid not in cur_map:
            gone.append(prev)
    return new, gone, renamed


def pd_update(state, cur):
    d = {}
    for it in cur:
        d[str(it["projectId"])] = {
            "name": it.get("villageProjectName"),
            "location": it.get("LOCATION"),
            "phone": it.get("lxdh"),
            "status": it.get("projectStatusName"),
            "kzts": it.get("kzts") or 0,
        }
    state[PD_PROJECTS_KEY] = d


def section(title, lines):
    if not lines:
        return ""
    return f"\n━━ {title} ━━\n" + "\n".join(lines) + "\n"


def sb_change_lines(new, inc, dec, gone, renamed):
    lines = []
    kw_new = [it for it, _, _ in new if is_keyword(it.get("projectName"))]
    if kw_new:
        lines.append("🔔 关键字新房源（含 " + "/".join(
            sorted({k for it in kw_new for k in match_keyword(it.get('projectName'))})) + "）：")
        for it in kw_new:
            lines.append(f"⭐ {it['projectName']}：在线 {it.get('onlineFlatNum')} 套（共 {it.get('totalFlatNum')}）")
    if new:
        lines.append(f"🆕 新增项目（{len(new)}）")
        for it, _, now in new:
            lines.append(f"{star(it['projectName'])} {it['projectName']}：在线 {now} 套")
    if inc:
        lines.append(f"➕ 房源增加（{len(inc)}）")
        for it, po, now in inc:
            lines.append(f"{star(it['projectName'])} {it['projectName']}：{po} → {now}")
    if dec:
        lines.append(f"➖ 房源减少（{len(dec)}）")
        for it, po, now in dec:
            lines.append(f"{star(it['projectName'])} {it['projectName']}：{po} → {now}")
    if renamed:
        lines.append(f"✏️ 项目改名（{len(renamed)}）")
        for it, oldname in renamed:
            lines.append(f"{star(it['projectName'])} {oldname} → {it['projectName']}")
    if gone:
        lines.append(f"❌ 下架/消失（{len(gone)}）")
        for prev in gone:
            lines.append(f"・ {prev.get('name')}")
    return lines


def sb_heartbeat_lines(cur):
    total_online = sum((it.get("onlineFlatNum") or 0) for it in cur)
    hits = [it for it in cur if is_keyword(it.get("projectName"))]
    lines = [f"项目数：{len(cur)} 个 ｜ 在线房源：{total_online} 套", "关键字："]
    if hits:
        for it in sorted(hits, key=lambda x: -(x.get("onlineFlatNum") or 0)):
            tag = "（已忽略）" if str(it["projectId"]) in IGNORE else ""
            lines.append(f"⭐ {it['projectName']}：{it.get('onlineFlatNum')} 套{tag}")
    else:
        lines.append("  （暂无命中）")
    return lines


def pd_change_lines(new, gone, renamed):
    lines = []
    if new:
        lines.append(f"🆕 新增房源（{len(new)}）")
        for it in new:
            lines.append(f"・ {it.get('villageProjectName')}")
            lines.append(f"   地址：{it.get('LOCATION')}")
            lines.append(f"   电话：{it.get('lxdh')}")
            lines.append(f"   状态：{it.get('projectStatusName')}，可租 {it.get('kzts')} 套")
    if renamed:
        lines.append(f"✏️ 项目改名（{len(renamed)}）")
        for it, oldname in renamed:
            lines.append(f"・ {oldname} → {it.get('villageProjectName')}")
            lines.append(f"   地址：{it.get('LOCATION')}")
            lines.append(f"   电话：{it.get('lxdh')}")
    if gone:
        lines.append(f"➖ 减少房源（{len(gone)}）")
        for prev in gone:
            lines.append(f"・ {prev.get('name')}")
            lines.append(f"   地址：{prev.get('location')}")
            lines.append(f"   电话：{prev.get('phone')}")
    return lines


def pd_heartbeat_lines(pd):
    return [f"房源项目数：{len(pd)} 个"]


def notice_diff(state, cur):
    old = state.get(NOTICE_KEY, {})
    cur_map = {str(n["noticeId"]): n for n in cur}
    new = [n for pid, n in cur_map.items() if pid not in old]
    removed = [old[pid] for pid in old if pid not in cur_map]
    return new, removed


def notice_update(state, cur):
    state[NOTICE_KEY] = {str(n["noticeId"]): {
        "name": n.get("projectName"),
        "supplyDate": n.get("planSupplyDate"),
        "address": n.get("projectAddress"),
        "rent": n.get("planRentLevel"),
        "contact": n.get("contact"),
    } for n in cur}


def notice_change_lines(new, removed):
    lines = []
    if new:
        lines.append(f"📢 新增供应预告（{len(new)}）")
        for n in new:
            lines.append(f"・ {n.get('projectName')}")
            lines.append(f"   地址：{n.get('projectAddress')}")
            lines.append(f"   计划供应日：{n.get('planSupplyDate')}｜租金：{n.get('planRentLevel')}")
            lines.append(f"   电话：{n.get('contact')}")
    if removed:
        lines.append(f"➖ 预告移除（{len(removed)}）")
        for prev in removed:
            lines.append(f"・ {prev.get('name')}")
    return lines


def notice_heartbeat_lines(cur):
    lines = [f"供应预告：{len(cur)} 条"]
    for n in sorted(cur, key=lambda x: str(x.get("planSupplyDate") or "")):
        lines.append(f"・ {n.get('projectName')}｜{n.get('planSupplyDate')}｜{n.get('projectAddress')}")
    return lines


def _err_keys(key):
    return (FAIL_SB, NEXT_SB) if key == ERR_SB else (FAIL_PD, NEXT_PD)


def _mark_ok(state, key):
    fk, nk = _err_keys(key)
    for k in (key, fk, nk):
        state.pop(k, None)


def notify_err(state, key, text, is_login=False):
    """连续失败 3 次才提醒；同一轮故障最多提醒 3 次（3/6/9 次失败时）。"""
    fk, nk = _err_keys(key)
    fail = int(state.get(fk, 0)) + 1
    state[fk] = fail
    nxt = int(state.get(nk, 3) or 3)
    total = int(state.get(NOTIFY_TOTAL, 0))
    if fail >= 3 and fail >= nxt and total < 3:
        label = "随申办" if key == ERR_SB else "明珠在线"
        kind = "无法登录" if is_login else "获取数据失败"
        push(f"{text}\n（{label}{kind}，已连续 {fail} 次；第 {total + 1}/3 次提醒）")
        state[nk] = fail + 3
        state[NOTIFY_TOTAL] = total + 1
    state[key] = text
    save_state(state)


def _maybe_recover(state, sb_ok, pd_ok, pd_configured):
    healthy = sb_ok and (pd_ok or not pd_configured)
    total = int(state.get(NOTIFY_TOTAL, 0))
    if not healthy:
        return
    if total > 0:
        push("✅ 监控已恢复正常。")
    for k in (ERR_SB, ERR_PD, FAIL_SB, FAIL_PD, NEXT_SB, NEXT_PD, NOTIFY_TOTAL):
        state.pop(k, None)
    save_state(state)


def run_once(report=False):
    global SUPPRESS_PUSH
    state = load_state()
    bj = now_bj()
    reload_schedule()
    maybe_switch_back(bj)
    SUPPRESS_PUSH = in_quiet_hours() and not FORCE_HEARTBEAT

    cur_all = None
    try:
        cur_all = fetch_all()
    except RateLimitError as e:
        print("随申办限流：", e)
        notify_err(state, ERR_SB, "⚠️ 随申办当日查询次数已用完（每日上限），将于次日 00:00 恢复；监控在此期间无法更新。")
    except AuthError as e:
        print("随申办 Cookie 失效：", e)
        notify_err(state, ERR_SB, "⚠️ 随申办登录信息已失效，请重新登录随申办抓取新的 Cookie 并更新 Secret「SSB_COOKIE」。", is_login=True)
    except Exception as e:
        print("随申办抓取失败：", repr(e))
        notify_err(state, ERR_SB, f"⚠️ 随申办获取数据失败：{type(e).__name__}: {e}")

    keepalive_backups()

    pd = None
    pd_configured = bool(PD_USER or PD_COOKIE)
    if pd_configured:
        try:
            pd = fetch_pd(state)
        except PdAuthError as e:
            print("明珠在线会话失效且自动登录失败：", e)
            notify_err(state, ERR_PD, f"⚠️ 明珠在线自动登录失败：{e}", is_login=True)
        except Exception as e:
            print("明珠在线抓取失败：", repr(e))
            notify_err(state, ERR_PD, f"⚠️ 明珠在线获取数据失败：{type(e).__name__}: {e}")
    if pd is not None:
        record_usage(2, len(pd), "pd")

    notice = None
    if cur_all is not None:
        try:
            notice = fetch_notice()
        except Exception as e:
            print("预告抓取失败：", repr(e))

    qnaj_ids = None
    if cur_all is not None:
        try:
            qnaj_ids = fetch_qnaj()
        except Exception as e:
            print("青年安居抓取失败：", repr(e))

    sb_ok = cur_all is not None
    pd_ok = (not pd_configured) or (pd is not None)
    if sb_ok:
        _mark_ok(state, ERR_SB)
    if pd_configured and pd is not None:
        _mark_ok(state, ERR_PD)
    _maybe_recover(state, sb_ok, pd_ok, pd_configured)

    kw_cur = [x for x in cur_all if is_keyword(x.get("projectName"))] if cur_all is not None else None

    scope = f"kw:{DISTRICT_ID}"
    if state.get(SCOPE_KEY) != scope:
        for k in list(state.keys()):
            if not str(k).startswith("__"):
                del state[k]

    sb_baseline = not project_items(state)
    pd_baseline = not state.get(PD_PROJECTS_KEY)
    notice_baseline = not state.get(NOTICE_KEY)

    if FORCE_HEARTBEAT:
        lines = ["【房源监控 · 测试心跳】", f"时间：{bj.strftime('%Y-%m-%d %H:%M')}"]
        if cur_all:
            lines += [section(f"随申办（{DISTRICT_NAME}·关键字）", sb_heartbeat_lines(kw_cur or []))]
            if notice:
                lines += [section("随申办·供应预告", notice_heartbeat_lines(notice))]
            if pd:
                lines += [section("明珠在线", pd_heartbeat_lines(pd))]
        else:
            lines = ["【房源监控 · 测试心跳】无数据（可能登录失效）"]
        push("\n".join(lines))
        if kw_cur is not None:
            update_state(state, kw_cur)
        if notice is not None:
            notice_update(state, notice)
        if pd is not None:
            pd_update(state, pd)
        state[SCOPE_KEY] = scope
        save_state(state)
        print("已按测试开关强制发送心跳")
        return

    change_sections = ""
    if kw_cur is not None:
        if not sb_baseline:
            sb_lines = sb_change_lines(*diff(state, kw_cur))
            change_sections += section(f"随申办（{DISTRICT_NAME}·关键字）", sb_lines)
        update_state(state, kw_cur)

    if notice is not None:
        if not notice_baseline:
            new_n, removed_n = notice_diff(state, notice)
            change_sections += section("随申办·供应预告", notice_change_lines(new_n, removed_n))
        notice_update(state, notice)

    if pd is not None:
        if not pd_baseline:
            new, gone, renamed = pd_diff(state, pd)
            pd_lines = pd_change_lines(new, gone, renamed)
            change_sections += section("明珠在线", pd_lines)
        pd_update(state, pd)

    if sb_baseline and pd_baseline:
        print("首次运行，建立基线")

    stamp = bj.strftime("%Y-%m-%d %H")
    if cur_all is not None:
        push_users(cur_all, pd, notice)

    state[SCOPE_KEY] = scope
    save_state(state)

    if report:
        write_report(cur_all, pd, notice, qnaj_ids, daily=(bj.hour == 12 and bj.minute == 0))


def is_day(bj):
    return DAY_START <= bj.hour < DAY_END


def is_scheduled(bj):
    """白天按 DAY_STEP、夜间按 NIGHT_STEP 抓取"""
    step = DAY_STEP if is_day(bj) else NIGHT_STEP
    return bool(step) and bj.minute % step == 0


def is_report_time(bj):
    """白天每 REPORT_STEP 分钟更新一次报表"""
    return is_day(bj) and bj.minute % REPORT_STEP == 0


def should_report(bj):
    """仅白天按报表间隔写报表；夜间只保活，不更新报表。"""
    return is_report_time(bj)


def reload_schedule():
    global DAY_START, DAY_END, DAY_STEP, NIGHT_STEP, BACKUP_PING_MIN, SWITCH_BACK_HOUR
    try:
        c = _cfgmod.load()
    except Exception:
        return
    DAY_START = int(c.get("day_start", DAY_START))
    DAY_END = int(c.get("day_end", DAY_END))
    DAY_STEP = max(1, int(c.get("day_step", DAY_STEP)))
    NIGHT_STEP = max(1, int(c.get("night_step", NIGHT_STEP)))
    BACKUP_PING_MIN = max(1, int(c.get("backup_ping_min", BACKUP_PING_MIN)))
    SWITCH_BACK_HOUR = int(c.get("switch_back_hour", SWITCH_BACK_HOUR))


def maybe_switch_back(bj):
    if bj.hour == SWITCH_BACK_HOUR and bj.minute == 0:
        acct = read_account()
        if int(acct.get("preferred", 0) or 0) != 0:
            acct["preferred"] = 0
            write_account(acct)
            print("到切回时间，恢复优先使用主号")


def run_loop():
    last = None
    while True:
        try:
            bj = now_bj()
            key = bj.strftime("%Y-%m-%d %H:%M")
            if key != last and is_scheduled(bj):
                last = key
                run_once(report=should_report(bj))
                print(bj.strftime("%Y-%m-%d %H:%M:%S"), "本轮完成", flush=True)
        except Exception as e:
            print("循环异常：", repr(e))
        time.sleep(20)


def main():
    if not COOKIE:
        print("错误：未设置环境变量 SSB_COOKIE")
        sys.exit(1)
    if "--once" in sys.argv:
        run_once()
    else:
        run_loop()


if __name__ == "__main__":
    main()
