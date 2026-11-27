(function () {
  // rows that link somewhere
  document.querySelectorAll('tr.link[data-href]').forEach(function (tr) {
    tr.addEventListener('click', function (e) {
      if (e.target.closest('a, button, input')) return;
      location.href = tr.dataset.href;
    });
  });

  // ---------------------------------------------------------------- findings
  function toggle(id, open) {
    var d = document.querySelector('tr.detail[data-for="' + id + '"]');
    if (!d) return;
    d.hidden = open === undefined ? !d.hidden : !open;
  }
  document.querySelectorAll('tr.frow').forEach(function (tr) {
    tr.addEventListener('click', function (e) {
      if (e.target.closest('button, a, input')) return;
      toggle(tr.dataset.id);
    });
  });
  function save(id, status, note) {
    return fetch('/findings/' + encodeURIComponent(id) + '/review', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({status: status, note: note || ''})
    }).then(function (r) { return r.json(); });
  }
  function noteFor(id) {
    var d = document.querySelector('tr.detail[data-for="' + id + '"] .note-in');
    return d ? d.value : '';
  }
  document.querySelectorAll('.review button').forEach(function (b) {
    b.addEventListener('click', function (e) {
      e.stopPropagation();
      var tr = b.closest('tr.frow'), id = tr.dataset.id;
      var next = b.classList.contains('on') ? 'open' : b.dataset.act;
      save(id, next, noteFor(id)).then(function (res) {
        if (!res.ok) return;
        tr.classList.remove('open', 'accepted', 'rejected');
        tr.classList.add(next);
        var acc = tr.querySelector('.acc'), rej = tr.querySelector('.rej');
        acc.classList.toggle('on', next === 'accepted'); acc.textContent = next === 'accepted' ? 'Accepted' : 'Accept';
        rej.classList.toggle('on', next === 'rejected'); rej.textContent = next === 'rejected' ? 'Rejected' : 'Reject';
        var c = document.getElementById('rev-count'); if (c) c.textContent = res.reviewed;
      });
    });
  });
  document.querySelectorAll('.note-in').forEach(function (inp) {
    inp.addEventListener('change', function () {
      var id = inp.closest('tr.detail').dataset.for;
      var tr = document.getElementById(id);
      var st = tr.classList.contains('accepted') ? 'accepted' : tr.classList.contains('rejected') ? 'rejected' : 'open';
      save(id, st, inp.value);
    });
  });
  function openHash() {
    var id = location.hash.slice(1);
    if (id && document.getElementById(id)) {
      toggle(id, true);
      document.getElementById(id).scrollIntoView({block: 'center'});
    }
  }
  document.querySelectorAll('[data-open]').forEach(function (a) {
    a.addEventListener('click', function () { setTimeout(openHash, 0); });
  });
  openHash();

  // ---------------------------------------------------------------- instant filters
  var fbar = document.getElementById('filters');
  if (fbar) {
    var state = {sev: fbar.dataset.sev || '', cat: fbar.dataset.cat || '', persona: fbar.dataset.persona || ''};
    var applyFilters = function () {
      var shown = 0, total = 0;
      document.querySelectorAll('tr.frow').forEach(function (tr) {
        total++;
        var ok = (!state.sev || tr.dataset.sev === state.sev) &&
                 (!state.cat || tr.dataset.cat === state.cat) &&
                 (!state.persona || tr.dataset.personas.indexOf(' ' + state.persona + ' ') >= 0);
        tr.hidden = !ok;
        var d = document.querySelector('tr.detail[data-for="' + tr.dataset.id + '"]');
        if (d && !ok) d.hidden = true;
        if (ok) shown++;
      });
      fbar.querySelectorAll('a[data-f]').forEach(function (a) {
        a.classList.toggle('on', state[a.dataset.f] === a.dataset.v);
      });
      document.getElementById('fcount').textContent = shown === total ? total + ' findings' : 'Showing ' + shown + ' of ' + total;
      var empty = document.getElementById('fempty');
      if (empty) {
        empty.hidden = shown > 0;
        var who = state.persona ? fbar.querySelector('a[data-f=persona][data-v="' + state.persona + '"]').textContent.trim() : '';
        document.getElementById('fempty-msg').textContent = shown ? '' :
          ' ' + (who ? who + ' had no ' : 'There are no ') + (state.sev ? state.sev + ' ' : '') + (state.cat ? state.cat.toLowerCase() + ' ' : '') + 'findings in this run.';
      }
      var q = new URLSearchParams(location.search); q.set('tab', 'findings');
      ['sev', 'cat', 'persona'].forEach(function (k) { if (state[k]) q.set(k, state[k]); else q.delete(k); });
      history.replaceState(null, '', '?' + q.toString() + location.hash);
    };
    fbar.querySelectorAll('a[data-f]').forEach(function (a) {
      a.addEventListener('click', function (e) { e.preventDefault(); state[a.dataset.f] = a.dataset.v; applyFilters(); });
    });
    var clr = document.getElementById('fclear');
    if (clr) clr.addEventListener('click', function (e) { e.preventDefault(); state = {sev: '', cat: '', persona: ''}; applyFilters(); });
    applyFilters();
  }

  // ---------------------------------------------------------------- live run
  var live = document.getElementById('live');
  if (live) {
    var names = {first_time: 'Meera', elderly: 'Raghavan', low_vision: 'Anita', non_native: 'Kenji', power_user: 'Dev'};
    var jn = {signup: 'Create an account', checkout: 'Buy a product', contact: 'Send a support message'};
    var lab = {completed: 'Completed', abandoned: 'Abandoned', blocked: 'Blocked', error: 'Error'};
    var poll = function () {
      fetch('/runs/' + live.dataset.run + '/status').then(function (r) { return r.json(); }).then(function (s) {
        live.querySelector('.progress div').style.width = Math.round((s.progress || 0) * 100) + '%';
        document.getElementById('live-msg').textContent = s.message || '';
        var ul = document.getElementById('live-list');
        ul.innerHTML = (s.sessions || []).slice().reverse().map(function (x) {
          return '<li><span>' + (x.persona_name || names[x.persona_id] || x.persona_id) + ' · ' + (x.journey_name || jn[x.journey_id] || x.journey_id) +
            '</span><span class="out ' + x.outcome + '">' + (lab[x.outcome] || x.outcome) + '</span></li>';
        }).join('');
        var lv = s.live;
        if (lv) {
          if (lv.shot) document.getElementById('lv-img').src = lv.shot;
          document.getElementById('lv-url').textContent = lv.url || '';
          document.getElementById('lv-step').textContent = 'Step ' + lv.n;
          document.getElementById('lv-who').textContent = lv.persona + ' · ' + lv.journey;
          document.getElementById('lv-thought').textContent = lv.thought || '…';
          document.getElementById('lv-action').textContent = lv.action || '';
        }
        if (s.status === 'done' || s.status === 'failed') location.reload();
        else setTimeout(poll, 700);
      }).catch(function () { setTimeout(poll, 2000); });
    };
    poll();
  }

  // ---------------------------------------------------------------- replay
  var R = window.REPLAY;
  if (R) {
    var i = Math.max(0, Math.min(R.start, R.steps.length - 1)), timer = null;
    var items = document.querySelectorAll('#steps li');
    var esc = function (s) { return String(s || '').replace(/[&<>"]/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]; }); };
    var fmt = function (t) { t = t || 0; return t >= 60 ? Math.floor(t / 60) + 'm ' + String(t % 60).padStart(2, '0') + 's' : t + 's'; };
    var show = function (n) {
      i = Math.max(0, Math.min(n, R.steps.length - 1));
      var st = R.steps[i];
      document.getElementById('r-img').src = st.shot ? '/shots/' + R.run + '/' + st.shot : '';
      document.getElementById('r-img').alt = 'Screenshot of step ' + st.n + ': ' + st.action;
      document.getElementById('r-url').textContent = st.url;
      document.getElementById('r-count').textContent = 'Step ' + st.n + ' of ' + R.steps.length;
      document.getElementById('r-action').textContent = st.action;
      document.getElementById('r-time').textContent = fmt(st.t);
      document.getElementById('r-thought').innerHTML = esc(st.thought || '…') + '<span class="by">' + esc(R.persona) + ', thinking aloud</span>';
      var fs = R.findings[String(st.n)] || [];
      document.getElementById('r-raised').innerHTML = fs.length ? '<h3 class="muted" style="font-size:11.5px;text-transform:uppercase;letter-spacing:.06em;margin-bottom:4px">Raised at this step</h3><ul>' +
        fs.map(function (f) {
          return '<li><span class="sev ' + f.severity + '">' + f.severity.charAt(0).toUpperCase() + f.severity.slice(1) + '</span>' +
            '<a href="/runs/' + R.run + '?tab=findings#' + f.id + '">' + esc(f.title) + '</a></li>';
        }).join('') + '</ul>' : '';
      items.forEach(function (li, k) { li.classList.toggle('on', k === i); });
      if (items[i]) items[i].scrollIntoView({block: 'nearest'});
      history.replaceState(null, '', '?step=' + st.n);
    };
    items.forEach(function (li, k) { li.querySelector('button').addEventListener('click', function () { stop(); show(k); }); });
    var stop = function () { if (timer) { clearInterval(timer); timer = null; document.getElementById('r-play').textContent = 'Play'; } };
    document.getElementById('r-prev').onclick = function () { stop(); show(i - 1); };
    document.getElementById('r-next').onclick = function () { stop(); show(i + 1); };
    document.getElementById('r-play').onclick = function () {
      if (timer) return stop();
      if (i >= R.steps.length - 1) show(0);
      this.textContent = 'Pause';
      timer = setInterval(function () { if (i >= R.steps.length - 1) stop(); else show(i + 1); }, 2200);
    };
    document.addEventListener('keydown', function (e) {
      if (e.target.closest('input, select, textarea')) return;
      if (e.key === 'ArrowRight') { stop(); show(i + 1); }
      if (e.key === 'ArrowLeft') { stop(); show(i - 1); }
    });
    show(i);
    document.querySelectorAll('.eyes button').forEach(function (b) {
      b.addEventListener('click', function () {
        document.querySelectorAll('.eyes button').forEach(function (x) { x.classList.toggle('on', x === b); });
        document.querySelector('.lens').className = 'lens ' + (b.dataset.eye === 'normal' ? '' : b.dataset.eye);
      });
    });
  }
})();
