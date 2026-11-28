/**
 * Stephan's checkout: Tanzania / Dar es Salaam defaults for NEW addresses.
 *
 * - Country defaults to Tanzania when nothing is selected.
 * - Region defaults to Dar es Salaam once Tanzania's regions are loaded.
 * Only runs on empty (new) address forms; it never overrides a customer's choice
 * or an address that is being edited.
 */
(function () {
  'use strict';

  var DEFAULT_COUNTRY_CODE = 'TZ';
  var DEFAULT_COUNTRY_NAME = 'tanzania';
  var DEFAULT_REGION_NAME = 'dar es salaam';

  function norm(text) {
    return String(text || '').trim().toLowerCase();
  }

  // Odoo 19 renders country options with a `code` attribute (t-att-code); older themes use data-code.
  function optionCode(opt) {
    return norm(opt.getAttribute('code') || opt.getAttribute('data-code'));
  }

  function findOption(select, code, name) {
    return Array.prototype.find.call(select.options, function (opt) {
      if (!opt.value) return false;
      if (code && optionCode(opt) === norm(code)) return true;
      return norm(opt.textContent).indexOf(name) === 0;
    });
  }

  function choose(select, option) {
    if (!option || select.value === option.value) return;
    select.value = option.value;
    select.dispatchEvent(new Event('change', { bubbles: true }));
  }

  function isTanzania(select) {
    var opt = select.options[select.selectedIndex];
    return !!opt && (optionCode(opt) === 'tz' || norm(opt.textContent).indexOf(DEFAULT_COUNTRY_NAME) === 0);
  }

  function initForm(form) {
    if (form.dataset.stephansTzDefaults === '1') return;
    var country = form.querySelector('select[name="country_id"]');
    if (!country) return;
    form.dataset.stephansTzDefaults = '1';

    var street = form.querySelector('input[name="street"]');
    var isNewAddress = !street || !street.value.trim();
    if (!isNewAddress) return;

    var userTouchedRegion = false;

    if (!country.value) {
      choose(country, findOption(country, DEFAULT_COUNTRY_CODE, DEFAULT_COUNTRY_NAME));
    }

    function applyRegionDefault() {
      var state = form.querySelector('select[name="state_id"]');
      if (!state || userTouchedRegion || state.value || !isTanzania(country)) return;
      choose(state, findOption(state, null, DEFAULT_REGION_NAME));
    }

    form.addEventListener('change', function (ev) {
      if (ev.isTrusted && ev.target && ev.target.name === 'state_id') userTouchedRegion = true;
    });

    // Region options are (re)loaded asynchronously after the country changes.
    new MutationObserver(applyRegionDefault).observe(form, { childList: true, subtree: true });
    applyRegionDefault();
  }

  function init() {
    document.querySelectorAll('form').forEach(function (form) {
      if (form.querySelector('select[name="country_id"]') && form.querySelector('select[name="state_id"], input[name="street"]')) {
        initForm(form);
      }
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
