#!/usr/bin/env python3
"""정적 웹사이트 생성: _site/ 에 index.html, engine.js, data.json 을 만든다.

    python build_site.py            # 데이터는 data/lotto.csv 그대로 사용
    python build_site.py --update   # 동행복권에서 새 회차를 받은 뒤 생성

GitHub Actions(.github/workflows/site.yml)가 매주 자동으로 실행한다.
"""
import json
import shutil
import sys
from pathlib import Path

import lotto

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "_site"


def main() -> None:
    if "--update" in sys.argv:
        try:
            lotto.cmd_update(None)
        except Exception as e:  # 동행복권 접속 실패 시에도 기존 데이터로 사이트는 만든다
            print(f"::warning::당첨번호 업데이트 실패: {e}")
    draws = lotto.load_draws()
    if not draws:
        sys.exit("data/lotto.csv 가 비어 있습니다.")
    print(f"{draws[-1]['round']}회까지 {len(draws)}개 회차로 사이트 생성 (전략 검증 계산 포함)...")
    payload = lotto.build_payload(draws, mode="static", backtest_rounds=(100, 300, 600))

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    for name in ("index.html", "engine.js"):
        shutil.copy(ROOT / "web" / name, OUT / name)
    (OUT / "data.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                                   encoding="utf-8")
    (OUT / ".nojekyll").write_text("")
    size = sum(f.stat().st_size for f in OUT.iterdir()) / 1024
    print(f"완료: {OUT} ({size:.0f} KB)")


if __name__ == "__main__":
    main()
