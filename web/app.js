/* 界面逻辑。三个标签页共用一个数据源 data.js。 */
(function () {
  'use strict';

  var D = window.II_DATA;
  var V = window.II_VIB;
  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var el = function (tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  };

  /* ----------------------------- 标签页 ----------------------------- */
  var tabs = document.querySelectorAll('nav button');
  Array.prototype.forEach.call(tabs, function (btn) {
    btn.addEventListener('click', function () {
      Array.prototype.forEach.call(tabs, function (b) {
        b.setAttribute('aria-selected', b === btn ? 'true' : 'false');
      });
      ['drawing', 'vibration', 'audit'].forEach(function (name) {
        $('#tab-' + name).hidden = name !== btn.dataset.tab;
      });
    });
  });

  /* ============================ 制图：检索 ============================ */
  /* 打分与 diagnose.py 一致：0.6×覆盖率 + 0.4×命中条数占比 */
  function scoreEntry(entry, text) {
    var hay = text.toLowerCase(), hit = 0, chars = 0, total = 0;
    entry.symptoms.forEach(function (s) {
      total += s.length;
      if (hay.indexOf(s.toLowerCase()) >= 0) { hit++; chars += s.length; }
    });
    if (!total) return { score: 0, matched: [] };
    var coverage = chars / total, depth = hit / entry.symptoms.length;
    return { score: 0.6 * coverage + 0.4 * depth, matched: hit };
  }

  function search(knowledge, text, topK) {
    return knowledge
      .map(function (e) { return { entry: e, s: scoreEntry(e, text) }; })
      .filter(function (r) { return r.s.score > 0.05; })
      .sort(function (a, b) { return b.s.score - a.s.score; })
      .slice(0, topK || 3);
  }

  function runSearch() {
    var q = $('#dq').value.trim();
    var out = $('#dq-out');
    out.innerHTML = '';
    if (!q) { out.appendChild(el('div', 'note', '输入一句症状再检索。')); return; }
    var hits = search(D.errors, q, 3);
    if (!hits.length) {
      out.appendChild(el('div', 'note', '没有匹配到条目。换个说法，或直接查标准原文。'));
      return;
    }
    hits.forEach(function (h) {
      var e = h.entry;
      var box = el('div', 'item ' + e.severity);
      var head = el('div', 't', e.id + '　' + e.title);
      box.appendChild(head);
      box.appendChild(el('div', 'd',
        '匹配度 ' + h.s.score.toFixed(2) + '　·　' + (D.categories[e.category] || e.category) +
        '　·　严重度 ' + e.severity));
      var cause = el('div', 'd'); cause.innerHTML = '<b>成因：</b>' + e.cause; box.appendChild(cause);
      var fix = el('div', 'd'); fix.innerHTML = '<b>改法：</b>' + e.fix; box.appendChild(fix);
      box.appendChild(el('div', 'd', '依据：' + e.standard));
      out.appendChild(box);
    });
  }

  $('#dq-go').addEventListener('click', runSearch);
  $('#dq').addEventListener('keydown', function (ev) { if (ev.key === 'Enter') runSearch(); });

  /* ============================ 制图：清单 ============================ */
  var answers = {};

  function buildChecklist() {
    var host = $('#checklist');
    host.innerHTML = '';
    D.sections.forEach(function (section) {
      var details = el('details');
      if (section.id === 'meta' || section.id === 'projection') details.open = true;
      var summary = el('summary');
      summary.appendChild(el('span', '', section.title));
      summary.appendChild(el('span', 'meta', section.fields.length + ' 项'));
      details.appendChild(summary);
      var body = el('div', 'fields');
      body.appendChild(el('div', 'note', section.why));
      section.fields.forEach(function (f) {
        var row = el('div', 'field');
        var q = el('div', 'q');
        q.appendChild(el('div', '', f.question));
        q.appendChild(el('div', 'k', f.key + (f.values ? '　可选：' + f.values.join(' / ') : '')));
        row.appendChild(q);
        if (f.type === 'bool') {
          row.appendChild(segmented(f.key, [{ v: true, t: '是' }, { v: false, t: '否' }]));
        } else if (f.type === 'enum') {
          var opts = f.values.map(function (v) { return { v: v, t: v }; });
          row.appendChild(segmented(f.key, opts));
        } else {
          var inp = el('input');
          inp.dataset.key = f.key;
          inp.type = 'text';
          inp.placeholder = f.type === 'list' ? '多个用逗号分隔' : '文本';
          inp.style.maxWidth = '220px';
          inp.addEventListener('input', function () {
            var val = inp.value.trim();
            if (!val) { delete answers[f.key]; }
            else if (f.type === 'list' || f.type === 'list_number') {
              answers[f.key] = val.split(/[,，\s]+/).filter(Boolean);
            } else { answers[f.key] = val; }
            judge();
          });
          row.appendChild(inp);
        }
        body.appendChild(row);
      });
      details.appendChild(body);
      host.appendChild(details);
    });
    syncUI();
  }

  /* 把 answers 回填到控件上。重建清单后必须调用，否则界面和状态会对不上。 */
  function syncUI() {
    D.sections.forEach(function (s) {
      s.fields.forEach(function (f) {
        var node = document.querySelector('[data-key="' + f.key + '"]');
        if (!node) return;
        var v = answers[f.key];
        if (node.tagName === 'INPUT') { node.value = v === undefined ? '' : [].concat(v).join(', '); return; }
        Array.prototype.forEach.call(node.children, function (b) {
          b.setAttribute('aria-pressed', v !== undefined && b.dataset.v === String(v) ? 'true' : 'false');
        });
      });
    });
  }

  function segmented(key, opts) {
    var wrap = el('div', 'seg');
    wrap.dataset.key = key;
    opts.forEach(function (o) {
      var b = el('button', '', o.t);
      b.type = 'button';
      b.dataset.v = String(o.v);
      b.setAttribute('aria-pressed', 'false');
      b.addEventListener('click', function () {
        var pressed = b.getAttribute('aria-pressed') === 'true';
        Array.prototype.forEach.call(wrap.children, function (c) { c.setAttribute('aria-pressed', 'false'); });
        if (pressed) { delete answers[key]; }
        else { b.setAttribute('aria-pressed', 'true'); answers[key] = o.v; }
        judge();
      });
      wrap.appendChild(b);
    });
    return wrap;
  }

  /* 条件求值与 check_drawing.py 一致 */
  function testCond(cond, obs) {
    if (!(cond.field in obs)) return false;
    var v = obs[cond.field];
    if (v === null || v === undefined) return false;
    switch (cond.op || 'eq') {
      case 'eq': return v === cond.value;
      case 'ne': return v !== cond.value;
      case 'in': return (cond.value || []).indexOf(v) >= 0;
      case 'contains_any':
        return Array.isArray(v) && v.some(function (x) { return (cond.value || []).indexOf(x) >= 0; });
      case 'empty': return v === '' || (Array.isArray(v) && v.length === 0);
      case 'not_empty': return !(v === '' || (Array.isArray(v) && v.length === 0));
      default: return false;
    }
  }

  function matches(detect, obs) {
    if (detect.all && !detect.all.every(function (c) { return testCond(c, obs); })) return false;
    if (detect.any && !detect.any.some(function (c) { return testCond(c, obs); })) return false;
    return !!(detect.all || detect.any);
  }

  function judge() {
    var total = 0;
    D.sections.forEach(function (s) { total += s.fields.length; });
    var answered = Object.keys(answers).filter(function (k) { return answers[k] !== null && answers[k] !== undefined; }).length;
    var minimum = Math.ceil(total * 0.6);
    $('#cl-progress').textContent = '　已填 ' + answered + ' / ' + total + '，判定需要 ' + minimum;

    var out = $('#cl-verdict');
    out.innerHTML = '';
    if (answered < minimum) {
      out.appendChild(el('div', 'verdict low', '证据不足'));
      out.appendChild(el('div', 'note',
        '只看清了 ' + answered + ' 项，低于判定所需的 ' + minimum + ' 项，因此不下结论。' +
        '填得少不等于图纸没问题，只等于没看清。'));
      return;
    }

    var triggered = D.errors.filter(function (e) { return e.detect && matches(e.detect, answers); });
    var divs = D.divergences.filter(function (dv) { return dv.detect && matches(dv.detect, answers); });

    if (!triggered.length) {
      out.appendChild(el('div', 'verdict', '未发现已知错误'));
      out.appendChild(el('div', 'note', '这只说明 60 条规则里没有对应项，不等于图纸完全正确。'));
    } else {
      out.appendChild(el('div', 'verdict high', '发现 ' + triggered.length + ' 处错误'));
      triggered.forEach(function (e) {
        var box = el('div', 'item ' + e.severity);
        box.appendChild(el('div', 't', e.id + '　' + e.title));
        var c = el('div', 'd'); c.innerHTML = '<b>成因：</b>' + e.cause; box.appendChild(c);
        var f = el('div', 'd'); f.innerHTML = '<b>改法：</b>' + e.fix; box.appendChild(f);
        box.appendChild(el('div', 'd', '依据：' + e.standard));
        out.appendChild(box);
      });
    }

    if (divs.length) {
      out.appendChild(el('h3', '', '跨体系提示'));
      divs.forEach(function (dv) {
        var box = el('div', 'item medium');
        box.appendChild(el('div', 't', dv.id + '　' + dv.topic));
        var w = el('div', 'd'); w.innerHTML = '<b>会出什么事：</b>' + dv.what_happens; box.appendChild(w);
        var h = el('div', 'd'); h.innerHTML = '<b>怎么核对：</b>' + dv.how_to_check; box.appendChild(h);
        out.appendChild(box);
      });
    }
  }

  $('#cl-clear').addEventListener('click', function () {
    answers = {};
    buildChecklist();
    judge();
  });
  $('#cl-load').addEventListener('click', function () {
    answers = {
      standard_system: 'GB', projection: 'first', units: 'mm',
      views_aligned_length: true, views_aligned_height: true, views_aligned_width: true,
      visible_edges_dashed: false, centerlines_missing: false, intersection_simplified: false,
      ribs_hatched: true, hatch_inconsistent: true, cutting_arrow_wrong: false,
      half_section_wavy: false, local_section_wavy_bad: false, hidden_edges_missing: false,
      removed_section_position: false, coincident_section_thick: false,
      tolerance_code_mismatch: false, fit_order_reversed: false, gdt_frame_order_wrong: false,
      datum_not_aligned: false, gdt_symbols_used: ['flatness', 'position'],
      dim_text_crossed: true, radius_prefix_missing: false, dim_chain_closed: false,
      extension_line_no_gap: false, surface_symbol_direction_wrong: false,
      unified_note_position_wrong: false,
      surface_roughness_values: [1.6, 3.2], general_tolerance_note: 'GB/T 1804-m'
    };
    buildChecklist();
    judge();
  });

  /* ============================ 制图：标准 ============================ */
  function renderStandards() {
    var host = $('#std-table');
    host.innerHTML = '';
    var t = el('table');
    var head = el('tr');
    ['主题', 'GB', 'ISO', '关系'].forEach(function (x) { head.appendChild(el('th', '', x)); });
    t.appendChild(head);
    D.mappings.forEach(function (m) {
      var tr = el('tr');
      tr.appendChild(el('td', '', m.topic));
      tr.appendChild(el('td', '', m.gb));
      tr.appendChild(el('td', '', m.iso));
      var rel = el('td');
      rel.appendChild(el('span', 'chip' + (m.status === 'verified' ? ' hit' : ''), m.relation));
      tr.appendChild(rel);
      t.appendChild(tr);
    });
    host.appendChild(t);

    host.appendChild(el('h3', '', '体系差异'));
    D.divergences.forEach(function (dv) {
      var d = el('details');
      var s = el('summary');
      s.appendChild(el('span', '', dv.id + '　' + dv.topic));
      s.appendChild(el('span', 'chip', '影响 ' + dv.impact));
      d.appendChild(s);
      var body = el('div', 'fields');
      var lines = [
        ['GB', dv.gb], ['ISO', dv.iso], ['ASME', dv.asme],
        ['会出什么事', dv.what_happens], ['怎么核对', dv.how_to_check], ['补充', dv.note]
      ];
      lines.forEach(function (pair) {
        if (!pair[1]) return;
        var p = el('div', 'd');
        p.innerHTML = '<b>' + pair[0] + '：</b>' + pair[1];
        body.appendChild(p);
      });
      body.appendChild(el('div', 'k', '核实状态：' + dv.status));
      d.appendChild(body);
      host.appendChild(d);
    });
  }

  /* ============================ 振动 ============================ */
  var bearings = V.BEARINGS;
  var channels = null;   // {names:[], cols:[[..]]}

  function fillBearings() {
    var sel = $('#vib-bearing');
    (V.BEARING_ORDER || Object.keys(bearings)).forEach(function (k) {
      var o = el('option', '', bearings[k].label);
      o.value = k;
      sel.appendChild(o);
    });
  }

  function loadCSV(text) {
    try {
      channels = V.parseCSV(text);
    } catch (e) {
      $('#vib-verdict').innerHTML = '';
      $('#vib-verdict').appendChild(el('div', 'verdict low', '读数据失败'));
      $('#vib-verdict').appendChild(el('div', 'note', e.message));
      return;
    }
    var sel = $('#vib-channel');
    sel.innerHTML = '<option value="">自动（第一个通道）</option>';
    channels.names.forEach(function (n, i) {
      var o = el('option', '', n);
      o.value = i;
      sel.appendChild(o);
    });
    $('#vib-verdict').innerHTML = '';
    var msg = '已读入 ' + channels.cols[0].length + ' 个样本，' + channels.names.length + ' 个通道：' +
      channels.names.join('、');
    if (channels.dropped) msg += '（' + channels.dropped + ' 被判为时间轴并跳过）';
    $('#vib-verdict').appendChild(el('div', 'note', msg));
  }

  $('#vib-file').addEventListener('change', function (ev) {
    var f = ev.target.files[0];
    if (!f) return;
    f.text().then(loadCSV);
  });
  var drop = $('#vib-drop');
  drop.addEventListener('click', function () { $('#vib-file').click(); });
  ['dragenter', 'dragover'].forEach(function (t) {
    drop.addEventListener(t, function (e) { e.preventDefault(); drop.classList.add('hot'); });
  });
  ['dragleave', 'drop'].forEach(function (t) {
    drop.addEventListener(t, function (e) { e.preventDefault(); drop.classList.remove('hot'); });
  });
  drop.addEventListener('drop', function (e) {
    var f = e.dataTransfer.files[0];
    if (f) f.text().then(loadCSV);
  });

  function drawSpectrum(sp, cf) {
    var cv = $('#vib-canvas');
    var dpr = window.devicePixelRatio || 1;
    var w = cv.clientWidth, h = 240;
    cv.width = w * dpr; cv.height = h * dpr;
    var g = cv.getContext('2d');
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);

    var maxF = Math.min(1000, sp.freqs[sp.freqs.length - 1]);
    var padL = 46, padR = 12, padT = 12, padB = 26;
    var iMax = 0, aMax = 0;
    for (var i = 1; i < sp.freqs.length; i++) {
      if (sp.freqs[i] > maxF) break;
      if (sp.amps[i] > aMax) aMax = sp.amps[i];
      iMax = i;
    }
    aMax = aMax || 1;

    g.strokeStyle = '#e2e6eb'; g.lineWidth = 1;
    g.beginPath(); g.moveTo(padL, h - padB); g.lineTo(w - padR, h - padB); g.stroke();
    g.beginPath(); g.moveTo(padL, padT); g.lineTo(padL, h - padB); g.stroke();
    g.fillStyle = '#5c6570'; g.font = '11px system-ui, sans-serif';
    g.fillText('0', padL - 4, h - padB + 14);
    g.fillText(Math.round(maxF) + ' Hz', w - padR - 40, h - padB + 14);
    g.fillText(aMax.toFixed(3), 4, padT + 8);

    // 特征频率竖线
    g.setLineDash([4, 3]);
    ['BPFO', 'BPFI', 'BSF'].forEach(function (k, idx) {
      var f = cf[k];
      if (f > maxF) return;
      var x = padL + (w - padL - padR) * (f / maxF);
      g.strokeStyle = ['#dc2626', '#2563eb', '#7c3aed'][idx];
      g.beginPath(); g.moveTo(x, padT); g.lineTo(x, h - padB); g.stroke();
      g.fillStyle = g.strokeStyle;
      g.fillText(k, x + 3, padT + 10 + idx * 12);
    });
    g.setLineDash([]);

    // 谱线
    g.strokeStyle = '#334155'; g.lineWidth = 1.2;
    g.beginPath();
    for (var j = 1; j <= iMax; j++) {
      var x = padL + (w - padL - padR) * (sp.freqs[j] / maxF);
      var y = h - padB - (h - padT - padB) * (sp.amps[j] / aMax);
      if (j === 1) g.moveTo(x, y); else g.lineTo(x, y);
    }
    g.stroke();
    $('#vib-canvas-note').textContent =
      '横轴 0–' + Math.round(maxF) + ' Hz，纵轴为包络幅值。虚线是三个特征频率的理论位置。';
  }

  function runDiagnose() {
    var out = $('#vib-verdict');
    out.innerHTML = '';
    if (!channels) {
      var text = $('#vib-text').value.trim();
      if (!text) { out.appendChild(el('div', 'note', '先拖入 CSV 或粘贴数据。')); return; }
      loadCSV(text);
      if (!channels) return;
    }
    var idxSel = $('#vib-channel').value;
    var idx = idxSel === '' ? 0 : parseInt(idxSel, 10);
    var fs = parseFloat($('#vib-fs').value);
    var rpm = parseFloat($('#vib-rpm').value);
    if (!(fs > 0) || !(rpm > 0)) { out.appendChild(el('div', 'note', '采样率和转速要填正数。')); return; }

    var r;
    try {
      r = V.diagnose(channels.cols[idx], fs, rpm, $('#vib-bearing').value);
    } catch (e) {
      out.appendChild(el('div', 'verdict low', '诊断失败'));
      out.appendChild(el('div', 'note', e.message));
      return;
    }

    var cls = r.confidence === 'high' ? 'high' : (r.confidence === 'low' ? 'low' : '');
    out.appendChild(el('div', 'verdict ' + cls, r.label + '　·　置信度 ' + r.confidence));
    out.appendChild(el('div', 'meta',
      '通道 ' + channels.names[idx] + '　样本 ' + channels.cols[idx].length +
      '　得分 ' + r.best_score.toFixed(2)));

    var t = el('table');
    [['RMS', r.features.rms.toFixed(4)],
     ['峰值', r.features.peak.toFixed(4)],
     ['峭度', r.features.kurtosis.toFixed(2)],
     ['峰值因子', r.features.crest_factor.toFixed(2)],
     ['1X', r.characteristic_freqs['1X'].toFixed(2) + ' Hz'],
     ['BPFO', r.characteristic_freqs.BPFO.toFixed(2) + ' Hz'],
     ['BPFI', r.characteristic_freqs.BPFI.toFixed(2) + ' Hz'],
     ['BSF', r.characteristic_freqs.BSF.toFixed(2) + ' Hz']
    ].forEach(function (pair) {
      var tr = el('tr');
      tr.appendChild(el('td', '', pair[0]));
      var td = el('td', 'num', pair[1]);
      tr.appendChild(td);
      t.appendChild(tr);
    });
    out.appendChild(t);

    $('#vib-evidence-card').hidden = false;
    var ev = $('#vib-evidence');
    ev.innerHTML = '';
    r.evidence.forEach(function (e) {
      var chip = el('span', 'chip ' + (e.hit ? 'hit' : 'miss'), e.hit ? '命中' : '未达阈值');
      var box = el('div', 'item ' + (e.hit ? 'high' : 'low'));
      var head = el('div', 't');
      head.appendChild(chip);
      head.appendChild(document.createTextNode(e.label + '　得分 ' + e.score.toFixed(2)));
      box.appendChild(head);
      e.details.forEach(function (d) {
        box.appendChild(el('div', 'd',
          d.harmonic + 'X　目标 ' + d.target.toFixed(1) + ' Hz　实测 ' + d.actual.toFixed(1) +
          ' Hz　峰/底噪 ' + d.ratio.toFixed(2) + (d.saturated ? '（底噪为 0，饱和）' : '')));
      });
      ev.appendChild(box);
    });

    drawSpectrum(r.spectrum, r.characteristic_freqs);
  }

  $('#vib-go').addEventListener('click', runDiagnose);

  /* ============================ 审计 ============================ */
  var VENDOR = [
    [/gh[pousr]_[A-Za-z0-9]{16,}/, 'GitHub token'],
    [/github_pat_[A-Za-z0-9_]{20,}/, 'GitHub fine-grained PAT'],
    [/sk-ant-[A-Za-z0-9_\-]{16,}/, 'Anthropic API key'],
    [/sk-(?:proj-)?[A-Za-z0-9]{20,}/, 'OpenAI key'],
    [/AKIA[0-9A-Z]{16}/, 'AWS access key id'],
    [/AIza[0-9A-Za-z_\-]{35}/, 'Google API key'],
    [/xox[baprs]-[0-9A-Za-z-]{10,}/, 'Slack token'],
    [/npm_[A-Za-z0-9]{36}/, 'npm token'],
    [/pypi-[A-Za-z0-9_\-]{16,}/, 'PyPI token'],
    [/sk_live_[0-9a-zA-Z]{24,}/, 'Stripe live key'],
    [/-----BEGIN [A-Z ]*PRIVATE KEY-----/, 'private key block'],
    [/https:\/\/hooks\.slack\.com\/services\/[A-Za-z0-9/]{20,}/, 'Slack webhook']
  ];
  var ABS_PATH = /[A-Za-z]:\\+Users\\+/;

  var TRIGGER_CUES = ['当用户', '使用本', '触发词', 'trigger', 'use when'];

  function fmParse(text) {
    var m = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?/.exec(text);
    if (!m) return null;
    var out = {}, lines = m[1].split(/\r?\n/);
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      if (!line.trim() || line.trim()[0] === '#') continue;
      var km = /^([A-Za-z0-9_\-]+):\s*(.*)$/.exec(line);
      if (!km) continue;
      var key = km[1], val = km[2];
      if (val === '>' || val === '|' || val === '') {
        var buf = [];
        while (i + 1 < lines.length && (/^\s+/.test(lines[i + 1]) || !lines[i + 1].trim())) {
          buf.push(lines[++i].trim());
        }
        val = buf.join(val === '|' ? '\n' : ' ').trim();
      }
      val = val.replace(/^["']|["']$/g, '');
      if (key in out) out.__dup = out.__dup || [];
      if (key in out) out.__dup.push(key);
      out[key] = val;
    }
    return out;
  }

  async function auditFolder(files) {
    var list = Array.prototype.slice.call(files);
    if (!list.length) return;
    var root = list[0].webkitRelativePath.split('/')[0];
    var rel = {};
    list.forEach(function (f) {
      var p = f.webkitRelativePath.split('/').slice(1).join('/');
      if (p) rel[p] = f;
    });
    var issues = [];
    var add = function (sev, code, loc, msg, advice) {
      issues.push({ sev: sev, code: code, loc: loc, msg: msg, advice: advice });
    };
    var total = list.reduce(function (a, f) { return a + f.size; }, 0);

    var skillFile = rel['SKILL.md'];
    if (!skillFile) {
      add('critical', 'A1', 'SKILL.md', '缺少 SKILL.md', '每个 Skill 必须有 SKILL.md 入口文件');
    } else {
      var text = await skillFile.text();
      var lines = text.split(/\r?\n/);
      if (lines.length > 500) add('warning', 'A6', 'SKILL.md', '正文 ' + lines.length + ' 行，超过建议上限 500', '把细节移到 references/');

      var meta = fmParse(text);
      if (!meta) add('critical', 'A2', 'SKILL.md:1', '缺少 YAML frontmatter', '文件必须以 --- 开头的元数据块起始');
      else {
        if (meta.__dup) add('critical', 'A14', 'SKILL.md', '重复的键：' + meta.__dup.join('、'), '同一键只能出现一次');
        if (!meta.name) add('critical', 'A3', 'SKILL.md', '缺少 name 字段', '填写短名，建议与目录同名');
        else if (meta.name !== root) add('warning', 'A4', 'SKILL.md', "name '" + meta.name + "' 与目录名 '" + root + "' 不一致", '保持一致');
        var desc = meta.description || '';
        if (!desc) add('critical', 'A3', 'SKILL.md', '缺少 description 字段', 'description 决定能否被自动触发');
        else {
          if (desc.length < 60) add('warning', 'A5', 'SKILL.md', 'description 仅 ' + desc.length + ' 字符，低于 60', '写清「当用户…时使用」并列出触发词');
          if (!TRIGGER_CUES.some(function (c) { return desc.toLowerCase().indexOf(c) >= 0; }))
            add('warning', 'A5', 'SKILL.md', 'description 缺少触发提示', '模型依赖这些线索判断何时加载');
        }
      }

      // 引用检查（只认 scripts/ references/ assets/）
      var refRe = /(?:\.\.?\/)?(?:references|scripts|assets)\/[A-Za-z0-9_.\-\/]+\.[A-Za-z0-9]+/g;
      var noUrl = text.replace(/https?:\/\/\S+/g, '');
      var seen = {};
      var m2;
      while ((m2 = refRe.exec(noUrl))) {
        var ref = m2[0].replace(/^\.\//, '');
        if (seen[ref]) continue;
        seen[ref] = 1;
        if (ref.indexOf('../') === 0) {
          add('critical', 'A7', 'SKILL.md', '引用越出技能目录：' + ref, '技能只应引用自己目录内的文件');
        } else if (!rel[ref]) {
          add('critical', 'A7', 'SKILL.md', '引用的文件不存在：' + ref, '补上该文件，或从文档里删掉引用');
        }
      }

      lines.forEach(function (line, i) {
        VENDOR.forEach(function (pair) {
          if (pair[0].test(line)) {
            add('critical', 'A8', 'SKILL.md:' + (i + 1), '疑似凭据：' + pair[1], '确认后立刻撤销该凭据，仅删除文件是不够的');
          }
        });
        if (ABS_PATH.test(line)) add('warning', 'A9', 'SKILL.md:' + (i + 1), '包含绝对个人路径', '改用相对路径或环境变量');
      });
    }

    // 其它文本文件也扫凭据
    for (var p in rel) {
      if (p === 'SKILL.md') continue;
      if (!/\.(md|txt|json|ya?ml|py|js|ts|sh)$/i.test(p)) continue;
      if (rel[p].size > 512 * 1024) continue;
      var t = await rel[p].text();
      t.split(/\r?\n/).forEach(function (line, i) {
        VENDOR.forEach(function (pair) {
          if (pair[0].test(line)) add('critical', 'A8', p + ':' + (i + 1), '疑似凭据：' + pair[1], '确认后立刻撤销');
        });
      });
    }

    if (total > 4 * 1024 * 1024) {
      add('critical', 'A11', root, (total / 1048576).toFixed(1) + ' MB，超过 4 MB 上限；浏览器里已全部读完，命令行版会中止扫描', '移除大文件');
    }

    renderAudit(root, issues, total, Object.keys(rel).length);
  }

  function renderAudit(root, issues, total, count) {
    $('#audit-result-card').hidden = false;
    var counts = { critical: 0, warning: 0, info: 0 };
    issues.forEach(function (i) { counts[i.sev]++; });
    $('#audit-summary').textContent =
      '　' + root + '　·　' + count + ' 个文件　·　' + (total / 1024).toFixed(0) + ' KB　·　' +
      counts.critical + ' critical / ' + counts.warning + ' warning';

    var host = $('#audit-result');
    host.innerHTML = '';
    if (!issues.length) {
      host.appendChild(el('div', 'verdict high', '静态检查通过'));
      host.appendChild(el('div', 'note',
        '浏览器里只做了静态检查：frontmatter、触发词、引用、凭据、路径、体积。' +
        'Python 语法检查和 --dynamic 冒烟需要命令行版。'));
      return;
    }
    var order = { critical: 0, warning: 1, info: 2 };
    issues.sort(function (a, b) { return order[a.sev] - order[b.sev]; });
    issues.forEach(function (i) {
      var box = el('div', 'item ' + (i.sev === 'critical' ? 'high' : i.sev === 'warning' ? 'medium' : 'low'));
      var head = el('div', 't');
      head.appendChild(el('span', 'chip ' + (i.sev === 'critical' ? 'hit' : 'miss'), i.code));
      head.appendChild(document.createTextNode(i.msg));
      box.appendChild(head);
      box.appendChild(el('div', 'd', i.loc + '　·　' + i.advice));
      host.appendChild(box);
    });
    host.appendChild(el('div', 'note',
      '浏览器里只做了静态检查。Python 语法检查与 --dynamic 冒烟需要命令行版或 MCP。'));
  }

  var ad = $('#audit-drop');
  ad.addEventListener('click', function () { $('#audit-file').click(); });
  ['dragenter', 'dragover'].forEach(function (t) {
    ad.addEventListener(t, function (e) { e.preventDefault(); ad.classList.add('hot'); });
  });
  ['dragleave', 'drop'].forEach(function (t) {
    ad.addEventListener(t, function (e) { e.preventDefault(); ad.classList.remove('hot'); });
  });
  ad.addEventListener('drop', function (e) {
    var items = e.dataTransfer.items;
    if (items && items.length && items[0].webkitGetAsEntry) {
      var entries = [];
      for (var i = 0; i < items.length; i++) {
        var en = items[i].webkitGetAsEntry();
        if (en) entries.push(en);
      }
      collectEntries(entries).then(function (files) { auditFolder(files); });
    } else if (e.dataTransfer.files.length) {
      auditFolder(e.dataTransfer.files);
    }
  });
  $('#audit-file').addEventListener('change', function (e) { auditFolder(e.target.files); });

  /* 拖文件夹时递归取文件；webkitdirectory 走不到这里，但拖拽需要 */
  function collectEntries(entries) {
    var out = [];
    function walk(entry, path) {
      return new Promise(function (resolve) {
        if (entry.isFile) {
          entry.file(function (f) {
            Object.defineProperty(f, 'webkitRelativePath', { value: path + f.name });
            out.push(f);
            resolve();
          });
        } else if (entry.isDirectory) {
          var reader = entry.createReader();
          var all = [];
          var readBatch = function () {
            reader.readEntries(function (batch) {
              if (!batch.length) {
                Promise.all(all.map(function (en) { return walk(en, path + entry.name + '/'); }))
                  .then(resolve);
                return;
              }
              all = all.concat(Array.prototype.slice.call(batch));
              readBatch();
            });
          };
          readBatch();
        } else { resolve(); }
      });
    }
    return Promise.all(entries.map(function (en) { return walk(en, ''); })).then(function () { return out; });
  }

  /* ============================ 启动 ============================ */
  buildChecklist();
  judge();
  renderStandards();
  fillBearings();

  /* 深链接，便于直接把一条查询或一份样例发给别人：
     index.html#q=肋板画了剖面线   index.html#sample */
  (function deepLink() {
    var h = decodeURIComponent((location.hash || '').replace(/^#/, ''));
    if (!h) return;
    h.split('&').forEach(function (token) {
      if (token.indexOf('tab=') === 0) {
        var name = token.slice(4);
        Array.prototype.forEach.call(tabs, function (b) {
          b.setAttribute('aria-selected', b.dataset.tab === name ? 'true' : 'false');
        });
        ['drawing', 'vibration', 'audit'].forEach(function (t) {
          $('#tab-' + t).hidden = t !== name;
        });
      } else if (token.indexOf('q=') === 0 && token.length > 2) {
        $('#dq').value = token.slice(2);
        runSearch();
      } else if (token === 'sample') {
        $('#cl-load').click();
      } else if (token === 'demo-vib') {
        var fsDemo = parseFloat($('#vib-fs').value) || 12000;
        var rpmDemo = parseFloat($('#vib-rpm').value) || 1797;
        var sig = V.synthDemo(fsDemo, rpmDemo, 0.34);
        channels = { names: ['合成信号'], cols: [Array.prototype.slice.call(sig)], dropped: null };
        var sel = $('#vib-channel');
        sel.innerHTML = '<option value="0">合成信号</option>';
        runDiagnose();
      }
    });
  })();
})();
