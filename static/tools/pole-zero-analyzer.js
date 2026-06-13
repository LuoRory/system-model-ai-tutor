"use strict";

    const $ = (id) => document.getElementById(id);
    const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
    const fmt = (v, digits = 4) => {
      if (!Number.isFinite(v)) return "—";
      const av = Math.abs(v);
      if ((av > 0 && av < 1e-3) || av >= 1e4) return v.toExponential(2);
      return Number(v.toFixed(digits)).toString();
    };
    const uid = () => {
      if (window.crypto && typeof window.crypto.randomUUID === "function") {
        return window.crypto.randomUUID();
      }
      return `id-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
    };

    class Complex {
      constructor(re = 0, im = 0) { this.re = re; this.im = im; }
      add(z) { return new Complex(this.re + z.re, this.im + z.im); }
      sub(z) { return new Complex(this.re - z.re, this.im - z.im); }
      mul(z) { return new Complex(this.re * z.re - this.im * z.im, this.re * z.im + this.im * z.re); }
      div(z) {
        const d = z.re * z.re + z.im * z.im;
        if (d < 1e-30) return new Complex(Number.POSITIVE_INFINITY, Number.POSITIVE_INFINITY);
        return new Complex((this.re * z.re + this.im * z.im) / d, (this.im * z.re - this.re * z.im) / d);
      }
      abs() { return Math.hypot(this.re, this.im); }
      arg() { return Math.atan2(this.im, this.re); }
    }

    const state = {
      gain: 10,
      feedback: true,
      autoTime: true,
      timeMax: 20,
      freqMinExp: -2,
      freqMaxExp: 3,
      factors: [
        { id: uid(), role: "pole", type: "real", re: 0, im: 0 },
        { id: uid(), role: "pole", type: "real", re: -2, im: 0 },
        { id: uid(), role: "pole", type: "real", re: -5, im: 0 }
      ],
      pzBounds: { xmin: -7, xmax: 2, ymin: -4.5, ymax: 4.5 },
      selected: null,
      drag: null,
      renderPending: false,
      computed: null
    };

    function rootArray(role) {
      const roots = [];
      for (const f of state.factors.filter(x => x.role === role)) {
        if (f.type === "real") roots.push(new Complex(f.re, 0));
        else {
          const im = Math.abs(f.im);
          roots.push(new Complex(f.re, im));
          roots.push(new Complex(f.re, -im));
        }
      }
      return roots;
    }

    function polyFromRoots(roots) {
      let coeff = [new Complex(1, 0)];
      for (const r of roots) {
        const next = Array(coeff.length + 1).fill(0).map(() => new Complex(0, 0));
        for (let i = 0; i < coeff.length; i++) {
          next[i] = next[i].add(coeff[i]);
          next[i + 1] = next[i + 1].sub(coeff[i].mul(r));
        }
        coeff = next;
      }
      return coeff.map(c => Math.abs(c.im) < 1e-9 ? c.re : c.re);
    }

    function padLeft(arr, n) { return Array(Math.max(0, n - arr.length)).fill(0).concat(arr); }
    function polyAdd(a, b) {
      const n = Math.max(a.length, b.length), aa = padLeft(a, n), bb = padLeft(b, n);
      return aa.map((v, i) => v + bb[i]);
    }
    function trimLeading(a, tol = 1e-12) {
      let i = 0;
      while (i < a.length - 1 && Math.abs(a[i]) < tol) i++;
      return a.slice(i);
    }

    function buildTransfer() {
      const zeros = rootArray("zero"), poles = rootArray("pole");
      let num = polyFromRoots(zeros).map(v => v * state.gain);
      let den = polyFromRoots(poles);
      num = trimLeading(num); den = trimLeading(den);
      let anaNum = num.slice(), anaDen = den.slice();
      if (state.feedback) anaDen = trimLeading(polyAdd(den, num));
      return { zeros, poles, num, den, anaNum, anaDen };
    }

    function evalPoly(coeff, s) {
      let y = new Complex(0, 0);
      for (const c of coeff) y = y.mul(s).add(new Complex(c, 0));
      return y;
    }

    function evalTransfer(num, den, s) { return evalPoly(num, s).div(evalPoly(den, s)); }

    function durandKerner(coeff) {
      const c = trimLeading(coeff);
      const n = c.length - 1;
      if (n <= 0) return [];
      const monic = c.map(v => v / c[0]);
      if (n === 1) return [new Complex(-monic[1], 0)];
      let radius = 1 + Math.max(...monic.slice(1).map(Math.abs));
      let roots = Array.from({ length: n }, (_, k) => {
        const a = 2 * Math.PI * k / n + 0.27;
        return new Complex(radius * Math.cos(a), radius * Math.sin(a));
      });
      for (let it = 0; it < 180; it++) {
        let maxDelta = 0;
        const next = roots.map((r, i) => {
          let denom = new Complex(1, 0);
          for (let j = 0; j < n; j++) if (j !== i) denom = denom.mul(r.sub(roots[j]));
          const delta = evalPoly(monic, r).div(denom);
          maxDelta = Math.max(maxDelta, delta.abs());
          return r.sub(delta);
        });
        roots = next;
        if (maxDelta < 1e-10) break;
      }
      return roots;
    }

    function frequencyGrid() {
      const lo = Math.min(state.freqMinExp, state.freqMaxExp - 0.25);
      const hi = Math.max(state.freqMaxExp, lo + 0.25);
      const n = 820;
      return Array.from({ length: n }, (_, i) => 10 ** (lo + (hi - lo) * i / (n - 1)));
    }

    function unwrapPhase(phases) {
      const out = phases.slice();
      for (let i = 1; i < out.length; i++) {
        let d = out[i] - out[i - 1];
        while (d > Math.PI) { out[i] -= 2 * Math.PI; d -= 2 * Math.PI; }
        while (d < -Math.PI) { out[i] += 2 * Math.PI; d += 2 * Math.PI; }
      }
      return out;
    }

    function interpolateCrossing(xs, ys, target) {
      for (let i = 0; i < ys.length - 1; i++) {
        const a = ys[i] - target, b = ys[i + 1] - target;
        if (a === 0) return { x: xs[i], i };
        if (a * b < 0) {
          const t = a / (a - b);
          const lx = Math.log10(xs[i]) + t * (Math.log10(xs[i + 1]) - Math.log10(xs[i]));
          return { x: 10 ** lx, i, t };
        }
      }
      return null;
    }

    function computeMargins(freq, magDb, phaseDeg) {
      const gc = interpolateCrossing(freq, magDb, 0);
      const pc = interpolateCrossing(freq, phaseDeg, -180);
      let pm = NaN, gm = NaN;
      if (gc) {
        const z = evalTransfer(state.computed.tf.num, state.computed.tf.den, new Complex(0, gc.x));
        let ph = z.arg() * 180 / Math.PI;
        const ref = phaseDeg[gc.i];
        while (ph - ref > 180) ph -= 360;
        while (ph - ref < -180) ph += 360;
        pm = 180 + ph;
      }
      if (pc) {
        const z = evalTransfer(state.computed.tf.num, state.computed.tf.den, new Complex(0, pc.x));
        gm = -20 * Math.log10(Math.max(z.abs(), 1e-30));
      }
      return { gc, pc, pm, gm };
    }

    function makeStateSpace(num, den) {
      den = trimLeading(den); num = trimLeading(num);
      const n = den.length - 1;
      if (n <= 0) return { error: "系统阶次必须至少为 1。" };
      if (num.length - 1 > n) return { error: "当前系统为非真有理系统（零点数多于极点数），无法直接生成时域响应。" };
      const a0 = den[0];
      const a = den.map(v => v / a0);
      const b = padLeft(num.map(v => v / a0), n + 1);
      const D = b[0];
      const A = Array.from({ length: n }, () => Array(n).fill(0));
      for (let i = 0; i < n - 1; i++) A[i][i + 1] = 1;
      for (let j = 0; j < n; j++) A[n - 1][j] = -a[n - j];
      const B = Array(n).fill(0); B[n - 1] = 1;
      const C = Array(n).fill(0);
      for (let j = 0; j < n; j++) C[j] = b[n - j] - D * a[n - j];
      return { A, B, C, D, n };
    }

    function autoTimeFromPoles(poles) {
      if (!poles.length) return state.timeMax;
      const stableRates = poles.filter(p => p.re < -1e-5).map(p => -p.re);
      const imagFreqs = poles.map(p => Math.abs(p.im)).filter(v => v > 1e-4);
      let t = state.timeMax;
      if (stableRates.length) t = 7 / Math.min(...stableRates);
      else if (imagFreqs.length) t = 6 * 2 * Math.PI / Math.min(...imagFreqs);
      else t = 20;
      return clamp(t, 0.2, 300);
    }

    function simulate(num, den, inputType, poles) {
      const ss = makeStateSpace(num, den);
      if (ss.error) return { error: ss.error };
      const tMax = state.autoTime ? autoTimeFromPoles(poles) : clamp(state.timeMax, 0.05, 1000);
      const N = 1250, dt = tMax / (N - 1);
      let x = Array(ss.n).fill(0), diverged = false;
      const t = [], y = [], u = [];
      const deriv = (xx, time) => {
        const inp = inputType === "step" ? 1 : time;
        return ss.A.map((row, i) => row.reduce((sum, aij, j) => sum + aij * xx[j], 0) + ss.B[i] * inp);
      };
      const output = (xx, time) => {
        const inp = inputType === "step" ? 1 : time;
        return ss.C.reduce((sum, ci, i) => sum + ci * xx[i], 0) + ss.D * inp;
      };
      for (let k = 0; k < N; k++) {
        const time = k * dt, inp = inputType === "step" ? 1 : time;
        let out = output(x, time);
        t.push(time); u.push(inp); y.push(clamp(out, -1e6, 1e6));
        if (!Number.isFinite(out) || Math.abs(out) > 1e6 || x.some(v => !Number.isFinite(v) || Math.abs(v) > 1e7)) { diverged = true; break; }
        if (k === N - 1) break;
        const k1 = deriv(x, time);
        const x2 = x.map((v, i) => v + dt * k1[i] / 2);
        const k2 = deriv(x2, time + dt / 2);
        const x3 = x.map((v, i) => v + dt * k2[i] / 2);
        const k3 = deriv(x3, time + dt / 2);
        const x4 = x.map((v, i) => v + dt * k3[i]);
        const k4 = deriv(x4, time + dt);
        x = x.map((v, i) => v + dt * (k1[i] + 2 * k2[i] + 2 * k3[i] + k4[i]) / 6);
      }
      return { t, y, u, diverged, tMax };
    }

    function recompute() {
      const tf = buildTransfer();
      const freq = frequencyGrid();
      const openResp = freq.map(w => evalTransfer(tf.num, tf.den, new Complex(0, w)));
      const magDb = openResp.map(z => 20 * Math.log10(Math.max(z.abs(), 1e-30)));
      const phaseRad = unwrapPhase(openResp.map(z => z.arg()));
      const phaseDeg = phaseRad.map(v => v * 180 / Math.PI);
      const anaPoles = durandKerner(tf.anaDen);
      state.computed = { tf, freq, openResp, magDb, phaseDeg, anaPoles };
      const margins = computeMargins(freq, magDb, phaseDeg);
      const step = simulate(tf.anaNum, tf.anaDen, "step", anaPoles);
      const ramp = simulate(tf.anaNum, tf.anaDen, "ramp", anaPoles);
      state.computed.margins = margins;
      state.computed.step = step;
      state.computed.ramp = ramp;
      updateStatus();
    }

    function factorEquation(f) {
      if (f.type === "real") return `(s − (${fmt(f.re, 3)}))`;
      const wn2 = f.re * f.re + f.im * f.im;
      return `s² − 2(${fmt(f.re,3)})s + ${fmt(wn2,3)}`;
    }

    function renderFactorList() {
      const list = $("factorList");
      list.innerHTML = "";
      state.factors.forEach((f, idx) => {
        const row = document.createElement("div");
        row.className = "factor-row";
        row.innerHTML = `
          <div class="factor-top">
            <div class="factor-name"><span class="symbol ${f.role}">${f.role === "pole" ? "×" : "○"}</span><strong>${f.role === "pole" ? "极点" : "零点"} ${idx + 1} · ${f.type === "real" ? "一阶实根" : "二阶共轭对"}</strong></div>
            <button class="mini-btn danger" data-remove="${f.id}">删除</button>
          </div>
          <div class="factor-fields ${f.type === "real" ? "real-only" : ""}">
            <div class="field"><label>实部 Re</label><input type="number" step="0.1" data-factor="${f.id}" data-key="re" value="${f.re}"></div>
            ${f.type === "pair" ? `<div class="field"><label>虚部 |Im|</label><input type="number" step="0.1" min="0.001" data-factor="${f.id}" data-key="im" value="${Math.abs(f.im)}"></div>` : ""}
          </div>
          <div class="factor-eq">因子：${factorEquation(f)}</div>`;
        list.appendChild(row);
      });
      if (!state.factors.length) list.innerHTML = '<div class="empty-factor-list">尚未添加零极点</div>';
    }

    function equationText() {
      const zr = state.factors.filter(f => f.role === "zero").map(factorEquation);
      const pr = state.factors.filter(f => f.role === "pole").map(factorEquation);
      const top = zr.length ? `${fmt(state.gain,3)}·${zr.join("·")}` : fmt(state.gain,3);
      const bot = pr.length ? pr.join("·") : "1";
      return `G(s) = [${top}] / [${bot}]`;
    }

    function updateStatus() {
      const c = state.computed;
      $("equationBadge").textContent = equationText();
      $("metricMode").textContent = state.feedback ? "单位负反馈闭环" : "开环输入输出";
      $("nyquistSubtitle").textContent = "开环 G(jω)";
      $("stepSubtitle").textContent = state.feedback ? "闭环 T(s) 输出" : "开环 G(s) 输出";
      $("rampSubtitle").textContent = state.feedback ? "闭环跟踪" : "开环响应";
      const stable = c.anaPoles.every(p => p.re < -1e-6);
      const marginal = !stable && c.anaPoles.every(p => p.re <= 1e-6);
      const stabilityEl = $("metricStability");
      stabilityEl.textContent = stable ? "稳定" : marginal ? "临界稳定" : "不稳定";
      stabilityEl.style.color = stable ? "var(--good)" : marginal ? "var(--warn)" : "var(--danger)";
      $("metricPM").textContent = Number.isFinite(c.margins.pm) ? `${fmt(c.margins.pm,2)}°` : "范围内无交越";
      $("metricGM").textContent = Number.isFinite(c.margins.gm) ? `${fmt(c.margins.gm,2)} dB` : "范围内无交越";

      const warnings = [];
      if (c.tf.num.length - 1 > c.tf.den.length - 1) warnings.push("开环系统非真有理：高频响应可能发散，时域仿真不可用。");
      if (c.step.error || c.ramp.error) warnings.push(c.step.error || c.ramp.error);
      if (c.step.diverged || c.ramp.diverged) warnings.push("时域响应发生明显发散，曲线已在数值达到安全上限时截断。");
      const wb = $("warningBox");
      wb.textContent = warnings.join(" "); wb.classList.toggle("show", warnings.length > 0);
    }

    function fitPZBounds() {
      const pts = [...rootArray("pole"), ...rootArray("zero")];
      if (!pts.length) { state.pzBounds = { xmin: -5, xmax: 5, ymin: -5, ymax: 5 }; return; }
      let xmin = Math.min(0, ...pts.map(p => p.re)), xmax = Math.max(0, ...pts.map(p => p.re));
      let ymin = Math.min(0, ...pts.map(p => p.im)), ymax = Math.max(0, ...pts.map(p => p.im));
      let rx = Math.max(xmax - xmin, 2), ry = Math.max(ymax - ymin, 2), r = Math.max(rx, ry);
      const cx = (xmin + xmax) / 2, cy = (ymin + ymax) / 2;
      state.pzBounds = { xmin: cx - r * .65, xmax: cx + r * .65, ymin: cy - r * .65, ymax: cy + r * .65 };
    }

    function setupCanvas(canvas) {
      const rect = canvas.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = Math.max(10, Math.round(rect.width * dpr)), h = Math.max(10, Math.round(rect.height * dpr));
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
      const ctx = canvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      return { ctx, w: rect.width, h: rect.height, dpr };
    }

    function niceStep(span, target = 8) {
      const rough = span / target;
      const pow = 10 ** Math.floor(Math.log10(Math.max(rough, 1e-12)));
      const n = rough / pow;
      const m = n < 1.5 ? 1 : n < 3 ? 2 : n < 7 ? 5 : 10;
      return m * pow;
    }

    function drawCartesianBase(ctx, box, xMin, xMax, yMin, yMax, labels = {}) {
      const { l, r, t, b } = box;
      const sx = x => l + (x - xMin) / (xMax - xMin) * (r - l);
      const sy = y => b - (y - yMin) / (yMax - yMin) * (b - t);
      ctx.save();
      ctx.font = '11px "Microsoft YaHei", "Segoe UI", Arial, sans-serif';
      ctx.lineWidth = 1;
      ctx.strokeStyle = getComputedStyle(document.documentElement).getPropertyValue("--grid");
      ctx.fillStyle = getComputedStyle(document.documentElement).getPropertyValue("--muted");
      const xs = niceStep(xMax - xMin), ys = niceStep(yMax - yMin);
      for (let x = Math.ceil(xMin / xs) * xs; x <= xMax + xs * .2; x += xs) {
        const px = sx(x); ctx.beginPath(); ctx.moveTo(px, t); ctx.lineTo(px, b); ctx.stroke();
        ctx.textAlign = "center"; ctx.textBaseline = "top"; ctx.fillText(fmt(x, 3), px, b + 6);
      }
      for (let y = Math.ceil(yMin / ys) * ys; y <= yMax + ys * .2; y += ys) {
        const py = sy(y); ctx.beginPath(); ctx.moveTo(l, py); ctx.lineTo(r, py); ctx.stroke();
        ctx.textAlign = "right"; ctx.textBaseline = "middle"; ctx.fillText(fmt(y, 3), l - 7, py);
      }
      ctx.strokeStyle = "rgba(23,33,43,.58)"; ctx.lineWidth = 1.2;
      if (xMin <= 0 && xMax >= 0) { const px = sx(0); ctx.beginPath(); ctx.moveTo(px, t); ctx.lineTo(px, b); ctx.stroke(); }
      if (yMin <= 0 && yMax >= 0) { const py = sy(0); ctx.beginPath(); ctx.moveTo(l, py); ctx.lineTo(r, py); ctx.stroke(); }
      ctx.fillStyle = "#17212b"; ctx.font = '12px "Microsoft YaHei", "Segoe UI", Arial, sans-serif';
      if (labels.x) { ctx.textAlign = "center"; ctx.textBaseline = "bottom"; ctx.fillText(labels.x, (l + r) / 2, box.canvasH - 3); }
      if (labels.y) { ctx.save(); ctx.translate(13, (t + b) / 2); ctx.rotate(-Math.PI / 2); ctx.textAlign = "center"; ctx.fillText(labels.y, 0, 0); ctx.restore(); }
      ctx.restore();
      return { sx, sy };
    }

    function collectPZMarkers() {
      const markers = [];
      for (const f of state.factors) {
        if (f.type === "real") markers.push({ id: f.id, role: f.role, re: f.re, im: 0, sign: 0 });
        else {
          markers.push({ id: f.id, role: f.role, re: f.re, im: Math.abs(f.im), sign: 1 });
          markers.push({ id: f.id, role: f.role, re: f.re, im: -Math.abs(f.im), sign: -1 });
        }
      }
      return markers;
    }

    function drawPZ() {
      const canvas = $("pzCanvas"), { ctx, w, h } = setupCanvas(canvas);
      ctx.clearRect(0, 0, w, h);
      const box = { l: 48, r: w - 18, t: 18, b: h - 42, canvasH: h };
      const bb = state.pzBounds;
      const tr = drawCartesianBase(ctx, box, bb.xmin, bb.xmax, bb.ymin, bb.ymax, { x: "实轴 Re(s)", y: "虚轴 Im(s)" });
      canvas._transform = { ...tr, box, bounds: bb };
      const markers = collectPZMarkers();
      canvas._markers = markers.map(m => ({ ...m, x: tr.sx(m.re), y: tr.sy(m.im) }));
      for (const m of canvas._markers) {
        const selected = state.selected && state.selected.id === m.id && state.selected.sign === m.sign;
        ctx.save(); ctx.translate(m.x, m.y); ctx.lineWidth = selected ? 3.2 : 2.2;
        ctx.strokeStyle = m.role === "pole" ? "#ff667d" : "#5fd7ff";
        ctx.shadowColor = ctx.strokeStyle; ctx.shadowBlur = selected ? 15 : 6;
        if (m.role === "pole") {
          ctx.beginPath(); ctx.moveTo(-7, -7); ctx.lineTo(7, 7); ctx.moveTo(7, -7); ctx.lineTo(-7, 7); ctx.stroke();
        } else { ctx.beginPath(); ctx.arc(0, 0, 7, 0, 2 * Math.PI); ctx.stroke(); }
        ctx.restore();
      }
    }

    function boundsFromComplex(points, include = []) {
      const all = points.concat(include);
      const finite = all.filter(z => Number.isFinite(z.re) && Number.isFinite(z.im) && Math.abs(z.re) < 1e8 && Math.abs(z.im) < 1e8);
      if (!finite.length) return { xmin: -2, xmax: 2, ymin: -2, ymax: 2 };
      let xmin = Math.min(...finite.map(z => z.re)), xmax = Math.max(...finite.map(z => z.re));
      let ymin = Math.min(...finite.map(z => z.im)), ymax = Math.max(...finite.map(z => z.im));
      let rx = Math.max(xmax - xmin, 1), ry = Math.max(ymax - ymin, 1);
      const cx = (xmin + xmax) / 2, cy = (ymin + ymax) / 2;
      rx *= 1.18; ry *= 1.18;
      return { xmin: cx - rx / 2, xmax: cx + rx / 2, ymin: cy - ry / 2, ymax: cy + ry / 2 };
    }

    function drawNyquist() {
      const canvas = $("nyquistCanvas"), { ctx, w, h } = setupCanvas(canvas);
      ctx.clearRect(0, 0, w, h);
      const pos = state.computed.openResp.filter(z => Number.isFinite(z.re) && Number.isFinite(z.im));
      const neg = pos.map(z => new Complex(z.re, -z.im));
      const sample = pos.filter((_, i) => i % Math.max(1, Math.floor(pos.length / 250)) === 0);
      const bb = boundsFromComplex(sample, [new Complex(-1, 0), new Complex(0, 0)]);
      const box = { l: 50, r: w - 18, t: 18, b: h - 42, canvasH: h };
      const tr = drawCartesianBase(ctx, box, bb.xmin, bb.xmax, bb.ymin, bb.ymax, { x: "Re{G(jω)}", y: "Im{G(jω)}" });
      const drawLine = (arr, color) => {
        ctx.save(); ctx.strokeStyle = color; ctx.lineWidth = 1.8; ctx.beginPath(); let started = false;
        for (const z of arr) {
          if (!Number.isFinite(z.re) || !Number.isFinite(z.im)) { started = false; continue; }
          const x = tr.sx(z.re), y = tr.sy(z.im);
          if (x < -1e5 || x > 1e5 || y < -1e5 || y > 1e5) continue;
          if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
        }
        ctx.stroke(); ctx.restore();
      };
      drawLine(pos, "#116a6c"); drawLine(neg, "#b86f1d");
      ctx.save(); ctx.fillStyle = "#d84f66"; ctx.shadowColor = "#d84f66"; ctx.shadowBlur = 10; ctx.beginPath(); ctx.arc(tr.sx(-1), tr.sy(0), 5, 0, 2*Math.PI); ctx.fill(); ctx.restore();
    }

    function drawLogPlotBase(ctx, box, xMinExp, xMaxExp, yMin, yMax, yLabel) {
      const { l, r, t, b } = box;
      const sx = w => l + (Math.log10(w) - xMinExp) / (xMaxExp - xMinExp) * (r - l);
      const sy = y => b - (y - yMin) / (yMax - yMin) * (b - t);
      ctx.save(); ctx.font = '10px "Microsoft YaHei", "Segoe UI", Arial, sans-serif'; ctx.fillStyle = "#5f6d7a";
      for (let e = Math.ceil(xMinExp); e <= Math.floor(xMaxExp); e++) {
        for (let m = 1; m <= 9; m++) {
          const val = m * 10 ** e; const lx = Math.log10(val);
          if (lx < xMinExp || lx > xMaxExp) continue;
          const px = sx(val); ctx.strokeStyle = m === 1 ? "rgba(151,177,215,.18)" : "rgba(151,177,215,.07)";
          ctx.beginPath(); ctx.moveTo(px, t); ctx.lineTo(px, b); ctx.stroke();
          if (m === 1) { ctx.textAlign = "center"; ctx.textBaseline = "top"; ctx.fillText(`10^${e}`, px, b + 5); }
        }
      }
      const ys = niceStep(yMax - yMin, 6);
      for (let y = Math.ceil(yMin / ys) * ys; y <= yMax + ys*.2; y += ys) {
        const py = sy(y); ctx.strokeStyle = "rgba(151,177,215,.12)"; ctx.beginPath(); ctx.moveTo(l, py); ctx.lineTo(r, py); ctx.stroke();
        ctx.textAlign = "right"; ctx.textBaseline = "middle"; ctx.fillText(fmt(y, 2), l - 6, py);
      }
      ctx.strokeStyle = "rgba(23,33,43,.22)"; ctx.strokeRect(l, t, r-l, b-t);
      ctx.fillStyle = "#17212b"; ctx.save(); ctx.translate(12, (t+b)/2); ctx.rotate(-Math.PI/2); ctx.textAlign="center"; ctx.fillText(yLabel,0,0); ctx.restore();
      ctx.restore();
      return { sx, sy };
    }

    function paddedRange(values, minSpan = 10) {
      const v = values.filter(Number.isFinite);
      if (!v.length) return [-1, 1];
      let lo = Math.min(...v), hi = Math.max(...v);
      if (hi - lo < minSpan) { const c = (lo + hi) / 2; lo = c - minSpan/2; hi = c + minSpan/2; }
      const pad = .12 * (hi - lo); return [lo - pad, hi + pad];
    }

    function drawBode() {
      const canvas = $("bodeCanvas"), { ctx, w, h } = setupCanvas(canvas);
      ctx.clearRect(0, 0, w, h);
      const freq = state.computed.freq, mag = state.computed.magDb, ph = state.computed.phaseDeg;
      const [m0, m1] = paddedRange(mag, 30), [p0, p1] = paddedRange(ph, 60);
      const x0 = Math.log10(freq[0]), x1 = Math.log10(freq[freq.length-1]);
      const top = { l: 58, r: w-18, t: 16, b: h/2-20 }, bot = { l: 58, r: w-18, t: h/2+16, b: h-38 };
      const trM = drawLogPlotBase(ctx, top, x0, x1, m0, m1, "幅值 / dB");
      const trP = drawLogPlotBase(ctx, bot, x0, x1, p0, p1, "相位 / °");
      const trace = (values, tr, color) => {
        ctx.save(); ctx.strokeStyle=color; ctx.lineWidth=1.8; ctx.beginPath();
        values.forEach((v,i)=>{ const x=tr.sx(freq[i]), y=tr.sy(v); if(i===0)ctx.moveTo(x,y); else ctx.lineTo(x,y); }); ctx.stroke(); ctx.restore();
      };
      trace(mag,trM,"#116a6c"); trace(ph,trP,"#b86f1d");
      ctx.save(); ctx.setLineDash([5,5]); ctx.strokeStyle="rgba(255,255,255,.36)";
      if(m0<=0&&m1>=0){ctx.beginPath();ctx.moveTo(top.l,trM.sy(0));ctx.lineTo(top.r,trM.sy(0));ctx.stroke();}
      if(p0<=-180&&p1>=-180){ctx.beginPath();ctx.moveTo(bot.l,trP.sy(-180));ctx.lineTo(bot.r,trP.sy(-180));ctx.stroke();}
      ctx.restore();
      ctx.fillStyle="#17212b";ctx.textAlign="center";ctx.font='12px "Microsoft YaHei", "Segoe UI", Arial, sans-serif';ctx.fillText("角频率 ω / rad·s⁻¹",(bot.l+bot.r)/2,h-4);
    }

    function drawTimePlot(canvasId, data, type) {
      const canvas = $(canvasId), { ctx, w, h } = setupCanvas(canvas);
      ctx.clearRect(0,0,w,h);
      if (!data || data.error || !data.t.length) {
        ctx.fillStyle="#5f6d7a";ctx.textAlign="center";ctx.font='13px "Microsoft YaHei", "Segoe UI", Arial, sans-serif';ctx.fillText(data?.error || "无法生成响应",w/2,h/2);return;
      }
      const arrays = type === "ramp" ? [data.y, data.u] : [data.y, Array(data.y.length).fill(1)];
      let vals = arrays.flat().filter(Number.isFinite);
      let [yMin,yMax]=paddedRange(vals,1);
      if (data.diverged) { yMin = Math.max(yMin,-1e4); yMax=Math.min(yMax,1e4); }
      const box={l:52,r:w-18,t:18,b:h-42,canvasH:h};
      const tr=drawCartesianBase(ctx,box,0,data.t[data.t.length-1],yMin,yMax,{x:"时间 t / s",y:"幅值"});
      const draw=(arr,color,dash=[])=>{ctx.save();ctx.strokeStyle=color;ctx.lineWidth=1.8;ctx.setLineDash(dash);ctx.beginPath();arr.forEach((v,i)=>{const x=tr.sx(data.t[i]),y=tr.sy(v);if(i===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);});ctx.stroke();ctx.restore();};
      draw(data.y,"#116a6c"); draw(arrays[1],"#b86f1d",[6,5]);
      if(data.diverged){ctx.fillStyle="#ffb7c4";ctx.font='11px "Microsoft YaHei", "Segoe UI", Arial, sans-serif';ctx.fillText("响应发散，已截断",box.l+8,box.t+15);}
    }

    function renderAll() {
      state.renderPending = false;
      recompute();
      drawPZ(); drawNyquist(); drawBode(); drawTimePlot("stepCanvas", state.computed.step, "step"); drawTimePlot("rampCanvas", state.computed.ramp, "ramp");
    }
    function scheduleRender() { if (!state.renderPending) { state.renderPending = true; requestAnimationFrame(renderAll); } }

    function syncTopInputs() {
      $("gainInput").value = state.gain;
      $("feedbackToggle").checked = state.feedback;
      $("autoTimeToggle").checked = state.autoTime;
      $("timeMaxInput").value = state.timeMax;
      $("freqMinInput").value = state.freqMinExp;
      $("freqMaxInput").value = state.freqMaxExp;
    }

    function addFactor(role, type) {
      const span = Math.max(1, state.pzBounds.xmax - state.pzBounds.xmin);
      state.factors.push({ id: uid(), role, type, re: -Math.max(.5, span*.15), im: type === "pair" ? Math.max(.8, span*.12) : 0 });
      renderFactorList(); scheduleRender();
    }

    function bindControls() {
      $("gainInput").addEventListener("input", e => { state.gain = clamp(Number(e.target.value) || 0, -1e6, 1e6); scheduleRender(); });
      $("timeMaxInput").addEventListener("input", e => { state.timeMax = clamp(Number(e.target.value) || 20, .05, 1000); if(!state.autoTime)scheduleRender(); });
      $("freqMinInput").addEventListener("input", e => { state.freqMinExp = clamp(Number(e.target.value) || -2, -6, 5); scheduleRender(); });
      $("freqMaxInput").addEventListener("input", e => { state.freqMaxExp = clamp(Number(e.target.value) || 3, -5, 6); scheduleRender(); });
      $("feedbackToggle").addEventListener("change", e => { state.feedback = e.target.checked; scheduleRender(); });
      $("autoTimeToggle").addEventListener("change", e => { state.autoTime = e.target.checked; scheduleRender(); });
      document.querySelectorAll("[data-add]").forEach(b => b.addEventListener("click", () => { const [role,type] = b.dataset.add.split("-"); addFactor(role,type); }));
      $("factorList").addEventListener("input", e => {
        const id=e.target.dataset.factor,key=e.target.dataset.key;if(!id||!key)return;const f=state.factors.find(x=>x.id===id);if(!f)return;
        let v=Number(e.target.value);if(!Number.isFinite(v))return;if(key==="im")v=Math.max(.001,Math.abs(v));f[key]=clamp(v,-1e4,1e4);scheduleRender();
      });
      $("factorList").addEventListener("click", e => { const id=e.target.dataset.remove;if(!id)return;state.factors=state.factors.filter(f=>f.id!==id);renderFactorList();scheduleRender(); });
      $("fitViewBtn").addEventListener("click",()=>{fitPZBounds();scheduleRender();});
      $("clearBtn").addEventListener("click",()=>{state.factors=[];renderFactorList();fitPZBounds();scheduleRender();});
      $("resetBtn").addEventListener("click",()=>{
        state.gain=10;state.feedback=true;state.autoTime=true;state.timeMax=20;state.freqMinExp=-2;state.freqMaxExp=3;
        state.factors=[{id:uid(),role:"pole",type:"real",re:0,im:0},{id:uid(),role:"pole",type:"real",re:-2,im:0},{id:uid(),role:"pole",type:"real",re:-5,im:0}];
        fitPZBounds();syncTopInputs();renderFactorList();scheduleRender();
      });
      window.addEventListener("resize", scheduleRender);
    }

    function bindPZInteraction() {
      const canvas=$("pzCanvas");
      const pointer=(e)=>{const r=canvas.getBoundingClientRect();return{x:e.clientX-r.left,y:e.clientY-r.top};};
      canvas.addEventListener("pointerdown",e=>{
        const p=pointer(e);let best=null,bd=18;
        for(const m of canvas._markers||[]){const d=Math.hypot(p.x-m.x,p.y-m.y);if(d<bd){bd=d;best=m;}}
        if(best){state.drag=best;state.selected={id:best.id,sign:best.sign};canvas.setPointerCapture(e.pointerId);drawPZ();}
      });
      canvas.addEventListener("pointermove",e=>{
        const p=pointer(e);
        if(state.drag&&canvas._transform){
          const {box,bounds}=canvas._transform;
          const re=bounds.xmin+(p.x-box.l)/(box.r-box.l)*(bounds.xmax-bounds.xmin);
          const im=bounds.ymax-(p.y-box.t)/(box.b-box.t)*(bounds.ymax-bounds.ymin);
          const f=state.factors.find(x=>x.id===state.drag.id);if(f){f.re=clamp(re,-1e4,1e4);if(f.type==="pair")f.im=clamp(Math.abs(im),.001,1e4);else f.im=0;renderFactorList();scheduleRender();}
        } else {
          let best=null,bd=12;for(const m of canvas._markers||[]){const d=Math.hypot(p.x-m.x,p.y-m.y);if(d<bd){bd=d;best=m;}}
          const tip=$("tooltip");if(best){tip.style.display="block";tip.style.left=`${e.clientX+12}px`;tip.style.top=`${e.clientY+12}px`;tip.textContent=`${best.role==="pole"?"极点":"零点"}: ${fmt(best.re,3)} ${best.im>=0?"+":"−"} j${fmt(Math.abs(best.im),3)}`;canvas.style.cursor="grab";}else{tip.style.display="none";canvas.style.cursor="crosshair";}
        }
      });
      const end=e=>{if(state.drag){state.drag=null;try{canvas.releasePointerCapture(e.pointerId);}catch{}scheduleRender();}};
      canvas.addEventListener("pointerup",end);canvas.addEventListener("pointercancel",end);canvas.addEventListener("pointerleave",()=>{if(!state.drag)$("tooltip").style.display="none";});
    }

    bindControls(); bindPZInteraction(); fitPZBounds(); renderFactorList(); syncTopInputs(); scheduleRender();
