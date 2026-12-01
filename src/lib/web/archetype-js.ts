/**
 * Runtime modules for the archetypes that have a signature interaction. Each string is appended to js/main.js inside its own
 * strict-mode wrapper, after the shared runtime. Every module:
 *   - does nothing under prefers-reduced-motion (the WebGL field draws ONE static frame instead),
 *   - only animates transform / opacity (or draws to a canvas) and never forces layout in a loop,
 *   - pauses when off-screen or when the tab is hidden, and
 *   - fails silent: a missing API or a thrown error leaves the plain CSS site intact.
 */

const KINETIC = `/* kinetic: scroll velocity skews the mega headline and the marquee */
var reduceK = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
var skewEls = Array.prototype.slice.call(document.querySelectorAll(".marquee, .hero__title"));
if (!reduceK && skewEls.length) {
  var lastY = window.scrollY || 0, skew = 0, rafK = 0;
  var stepK = function () {
    var y = window.scrollY || 0, v = y - lastY; lastY = y;
    var target = Math.max(-6, Math.min(6, v * 0.12));
    skew += (target - skew) * 0.14;
    var s = skew.toFixed(2) + "deg";
    skewEls.forEach(function (el) { el.style.setProperty("--skew", s); });
    rafK = (Math.abs(skew) > 0.02 || Math.abs(target) > 0.02) ? window.requestAnimationFrame(stepK) : 0;
  };
  window.addEventListener("scroll", function () { if (!rafK) rafK = window.requestAnimationFrame(stepK); }, { passive: true });
}`;

const STAGE = `/* stage: the hero tilts toward the pointer and the spotlight follows it */
var heroS = document.querySelector(".hero");
var okS = !!(window.matchMedia && window.matchMedia("(pointer: fine)").matches && !window.matchMedia("(prefers-reduced-motion: reduce)").matches);
if (heroS && okS) {
  var gx = 0, gy = 0, cx = 0, cy = 0, rafS = 0;
  var loopS = function () {
    cx += (gx - cx) * 0.08; cy += (gy - cy) * 0.08;
    heroS.style.setProperty("--stage-rx", (-cy * 7).toFixed(2) + "deg");
    heroS.style.setProperty("--stage-ry", (cx * 11).toFixed(2) + "deg");
    heroS.style.setProperty("--stage-px", (cx * 36).toFixed(1) + "px");
    rafS = (Math.abs(gx - cx) > 0.002 || Math.abs(gy - cy) > 0.002) ? window.requestAnimationFrame(loopS) : 0;
  };
  heroS.addEventListener("pointermove", function (e) {
    var r = heroS.getBoundingClientRect();
    gx = ((e.clientX - r.left) / r.width - 0.5) * 2; gy = ((e.clientY - r.top) / r.height - 0.5) * 2;
    if (!rafS) rafS = window.requestAnimationFrame(loopS);
  }, { passive: true });
  heroS.addEventListener("pointerleave", function () { gx = 0; gy = 0; if (!rafS) rafS = window.requestAnimationFrame(loopS); });
}`;

const STORY = `/* story: a progress rail that fills as the chapters go by */
var rootT = document.documentElement, tickT = false;
var updT = function () {
  tickT = false;
  var h = rootT.scrollHeight - window.innerHeight;
  rootT.style.setProperty("--sp", h > 0 ? Math.min(1, (window.scrollY || 0) / h).toFixed(4) : "0");
};
window.addEventListener("scroll", function () { if (!tickT) { tickT = true; window.requestAnimationFrame(updT); } }, { passive: true });
updT();`;

const SWISS = `/* swiss: press G to show or hide the 12-column grid the layout hangs on */
document.addEventListener("keydown", function (e) {
  if (e.key !== "g" || e.metaKey || e.ctrlKey || e.altKey) return;
  var t = e.target;
  if (t && /^(input|textarea|select)$/i.test(t.tagName || "")) return;
  document.documentElement.classList.toggle("show-grid");
});`;

const WEBGL = `/* webgl: a domain-warped noise field drawn by a fragment shader behind the hero, tinted from the site's own colours */
var heroG = document.querySelector(".hero");
if (heroG && window.WebGLRenderingContext) {
  var reduceG = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  var cv = document.createElement("canvas");
  cv.className = "x-gl"; cv.setAttribute("aria-hidden", "true");
  var gl = null;
  try { gl = cv.getContext("webgl", { antialias: false, alpha: false, powerPreference: "low-power" }); } catch (err) { gl = null; }
  if (gl) {
    var VS = "attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}";
    var FS = "precision mediump float;uniform vec2 r;uniform float t;uniform vec2 m;uniform vec3 c0;uniform vec3 c1;uniform vec3 c2;" +
      "float h(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}" +
      "float n(vec2 p){vec2 i=floor(p);vec2 f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1.,0.)),f.x),mix(h(i+vec2(0.,1.)),h(i+vec2(1.,1.)),f.x),f.y);}" +
      "float fbm(vec2 p){float v=0.;float a=.5;for(int i=0;i<4;i++){v+=a*n(p);p*=2.02;a*=.5;}return v;}" +
      "void main(){vec2 uv=gl_FragCoord.xy/r;vec2 p=(uv-.5)*vec2(r.x/r.y,1.)*2.2+(m-.5)*.5;float s=t*.06;" +
      "vec2 q=vec2(fbm(p+s),fbm(p+vec2(5.2,1.3)-s));float f=fbm(p+2.*q+s);" +
      "vec3 col=mix(c0,mix(c1,c2,smoothstep(.2,.8,f)),.5*smoothstep(.15,.85,f+.2*q.x));gl_FragColor=vec4(col,1.);}";
    var compile = function (type, src) {
      var s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
      return gl.getShaderParameter(s, gl.COMPILE_STATUS) ? s : null;
    };
    var vsh = compile(gl.VERTEX_SHADER, VS), fsh = compile(gl.FRAGMENT_SHADER, FS), prog = gl.createProgram();
    if (vsh && fsh) { gl.attachShader(prog, vsh); gl.attachShader(prog, fsh); gl.linkProgram(prog); }
    if (vsh && fsh && gl.getProgramParameter(prog, gl.LINK_STATUS)) {
      gl.useProgram(prog);
      var buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
      var loc = gl.getAttribLocation(prog, "p"); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
      var U = {}; ["r", "t", "m", "c0", "c1", "c2"].forEach(function (k) { U[k] = gl.getUniformLocation(prog, k); });
      var rgb = function (v, d) {
        var s = String(v || "").trim(), m3 = /^#([0-9a-f]{3})$/i.exec(s), m6 = /^#([0-9a-f]{6})$/i.exec(s), hex = m6 ? m6[1] : (m3 ? m3[1].replace(/./g, "$&$&") : "");
        if (!hex) return d; var n = parseInt(hex, 16); return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
      };
      var colours = function () {
        var cs = window.getComputedStyle(document.documentElement);
        gl.uniform3fv(U.c0, rgb(cs.getPropertyValue("--color-bg"), [0.04, 0.04, 0.06]));
        gl.uniform3fv(U.c1, rgb(cs.getPropertyValue("--color-primary"), [0.3, 0.8, 0.7]));
        gl.uniform3fv(U.c2, rgb(cs.getPropertyValue("--color-accent"), [0.9, 0.4, 0.6]));
      };
      var W = 0, H = 0, mx = 0.5, my = 0.5, tx = 0.5, ty = 0.5, t0 = performance.now(), raf = 0, seen = true;
      var size = function () {
        var rc = heroG.getBoundingClientRect(), k = Math.min(window.devicePixelRatio || 1, 2) * 0.5;
        var w = Math.max(2, Math.round(rc.width * k)), h = Math.max(2, Math.round(rc.height * k));
        if (w !== W || h !== H) { W = w; H = h; cv.width = w; cv.height = h; gl.viewport(0, 0, w, h); gl.uniform2f(U.r, w, h); }
      };
      var frame = function (now) {
        raf = 0; size();
        mx += (tx - mx) * 0.05; my += (ty - my) * 0.05;
        gl.uniform1f(U.t, reduceG ? 6 : (now - t0) / 1000); gl.uniform2f(U.m, mx, my);
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
        if (!reduceG && seen && !document.hidden) raf = window.requestAnimationFrame(frame);
      };
      var go = function () { if (!raf && !reduceG && seen && !document.hidden) raf = window.requestAnimationFrame(frame); };
      heroG.insertBefore(cv, heroG.firstChild);
      colours(); frame(performance.now()); cv.classList.add("is-on");
      if ("IntersectionObserver" in window) new IntersectionObserver(function (es) { seen = es[0].isIntersecting; if (seen) go(); }).observe(heroG);
      document.addEventListener("visibilitychange", go);
      window.addEventListener("resize", function () { size(); if (reduceG) frame(performance.now()); }, { passive: true });
      heroG.addEventListener("pointermove", function (e) { var rc = heroG.getBoundingClientRect(); tx = (e.clientX - rc.left) / rc.width; ty = 1 - (e.clientY - rc.top) / rc.height; go(); }, { passive: true });
      if (window.MutationObserver) new MutationObserver(function () { colours(); if (reduceG) frame(performance.now()); }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
      cv.addEventListener("webglcontextlost", function (e) { e.preventDefault(); cv.classList.remove("is-on"); });
    }
  }
}`;

export const ARCHETYPE_JS: Record<string, string> = { kinetic: KINETIC, stage: STAGE, story: STORY, swiss: SWISS, webgl: WEBGL };
