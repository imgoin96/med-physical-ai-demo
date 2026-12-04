#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
collect.py — ESP32 촉각 로거 v0.1.1 수집기 (센서 100 Hz + 웹캠 30 fps 동시 기록)

이 스크립트가 하는 일
    · ESP32 시리얼(100 Hz)과 웹캠(30 fps)을 한 프로세스에서 동시에 읽는다.
    · 두 스트림의 시각을 PC의 단일 클록(time.perf_counter)으로 찍는다.
      → 영상과 센서의 시간 오차를 파일마다 따로 맞출 필요가 없다. (목표 ±10 ms)
    · 스페이스바로 에피소드 시작/끝을 표시한다.
    · 압력 raw 를 calibration.json 의 멱함수로 뉴턴(N)으로 환산해 함께 저장한다.
    · 종료할 때 에피소드별 Verifier(성공/실패)를 물어 라벨로 남긴다.

설치
    pip install pyserial opencv-python numpy

실행
    python collect.py --port COM5 --calib calibration.json
    python collect.py --port /dev/ttyUSB0 --calib calibration.json --camera 0
    python collect.py --demo --calib calibration.json          # 장비 없이 연습

키
    Space : 에피소드 시작 / 끝 (미리보기 창이 선택된 상태에서)
    q, Esc: 수집 종료

결과 폴더
    data/session_YYYYmmdd_HHMMSS/
        video.mp4        웹캠 영상 (30 fps, h264 계열 mp4v)
        sensor.csv       host_s, esp_s, pressure_raw, pressure_n, ax..gz, episode_id
        frames.csv       frame_idx, host_s, dropped
        episodes.csv     episode_id, start_host_s, end_host_s, verifier, note
        meta.json        기기·캘리브레이션·동기화·품질 요약 (데이터 카드)
"""

import argparse
import csv
import datetime as dt
import json
import math
import os
import statistics
import sys
import threading
import time

SCHEMA = "tactile-session/1.0"
ESP_WRAP_MS = (2 ** 32) / 1000.0        # micros() 32비트 랩 = 약 71.6분
FIELDS = ["host_s", "esp_s", "pressure_raw", "pressure_n",
          "ax", "ay", "az", "gx", "gy", "gz", "episode_id"]


# ----------------------------------------------------------------------------
# 보조
# ----------------------------------------------------------------------------

def load_calibration(path):
    if not path:
        return None
    with open(path, "r", encoding="utf-8") as f:
        cal = json.load(f)
    fit = cal.get("fit", {})
    for key in ("a", "b", "raw0"):
        if key not in fit:
            raise SystemExit(f"{path} 에 fit.{key} 가 없습니다. calibrate.py 로 다시 만드세요.")
    return cal


def raw_to_newton(raw, cal):
    """N = a * max(raw - raw0, 0) ^ b. 캘리브레이션이 없으면 None."""
    if cal is None:
        return None
    fit = cal["fit"]
    dx = max(float(raw) - float(fit["raw0"]), 0.0)
    return float(fit["a"]) * (dx ** float(fit["b"]))


def parse_sensor_line(line):
    """'t_ms,raw,ax,ay,az,gx,gy,gz' → (t_ms, raw, ax..gz) 또는 None."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    parts = line.split(",")
    if len(parts) != 8:
        return None
    try:
        t_ms = float(parts[0])
        raw = int(float(parts[1]))
        ax, ay, az, gx, gy, gz = (float(p) for p in parts[2:])
    except ValueError:
        return None
    return t_ms, raw, ax, ay, az, gx, gy, gz


# ----------------------------------------------------------------------------
# 입력 소스
# ----------------------------------------------------------------------------

class SerialSource:
    def __init__(self, port_name, baud):
        import serial
        self.ser = serial.Serial(port_name, baud, timeout=0.5)
        time.sleep(0.8)
        self.ser.reset_input_buffer()

    def readline(self):
        return self.ser.readline().decode("utf-8", errors="ignore")

    def close(self):
        try:
            self.ser.close()
        except Exception:
            pass


class DemoSource:
    """보드 없이 전체 파이프라인을 검증하기 위한 가짜 100 Hz 스트림."""

    def __init__(self):
        self.t0 = time.perf_counter()
        self.i = 0
        self.phase_start = 0.0
        self.a_true, self.b_true, self.raw0_true = 0.000403, 1.30, 35

    def _force(self, t):
        # 2초마다 0.9초간 누르는 패턴 (0.6 / 2.0 / 4.0 N 세기를 섞는다)
        cyc = t % 2.0
        if cyc < 0.9:
            level = [0.9, 2.0, 4.0][int(t // 2.0) % 3]
            ramp = min(1.0, cyc / 0.15, (0.9 - cyc) / 0.15)
            return level * max(ramp, 0.0)
        return 0.0

    def readline(self):
        now = time.perf_counter()
        t = now - self.t0
        next_t = self.t0 + (self.i + 1) * 0.01
        if next_t > now:
            time.sleep(next_t - now)
        self.i += 1
        f = self._force(t)
        x = (f / self.a_true) ** (1.0 / self.b_true) if f > 0 else 0.0
        raw = self.raw0_true + x + 5.0 * math.sin(self.i / 3.1)
        raw = int(max(0, min(4095, round(raw))))
        wob = math.sin(self.i / 11.0)
        return (f"{self.i * 10.0:.3f},{raw},{0.02 * wob:.3f},{0.98:.3f},{0.05 * wob:.3f},"
                f"{1.2 * wob:.2f},{-0.8 * wob:.2f},{0.4 * wob:.2f}\n")

    def close(self):
        pass


# ----------------------------------------------------------------------------
# 센서 읽기 스레드
# ----------------------------------------------------------------------------

class SensorReader(threading.Thread):
    def __init__(self, source, clock_origin, cal, csv_writer, csv_file, lock):
        super().__init__(daemon=True)
        self.source = source
        self.t0 = clock_origin
        self.cal = cal
        self.w = csv_writer
        self.f = csv_file
        self.lock = lock

        self.stop_evt = threading.Event()
        self.current_episode = 0        # 메인 스레드가 바꾼다
        self.rows = 0
        self.last_raw = 0
        self.saturated = 0
        self.pmin, self.pmax = 10 ** 9, -1
        self.first_host = None
        self.last_host = None
        self.first_esp = None
        self.last_esp = None
        self._esp_offset = 0.0
        self._prev_esp = None
        self.offset_samples = []
        self.max_gap = 0.0
        self.gaps = 0
        self.error = None

    def run(self):
        try:
            while not self.stop_evt.is_set():
                line = self.source.readline()
                host_t = time.perf_counter()
                parsed = parse_sensor_line(line)
                if parsed is None:
                    continue
                t_ms, raw, ax, ay, az, gx, gy, gz = parsed

                # 마이크로s 카운터 랩(71.6분) 보정
                if self._prev_esp is not None and t_ms < self._prev_esp - 60000:
                    self._esp_offset += ESP_WRAP_MS
                self._prev_esp = t_ms
                esp_s = (t_ms + self._esp_offset) / 1000.0
                host_s = host_t - self.t0
                n = raw_to_newton(raw, self.cal)

                if self.last_host is not None:
                    gap = (host_s - self.last_host) * 1000.0
                    self.max_gap = max(self.max_gap, gap)
                    if gap > 25.0:
                        self.gaps += 1
                if self.first_host is None:
                    self.first_host = host_s
                    self.first_esp = esp_s
                self.last_host = host_s
                self.last_esp = esp_s
                self.offset_samples.append(host_s - esp_s)

                self.last_raw = raw
                if raw >= 4090:
                    self.saturated += 1
                self.pmin = min(self.pmin, raw)
                self.pmax = max(self.pmax, raw)
                self.rows += 1

                with self.lock:
                    self.w.writerow([
                        f"{host_s:.4f}", f"{esp_s:.3f}", raw,
                        "" if n is None else f"{n:.4f}",
                        f"{ax:.3f}", f"{ay:.3f}", f"{az:.3f}",
                        f"{gx:.2f}", f"{gy:.2f}", f"{gz:.2f}",
                        self.current_episode,
                    ])
                    if self.rows % 100 == 0:
                        self.f.flush()
        except Exception as exc:                      # 시리얼 끊김 등
            self.error = f"{type(exc).__name__}: {exc}"
        finally:
            with self.lock:
                self.f.flush()


# ----------------------------------------------------------------------------
# 영상
# ----------------------------------------------------------------------------

class DemoCamera:
    """--demo 에서 쓰는 합성 영상. 웹캠 없이도 MP4 파이프라인을 검증한다."""

    def __init__(self, w=640, h=480):
        self.w, self.h = w, h
        self.i = 0
        self._np = None

    def read(self):
        import numpy as np
        img = np.full((self.h, self.w, 3), 22, dtype=np.uint8)
        cx = int(self.w * (0.5 + 0.2 * math.sin(self.i / 20.0)))
        cy = int(self.h * 0.6)
        img[cy:cy + 60, cx - 30:cx + 30] = (200, 200, 200)
        img[cy - 90:cy, cx - 6:cx + 6] = (150, 150, 150)
        cv2 = self._cv2()
        cv2.putText(img, "DEMO FRAME %05d" % self.i, (20, 40),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (90, 200, 180), 1, cv2.LINE_AA)
        self.i += 1
        return True, img

    @staticmethod
    def _cv2():
        import cv2
        return cv2

    def release(self):
        pass


def open_camera(index, width, height, fps):
    import cv2
    cap = cv2.VideoCapture(index)
    if not cap.isOpened():
        return None
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    cap.set(cv2.CAP_PROP_FPS, fps)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


def ask_verifier(index, start_s, end_s):
    """에피소드별 성공/실패를 묻는다. Enter=성공, f=실패, s=건너뜀."""
    while True:
        ans = input(f"  에피소드 {index} ({start_s:.1f}–{end_s:.1f}s) 성공? "
                    f"[Enter=성공 / f=실패 / s=미라벨] ").strip().lower()
        if ans == "":
            return "success"
        if ans in ("f", "fail", "실패"):
            return "fail"
        if ans in ("s", "skip", "미라벨"):
            return "unlabeled"
        print("    Enter, f, s 중 하나로 답하세요.")


# ----------------------------------------------------------------------------
# 메인
# ----------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="ESP32 촉각 로거 + 웹캠 동시 수집기")
    ap.add_argument("--port", help="시리얼 포트 (예: COM5, /dev/ttyUSB0)")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--camera", type=int, default=0, help="웹캠 번호 (기본 0)")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--out", default="data", help="세션 폴더를 만들 상위 경로")
    ap.add_argument("--calib", help="calibration.json 경로 (없으면 raw 만 기록)")
    ap.add_argument("--task", default="phantom_injection", help="과제 이름")
    ap.add_argument("--subject", default="", help="측정 대상(익명 ID 권장: S01)")
    ap.add_argument("--operator", default="", help="수집자")
    ap.add_argument("--verifier", choices=["success", "fail", "unlabeled"],
                    help="에피소드 라벨을 묻지 않고 일괄 지정 (자동 수집용)")
    ap.add_argument("--seconds", type=float, default=None, help="지정 시간(초) 후 자동 종료")
    ap.add_argument("--no-preview", action="store_true", help="미리보기 창 없이 수집")
    ap.add_argument("--demo", action="store_true", help="장비 없이 합성 센서·영상으로 연습")
    args = ap.parse_args()

    cal = load_calibration(args.calib)
    if cal is None:
        print("※ 캘리브레이션 없이 실행합니다. pressure_n 은 비고 raw 만 기록됩니다.")

    # ---- 세션 폴더 ----
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    session_dir = os.path.join(args.out, f"session_{stamp}")
    os.makedirs(session_dir, exist_ok=True)
    paths = {
        "video": os.path.join(session_dir, "video.mp4"),
        "sensor": os.path.join(session_dir, "sensor.csv"),
        "frames": os.path.join(session_dir, "frames.csv"),
        "episodes": os.path.join(session_dir, "episodes.csv"),
        "meta": os.path.join(session_dir, "meta.json"),
    }

    # ---- 입력 소스 ----
    if args.demo:
        source = DemoSource()
        cam = DemoCamera()
    else:
        if not args.port:
            raise SystemExit("--port 가 필요합니다. 연습만 하려면 --demo 를 붙이세요.")
        try:
            source = SerialSource(args.port, args.baud)
        except ImportError:
            raise SystemExit("pyserial 이 없습니다: pip install pyserial")
        import cv2
        cam = open_camera(args.camera, args.width, args.height, args.fps)
        if cam is None:
            raise SystemExit(f"카메라 {args.camera} 를 열 수 없습니다. 다른 번호를 쓰거나 웹캠을 확인하세요.")

    # 실제 해상도 확인
    import cv2
    if args.demo:
        vw, vh = cam.w, cam.h
    else:
        vw = int(cam.get(cv2.CAP_PROP_FRAME_WIDTH)) or args.width
        vh = int(cam.get(cv2.CAP_PROP_FRAME_HEIGHT)) or args.height
    fps = float(args.fps)

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    vw_writer = cv2.VideoWriter(paths["video"], fourcc, fps, (vw, vh))
    if not vw_writer.isOpened():
        raise SystemExit("MP4 기록기를 열 수 없습니다. opencv-python 설치 상태를 확인하세요.")

    # ---- CSV 준비 ----
    lock = threading.Lock()
    f_sensor = open(paths["sensor"], "w", newline="", encoding="utf-8")
    w_sensor = csv.writer(f_sensor)
    w_sensor.writerow(FIELDS)

    f_frames = open(paths["frames"], "w", newline="", encoding="utf-8")
    w_frames = csv.writer(f_frames)
    w_frames.writerow(["frame_idx", "host_s", "dropped"])

    t0 = time.perf_counter()
    if args.demo:
        source.t0 = t0          # 데모 스트림도 같은 시작점을 쓰게 맞춘다
        source.i = 0
    reader = SensorReader(source, t0, cal, w_sensor, f_sensor, lock)
    reader.start()

    print(f"저장 폴더: {os.path.abspath(session_dir)}")
    print("수집 중... Space=에피소드 시작/끝, q/Esc=종료" if not args.no_preview
          else "수집 중... (미리보기 없음) Ctrl+C=종료")

    # ---- 수집 루프 ----
    episodes = []           # dict(id, start, end, verifier, note)
    episode_open = None
    frame_idx = 0
    dropped = 0
    last_frame_t = None
    t_start = time.perf_counter()
    key = None
    state_lock = threading.Lock()

    try:
        while True:
            ok, frame = cam.read()
            now = time.perf_counter()
            if not ok:
                dropped += 1
                time.sleep(0.02)
                continue
            host_s = now - t0

            if last_frame_t is not None:
                gap = host_s - last_frame_t
                missing = max(int(round(gap * fps)) - 1, 0)
                if missing:
                    dropped += missing
            last_frame_t = host_s

            vw_writer.write(frame)

            with lock:
                w_frames.writerow([frame_idx, f"{host_s:.4f}", dropped])
                if frame_idx % 30 == 0:
                    f_frames.flush()
            frame_idx += 1

            # 데모: 미리보기가 없으면 에피소드 2개를 자동으로 표시한다
            if args.demo and args.no_preview:
                if episode_open is None and len(episodes) < 2:
                    next_start = 1.0 if len(episodes) == 0 else 5.0
                    if host_s >= next_start:
                        episode_open = {"id": len(episodes) + 1, "start": host_s,
                                        "end": None, "verifier": None, "note": ""}
                        reader.current_episode = episode_open["id"]
                elif episode_open is not None and host_s >= episode_open["start"] + 1.5:
                    episode_open["end"] = host_s
                    episodes.append(episode_open)
                    episode_open = None
                    reader.current_episode = 0

            if not args.no_preview:
                overlay = frame.copy()
                latest_n = raw_to_newton(reader.last_raw, cal)
                label = f"{latest_n:.2f} N" if latest_n is not None else "-"
                cv2.putText(overlay, f"t={host_s:6.1f}s  rows={reader.rows}  "
                                     f"raw={reader.last_raw}  P={label}",
                            (16, vh - 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                            (240, 240, 240), 1, cv2.LINE_AA)
                if episode_open:
                    cv2.circle(overlay, (vw - 28, 28), 10, (60, 60, 220), -1)
                cv2.imshow("tactile collect (Space=episode, q=quit)", overlay)
                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), 27):
                    break
                if key == 32:                     # Space
                    state_lock.acquire()
                    if episode_open is None:
                        episode_open = {"id": len(episodes) + 1, "start": host_s,
                                        "end": None, "verifier": None, "note": ""}
                        reader.current_episode = episode_open["id"]
                        print(f"\n  ● 에피소드 {episode_open['id']} 시작 ({host_s:.2f}s)")
                    else:
                        episode_open["end"] = host_s
                        episodes.append(episode_open)
                        print(f"  ■ 에피소드 {episode_open['id']} 끝 "
                              f"({host_s - episode_open['start']:.1f}초)")
                        episode_open = None
                        reader.current_episode = 0
                    state_lock.release()
            else:
                time.sleep(max(0.0, (t0 + frame_idx / fps) - time.perf_counter()))

            if args.seconds is not None and (time.perf_counter() - t_start) > args.seconds:
                break
    except KeyboardInterrupt:
        print("\n사용자가 중단했습니다.")
    finally:
        # 열린 에피소드 닫기
        if episode_open is not None:
            episode_open["end"] = time.perf_counter() - t0
            episodes.append(episode_open)
        reader.stop_evt.set()
        reader.join(timeout=2.0)
        cam.release()
        vw_writer.release()
        if not args.no_preview:
            cv2.destroyAllWindows()
        with lock:
            f_frames.close()
            f_sensor.close()
        source.close()

    # ---- Verifier 라벨 ----
    if episodes:
        print("\nVerifier 라벨 (에피소드 성공/실패)")
        for ep in episodes:
            ep.setdefault("note", "")
            if args.verifier:
                ep["verifier"] = args.verifier
            elif sys.stdin.isatty():
                ep["verifier"] = ask_verifier(ep["id"], ep["start"], ep["end"])
            else:
                ep["verifier"] = "unlabeled"
            print(f"  · 에피소드 {ep['id']} → {ep['verifier']}")
    else:
        print("\n※ 에피소드가 표시되지 않았습니다. 모든 행의 episode_id 는 0 입니다.")

    with open(paths["episodes"], "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["episode_id", "start_host_s", "end_host_s", "duration_s",
                    "verifier", "note"])
        for ep in episodes:
            w.writerow([ep["id"], f"{ep['start']:.4f}", f"{ep['end']:.4f}",
                        f"{ep['end'] - ep['start']:.3f}", ep["verifier"], ep["note"]])

    # ---- 품질·동기화 요약 ----
    duration = (reader.last_host - reader.first_host) if reader.first_host is not None else 0.0
    measured_hz = (reader.rows - 1) / duration if duration > 0 and reader.rows > 1 else 0.0
    # 도착 지연(host−esp)은 "느려지기만 하는" 값이다. 가장 빠른 패킷을 기준점(anchor)으로 잡고
    # 나머지가 얼마나 늦게 도착했는지를 확산(spread)으로 기록한다.
    offsets = reader.offset_samples
    if offsets:
        anchor = min(offsets)
        delays = sorted((o - anchor) * 1000.0 for o in offsets)
        def pct(q):
            return delays[min(len(delays) - 1, int(len(delays) * q))]
        sync_stats = {
            "anchor_offset_ms": round(anchor * 1000.0, 2),
            "delay_p50_ms": round(pct(0.50), 2),
            "delay_p95_ms": round(pct(0.95), 2),
            "delay_p99_ms": round(pct(0.99), 2),
            "delay_max_ms": round(delays[-1], 2),
        }
    else:
        sync_stats = {"anchor_offset_ms": 0, "delay_p50_ms": 0,
                      "delay_p95_ms": 0, "delay_p99_ms": 0, "delay_max_ms": 0}

    meta = {
        "schema": SCHEMA,
        "session_id": f"session_{stamp}",
        "created_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "files": {k: os.path.basename(v) for k, v in paths.items()},
        "clock": {
            "reference": "time.perf_counter() — PC 단일 클록",
            "note": "센서와 영상 모두 같은 클록으로 찍었다. host_s = 클록 − 세션 시작",
        },
        "device": {
            "mcu": "ESP32 DevKitC (WROOM-32)",
            "firmware": "tactile_logger_v0.1.1",
            "fsr": "Interlink FSR402 (12.07 mm 활성부, 0.53 mm)",
            "imu": "MPU6050 (GY-521)",
            "adc_bits": 12,
            "pull_down_ohm": (cal or {}).get("device", {}).get("pull_down_ohm", 10000),
        },
        "calibration": None if cal is None else {
            "a": cal["fit"]["a"], "b": cal["fit"]["b"], "raw0": cal["fit"]["raw0"],
            "r2_log": cal["fit"].get("r2_log"),
            "valid_n": cal["fit"].get("valid_n"),
            "valid_raw": cal["fit"].get("valid_raw"),
            "created_at": cal.get("created_at"),
        },
        "sampling": {
            "sensor_target_hz": 100,
            "sensor_measured_hz": round(measured_hz, 2),
            "sensor_rows": reader.rows,
            "sensor_duration_s": round(duration, 3),
            "video_fps": fps,
            "video_frames": frame_idx,
            "video_width": vw,
            "video_height": vh,
        },
        "sync": {
            **sync_stats,
            "meaning": "anchor_offset = 가장 빠른 센서 패킷의 (host−esp). delay_* = 나머지 패킷의 추가 지연. "
                       "영상-센서 정렬 오차는 delay_p95 + 카메라 버퍼 지연(1프레임 이내)으로 본다.",
            "video_start_host_s": 0.0,
            "max_sensor_gap_ms": round(reader.max_gap, 1),
            "gaps_over_25ms": reader.gaps,
            "dropped_video_frames": dropped,
        },
        "quality": {
            "pressure_raw_min": None if reader.pmin > 4095 else reader.pmin,
            "pressure_raw_max": None if reader.pmax < 0 else reader.pmax,
            "saturated_rows": reader.saturated,
            "saturated_pct": round(reader.saturated / reader.rows * 100.0, 3) if reader.rows else 0.0,
            "serial_error": reader.error,
        },
        "labels": {
            "task": args.task,
            "subject": args.subject,
            "operator": args.operator,
            "verifier_scheme": "binary success/fail per episode (criteria in SOP §6-2)",
            "protocol_version": "v0.1",
        },
        "episodes": [
            {"episode_id": ep["id"],
             "start_host_s": round(ep["start"], 3),
             "end_host_s": round(ep["end"], 3),
             "duration_s": round(ep["end"] - ep["start"], 3),
             "verifier": ep["verifier"], "note": ep.get("note", "")}
            for ep in episodes
        ],
        "lerobot_map": {
            "fps": fps,
            "note": "LeRobotDataset v3 로 옮길 때: 센서 CSV → Parquet, video.mp4 → videos/, "
                    "이 meta.json → meta/info.json 의 features·fps·task 로 매핑한다.",
            "features": {
                "observation.state": ["pressure_n", "ax", "ay", "az", "gx", "gy", "gz"],
                "observation.images.wrist": "video.mp4",
                "task_index": "labels.task",
                "episode_index": "episodes[].episode_id",
                "next.done": "episodes[].verifier == 'success'",
            },
        },
    }
    with open(paths["meta"], "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    # ---- 콘솔 요약 ----
    print("\n=== 수집 결과 ===")
    print(f"세션 폴더 : {os.path.abspath(session_dir)}")
    print(f"센서      : {reader.rows:,}행, {duration:.1f}초, 실제 {measured_hz:.1f} Hz "
          f"(목표 100 Hz)")
    print(f"영상      : {frame_idx:,}프레임, {fps:.0f} fps, {vw}x{vh}, 드롭 {dropped}")
    print(f"동기화    : 기준 오프셋 {sync_stats['anchor_offset_ms']:+.1f} ms, "
          f"지연 p95 {sync_stats['delay_p95_ms']:.1f} ms / 최대 {sync_stats['delay_max_ms']:.1f} ms")
    print(f"압력      : raw {meta['quality']['pressure_raw_min']}~{meta['quality']['pressure_raw_max']}, "
          f"포화 {meta['quality']['saturated_pct']:.2f}%")
    print(f"에피소드  : {len(episodes)}개")
    if reader.error:
        print(f"⚠ 시리얼 오류: {reader.error}")
    if measured_hz < 90:
        print("⚠ 100 Hz보다 낮습니다. 시리얼 모니터를 닫고 USB 직결로 다시 시도하세요.")
    if meta["quality"]["saturated_pct"] > 1.0:
        print("⚠ 압력 포화가 1%를 넘습니다. 누르는 힘을 줄이거나 저항 값을 바꾸세요.")
    print("\n다음: python qc.py " + os.path.abspath(session_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
