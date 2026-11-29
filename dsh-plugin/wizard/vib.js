/* 振动诊断，浏览器端实现。
 *
 * 与 vibzero 的 Python 版本同算法、同参数：Hilbert 包络、包络谱、
 * 峰/底噪比 3.0 与 6.0 两个阈值、0.7/0.3 的基频与谐波权重。
 * 这里只做全带包络，峭度图和 MED 留在 Python 版；页面上写清了这点。
 */
(function (global) {
  'use strict';

  var BEARING_ORDER = ['6205', '6203'];
  var BEARINGS = {
    '6205': { label: 'CWRU 6205-2RS（驱动端，9 个滚动体）', n: 9, d: 7.94, D: 39.04, alpha: 0 },
    '6203': { label: 'CWRU 6203-2RS（风扇端，8 个滚动体）', n: 8, d: 6.75, D: 28.5, alpha: 0 }
  };

  var EVIDENCE_THRESHOLD = 3.0;
  var STRONG_THRESHOLD = 6.0;
  var ZERO_FLOOR_RATIO = 1e6;

  function nextPow2(n) {
    var p = 1;
    while (p < n) p <<= 1;
    return p;
  }

  /* 原地基 2 FFT，长度必须是 2 的幂。 */
  function fft(re, im) {
    var n = re.length;
    for (var i = 1, j = 0; i < n; i++) {
      var bit = n >> 1;
      for (; j & bit; bit >>= 1) j ^= bit;
      j ^= bit;
      if (i < j) {
        var tr = re[i]; re[i] = re[j]; re[j] = tr;
        var ti = im[i]; im[i] = im[j]; im[j] = ti;
      }
    }
    for (var len = 2; len <= n; len <<= 1) {
      var ang = -2 * Math.PI / len;
      var wr = Math.cos(ang), wi = Math.sin(ang);
      for (var s = 0; s < n; s += len) {
        var cr = 1, ci = 0;
        for (var k = 0; k < len / 2; k++) {
          var ar = re[s + k], ai = im[s + k];
          var br = re[s + k + len / 2], bi = im[s + k + len / 2];
          var xr = br * cr - bi * ci;
          var xi = br * ci + bi * cr;
          re[s + k] = ar + xr; im[s + k] = ai + xi;
          re[s + k + len / 2] = ar - xr; im[s + k + len / 2] = ai - xi;
          var ncr = cr * wr - ci * wi;
          ci = cr * wi + ci * wr;
          cr = ncr;
        }
      }
    }
    return { re: re, im: im };
  }

  function ifft(re, im) {
    var n = re.length;
    for (var i = 0; i < n; i++) im[i] = -im[i];
    fft(re, im);
    for (var k = 0; k < n; k++) {
      re[k] /= n;
      im[k] = -im[k] / n;
    }
    return { re: re, im: im };
  }

  function padToPow2(x) {
    var n = nextPow2(x.length);
    var out = new Float64Array(n);
    out.set(x);
    return out;
  }

  /* 解析信号取模，得到包络。 */
  function envelope(x) {
    var n = nextPow2(x.length);
    var re = new Float64Array(n), im = new Float64Array(n);
    re.set(x);
    fft(re, im);
    var half = n / 2;
    for (var i = 1; i < half; i++) { re[i] *= 2; im[i] *= 2; }
    for (var j = half + 1; j < n; j++) { re[j] = 0; im[j] = 0; }
    ifft(re, im);
    var out = new Float64Array(n);
    for (var k = 0; k < n; k++) out[k] = Math.hypot(re[k], im[k]);
    return out;
  }

  function meanOf(x) {
    var s = 0;
    for (var i = 0; i < x.length; i++) s += x[i];
    return s / x.length;
  }

  /* 单边幅度谱。加汉宁窗并把幅度按相干增益 0.5 补偿回来，
     否则泄漏会把底噪抬高，峰/底噪比明显偏低（实测差四倍以上）。 */
  function spectrum(x, fs) {
    var n = nextPow2(x.length);
    var re = new Float64Array(n), im = new Float64Array(n);
    for (var w = 0; w < n; w++) {
      var win = 0.5 * (1 - Math.cos(2 * Math.PI * w / (n - 1)));
      re[w] = x[w] * win;
    }
    fft(re, im);
    var half = n / 2;
    var freqs = new Float64Array(half), amps = new Float64Array(half);
    for (var i = 0; i < half; i++) {
      freqs[i] = i * fs / n;
      amps[i] = 4 * Math.hypot(re[i], im[i]) / n;   // 2/n × 2（相干增益补偿）
    }
    if (amps.length) amps[0] /= 2;
    return { freqs: freqs, amps: amps, n: n };
  }

  function faultFreqs(geom, rpm) {
    var fr = rpm / 60;
    var ratio = (geom.d / geom.D) * Math.cos((geom.alpha || 0) * Math.PI / 180);
    return {
      '1X': fr,
      BPFO: geom.n / 2 * fr * (1 - ratio),
      BPFI: geom.n / 2 * fr * (1 + ratio),
      BSF: geom.D / (2 * geom.d) * fr * (1 - ratio * ratio),
      FTF: fr / 2 * (1 - ratio)
    };
  }

  /* 目标频率附近的峰 / 局部中位数。窗口 ±3%，底噪取 ±30%。 */
  function bandRatio(freqs, amps, target, relTol, floorTol) {
    relTol = relTol || 0.03;
    floorTol = floorTol || 0.3;
    var peak = 0, peakF = 0;
    var floor = [];
    var loP = target * (1 - relTol), hiP = target * (1 + relTol);
    var loF = target * (1 - floorTol), hiF = target * (1 + floorTol);
    for (var i = 1; i < freqs.length; i++) {
      var f = freqs[i];
      if (f >= loP && f <= hiP && amps[i] > peak) { peak = amps[i]; peakF = f; }
      // 底噪取 ±30% 邻域但排除峰本身所在的那一段，否则峰会把中位数抬高
      if (f >= loF && f <= hiF && !(f >= loP && f <= hiP)) floor.push(amps[i]);
    }
    if (!floor.length) return { ratio: 0, peakF: 0, peakA: 0 };
    floor.sort(function (a, b) { return a - b; });
    // 偶数长度取中间两个的均值，与 Python 版一致；取单个会让比值差半个 bin。
    var mid = floor.length >> 1;
    var med = (floor.length % 2)
      ? floor[mid]
      : 0.5 * (floor[mid - 1] + floor[mid]);
    if (med <= 1e-15) return { ratio: ZERO_FLOOR_RATIO, peakF: peakF, peakA: peak, saturated: true };
    return { ratio: peak / med, peakF: peakF, peakA: peak };
  }

  function features(x) {
    var n = x.length, s = 0, pk = 0;
    for (var i = 0; i < n; i++) {
      var v = x[i];
      s += v * v;
      if (Math.abs(v) > pk) pk = Math.abs(v);
    }
    var m = meanOf(x), m2 = 0, m4 = 0;
    for (var j = 0; j < n; j++) {
      var d = x[j] - m;
      m2 += d * d;
      m4 += d * d * d * d;
    }
    m2 /= n; m4 /= n;
    var sd = Math.sqrt(m2);
    var kurt = sd > 0 ? m4 / (sd * sd * sd * sd) : 0;
    var rms = Math.sqrt(s / n);
    return {
      rms: rms,
      peak: pk,
      peak_to_peak: (function () { var mn = Infinity, mx = -Infinity;
        for (var k = 0; k < n; k++) { if (x[k] < mn) mn = x[k]; if (x[k] > mx) mx = x[k]; }
        return mx - mn; })(),
      kurtosis: kurt,
      crest_factor: rms > 0 ? pk / rms : 0
    };
  }

  var LABELS = { BPFO: '外圈故障', BPFI: '内圈故障', BSF: '滚动体故障' };
  var CODES = { BPFO: 'outer', BPFI: 'inner', BSF: 'ball', normal: 'normal', uncertain: 'uncertain' };
  var ORDER = ['BPFO', 'BPFI', 'BSF'];

  function diagnose(signal, fs, rpm, bearingKey) {
    if (signal.length < 256) throw new Error('样本不足 256 点，无法可靠诊断');
    var geom = BEARINGS[bearingKey] || BEARINGS['6205'];
    var feat = features(signal);
    var env = envelope(signal);
    var m = meanOf(env);
    for (var i = 0; i < env.length; i++) env[i] -= m;
    var sp = spectrum(env, fs);
    var cf = faultFreqs(geom, rpm);

    var evidence = ORDER.map(function (key) {
      var details = [], ratios = [];
      for (var k = 1; k <= 2; k++) {
        var target = cf[key] * k;
        if (target >= sp.freqs[sp.freqs.length - 1]) continue;
        var r = bandRatio(sp.freqs, sp.amps, target);
        details.push({
          harmonic: k, target: target, actual: r.peakF,
          ratio: Math.round(r.ratio * 100) / 100,
          amplitude: r.peakA, saturated: !!r.saturated
        });
        ratios.push(r.ratio);
      }
      var score = 0;
      if (ratios.length === 1) score = ratios[0];
      else if (ratios.length > 1) score = 0.7 * ratios[0] + 0.3 * Math.max.apply(null, ratios.slice(1));
      return {
        fault: key, label: LABELS[key], score: Math.round(score * 100) / 100,
        details: details, hit: score >= EVIDENCE_THRESHOLD
      };
    });

    var best = evidence[0];
    evidence.forEach(function (e) { if (e.score > best.score) best = e; });

    var verdict, confidence;
    if (best.score >= STRONG_THRESHOLD) { verdict = best.fault; confidence = 'high'; }
    else if (best.score >= EVIDENCE_THRESHOLD) { verdict = best.fault; confidence = 'medium'; }
    else if (feat.kurtosis < 3.5) { verdict = 'normal'; confidence = 'medium'; }
    else { verdict = 'uncertain'; confidence = 'low'; }

    return {
      verdict: verdict,
      code: CODES[verdict] || verdict,
      label: LABELS[verdict] || (verdict === 'normal' ? '未见明显故障' : '证据不足'),
      confidence: confidence,
      best_score: best.score,
      features: feat,
      characteristic_freqs: cf,
      evidence: evidence,
      spectrum: sp
    };
  }


  /* CSV → {names, cols, dropped}。多列按通道处理；首列若单调等步长且无表头
     或表头像时间，就判为时间轴并跳过。 */
  function parseCSV(text) {
    var lines = String(text).split(/\r?\n/).filter(function (l) { return l.trim() && l.trim()[0] !== '#'; });
    if (!lines.length) throw new Error('没有内容');
    var header = lines[0].split(/[,;\t]/).map(function (s) { return s.trim(); }).filter(Boolean);
    var names = null, body = lines;
    if (header.some(function (h) { return isNaN(parseFloat(h)); })) { names = header; body = lines.slice(1); }
    var rows = [];
    body.forEach(function (line) {
      var parts = line.split(/[,;\t]/).map(function (s) { return s.trim(); }).filter(Boolean);
      var vals = parts.map(parseFloat);
      if (vals.length && vals.every(function (v) { return !isNaN(v); })) rows.push(vals);
    });
    if (!rows.length) throw new Error('没有解析到数值');
    var width = rows[0].length;
    if (rows.some(function (r) { return r.length !== width; })) throw new Error('列数不一致');
    var cols = [];
    for (var c = 0; c < width; c++) cols.push(rows.map(function (r) { return r[c]; }));

    var drop = -1;
    if (width > 1) {
      var d = [];
      for (var i = 1; i < Math.min(cols[0].length, 33); i++) d.push(cols[0][i] - cols[0][i - 1]);
      var inc = d.length && d.every(function (x) { return x > 0; });
      var mean = d.reduce(function (a, b) { return a + b; }, 0) / (d.length || 1);
      var steady = inc && d.every(function (x) { return Math.abs(x - mean) <= 0.02 * Math.abs(mean); });
      var nameHint = !names || /time|时间|sec|ms/i.test(names[0] || '');
      if (steady && nameHint) drop = 0;
    }
    var keep = [];
    for (var k = 0; k < width; k++) if (k !== drop) keep.push(k);
    return {
      names: keep.map(function (k, idx) { return (names && names[k]) || ('ch' + idx); }),
      cols: keep.map(function (k) { return cols[k]; }),
      dropped: drop >= 0 ? (names ? names[0] : '第 1 列') : null
    };
  }

  /* 演示用合成信号：按 BPFO 周期敲一串衰减正弦，加白噪声。
     只为让界面在没有任何数据时也能演示，不参与诊断精度。 */
  function synthDemo(fs, rpm, seconds) {
    seconds = seconds || 0.34;
    var n = Math.round(fs * seconds);
    var cf = faultFreqs(BEARINGS['6205'], rpm);
    var period = Math.round(fs / cf.BPFO);
    var decay = 55, freq = 3000;
    var out = new Float64Array(n);
    for (var k = 0; k < n; k += period) {
      for (var i = 0; i < decay * 4 && k + i < n; i++) {
        out[k + i] += Math.exp(-i / decay) * Math.sin(2 * Math.PI * freq * i / fs);
      }
    }
    var seed = 12345;
    for (var j = 0; j < n; j++) {
      seed = (seed * 1103515245 + 12345) & 0x7fffffff;
      out[j] += ((seed / 0x7fffffff) - 0.5) * 0.06;
    }
    return out;
  }

  global.II_VIB = {
    BEARING_ORDER: BEARING_ORDER,
    BEARINGS: BEARINGS,
    synthDemo: synthDemo,
    faultFreqs: faultFreqs,
    diagnose: diagnose,
    parseCSV: parseCSV,
    nextPow2: nextPow2,
    fft: fft
  };
})(window);
