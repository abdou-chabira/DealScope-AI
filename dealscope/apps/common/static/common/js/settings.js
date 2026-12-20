/* Settings page: focus the feedback region on load, disable the submit button while saving. */
(function () {
  'use strict';

  var feedback = document.getElementById('form-feedback');
  if (feedback) feedback.focus();

  var formEl = document.getElementById('settings-form');
  var btn = document.getElementById('save-btn');
  if (!formEl || !btn) return;

  function restore() {
    btn.disabled = false;
    btn.textContent = 'Save settings';
    formEl.removeAttribute('aria-busy');
  }

  formEl.addEventListener('submit', function () {
    // Disable after the browser has collected the form data, so the POST still goes out.
    setTimeout(function () {
      btn.disabled = true;
      btn.textContent = 'Saving\u2026';
      formEl.setAttribute('aria-busy', 'true');
    }, 0);
  });
  window.addEventListener('pageshow', restore);
})();
