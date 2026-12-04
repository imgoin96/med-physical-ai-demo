#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
calibrate.py — FSR402 5점 캘리브레이션 (디지털 저울 → 뉴턴 환산)

왜 필요한가
    FSR402는 누르는 힘과 출력 전압이 정비례하지 않는다(제조사 문서 기준 역멱함수).
    그래서 "raw 1500 = 몇 N"을 계산하려면 이 센서 하나에 대한 보정 곡선이 필요하다.
    이 스크립트는 주방 저울 0.1 g 해상도로 5점을 재고, 멱함수 N = a·(raw-raw0)^b 를
    최소제곱으로 적합해 calibration.json 에 저장한다.

준비
    pip install pyserial numpy
    (보드가 없어도 --demo 로 전체 절차를 연습할 수 있다)

실행
    python calibrate.py --port COM5 --out calibration.json
    python calibrate.py --port /dev/ttyUSB0 --out calibration.json
    python calibrate.py --demo --out calibration.json

절차 (화면 안내를 그대로 따르면 된다)
    1) FSR402를 디지털 저울 위에 올린다.
    2) 안내된 무게(0/100/200/300/500 g)가 저울에 뜨도록 손가락으로 누른다.
       * 누르는 지점은 매번 같은 곳(활성부 중심)으로 한다. 이게 가장 중요한 변수다.
    3) 안정되면 Enter. 1.5초 동안 값을 모아 중앙값을 쓴다.
    4) 5점이 끝나면 적합 결과와 점별 오차를 보여 준다.

주의
    · 저울은 0.1 g 해상도(주방용)면 충분하다. 500 g 이상은 FSR402 포화에 가까워진다.
    · 이 곡선은 "이 센서, 이 저항, 이 누르는 방식"에만 유효하다. 센서를 바꾸면 다시 한다.
    · 캘리브레이션 후에도 정확도는 ±5~25% 수준이다. 절대값은 계약서에 쓰지 말고
      같은 조건의 비교(숙련 vs 초보)에 쓴다.
"""

import argparse
import datetime as dt
import json
import math
import os
import statistics
import sys
import time

G_ACCEL = 9.80665  # 표준 중력가속도 m/s^2


# ----------------------------------------------------------------------------
# 입력 소스: 실제 시리얼 또는 데모 발생기
# ----------------------------------------------------------------------------

def _parse_raw(line: str):
    """'t_ms,raw,ax,...' 한 줄에서 raw(int)를 꺼낸다. 헤더/주석 줄은 None."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    parts = line.split(",")
    if len(parts) < 2:
        return None
    try:
        return int(float(parts[1]))
    except ValueError:
        return None


class SerialSource:
    def __init__(self, port_name, baud):
        import serial  # 지연 임포트: --demo 에서는 필요 없음
        self.ser = serial.Serial(port_name, baud, timeout=0.5)
        time.sleep(0.8)          # 보드 리셋 대기 (USB 연결 시 ESP32가 재부팅된다)
        self.ser.reset_input_buffer()

    def read_raw(self):
        line = self.ser.readline().decode("utf-8", errors="ignore")
        return _parse_raw(line)

    def close(self):
        try:
            self.ser.close()
        except Exception:
            pass


class DemoSource:
    """보드 없이 절차를 연습하기 위한 가짜 센서. 하드웨어 없이 코드 검증용."""

    def __init__(self):
        self.t0 = time.perf_counter()
        self.i = 0
        self.press_n = 0.0
        self.press_until = 0.0
        # 실제 FSR402와 비슷한 역멱함수 (raw 4095 부근에서 약 20 N)
        self.a_true = 0.000403
        self.b_true = 1.30
        self.raw0_true = 35

    def set_force(self, newtons):
        self.press_n = newtons
        self.press_until = time.perf_counter() + 0.05

    def read_raw(self):
        # 100 Hz 로 한 줄씩 내보낸다
        now = time.perf_counter()
        next_t = self.t0 + (self.i + 1) * 0.01
        if next_t > now:
            time.sleep(next_t - now)
        self.i += 1
        # 누르는 힘에 대응하는 이상적 raw + 잡음
        x = (max(self.press_n, 0.0) / self.a_true) ** (1.0 / self.b_true) if self.press_n > 0 else 0.0
        raw = self.raw0_true + x * (1.0 + 0.004 * math.sin(self.i / 37.0))
        raw += 6.0 * math.sin(self.i / 3.1) + 3.0 * math.sin(self.i / 1.7)
        return int(max(0, min(4095, round(raw))))

    def close(self):
        pass


def collect_median(src, seconds, demo_source=None, target_n=None):
    """지정 시간 동안 raw를 모아 중앙값을 돌려준다. 데모면 목표 힘을 주입한다."""
    if demo_source is not None:
        demo_source.set_force(target_n or 0.0)
    end = time.perf_counter() + seconds
    values = []
    while time.perf_counter() < end:
        raw = src.read_raw()
        if raw is not None:
            values.append(raw)
    if not values:
        raise SystemExit("센서 값을 한 개도 받지 못했습니다. 포트·보드 상태를 확인하세요.")
    return int(statistics.median(values)), len(values), min(values), max(values)


# ----------------------------------------------------------------------------
# 멱함수 적합: N = a * (raw - raw0) ^ b
# ----------------------------------------------------------------------------

def fit_power_law(points):
    """
    points: [(raw_median, force_n), ...]  force_n > 0 인 점만 적합에 쓴다.
    반환: dict(a, b, raw0, r2, n_points, predicted) — predicted 는 점별 예측값.
    """
    import numpy as np

    raw0 = float(points[0][0])                     # 0 g 지점의 raw = 영점
    xs, ys = [], []
    for raw, force in points[1:]:
        dx = float(raw) - raw0
        if dx <= 1.0:
            continue                               # 영점과 구분되지 않는 점은 제외
        xs.append(dx)
        ys.append(force)
    if len(xs) < 3:
        raise SystemExit("적합에 쓸 점이 3개 미만입니다. 100/200/300/500 g 지점을 다시 재세요.")

    lx = np.log(np.array(xs, dtype=float))
    ly = np.log(np.array(ys, dtype=float))
    b, ln_a = np.polyfit(lx, ly, 1)                # 1차 다항 적합 = log-log 직선
    a = float(math.exp(ln_a))
    b = float(b)

    # log 공간 R² (적합이 이루어진 공간에서의 설명력)
    pred_log = ln_a + b * lx
    ss_res = float(((ly - pred_log) ** 2).sum())
    ss_tot = float(((ly - ly.mean()) ** 2).sum())
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0

    predicted = []
    for raw, force in points:
        dx = max(float(raw) - raw0, 0.0)
        p = a * (dx ** b) if dx > 0 else 0.0
        err = (p - force) / force * 100.0 if force > 0 else 0.0
        predicted.append({"raw": raw, "target_n": force, "pred_n": p, "err_pct": err})

    return {
        "model": "N = a * max(raw - raw0, 0) ^ b",
        "a": a,
        "b": b,
        "raw0": raw0,
        "r2_log": r2,
        "n_points": len(xs),
        "predicted": predicted,
    }


def main():
    ap = argparse.ArgumentParser(description="FSR402 5점 캘리브레이션")
    ap.add_argument("--port", help="시리얼 포트 (예: COM5, /dev/ttyUSB0)")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--targets", default="0,100,200,300,500",
                    help="저울 목표 무게(g), 쉼표 구분 (기본 0,100,200,300,500)")
    ap.add_argument("--seconds", type=float, default=1.5, help="지점당 측정 시간(초)")
    ap.add_argument("--out", default="calibration.json")
    ap.add_argument("--resistor-ohm", type=float, default=10000.0, help="풀다운 저항 값")
    ap.add_argument("--fsr-id", default="", help="센서 식별자(예: FSR-A). 2개를 쓸 때 구분")
    ap.add_argument("--operator", default="", help="측정자 이름")
    ap.add_argument("--demo", action="store_true", help="보드 없이 절차/코드 연습")
    args = ap.parse_args()

    targets_g = [float(x) for x in args.targets.split(",") if x.strip()]
    if len(targets_g) < 4:
        raise SystemExit("목표 무게는 0 g 포함 4점 이상이어야 합니다.")

    demo = None
    if args.demo:
        src = DemoSource()
        demo = src
        print("[데모] 가짜 센서로 진행합니다. 실제 보드에서는 --port 를 쓰세요.\n")
    else:
        if not args.port:
            raise SystemExit("--port 가 필요합니다. 연습만 하려면 --demo 를 붙이세요.")
        src = SerialSource(args.port, args.baud)

    print("=" * 62)
    print("FSR402 캘리브레이션 — 5점, 디지털 저울(0.1 g)")
    print("=" * 62)
    print("· FSR402를 저울 위에 올리고, 활성부(둥근 부분) 중심을 같은 손가락으로 누릅니다.")
    print("· 저울 숫자가 목표에 가깝게 안정되면 Enter. 그때 1.5초 값을 모읍니다.")
    print("· 누르는 지점이 바뀌면 값이 크게 달라집니다. 5점 모두 같은 지점을 쓰세요.\n")

    points = []
    try:
        for g in targets_g:
            n = g / 1000.0 * G_ACCEL
            if g == 0:
                prompt = f"[{g:.0f} g] 아무것도 누르지 말고 Enter (영점)"
            else:
                prompt = f"[{g:.0f} g ≈ {n:.2f} N] 저울이 {g:.0f} g을 가리키게 누른 뒤 Enter"
            input(prompt + " ")
            med, cnt, lo, hi = collect_median(src, args.seconds, demo, n)
            print(f"    → raw 중앙값 {med}  (n={cnt}, {lo}~{hi})\n")
            points.append((med, n))
    except KeyboardInterrupt:
        print("\n중단되었습니다. 저장하지 않습니다.")
        src.close()
        return 1
    finally:
        pass

    src.close()

    try:
        fit = fit_power_law(points)
    except SystemExit as exc:
        print(f"적합 실패: {exc}")
        return 1

    print("-" * 62)
    print("적합 결과")
    print("-" * 62)
    print(f"  모델   : {fit['model']}")
    print(f"  a      : {fit['a']:.6g}")
    print(f"  b      : {fit['b']:.4f}")
    print(f"  raw0   : {fit['raw0']:.0f}  (0 g 영점)")
    print(f"  R²(log): {fit['r2_log']:.4f}")
    print()
    print("  목표(g)   목표(N)   raw     예측(N)   오차")
    for p in fit["predicted"]:
        print(f"  {p['raw']:>7.0f}   {p['target_n']:7.3f}   {p['raw']:>5.0f}   "
              f"{p['pred_n']:7.3f}   {p['err_pct']:+6.1f}%")

    warnings = []
    if fit["r2_log"] < 0.97:
        warnings.append("R²가 0.97 미만입니다. 누르는 지점이 흔들렸거나 값이 불안정했습니다. 다시 재세요.")
    if not (0.3 <= fit["b"] <= 3.0):
        warnings.append(f"지수 b={fit['b']:.2f} 가 통상 범위(0.3~3.0)를 벗어납니다. 배선·저항 값을 확인하세요.")
    if points[-1][0] >= 4090:
        warnings.append("최대 무게에서 ADC가 포화(4090 이상)입니다. 더 낮은 무게 구간으로 다시 재세요.")
    max_err = max(abs(p["err_pct"]) for p in fit["predicted"] if p["target_n"] > 0)
    if max_err > 20:
        warnings.append(f"점별 최대 오차가 {max_err:.1f}% 입니다. 20%를 넘으면 재측정을 권합니다.")

    valid_raw = [points[0][0], points[-1][0]]
    valid_n = [0.0, points[-1][1]]
    result = {
        "schema": "tactile-fsr-calibration/1.0",
        "created_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "fsr_id": args.fsr_id,
        "operator": args.operator,
        "device": {
            "fsr_model": "Interlink FSR402",
            "adc_bits": 12,
            "adc_pin": 34,
            "supply_v": 3.3,
            "pull_down_ohm": args.resistor_ohm,
            "firmware": "tactile_logger_v0.1.1",
        },
        "fit": {
            "model": fit["model"],
            "a": fit["a"],
            "b": fit["b"],
            "raw0": fit["raw0"],
            "r2_log": fit["r2_log"],
            "n_points": fit["n_points"],
            "valid_raw": valid_raw,
            "valid_n": valid_n,
            "max_point_error_pct": max_err,
        },
        "points": [
            {"target_g": g, "target_n": n, "raw": raw}
            for (raw, n), g in zip(points, targets_g)
        ],
        "press_protocol": "저울 위 FSR402 활성부 중심을 같은 손가락으로 압박, 1.5초 중앙값",
        "warnings": warnings,
        "note": "절대 정확도는 제조사 표기 ±5~25% 수준. 조건이 같은 비교에 사용할 것.",
    }

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print()
    print(f"저장: {os.path.abspath(args.out)}")
    for w in warnings:
        print(f"  ⚠ {w}")
    if not warnings:
        print("  ✓ 점검 항목 모두 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
