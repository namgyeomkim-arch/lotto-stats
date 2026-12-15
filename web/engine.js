// 로또 6/45 추천 엔진 (lotto.py 의 추천 로직을 브라우저용으로 옮긴 것)
// draws: [[n1..n6], ...] 회차 오름차순
"use strict";

const LottoEngine = (() => {
  const NUMS = Array.from({ length: 45 }, (_, i) => i + 1);

  function frequency(draws) {
    const f = new Array(46).fill(0);
    for (const d of draws) for (const n of d) f[n]++;
    return f;
  }

  function gaps(draws) {
    const last = new Array(46).fill(null);
    draws.forEach((d, idx) => { for (const n of d) last[n] = idx; });
    const end = draws.length - 1;
    return last.map((i) => (i === null ? draws.length : end - i));
  }

  function comboFeatures(nums) {
    const s = [...nums].sort((a, b) => a - b);
    let run = 1, best = 1;
    for (let i = 1; i < s.length; i++) {
      run = s[i] === s[i - 1] + 1 ? run + 1 : 1;
      best = Math.max(best, run);
    }
    const diffs = new Set();
    for (let i = 0; i < s.length; i++) for (let j = i + 1; j < s.length; j++) diffs.add(s[j] - s[i]);
    return {
      sum: s.reduce((a, b) => a + b, 0),
      odd: s.filter((n) => n % 2).length,
      low: s.filter((n) => n <= 22).length,
      max_run: best,
      decades: new Set(s.map((n) => Math.floor((n - 1) / 10))).size,
      ac: diffs.size - 5,
    };
  }

  function patternProfile(draws) {
    const feats = draws.map(comboFeatures);
    const sums = feats.map((f) => f.sum).sort((a, b) => a - b);
    const dist = (key) => { const c = {}; for (const f of feats) c[f[key]] = (c[f[key]] || 0) + 1; return c; };
    return {
      sumRange: [sums[Math.floor(sums.length * 0.1)], sums[Math.floor(sums.length * 0.9)]],
      odd: dist("odd"), low: dist("low"), n: feats.length,
    };
  }

  // 번호별 가중치 (평균 1.0)
  function numberWeights(draws, strategy, recent = 50) {
    const w = new Array(46).fill(0);
    if (strategy === "random") { for (const n of NUMS) w[n] = 1; return w; }
    const n = draws.length;
    const freq = frequency(draws), rfreq = frequency(draws.slice(-recent)), g = gaps(draws);
    const expAll = n * 6 / 45, expRecent = Math.min(recent, n) * 6 / 45;
    for (const num of NUMS) {
      const hotAll = freq[num] / expAll;
      const hotRecent = (rfreq[num] + 1) / (expRecent + 1);
      const overdue = Math.min(g[num] / 7.5, 4);
      let score;
      if (strategy === "hot") score = 0.5 * hotAll + 0.5 * hotRecent;
      else if (strategy === "cold") score = 0.6 + 0.4 * overdue / (1 + overdue) * 2;
      else score = 0.4 * hotAll + 0.3 * hotRecent + 0.3 * (0.5 + overdue / 4);
      w[num] = Math.max(score, 0.05);
    }
    const mean = NUMS.reduce((a, k) => a + w[k], 0) / 45;
    for (const k of NUMS) w[k] /= mean;
    return w;
  }

  function weightedSample(w, k, rand) {
    const pool = NUMS.map((n) => [n, w[n]]);
    const out = [];
    for (let t = 0; t < k; t++) {
      const total = pool.reduce((a, [, x]) => a + x, 0);
      const x = rand() * total;
      let acc = 0, idx = pool.length - 1;
      for (let i = 0; i < pool.length; i++) { acc += pool[i][1]; if (acc >= x) { idx = i; break; } }
      out.push(pool[idx][0]);
      pool.splice(idx, 1);
    }
    return out.sort((a, b) => a - b);
  }

  function passesFilters(nums, prof, past) {
    const f = comboFeatures(nums);
    const common = (key, v) => (prof[key][v] || 0) / prof.n >= 0.05;
    return f.sum >= prof.sumRange[0] && f.sum <= prof.sumRange[1]
      && common("odd", f.odd) && common("low", f.low)
      && f.max_run <= 2 && f.decades >= 3 && f.ac >= 7
      && !past.has(nums.join(","));
  }

  // 암호학적 난수 (가능하면) — 추천은 매번 달라야 하므로 시드 없이 사용
  function defaultRand() {
    if (globalThis.crypto && crypto.getRandomValues) {
      const a = new Uint32Array(1); crypto.getRandomValues(a); return a[0] / 4294967296;
    }
    return Math.random();
  }

  function recommend(draws, count, strategy, { recent = 50, rand = defaultRand } = {}) {
    const w = numberWeights(draws, strategy, recent);
    const useFilter = strategy !== "random";
    const prof = patternProfile(draws);
    const past = new Set(draws.map((d) => [...d].sort((a, b) => a - b).join(",")));
    const picks = [], seen = new Set();
    for (let tries = 0; picks.length < count && tries < 100000; tries++) {
      const c = weightedSample(w, 6, rand), key = c.join(",");
      if (seen.has(key)) continue;
      if (useFilter && !passesFilters(c, prof, past)) continue;
      seen.add(key); picks.push(c);
    }
    const top = NUMS.map((n) => [n, w[n]]).sort((a, b) => b[1] - a[1]).slice(0, 6);
    return { picks: picks.map((nums) => ({ nums, ...comboFeatures(nums) })), top };
  }

  return { recommend, numberWeights, comboFeatures, patternProfile, frequency, gaps };
})();

if (typeof module !== "undefined") module.exports = LottoEngine;
