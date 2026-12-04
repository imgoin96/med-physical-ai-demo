#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
qc.py — 세션 폴더 품질 검사 (납품 전 체크리스트 자동화)

사용
    python qc.py data/session_20261205_101500
    python qc.py data/session_20261205_101500 --json

검사 항목
    · 센서 실효 주파수 (목표 100 Hz)
    · 시리얼 끊김 (25 ms 초과 간격 비율)
    · 압력 포화 비율 (raw ≥ 4090)
    · 영상 프레임 드롭
    · 클록 오프셋 변동 폭 (목표 ±10 ms 이내)
    · 에피소드 Verifier 라벨 누락
    · 파일 존재 여부

종료 코드: 치명(FAIL) 1개 이상이면 1, 아니면 0.
"""

import argparse
import csv
import json
import os
import sys


def load_rows(path):
    with open(path, "r", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main():
    ap = argparse.ArgumentParser(description="촉각 세션 품질 검사")
    ap.add_argument("session", help="session_... 폴더 경로")
    ap.add_argument("--json", action="store_true", help="결과를 JSON으로만 출력")
    args = ap.parse_args()

    meta_path = os.path.join(args.session, "meta.json")
    if not os.path.isfile(meta_path):
        print(f"meta.json 이 없습니다: {meta_path}")
        return 1
    with open(meta_path, "r", encoding="utf-8") as f:
        meta = json.load(f)

    checks = []

    def add(level, name, value, rule):
        checks.append({"level": level, "name": name, "value": value, "rule": rule})

    samp = meta.get("sampling", {})
    sync = meta.get("sync", {})
    qual = meta.get("quality", {})
    files = meta.get("files", {})

    # 파일
    for key in ("video", "sensor", "episodes"):
        p = os.path.join(args.session, files.get(key, ""))
        ok = os.path.isfile(p) and os.path.getsize(p) > 0
        add("PASS" if ok else "FAIL", f"파일 {key}", os.path.basename(p), "존재하고 0바이트 초과")

    # 주파수
    hz = float(samp.get("sensor_measured_hz") or 0)
    add("PASS" if hz >= 90 else ("WARN" if hz >= 50 else "FAIL"),
        "센서 실효 주파수", f"{hz:.1f} Hz", "≥ 90 Hz (목표 100 Hz)")

    # 길이
    dur = float(samp.get("sensor_duration_s") or 0)
    add("PASS" if dur >= 5 else "WARN", "수집 길이", f"{dur:.1f} s", "≥ 5 s")

    # 시리얼 끊김
    rows = int(samp.get("sensor_rows") or 0)
    gaps = int(sync.get("gaps_over_25ms") or 0)
    gap_pct = gaps / rows * 100.0 if rows else 0.0
    add("PASS" if gap_pct <= 1.0 else ("WARN" if gap_pct <= 5.0 else "FAIL"),
        "시리얼 끊김", f"{gaps}회 / {rows}행 ({gap_pct:.2f}%)", "25 ms 초과 간격 ≤ 1%")

    # 포화
    sat = float(qual.get("saturated_pct") or 0)
    add("PASS" if sat <= 1.0 else ("WARN" if sat <= 5.0 else "FAIL"),
        "압력 포화", f"{sat:.2f}%", "raw ≥ 4090 이 1% 이하")

    # 누른 기록
    pmax = qual.get("pressure_raw_max")
    if pmax is None:
        add("FAIL", "압력 최대값", "없음", "raw 최대 ≥ 500")
    else:
        add("PASS" if pmax >= 500 else "WARN", "압력 최대값", f"raw {pmax}", "≥ 500 (누른 구간 존재)")

    # 동기화 지연 (가장 빠른 패킷 대비 추가 지연의 p95)
    p95 = float(sync.get("delay_p95_ms") or 0)
    pmax_delay = float(sync.get("delay_max_ms") or 0)
    add("PASS" if p95 <= 10 else ("WARN" if p95 <= 30 else "FAIL"),
        "센서 지연 p95", f"{p95:.1f} ms (최대 {pmax_delay:.1f})", "≤ 10 ms")

    # 영상 길이와 센서 길이 일치
    frames0 = int(samp.get("video_frames") or 0)
    vfps = float(samp.get("video_fps") or 30)
    if frames0 and dur:
        vdur = frames0 / vfps
        add("PASS" if abs(vdur - dur) <= 1.0 else "WARN", "영상·센서 길이 차",
            f"{abs(vdur - dur):.2f} s", "≤ 1 s")

    # 영상 드롭
    frames = int(samp.get("video_frames") or 0)
    dropped = int(sync.get("dropped_video_frames") or 0)
    drop_pct = dropped / frames * 100.0 if frames else 0.0
    add("PASS" if drop_pct <= 2.0 else ("WARN" if drop_pct <= 10.0 else "FAIL"),
        "영상 드롭", f"{dropped} / {frames} ({drop_pct:.1f}%)", "≤ 2%")

    # 라벨
    eps = meta.get("episodes", [])
    if not eps:
        add("WARN", "에피소드 라벨", "에피소드 없음", "1개 이상, success/fail 지정")
    else:
        unlabeled = [e for e in eps if e.get("verifier") in (None, "", "unlabeled")]
        add("PASS" if not unlabeled else "WARN", "에피소드 라벨",
            f"{len(eps) - len(unlabeled)}/{len(eps)} 라벨됨", "모두 success 또는 fail")

    # 센서 CSV 실제 간격 재확인 (meta 가 없거나 의심될 때)
    sensor_path = os.path.join(args.session, files.get("sensor", "sensor.csv"))
    if os.path.isfile(sensor_path):
        try:
            rows_data = load_rows(sensor_path)
            if len(rows_data) > 10:
                hs = [float(r["host_s"]) for r in rows_data]
                d = [b - a for a, b in zip(hs, hs[1:])]
                d_sorted = sorted(d)
                p99 = d_sorted[int(len(d_sorted) * 0.99)]
                add("PASS" if p99 <= 0.02 else "WARN",
                    "행 간격 p99", f"{p99 * 1000:.1f} ms", "≤ 20 ms")
        except Exception as exc:
            add("WARN", "CSV 재검사", f"건너뜀 ({exc})", "-")

    fails = [c for c in checks if c["level"] == "FAIL"]
    warns = [c for c in checks if c["level"] == "WARN"]

    if args.json:
        print(json.dumps({"checks": checks, "fail": len(fails), "warn": len(warns)},
                         ensure_ascii=False, indent=2))
    else:
        print(f"품질 검사: {args.session}")
        print("-" * 66)
        for c in checks:
            mark = {"PASS": "✓", "WARN": "!", "FAIL": "✕"}[c["level"]]
            print(f" {mark} {c['name']:<16} {c['value']:<26} {c['rule']}")
        print("-" * 66)
        print(f"결과: FAIL {len(fails)} · WARN {len(warns)} · PASS {len(checks) - len(fails) - len(warns)}")
        if fails:
            print("납품 불가 항목이 있습니다. 위 ✕ 항목을 고친 뒤 다시 수집하세요.")

    report = {"session": args.session, "checks": checks,
              "fail": len(fails), "warn": len(warns)}
    with open(os.path.join(args.session, "qc_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
