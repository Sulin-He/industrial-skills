const fs = require('fs');
global.window = global;
eval(fs.readFileSync('web/vib.js', 'utf8'));
const V = window.II_VIB;

let pass = 0, fail = 0;
const eq = (name, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + name + (ok ? '' : `  got=${JSON.stringify(got)} want=${JSON.stringify(want)}`));
  ok ? pass++ : fail++;
};

// 1 单列
eq('单列解析', V.parseCSV('0.1\n0.2\n0.3\n').cols, [[0.1,0.2,0.3]]);
// 2 带表头
eq('表头作通道名', V.parseCSV('amp\n0.1\n0.2\n').names, ['amp']);
// 3 时间 + 幅值
eq('时间列被丢弃', V.parseCSV('time,amp\n0,0.1\n0.001,0.2\n0.002,0.3\n').names, ['amp']);
// 4 首列单调但列名不是时间
eq('位移列保留', V.parseCSV('displacement,vib\n0,0.1\n0.001,0.2\n0.002,0.3\n').names, ['displacement','vib']);
// 5 分号分隔
eq('分号分隔', V.parseCSV('a;b\n1;2\n3;4\n').cols.length, 2);
// 6 注释行
eq('注释被跳过', V.parseCSV('# note\n0.5\n0.6\n').cols, [[0.5,0.6]]);
// 7 列数不一致要报错
try { V.parseCSV('1,2\n3\n'); eq('列数不一致报错', 'no-throw', 'throw'); }
catch (e) { eq('列数不一致报错', 'throw', 'throw'); }
// 8 特征值
const sig = Array.from({length: 1024}, (_, i) => Math.sin(2*Math.PI*i/32));
const f = V.diagnose(sig, 12000, 1797, '6205').features;
eq('正弦 RMS ≈ 0.707', Math.abs(f.rms - 0.7071) < 0.01, true);
eq('正弦峭度 ≈ 1.5', Math.abs(f.kurtosis - 1.5) < 0.05, true);
// 9 样本不足要抛错
try { V.diagnose([0,1,2], 12000, 1797, '6205'); eq('样本不足报错', 'no-throw', 'throw'); }
catch (e) { eq('样本不足报错', 'throw', 'throw'); }
// 10 特征频率
const cf = V.faultFreqs(V.BEARINGS['6205'], 1797);
eq('BPFO ≈ 107.4', Math.abs(cf.BPFO - 107.36) < 0.05, true);
eq('BPFO+BPFI = 滚动体数×转频', Math.abs((cf.BPFO + cf.BPFI) - 9 * 1797/60) < 1e-9, true);
// 11 FFT 与暴力 DFT 对照（前 8 个 bin）
function dft(x) {
  const n = x.length, out = [];
  for (let k = 0; k < 8; k++) {
    let re = 0, im = 0;
    for (let t = 0; t < n; t++) { re += x[t]*Math.cos(-2*Math.PI*k*t/n); im += x[t]*Math.sin(-2*Math.PI*k*t/n); }
    out.push([re, im]);
  }
  return out;
}
const xx = Array.from({length: 64}, (_, i) => Math.sin(2*Math.PI*5*i/64) + 0.3*Math.cos(2*Math.PI*11*i/64));
const re = new Float64Array(xx), im = new Float64Array(64);
V.fft(re, im);
const ref = dft(xx);
let maxErr = 0;
for (let k = 0; k < 8; k++) {
  maxErr = Math.max(maxErr, Math.abs(re[k]-ref[k][0]), Math.abs(im[k]-ref[k][1]));
}
eq('FFT 与暴力 DFT 一致（误差 < 1e-9）', maxErr < 1e-9, true);
console.log(`\n${pass}/${pass+fail} 通过`);
process.exit(fail ? 1 : 0);
