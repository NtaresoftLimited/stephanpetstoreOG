/**
 * Stephan's Ask Sky Shopping Assistant Controller (Phase 0 + Phase 1 + Phase 2)
 * - Grounded Gemini AI backend (/sky/chat) with automatic Phase 1 catalog fallback
 * - XSS-safe user & AI text rendering, full keyboard accessibility (Enter/Space/Escape)
 * - Swahili + English support, live product cards with "Why this?" + stock badge + Add to Cart
 * - Follow-up suggestion chips, 👍/👎 feedback (/sky/feedback), and conversation-aware WhatsApp handoff
 */
(function () {
  'use strict';

  var SW_HINTS = [
    'habari', 'mambo', 'shikamoo', 'asante', 'mbwa', 'paka', 'chakula',
    'kuogesha', 'kunyoa', 'bei', 'duka', 'maduka', 'masaa', 'saa',
    'usafiri', 'kupeleka', 'viroboto', 'kupe', 'dawa', 'mchanga',
    'msaada', 'wapi', 'ngapi', 'ninataka', 'naomba', 'tafuta', 'kamba', 'bakuli', 'oda'
  ];

  var SW_TRANSLATIONS = [
    [/\bchakula\s+cha\s+mbwa\b/gi, 'dog food'],
    [/\bchakula\s+cha\s+paka\b/gi, 'cat food'],
    [/\bmchanga\s+wa\s+paka\b/gi, 'cat litter'],
    [/\bdawa\s+ya\s+minyoo\b/gi, 'dewormer'],
    [/\bviroboto\b/gi, 'flea'],
    [/\bkupe\b/gi, 'tick'],
    [/\bmbwa\b/gi, 'dog'],
    [/\bpaka\b/gi, 'cat'],
    [/\bchakula\b/gi, 'food'],
    [/\bmchanga\b/gi, 'litter'],
    [/\bkamba\b/gi, 'leash'],
    [/\bbakuli\b/gi, 'bowl'],
    [/\bmichezo\b/gi, 'toy']
  ];

  var STOP_WORDS = /\b(find|show|me|best|good|for|my|the|a|an|some|buy|where|can|i|get|want|need|looking|price|of|please|naomba|ninataka|tafuta|nipatie|ya|cha|wa|za|kwa|na)\b/gi;

  function isSwahili(text) {
    var lower = String(text || '').toLowerCase();
    for (var i = 0; i < SW_HINTS.length; i++) {
      if (new RegExp('\\b' + SW_HINTS[i] + '\\b').test(lower)) return true;
    }
    return false;
  }

  function escapeHtml(str) {
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function formatSafeReply(text) {
    var safe = escapeHtml(text || '');
    // Turn known internal site paths into clickable links
    safe = safe.replace(/(\/(?:grooming|shop|stores|delivery|terms|privacy|web\/login\/whatsapp))/g, '<a href="$1" class="stephans-lucy-link">$1</a>');
    return safe.split(/\n+/).map(function (line) {
      return '<p>' + line + '</p>';
    }).join('');
  }

  function toSearchQuery(raw) {
    var q = String(raw || '').trim();
    for (var i = 0; i < SW_TRANSLATIONS.length; i++) {
      q = q.replace(SW_TRANSLATIONS[i][0], SW_TRANSLATIONS[i][1]);
    }
    var cleaned = q.replace(STOP_WORDS, ' ').replace(/\s+/g, ' ').trim();
    return cleaned.length >= 2 ? cleaned : q;
  }

  var LucyWidget = {
    isOpen: false,
    history: [],

    init: function () {
      this.bindEvents();
    },

    bindEvents: function () {
      var self = this;

      document.addEventListener('click', function (e) {
        if (e.target.closest('#stephans-lucy-fab')) {
          e.preventDefault();
          self.toggle();
          return;
        }
        if (e.target.closest('#stephans-lucy-close')) {
          e.preventDefault();
          self.close();
          return;
        }
        var chip = e.target.closest('.stephans-lucy-chip');
        if (chip) {
          e.preventDefault();
          var prompt = chip.getAttribute('data-prompt');
          if (prompt) self.handleUserMessage(prompt);
          return;
        }
        var addBtn = e.target.closest('.stephans-lucy-add-btn');
        if (addBtn && !addBtn.disabled) {
          e.preventDefault();
          self.addToCart(addBtn);
          return;
        }
        var voteBtn = e.target.closest('.stephans-lucy-vote');
        if (voteBtn && !voteBtn.disabled) {
          e.preventDefault();
          self.sendFeedback(voteBtn);
        }
      }, true);

      document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && self.isOpen) {
          e.preventDefault();
          self.close();
          var fab = document.getElementById('stephans-lucy-fab');
          if (fab) fab.focus();
          return;
        }
        if ((e.key === 'Enter' || e.key === ' ') && e.target && e.target.id === 'stephans-lucy-fab') {
          e.preventDefault();
          self.toggle();
        }
      });

      var form = document.getElementById('stephans-lucy-form');
      if (form) {
        form.addEventListener('submit', function (e) {
          e.preventDefault();
          var input = document.getElementById('stephans-lucy-input');
          if (input && input.value.trim()) {
            var msg = input.value.trim();
            input.value = '';
            self.handleUserMessage(msg);
          }
        });
      }
    },

    toggle: function () {
      if (this.isOpen) this.close();
      else this.open();
    },

    open: function () {
      this.isOpen = true;
      var panel = document.getElementById('stephans-lucy-panel');
      if (panel) {
        panel.classList.add('is-open');
        panel.setAttribute('aria-hidden', 'false');
      }
      this.scrollToBottom();
      var input = document.getElementById('stephans-lucy-input');
      if (input) setTimeout(function () { input.focus(); }, 150);
    },

    close: function () {
      this.isOpen = false;
      var panel = document.getElementById('stephans-lucy-panel');
      if (panel) {
        panel.classList.remove('is-open');
        panel.setAttribute('aria-hidden', 'true');
      }
    },

    updateWhatsAppSummary: function () {
      var btn = document.querySelector('.stephans-lucy-whatsapp-btn');
      if (!btn || !this.history.length) return;
      var userMsgs = this.history.filter(function (t) { return t.role === 'user'; }).slice(-3).map(function (t) { return t.text; });
      if (!userMsgs.length) return;
      var summary = "Hello Stephan's Pet Store, I chatted with Sky about: " + userMsgs.join(' | ');
      btn.setAttribute('href', 'https://wa.me/255769324445?text=' + encodeURIComponent(summary));
    },

    handleUserMessage: function (text) {
      this.appendUserMessage(text);
      this.history.push({ role: 'user', text: text });
      if (this.history.length > 10) this.history = this.history.slice(-10);
      this.updateWhatsAppSummary();
      this.askBackend(text);
    },

    appendUserMessage: function (text) {
      var messagesContainer = document.getElementById('stephans-lucy-messages');
      if (!messagesContainer) return;

      var bubble = document.createElement('div');
      bubble.className = 'stephans-lucy-bubble stephans-lucy-bubble--user';

      var contentEl = document.createElement('div');
      contentEl.className = 'stephans-lucy-bubble__content';
      var p = document.createElement('p');
      p.textContent = text;
      contentEl.appendChild(p);

      bubble.appendChild(contentEl);
      messagesContainer.appendChild(bubble);
      this.scrollToBottom();
    },

    appendBotHtml: function (html) {
      var messagesContainer = document.getElementById('stephans-lucy-messages');
      if (!messagesContainer) return;

      var bubble = document.createElement('div');
      bubble.className = 'stephans-lucy-bubble stephans-lucy-bubble--bot';

      var contentEl = document.createElement('div');
      contentEl.className = 'stephans-lucy-bubble__content';
      contentEl.innerHTML = html;

      bubble.appendChild(contentEl);
      messagesContainer.appendChild(bubble);
      this.scrollToBottom();
    },

    showProgress: function (sw) {
      var messagesContainer = document.getElementById('stephans-lucy-messages');
      if (!messagesContainer) return;

      var existing = document.getElementById('stephans-lucy-typing');
      if (existing) existing.remove();

      var typingEl = document.createElement('div');
      typingEl.id = 'stephans-lucy-typing';
      typingEl.className = 'stephans-lucy-bubble stephans-lucy-bubble--bot stephans-lucy-bubble--typing';
      typingEl.innerHTML =
        '<div class="stephans-lucy-bubble__content">' +
          '<span class="stephans-lucy-dot"></span><span class="stephans-lucy-dot"></span><span class="stephans-lucy-dot"></span>' +
          '<span class="stephans-lucy-progress-label">' + (sw ? 'Inatafuta katalogi...' : 'Checking catalog...') + '</span>' +
        '</div>';

      messagesContainer.appendChild(typingEl);
      this.scrollToBottom();
    },

    hideProgress: function () {
      var typingEl = document.getElementById('stephans-lucy-typing');
      if (typingEl) typingEl.remove();
    },

    renderProductCards: function (items, sw, vetWarning) {
      if (!items || !items.length) return '';
      var cards = '<div class="stephans-lucy-products">' + items.map(function (p) {
        var pid = p.product_id || p.id;
        var inStock = p.in_stock !== false;
        var stockLabel = inStock ? (sw ? 'Inapatikana' : 'In Stock') : (sw ? 'Imeisha' : 'Out of Stock');
        var addLabel = inStock ? (sw ? 'Weka Kapuni' : 'Add to Cart') : (sw ? 'Imeisha' : 'Sold Out');
        var whyHtml = p.why_this ? '<div class="stephans-lucy-card__why">' + escapeHtml(p.why_this) + '</div>' : '';
        return (
          '<div class="stephans-lucy-card">' +
            '<a href="' + escapeHtml(p.url || ('/shop/product/' + p.id)) + '" class="stephans-lucy-card__img-link">' +
              '<img src="' + escapeHtml(p.image_url) + '" alt="' + escapeHtml(p.name) + '" class="stephans-lucy-card__img" loading="lazy"/>' +
            '</a>' +
            '<div class="stephans-lucy-card__body">' +
              '<a href="' + escapeHtml(p.url || ('/shop/product/' + p.id)) + '" class="stephans-lucy-card__title">' + escapeHtml(p.name) + '</a>' +
              whyHtml +
              '<div class="stephans-lucy-card__meta">' +
                '<span class="stephans-lucy-card__price">' + escapeHtml(p.price_formatted) + '</span>' +
                '<span class="stephans-lucy-stock ' + (inStock ? 'is-in' : 'is-out') + '">' + stockLabel + '</span>' +
              '</div>' +
              '<button type="button" class="stephans-lucy-add-btn" data-product-id="' + escapeHtml(pid) + '" data-sw="' + (sw ? '1' : '0') + '"' + (inStock ? '' : ' disabled="disabled"') + '>' + addLabel + '</button>' +
            '</div>' +
          '</div>'
        );
      }).join('') + '</div>';

      var vetNote = '';
      if (vetWarning) {
        vetNote = sw
          ? '<p class="stephans-lucy-vet-note">Kwa kipimo sahihi kulingana na uzito wa mnyama wako, tafadhali wasiliana na daktari wa mifugo au timu yetu kupitia WhatsApp.</p>'
          : '<p class="stephans-lucy-vet-note">For weight-specific dosing advice, please consult a veterinarian or chat with our team on WhatsApp.</p>';
      }
      return cards + vetNote;
    },

    renderFollowupsAndFeedback: function (query, replyText, followups, sw) {
      var html = '';
      if (followups && followups.length) {
        html += '<div class="stephans-lucy-chips stephans-lucy-followups">' + followups.map(function (f) {
          return '<button type="button" class="stephans-lucy-chip" data-prompt="' + escapeHtml(f) + '">' + escapeHtml(f) + '</button>';
        }).join('') + '</div>';
      }
      html +=
        '<div class="stephans-lucy-feedback" data-query="' + escapeHtml(query) + '" data-reply="' + escapeHtml((replyText || '').slice(0, 160)) + '">' +
          '<span>' + (sw ? 'Je, hii ilisaidia?' : 'Helpful?') + '</span>' +
          '<button type="button" class="stephans-lucy-vote" data-vote="up" aria-label="Thumbs up">👍</button>' +
          '<button type="button" class="stephans-lucy-vote" data-vote="down" aria-label="Thumbs down">👎</button>' +
        '</div>';
      return html;
    },

    askBackend: function (query) {
      var self = this;
      var sw = isSwahili(query);
      self.showProgress(sw);

      fetch('/sky/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
        body: JSON.stringify({ message: query, history: self.history.slice(0, -1).slice(-6) })
      })
        .then(function (res) {
          return res.json().then(function (data) { return { status: res.status, data: data }; });
        })
        .then(function (res) {
          self.hideProgress();
          var data = res.data || {};
          if (res.status === 429) {
            self.appendBotHtml('<p>' + escapeHtml(data.reply || 'Please wait a moment before sending more messages.') + '</p>');
            return;
          }
          if (data.ok && data.reply) {
            self.history.push({ role: 'bot', text: data.reply });
            var html =
              formatSafeReply(data.reply) +
              self.renderProductCards(data.products, sw, data.vet_warning) +
              self.renderFollowupsAndFeedback(query, data.reply, data.followups, sw);
            self.appendBotHtml(html);
          } else {
            // Seamless Phase 1 fallback
            self.fallbackLocal(query, sw);
          }
        })
        .catch(function () {
          self.hideProgress();
          self.fallbackLocal(query, sw);
        });
    },

    fallbackLocal: function (query, sw) {
      var self = this;
      var searchTerm = toSearchQuery(query);
      fetch('/stephans/api/search?limit=4&q=' + encodeURIComponent(searchTerm), {
        headers: { 'Accept': 'application/json' }
      })
        .then(function (res) { return res.json(); })
        .then(function (data) {
          var items = (data && (data.products || data.results)) || [];
          if (!items.length) {
            var waUrl = 'https://wa.me/255769324445?text=' + encodeURIComponent('Hi Sky, I am looking for: ' + query);
            self.appendBotHtml(sw
              ? '<p>Samahani, sikupata bidhaa inayolingana moja kwa moja na <strong>' + escapeHtml(query) + '</strong>.</p>' +
                '<p><a href="/shop" class="stephans-lucy-link">Fungua duka</a> au <a href="' + waUrl + '" target="_blank" rel="noopener" class="stephans-lucy-wa-inline">Uliza WhatsApp</a></p>'
              : '<p>I couldn\'t find an exact match for <strong>' + escapeHtml(query) + '</strong>.</p>' +
                '<p><a href="/shop" class="stephans-lucy-link">Browse the shop</a> or <a href="' + waUrl + '" target="_blank" rel="noopener" class="stephans-lucy-wa-inline">Chat on WhatsApp</a></p>'
            );
            return;
          }
          var intro = sw
            ? '<p>Bidhaa zinazolingana na <strong>' + escapeHtml(query) + '</strong>:</p>'
            : '<p>Matching products for <strong>' + escapeHtml(query) + '</strong>:</p>';
          self.appendBotHtml(intro + self.renderProductCards(items, sw, items.some(function (p) { return p.is_vet_medicine; })));
        })
        .catch(function () {
          self.appendBotHtml('<p>Please try again or <a href="/shop" class="stephans-lucy-link">browse the shop</a>.</p>');
        });
    },

    sendFeedback: function (btn) {
      var wrap = btn.closest('.stephans-lucy-feedback');
      if (!wrap) return;
      var vote = btn.getAttribute('data-vote');
      var buttons = wrap.querySelectorAll('.stephans-lucy-vote');
      buttons.forEach(function (b) { b.disabled = true; });
      btn.classList.add('is-selected');
      fetch('/sky/feedback', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          vote: vote,
          query: wrap.getAttribute('data-query') || '',
          reply: wrap.getAttribute('data-reply') || ''
        })
      }).catch(function () {});
    },

    addToCart: function (btn) {
      var productId = parseInt(btn.getAttribute('data-product-id'), 10);
      var sw = btn.getAttribute('data-sw') === '1';
      if (!productId) return;

      var origText = btn.textContent;
      btn.disabled = true;
      btn.textContent = sw ? 'Inaongeza...' : 'Adding...';

      fetch('/stephans/api/cart_add', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
        body: JSON.stringify({ product_id: productId, quantity: 1 })
      })
        .then(function (res) { return res.json(); })
        .then(function (data) {
          if (data && data.warning) {
            btn.textContent = sw ? 'Kikomo cha stoo' : 'Stock limit';
            setTimeout(function () { btn.textContent = origText; btn.disabled = false; }, 1800);
          } else {
            btn.textContent = sw ? 'Imewekwa ✓' : 'Added ✓';
            btn.classList.add('is-added');
            if (window.StephansCartDrawer && typeof window.StephansCartDrawer.renderCart === 'function') {
              window.StephansCartDrawer.renderCart(data);
            }
            setTimeout(function () {
              btn.textContent = origText;
              btn.classList.remove('is-added');
              btn.disabled = false;
            }, 1500);
          }
        })
        .catch(function () {
          btn.textContent = origText;
          btn.disabled = false;
        });
    },

    scrollToBottom: function () {
      var messagesContainer = document.getElementById('stephans-lucy-messages');
      if (messagesContainer) {
        messagesContainer.scrollTop = messagesContainer.scrollHeight;
      }
    }
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () {
      LucyWidget.init();
    });
  } else {
    LucyWidget.init();
  }

  window.StephansLucyWidget = LucyWidget;
})();
