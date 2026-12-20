/* DealScope dashboard. Plain script (no modules, no build step).
 * All API data is written with createElement/textContent only: no HTML-string sinks. */
(function () {
  'use strict';

  function getCookie(name) {
    const cookies = document.cookie ? document.cookie.split(';') : [];
    for (let i = 0; i < cookies.length; i += 1) {
      const cookie = cookies[i].trim();
      if (cookie.startsWith(`${name}=`)) {
        return decodeURIComponent(cookie.substring(name.length + 1));
      }
    }
    return '';
  }

  const form = document.getElementById('ingest-form');
  const urlInput = document.getElementById('url');
  const statusEl = document.getElementById('status');
  const resultEl = document.getElementById('result');
  const liveReadinessEl = document.getElementById('live-readiness');
  const outreachGroupsEl = document.getElementById('outreach-groups');
  const submitBtn = form ? form.querySelector('button') : null;
  const btnLabel = form ? form.querySelector('.btn-label') : null;

  // el('div', 'cls', child, ...): children may be nodes or strings (strings become text nodes).
  function el(tag, className, ...children) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.append(...children);
    return node;
  }

  // Only http(s) links may be built from data. Returns a normalised href or null.
  function safeUrl(value) {
    try {
      const parsed = new URL(String(value));
      return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? parsed.href : null;
    } catch (err) {
      return null;
    }
  }

  function setLoading(isLoading) {
    if (!submitBtn) return;
    submitBtn.classList.toggle('loading', isLoading);
    submitBtn.disabled = isLoading;
    if (btnLabel) btnLabel.textContent = isLoading ? 'Analyzing' : 'Analyze';
  }

  function toPersonaLabel(persona) {
    if (persona === 'ceo') return 'CEO';
    if (persona === 'vp_sales') return 'VP Sales';
    if (persona === 'revops') return 'RevOps';
    return persona || 'Unknown';
  }

  function toMessageLabel(messageType) {
    if (messageType === 'cold_email') return 'Cold Email';
    if (messageType === 'linkedin') return 'LinkedIn';
    if (messageType === 'follow_up') return 'Follow Up';
    return messageType || 'Message';
  }

  function renderPersonaOutreach(messages) {
    if (!messages || !messages.length) {
      outreachGroupsEl.className = 'card';
      outreachGroupsEl.replaceChildren('No outreach generated yet.');
      return;
    }

    const grouped = { ceo: [], vp_sales: [], revops: [] };
    messages.forEach((message) => {
      const persona = message.persona_type || 'vp_sales';
      if (!Object.prototype.hasOwnProperty.call(grouped, persona)) grouped[persona] = [];
      grouped[persona].push(message);
    });

    const personaOrder = ['ceo', 'vp_sales', 'revops'];
    const blocks = personaOrder
      .filter((persona) => grouped[persona] && grouped[persona].length)
      .map((persona, idx) => {
        const sorted = grouped[persona].sort((a, b) =>
          String(a.message_type || '').localeCompare(String(b.message_type || ''))
        );
        const block = el('div', 'persona-block');
        block.style.animationDelay = `${idx * 0.08}s`;
        block.append(el('h3', '', toPersonaLabel(persona)));
        sorted.forEach((msg) => {
          const item = el('div', 'outreach-item', el('span', 'outreach-label', toMessageLabel(msg.message_type)));
          if (msg.subject) item.append(el('div', 'outreach-subject', String(msg.subject)));
          item.append(el('div', '', msg.body ? String(msg.body) : ''));
          block.append(item);
        });
        return block;
      });

    outreachGroupsEl.className = '';
    outreachGroupsEl.replaceChildren(...blocks);
  }

  function trendLabelFromDelta(delta) {
    if (delta === null || delta === undefined) return 'unknown';
    if (delta > 0) return 'up';
    if (delta < 0) return 'down';
    return 'flat';
  }

  function trendBadgeFromDelta(delta) {
    const trendLabel = trendLabelFromDelta(delta);
    const arrow = trendLabel === 'up' ? '▲' : trendLabel === 'down' ? '▼' : trendLabel === 'flat' ? '■' : '·';
    return el('span', `trend-badge trend-${trendLabel}`, `${arrow} ${trendLabel}`);
  }

  function deltaText(delta) {
    return typeof delta === 'number' && Number.isFinite(delta) ? String(delta) : 'N/A';
  }

  function deltaRow(label, delta) {
    return el('div', 'delta-row', el('span', 'k', label), ` ${deltaText(delta)} `, trendBadgeFromDelta(delta));
  }

  function bandClass(band) {
    const b = String(band || 'park').toLowerCase();
    return ['hot', 'warm', 'nurture', 'park'].includes(b) ? b : 'park';
  }
  const bandColors = { hot: '#fb7185', warm: '#fbbf24', nurture: '#22d3ee', park: '#94a3b8' };

  function animateCount(node, to) {
    const start = performance.now();
    const dur = 1100;
    function step(now) {
      const t = Math.min((now - start) / dur, 1);
      const eased = 1 - Math.pow(1 - t, 3);
      node.textContent = Math.round(to * eased);
      if (t < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  function renderLiveReadiness(readinessScore) {
    if (!readinessScore) {
      liveReadinessEl.className = 'card';
      liveReadinessEl.replaceChildren('Readiness is not calculated yet.');
      return;
    }

    const score = Number(readinessScore.score) || 0;
    const band = bandClass(readinessScore.readiness_band);

    const countEl = el('b', '', '0');
    const ring = el('div', 'ring', el('div', 'ring-inner', countEl, el('span', '', '/ 100')));
    ring.style.setProperty('--ring-color', bandColors[band]);

    const bandEl = el('span', `band band-${band}`, el('span', 'bdot'), String(readinessScore.readiness_band || 'park'));
    const meta = el(
      'div',
      'readiness-meta',
      bandEl,
      deltaRow('Daily', readinessScore.daily_delta),
      deltaRow('Weekly', readinessScore.weekly_delta)
    );

    liveReadinessEl.className = 'card';
    liveReadinessEl.replaceChildren(el('div', 'readiness-live', ring, meta));

    requestAnimationFrame(() => {
      ring.style.setProperty('--ring', score);
      animateCount(countEl, score);
    });
  }

  // Shared 429 handling for every throttled trigger (ingest, reprocess, collect, track).
  function formatWait(seconds) {
    if (seconds < 60) return 'less than a minute';
    const m = Math.ceil(seconds / 60);
    if (m < 60) return `about ${m} minute${m === 1 ? '' : 's'}`;
    const h = Math.ceil(seconds / 3600);
    return `about ${h} hour${h === 1 ? '' : 's'}`;
  }

  function throttleMessage(res) {
    const s = parseInt(res.headers.get('Retry-After'), 10);
    return Number.isFinite(s) && s > 0
      ? `You've reached the hourly limit for this action. Try again in ${formatWait(s)}.`
      : "You've reached the hourly limit for this action. Try again in a little while.";
  }

  function setStatus(text, kind) {
    statusEl.textContent = text;
    statusEl.className = `status ${kind}`;
  }

  function setBusy(isBusy) {
    setLoading(isBusy);
    if (form) form.setAttribute('aria-busy', isBusy ? 'true' : 'false');
  }

  // Returns true when the response was a 429 and has been fully handled (no retry, no polling).
  function handleThrottled(res) {
    if (res.status !== 429) return false;
    setStatus(throttleMessage(res), 'error');
    setBusy(false);
    return true;
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setBusy(true);
    setStatus('Submitting…', 'info');

    let res;
    try {
      res = await fetch('/api/companies/ingest/', {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': getCookie('csrftoken'),
        },
        body: JSON.stringify({ url: urlInput.value.trim() }),
      });
    } catch (err) {
      setStatus("Couldn't reach DealScope. Check your connection and try again.", 'error');
      setBusy(false);
      return;
    }

    const data = await res.json().catch(() => ({}));
    if (handleThrottled(res)) {
      resultEl.textContent = JSON.stringify(data, null, 2);
      return;
    }
    if (!res.ok) {
      setStatus(
        res.status === 403
          ? 'Your session has expired. Log in again and retry.'
          : `Something went wrong (error ${res.status}). Try again in a moment.`,
        'error'
      );
      resultEl.textContent = JSON.stringify(data, null, 2);
      setBusy(false);
      return;
    }

    // Clear previous results only once the new request was accepted.
    resultEl.textContent = '';
    renderLiveReadiness(null);
    renderPersonaOutreach([]);

    statusEl.textContent = 'Pipeline started · fetching company data…';
    statusEl.className = 'status info';
    startPolling(data.company_id);
  }

  function startPolling(companyId) {
    let attempts = 0;
    const poll = setInterval(async () => {
      attempts += 1;
      let companyData;
      try {
        const companyRes = await fetch(`/api/companies/${encodeURIComponent(companyId)}/`, {
          credentials: 'same-origin',
        });
        companyData = await companyRes.json();
      } catch (err) {
        if (attempts < 20) return; // transient: try again on the next tick
        companyData = { status: 'failed' };
      }
      resultEl.textContent = JSON.stringify(companyData, null, 2);
      renderLiveReadiness(companyData.readiness_score || null);
      renderPersonaOutreach(companyData.outreach_messages || []);

      if (companyData.status === 'completed' || companyData.status === 'failed' || attempts >= 20) {
        stop();
        setBusy(false);
        statusEl.textContent = `Done · status: ${companyData.status}`;
        statusEl.className = companyData.status === 'completed' ? 'status success' : 'status error';
      }
    }, 3000);

    function stop() {
      clearInterval(poll);
      window.removeEventListener('pagehide', onHide);
    }
    function onHide() {
      stop();
    }
    window.addEventListener('pagehide', onHide);
  }

  if (form) form.addEventListener('submit', handleSubmit);

  // Exposed for tests only; holds no state.
  window.DealScope = Object.assign(window.DealScope || {}, {
    renderPersonaOutreach,
    renderLiveReadiness,
    safeUrl,
  });
})();
