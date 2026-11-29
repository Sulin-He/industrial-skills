/* 四步向导：选工具 → 填参数 → 本地体检 → 执行并展示。
   与 index.html 共用 data.js / vib.js，逻辑独立成一套，方便单独发布。 */
(function () {
  'use strict';
  var D = window.II_DATA, V = window.II_VIB;
  var $ = function (s) { return document.querySelector(s); };
  var el = function (tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  };
  var esc = function (s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  };

  var TOOLS = [
    { id: 'drawing', title: '制图诊断', desc: '60 条错误知识，30 项看图清单，GB / ISO / ASME 对照', tag: '不用命令行' },
    { id: 'vibration', title: '振动诊断', desc: '包络谱、BPFO / BPFI / BSF、15 条实测记录', tag: '可画谱图' },
    { id: 'audit', title: 'Skill 审计', desc: 'frontmatter、引用、凭据、体积的静态检查', tag: '本地读取' }
  ];

  var S = {
    step: 1, tool: null,
    p: {
      answers: {}, csv: '', fs: 12000, rpm: 1797, bearing: '6205',
      files: [], root: ''
    },
    checks: [], result: null
  };

  /* ------------------------------ 步骤条 ------------------------------ */
  var LABELS = ['选工具', '填参数', '本地体检', '执行结果'];
  function renderSteps() {
    var host = $('#steps'); host.innerHTML = '';
    LABELS.forEach(function (label, i) {
      var n = i + 1;
      var box = el('div', 'step ' + (n === S.step ? 'on' : n < S.step ? 'done' : ''));
      box.appendChild(el('span', 'n', n < S.step ? '✓' : String(n)));
      box.appendChild(el('span', '', label));
      host.appendChild(box);
      if (n < 4) host.appendChild(el('span', 'arrow', '→'));
    });
  }

  /* ------------------------------ 第一步 ------------------------------ */
  function step1() {
    var c = el('div');
    c.appendChild(el('h2', '', '第 1 步　选一个工具'));
    c.appendChild(el('p', 'lead', '三件事都能在本机完成。选完再进下一步，随时可以回来改。'));
    var grid = el('div', 'choices');
    TOOLS.forEach(function (t) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'choice' + (S.tool === t.id ? ' sel' : '');
      b.innerHTML = '<b>' + esc(t.title) + '</b><span>' + esc(t.desc) + '</span>' +
                    '<div style="margin-top:10px"><span class="chip">' + esc(t.tag) + '</span></div>';
      b.addEventListener('click', function () {
        S.tool = t.id; S.result = null; render();
      });
      grid.appendChild(b);
    });
    c.appendChild(grid);
    return c;
  }

  /* ------------------------------ 第二步 ------------------------------ */
  function seg(key, opts) {
    var wrap = el('div', 'seg');
    opts.forEach(function (o) {
      var b = el('button', '', o.t);
      b.type = 'button'; b.dataset.v = String(o.v);
      b.setAttribute('aria-pressed', S.p.answers[key] === o.v ? 'true' : 'false');
      b.addEventListener('click', function () {
        Array.prototype.forEach.call(wrap.children, function (x) { x.setAttribute('aria-pressed', 'false'); });
        b.setAttribute('aria-pressed', 'true');
        S.p.answers[key] = o.v;
        updateHint();
      });
      wrap.appendChild(b);
    });
    return wrap;
  }

  function stepDrawing() {
    var c = el('div');
    c.appendChild(el('h2', '', '第 2 步　填看图清单'));
    c.appendChild(el('p', 'lead', '只填事实，不填结论。默认都是「未看」；至少看清 18 项才给判定。'));
    var tip = el('p', 'tip', '');
    tip.id = 'draw-count';
    c.appendChild(tip);
    D.sections.forEach(function (sec, si) {
      var d = el('details'); if (si === 0) d.open = true;
      var sm = el('summary', '', sec.title + '（' + sec.fields.length + ' 项）');
      d.appendChild(sm);
      var body = el('div', 'fields');
      body.appendChild(el('p', 'note', sec.why));
      sec.fields.forEach(function (f) {
        var row = el('div', 'field');
        var q = el('div', 'q'); q.innerHTML = esc(f.question) +
          '<div class="note" style="font-family:Consolas,monospace">' + esc(f.key) + '</div>';
        row.appendChild(q);
        if (f.type === 'bool') row.appendChild(seg(f.key, [{ v: true, t: '是' }, { v: false, t: '否' }]));
        else if (f.type === 'enum') row.appendChild(seg(f.key, f.values.map(function (v) { return { v: v, t: v }; })));
        else {
          var inp = el('input'); inp.type = 'text'; inp.placeholder = f.type === 'list' ? '逗号分隔' : '文本';
          inp.style.maxWidth = '190px';
          inp.addEventListener('input', function () {
            if (inp.value.trim()) S.p.answers[f.key] = inp.value.trim();
            else delete S.p.answers[f.key];
            updateHint();
          });
          row.appendChild(inp);
        }
        body.appendChild(row);
      });
      d.appendChild(body); c.appendChild(d);
    });
    return c;
  }

  function stepVibration() {
    var c = el('div');
    c.appendChild(el('h2', '', '第 2 步　填振动参数'));
    c.appendChild(el('p', 'lead', '默认值按 CWRU 12 kHz 驱动端数据填好。拖入 CSV 或粘贴数值即可。'));
    var drop = el('div', 'drop', '把 CSV 拖到这里，或点击选择文件');
    var file = el('input'); file.type = 'file'; file.accept = '.csv,.txt'; file.hidden = true;
    drop.appendChild(file);
    drop.addEventListener('click', function () { file.click(); });
    ['dragenter', 'dragover'].forEach(function (t) {
      drop.addEventListener(t, function (e) { e.preventDefault(); drop.classList.add('hot'); });
    });
    ['dragleave', 'drop'].forEach(function (t) {
      drop.addEventListener(t, function (e) { e.preventDefault(); drop.classList.remove('hot'); });
    });
    var loadText = function (txt, name) {
      S.p.csv = txt; $('#v-text').value = txt;
      drop.textContent = '已读入：' + name; updateHint();
    };
    file.addEventListener('change', function (e) {
      var f = e.target.files[0]; if (f) f.text().then(function (t) { loadText(t, f.name); });
    });
    drop.addEventListener('drop', function (e) {
      var f = e.dataTransfer.files[0]; if (f) f.text().then(function (t) { loadText(t, f.name); });
    });
    c.appendChild(drop);
    var ta = el('textarea'); ta.id = 'v-text'; ta.placeholder = '0.0312\n-0.0087\n0.0441\n...';
    ta.value = S.p.csv;
    ta.addEventListener('input', function () { S.p.csv = ta.value; updateHint(); });
    c.appendChild(el('label', '', '或直接粘贴（每行一个幅值）')); c.appendChild(ta);
    var hint = el('p', 'tip', ''); hint.id = 'v-hint'; c.appendChild(hint);

    var row = el('div', 'row');
    [['采样率 Hz', 'fs', S.p.fs], ['转速 rpm', 'rpm', S.p.rpm]].forEach(function (cfg) {
      var box = el('div'); box.appendChild(el('label', '', cfg[0]));
      var inp = el('input'); inp.type = 'number'; inp.value = cfg[2]; inp.id = 'v-' + cfg[1];
      inp.addEventListener('input', function () { S.p[cfg[1]] = parseFloat(inp.value); updateHint(); });
      box.appendChild(inp); row.appendChild(box);
    });
    var bbox = el('div'); bbox.appendChild(el('label', '', '轴承'));
    var sel = el('select');
    (V.BEARING_ORDER || Object.keys(V.BEARINGS)).forEach(function (k) {
      var o = el('option', '', V.BEARINGS[k].label); o.value = k; sel.appendChild(o);
    });
    sel.value = S.p.bearing;
    sel.addEventListener('change', function () { S.p.bearing = sel.value; });
    bbox.appendChild(sel); row.appendChild(bbox); c.appendChild(row);
    var demo = el('button', '', '没有数据？载入合成信号演示');
    demo.type = 'button'; demo.style.marginTop = '12px';
    demo.addEventListener('click', function () {
      var sig = V.synthDemo(S.p.fs || 12000, S.p.rpm || 1797, 0.34);
      loadText(Array.prototype.map.call(sig, function (v) { return v.toFixed(6); }).join('\n'), '合成信号（4096 点）');
    });
    c.appendChild(demo);
    return c;
  }

  function stepAudit() {
    var c = el('div');
    c.appendChild(el('h2', '', '第 2 步　选一个 Skill 目录'));
    c.appendChild(el('p', 'lead', '浏览器只读取文件名与文本内容，不上传、不执行任何脚本。'));
    var drop = el('div', 'drop', '把文件夹拖到这里，或点击选择');
    var file = el('input'); file.type = 'file'; file.webkitdirectory = true; file.directory = true; file.multiple = true; file.hidden = true;
    drop.appendChild(file);
    drop.addEventListener('click', function () { file.click(); });
    ['dragenter', 'dragover'].forEach(function (t) {
      drop.addEventListener(t, function (e) { e.preventDefault(); drop.classList.add('hot'); });
    });
    ['dragleave', 'drop'].forEach(function (t) {
      drop.addEventListener(t, function (e) { e.preventDefault(); drop.classList.remove('hot'); });
    });
    var take = function (list) {
      var fs = Array.prototype.slice.call(list);
      S.p.files = fs.filter(function (f) {
        var p = f.webkitRelativePath || f.name;
        return /\.(md|txt|json|ya?ml|py|js|ts|sh)$/i.test(p) && f.size <= 512 * 1024;
      });
      S.p.root = fs.length ? (fs[0].webkitRelativePath || '').split('/')[0] : '';
      drop.textContent = fs.length ? '已选：' + S.p.root + '（' + fs.length + ' 个文件）' : '把文件夹拖到这里，或点击选择';
      updateHint();
    };
    file.addEventListener('change', function (e) { take(e.target.files); });
    drop.addEventListener('drop', function (e) { take(e.dataTransfer.files); });
    c.appendChild(drop);
    var hint = el('p', 'tip', ''); hint.id = 'a-hint'; c.appendChild(hint);
    return c;
  }

  /* ------------------------------ 第三步 ------------------------------ */
  var VENDOR = [/gh[pousr]_[A-Za-z0-9]{16,}/, /AKIA[0-9A-Z]{16}/, /sk-ant-[A-Za-z0-9_\-]{16,}/,
                /xox[baprs]-[0-9A-Za-z-]{10,}/, /-----BEGIN [A-Z ]*PRIVATE KEY-----/];
  var ABS = /[A-Za-z]:\\+Users\\+/;

  function preflight() {
    var out = [];
    var add = function (ok, label, detail, warn) {
      out.push({ ok: ok, label: label, detail: detail || '', warn: !!warn });
    };
    if (S.tool === 'drawing') {
      var n = Object.keys(S.p.answers).length;
      var total = D.sections.reduce(function (a, s) { return a + s.fields.length; }, 0);
      add(n >= 18, '已看清 ' + n + ' / ' + total + ' 项', n >= 18 ? '达到判定所需 18 项' : '不足 18 项，运行时不会给结论');
      add(true, '规则引擎已就绪', D.errors.length + ' 条知识都在本机');
    } else if (S.tool === 'vibration') {
      var rows = 0;
      try { rows = V.parseCSV(S.p.csv).cols[0].length; } catch (e) { rows = 0; }
      add(rows >= 256, '样本 ' + rows + ' 点', rows >= 256 ? '满足最短 256 点' : '至少需要 256 点');
      add(S.p.fs > 0 && S.p.rpm > 0, '采样率与转速为正数', S.p.fs + ' Hz / ' + S.p.rpm + ' rpm');
      add(!VENDOR.some(function (r) { return r.test(S.p.csv); }), '数据中无凭据形状的字符串', '避免把密钥粘进来');
    } else {
      add(S.p.files.length > 0, '读到 ' + S.p.files.length + ' 个文本文件', S.p.root || '尚未选择目录');
      var hasSkill = S.p.files.some(function (f) { return (f.webkitRelativePath || f.name).endsWith('SKILL.md'); });
      add(hasSkill, '目录里有 SKILL.md', hasSkill ? '' : '没有入口文件也能扫，但很多检查项会跳过');
      var size = S.p.files.reduce(function (a, f) { return a + f.size; }, 0);
      add(size <= 4 * 1024 * 1024, '体积 ' + (size / 1024).toFixed(0) + ' KB', '上限 4 MB');
    }
    return out;
  }

  function step3() {
    S.checks = preflight();
    var c = el('div');
    c.appendChild(el('h2', '', '第 3 步　本地体检'));
    c.appendChild(el('p', 'lead', '全部在本机检查。有红色项目时「运行」按钮不可用，改完自动重检。'));
    S.checks.forEach(function (k) {
      var row = el('div', 'chk');
      var dot = el('span', 'dot ' + (k.ok ? 'p' : k.warn ? 'w' : 'f'), k.ok ? '✓' : '!');
      row.appendChild(dot);
      var t = el('div'); t.appendChild(el('div', '', k.label));
      if (k.detail) t.appendChild(el('div', 'd', k.detail));
      row.appendChild(t); c.appendChild(row);
    });
    return c;
  }

  /* ------------------------------ 第四步 ------------------------------ */
  function matches(detect, obs) {
    if (detect.all && !detect.all.every(function (c) { return testCond(c, obs); })) return false;
    if (detect.any && !detect.any.some(function (c) { return testCond(c, obs); })) return false;
    return !!(detect.all || detect.any);
  }
  function testCond(c, obs) {
    if (!(c.field in obs)) return false;
    var v = obs[c.field]; if (v === null || v === undefined) return false;
    switch (c.op || 'eq') {
      case 'eq': return v === c.value;
      case 'ne': return v !== c.value;
      case 'in': return (c.value || []).indexOf(v) >= 0;
      case 'contains_any': return Array.isArray(v) && v.some(function (x) { return (c.value || []).indexOf(x) >= 0; });
      case 'empty': return v === '' || (Array.isArray(v) && !v.length);
      case 'not_empty': return !(v === '' || (Array.isArray(v) && !v.length));
      default: return false;
    }
  }

  function renderEntry(e) {
    var box = el('div', 'item ' + e.severity);
    box.appendChild(el('div', 't', e.id + '　' + e.title));
    var a = el('div', 'd'); a.innerHTML = '<b>成因：</b>' + esc(e.cause); box.appendChild(a);
    var b = el('div', 'd'); b.innerHTML = '<b>改法：</b>' + esc(e.fix); box.appendChild(b);
    box.appendChild(el('div', 'd', '依据：' + e.standard));
    return box;
  }

  function runDrawing() {
    var triggered = D.errors.filter(function (e) { return e.detect && matches(e.detect, S.p.answers); });
    var divs = D.divergences.filter(function (d) { return d.detect && matches(d.detect, S.p.answers); });
    var c = el('div');
    c.appendChild(el('h2', '', '第 4 步　判定结果'));
    var v = el('div', 'verdict ' + (triggered.length ? 'low' : 'high'),
      triggered.length ? '发现 ' + triggered.length + ' 处错误' : '未发现已知错误');
    c.appendChild(v);
    c.appendChild(el('p', 'lead', triggered.length
      ? '规则来自本机 60 条知识，未填项不参与判定。'
      : '这只说明 60 条规则里没有对应项，不等于图纸完全正确。'));
    triggered.forEach(function (e) { c.appendChild(renderEntry(e)); });
    if (divs.length) {
      c.appendChild(el('h2', '', '跨体系提示'));
      divs.forEach(function (d) {
        var box = el('div', 'item medium');
        box.appendChild(el('div', 't', d.id + '　' + d.topic));
        var w = el('div', 'd'); w.innerHTML = '<b>会出什么事：</b>' + esc(d.what_happens); box.appendChild(w);
        var h = el('div', 'd'); h.innerHTML = '<b>怎么核对：</b>' + esc(d.how_to_check); box.appendChild(h);
        c.appendChild(box);
      });
    }
    S.resultText = triggered.length
      ? triggered.map(function (e) { return e.id + ' ' + e.title + '\n  依据 ' + e.standard + '\n  改法 ' + e.fix; }).join('\n')
      : '未发现已知错误';
    return c;
  }

  function drawChart(cv, sp, cf) {
    // 画布此时可能还没挂进文档，clientWidth 会是 0；给个兜底宽度，
    // 挂上去后由 CSS 缩放到容器宽度，像素不会丢。
    var dpr = window.devicePixelRatio || 1, w = cv.clientWidth || 880, h = 210;
    cv.width = w * dpr; cv.height = h * dpr;
    var g = cv.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0);
    var maxF = Math.min(1000, sp.freqs[sp.freqs.length - 1]);
    var L = 46, R = 12, T = 12, B = 24, iMax = 0, aMax = 0;
    for (var i = 1; i < sp.freqs.length; i++) {
      if (sp.freqs[i] > maxF) break;
      if (sp.amps[i] > aMax) aMax = sp.amps[i]; iMax = i;
    }
    aMax = aMax || 1;
    g.strokeStyle = '#e2e6eb'; g.beginPath(); g.moveTo(L, h - B); g.lineTo(w - R, h - B); g.stroke();
    g.setLineDash([4, 3]);
    ['BPFO', 'BPFI', 'BSF'].forEach(function (k, j) {
      if (cf[k] > maxF) return;
      var x = L + (w - L - R) * (cf[k] / maxF);
      g.strokeStyle = ['#dc2626', '#2563eb', '#7c3aed'][j];
      g.beginPath(); g.moveTo(x, T); g.lineTo(x, h - B); g.stroke();
      g.fillStyle = g.strokeStyle; g.font = '11px system-ui'; g.fillText(k, x + 3, T + 10);
    });
    g.setLineDash([]);
    g.strokeStyle = '#334155'; g.lineWidth = 1.2; g.beginPath();
    for (var j = 1; j <= iMax; j++) {
      var x = L + (w - L - R) * (sp.freqs[j] / maxF);
      var y = h - B - (h - T - B) * (sp.amps[j] / aMax);
      if (j === 1) g.moveTo(x, y); else g.lineTo(x, y);
    }
    g.stroke();
  }

  function runVibration() {
    var c = el('div');
    c.appendChild(el('h2', '', '第 4 步　诊断结果'));
    var parsed = V.parseCSV(S.p.csv);
    var r = V.diagnose(parsed.cols[0], S.p.fs, S.p.rpm, S.p.bearing);
    var cls = r.confidence === 'high' ? 'high' : r.confidence === 'low' ? 'low' : '';
    c.appendChild(el('div', 'verdict ' + cls, r.label + '　·　置信度 ' + r.confidence));
    c.appendChild(el('p', 'lead', '通道 ' + parsed.names[0] + '，样本 ' + parsed.cols[0].length +
      ' 点，得分 ' + r.best_score.toFixed(2)));
    var t = el('table');
    [['RMS', r.features.rms.toFixed(4)], ['峭度', r.features.kurtosis.toFixed(2)],
     ['峰值因子', r.features.crest_factor.toFixed(2)],
     ['BPFO', r.characteristic_freqs.BPFO.toFixed(2) + ' Hz'],
     ['BPFI', r.characteristic_freqs.BPFI.toFixed(2) + ' Hz'],
     ['BSF', r.characteristic_freqs.BSF.toFixed(2) + ' Hz']].forEach(function (p) {
      var tr = el('tr'); tr.appendChild(el('th', '', p[0]));
      var td = el('td', '', p[1]); tr.appendChild(td); t.appendChild(tr);
    });
    c.appendChild(t);
    var cv = el('canvas'); c.appendChild(cv);
    c.appendChild(el('p', 'note', '横轴 0–' + Math.round(Math.min(1000, S.p.fs / 2)) +
      ' Hz，虚线是三个特征频率的理论位置。'));
    r.evidence.forEach(function (e) {
      var box = el('div', 'item ' + (e.hit ? 'high' : 'low'));
      var head = el('div', 't');
      head.appendChild(el('span', 'chip ' + (e.hit ? 'p' : 'f'), e.hit ? '命中' : '未达阈值'));
      head.appendChild(document.createTextNode(e.label + '　得分 ' + e.score.toFixed(2)));
      box.appendChild(head);
      e.details.forEach(function (d) {
        box.appendChild(el('div', 'd', d.harmonic + 'X　目标 ' + d.target.toFixed(1) +
          ' Hz　实测 ' + d.actual.toFixed(1) + ' Hz　峰/底噪 ' + d.ratio.toFixed(2)));
      });
      c.appendChild(box);
    });
    drawChart(cv, r.spectrum, r.characteristic_freqs);
    S.resultText = r.label + '（' + r.confidence + '），得分 ' + r.best_score.toFixed(2) +
      '\n' + r.evidence.map(function (e) { return e.label + ' ' + e.score.toFixed(2); }).join('\n');
    return c;
  }

  function runAudit() {
    var c = el('div');
    c.appendChild(el('h2', '', '第 4 步　审计结果'));
    var issues = [];
    var rel = {};
    S.p.files.forEach(function (f) {
      var p = (f.webkitRelativePath || f.name).split('/').slice(1).join('/') || f.name;
      rel[p] = f;
    });
    var skill = rel['SKILL.md'];
    if (!skill) issues.push({ sev: 'critical', code: 'A1', msg: '缺少 SKILL.md', loc: '根目录' });
    else {
      var text = skill.__text || '';
      var lines = text.split(/\r?\n/);
      if (lines.length > 500) issues.push({ sev: 'warning', code: 'A6', msg: '正文 ' + lines.length + ' 行，超过 500 行', loc: 'SKILL.md' });
      if (!/^---\s*\n/.test(text)) issues.push({ sev: 'critical', code: 'A2', msg: '缺少 YAML frontmatter', loc: 'SKILL.md:1' });
      if (!/\bname\s*:/.test(text)) issues.push({ sev: 'critical', code: 'A3', msg: '缺少 name', loc: 'SKILL.md' });
      if (!/\bdescription\s*:/.test(text)) issues.push({ sev: 'critical', code: 'A3', msg: '缺少 description', loc: 'SKILL.md' });
      var m = /description:\s*(.+)/.exec(text);
      if (m && m[1].trim().replace(/^["']|["']$/g, '').length < 60)
        issues.push({ sev: 'warning', code: 'A5', msg: 'description 不足 60 字符', loc: 'SKILL.md' });
      var noUrl = text.replace(/https?:\/\/\S+/g, '');
      var re = /(?:\.\.?\/)?(?:references|scripts|assets)\/[A-Za-z0-9_.\-\/]+\.[A-Za-z0-9]+/g, x;
      var seen = {};
      while ((x = re.exec(noUrl))) {
        var r = x[0].replace(/^\.\//, '');
        if (seen[r]) continue; seen[r] = 1;
        if (r.indexOf('../') === 0 || !rel[r])
          issues.push({ sev: 'critical', code: 'A7', msg: '引用不存在或越界：' + r, loc: 'SKILL.md' });
      }
    }
    S.p.files.forEach(function (f) {
      var t = f.__text || '';
      t.split(/\r?\n/).forEach(function (line, i) {
        VENDOR.forEach(function (r) {
          if (r.test(line)) issues.push({ sev: 'critical', code: 'A8', msg: '疑似凭据', loc: (f.webkitRelativePath || f.name) + ':' + (i + 1) });
        });
        if (ABS.test(line)) issues.push({ sev: 'warning', code: 'A9', msg: '包含绝对个人路径', loc: (f.webkitRelativePath || f.name) + ':' + (i + 1) });
      });
    });
    issues.sort(function (a, b) { return (a.sev === 'critical' ? 0 : 1) - (b.sev === 'critical' ? 0 : 1); });
    var bad = issues.filter(function (i) { return i.sev === 'critical'; }).length;
    c.appendChild(el('div', 'verdict ' + (bad ? 'low' : 'high'),
      bad ? bad + ' 项必须修' : '静态检查通过'));
    c.appendChild(el('p', 'lead', '浏览器里只做静态检查；Python 语法与 --dynamic 冒烟留给命令行版。'));
    issues.forEach(function (i) {
      var box = el('div', 'item ' + (i.sev === 'critical' ? 'high' : 'medium'));
      var h = el('div', 't'); h.appendChild(el('span', 'chip', i.code));
      h.appendChild(document.createTextNode(i.msg)); box.appendChild(h);
      box.appendChild(el('div', 'd', i.loc)); c.appendChild(box);
    });
    S.resultText = issues.length
      ? issues.map(function (i) { return i.code + ' ' + i.msg + ' @ ' + i.loc; }).join('\n')
      : '静态检查通过';
    return c;
  }

  function readAuditTexts(done) {
    var files = S.p.files;
    if (!files.length) { done(); return; }
    var left = files.length;
    files.forEach(function (f) {
      if (f.__text !== undefined) { if (--left === 0) done(); return; }
      f.text().then(function (t) { f.__text = t; if (--left === 0) done(); })
        .catch(function () { f.__text = ''; if (--left === 0) done(); });
    });
  }

  /* ------------------------------ 渲染与主循环 ------------------------------ */
  function updateHint() {
    var h = $('#hint');
    if (S.step === 1) h.textContent = S.tool ? '已选：' + TOOLS.filter(function (t) { return t.id === S.tool; })[0].title : '先选一个工具';
    else if (S.step === 2) {
      if (S.tool === 'drawing') {
        var n = Object.keys(S.p.answers).length;
        h.textContent = '已填 ' + n + ' 项 / 需 18 项';
        var d = $('#draw-count'); if (d) { d.textContent = h.textContent; d.className = 'tip ' + (n >= 18 ? 'ok' : 'bad'); }
      } else if (S.tool === 'vibration') {
        var rows = 0; try { rows = V.parseCSV(S.p.csv).cols[0].length; } catch (e) { rows = 0; }
        h.textContent = '样本 ' + rows + ' 点';
        var v = $('#v-hint'); if (v) { v.textContent = rows >= 256 ? '数据量足够' : '至少需要 256 点'; v.className = 'tip ' + (rows >= 256 ? 'ok' : 'bad'); }
      } else {
        h.textContent = S.p.files.length ? '已选 ' + S.p.files.length + ' 个文本文件' : '尚未选择目录';
        var a = $('#a-hint'); if (a) a.textContent = h.textContent;
      }
    } else if (S.step === 3) {
      var bad = S.checks.filter(function (k) { return !k.ok && !k.warn; }).length;
      h.textContent = bad ? bad + ' 项未通过，运行已禁用' : '体检通过，可以运行';
    } else h.textContent = '结果来自本机计算';
    var next = $('#next');
    if (S.step === 3) next.disabled = S.checks.some(function (k) { return !k.ok && !k.warn; });
  }

  function render() {
    renderSteps();
    var body = $('#body'); body.innerHTML = '';
    if (S.step === 1) body.appendChild(step1());
    else if (S.step === 2) body.appendChild(S.tool === 'drawing' ? stepDrawing() : S.tool === 'vibration' ? stepVibration() : stepAudit());
    else if (S.step === 3) body.appendChild(step3());
    else {
      if (S.tool === 'audit') {
        body.appendChild(el('p', 'lead', '正在读取选中文件…'));
        readAuditTexts(function () { body.innerHTML = ''; body.appendChild(runAudit()); updateHint(); });
      } else body.appendChild(S.tool === 'drawing' ? runDrawing() : runVibration());
    }
    $('#back').disabled = S.step === 1;
    var next = $('#next');
    next.textContent = S.step === 3 ? '运行' : S.step === 4 ? '重新运行' : '下一步';
    next.disabled = false;
    updateHint();
  }

  $('#back').addEventListener('click', function () {
    if (S.step > 1) { S.step--; render(); }
  });
  $('#next').addEventListener('click', function () {
    if (S.step === 1 && !S.tool) { $('#hint').textContent = '先选一个工具'; return; }
    if (S.step === 3 && S.checks.some(function (k) { return !k.ok && !k.warn; })) return;
    if (S.step === 4) { S.step = 2; S.result = null; render(); return; }
    S.step++;
    render();
    if (S.step === 4) {
      var copy = el('button', '', '复制结果');
      copy.type = 'button'; copy.style.marginTop = '14px';
      copy.addEventListener('click', function () {
        navigator.clipboard.writeText(S.resultText || '').then(function () {
          copy.textContent = '已复制'; setTimeout(function () { copy.textContent = '复制结果'; }, 1500);
        });
      });
      $('#body').appendChild(copy);
    }
  });

  /* 深链接：#tool=vibration,demo,run（用逗号，Windows 命令行里 & 会被截断） */
  (function deep() {
    var h = decodeURIComponent((location.hash || '').replace(/^#/, ''));
    if (!h) return;
    var tool = null, demo = false, autorun = false;
    h.split(/[&,]/).forEach(function (t) {
      if (t.indexOf('tool=') === 0) tool = t.slice(5);
      if (t === 'demo') demo = true;
      if (t === 'run') autorun = true;
    });
    if (!TOOLS.some(function (t) { return t.id === tool; })) return;
    S.tool = tool;
    if (tool === 'vibration' && demo) {
      var sig = V.synthDemo(12000, 1797, 0.34);
      S.p.csv = Array.prototype.map.call(sig, function (v) { return v.toFixed(6); }).join('\n');
    }
    if (tool === 'drawing' && demo) {
      S.p.answers = {
        standard_system: 'GB', projection: 'first', units: 'mm',
        ribs_hatched: true, hatch_inconsistent: true, dim_text_crossed: true,
        views_aligned_length: true, views_aligned_height: true, views_aligned_width: true,
        visible_edges_dashed: false, centerlines_missing: false, intersection_simplified: false,
        cutting_arrow_wrong: false, half_section_wavy: false, local_section_wavy_bad: false,
        hidden_edges_missing: false, removed_section_position: false, coincident_section_thick: false,
        tolerance_code_mismatch: false, fit_order_reversed: false, gdt_frame_order_wrong: false,
        radius_prefix_missing: false, dim_chain_closed: false, extension_line_no_gap: false,
        surface_symbol_direction_wrong: false, unified_note_position_wrong: false
      };
    }
    S.step = autorun ? 4 : demo ? 3 : 1;
  })();
  render();
})();
