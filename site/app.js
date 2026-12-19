(() => {
  'use strict';

  const section = document.getElementById('nouveautes');
  const buttons = [
    document.getElementById('mode-user'),
    document.getElementById('mode-dev'),
  ];
  const status = document.getElementById('mode-status');
  if (!section) return;

  function setMode(mode) {
    const view = mode === 'dev' ? 'dev' : 'user';
    section.dataset.view = view;
    for (const button of buttons) {
      if (!button) continue;
      button.setAttribute('aria-pressed', String(button.dataset.mode === view));
    }
    if (status) {
      status.textContent = view === 'dev'
        ? 'Mode développeur : diagnostic, journaux et outils techniques — rien de tout cela n’apparaît en usage utilisateur.'
        : 'Lecture utilisateur : les fonctions du quotidien, sans jargon technique.';
    }
  }

  for (const button of buttons) {
    if (!button) continue;
    button.addEventListener('click', () => setMode(button.dataset.mode));
  }
  setMode('user');
})();
