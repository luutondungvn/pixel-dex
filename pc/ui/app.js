(function () {
  'use strict';

  var VIEW_TITLES = {
    desktop: 'Desktop',
    wireless: 'Wireless',
    files: 'File Transfer',
    activity: 'Activity Log'
  };

  var state = {
    cfg: {},
    connection: 'none',
    device: null,
    battery: null,
    session_running: false,
    launching: false,
    browser_dir: '/sdcard/Download/ToPC',
    browser_entries: [],
    selected_paths: new Set(),
    state_ver: 0,
    log_total: 0
  };

  var $ = function (id) { return document.getElementById(id); };

  function api() {
    return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
  }

  /* ------------------------------------------------------------------------
     Theme & Interchangeable Material You <-> Liquid Glass
     ---------------------------------------------------------------------- */
  function applyDesignTheme(design, mode, seed, persist) {
    var root = document.documentElement;
    var d = design === 'liquid_glass' || design === 'liquid-glass' ? 'liquid-glass' : 'material-you';
    var m = mode === 'light' ? 'light' : 'dark';
    var s = seed || 'blue';

    root.setAttribute('data-design', d);
    root.setAttribute('data-theme', m);
    root.setAttribute('data-seed', s);

    $('btnDesignM3').setAttribute('aria-selected', String(d === 'material-you'));
    $('btnDesignGlass').setAttribute('aria-selected', String(d === 'liquid-glass'));
    $('modeLabel').textContent = m === 'dark' ? 'Dark' : 'Light';

    document.querySelectorAll('.seed-dot').forEach(function (dot) {
      dot.setAttribute('aria-pressed', String(dot.getAttribute('data-seed') === s));
    });

    if (window.LiquidGlassRefraction) {
      requestAnimationFrame(function () {
        window.LiquidGlassRefraction.refresh();
      });
    }

    if (persist && api()) {
      api().set_ui_theme(d === 'liquid-glass' ? 'liquid_glass' : 'material_you', m, s);
    }
  }

  /* ------------------------------------------------------------------------
     Navigation
     ---------------------------------------------------------------------- */
  function switchView(viewId) {
    document.querySelectorAll('.nav-item').forEach(function (btn) {
      var active = btn.getAttribute('data-view') === viewId;
      if (active) btn.setAttribute('aria-current', 'page');
      else btn.removeAttribute('aria-current');
    });
    document.querySelectorAll('.view').forEach(function (sec) {
      sec.classList.toggle('active', sec.id === 'view-' + viewId);
    });
    $('pageTitle').textContent = VIEW_TITLES[viewId] || 'Pixel DeX';

    if (viewId === 'files' && api() && state.browser_entries.length === 0) {
      refreshBrowser();
    }
    if (viewId === 'wireless' && api() && !$('pair-addr').value.trim()) {
      detectPairHint();
    }
    if (window.LiquidGlassRefraction) {
      requestAnimationFrame(function () { window.LiquidGlassRefraction.refresh(); });
    }
  }

  /* ------------------------------------------------------------------------
     State Rendering (called by Python backend push or initial load)
     ---------------------------------------------------------------------- */
  function renderState(s) {
    if (!s) return;
    state.connection = s.connection || 'none';
    state.device = s.device || null;
    state.battery = s.battery || null;
    state.session_running = !!s.session_running;
    state.launching = !!s.launching;

    if (s.cfg) {
      state.cfg = s.cfg;
      hydrateConfig(s.cfg);
    }

    var pill = $('statusPill');
    var statusText = $('statusText');
    var heroSub = $('heroSubtitle');

    if (state.session_running) {
      pill.setAttribute('data-state', 'running');
      statusText.textContent = 'DeX Running';
      heroSub.textContent = state.device
        ? 'Streaming live from ' + state.device.serial
        : 'Virtual desktop active.';
    } else if (state.connection === 'hotspot') {
      pill.setAttribute('data-state', 'hotspot');
      statusText.textContent = 'Hotspot Connected';
      heroSub.textContent = 'Ready wirelessly over Windows Mobile Hotspot (' + (state.device ? state.device.serial : '') + ').';
    } else if (state.connection === 'wifi') {
      pill.setAttribute('data-state', 'wifi');
      statusText.textContent = 'Wi-Fi Connected';
      heroSub.textContent = 'Ready wirelessly over local Wi-Fi (' + (state.device ? state.device.serial : '') + ').';
    } else if (state.connection === 'usb') {
      pill.setAttribute('data-state', 'usb');
      statusText.textContent = 'USB Connected';
      heroSub.textContent = 'Ready over USB (' + (state.device ? state.device.serial : '') + ').';
    } else {
      pill.setAttribute('data-state', 'waiting');
      statusText.textContent = 'Waiting for Pixel 6...';
      heroSub.textContent = 'Connect over USB, Windows Mobile Hotspot, or same Wi-Fi.';
    }

    var batPill = $('batteryPill');
    if (state.battery && state.battery.level != null) {
      batPill.textContent = (state.battery.charging ? 'Charging ' : '') + state.battery.level + '%';
    } else {
      batPill.textContent = '--';
    }

    var btnLaunch = $('btnLaunch');
    if (state.session_running) {
      btnLaunch.textContent = 'Stop Pixel DeX';
      btnLaunch.classList.remove('btn-primary');
      btnLaunch.classList.add('btn-danger');
      $('btnApplyRestart').disabled = false;
    } else {
      btnLaunch.textContent = state.launching ? 'Starting...' : 'Launch Pixel DeX';
      btnLaunch.classList.remove('btn-danger');
      btnLaunch.classList.add('btn-primary');
      $('btnApplyRestart').disabled = true;
    }
    btnLaunch.disabled = state.launching;

    if (typeof s.transfer_status === 'string') {
      $('transferStatus').textContent = s.transfer_status;
    }
    if (typeof s.browser_status === 'string' && s.browser_status) {
      $('browserStatus').textContent = s.browser_status;
    }
    if (typeof s.wifi_banner === 'string' && s.wifi_banner) {
      setWifiBanner(s.wifi_banner, s.wifi_banner_kind || '');
    }
  }

  function hydrateConfig(cfg) {
    document.querySelectorAll('[data-cfg]').forEach(function (el) {
      var key = el.getAttribute('data-cfg');
      if (!(key in cfg)) return;
      if (el.type === 'checkbox') {
        el.checked = !!cfg[key];
      } else {
        el.value = String(cfg[key]);
      }
    });
    if (document.activeElement !== $('cfg-wifi-ip') && cfg.wifi_ip != null) {
      $('cfg-wifi-ip').value = String(cfg.wifi_ip);
    }
    if (document.activeElement !== $('cfg-wifi-port') && cfg.wifi_port != null) {
      $('cfg-wifi-port').value = String(cfg.wifi_port);
    }
    applyDesignTheme(cfg.ui_theme || 'material_you', cfg.ui_mode || 'dark', cfg.accent_seed || 'blue', false);
  }

  function setWifiBanner(text, kind) {
    var el = $('wifiBanner');
    el.textContent = text;
    el.className = 'inline-banner' + (kind ? ' ' + kind : '');
  }

  function appendLog(line) {
    var box = $('logBox');
    box.textContent += (box.textContent ? '\n' : '') + line;
    box.scrollTop = box.scrollHeight;
  }

  function setLogs(lines) {
    var box = $('logBox');
    box.textContent = (lines || []).join('\n');
    box.scrollTop = box.scrollHeight;
  }

  /* ------------------------------------------------------------------------
     File Browser
     ---------------------------------------------------------------------- */
  function renderBrowser(dir, entries, statusMsg) {
    state.browser_dir = dir;
    state.browser_entries = entries || [];
    state.selected_paths.clear();
    $('browserPath').textContent = dir;
    var list = $('fileList');
    list.innerHTML = '';

    if (state.browser_entries.length === 0) {
      var empty = document.createElement('div');
      empty.style.padding = '16px';
      empty.style.color = 'var(--on-surface-variant)';
      empty.textContent = statusMsg || 'Empty folder.';
      list.appendChild(empty);
    } else {
      state.browser_entries.forEach(function (entry) {
        var row = document.createElement('div');
        row.className = 'file-row';
        row.setAttribute('role', 'option');
        row.setAttribute('tabindex', '0');
        row.textContent = (entry.is_dir ? '[DIR]  ' : '       ') + entry.name;
        row.addEventListener('click', function (ev) {
          if (!ev.ctrlKey && !ev.metaKey) {
            state.selected_paths.clear();
            list.querySelectorAll('.file-row.selected').forEach(function (n) {
              n.classList.remove('selected');
            });
          }
          if (state.selected_paths.has(entry.path)) {
            state.selected_paths.delete(entry.path);
            row.classList.remove('selected');
          } else {
            state.selected_paths.add(entry.path);
            row.classList.add('selected');
          }
        });
        row.addEventListener('dblclick', function () {
          if (entry.is_dir) {
            gotoDir(entry.path);
          } else if (api()) {
            $('browserStatus').textContent = 'Pulling ' + entry.name + '...';
            api().pull_paths([entry.path]);
          }
        });
        list.appendChild(row);
      });
    }
    $('browserStatus').textContent = statusMsg || (state.browser_entries.length + ' item(s)');
  }

  function gotoDir(dir) {
    if (!api()) return;
    $('browserStatus').textContent = 'Loading...';
    api().list_remote_dir(dir).then(function (res) {
      if (res) renderBrowser(res.dir, res.entries, res.status);
    });
  }

  function refreshBrowser() {
    gotoDir(state.browser_dir);
  }

  function detectPairHint() {
    if (!api()) return;
    $('pairStatus').textContent = 'Checking mDNS and Windows Hotspot...';
    api().get_pair_hint().then(function (res) {
      if (!res) return;
      if (res.suggested && !$('pair-addr').value.trim()) {
        $('pair-addr').value = res.suggested;
      }
      $('pairStatus').textContent = res.note || '';
    });
  }

  /* ------------------------------------------------------------------------
     DOM Event Wiring
     ---------------------------------------------------------------------- */
  function bindEvents() {
    // Navigation
    document.querySelectorAll('.nav-item').forEach(function (btn) {
      btn.addEventListener('click', function () {
        switchView(btn.getAttribute('data-view'));
      });
    });

    // Interchangeable Theme Controls
    document.querySelectorAll('[data-set-design]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var root = document.documentElement;
        applyDesignTheme(
          btn.getAttribute('data-set-design'),
          root.getAttribute('data-theme'),
          root.getAttribute('data-seed'),
          true
        );
      });
    });

    $('btnModeToggle').addEventListener('click', function () {
      var root = document.documentElement;
      var next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      applyDesignTheme(root.getAttribute('data-design'), next, root.getAttribute('data-seed'), true);
    });

    document.querySelectorAll('.seed-dot').forEach(function (dot) {
      dot.addEventListener('click', function () {
        var root = document.documentElement;
        applyDesignTheme(
          'material-you',
          root.getAttribute('data-theme'),
          dot.getAttribute('data-seed'),
          true
        );
      });
    });

    // Config selects & checkboxes
    document.querySelectorAll('[data-cfg]').forEach(function (el) {
      el.addEventListener('change', function () {
        if (!api()) return;
        var key = el.getAttribute('data-cfg');
        var val = el.type === 'checkbox' ? !!el.checked : el.value;
        if (el.getAttribute('data-type') === 'int') val = parseInt(val, 10);
        var patch = {};
        patch[key] = val;
        api().update_config(patch);
      });
    });

    // Hero buttons
    $('btnLaunch').addEventListener('click', function () {
      if (api()) api().toggle_session();
    });
    $('btnApplyRestart').addEventListener('click', function () {
      if (api()) api().apply_restart();
    });
    $('btnScreenshot').addEventListener('click', function () {
      if (api()) api().take_screenshot();
    });

    // Wireless actions
    function saveWifiInputs() {
      if (!api()) return;
      return api().save_wifi_target($('cfg-wifi-ip').value, $('cfg-wifi-port').value);
    }

    $('btnSaveWifi').addEventListener('click', function () {
      var p = saveWifiInputs();
      if (p) p.then(function () { setWifiBanner('Saved wireless target.', 'ok'); });
    });

    $('btnConnectWifi').addEventListener('click', function () {
      setWifiBanner('Scanning Windows Hotspot, mDNS, and local Wi-Fi...', '');
      var p = saveWifiInputs();
      if (p) p.then(function () { api().connect_wifi(); });
    });

    $('btnEnableWifi').addEventListener('click', function () {
      setWifiBanner('Enabling Wi-Fi ADB over USB...', '');
      if (api()) api().enable_wifi_from_usb();
    });

    $('btnPairDetect').addEventListener('click', detectPairHint);

    $('btnPairSubmit').addEventListener('click', function () {
      if (!api()) return;
      var addr = $('pair-addr').value.trim();
      var code = $('pair-code').value.trim();
      if (!addr.includes(':') || !code) {
        $('pairStatus').textContent = 'Enter IP:Port (e.g. 192.168.137.106:37123) and 6-digit code.';
        return;
      }
      $('pairStatus').textContent = 'Pairing with ' + addr + '...';
      api().pair_wifi(addr, code).then(function (res) {
        if (res) {
          $('pairStatus').textContent = res.message || '';
          if (res.ok) $('pair-code').value = '';
        }
      });
    });

    // Files
    $('btnSendFiles').addEventListener('click', function () { if (api()) api().pick_and_send_files(); });
    $('btnSendFolder').addEventListener('click', function () { if (api()) api().pick_and_send_folder(); });
    $('btnOpenTransfers').addEventListener('click', function () { if (api()) api().open_transfers_folder(); });
    $('btnBrowserRefresh').addEventListener('click', refreshBrowser);
    $('btnBrowserPull').addEventListener('click', function () {
      if (!api()) return;
      var paths = Array.from(state.selected_paths);
      if (!paths.length) {
        $('browserStatus').textContent = 'Select one or more items first.';
        return;
      }
      $('browserStatus').textContent = 'Pulling ' + paths.length + ' item(s)...';
      api().pull_paths(paths);
    });
    document.querySelectorAll('[data-dir]').forEach(function (chip) {
      chip.addEventListener('click', function () {
        gotoDir(chip.getAttribute('data-dir'));
      });
    });

    // Drop zone visual highlight (actual local paths come via pywebview DOMEventHandler)
    var dz = $('dropZone');
    ['dragenter', 'dragover'].forEach(function (evName) {
      dz.addEventListener(evName, function (e) { e.preventDefault(); dz.classList.add('drag-over'); });
    });
    ['dragleave', 'drop'].forEach(function (evName) {
      dz.addEventListener(evName, function (e) { e.preventDefault(); dz.classList.remove('drag-over'); });
    });

    // Activity Log
    $('btnClearLog').addEventListener('click', function () {
      $('logBox').textContent = '';
      if (api()) api().clear_logs();
    });
    $('btnCopyLog').addEventListener('click', function () {
      if (navigator.clipboard) navigator.clipboard.writeText($('logBox').textContent || '');
    });
  }

  /* ------------------------------------------------------------------------
     Global callbacks invoked from Python backend
     ---------------------------------------------------------------------- */
  window.__pixelDex = {
    updateState: renderState,
    appendLog: appendLog,
    setLogs: setLogs,
    setBrowserStatus: function (msg) { $('browserStatus').textContent = msg; }
  };

  var polling = false;
  function pollUpdates() {
    if (polling || !api() || document.hidden) return;
    polling = true;
    api().poll_updates(state.state_ver, state.log_total).then(function (delta) {
      if (!delta) return;
      state.state_ver = delta.state_ver || state.state_ver;
      state.log_total = typeof delta.log_total === 'number' ? delta.log_total : state.log_total;
      if (delta.state) renderState(delta.state);
      if (delta.reset_logs) setLogs(delta.new_logs || []);
      else if (delta.new_logs && delta.new_logs.length) {
        delta.new_logs.forEach(appendLog);
      }
    }).catch(function () {}).finally(function () {
      polling = false;
    });
  }
  function startPolling() {
    setInterval(pollUpdates, 500);
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden) pollUpdates();
    });
  }

  function boot() {
    bindEvents();
    function initApi() {
      if (!api()) return;
      api().get_initial_state().then(function (data) {
        if (!data) return;
        state.state_ver = data.state_ver || 0;
        state.log_total = data.log_total || 0;
        renderState(data);
        setLogs(data.logs || []);
        startPolling();
      });
    }
    if (api()) initApi();
    else window.addEventListener('pywebviewready', initApi);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
