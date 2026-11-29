/* ============================================================
   Medical Physical AI Data Infrastructure — Stealth
   Interactive procedure data viewer.

   All signals below are GENERATED LOCALLY from a seeded
   pseudo-random source. They are a representative synthetic
   profile for pipeline validation — not recorded patient data.
   ============================================================ */

(function () {
  'use strict';

  var DT = 0.01;                 /* 100 Hz sample interval (s) */
  var root = document.documentElement;

  /* ---------------- small math helpers ---------------- */

  function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }

  function smoothstep(k) {
    k = clamp(k, 0, 1);
    return k * k * (3 - 2 * k);
  }

  /* deterministic PRNG so the demo looks identical on every load */
  function mulberry32(seed) {
    var a = seed >>> 0;
    return function () {
      a = (a + 0x6D2B79F5) >>> 0;
      var t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  /* keyframe interpolation with eased segments */
  function track(keys, t) {
    if (t <= keys[0][0]) return keys[0][1];
    var last = keys.length - 1;
    if (t >= keys[last][0]) return keys[last][1];
    for (var i = 1; i <= last; i++) {
      if (t <= keys[i][0]) {
        var t0 = keys[i - 1][0], v0 = keys[i - 1][1];
        var t1 = keys[i][0], v1 = keys[i][1];
        var k = (t - t0) / (t1 - t0);
        return v0 + (v1 - v0) * smoothstep(k);
      }
    }
    return keys[last][1];
  }

  /* smooth 0..1 gate that is 1 between a and b, ramping over r seconds */
  function band(t, a, b, r) {
    r = r || 0.2;
    if (t < a - r || t > b + r) return 0;
    if (t < a) return smoothstep((t - (a - r)) / r);
    if (t > b) return smoothstep((b + r - t) / r);
    return 1;
  }

  /* ---------------- formatting ---------------- */

  function num(v, d) {
    var lim = Math.pow(10, -d) / 2;
    if (Math.abs(v) < lim) v = 0;
    var s = Math.abs(v).toFixed(d);
    return (v < 0 ? '\u2212' : '') + s;
  }

  /* ---------------- scenarios ---------------- */

  function buildSamples(duration, fn) {
    var n = Math.round(duration / DT) + 1;
    var out = new Array(n);
    for (var i = 0; i < n; i++) out[i] = fn(i * DT, i);
    return out;
  }

  var SCENARIOS = {
    needle: {
      id: 'needle',
      task: 'precision needle insertion',
      desc: '바늘 삽입 \u2014 접근\u00b7진입\u00b7목표 유지\u00b7회수 4단계에서 축 방향 힘과 자세를 100 Hz로 동기 기록합니다.',
      duration: 9.0,
      phases: [[0, 2.4, 'approach'], [2.4, 3.35, 'entry'], [3.35, 7.2, 'hold'], [7.2, 9.0, 'retract']],
      view: { xMin: -1.3, xMax: 1.7, zMin: -1.4, zMax: 24.6 },
      target: { x: 0.40, z: 22.0 },
      forceMax: 3.4,
      angleMax: 5,
      build: function () {
        var rand = mulberry32(20261129);
        var zK = [[0, 0.0], [1.2, 2.1], [2.4, 4.0], [2.9, 5.3], [3.35, 21.3], [3.9, 22.1],
                  [5.0, 21.75], [6.2, 22.15], [7.2, 22.0], [7.75, 9.2], [8.3, 4.7], [9.0, 3.9]];
        var xK = [[0, -0.45], [1.4, -0.10], [2.4, 0.52], [3.35, 0.36], [4.6, 0.58],
                  [5.8, 0.42], [7.2, 0.41], [8.2, 0.30], [9.0, 0.22]];
        var fK = [[0, 0.10], [1.2, 0.18], [2.4, 0.30], [3.05, 0.44], [3.32, 2.92], [3.55, 1.62],
                  [3.9, 1.42], [5.0, 1.72], [6.2, 1.95], [7.2, 1.88], [7.55, 0.62], [8.1, 0.26], [9.0, 0.14]];
        var pK = [[0, -3.4], [1.4, -2.6], [2.4, -1.9], [3.35, -0.3], [4.6, 0.7],
                  [5.8, 0.1], [7.2, -0.3], [8.2, -0.9], [9.0, -1.1]];
        var rK = [[0, 1.2], [1.4, 0.8], [2.4, 0.4], [3.35, -0.9], [4.6, -0.2],
                  [5.8, 0.6], [7.2, 0.4], [8.2, 0.8], [9.0, 0.9]];

        return buildSamples(9.0, function (t) {
          var hold = band(t, 3.35, 7.2, 0.35);
          var entry = band(t, 2.4, 3.35, 0.25);
          var breathe = 0.15 * Math.sin(2 * Math.PI * 0.27 * t) * hold;
          var tremor = 0.013 * Math.sin(2 * Math.PI * 8.3 * t) + 0.010 * Math.sin(2 * Math.PI * 13.7 * t + 1.1);
          var drift = 0.02 * Math.sin(2 * Math.PI * 1.7 * t) * hold;
          return {
            x: track(xK, t) + drift + 0.008 * Math.sin(2 * Math.PI * 5.1 * t),
            z: track(zK, t) + 0.06 * Math.sin(2 * Math.PI * 0.9 * t) * entry,
            f: Math.max(0, track(fK, t) + breathe + tremor + (rand() - 0.5) * 0.02),
            p: track(pK, t) + 0.10 * Math.sin(2 * Math.PI * 0.7 * t) * (hold + entry),
            r: track(rK, t) + 0.08 * Math.sin(2 * Math.PI * 0.9 * t + 0.6) * (hold + entry)
          };
        });
      }
    },

    probe: {
      id: 'probe',
      task: 'ultrasound probe guidance',
      desc: '프로브 유도 \u2014 접촉면을 스캔하는 동안 위치\u00b7접촉 힘\u00b7기울기 보정을 같은 시간축에 기록합니다.',
      duration: 8.0,
      phases: [[0, 2.3, 'approach'], [2.3, 2.9, 'entry'], [2.9, 6.9, 'hold'], [6.9, 8.0, 'retract']],
      view: { xMin: -13.5, xMax: 13.5, zMin: -0.9, zMax: 4.4 },
      target: { x: 5.0, z: 2.85 },
      forceMax: 5.0,
      angleMax: 9,
      build: function () {
        var rand = mulberry32(4417);
        var zK = [[0, 0.0], [1.2, 0.30], [2.3, 0.85], [2.9, 2.70], [4.0, 2.95],
                  [5.4, 2.80], [6.9, 2.86], [7.4, 1.10], [8.0, 0.25]];
        var xK = [[0, -9.5], [1.2, -11.0], [2.3, -7.0], [2.9, -9.6], [3.9, 6.4], [4.6, 9.2],
                  [5.4, 2.0], [6.0, -7.4], [6.6, 3.2], [6.9, 5.0], [8.0, 4.2]];
        var fK = [[0, 0.05], [1.2, 0.18], [2.3, 0.62], [2.9, 3.05], [3.3, 4.25], [4.6, 4.05],
                  [5.4, 3.35], [6.6, 4.15], [6.9, 4.05], [7.4, 1.35], [8.0, 0.20]];
        var pK = [[0, -5.5], [1.2, -7.2], [2.3, -8.0], [2.9, -5.2], [3.9, 4.8], [4.6, 6.0],
                  [5.4, -2.4], [6.0, -4.8], [6.6, 1.6], [8.0, 0.4]];
        var rK = [[0, 0.0], [2.3, 2.6], [3.9, -2.9], [5.4, 1.7], [6.6, -1.9], [8.0, 0.3]];

        return buildSamples(8.0, function (t) {
          var contact = band(t, 2.9, 6.9, 0.3);
          var sweep = 0.30 * Math.sin(2 * Math.PI * 0.62 * t - 0.4) * contact;
          var tremor = 0.02 * Math.sin(2 * Math.PI * 9.1 * t) + 0.012 * Math.sin(2 * Math.PI * 15.3 * t);
          return {
            x: track(xK, t) + 0.10 * Math.sin(2 * Math.PI * 3.4 * t),
            z: track(zK, t) + 0.05 * Math.sin(2 * Math.PI * 1.1 * t) * contact,
            f: Math.max(0, track(fK, t) + sweep + tremor + (rand() - 0.5) * 0.04),
            p: track(pK, t) + 0.35 * Math.sin(2 * Math.PI * 0.31 * t + 0.8) * contact,
            r: track(rK, t) + 0.25 * Math.sin(2 * Math.PI * 0.47 * t) * contact
          };
        });
      }
    },

    aspiration: {
      id: 'aspiration',
      task: 'micro-aspiration trajectory',
      desc: '미세 흡인 \u2014 저진폭 미세 조작에서의 드리프트와 힘 변화를 고해상도로 기록합니다.',
      duration: 7.0,
      phases: [[0, 1.6, 'approach'], [1.6, 3.4, 'entry'], [3.4, 5.2, 'hold'], [5.2, 7.0, 'retract']],
      view: { xMin: -0.62, xMax: 0.95, zMin: -0.9, zMax: 10.4 },
      target: { x: 0.31, z: 8.85 },
      forceMax: 0.9,
      angleMax: 2.2,
      build: function () {
        var rand = mulberry32(7731);
        var zK = [[0, 0.0], [0.8, 0.70], [1.6, 1.40], [2.4, 3.60], [3.4, 8.60], [4.2, 8.90],
                  [5.2, 8.80], [5.8, 4.60], [6.4, 1.60], [7.0, 0.90]];
        var xK = [[0, -0.20], [1.6, 0.12], [2.4, 0.34], [3.4, 0.24], [4.2, 0.31],
                  [5.2, 0.26], [6.4, 0.14], [7.0, 0.08]];
        var fK = [[0, 0.03], [1.6, 0.06], [2.4, 0.14], [3.4, 0.52], [3.7, 0.74], [4.3, 0.44],
                  [5.2, 0.38], [5.8, 0.16], [6.4, 0.07], [7.0, 0.03]];
        var pK = [[0, -1.2], [1.6, 0.5], [2.4, 0.2], [3.4, -0.7], [4.2, 0.6],
                  [5.2, 0.3], [6.4, -0.2], [7.0, 0.0]];
        var rK = [[0, 0.7], [1.6, -0.4], [2.4, 0.5], [3.4, -0.6], [4.2, 0.8],
                  [5.2, -0.3], [6.4, 0.2], [7.0, 0.0]];

        return buildSamples(7.0, function (t) {
          var work = band(t, 2.0, 5.6, 0.3);
          var tremor = 0.016 * Math.sin(2 * Math.PI * 7.9 * t) + 0.010 * Math.sin(2 * Math.PI * 12.1 * t + 2.0);
          return {
            x: track(xK, t) + 0.006 * Math.sin(2 * Math.PI * 4.3 * t) * work,
            z: track(zK, t) + 0.03 * Math.sin(2 * Math.PI * 1.3 * t) * work,
            f: Math.max(0, track(fK, t) + tremor + (rand() - 0.5) * 0.012),
            p: track(pK, t) + 0.10 * Math.sin(2 * Math.PI * 1.7 * t) * work,
            r: track(rK, t) + 0.09 * Math.sin(2 * Math.PI * 2.1 * t + 0.9) * work
          };
        });
      }
    }
  };

  var PHASE_KO = {
    approach: { en: 'APPROACH', ko: '접근' },
    entry:    { en: 'ENTRY', ko: '진입' },
    hold:     { en: 'TARGET HOLD', ko: '목표 유지' },
    retract:  { en: 'RETRACT', ko: '회수' }
  };

  /* build once */
  Object.keys(SCENARIOS).forEach(function (k) {
    var sc = SCENARIOS[k];
    sc.samples = sc.build();
    sc.count = sc.samples.length;
  });

  /* ---------------- state ---------------- */

  var state = {
    id: 'needle',
    t: 0,
    playing: false,
    speed: 1,
    lastTs: 0,
    raf: 0
  };

  var el = {
    tabs: Array.prototype.slice.call(document.querySelectorAll('.tab')),
    desc: document.getElementById('scenario-desc'),
    metaTask: document.getElementById('meta-task'),
    metaSamples: document.getElementById('meta-samples'),
    metaDuration: document.getElementById('meta-duration'),
    playBtn: document.getElementById('play-btn'),
    playLabel: document.getElementById('play-label'),
    scrub: document.getElementById('scrub'),
    clockNow: document.getElementById('clock-now'),
    clockTotal: document.getElementById('clock-total'),
    speedBtns: Array.prototype.slice.call(document.querySelectorAll('.speed-btn')),
    roStage: document.getElementById('ro-stage'),
    roStageKo: document.getElementById('ro-stage-ko'),
    roZ: document.getElementById('ro-z'),
    roX: document.getElementById('ro-x'),
    roF: document.getElementById('ro-f'),
    roPitch: document.getElementById('ro-pitch'),
    roRoll: document.getElementById('ro-roll'),
    roFrame: document.getElementById('ro-frame'),
    roFrames: document.getElementById('ro-frames'),
    stream: document.getElementById('stream-state'),
    trajCanvas: document.getElementById('traj-canvas'),
    sigCanvas: document.getElementById('sig-canvas'),
    csvBtn: document.getElementById('csv-btn'),
    panel: document.getElementById('viewer-panel')
  };

  /* ---------------- canvas plumbing ---------------- */

  var views = { traj: null, sig: null };

  function fitCanvas(canvas) {
    var rect = canvas.getBoundingClientRect();
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var w = Math.max(1, Math.round(rect.width));
    var h = Math.max(1, Math.round(rect.height));
    var pw = Math.round(w * dpr), ph = Math.round(h * dpr);
    if (canvas.width !== pw || canvas.height !== ph) {
      canvas.width = pw;
      canvas.height = ph;
    }
    var ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    return { ctx: ctx, w: w, h: h };
  }

  function niceTicks(min, max, target) {
    var span = max - min;
    if (span <= 0) return [min];
    var raw = span / target;
    var mag = Math.pow(10, Math.floor(Math.log(raw) / Math.LN10));
    var norm = raw / mag;
    var step = (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 5 ? 5 : 10) * mag;
    var ticks = [];
    var v = Math.ceil(min / step) * step;
    for (var guard = 0; v <= max + 1e-9 && guard < 40; v += step, guard++) {
      ticks.push(Math.abs(v) < 1e-9 ? 0 : v);
    }
    return ticks;
  }

  var MONO = 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace';

  function tint(ctx, alpha) {
    ctx.strokeStyle = 'rgba(232,235,238,' + alpha + ')';
  }

  /* ---------------- trajectory plot ---------------- */

  function drawTrajectory(sc, t) {
    var v = views.traj;
    if (!v) return;
    var ctx = v.ctx, w = v.w, h = v.h;
    ctx.clearRect(0, 0, w, h);
    var pad = { l: 40, r: 14, t: 12, b: 26 };
    var W = w - pad.l - pad.r;
    var H = h - pad.t - pad.b;
    if (W <= 10 || H <= 10) return;

    var view = sc.view;
    function mx(x) { return pad.l + (x - view.xMin) / (view.xMax - view.xMin) * W; }
    function mz(z) { return pad.t + (z - view.zMin) / (view.zMax - view.zMin) * H; }

    /* grid */
    var xt = niceTicks(view.xMin, view.xMax, 5);
    var zt = niceTicks(view.zMin, view.zMax, 5);
    ctx.lineWidth = 1;
    ctx.font = '9.5px ' + MONO;
    ctx.fillStyle = '#5b646e';

    ctx.strokeStyle = 'rgba(255,255,255,0.045)';
    xt.forEach(function (x) {
      var px = Math.round(mx(x)) + 0.5;
      ctx.beginPath(); ctx.moveTo(px, pad.t); ctx.lineTo(px, pad.t + H); ctx.stroke();
      ctx.textAlign = 'center'; ctx.textBaseline = 'top';
      ctx.fillText(num(x, Math.abs(x) < 1 && x !== 0 ? 1 : 0), px, pad.t + H + 6);
    });
    zt.forEach(function (z) {
      var py = Math.round(mz(z)) + 0.5;
      ctx.beginPath(); ctx.moveTo(pad.l, py); ctx.lineTo(pad.l + W, py); ctx.stroke();
      ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
      ctx.fillText(num(z, Math.abs(z) < 1 && z !== 0 ? 1 : 0), pad.l - 7, py);
    });

    /* axes */
    ctx.strokeStyle = '#232830';
    ctx.beginPath();
    ctx.moveTo(pad.l + 0.5, pad.t); ctx.lineTo(pad.l + 0.5, pad.t + H);
    ctx.lineTo(pad.l + W, pad.t + H);
    ctx.stroke();

    /* entry surface (z = 0) */
    var sy = Math.round(mz(0)) + 0.5;
    ctx.save();
    ctx.setLineDash([3, 4]);
    ctx.strokeStyle = 'rgba(201,164,95,0.34)';
    ctx.beginPath(); ctx.moveTo(pad.l, sy); ctx.lineTo(pad.l + W, sy); ctx.stroke();
    ctx.restore();
    ctx.fillStyle = 'rgba(201,164,95,0.62)';
    ctx.font = '9px ' + MONO;
    ctx.textAlign = 'right'; ctx.textBaseline = 'bottom';
    ctx.fillText('surface z=0', pad.l + W, sy - 4);

    /* reference path (whole episode) */
    var s = sc.samples;
    ctx.beginPath();
    for (var i = 0; i < s.length; i++) {
      var px2 = mx(s[i].x), py2 = mz(s[i].z);
      if (i === 0) ctx.moveTo(px2, py2); else ctx.lineTo(px2, py2);
    }
    ctx.strokeStyle = 'rgba(232,235,238,0.14)';
    ctx.lineWidth = 1;
    ctx.stroke();

    /* traced path up to now */
    var idx = clamp(Math.round(t / DT), 0, s.length - 1);
    ctx.beginPath();
    for (var j = 0; j <= idx; j++) {
      var ax = mx(s[j].x), az = mz(s[j].z);
      if (j === 0) ctx.moveTo(ax, az); else ctx.lineTo(ax, az);
    }
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.strokeStyle = 'rgba(77,191,166,0.16)';
    ctx.lineWidth = 4;
    ctx.stroke();
    ctx.strokeStyle = '#4dbfa6';
    ctx.lineWidth = 1.25;
    ctx.stroke();

    /* current point */
    var cx = mx(s[idx].x), cz = mz(s[idx].z);
    ctx.save();
    ctx.setLineDash([2, 4]);
    ctx.strokeStyle = 'rgba(77,191,166,0.30)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(pad.l, cz + 0.5); ctx.lineTo(cx, cz + 0.5);
    ctx.moveTo(cx + 0.5, cz); ctx.lineTo(cx + 0.5, pad.t + H);
    ctx.stroke();
    ctx.restore();

    ctx.beginPath(); ctx.arc(cx, cz, 6, 0, Math.PI * 2);
    ctx.fillStyle = 'rgba(77,191,166,0.14)';
    ctx.fill();
    ctx.beginPath(); ctx.arc(cx, cz, 3, 0, Math.PI * 2);
    ctx.fillStyle = '#4dbfa6';
    ctx.fill();

    /* target, drawn last so it stays legible */
    var tx = mx(sc.target.x), tz = mz(sc.target.z);
    ctx.strokeStyle = 'rgba(232,235,238,0.45)';
    ctx.lineWidth = 1;
    ctx.setLineDash([2, 3]);
    ctx.beginPath(); ctx.arc(tx, tz, 6.5, 0, Math.PI * 2); ctx.stroke();
    ctx.setLineDash([]);
    ctx.beginPath();
    ctx.moveTo(tx - 10, tz); ctx.lineTo(tx - 7.5, tz);
    ctx.moveTo(tx + 7.5, tz); ctx.lineTo(tx + 10, tz);
    ctx.moveTo(tx, tz - 10); ctx.lineTo(tx, tz - 7.5);
    ctx.moveTo(tx, tz + 7.5); ctx.lineTo(tx, tz + 10);
    ctx.stroke();
  }

  /* ---------------- signal plot ---------------- */

  function drawSignals(sc, t) {
    var v = views.sig;
    if (!v) return;
    var ctx = v.ctx, w = v.w, h = v.h;
    ctx.clearRect(0, 0, w, h);
    var pad = { l: 44, r: 14, t: 26, b: 22 };
    var W = w - pad.l - pad.r;
    var H = h - pad.t - pad.b;
    if (W <= 10 || H <= 10) return;

    var gap = 26;
    var hA = Math.round((H - gap) * 0.58);
    var hB = H - gap - hA;
    var aTop = pad.t, aBot = pad.t + hA;
    var bTop = aBot + gap, bBot = bTop + hB;
    var dur = sc.duration;
    var fMax = sc.forceMax;
    var aMax = sc.angleMax;

    function tx(time) { return pad.l + (time / dur) * W; }
    function fy(val) { return aBot - clamp(val / fMax, 0, 1.02) * hA; }
    function ay(val) { return bBot - ((clamp(val, -aMax, aMax) + aMax) / (2 * aMax)) * hB; }

    var s = sc.samples;
    var idx = clamp(Math.round(t / DT), 0, s.length - 1);

    ctx.lineWidth = 1;
    ctx.font = '9px ' + MONO;

    /* time grid + labels */
    ctx.strokeStyle = 'rgba(255,255,255,0.045)';
    ctx.fillStyle = '#5b646e';
    for (var sec = 0; sec <= dur + 1e-9; sec += 1) {
      var px = Math.round(tx(sec)) + 0.5;
      ctx.beginPath(); ctx.moveTo(px, aTop); ctx.lineTo(px, bBot); ctx.stroke();
      ctx.textAlign = 'center'; ctx.textBaseline = 'top';
      ctx.fillText(sec + 's', px, bBot + 7);
    }

    /* force grid */
    var fq = fMax / 2;
    ctx.strokeStyle = 'rgba(255,255,255,0.045)';
    [0, fq, fMax].forEach(function (val) {
      var py = Math.round(fy(val)) + 0.5;
      ctx.beginPath(); ctx.moveTo(pad.l, py); ctx.lineTo(pad.l + W, py); ctx.stroke();
      ctx.fillStyle = '#5b646e';
      ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
      ctx.fillText(num(val, fMax < 1 ? 2 : 1), pad.l - 7, py);
    });

    /* angle grid */
    ctx.strokeStyle = 'rgba(255,255,255,0.045)';
    [-aMax, 0, aMax].forEach(function (val) {
      var py = Math.round(ay(val)) + 0.5;
      ctx.beginPath(); ctx.moveTo(pad.l, py); ctx.lineTo(pad.l + W, py); ctx.stroke();
      ctx.fillStyle = '#5b646e';
      ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
      ctx.fillText((val > 0 ? '+' : '') + num(val, Math.abs(val % 1) < 1e-9 ? 0 : 1), pad.l - 7, py);
    });

    /* angle zero axis */
    var zy = Math.round(ay(0)) + 0.5;
    ctx.strokeStyle = '#2a3038';
    ctx.beginPath(); ctx.moveTo(pad.l, zy); ctx.lineTo(pad.l + W, zy); ctx.stroke();

    /* band labels */
    ctx.fillStyle = '#6f7883';
    ctx.textAlign = 'left'; ctx.textBaseline = 'top';
    ctx.fillText('AXIAL FORCE (N)', pad.l + 2, 10);
    ctx.fillText('PITCH / ROLL (\u00b0)', pad.l + 2, bTop - 13);

    /* band divider */
    ctx.strokeStyle = '#20252b';
    ctx.beginPath();
    ctx.moveTo(pad.l, aBot + gap / 2 + 0.5); ctx.lineTo(pad.l + W, aBot + gap / 2 + 0.5);
    ctx.stroke();

    /* --- full traces (context) --- */
    ctx.beginPath();
    for (var i = 0; i < s.length; i++) {
      var p1 = tx(i * DT), q1 = fy(s[i].f);
      if (i === 0) ctx.moveTo(p1, q1); else ctx.lineTo(p1, q1);
    }
    ctx.strokeStyle = 'rgba(77,191,166,0.20)';
    ctx.stroke();

    ctx.beginPath();
    for (var i2 = 0; i2 < s.length; i2++) {
      var p2 = tx(i2 * DT), q2 = ay(s[i2].p);
      if (i2 === 0) ctx.moveTo(p2, q2); else ctx.lineTo(p2, q2);
    }
    ctx.strokeStyle = 'rgba(182,191,201,0.20)';
    ctx.stroke();

    ctx.save();
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    for (var i3 = 0; i3 < s.length; i3++) {
      var p3 = tx(i3 * DT), q3 = ay(s[i3].r);
      if (i3 === 0) ctx.moveTo(p3, q3); else ctx.lineTo(p3, q3);
    }
    ctx.strokeStyle = 'rgba(109,120,132,0.26)';
    ctx.stroke();
    ctx.restore();

    /* --- traced portion --- */
    ctx.beginPath();
    ctx.moveTo(tx(0), aBot);
    for (var k = 0; k <= idx; k++) ctx.lineTo(tx(k * DT), fy(s[k].f));
    ctx.lineTo(tx(idx * DT), aBot);
    ctx.closePath();
    ctx.fillStyle = 'rgba(77,191,166,0.10)';
    ctx.fill();

    ctx.beginPath();
    for (var m = 0; m <= idx; m++) {
      var pm = tx(m * DT), qm = fy(s[m].f);
      if (m === 0) ctx.moveTo(pm, qm); else ctx.lineTo(pm, qm);
    }
    ctx.strokeStyle = '#4dbfa6';
    ctx.lineWidth = 1.5;
    ctx.stroke();

    ctx.beginPath();
    for (var n = 0; n <= idx; n++) {
      var pn = tx(n * DT), qn = ay(s[n].p);
      if (n === 0) ctx.moveTo(pn, qn); else ctx.lineTo(pn, qn);
    }
    ctx.strokeStyle = '#b6bfc9';
    ctx.lineWidth = 1.3;
    ctx.stroke();

    ctx.save();
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    for (var o = 0; o <= idx; o++) {
      var po = tx(o * DT), qo = ay(s[o].r);
      if (o === 0) ctx.moveTo(po, qo); else ctx.lineTo(po, qo);
    }
    ctx.strokeStyle = '#6d7884';
    ctx.lineWidth = 1.2;
    ctx.stroke();
    ctx.restore();

    /* playhead */
    var hx = Math.round(tx(t)) + 0.5;
    ctx.strokeStyle = 'rgba(232,235,238,0.32)';
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(hx, aTop - 2); ctx.lineTo(hx, bBot + 2); ctx.stroke();

    /* current-value markers */
    var cur = s[idx];
    ctx.fillStyle = '#4dbfa6';
    ctx.beginPath(); ctx.arc(hx, fy(cur.f), 2.6, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#b6bfc9';
    ctx.beginPath(); ctx.arc(hx, ay(cur.p), 2.4, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#6d7884';
    ctx.beginPath(); ctx.arc(hx, ay(cur.r), 2.2, 0, Math.PI * 2); ctx.fill();
  }

  /* ---------------- readouts ---------------- */

  function phaseAt(sc, t) {
    for (var i = 0; i < sc.phases.length; i++) {
      var p = sc.phases[i];
      if (t >= p[0] && t < p[1]) return p[2];
    }
    return sc.phases[sc.phases.length - 1][2];
  }

  function updateReadouts(sc) {
    var s = sc.samples;
    var idx = clamp(Math.round(state.t / DT), 0, s.length - 1);
    var cur = s[idx];
    var ph = PHASE_KO[phaseAt(sc, state.t)] || PHASE_KO.approach;

    el.roStage.textContent = ph.en;
    el.roStageKo.textContent = ph.ko;
    el.roZ.textContent = num(cur.z, 2);
    el.roX.textContent = num(cur.x, 2);
    el.roF.textContent = num(cur.f, 2);
    el.roPitch.textContent = num(cur.p, 1);
    el.roRoll.textContent = num(cur.r, 1);
    el.roFrame.textContent = idx;
    el.stream.textContent = '[ ' + num(cur.x, 2) + ', ' + num(cur.z, 2) + ', ' +
      num(cur.f, 2) + ', ' + num(cur.p, 1) + ', ' + num(cur.r, 1) + ' ]';
    el.clockNow.textContent = num(state.t, 2);
  }

  function render() {
    var sc = SCENARIOS[state.id];
    drawTrajectory(sc, state.t);
    drawSignals(sc, state.t);
    updateReadouts(sc);
  }

  /* ---------------- playback ---------------- */

  function frame(ts) {
    var sc = SCENARIOS[state.id];
    if (!state.playing) { state.raf = 0; return; }
    if (!state.lastTs) state.lastTs = ts;
    var dt = (ts - state.lastTs) / 1000;
    state.lastTs = ts;
    if (dt > 0.12) dt = 0.12;

    state.t += dt * state.speed;
    if (state.t >= sc.duration) state.t = 0;   /* loop the episode */

    el.scrub.value = String(clamp(Math.round(state.t / DT), 0, sc.count - 1));
    render();
    state.raf = window.requestAnimationFrame(frame);
  }

  function play() {
    var sc = SCENARIOS[state.id];
    if (state.t >= sc.duration - 1e-6) state.t = 0;
    state.playing = true;
    state.lastTs = 0;
    el.playBtn.classList.add('is-playing');
    el.playBtn.setAttribute('aria-pressed', 'true');
    el.playBtn.setAttribute('aria-label', '일시정지');
    el.playLabel.textContent = 'PAUSE';
    if (!state.raf) state.raf = window.requestAnimationFrame(frame);
  }

  function pause() {
    state.playing = false;
    state.lastTs = 0;
    el.playBtn.classList.remove('is-playing');
    el.playBtn.setAttribute('aria-pressed', 'false');
    el.playBtn.setAttribute('aria-label', '재생');
    el.playLabel.textContent = 'PLAY';
  }

  function toggle() { state.playing ? pause() : play(); }

  /* ---------------- scenario switching ---------------- */

  function setScenario(id) {
    if (!SCENARIOS[id] || id === state.id) return;
    var sc = SCENARIOS[id];
    var wasPlaying = state.playing;

    state.id = id;
    state.t = 0;

    el.tabs.forEach(function (tab) {
      var on = tab.getAttribute('data-scenario') === id;
      tab.classList.toggle('is-active', on);
      tab.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    el.panel.setAttribute('aria-labelledby', 'tab-' + id);

    el.desc.textContent = sc.desc;
    el.metaTask.textContent = sc.task;
    el.metaSamples.textContent = String(sc.count);
    el.metaDuration.textContent = num(sc.duration, 2);
    el.clockTotal.textContent = num(sc.duration, 2);
    el.scrub.max = String(sc.count - 1);
    el.scrub.value = '0';
    el.roFrames.textContent = String(sc.count - 1);

    render();
    if (wasPlaying) play();
  }

  /* ---------------- wiring ---------------- */

  el.tabs.forEach(function (tab) {
    tab.addEventListener('click', function () {
      setScenario(tab.getAttribute('data-scenario'));
    });
  });

  el.playBtn.addEventListener('click', toggle);

  el.scrub.addEventListener('input', function () {
    var sc = SCENARIOS[state.id];
    state.t = clamp(parseInt(el.scrub.value, 10), 0, sc.count - 1) * DT;
    render();
  });

  el.speedBtns.forEach(function (b) {
    b.addEventListener('click', function () {
      state.speed = parseFloat(b.getAttribute('data-speed')) || 1;
      el.speedBtns.forEach(function (x) {
        var on = x === b;
        x.classList.toggle('is-active', on);
        x.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
    });
  });

  /* export the current episode as CSV (synthetic profile) */
  function exportCsv() {
    var sc = SCENARIOS[state.id];
    var rows = ['# representative synthetic profile — not recorded data',
                't_s,x_mm,z_mm,f_axial_n,pitch_deg,roll_deg,phase'];
    for (var i = 0; i < sc.samples.length; i++) {
      var s = sc.samples[i];
      rows.push([
        (i * DT).toFixed(2),
        s.x.toFixed(3), s.z.toFixed(3), s.f.toFixed(3),
        s.p.toFixed(2), s.r.toFixed(2),
        phaseAt(sc, i * DT)
      ].join(','));
    }
    var blob = new Blob([rows.join('\n') + '\n'], { type: 'text/csv;charset=utf-8' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = 'episode_' + sc.id + '_synthetic.csv';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
  }

  if (el.csvBtn) el.csvBtn.addEventListener('click', exportCsv);

  document.addEventListener('keydown', function (e) {
    if (e.key === ' ' && (e.target === document.body || e.target === document.documentElement)) {
      var rect = el.panel.getBoundingClientRect();
      if (rect.top < window.innerHeight && rect.bottom > 0) {
        e.preventDefault();
        toggle();
      }
    }
  });

  /* resize handling */
  function refit() {
    views.traj = fitCanvas(el.trajCanvas);
    views.sig = fitCanvas(el.sigCanvas);
    render();
  }

  if (window.ResizeObserver) {
    var ro = new ResizeObserver(function () { refit(); });
    if (el.trajCanvas.parentElement) ro.observe(el.trajCanvas.parentElement);
    if (el.sigCanvas.parentElement) ro.observe(el.sigCanvas.parentElement);
  } else {
    window.addEventListener('resize', refit);
  }

  /* pause while the tab is hidden */
  document.addEventListener('visibilitychange', function () {
    if (document.hidden) {
      state.lastTs = 0;
    }
  });

  /* ---------------- boot ---------------- */

  function boot() {
    var sc = SCENARIOS[state.id];
    el.clockTotal.textContent = num(sc.duration, 2);
    el.metaSamples.textContent = String(sc.count);
    el.metaDuration.textContent = num(sc.duration, 2);
    el.metaTask.textContent = sc.task;
    el.desc.textContent = sc.desc;
    el.scrub.max = String(sc.count - 1);
    el.roFrames.textContent = String(sc.count - 1);

    views.traj = fitCanvas(el.trajCanvas);
    views.sig = fitCanvas(el.sigCanvas);
    render();

    var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (!reduce) {
      /* start mid-episode so the first screen shows a live trace, then play */
      state.t = 0;
      play();
    } else {
      state.t = sc.duration * 0.42;
      render();
    }
    root.setAttribute('data-app', 'ready');
  }

  /* surface fatal errors as a readable DOM node (and a flag) */
  window.addEventListener('error', function (ev) {
    root.setAttribute('data-app', 'error');
    var box = document.getElementById('js-error');
    if (!box) {
      box = document.createElement('div');
      box.id = 'js-error';
      box.style.cssText = 'position:fixed;left:12px;bottom:12px;z-index:99;max-width:70ch;' +
        'background:#241417;color:#f0c9cf;border:1px solid #6d3038;padding:10px 12px;' +
        'font:12px/1.5 ui-monospace,monospace;white-space:pre-wrap;';
      document.body.appendChild(box);
    }
    box.textContent = 'JS error: ' + (ev.message || 'unknown') +
      (ev.filename ? '\n' : '') + (ev.filename || '') + (ev.lineno ? ':' + ev.lineno : '');
  });

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
