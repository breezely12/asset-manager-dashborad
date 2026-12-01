"""가계부 1년치(뱅크샐러드 2025.12~2026.11) 대시보드 가져오기.
사용법:
  python3 import_ledger.py            # 미리보기(아무것도 안 바꿈)
  python3 import_ledger.py --apply    # 백업 후 실제 입력
  python3 import_ledger.py --rollback # 이번에 넣은 건만 삭제
"""
import json, sys, os, time, urllib.request
from collections import Counter
BASE = os.environ.get("DASH", "http://34.50.45.64:8000")
HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "imported_ids.json")

def req(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=60) as resp:
        raw = resp.read()
    return raw

def key(t):
    return (t["date"][:10], t["type"], round(float(t["amount"])))

if "--rollback" in sys.argv:
    ids = json.load(open(LOG))
    for i in ids:
        req("DELETE", f"/api/transactions/{i}")
    print(f"삭제 완료: {len(ids)}건")
    sys.exit()

rows = json.load(open(os.path.join(HERE, "ledger_import.json")))
existing = json.loads(req("GET", "/api/transactions?kind=ledger")) + json.loads(req("GET", "/api/transactions?kind=investment"))
print(f"기존 거래: {len(existing)}건 (기간 {min(t['date'] for t in existing)} ~ {max(t['date'] for t in existing)})" if existing else "기존 거래 0건")
pool = Counter(key(t) for t in existing)
new, dup = [], 0
for r in rows:
    k = key(r)
    if pool[k] > 0:
        pool[k] -= 1; dup += 1
    else:
        new.append(r)
# 기존 분류 우선: 기존 내역에서 같은 내용(메모)이 쓰인 분류가 있으면 그 분류를 따름
def norm(m):
    m = (m or "").strip()
    for pre in ("[용도확인] ", "[배달] ", "[보증금·정산 추정, 합계 제외] "):
        m = m.replace(pre, "")
    return m
votes = {}
for t in existing:
    if t.get("kind") == "ledger" and norm(t.get("memo")):
        votes.setdefault((norm(t["memo"]), t["type"]), Counter())[t["category"]] += 1
relabel = 0
for r in new:
    v = votes.get((norm(r["memo"]), r["type"]))
    if v:
        cat = v.most_common(1)[0][0]
        if cat != r["category"]:
            r["category"] = cat; relabel += 1
print(f"기존 분류를 따라 바꾼 건: {relabel}건")
print(f"가져올 파일: {len(rows)}건 / 기존과 겹침(날짜·유형·금액 같음): {dup}건 / 새로 넣을 것: {len(new)}건")
print("새로 넣을 월별 건수:", dict(sorted(Counter(r['date'][:7] for r in new).items())))
if "--apply" not in sys.argv:
    print("미리보기만 했습니다. 실제 입력은 --apply"); sys.exit()

ts = time.strftime("%Y%m%d-%H%M%S")
bk = os.path.join(HERE, f"backup_before_import_{ts}.db")
data = req("GET", "/api/backup/download")
open(bk, "wb").write(data)
assert len(data) > 10000, "백업 파일이 너무 작습니다. 중단합니다."
print(f"백업 저장: {bk} ({len(data):,} bytes)")
ids = []
for n, r in enumerate(new, 1):
    ids.append(json.loads(req("POST", "/api/transactions", r))["id"])
    if n % 200 == 0:
        json.dump(ids, open(LOG, "w")); print(f"  {n}/{len(new)}")
json.dump(ids, open(LOG, "w"))
print(f"입력 완료: {len(ids)}건 (되돌리기: --rollback)")
