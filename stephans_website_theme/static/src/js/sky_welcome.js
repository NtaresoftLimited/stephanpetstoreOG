/**
 * Ask Sky welcome panel: campaign banners + live branch status.
 * Data: GET /stephans/api/sky/welcome (controllers/sky.py), fetched only when the panel
 * first opens so closed visitors spend no mobile data on it. Status refreshes on re-open
 * after 5 minutes. Rendering uses textContent only. Clicks use one capture-phase listener
 * because Odoo 20's minimal bundle swallows bubbling clicks on <button>s.
 */
(function () {
  'use strict';

  var ENDPOINT = '/stephans/api/sky/welcome';
  var REFRESH_MS = 5 * 60 * 1000;
  var DISMISS_KEY = 'sky_banners_dismissed';
  var SVG_NS = 'http://www.w3.org/2000/svg';

  var ICONS = {
    gift: 'M20 12v10H4V12M2 7h20v5H2zM12 22V7M12 7H7.5a2.5 2.5 0 0 1 0-5C11 2 12 7 12 7zM12 7h4.5a2.5 2.5 0 0 0 0-5C13 2 12 7 12 7z',
    tag: 'M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82zM7 7h.01',
    calendar: 'M3 4h18v18H3zM16 2v4M8 2v4M3 10h18',
    truck: 'M1 3h15v13H1zM16 8h4l3 3v5h-7zM5.5 21a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM18.5 21a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z',
    scissors: 'M6 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM20 4L8.12 15.88M14.47 14.48L20 20M8.12 8.12L12 12',
    shield: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z',
    paw: 'M12 13c-2.8 0-5 2.2-5 4.5S8.6 21 12 21s5-1.2 5-3.5-2.2-4.5-5-4.5zM5 11a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM9.5 7a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM14.5 7a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM19 11a2 2 0 1 0 0-4 2 2 0 0 0 0 4z'
  };

  function readDismissed() {
    try { return JSON.parse(window.localStorage.getItem(DISMISS_KEY) || '[]') || []; } catch (_e) { return []; }
  }

  function writeDismissed(ids) {
    try { window.localStorage.setItem(DISMISS_KEY, JSON.stringify(ids.slice(-30))); } catch (_e) { /* private mode */ }
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;
    return node;
  }

  function icon(name) {
    var svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('class', 'sky-banner__icon');
    var path = document.createElementNS(SVG_NS, 'path');
    path.setAttribute('d', ICONS[name] || ICONS.paw);
    svg.appendChild(path);
    return svg;
  }

  function safeUrl(url) {
    // Banners only ever link inside the site.
    return typeof url === 'string' && url.charAt(0) === '/' && url.charAt(1) !== '/' ? url : '/shop';
  }

  var SkyWelcome = {
    loadedAt: 0,
    loading: false,
    banners: [],
    index: 0,

    init: function () {
      var panel = document.getElementById('stephans-lucy-panel');
      if (!panel) return;
      var self = this;

      new MutationObserver(function () {
        if (panel.classList.contains('is-open')) self.maybeLoad();
      }).observe(panel, { attributes: true, attributeFilter: ['class'] });
      if (panel.classList.contains('is-open')) self.maybeLoad();

      var section = document.getElementById('sky-banners');
      if (section) {
        section.addEventListener('click', function (e) { self.onBannerClick(e); }, true);
        section.addEventListener('keydown', function (e) {
          if (e.key === 'ArrowRight') { self.show(self.index + 1); e.preventDefault(); }
          if (e.key === 'ArrowLeft') { self.show(self.index - 1); e.preventDefault(); }
        });
        this.bindSwipe(section);
      }
    },

    maybeLoad: function () {
      if (this.loading || (this.loadedAt && Date.now() - this.loadedAt < REFRESH_MS)) return;
      var self = this;
      this.loading = true;
      fetch(ENDPOINT, { headers: { 'Accept': 'application/json' }, credentials: 'same-origin' })
        .then(function (res) { if (!res.ok) throw new Error(res.status); return res.json(); })
        .then(function (data) {
          self.loadedAt = Date.now();
          self.renderWelcome(data);
          self.renderBanners(data.banners || []);
        })
        .catch(function () { /* keep the static greeting; Sky still works */ })
        .then(function () { self.loading = false; });
    },

    renderWelcome: function (data) {
      var title = document.getElementById('sky-welcome-title');
      var summary = document.getElementById('sky-welcome-summary');
      if (title && data.greeting) title.textContent = data.greeting;
      if (summary && data.summary) summary.textContent = data.summary;

      var list = document.getElementById('sky-branches');
      if (list && Array.isArray(data.branches) && data.branches.length) {
        list.textContent = '';
        data.branches.forEach(function (b) {
          var li = el('li', 'sky-branch sky-branch--' + (b.state || 'closed'));
          li.appendChild(el('span', 'sky-branch__dot'));
          var link = el('a', 'sky-branch__name', b.name);
          link.href = safeUrl(b.url);
          li.appendChild(link);
          var state = { open: 'Open', closing: 'Closing soon', closed: 'Closed' }[b.state] || 'Closed';
          li.appendChild(el('span', 'sky-branch__state', state));
          li.appendChild(el('span', 'sky-branch__detail', b.detail || ''));
          list.appendChild(li);
        });
        list.hidden = false;
      }

      var account = document.getElementById('sky-account');
      var acc = data.account || {};
      if (account) {
        account.textContent = '';
        if (acc.signed_in) {
          account.appendChild(el('span', 'sky-account__hello', 'Karibu tena' + (acc.first_name ? ', ' + acc.first_name : '') + '!'));
          if (typeof acc.paw_points === 'number') {
            var pts = el('span', 'sky-account__points');
            pts.appendChild(icon('paw'));
            pts.appendChild(document.createTextNode(acc.paw_points.toLocaleString('en-US') + ' Paw Points'));
            account.appendChild(pts);
          }
        } else {
          var signIn = el('a', 'sky-account__signin', 'Sign in with WhatsApp →');
          signIn.href = safeUrl(acc.login_url || '/web/login/whatsapp');
          account.appendChild(signIn);
          account.appendChild(el('span', 'sky-account__hint', 'See your Paw Points & Sky Wallet'));
        }
        account.hidden = false;
      }
    },

    renderBanners: function (banners) {
      var section = document.getElementById('sky-banners');
      var track = document.getElementById('sky-banners-track');
      var dots = document.getElementById('sky-banners-dots');
      if (!section || !track || !dots) return;

      var dismissed = readDismissed();
      this.banners = banners.filter(function (b) { return dismissed.indexOf(b.id) === -1; });
      track.textContent = '';
      dots.textContent = '';
      if (!this.banners.length) { section.hidden = true; return; }

      var self = this;
      this.banners.forEach(function (b, i) {
        var slide = el('a', 'sky-banner sky-banner--' + (b.theme || 'navy'));
        slide.href = safeUrl(b.url);
        slide.setAttribute('role', 'group');
        slide.setAttribute('aria-roledescription', 'slide');
        slide.setAttribute('aria-label', (i + 1) + ' of ' + self.banners.length + ': ' + b.title);
        slide.dataset.bannerId = b.id;

        var art = el('span', 'sky-banner__art');
        art.appendChild(icon(b.icon));
        slide.appendChild(art);

        var copy = el('span', 'sky-banner__copy');
        if (b.eyebrow) copy.appendChild(el('span', 'sky-banner__eyebrow', b.eyebrow));
        copy.appendChild(el('span', 'sky-banner__title', b.title));
        if (b.subtitle) copy.appendChild(el('span', 'sky-banner__subtitle', b.subtitle));
        if (b.cta) copy.appendChild(el('span', 'sky-banner__cta', b.cta + ' →'));
        slide.appendChild(copy);
        track.appendChild(slide);

        if (self.banners.length > 1) {
          var dot = el('button', 'sky-banners__dot');
          dot.type = 'button';
          dot.setAttribute('role', 'tab');
          dot.setAttribute('aria-label', 'Show banner ' + (i + 1));
          dot.dataset.skyDot = String(i);
          dots.appendChild(dot);
        }
      });

      var close = el('button', 'sky-banners__dismiss', '×');
      close.type = 'button';
      close.setAttribute('aria-label', 'Hide this banner');
      close.dataset.skyDismiss = '1';
      track.appendChild(close);

      section.hidden = false;
      this.show(Math.min(this.index, this.banners.length - 1));
    },

    show: function (i) {
      var n = this.banners.length;
      if (!n) return;
      this.index = (i + n) % n;
      var slides = document.querySelectorAll('#sky-banners-track .sky-banner');
      var dots = document.querySelectorAll('#sky-banners-dots .sky-banners__dot');
      var self = this;
      Array.prototype.forEach.call(slides, function (s, k) {
        var active = k === self.index;
        s.classList.toggle('is-active', active);
        s.setAttribute('aria-hidden', active ? 'false' : 'true');
        s.tabIndex = active ? 0 : -1;
      });
      Array.prototype.forEach.call(dots, function (d, k) {
        d.setAttribute('aria-selected', k === self.index ? 'true' : 'false');
      });
    },

    onBannerClick: function (e) {
      var dot = e.target.closest('[data-sky-dot]');
      if (dot) {
        e.preventDefault();
        e.stopPropagation();
        this.show(parseInt(dot.dataset.skyDot, 10) || 0);
        return;
      }
      if (e.target.closest('[data-sky-dismiss]')) {
        e.preventDefault();
        e.stopPropagation();
        var current = this.banners[this.index];
        if (current) {
          var ids = readDismissed();
          ids.push(current.id);
          writeDismissed(ids);
        }
        this.renderBanners(this.banners);
      }
      // Clicks on the slide itself are ordinary links and navigate normally.
    },

    bindSwipe: function (section) {
      var self = this;
      var startX = null;
      section.addEventListener('touchstart', function (e) {
        startX = e.touches && e.touches.length ? e.touches[0].clientX : null;
      }, { passive: true });
      section.addEventListener('touchend', function (e) {
        if (startX === null || !e.changedTouches || !e.changedTouches.length) return;
        var dx = e.changedTouches[0].clientX - startX;
        startX = null;
        if (Math.abs(dx) > 40) self.show(self.index + (dx < 0 ? 1 : -1));
      }, { passive: true });
    }
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { SkyWelcome.init(); });
  } else {
    SkyWelcome.init();
  }
  window.StephansSkyWelcome = SkyWelcome;
})();
