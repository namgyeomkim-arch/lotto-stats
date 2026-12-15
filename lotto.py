#!/usr/bin/env python3
"""로또 6/45 통계 기반 번호 추천 프로그램.

사용법:
    python lotto.py                        # 브라우저 화면 열기 (더블클릭 실행과 같음)
    python lotto.py update                 # 역대 당첨번호 받기 / 새 회차만 추가
    python lotto.py stats [--recent 50]    # 통계 보기
    python lotto.py recommend [-n 5]       # 번호 추천
    python lotto.py backtest [--rounds 200]  # 추천 전략을 과거 데이터로 검증

주의: 로또 추첨은 매 회 독립적인 무작위 추첨입니다. 과거 통계로 다음 회차의
당첨 확률을 높일 수는 없습니다(모든 조합의 1등 확률은 1/8,145,060로 같음).
이 프로그램은 통계를 '참고해서 재미있게' 번호를 고르는 도구입니다.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import re
import sys
import time
import http.server
import threading
import urllib.error
import urllib.parse
import webbrowser
import urllib.request
from datetime import datetime, timedelta, timezone
from collections import Counter
from pathlib import Path

BASE = "https://www.dhlottery.co.kr"
DATA_FILE = Path(__file__).resolve().parent / "data" / "lotto.csv"
FIELDS = ["round", "date", "n1", "n2", "n3", "n4", "n5", "n6", "bonus",
          "first_winners", "first_prize"]
NUMS = range(1, 46)
TOTAL_COMBOS = math.comb(45, 6)  # 8,145,060

HEADERS = {
    "User-Agent": "Mozilla/5.0 (lotto-stats)",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": f"{BASE}/lt645/result",
    "Accept": "application/json",
}


# ---------------------------------------------------------------- 데이터 수집

def _get(url: str) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read().decode("utf-8")
    except urllib.error.URLError as e:
        if "CERTIFICATE_VERIFY_FAILED" in str(e):
            raise RuntimeError(
                "인증서 오류입니다. Mac이라면 '응용 프로그램 > Python 3.x' 폴더의 "
                "'Install Certificates.command'를 더블클릭해 한 번 실행한 뒤 다시 시도하세요.") from e
        raise


def latest_round() -> int:
    html = _get(f"{BASE}/lt645/result")
    m = re.search(r'id="opt_val"\s+value="(\d+)"', html)
    if not m:
        raise RuntimeError("최신 회차를 찾지 못했습니다 (사이트 구조 변경 가능성).")
    return int(m.group(1))


def fetch_page(query: str) -> list[dict]:
    """center: 지정 회차 포함 최대 10개 / older: 커서 회차보다 이전 최대 10개."""
    url = f"{BASE}/lt645/selectPstLt645InfoNew.do?{query}"
    for attempt in range(6):
        try:
            data = json.loads(_get(url))
            return data["data"]["list"]
        except Exception:
            if attempt == 5:
                raise
            time.sleep(min(2 ** attempt, 15))   # 서버가 가끔 연결을 끊음 → 잠시 후 재시도
    return []


def to_row(item: dict) -> dict:
    d = item["ltRflYmd"]
    return {
        "round": int(item["ltEpsd"]),
        "date": f"{d[:4]}-{d[4:6]}-{d[6:]}",
        **{f"n{i}": int(item[f"tm{i}WnNo"]) for i in range(1, 7)},
        "bonus": int(item["bnsWnNo"]),
        "first_winners": int(item.get("rnk1WnNope") or 0),
        "first_prize": int(item.get("rnk1WnAmt") or 0),
    }


def load_draws() -> list[dict]:
    if not DATA_FILE.exists():
        return []
    with DATA_FILE.open(encoding="utf-8") as f:
        rows = [{k: (v if k == "date" else int(v)) for k, v in r.items()}
                for r in csv.DictReader(f)]
    return sorted(rows, key=lambda r: r["round"])


def save_draws(rows: list[dict]) -> None:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    with DATA_FILE.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: r["round"]))


def cmd_update(args) -> None:
    rows = {r["round"]: r for r in load_draws()}
    latest = latest_round()
    missing = set(range(1, latest + 1)) - set(rows)
    if not missing:
        print(f"이미 최신입니다. ({latest}회까지 {len(rows)}개 회차)")
        return
    print(f"보유 {len(rows)}개 회차 / 최신 {latest}회 → {len(missing)}개 회차 다운로드")
    # 빠진 회차 중 가장 최근 것부터 아래로 내려가며 받는다 (중단돼도 다시 실행하면 이어받음)
    query = f"srchDir=center&srchLtEpsd={max(missing)}"
    while missing:
        try:
            batch = fetch_page(query)
        except Exception as e:
            print(f"\n서버 응답 오류로 중단: {e}\n받은 데이터는 저장됐습니다. 다시 실행하면 이어서 받습니다.")
            break
        before = len(missing)
        for item in batch:
            r = to_row(item)
            rows[r["round"]] = r
            missing.discard(r["round"])
        if not batch or len(missing) == before:
            break                           # 진전 없음 → 무한루프 방지
        save_draws(list(rows.values()))
        if not missing:
            break
        cursor = min(int(i["ltEpsd"]) for i in batch)
        if max(missing) >= cursor:          # 커서 위쪽에 빠진 회차가 남아 있으면 그쪽으로 이동
            query = f"srchDir=center&srchLtEpsd={max(missing)}"
        else:
            query = f"srchDir=older&srchCursorLtEpsd={cursor}"
        print(f"\r  {cursor}회까지 받음... (남은 회차 {len(missing)})", end="", flush=True)
        time.sleep(0.3)
    print()
    missing = sorted(set(range(1, latest + 1)) - set(rows))
    print(f"저장 완료: {DATA_FILE} ({len(rows)}개 회차)")
    if missing:
        print(f"경고: 누락된 회차 {missing[:20]}{'...' if len(missing) > 20 else ''}")


# ---------------------------------------------------------------- 통계

def numbers(r: dict) -> list[int]:
    return [r[f"n{i}"] for i in range(1, 7)]


def frequency(draws: list[dict]) -> Counter:
    c = Counter({n: 0 for n in NUMS})
    for r in draws:
        c.update(numbers(r))
    return c


def gaps(draws: list[dict]) -> dict[int, int]:
    """번호별로 마지막 출현 후 몇 회차가 지났는지."""
    last = {n: None for n in NUMS}
    for idx, r in enumerate(draws):
        for n in numbers(r):
            last[n] = idx
    end = len(draws) - 1
    return {n: (end - i if i is not None else len(draws)) for n, i in last.items()}


def chi_square_uniform(freq: Counter) -> tuple[float, float]:
    """번호 출현이 균등한지 카이제곱 검정 (자유도 44). (통계량, 근사 p값)"""
    total = sum(freq.values())
    exp = total / 45
    chi2 = sum((freq[n] - exp) ** 2 / exp for n in NUMS)
    # Wilson–Hilferty 근사로 p값 계산 (scipy 없이)
    k = 44
    z = ((chi2 / k) ** (1 / 3) - (1 - 2 / (9 * k))) / math.sqrt(2 / (9 * k))
    p = 0.5 * math.erfc(z / math.sqrt(2))
    return chi2, p


def combo_features(nums: list[int]) -> dict:
    s = sorted(nums)
    run, best = 1, 1
    for a, b in zip(s, s[1:]):
        run = run + 1 if b == a + 1 else 1
        best = max(best, run)
    return {
        "sum": sum(s),
        "odd": sum(n % 2 for n in s),
        "low": sum(n <= 22 for n in s),          # 1~22 저번호, 23~45 고번호
        "max_run": best,                          # 최장 연속번호 길이
        "decades": len({(n - 1) // 10 for n in s}),  # 몇 개 번호대(1-10, 11-20…)에 걸쳐 있나
        "ac": len({b - a for i, a in enumerate(s) for b in s[i + 1:]}) - 5,  # AC값
    }


def pattern_profile(draws: list[dict]) -> dict:
    feats = [combo_features(numbers(r)) for r in draws]
    sums = sorted(f["sum"] for f in feats)
    lo = sums[int(len(sums) * 0.10)]
    hi = sums[int(len(sums) * 0.90)]
    dist = lambda key: Counter(f[key] for f in feats)
    return {"sum_range": (lo, hi), "odd": dist("odd"), "low": dist("low"),
            "max_run": dist("max_run"), "decades": dist("decades"), "ac": dist("ac"),
            "n": len(feats)}


def bar(v: float, vmax: float, width: int = 30) -> str:
    return "█" * max(1, round(v / vmax * width)) if vmax else ""


def cmd_stats(args) -> None:
    draws = require_draws()
    n = len(draws)
    print(f"\n■ 데이터: 1~{draws[-1]['round']}회 ({draws[0]['date']} ~ {draws[-1]['date']}), {n}회차\n")

    freq = frequency(draws)
    exp = n * 6 / 45
    print(f"■ 번호별 출현 횟수 (기대값 {exp:.1f}회)")
    vmax = max(freq.values())
    for num in NUMS:
        dev = (freq[num] - exp) / exp * 100
        print(f"  {num:2d} {freq[num]:4d}회 {dev:+5.1f}% {bar(freq[num], vmax)}")

    top = freq.most_common()
    print("\n  많이 나온 번호:", ", ".join(f"{k}({v})" for k, v in top[:6]))
    print("  적게 나온 번호:", ", ".join(f"{k}({v})" for k, v in top[-6:][::-1]))

    recent = draws[-args.recent:]
    rf = frequency(recent)
    rt = rf.most_common()
    print(f"\n■ 최근 {len(recent)}회차")
    print("  자주 나온 번호:", ", ".join(f"{k}({v})" for k, v in rt[:8]))
    print("  안 나온 번호:  ", ", ".join(str(k) for k, v in sorted(rf.items()) if v == 0) or "없음")

    g = gaps(draws)
    longest = sorted(g.items(), key=lambda x: -x[1])[:8]
    print("\n■ 가장 오래 안 나온 번호 (경과 회차)")
    print("  " + ", ".join(f"{k}({v}회)" for k, v in longest))

    prof = pattern_profile(draws)
    print("\n■ 당첨 조합 패턴")
    lo, hi = prof["sum_range"]
    print(f"  6개 번호 합계: 전체의 80%가 {lo}~{hi} 사이")
    for key, label, fmt in [("odd", "홀수 개수", "홀{}:짝{}"),
                            ("low", "저번호(1~22) 개수", "저{}:고{}")]:
        print(f"  {label}:")
        for k in sorted(prof[key]):
            c = prof[key][k]
            print(f"    {fmt.format(k, 6 - k)}  {c / n * 100:5.1f}% {bar(c, n, 40)}")
    runs = prof["max_run"]
    print(f"  연속번호 포함 비율: {sum(v for k, v in runs.items() if k >= 2) / n * 100:.1f}%  "
          f"(3연속 이상 {sum(v for k, v in runs.items() if k >= 3) / n * 100:.1f}%)")

    chi2, p = chi_square_uniform(freq)
    print(f"\n■ 균등성 검정 (카이제곱): χ²={chi2:.1f}, p≈{p:.3f}")
    if p > 0.05:
        print("  → 번호 간 출현 횟수 차이는 '우연'으로 설명되는 수준입니다.")
        print("    즉, 특별히 잘 나오는 번호가 있다는 통계적 근거는 없습니다.")
    else:
        print("  → 균등분포에서 벗어난 차이가 관찰됩니다(다만 다중비교·우연 가능성 주의).")
    print()


# ---------------------------------------------------------------- 추천

def number_weights(draws: list[dict], strategy: str, recent: int) -> dict[int, float]:
    """번호별 가중치. 1.0 = 평균. 모든 전략은 무작위 대비 완만하게만 기울인다."""
    if strategy == "random":
        return {n: 1.0 for n in NUMS}
    n = len(draws)
    freq = frequency(draws)
    rfreq = frequency(draws[-recent:])
    g = gaps(draws)
    exp_all = n * 6 / 45
    exp_recent = min(recent, n) * 6 / 45

    w = {}
    for num in NUMS:
        hot_all = freq[num] / exp_all              # 장기 빈도 비율
        hot_recent = (rfreq[num] + 1) / (exp_recent + 1)  # 최근 빈도 (스무딩)
        overdue = min(g[num] / 7.5, 4.0)           # 평균 출현 간격(45/6=7.5회) 대비 경과
        if strategy == "hot":        # 많이 나온 번호 선호
            score = 0.5 * hot_all + 0.5 * hot_recent
        elif strategy == "cold":     # 오래 안 나온 번호 선호
            score = 0.6 + 0.4 * overdue / (1 + overdue) * 2
        else:                        # balanced: 장기빈도 + 최근빈도 + 미출현 혼합
            score = 0.4 * hot_all + 0.3 * hot_recent + 0.3 * (0.5 + overdue / 4)
        w[num] = max(score, 0.05)
    mean = sum(w.values()) / 45
    return {k: v / mean for k, v in w.items()}


def weighted_sample(weights: dict[int, float], k: int, rng: random.Random) -> list[int]:
    pool = dict(weights)
    out = []
    for _ in range(k):
        total = sum(pool.values())
        x = rng.uniform(0, total)
        acc = 0.0
        for num, wt in pool.items():
            acc += wt
            if acc >= x:
                break
        out.append(num)
        del pool[num]
    return sorted(out)


def passes_filters(nums: list[int], prof: dict, past: set[tuple]) -> bool:
    f = combo_features(nums)
    lo, hi = prof["sum_range"]
    n = prof["n"]
    common = lambda key, v, minpct: prof[key].get(v, 0) / n >= minpct
    return (lo <= f["sum"] <= hi
            and common("odd", f["odd"], 0.05)        # 홀짝 6:0 같은 극단 제외
            and common("low", f["low"], 0.05)
            and f["max_run"] <= 2                    # 3연속 이상 제외
            and f["decades"] >= 3                    # 한 번호대에 몰리지 않게
            and f["ac"] >= 7                         # 너무 규칙적인 조합 제외
            and tuple(nums) not in past)            # 역대 1등 조합과 동일한 조합 제외


def recommend(draws, count, strategy, recent, rng, use_filter=True) -> list[list[int]]:
    w = number_weights(draws, strategy, recent)
    prof = pattern_profile(draws)
    past = {tuple(sorted(numbers(r))) for r in draws}
    picks: list[list[int]] = []
    tries = 0
    while len(picks) < count and tries < 100_000:
        tries += 1
        c = weighted_sample(w, 6, rng)
        if c in picks:
            continue
        if use_filter and not passes_filters(c, prof, past):
            continue
        picks.append(c)
    return picks


def cmd_recommend(args) -> None:
    draws = require_draws()
    rng = random.Random(args.seed)
    picks = recommend(draws, args.count, args.strategy, args.recent, rng, not args.no_filter)
    w = number_weights(draws, args.strategy, args.recent)
    names = {"balanced": "균형(장기빈도+최근빈도+미출현)", "hot": "핫넘버(많이 나온 번호)",
             "cold": "콜드넘버(오래 안 나온 번호)", "random": "완전 무작위"}
    print(f"\n■ {draws[-1]['round'] + 1}회 추천 번호 — 전략: {names[args.strategy]}"
          f"{'' if args.no_filter else ', 패턴 필터 적용'}\n")
    for i, c in enumerate(picks, 1):
        f = combo_features(c)
        balls = "  ".join(f"{n:2d}" for n in c)
        print(f"  {chr(64 + i)}  [ {balls} ]   합 {f['sum']:3d} · 홀짝 {f['odd']}:{6 - f['odd']}"
              f" · 저고 {f['low']}:{6 - f['low']}")
    if args.strategy != "random":
        top = sorted(w.items(), key=lambda x: -x[1])[:8]
        print("\n  가중치 상위 번호:", ", ".join(f"{k}(×{v:.2f})" for k, v in top))
    print(f"\n  ※ 어떤 조합이든 1등 확률은 1/{TOTAL_COMBOS:,}로 같습니다. 재미로만 즐기세요.\n")


# ---------------------------------------------------------------- 백테스트

PRIZE_MATCH = {6: "1등", 5: "3등(또는 2등)", 4: "4등", 3: "5등"}


STRATEGIES = ["balanced", "hot", "cold", "random"]


def run_backtest(draws, rounds=200, count=5, recent=50, seed=None, progress=None) -> dict:
    """과거 각 회차 직전까지의 데이터만으로 추천 → 실제 결과와 비교."""
    start = max(100, len(draws) - rounds)
    result = {s: Counter() for s in STRATEGIES}
    for idx in range(start, len(draws)):
        hist, actual = draws[:idx], set(numbers(draws[idx]))
        for s in STRATEGIES:
            rng = random.Random(f"{seed}-{idx}-{s}")
            for c in recommend(hist, count, s, recent, rng, use_filter=(s != "random")):
                result[s][len(actual & set(c))] += 1
        if progress and idx % 20 == 0:
            progress(idx - start + 1, len(draws) - start)

    def summarize(dist: dict[int, float]) -> dict:
        tot = sum(dist.values())
        ge = lambda m: sum(v for k, v in dist.items() if k >= m) / tot * 100
        return {"avg": sum(k * v for k, v in dist.items()) / tot,
                "ge3": ge(3), "ge4": ge(4), "ge5": ge(5)}

    theo = {k: math.comb(6, k) * math.comb(39, 6 - k) / TOTAL_COMBOS for k in range(7)}
    games = (len(draws) - start) * count
    t = summarize(theo)
    margin = 2 * math.sqrt(t["ge3"] / 100 * (1 - t["ge3"] / 100) / games) * 100
    return {"from": draws[start]["round"], "to": draws[-1]["round"],
            "rounds": len(draws) - start, "count": count, "games": games,
            "strategies": {s: summarize(result[s]) for s in STRATEGIES},
            "theory": t, "margin_ge3": margin}


def cmd_backtest(args) -> None:
    draws = require_draws()
    show = lambda i, n: print(f"\r  진행 {i}/{n}", end="", flush=True)
    r = run_backtest(draws, args.rounds, args.count, args.recent, args.seed, show)
    print("\r" + " " * 30 + "\r", end="")
    print(f"\n■ 백테스트: {r['from']}~{r['to']}회 ({r['rounds']}회차 × 회당 {r['count']}게임)\n")
    print(f"  {'전략':<10}{'평균 일치':>8}{'3개+':>9}{'4개+':>9}{'5개+':>8}")
    rows = list(r["strategies"].items()) + [("이론(무작위)", r["theory"])]
    for name, v in rows:
        print(f"  {name:<10}{v['avg']:8.3f}{v['ge3']:8.2f}%{v['ge4']:8.3f}%{v['ge5']:7.3f}%")
    print(f"\n  ※ 표본 {r['games']:,}게임 기준 '3개+' 비율의 우연 오차 범위는 약 ±{r['margin_ge3']:.2f}%p 입니다.")
    print("    전략 간 차이가 이 범위 안이라면 통계적으로 의미 있는 차이가 아닙니다.\n")


# ---------------------------------------------------------------- 웹 화면

WEB_DIR = Path(__file__).resolve().parent / "web"
_update_lock = threading.Lock()


def build_payload(draws: list[dict], mode: str = "local", backtest_rounds=()) -> dict:
    """화면(web/index.html)이 쓰는 data.json 내용. 추천 계산은 브라우저(engine.js)가 한다."""
    last = draws[-1]
    freq = frequency(draws)
    recent_n = min(50, len(draws))
    rfreq = frequency(draws[-recent_n:])
    g = gaps(draws)
    prof = pattern_profile(draws)
    chi2, p = chi_square_uniform(freq)
    runs = prof["max_run"]
    n = len(draws)
    return {
        "latest": {"round": last["round"], "date": last["date"], "nums": numbers(last),
                   "bonus": last["bonus"], "first_winners": last["first_winners"],
                   "first_prize": last["first_prize"]},
        "first_date": draws[0]["date"], "total": n,
        "stale": datetime.now(KST) >= next_draw_available(draws),
        "freq": [freq[i] for i in NUMS], "expected": n * 6 / 45,
        "recent_n": recent_n, "recent_freq": [rfreq[i] for i in NUMS],
        "gaps": [g[i] for i in NUMS],
        "odd_dist": [prof["odd"].get(k, 0) / n * 100 for k in range(7)],
        "low_dist": [prof["low"].get(k, 0) / n * 100 for k in range(7)],
        "sum_range": prof["sum_range"],
        "consecutive_pct": sum(v for k, v in runs.items() if k >= 2) / n * 100,
        "chi2": chi2, "p": p,
        "draws": [numbers(r) for r in draws],
        "mode": mode,
        "generated_at": datetime.now(KST).isoformat(timespec="minutes"),
        "backtest": {str(r): run_backtest(draws, r, 5, 50, "site") for r in backtest_rounds},
    }


def api_update() -> dict:
    if not _update_lock.acquire(blocking=False):
        return {"ok": False, "message": "이미 업데이트 중입니다."}
    try:
        before = len(load_draws())
        cmd_update(None)
        after = load_draws()
        added = len(after) - before
        msg = f"{added}개 회차를 새로 받았습니다." if added else "이미 최신입니다."
        return {"ok": True, "message": msg, "added": added}
    except Exception as e:
        return {"ok": False, "message": f"업데이트 실패: {e}"}
    finally:
        _update_lock.release()


class WebHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):  # 콘솔을 깔끔하게
        pass

    def _send(self, body: bytes, ctype: str, code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj) -> None:
        self._send(json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def do_GET(self) -> None:
        url = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(url.query)
        arg = lambda k, d: q.get(k, [d])[0]
        try:
            if url.path in ("/", "/index.html"):
                self._send((WEB_DIR / "index.html").read_bytes(), "text/html; charset=utf-8")
            elif url.path == "/engine.js":
                self._send((WEB_DIR / "engine.js").read_bytes(), "text/javascript; charset=utf-8")
            elif url.path == "/data.json":
                self._json(build_payload(load_draws(), "local"))
            elif url.path == "/api/backtest":
                rounds = max(50, min(int(arg("rounds", "200")), 1000))
                self._json(run_backtest(load_draws(), rounds, int(arg("count", "5"))))
            else:
                self._send(b"not found", "text/plain", 404)
        except Exception as e:
            self._send(json.dumps({"error": str(e)}, ensure_ascii=False).encode(),
                       "application/json; charset=utf-8", 500)

    def do_POST(self) -> None:
        if urllib.parse.urlparse(self.path).path == "/api/update":
            self._json(api_update())
        else:
            self._send(b"not found", "text/plain", 404)


def cmd_serve(args) -> None:
    require_draws()  # 시작할 때 새 회차가 있으면 받아둠
    server = None
    for port in range(args.port, args.port + 20):
        try:
            server = http.server.ThreadingHTTPServer(("127.0.0.1", port), WebHandler)
            break
        except OSError:
            continue
    if server is None:
        sys.exit("사용할 수 있는 포트를 찾지 못했습니다.")
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"\n로또 번호 추천 화면: {url}")
    print("브라우저가 자동으로 열립니다. 이 창을 닫으면 프로그램이 종료됩니다.\n")
    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("종료합니다.")


# ---------------------------------------------------------------- main

KST = timezone(timedelta(hours=9))
OFFLINE = False  # --offline 이면 자동 업데이트를 하지 않음


def next_draw_available(draws: list[dict]) -> datetime:
    """마지막 회차 다음 추첨(매주 토요일) 결과가 공개되는 시각 (토 21:00 KST 기준)."""
    last = datetime.strptime(draws[-1]["date"], "%Y-%m-%d").replace(tzinfo=KST)
    return last + timedelta(days=7, hours=21)


def require_draws() -> list[dict]:
    draws = load_draws()
    stale = not draws or datetime.now(KST) >= next_draw_available(draws)
    if stale and not OFFLINE:
        print("새 회차가 있어 데이터를 자동으로 업데이트합니다...")
        try:
            cmd_update(None)
        except Exception as e:  # 네트워크 문제 등: 가진 데이터로 계속 진행
            print(f"자동 업데이트 실패({e}). 보유 데이터로 진행합니다.")
        draws = load_draws()
    if not draws:
        sys.exit("데이터가 없습니다. 인터넷 연결 후 `python lotto.py update` 를 실행하세요.")
    if datetime.now(KST) >= next_draw_available(draws):
        print(f"※ 데이터가 최신이 아닐 수 있습니다 (마지막: {draws[-1]['round']}회, {draws[-1]['date']}).")
    return draws


def main() -> None:
    p = argparse.ArgumentParser(description="로또 6/45 통계 기반 번호 추천")
    p.add_argument("--offline", action="store_true", help="자동 업데이트 없이 저장된 데이터만 사용")
    sub = p.add_subparsers(dest="cmd")

    sub.add_parser("update", help="역대 당첨번호 다운로드/갱신").set_defaults(func=cmd_update)

    w = sub.add_parser("serve", help="브라우저 화면 열기 (기본 동작)")
    w.add_argument("--port", type=int, default=8645)
    w.add_argument("--no-browser", action="store_true", help="브라우저 자동 열기 안 함")
    w.set_defaults(func=cmd_serve)
    sub.add_parser("menu", help="글자 메뉴 화면").set_defaults(func=lambda a: menu(p))

    s = sub.add_parser("stats", help="통계 보기")
    s.add_argument("--recent", type=int, default=50, help="최근 N회차 기준 (기본 50)")
    s.set_defaults(func=cmd_stats)

    for name, func, helptext in [("recommend", cmd_recommend, "번호 추천"),
                                 ("backtest", cmd_backtest, "추천 전략 과거 검증")]:
        r = sub.add_parser(name, help=helptext)
        r.add_argument("-n", "--count", type=int, default=5, help="게임 수 (기본 5)")
        r.add_argument("--recent", type=int, default=50, help="최근 빈도 기준 회차 수 (기본 50)")
        r.add_argument("--seed", default=None, help="난수 시드 (같은 결과 재현용)")
        if name == "recommend":
            r.add_argument("-s", "--strategy", default="balanced",
                           choices=["balanced", "hot", "cold", "random"],
                           help="balanced(기본) | hot | cold | random")
            r.add_argument("--no-filter", action="store_true", help="패턴 필터 끄기")
        else:
            r.add_argument("--rounds", type=int, default=200, help="검증할 최근 회차 수 (기본 200)")
        r.set_defaults(func=func)

    args = p.parse_args()
    global OFFLINE
    OFFLINE = args.offline
    if args.cmd is None:
        cmd_serve(p.parse_args(["serve"]))
    else:
        args.func(args)


def menu(parser: argparse.ArgumentParser) -> None:
    """명령어 없이 실행(더블클릭)했을 때 보여주는 메뉴."""
    items = {
        "1": ("번호 추천 (균형 전략, 5게임)", ["recommend"]),
        "2": ("번호 추천 (많이 나온 번호 위주)", ["recommend", "-s", "hot"]),
        "3": ("번호 추천 (오래 안 나온 번호 위주)", ["recommend", "-s", "cold"]),
        "4": ("통계 보기", ["stats"]),
        "5": ("당첨번호 업데이트", ["update"]),
        "6": ("추천 전략 검증 (백테스트)", ["backtest"]),
    }
    while True:
        print("\n===== 로또 6/45 번호 추천 =====")
        for k, (label, _) in items.items():
            print(f"  {k}. {label}")
        print("  0. 종료")
        try:
            choice = input("번호를 입력하고 Enter: ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if choice == "0":
            return
        if choice not in items:
            print("목록에 있는 번호를 입력하세요.")
            continue
        args = parser.parse_args(items[choice][1])
        try:
            args.func(args)
        except Exception as e:
            print(f"오류가 발생했습니다: {e}")


if __name__ == "__main__":
    main()
