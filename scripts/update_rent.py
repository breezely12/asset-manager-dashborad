#!/usr/bin/env python3
"""서울 8개 구 빌라·다가구 전월세 실거래 12개월치를 받아 rent.json 을 만든다.

.github/workflows/rent-data.yml 이 매일 실행하고, 결과를 rent-data 브랜치에 올린다.
인증키는 저장소 비밀값 DATA_GO_KR_KEY 로만 받는다. 화면은 gh-pages 브랜치의 rent.html.
국토부 서버가 가끔 응답을 끊으므로 실패한 구간(유형·구·월)은 뒤로 미뤄 다시 받고, 끝내 못 받은
구간만 직전 데이터로 채운다. 못 받은 구간이 많거나 건수가 이상하면 실패로 끝내 이전 데이터를 둔다.
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

API = os.environ.get("RENT_API_BASE") or "https://apis.data.go.kr/1613000"
MONTHS = 12
RETRIES = 3
PASS_WAITS = (0, 60, 180, 300)  # 실패한 구간만 모아 이만큼 쉬고 다시 시도 (초)
MAX_REUSED = 40  # 전체 192구간 중 직전 데이터로 채워도 되는 최대 수
WAIT = float(os.environ.get("RENT_WAIT") or 2)
MIN_ROWS = int(os.environ.get("RENT_MIN_ROWS") or 50000)  # 평소 약 87,000건


# 구를 더하려면 법정동코드 앞 5자리를 추가하세요.
GU = {"11140": "중구", "11110": "종로구", "11170": "용산구", "11440": "마포구",
      "11410": "서대문구", "11680": "강남구", "11650": "서초구", "11710": "송파구"}
KIND = {"RH": "빌라", "SH": "다가구"}  # RH 연립·다세대, SH 단독·다가구
PER_PAGE = 1000


class ApiError(Exception):
    def __init__(self, msg, fatal=False):
        super().__init__(msg)
        self.fatal = fatal


def http_get(url):
    # 주소(키 포함)는 표준입력으로 넘겨 프로세스 목록에 남지 않게 함.
    p = subprocess.run(["curl", "-sS", "-m", "40", "-w", "\n%{http_code}", "-K", "-"],
                       input=('url = "%s"\n' % url).encode(), capture_output=True)
    if p.returncode != 0:
        raise ApiError("공공데이터 서버에 연결하지 못했어요 (curl %d)." % p.returncode)
    body, _, code = p.stdout.rpartition(b"\n")
    return int(code or 0), body


def explain(code, text):
    t = text.upper()
    if "LIMITED_NUMBER" in t and "PER_SECOND" not in t:
        return ApiError("오늘 호출 한도를 다 썼어요. 내일 다시 받아 주세요.", True)
    if "NOT_REGISTERED" in t or "SERVICE_KEY_IS_NULL" in t or code == 401:
        return ApiError("인증키가 등록되지 않았다고 나와요. 키를 다시 확인해 주세요. "
                        "방금 신청했다면 반영까지 시간이 걸릴 수 있어요.", True)
    if "DENIED" in t or "FORBIDDEN" in t or code == 403:
        return ApiError("이 API의 활용신청이 확인되지 않아요. 두 API를 모두 신청했는지 확인해 주세요.", True)
    if "EXPIRED" in t:
        return ApiError("인증키 사용 기한이 지났어요. 공공데이터포털에서 연장해 주세요.", True)
    return ApiError("서버 응답 오류 (HTTP %d)" % code)


def num(s):
    s = (s or "").replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def parse(xml_bytes, code, kind, gu):
    text = xml_bytes.decode("utf-8", "replace")
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        raise explain(code, text)
    rc = (root.findtext(".//resultCode") or "").strip()
    if root.tag != "response" or code != 200 or rc.strip("0") != "" or rc == "":
        raise explain(code, text)
    rows = []
    items = root.findall(".//item")
    for it in items:
        g = lambda k: (it.findtext(k) or "").strip()
        area = num(g("excluUseAr") if kind == "RH" else g("totalFloorAr"))
        dep, rent = num(g("deposit")), num(g("monthlyRent"))
        y, m, d = num(g("dealYear")), num(g("dealMonth")), num(g("dealDay"))
        if not area or dep is None or rent is None or not (y and m and d):
            continue
        rows.append({"k": kind, "g": gu, "u": g("umdNm"), "n": g("mhouseNm"), "j": g("jibun"),
                     "a": round(area, 2), "t": "%04d-%02d-%02d" % (y, m, d),
                     "d": dep, "r": rent, "f": g("floor"), "b": g("buildYear"), "c": g("contractType")})
    return rows, len(items), int(num(root.findtext(".//totalCount")) or 0)


def fetch_month(key, kind, gu, ym):
    svc = "RTMSDataSvc%sRent" % kind
    rows, seen, page = [], 0, 1
    while True:
        q = urllib.parse.urlencode({"serviceKey": key, "LAWD_CD": gu, "DEAL_YMD": ym,
                                    "pageNo": page, "numOfRows": PER_PAGE})
        url = "%s/%s/get%s?%s" % (API, svc, svc, q)
        for attempt in range(RETRIES):
            try:
                code, body = http_get(url)
                got, count, total = parse(body, code, kind, gu)
                break
            except ApiError as e:
                if e.fatal or attempt == RETRIES - 1:
                    raise
                time.sleep(min(60, WAIT * 2 ** attempt))
        rows += got
        seen += count
        if count == 0 or seen >= total:
            if seen < total:
                raise ApiError("자료가 중간에 끊겼어요.")
            return rows
        page += 1


def months_back(n):
    t = dt.date.today()
    i = t.year * 12 + t.month - 1
    return ["%04d%02d" % ((i - k) // 12, (i - k) % 12 + 1) for k in range(n)]


def compact(v):
    return int(v) if isinstance(v, float) and v == int(v) else v


def load_prev(path):
    """직전 데이터를 구간별로 나눈다. 담고 있던 달이 아니면 None 을 돌려주는 함수를 반환."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        t = dt.datetime.fromtimestamp(data[0]["at"])
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return lambda job: None
    now = t.year * 12 + t.month - 1
    covered = {"%04d%02d" % ((now - n) // 12, (now - n) % 12 + 1) for n in range(MONTHS)}
    parts = {}
    for r in data[1:]:
        parts.setdefault((r[0], r[1], r[5][:7].replace("-", "")), []).append(r)
    return lambda job: parts.get(job, []) if job[2] in covered else None


def main(path, prev_path):
    key = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
    if "%" in key:
        key = urllib.parse.unquote(key)
    if not re.fullmatch(r"[A-Za-z0-9+/=_\-]{20,200}", key):
        sys.exit("DATA_GO_KR_KEY 비밀값이 없거나 형식이 맞지 않습니다.")
    jobs = [(k, g, ym) for ym in months_back(MONTHS) for g in GU for k in KIND]
    done, left, stop = {}, jobs, []

    def one(job):
        if stop:
            return
        try:
            done[job] = [[compact(x[c]) for c in "kgunatdrfbc"] for x in fetch_month(key, *job)]
        except ApiError as e:
            if e.fatal:
                stop.append(str(e))

    for n, wait in enumerate(PASS_WAITS, 1):
        time.sleep(wait * WAIT / 2)
        with ThreadPoolExecutor(2) as ex:
            list(ex.map(one, left))
        if stop:
            sys.exit("수집 실패, 이전 데이터를 유지합니다. %s" % stop[0])
        left = [j for j in jobs if j not in done]
        print("%d차: 남은 구간 %d개" % (n, len(left)), flush=True)
        if not left:
            break
    prev = load_prev(prev_path)
    for job in left:
        old = prev(job)
        if old is None or len(left) > MAX_REUSED:
            sys.exit("수집 실패, 이전 데이터를 유지합니다. 못 받은 구간 %d개 (예: %s %s %s)"
                     % (len(left), GU[job[1]], KIND[job[0]], job[2]))
        done[job] = old
    rows = [r for j in jobs for r in done[j]]
    if len(rows) < MIN_ROWS:
        sys.exit("건수가 너무 적어 중단합니다: %d건" % len(rows))
    head = {"at": time.time(), "missing": 0, "reused": len(left), "gu": GU, "kind": KIND, "demo": False}
    with open(path, "w", encoding="utf-8") as f:
        f.write("[" + ",\n".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in [head] + rows) + "]")
    print("%d건 저장, 직전 데이터로 채운 구간 %d개" % (len(rows), len(left)))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
