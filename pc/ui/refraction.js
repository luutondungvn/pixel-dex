/* ============================================================================
   Liquid Glass refraction (lensing) for Pixel DeX (WebView2 / Chromium)
   Adapted from Apple Liquid Glass HIG token & SVG displacement refraction kit.
   Active ONLY when html[data-design="liquid-glass"] and reduced-transparency
   is off; cleanly removes filters when switching to Material You.
   ========================================================================== */

(function () {
  'use strict';

  var SVG_NS = 'http://www.w3.org/2000/svg';
  var count = 0;
  var defs = null;
  var observed = new WeakMap();

  function isGlassTheme() {
    return document.documentElement.getAttribute('data-design') === 'liquid-glass';
  }

  function reducedTransparency() {
    return (
      window.matchMedia('(prefers-reduced-transparency: reduce)').matches ||
      document.documentElement.hasAttribute('data-rt')
    );
  }

  function supported() {
    if (!isGlassTheme() || reducedTransparency()) return false;
    var ua = navigator.userAgent || '';
    var isChromium = /Chrome\/\d+|Edg\/\d+/.test(ua) && !/Firefox/.test(ua);
    if (!isChromium) return false;
    return !!(window.CSS && CSS.supports('backdrop-filter', 'url(#a)'));
  }

  function ensureDefs() {
    if (defs) return defs;
    var svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('width', '0');
    svg.setAttribute('height', '0');
    svg.style.cssText = 'position:absolute;width:0;height:0;overflow:hidden;pointer-events:none';
    defs = document.createElementNS(SVG_NS, 'defs');
    svg.appendChild(defs);
    document.body.appendChild(svg);
    return defs;
  }

  function roundedRectField(x, y, hw, hh, r) {
    var ax = Math.abs(x), ay = Math.abs(y);
    var qx = ax - (hw - r), qy = ay - (hh - r);
    var sx = x < 0 ? -1 : 1, sy = y < 0 ? -1 : 1;
    var dist, nx, ny;
    if (qx > 0 && qy > 0) {
      var len = Math.sqrt(qx * qx + qy * qy) || 1;
      dist = len - r;
      nx = (qx / len) * sx;
      ny = (qy / len) * sy;
    } else if (qx > qy) {
      dist = qx - r; nx = sx; ny = 0;
    } else {
      dist = qy - r; nx = 0; ny = sy;
    }
    return { d: dist, nx: nx, ny: ny };
  }

  function buildMap(w, h, radius, bezel) {
    // Downscale smooth bezel displacement map (max 160px) -> 16x faster, identical visual bend
    var scaleRatio = Math.min(1, 160 / Math.max(w, h));
    var mw = Math.max(16, Math.round(w * scaleRatio));
    var mh = Math.max(16, Math.round(h * scaleRatio));
    var mr = radius * scaleRatio;
    var mb = bezel * scaleRatio;

    var canvas = document.createElement('canvas');
    canvas.width = mw;
    canvas.height = mh;
    var ctx = canvas.getContext('2d');
    var img = ctx.createImageData(mw, mh);
    var data = img.data;
    var hw = mw / 2, hh = mh / 2;
    for (var py = 0; py < mh; py++) {
      for (var px = 0; px < mw; px++) {
        var x = px + 0.5 - hw, y = py + 0.5 - hh;
        var f = roundedRectField(x, y, hw, hh, mr);
        var inside = -f.d;
        var vx = 0, vy = 0;
        if (inside < mb && inside > -1) {
          var t = 1 - Math.max(0, inside) / mb;
          var m = Math.pow(t * t * (3 - 2 * t), 1.6);
          vx = -f.nx * m;
          vy = -f.ny * m;
        }
        var i = (py * mw + px) * 4;
        data[i] = Math.round(128 + Math.max(-1, Math.min(1, vx)) * 127);
        data[i + 1] = Math.round(128 + Math.max(-1, Math.min(1, vy)) * 127);
        data[i + 2] = 128;
        data[i + 3] = 255;
      }
    }
    ctx.putImageData(img, 0, 0);
    return canvas.toDataURL('image/png');
  }

  function readNum(el, attr, fallback) {
    var v = parseFloat(el.getAttribute(attr));
    return isFinite(v) ? v : fallback;
  }

  function apply(el) {
    var rect = el.getBoundingClientRect();
    var w = Math.round(rect.width), h = Math.round(rect.height);
    if (w < 12 || h < 12) return;

    var cs = getComputedStyle(el);
    var radius = Math.min(parseFloat(cs.borderTopLeftRadius) || 0, w / 2, h / 2);
    var strength = Math.max(0, Math.min(2, readNum(el, 'data-refract', 0.85)));
    var bezel = Math.min(
      readNum(el, 'data-refract-bezel', Math.max(8, Math.min(18, radius * 0.5 || 12))),
      Math.min(w, h) * 0.3
    );
    var blur = readNum(el, 'data-refract-blur', 14);
    var dispersion = Math.max(0, Math.min(0.15, readNum(el, 'data-refract-dispersion', 0)));
    var scale = Math.round(bezel * 1.1 * strength);

    var key = [w, h, radius, bezel, scale, blur, dispersion].join('|');
    var state = observed.get(el);
    if (state && state.key === key) return;

    var id = state ? state.id : 'lg-refract-' + (++count);
    var old = document.getElementById(id);
    if (old) old.remove();

    var filter = document.createElementNS(SVG_NS, 'filter');
    filter.setAttribute('id', id);
    filter.setAttribute('x', '0');
    filter.setAttribute('y', '0');
    filter.setAttribute('width', String(w));
    filter.setAttribute('height', String(h));
    filter.setAttribute('filterUnits', 'userSpaceOnUse');
    filter.setAttribute('color-interpolation-filters', 'sRGB');

    function node(tag, attrs) {
      var n = document.createElementNS(SVG_NS, tag);
      Object.keys(attrs).forEach(function (k) { n.setAttribute(k, String(attrs[k])); });
      filter.appendChild(n);
      return n;
    }

    node('feImage', {
      href: buildMap(w, h, radius, bezel),
      x: 0, y: 0, width: w, height: h,
      preserveAspectRatio: 'none',
      result: 'raw'
    });
    node('feGaussianBlur', {
      in: 'raw',
      stdDeviation: Math.max(1.5, bezel * 0.25).toFixed(1),
      result: 'map'
    });

    if (dispersion > 0) {
      var channels = [
        { c: 'r', s: scale, m: '1 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0' },
        { c: 'g', s: scale * (1 - dispersion), m: '0 0 0 0 0  0 1 0 0 0  0 0 0 0 0  0 0 0 1 0' },
        { c: 'b', s: scale * (1 - 2 * dispersion), m: '0 0 0 0 0  0 0 0 0 0  0 0 1 0 0  0 0 0 1 0' }
      ];
      channels.forEach(function (ch) {
        node('feDisplacementMap', {
          in: 'SourceGraphic', in2: 'map', scale: ch.s.toFixed(2),
          xChannelSelector: 'R', yChannelSelector: 'G', result: 'd' + ch.c
        });
        node('feColorMatrix', { in: 'd' + ch.c, type: 'matrix', values: ch.m, result: ch.c });
      });
      node('feComposite', { in: 'r', in2: 'g', operator: 'arithmetic', k1: 0, k2: 1, k3: 1, k4: 0, result: 'rg' });
      node('feComposite', { in: 'rg', in2: 'b', operator: 'arithmetic', k1: 0, k2: 1, k3: 1, k4: 0 });
    } else {
      node('feDisplacementMap', {
        in: 'SourceGraphic', in2: 'map', scale: scale,
        xChannelSelector: 'R', yChannelSelector: 'G'
      });
    }

    ensureDefs().appendChild(filter);
    var value = 'url(#' + id + ') blur(' + blur + 'px) saturate(175%)';
    el.style.setProperty('backdrop-filter', value);
    el.style.setProperty('-webkit-backdrop-filter', value);
    el.classList.add('is-refracting');
    observed.set(el, { key: key, id: id });
  }

  function remove(el) {
    var state = observed.get(el);
    if (!state) return;
    var f = document.getElementById(state.id);
    if (f) f.remove();
    el.style.removeProperty('backdrop-filter');
    el.style.removeProperty('-webkit-backdrop-filter');
    el.classList.remove('is-refracting');
    observed.delete(el);
  }

  var ro = typeof ResizeObserver === 'function'
    ? new ResizeObserver(function (entries) {
        if (!supported()) return;
        entries.forEach(function (e) { apply(e.target); });
      })
    : null;

  function refresh() {
    var ok = supported();
    var els = document.querySelectorAll('[data-refract]');
    els.forEach(function (el) {
      if (ok) {
        apply(el);
        if (ro) ro.observe(el);
      } else {
        remove(el);
        if (ro) ro.unobserve(el);
      }
    });
    document.documentElement.classList.toggle('refraction-on', ok);
  }

  window.LiquidGlassRefraction = { refresh: refresh, supported: supported };

  function start() {
    refresh();
    var mq = window.matchMedia('(prefers-reduced-transparency: reduce)');
    if (mq.addEventListener) mq.addEventListener('change', refresh);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
