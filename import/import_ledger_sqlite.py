"""서버에서 직접 SQLite에 가계부 넣기 (API 로그인 불필요).
사용법 (대시보드 저장소 루트에서):
  python3 import/import_ledger_sqlite.py            # 미리보기
  python3 import/import_ledger_sqlite.py --apply    # DB 파일 백업 후 입력
  python3 import/import_ledger_sqlite.py --rollback # 이번에 넣은 건만 삭제
"""
import json, sys, os, time, shutil, sqlite3
from collections import Counter
HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("DB", os.path.join(HERE, "..", "data", "asset_manager.db"))
LOG = os.path.join(HERE, "imported_ids.json")
conn = sqlite3.connect(DB); conn.row_factory = sqlite3.Row

if "--rollback" in sys.argv:
    ids = json.load(open(LOG))
    conn.executemany("DELETE FROM transactions WHERE id=?", [(i,) for i in ids]); conn.commit()
    print(f"삭제 완료: {len(ids)}건"); sys.exit()

def key(t): return (t["date"][:10], t["type"], round(float(t["amount"])))
def norm(m):
    m = (m or "").strip()
    for pre in ("[용도확인] ", "[배달] ", "[보증금·정산 추정, 합계 제외] "):
        m = m.replace(pre, "")
    return m

rows = json.load(open(os.path.join(HERE, "ledger_import.json")))
existing = [dict(r) for r in conn.execute("SELECT * FROM transactions")]
print(f"DB: {os.path.abspath(DB)}")
print(f"기존 거래: {len(existing)}건" + (f" (기간 {min(t['date'] for t in existing)} ~ {max(t['date'] for t in existing)})" if existing else ""))
pool = Counter(key(t) for t in existing)
new, dup = [], 0
for r in rows:
    k = key(r)
    if pool[k] > 0: pool[k] -= 1; dup += 1
    else: new.append(r)
votes = {}
for t in existing:
    if t.get("kind") == "ledger" and norm(t.get("memo")):
        votes.setdefault((norm(t["memo"]), t["type"]), Counter())[t["category"]] += 1
relabel = 0
for r in new:
    v = votes.get((norm(r["memo"]), r["type"]))
    if v:
        cat = v.most_common(1)[0][0]
        if cat != r["category"]: r["category"] = cat; relabel += 1
print(f"기존 분류를 따라 바꾼 건: {relabel}건")
print(f"가져올 파일: {len(rows)}건 / 기존과 겹침(날짜·유형·금액 같음): {dup}건 / 새로 넣을 것: {len(new)}건")
print("새로 넣을 월별 건수:", dict(sorted(Counter(r['date'][:7] for r in new).items())))
if "--apply" not in sys.argv:
    print("미리보기만 했습니다. 실제 입력은 --apply"); sys.exit()
bk = os.path.join(os.path.dirname(os.path.abspath(DB)), f"backup_before_import_{time.strftime('%Y%m%d-%H%M%S')}.db")
src = sqlite3.connect(bk); conn.backup(src); src.close()
assert os.path.getsize(bk) > 10000, "백업 실패"
print(f"백업 저장: {bk} ({os.path.getsize(bk):,} bytes)")
ids = []
for r in new:
    cur = conn.execute("INSERT INTO transactions (date, type, category, amount, memo, kind, payment_method, count_in_total) VALUES (?,?,?,?,?,?,?,?)",
        (r["date"], r["type"], r["category"], r["amount"], r["memo"], r["kind"], r["payment_method"], int(r["count_in_total"])))
    ids.append(cur.lastrowid)
conn.commit(); json.dump(ids, open(LOG, "w"))
print(f"입력 완료: {len(ids)}건 (되돌리기: --rollback)")
