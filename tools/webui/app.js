(() => {
  'use strict';

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const urlParams = new URLSearchParams(window.location.search);

  const ICONS = {
    upload: '#i-upload',
    check: '#i-check',
    sliders: '#i-sliders',
    log: '#i-log',
    iso: '#i-iso',
    refresh: '#i-refresh',
    arrow: '#i-arrow',
    shield: '#i-shield',
    copy: '#i-copy',
    clock: '#i-clock',
    spark: '#i-spark',
    x: '#i-x',
    minus: '#i-minus',
    square: '#i-square',
    alert: '#i-alert',
    bell: '#i-bell',
    info: '#i-info',
  };

  function iconSvg(name, extraClass = '') {
    const href = ICONS[name] || ICONS.spark;
    return `<svg class="icon ${extraClass}" aria-hidden="true"><use href="${href}"/></svg>`;
  }

  const VIEW_INFO = {
    updates: {
      publish: {
        title: 'Publier une mise à jour',
        subtitle: 'Déposez une ISO ou un bundle .raucb ; l’autre fondateur approuve avant diffusion.',
      },
      approvals: {
        title: 'Approbations',
        subtitle: 'Validez ou refusez les mises à jour proposées par l’autre fondateur.',
      },
      suivi: {
        title: 'Suivi des demandes',
        subtitle: 'Progression de l’envoi, de l’approbation et de l’installation sur la box.',
      },
      boxes: {
        title: 'Parc de box',
        subtitle: 'Vos boxes MILES en cartes : état en ligne, version, OTA et actions de contrôle.',
      },
      maj: {
        title: 'Mise à jour du logiciel',
        subtitle: 'Installez la dernière version de Miles Updates directement depuis le logiciel.',
      },
      settings: {
        title: 'Réglages',
        subtitle: 'Compte GitHub, stockage privé et sécurité locale du jeton.',
      },
      journal: {
        title: 'Journal',
        subtitle: 'Historique des actions de cette session.',
      },
    },
    iso: {
      send: {
        title: 'Envoyer une ISO',
        subtitle: 'Vérifiez une image MILES puis déposez-la dans le dépôt privé partagé.',
      },
      settings: {
        title: 'Réglages',
        subtitle: 'Dépôt GitHub privé et jeton d’envoi chiffré localement.',
      },
      journal: {
        title: 'Journal',
        subtitle: 'Historique des actions de cette session.',
      },
    },
  };

  const NAV_ITEMS = {
    updates: [
      { key: 'publish', label: 'Publier', icon: 'upload' },
      { key: 'approvals', label: 'Approbations', icon: 'check', badge: true },
      { key: 'suivi', label: 'Suivi', icon: 'clock' },
      { key: 'boxes', label: 'Boxes', icon: 'shield' },
      { key: 'maj', label: 'Mise à jour', icon: 'refresh' },
      { key: 'settings', label: 'Réglages', icon: 'sliders' },
      { key: 'journal', label: 'Journal', icon: 'log' },
    ],
    iso: [
      { key: 'send', label: 'Envoyer une ISO', icon: 'iso' },
      { key: 'settings', label: 'Réglages', icon: 'sliders' },
      { key: 'journal', label: 'Journal', icon: 'log' },
    ],
  };

  const state = {
    api: null,
    mode: 'updates',
    view: null,
    hasToken: false,
    tokenSaved: false,
    repo: '',
    tokenInfo: null,
    tokenCheckBusy: false,
    pending: [],
    selectedRunId: null,
    decisionBusy: false,
    publishing: false,
    fileKind: null,
    selectedFileValid: false,
    cancelBusy: false,
    polling: false,
    refreshTimer: null,
    refreshInFlight: false,
    isoSending: false,
    isoChecking: false,
    isoCurrentOk: false,
    logLines: [],
    lastNavBadge: -1,
    tracking: [],
    hasActiveTracking: false,
    forceSuiviTab: false,
    lastRequest: null,
    boxUrl: '',
    boxTokenSaved: false,
    boxConfigured: false,
    boxes: [],
    boxesBusy: false,
    boxesPendingRender: false,
    boxesAutoTimer: null,
    selectedBoxIds: [],
    boxEditId: '',
    introDone: true,
    confirmingPublish: false,
    approvalDetails: null,
    approvalDetailsRunId: null,
    downloadBusy: false,
    downloadRunId: null,
    downloadResult: null,
    downloadInfo: '',
    appVersion: '3.5.0',
    appUpdate: null,
    appUpdateBusy: false,
    appUpdateStatus: '',
    appUpdateNotified: '',
  };

  let navBadgeEl = null;
  let activeModal = null;

  // ---------------------------------------------------------------------
  // API bridge (pywebview réel ou mock de prévisualisation)
  // ---------------------------------------------------------------------

  function createPreviewApi(mode) {
    const params = new URLSearchParams(window.location.search);
    const previewMode = params.get('preview') || mode;
    const queue = [];
    let saved = params.get('token') !== '0';
    const now = () => new Date().toLocaleTimeString('fr-FR', { hour12: false });
    const push = (ev) => queue.push(ev);
    const canApprovePreview = params.get('cannot') !== '1';
    const samples = [
      {
        run_id: 2147483001,
        environment_id: 7,
        environment: 'ota-production',
        workflow: 'publish-iso.yml',
        kind: 'iso',
        title: 'Demande de mise à jour ISO',
        created_at: '2026-12-16T09:42:10Z',
        created_text: '16/12/2026 10:42',
        can_approve: canApprovePreview,
        reviewers: ['DripMind', 'IopjklAd'],
        actor: 'DripMind',
      },
      {
        run_id: 2147482944,
        environment_id: 7,
        environment: 'ota-production',
        workflow: 'publish-ab-update.yml',
        kind: 'bundle',
        title: 'Bundle OTA 1.1.1',
        created_at: '2026-12-15T09:12:00Z',
        created_text: '15/12/2026 10:12',
        can_approve: canApprovePreview,
        reviewers: ['DripMind', 'IopjklAd'],
        actor: 'DripMind',
      },
    ];
    let firstRefresh = true;
    let selectedKind = null;
    let trackingRefreshed = false;
    let savedBoxUrl = '';
    let savedBoxToken = false;
    let previewBoxes = [
      {
        id: 'box-demo',
        name: 'MILES Box — Maison',
        local_url: 'http://192.168.1.142:8787',
        remote_url: 'https://miles-demo.ngrok-free.app',
        status_token_saved: true,
        control_token_saved: true,
        online: true,
        active_url: 'http://192.168.1.142:8787',
        latency_ms: 8,
        error: '',
        checked_at: '12:00:00',
        created_at: '',
        status: {
          configured: true,
          installed: '1.1.0',
          slot: 'A',
          available: { version: '1.2.0', notes: 'Miles Update 1.0' },
          downloaded: null,
          pending_reboot: null,
          checked_at: null,
          last_result: { action: 'check', version: '1.2.0', outcome: 'available' },
        },
      },
    ];
    const STATUS_LABELS = {
      awaiting_approval: 'En attente d’approbation',
      approved: 'Approuvée — publication en cours',
      published: 'Manifeste signé et publié',
      box_waiting: 'En attente de la box',
      box_downloading: 'Téléchargement sur la box',
      box_installing: 'Installation sur la box',
      box_reboot_pending: 'Installée — redémarrage planifié',
      box_installed: 'Mise à jour installée',
      rejected: 'Demande refusée',
      failed: 'Échec de la publication',
      cancelled: 'Demande annulée',
    };
    const STATUS_DETAILS = {
      awaiting_approval: 'En attente de l’approbation de l’autre fondateur.',
      approved: 'Approuvée — GitHub Actions signe et publie le manifeste…',
      published: 'Manifeste signé et publié.',
      box_waiting: 'En attente de la box — vérification automatique à 01h/07h/13h/19h, redémarrage à 03h00.',
      box_downloading: 'La box a détecté la mise à jour — téléchargement du bundle en cours.',
      box_installing: 'Bundle téléchargé et vérifié — installation sur le slot inactif en cours.',
      box_reboot_pending: 'Installée sur le slot B — redémarrage planifié à 03h00.',
      box_installed: 'Mise à jour installée et active sur la box.',
      rejected: 'Demande refusée ou publication échouée.',
    };
    const stepsFor = (kind, status) => {
      const terminalDone = kind === 'iso' && status === 'published';
      if (status === 'awaiting_approval') return ['done', 'active', 'idle', 'idle'];
      if (status === 'approved') return ['done', 'done', 'active', 'idle'];
      if (status === 'published') return terminalDone ? ['done', 'done', 'done', 'done'] : ['done', 'done', 'done', 'active'];
      if (['box_waiting', 'box_downloading', 'box_installing', 'box_reboot_pending'].includes(status)) return ['done', 'done', 'done', 'active'];
      if (status === 'box_installed') return ['done', 'done', 'done', 'done'];
      if (['rejected', 'failed', 'cancelled'].includes(status)) return ['done', 'error', 'idle', 'idle'];
      return ['done', 'active', 'idle', 'idle'];
    };
    const isActiveStatus = (kind, status) => !(['box_installed', 'rejected', 'failed', 'cancelled'].includes(status) || (kind === 'iso' && status === 'published'));
    const makeTrackingEntry = (data) => {
      const kind = data.kind || 'bundle';
      const status = data.status || 'awaiting_approval';
      const now = new Date();
      const created = data.created_text || now.toLocaleString('fr-FR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
      return {
        id: data.id || ('demo-' + Math.random().toString(16).slice(2, 10)),
        run_id: data.run_id || 2147483001,
        kind,
        name: data.name || (kind === 'iso' ? 'miles-debian13-autoinstall-20261216-ab7.iso' : 'miles-ab-1.1.1.raucb'),
        version: data.version || (kind === 'iso' ? '1.1.0' : '1.1.1'),
        sha256: data.sha256 || (kind === 'iso' ? isoResult.sha256 : 'a'.repeat(64)),
        size: data.size || (kind === 'iso' ? 872742912 : 937366757),
        size_text: data.size_text || (kind === 'iso' ? '832.3 Mio' : '893.9 Mio'),
        notes: data.notes || '',
        created_at: data.created_at || now.toISOString(),
        created_text: created,
        updated_at: data.updated_at || now.toISOString(),
        status,
        status_label: STATUS_LABELS[status] || status,
        detail: data.detail || STATUS_DETAILS[status] || '',
        steps: stepsFor(kind, status),
        step_labels: kind === 'iso' ? ['Dépôt privé', 'Approbation', 'Signature', 'Publication'] : ['Dépôt privé', 'Approbation', 'Signature', 'Box MILES'],
        active: isActiveStatus(kind, status),
        run_url: '',
        box_checked_at: '',
      };
    };
    const isoResult = {
      ok: true,
      name: 'miles-debian13-autoinstall-20261216-ab7.iso',
      size: 872742912,
      size_text: '832.3 Mio',
      sha256: '58a3d715517f3332f5a95823975949f22bb2f089e77b10db82d92191fbc398b5',
      version: '1.1.0',
      version_text: '1.1.0',
      ab_install: true,
      checks: { preseed: true, payload: true, miles_py: true, ab_install: true, rauc: true, ab_preseed: true },
      errors: [],
    };
    const bundleResult = {
      ok: true,
      name: 'miles-ab-1.1.1.raucb',
      size_text: '893.9 Mio',
      version_text: '1.1.1',
      sha256: '',
      checks: {},
      errors: [],
      ab_install: false,
    };
    const trackingItems = params.get('tracking') === '1' ? [
      makeTrackingEntry({ id: 'demo-bundle', kind: 'bundle', version: '1.1.1', status: 'box_reboot_pending', notes: 'Premier bundle OTA de test', created_text: '16/12/2026 18:40' }),
      makeTrackingEntry({ id: 'demo-iso', kind: 'iso', version: '1.1.0', status: 'awaiting_approval', created_text: '16/12/2026 18:15' }),
    ] : [];
    const activeTracking = () => trackingItems.some((item) => item.active);
    async function selectPreviewFile(kind) {
      selectedKind = kind;
      if (kind === 'iso') {
        push({ type: 'file_checking', kind: 'iso', name: isoResult.name });
        await sleep(650);
        push({
          type: 'file_selected',
          kind: 'iso',
          valid: true,
          name: isoResult.name,
          version: isoResult.version_text,
          subtitle: '832.3 Mio · version 1.1.0 · contrôles OK',
          result: isoResult,
        });
      } else {
        await sleep(120);
        push({
          type: 'file_selected',
          kind: 'bundle',
          valid: true,
          name: bundleResult.name,
          version: bundleResult.version_text,
          subtitle: '893.9 Mio · version 1.1.1 détectée',
          result: bundleResult,
        });
      }
    }
    const api = {
      async bootstrap() {
        let initialView = saved ? (previewMode === 'iso' ? 'send' : 'publish') : 'settings';
        if (saved && previewMode !== 'iso' && activeTracking()) initialView = 'suivi';
        return {
          ok: true,
          mode: previewMode,
          has_token: saved,
          token_saved: saved,
          repo: 'Miles-corp/miles-iso-private',
          initial_view: initialView,
          tracking: trackingItems.slice(),
          has_active_tracking: activeTracking(),
          box_url: savedBoxUrl,
          box_token_saved: savedBoxToken,
          box_configured: !!(savedBoxUrl && savedBoxToken),
          boxes: previewBoxes.slice(),
          welcome: saved
            ? null
            : {
                title: 'Bienvenue dans ' + (previewMode === 'iso' ? 'Miles ISO Drop' : 'Miles Updates'),
                message:
                  previewMode === 'iso'
                    ? 'Enregistrez le dépôt privé et votre jeton dans Réglages pour envoyer une ISO.'
                    : 'Enregistrez votre jeton dans Réglages. Déposez ensuite une ISO ou un bundle .raucb pour lancer une demande d’approbation.',
              },
          version: '3.5.5',
        };
      },
      async check_token() {
        setTimeout(() => {
          if (!saved) {
            push({ type: 'token_info', ok: false, has_token: false, login: '', error: 'Aucun jeton enregistré.' });
            return;
          }
          push({
            type: 'token_info',
            ok: true,
            has_token: true,
            login: params.get('account') || (canApprovePreview ? 'IopjklAd' : 'DripMind'),
            public_access: true,
            private_access: params.get('no_private') !== '1',
            private_read: params.get('no_private') !== '1',
            iso_release_ok: params.get('no_private') !== '1',
            bundle_release_ok: params.get('no_private') !== '1',
            error: '',
          });
        }, 120);
        return { ok: true };
      },
      async open_external_url(url) {
        return { ok: true, url };
      },
      async poll() {
        return queue.splice(0);
      },
      async window_minimize() { return true; },
      async window_toggle_maximize() { return true; },
      async window_toggle_fullscreen() { return true; },
      async window_close() { return true; },
      async save_token(token) {
        if (token) {
          saved = true;
          push({ type: 'log', level: 'success', message: 'Réglages enregistrés : jeton chiffré localement (DPAPI).', time: now() });
          push({ type: 'toast', kind: 'success', title: 'Jeton enregistré', message: 'Chiffré localement avec DPAPI Windows.' });
          return { ok: true, saved: true, has_token: true, token_saved: true };
        }
        push({ type: 'toast', kind: 'info', title: 'Réglages enregistrés', message: 'Le jeton existant est conservé.' });
        return { ok: true, saved: false, has_token: saved, token_saved: saved };
      },
      async save_settings(repo, token) {
        if (token) saved = true;
        push({ type: 'log', level: 'success', message: 'Réglages enregistrés (dépôt ' + (repo || 'Miles-corp/miles-iso-private') + ', jeton chiffré localement).', time: now() });
        push({ type: 'toast', kind: 'success', title: 'Réglages enregistrés', message: 'Dépôt privé et jeton mis à jour.' });
        return { ok: true, repo: repo || 'Miles-corp/miles-iso-private', has_token: saved, token_saved: saved };
      },
      async choose_file() {
        await selectPreviewFile(params.get('kind') || 'iso');
        return { ok: true };
      },
      async choose_bundle() {
        await selectPreviewFile('bundle');
        return { ok: true };
      },
      async publish(version, notes) {
        const kind = selectedKind || params.get('kind') || 'bundle';
        const isIso = kind === 'iso';
        push({ type: 'publish_busy', busy: true });
        push({ type: 'timeline', states: ['active', 'idle', 'idle', 'idle'] });
        const steps = isIso
          ? [
              [20, 20, 'Envoi ISO : 20 %'],
              [45, 45, 'Envoi ISO : 45 %'],
              [70, 70, 'Envoi ISO : 70 %'],
              [88, 88, 'Envoi ISO : 88 %'],
            ]
          : [
              [8, 4, 'Calcul de l’empreinte SHA-256…'],
              [28, 35, 'Envoi du bundle dans le dépôt privé…'],
              [62, 64, 'Envoi du bundle dans le dépôt privé : 64 %'],
              [88, 88, 'Envoi du bundle dans le dépôt privé : 88 %'],
            ];
        (async () => {
          for (const [value, pct, text] of steps) {
            push({ type: 'publish_progress', value, percent: pct, status: { text, tone: 'accent' } });
            await sleep(380);
          }
          push({ type: 'timeline', states: ['done', 'idle', 'idle', 'idle'] });
          push({ type: 'publish_progress', value: 92, percent: 92, status: { text: 'Demande d’approbation en cours…', tone: 'accent' } });
          await sleep(360);
          push({ type: 'timeline', states: ['done', 'active', 'idle', 'idle'] });
          push({ type: 'publish_progress', value: 100, percent: 100, status: { text: 'Demande envoyée — en attente de l’approbation de l’autre fondateur.', tone: 'success' } });
          const ver = isIso ? '1.1.0' : version || '1.1.1';
          const entry = makeTrackingEntry({
            kind: isIso ? 'iso' : 'bundle',
            version: ver,
            name: isIso ? isoResult.name : bundleResult.name,
            sha256: isIso ? isoResult.sha256 : 'a'.repeat(64),
            notes: notes || '',
            status: 'awaiting_approval',
            run_id: isIso ? 2147483002 : 2147483003,
          });
          trackingItems.unshift(entry);
          push({ type: 'publish_success', request: entry, items: trackingItems.slice(), has_active: activeTracking() });
          push({ type: 'tracking', items: trackingItems.slice(), has_active: activeTracking() });
          push({ type: 'log', level: 'success', message: (isIso ? 'ISO ' : 'Bundle ') + ver + ' envoyé ; demande de publication en attente d’approbation (environnement ota-production).', time: now() });
          push({ type: 'toast', kind: 'success', title: 'Demande envoyée', message: (isIso ? 'ISO ' : 'Bundle ') + ver + ' — l’autre fondateur doit maintenant approuver.' });
          push({ type: 'publish_busy', busy: false });
        })();
        return { ok: true };
      },
      async ranger(entryId) {
        const entry = trackingItems.find((item) => item.id === entryId) || trackingItems[0];
        if (!entry) return { ok: false, error: 'Demande introuvable.' };
        push({ type: 'tracking', items: trackingItems.slice(), has_active: activeTracking() });
        return { ok: true, entry, items: trackingItems.slice(), has_active: activeTracking() };
      },
      async refresh_tracking() {
        if (trackingRefreshed) return { ok: true };
        trackingRefreshed = true;
        setTimeout(() => {
          push({ type: 'tracking', items: trackingItems.slice(), has_active: activeTracking() });
          if (params.get('notif') === '1' && trackingItems.length) {
            push({ type: 'notification', kind: 'success', title: 'Demande approuvée', message: 'Bundle OTA 1.1.1 — manifeste signé et publié.' });
          }
        }, 180);
        return { ok: true };
      },
      async save_box_settings(url, token) {
        if (url) savedBoxUrl = url;
        if (token) savedBoxToken = true;
        push({ type: 'toast', kind: 'success', title: 'Suivi box enregistré', message: 'URL et jeton de lecture pris en compte.' });
        return { ok: true, box_url: savedBoxUrl, box_token_saved: savedBoxToken, box_configured: !!(savedBoxUrl && savedBoxToken) };
      },
      async list_boxes() {
        return { ok: true, items: previewBoxes.slice() };
      },
      async check_boxes() {
        setTimeout(() => {
          previewBoxes = previewBoxes.map((b) => ({ ...b, checked_at: now(), online: true }));
          push({ type: 'boxes', items: previewBoxes.slice(), checked_at: now() });
        }, 220);
        return { ok: true, started: true };
      },
      async save_box(name, localUrl, remoteUrl, statusToken, controlToken, boxId) {
        const id = boxId || 'box-' + Math.random().toString(16).slice(2, 10);
        const existing = previewBoxes.find((b) => b.id === id);
        const item = {
          id,
          name: (name || '').trim() || 'Box MILES',
          local_url: (localUrl || '').trim(),
          remote_url: (remoteUrl || '').trim(),
          status_token_saved: !!(statusToken || existing?.status_token_saved),
          control_token_saved: !!(controlToken || existing?.control_token_saved),
          online: existing?.online ?? false,
          active_url: existing?.active_url || '',
          latency_ms: existing?.latency_ms ?? null,
          error: existing?.error || '',
          checked_at: existing?.checked_at || '',
          created_at: existing?.created_at || '',
          status: existing?.status || null,
        };
        if (!item.local_url && !item.remote_url) return { ok: false, error: 'Indiquez au moins une URL.' };
        if (existing) previewBoxes = previewBoxes.map((b) => (b.id === id ? item : b));
        else previewBoxes = previewBoxes.concat([item]);
        setTimeout(() => push({ type: 'boxes', items: previewBoxes.slice(), checked_at: now() }), 160);
        return { ok: true, items: previewBoxes.slice(), id };
      },
      async delete_box(boxId) {
        previewBoxes = previewBoxes.filter((b) => b.id !== boxId);
        return { ok: true, items: previewBoxes.slice() };
      },
      async open_box() {
        return { ok: true };
      },
      async box_action(boxId, action) {
        setTimeout(() => {
          push({ type: 'boxes', items: previewBoxes.slice(), checked_at: now() });
        }, 420);
        return { ok: true, started: true };
      },
      async clear_finished_tracking() {
        for (let i = trackingItems.length - 1; i >= 0; i -= 1) {
          if (!trackingItems[i].active) trackingItems.splice(i, 1);
        }
        push({ type: 'tracking', items: trackingItems.slice(), has_active: activeTracking() });
        return { ok: true, items: trackingItems.slice(), has_active: activeTracking() };
      },
      async intro_done() {
        return { ok: true };
      },
      async cancel() {
        if (!selectedKind) return { ok: false, error: 'Aucun envoi en cours.' };
        push({ type: 'toast', kind: 'info', title: 'Envoi annulé', message: 'Le transfert a été interrompu.' });
        push({ type: 'publish_busy', busy: false });
        return { ok: true };
      },
      async refresh_pending() {
        if (params.get('state') === 'error') {
          setTimeout(() => push({ type: 'pending_error', message: 'GitHub injoignable' }), 200);
          return { ok: true };
        }
        setTimeout(() => {
          const items = params.get('state') === 'empty' ? [] : samples;
          push({ type: 'pending', items, count: items.length, first: firstRefresh, new_ids: [], synced_at: now() });
          firstRefresh = false;
        }, 240);
        return { ok: true };
      },
      async decide(approve, runId) {
        push({ type: 'decision_busy', busy: true });
        setTimeout(() => {
          const label = approve ? 'approuvée' : 'refusée';
          push({ type: 'decision_busy', busy: false });
          push({ type: 'decision_done', run_id: runId, approve, ok: true });
          push({ type: 'log', level: 'success', message: 'Demande ' + label + ' (exécution ' + runId + ').', time: now() });
          push({ type: 'toast', kind: approve ? 'success' : 'info', title: 'Demande ' + label, message: 'Exécution #' + runId + (approve ? ' — le manifeste sera signé, publié puis poussé automatiquement vers les box.' : ' — la demande a été refusée.') });
          push({ type: 'pending', items: samples.filter((s) => s.run_id !== runId), count: Math.max(0, samples.length - 1), first: false, new_ids: [], synced_at: now() });
        }, 700);
        return { ok: true };
      },
      async fetch_request_details(runId, workflow) {
        const item = samples.find((s) => s.run_id === runId) || samples[0];
        const isIso = workflow === 'publish-iso.yml' || item.kind === 'iso';
        setTimeout(() => {
          push({
            type: 'approval_details',
            ok: true,
            run_id: runId,
            kind: isIso ? 'iso' : 'bundle',
            workflow: isIso ? 'publish-iso.yml' : 'publish-ab-update.yml',
            title: item.title,
            status: 'waiting',
            created_at: item.created_at,
            created_text: item.created_text,
            html_url: 'https://github.com/Miles-corp/Milescorp/actions/runs/' + runId,
            asset_id: isIso ? 482026009 : 482026010,
            asset_name: isIso ? 'miles-debian13-autoinstall-20261216-ab8.iso' : 'miles-ab-1.1.1.raucb',
            size: isIso ? 872742912 : 937366757,
            size_text: isIso ? '832.3 Mio' : '893.9 Mio',
            sha256: isIso
              ? 'dae33cd2a3aad1129a11b5e5b818b4a720272cdc1249e252b1600d247d0fdfca'
              : '2495b9c1c3407db94f9b1e7ea57f0dcaad1306a59dba7b8d27f0175172434891',
            checksum_available: true,
            version: isIso ? 'ab8' : '1.1.1',
            tag: isIso ? 'isos' : 'bundles',
          });
        }, 220);
        return { ok: true };
      },
      async download_request(runId, workflow, sandbox) {
        const isIso = workflow === 'publish-iso.yml';
        const name = isIso ? 'miles-debian13-autoinstall-20261216-ab8.iso' : 'miles-ab-1.1.1.raucb';
        push({ type: 'download_busy', busy: true, run_id: runId, sandbox: !!sandbox });
        (async () => {
          for (const pct of [8, 26, 49, 68, 80, 90]) {
            await sleep(260);
            push({
              type: 'download_progress',
              run_id: runId,
              value: pct,
              percent: pct,
              status: {
                text: sandbox ? `Téléchargement sandbox : ${pct} %` : `Téléchargement : ${pct} %`,
                tone: 'accent',
              },
            });
          }
          await sleep(350);
          push({
            type: 'download_progress',
            run_id: runId,
            value: 100,
            percent: 100,
            status: { text: 'Téléchargement terminé.', tone: 'success' },
          });
          push({
            type: 'download_done',
            run_id: runId,
            ok: true,
            asset_name: name,
            path: sandbox
              ? 'C:\\Users\\demo\\AppData\\Local\\MilesUpdates\\sandbox\\demande-demo\\' + name
              : 'C:\\Users\\demo\\Downloads\\Miles Updates\\' + name,
            folder: sandbox
              ? 'C:\\Users\\demo\\AppData\\Local\\MilesUpdates\\sandbox\\demande-demo'
              : 'C:\\Users\\demo\\Downloads\\Miles Updates',
            sandbox: !!sandbox,
            size: isIso ? 872742912 : 937366757,
            size_text: isIso ? '832.3 Mio' : '893.9 Mio',
            sha256: 'dae33cd2a3aad1129a11b5e5b818b4a720272cdc1249e252b1600d247d0fdfca',
            sha256_ok: true,
            defender: sandbox ? 'propre' : 'non_effectue',
            sandbox_launched: false,
            message: sandbox
              ? 'Téléchargé dans un dossier isolé, jamais exécuté automatiquement. Windows Defender : aucune menace detectee. Windows Sandbox n’est pas disponible sur cette édition de Windows.'
              : 'Fichier téléchargé dans Téléchargements, empreinte SHA-256 vérifiée.',
          });
          push({ type: 'download_busy', busy: false, run_id: runId });
        })();
        return { ok: true, started: true };
      },
      async cancel_download() {
        return { ok: false, error: 'Aucun téléchargement en cours.' };
      },
      async open_download_folder(runId) {
        return { ok: true };
      },
      async check_app_update() {
        setTimeout(() => {
          if (params.get('update') === '1') {
            push({
              type: 'app_update',
              available: true,
              current: '3.5.0',
              latest: '3.5.0',
              notes: 'Correctifs et améliorations du suivi et des approbations.',
              size: 4123456,
              size_text: '3.9 Mo',
              url: 'https://github.com/Miles-corp/Milescorp/releases/download/updates/MilesUpdatesApp.zip',
              sha256: 'a'.repeat(64),
            });
          } else {
            push({ type: 'app_update', available: false, current: '3.5.0', latest: '3.5.0', notes: '', size: 0, size_text: '', url: '', sha256: '' });
          }
        }, 220);
        return { ok: true };
      },
      async install_app_update() {
        (async () => {
          for (const pct of [5, 30, 60, 85, 100]) {
            await sleep(320);
            push({
              type: 'app_update_status',
              busy: pct < 100,
              percent: pct,
              text: pct < 100 ? `Téléchargement de la mise à jour : ${pct} %` : 'Mise à jour prête — redémarrage…',
              tone: pct >= 100 ? 'success' : 'accent',
            });
          }
          push({ type: 'app_update_restart', version: '3.5.0', message: 'Le logiciel redémarre pour appliquer la mise à jour.' });
        })();
        return { ok: true, started: true };
      },
      async choose_iso() {
        push({ type: 'checking', name: 'miles-debian13-autoinstall-20261216-ab7.iso' });
        setTimeout(() => {
          const result = Object.assign({}, isoResult, { size: 891234567, size_text: '850.0 Mio', version: '1.2.0', version_text: '1.2.0' });
          push({ type: 'iso_result', result, subtitle: '850.0 Mio · version 1.2.0 · contrôles OK' });
          push({ type: 'log', level: 'success', message: 'ISO vérifiée : ' + result.name + ' (version 1.2.0).', time: now() });
          push({ type: 'toast', kind: 'success', title: 'ISO vérifiée', message: 'Version 1.2.0 · prête à envoyer.' });
        }, 900);
        return { ok: true, started: true };
      },
      async send_iso() {
        push({ type: 'iso_busy', busy: true });
        push({ type: 'iso_progress', value: 0, percent: 0, status: { text: 'Préparation de l’envoi…', tone: 'accent' } });
        (async () => {
          for (const pct of [12, 38, 71, 100]) {
            push({ type: 'iso_progress', value: pct, percent: pct, status: { text: 'Envoi ISO : ' + pct + ' %', tone: 'accent' } });
            await sleep(380);
          }
          push({ type: 'iso_progress', value: 100, percent: 100, status: { text: 'ISO envoyée dans le dépôt privé — Miles-corp/miles-iso-private · release isos · miles-debian13-autoinstall-20261216-ab7.iso', tone: 'success' } });
          push({ type: 'iso_sent', outcome: { repo: 'Miles-corp/miles-iso-private', tag: 'isos', asset: 'miles-debian13-autoinstall-20261216-ab7.iso' }, subtitle: '850.0 Mio · version 1.2.0 · envoyée dans Miles-corp/miles-iso-private' });
          push({ type: 'log', level: 'success', message: 'ISO envoyée : miles-debian13-autoinstall-20261216-ab7.iso → Miles-corp/miles-iso-private (release isos).', time: now() });
          push({ type: 'toast', kind: 'success', title: 'ISO envoyée', message: 'miles-debian13-autoinstall-20261216-ab7.iso · Miles-corp/miles-iso-private · release isos' });
          push({ type: 'iso_busy', busy: false });
        })();
        return { ok: true };
      },
    };
    void api;
    return api;
  }

  function resolveApi() {
    const params = new URLSearchParams(window.location.search);
    const preview = params.get('preview');
    if (preview) return Promise.resolve(createPreviewApi(preview));
    return new Promise((resolve, reject) => {
      if (window.pywebview && window.pywebview.api) {
        resolve(window.pywebview.api);
        return;
      }
      const timer = setTimeout(() => {
        if (window.pywebview && window.pywebview.api) resolve(window.pywebview.api);
        else reject(new Error('API pywebview indisponible'));
      }, 6000);
      window.addEventListener(
        'pywebviewready',
        () => {
          clearTimeout(timer);
          resolve(window.pywebview.api);
        },
        { once: true }
      );
    });
  }

  // ---------------------------------------------------------------------
  // Petits utilitaires UI
  // ---------------------------------------------------------------------

  function nowTime() {
    return new Date().toLocaleTimeString('fr-FR', { hour12: false });
  }

  function showToast(kind, title, message) {
    const stack = $('#toasts');
    if (!stack) return;
    while (stack.children.length >= 3) stack.firstElementChild.remove();
    const normalized = ['success', 'warn', 'error', 'approval'].includes(kind) ? kind : 'info';
    const iconMap = { info: 'info', success: 'check', warn: 'alert', error: 'alert', approval: 'bell' };
    const toast = document.createElement('div');
    toast.className = `toast ${normalized}`;
    toast.setAttribute('role', 'status');

    const iconBox = document.createElement('div');
    iconBox.className = 'toast-icon';
    iconBox.innerHTML = iconSvg(iconMap[normalized]);

    const body = document.createElement('div');
    body.className = 'toast-body';
    const titleEl = document.createElement('div');
    titleEl.className = 'toast-title';
    titleEl.textContent = title || '';
    const msgEl = document.createElement('div');
    msgEl.className = 'toast-msg';
    msgEl.textContent = message || '';
    body.append(titleEl, msgEl);

    const closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'toast-close';
    closeBtn.setAttribute('aria-label', 'Fermer la notification');
    closeBtn.innerHTML = iconSvg('x', 'icon-sm');

    let removed = false;
    const remove = () => {
      if (removed) return;
      removed = true;
      toast.classList.add('leaving');
      setTimeout(() => toast.remove(), 250);
    };
    closeBtn.addEventListener('click', remove);
    toast.append(iconBox, body, closeBtn);
    stack.append(toast);
    setTimeout(remove, 4600);
  }

  function appendLog(level, message, time) {
    const list = $('#log-list');
    if (!list) return;
    const empty = $('#log-empty');
    if (empty) empty.remove();
    const levelName = ['info', 'success', 'warn', 'error'].includes(level) ? level : 'info';
    const stamp = time || nowTime();
    const line = document.createElement('div');
    line.className = `log-line ${levelName}`;
    const timeEl = document.createElement('span');
    timeEl.className = 'log-time';
    timeEl.textContent = stamp;
    const msgEl = document.createElement('span');
    msgEl.className = 'log-msg';
    msgEl.textContent = message;
    line.append(timeEl, msgEl);
    list.append(line);
    while (list.children.length > 600) list.firstElementChild.remove();
    list.scrollTop = list.scrollHeight;
    state.logLines.push(`[${stamp}] ${message}`);
    if (state.logLines.length > 600) state.logLines.shift();
  }

  function setNavBadge(count, pop = false) {
    if (!navBadgeEl) return;
    if (count > 0) {
      navBadgeEl.textContent = String(count);
      navBadgeEl.classList.remove('hidden');
      if (pop && state.lastNavBadge !== count) {
        navBadgeEl.classList.remove('pop');
        void navBadgeEl.offsetWidth;
        navBadgeEl.classList.add('pop');
      }
    } else {
      navBadgeEl.classList.add('hidden');
    }
    state.lastNavBadge = count;
  }

  function showSuiviTab() {
    return (
      state.mode === 'updates' &&
      ((!!state.hasActiveTracking && !state.confirmingPublish) ||
        !!state.forceSuiviTab ||
        state.view === 'suivi')
    );
  }

  function applyNavActive() {
    $$('.nav-item').forEach((btn) => {
      const active = btn.dataset.nav === state.view;
      btn.classList.toggle('active', active);
      if (active) btn.setAttribute('aria-current', 'page');
      else btn.removeAttribute('aria-current');
    });
  }

  function buildNav(mode, opts = {}) {
    const nav = $('#nav');
    if (!nav) return;
    nav.innerHTML = '';
    navBadgeEl = null;
    for (const item of NAV_ITEMS[mode] || []) {
      if (item.key === 'suivi' && !showSuiviTab()) continue;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'nav-item';
      if (item.key === 'suivi' && opts.revealSuivi) btn.classList.add('revealing');
      btn.dataset.nav = item.key;
      btn.innerHTML = iconSvg(item.icon);
      const label = document.createElement('span');
      label.textContent = item.label;
      btn.append(label);
      if (item.key === 'maj') {
        const majBadge = document.createElement('span');
        majBadge.className = 'nav-badge maj hidden';
        majBadge.id = 'nav-maj-badge';
        majBadge.textContent = 'MAJ';
        btn.append(majBadge);
      }
      if (item.badge) {
        const badge = document.createElement('span');
        badge.className = 'nav-badge hidden';
        badge.setAttribute('aria-label', 'demandes en attente');
        btn.append(badge);
        navBadgeEl = badge;
      }
      btn.addEventListener('click', () => switchView(item.key));
      nav.append(btn);
    }
    applyNavActive();
    if (navBadgeEl) {
      const count = state.pending.length;
      if (count > 0) {
        navBadgeEl.textContent = String(count);
        navBadgeEl.classList.remove('hidden');
      } else {
        navBadgeEl.classList.add('hidden');
      }
    }
    const majBadge = document.getElementById('nav-maj-badge');
    if (majBadge) majBadge.classList.toggle('hidden', !(state.appUpdate && state.appUpdate.available));
  }

  function applyMode(mode) {
    document.body.dataset.mode = mode;
    $$('[data-mode]').forEach((el) => {
      if (el === document.body) return;
      const m = el.dataset.mode;
      if (m !== 'both' && m !== mode) el.remove();
    });
  }

  function switchView(key, animate = true) {
    const info = (VIEW_INFO[state.mode] || {})[key];
    if (!info) return;
    if (state.view === key) return;
    const prevView = state.view;
    state.view = key;
    $$('.view').forEach((view) => {
      const active = view.dataset.view === key;
      view.classList.toggle('active', active);
      view.setAttribute('aria-hidden', active ? 'false' : 'true');
    });
    applyNavActive();
    const titleEl = $('#page-title');
    const subEl = $('#page-subtitle');
    if (titleEl && subEl) {
      if (animate) {
        titleEl.style.opacity = '0';
        subEl.style.opacity = '0';
        titleEl.style.transform = 'translateY(5px)';
        subEl.style.transform = 'translateY(5px)';
        setTimeout(() => {
          titleEl.textContent = info.title;
          subEl.textContent = info.subtitle;
          titleEl.style.opacity = '';
          subEl.style.opacity = '';
          titleEl.style.transform = '';
          subEl.style.transform = '';
        }, 120);
      } else {
        titleEl.textContent = info.title;
        subEl.textContent = info.subtitle;
      }
    }
    if (key === 'journal') {
      const list = $('#log-list');
      if (list) list.scrollTop = list.scrollHeight;
    }
    if (key === 'suivi') {
      renderTracking();
    }
    if (key === 'boxes') {
      renderBoxes();
      if (state.boxes.length) requestBoxesRefresh();
    }
    if (key === 'maj') {
      renderAppUpdateUI();
      if (!state.appUpdateBusy) onCheckAppUpdate();
    }
    if (prevView === 'suivi' && key !== 'suivi' && !state.hasActiveTracking) {
      // Rien à suivre : l'onglet Suivi se masque en quittant sa vue.
      state.forceSuiviTab = false;
      buildNav(state.mode);
    }
  }

  function updateConnection() {
    const card = $('#connection-card');
    if (!card) return;
    card.classList.remove('ok', 'warn', 'off');
    const info = state.mode === 'updates' && state.tokenInfo && state.tokenInfo.ok ? state.tokenInfo : null;
    if (state.hasToken) {
      card.classList.add('ok');
      $('#conn-title').textContent = 'Connecté';
      const login = info && info.login ? ` · ${info.login}` : '';
      $('#conn-sub').textContent =
        state.mode === 'iso' ? state.repo.split('/').pop() || state.repo || 'Dépôt privé' : 'Jeton GitHub actif' + login;
    } else {
      card.classList.add('warn');
      $('#conn-title').textContent = 'Jeton requis';
      $('#conn-sub').textContent = 'Ouvrir Réglages';
    }
    const feedbackSelector = state.mode === 'iso' ? '#iso-settings-feedback' : '#updates-token-feedback';
    const feedback = $(feedbackSelector);
    if (feedback) {
      if (state.mode === 'updates' && state.tokenInfo) {
        if (state.tokenInfo.has_token === false) {
          feedback.textContent = 'Aucun jeton enregistré.';
          feedback.className = 'feedback';
        } else if (state.tokenInfo.ok) {
          const okPrivate = !!(state.tokenInfo.private_access && state.tokenInfo.private_read && state.tokenInfo.iso_release_ok);
          feedback.textContent = `Connecté : ${state.tokenInfo.login} — ` + (okPrivate ? 'dépôt privé et releases accessibles.' : 'accès au dépôt privé incomplet (vérifiez le jeton).');
          feedback.className = 'feedback ' + (okPrivate ? 'ok' : 'error');
        } else {
          feedback.textContent = 'Jeton invalide : ' + (state.tokenInfo.error || 'vérification impossible');
          feedback.className = 'feedback error';
        }
      } else if (state.tokenSaved) {
        feedback.textContent = 'Jeton enregistré localement (DPAPI).';
        feedback.className = 'feedback ok';
      } else {
        feedback.textContent = 'Aucun jeton enregistré.';
        feedback.className = 'feedback';
      }
    }
    const tokenAccount = $('#token-account');
    if (tokenAccount && state.mode === 'updates') {
      if (!state.hasToken) tokenAccount.textContent = 'Compte GitHub : aucun jeton enregistré.';
      else if (state.tokenInfo && state.tokenInfo.ok) {
        tokenAccount.textContent =
          `Compte GitHub : ${state.tokenInfo.login}` +
          (state.tokenInfo.private_access && state.tokenInfo.private_read && state.tokenInfo.iso_release_ok
            ? ' · dépôt privé OK'
            : ' · accès dépôt privé incomplet');
      } else if (state.tokenInfo && state.tokenInfo.error) {
        tokenAccount.textContent = 'Compte GitHub : ' + state.tokenInfo.error;
      } else {
        tokenAccount.textContent = 'Compte GitHub : vérification…';
      }
    }
  }

  function selectedPendingItem() {
    if (state.selectedRunId === null) return null;
    return state.pending.find((item) => item.run_id === state.selectedRunId) || null;
  }

  function updateApproveNote(item) {
    const note = $('#approval-approve-note');
    if (!note) return;
    if (!item) {
      note.hidden = true;
      note.textContent = '';
      return;
    }
    if (item.can_approve === false) {
      const reviewers = Array.isArray(item.reviewers) && item.reviewers.length ? item.reviewers.join(' ou ') : 'l’autre fondateur';
      const login = state.tokenInfo && state.tokenInfo.login ? ` (connecté : ${state.tokenInfo.login})` : '';
      note.hidden = false;
      note.textContent = `Approbation réservée à ${reviewers}${login}. Le fichier reste téléchargeable ci-dessous ; vous pouvez aussi ouvrir la demande sur GitHub.`;
    } else {
      note.hidden = true;
      note.textContent = '';
    }
  }

  function applyTokenInfo(ev) {
    if (state.mode !== 'updates') return;
    state.tokenInfo = ev || null;
    const accountEl = $('#approvals-account');
    if (accountEl) {
      if (ev && ev.has_token === false) {
        accountEl.textContent = 'Compte GitHub : aucun jeton enregistré.';
      } else if (ev && ev.login) {
        const bits = [`Compte GitHub : ${ev.login}`];
        if (ev.ok === false) bits.push('vérification impossible');
        else if (!(ev.private_access && ev.private_read && ev.iso_release_ok)) bits.push('accès dépôt privé incomplet');
        else bits.push('dépôt privé OK');
        accountEl.textContent = bits.join(' · ');
      } else if (ev && ev.error) {
        accountEl.textContent = 'Compte GitHub : ' + ev.error;
      } else {
        accountEl.textContent = 'Compte GitHub : vérification…';
      }
    }
    updateConnection();
    const selected = selectedPendingItem();
    updateApproveNote(selected);
    if (state.selectedRunId === null) renderApprovals();
  }

  function setStatusText(elementId, text, tone = '') {
    const el = $(elementId);
    if (!el) return;
    el.textContent = text || '';
    el.className = `status-text ${tone || ''}`.trim();
  }

  function applyProgress(kind, value, percent, status, tone) {
    const progressEl = $(kind === 'publish' ? '#publish-progress' : '#iso-progress');
    const barEl = $(kind === 'publish' ? '#publish-bar' : '#iso-bar');
    const statusId = kind === 'publish' ? '#publish-status' : '#iso-status';
    const percentId = kind === 'publish' ? '#publish-percent' : '#iso-percent';
    const clamped = Math.max(0, Math.min(100, Number(value) || 0));
    if (progressEl) {
      progressEl.classList.remove('running', 'success', 'error');
      if (tone === 'success') progressEl.classList.add('success');
      else if (tone === 'danger') progressEl.classList.add('error');
      else if (clamped > 0 && clamped < 100) progressEl.classList.add('running');
    }
    if (barEl) barEl.style.width = `${clamped}%`;
    if (status) setStatusText(statusId, status.text, status.tone || '');
    const pctEl = $(percentId);
    if (pctEl) pctEl.textContent = percent === null || percent === undefined ? '' : `${Math.round(percent)} %`;
  }

  // ---------------------------------------------------------------------
  // Timelines, bundle, approbations, ISO
  // ---------------------------------------------------------------------

  function setTimeline(states) {
    const items = $$('#publish-timeline li');
    items.forEach((li, index) => {
      const raw = (states && states[index]) || 'idle';
      const st = ['idle', 'active', 'done', 'error'].includes(raw) ? raw : 'idle';
      li.classList.remove('idle', 'active', 'done', 'error');
      li.classList.add(st);
      const node = $('.node', li);
      if (!node) return;
      if (st === 'done') node.innerHTML = iconSvg('check', 'icon-sm');
      else if (st === 'error') node.textContent = '!';
      else node.textContent = String(index + 1);
    });
  }

  const TIMELINE_TEXT = {
    bundle: [
      ['Dépôt privé', 'Le bundle signé reste dans le dépôt privé, jamais public.'],
      ['Approbation', 'L’autre fondateur valide ou refuse depuis son écran.'],
      ['Signature', 'Après accord, GitHub Actions signe le manifeste public.'],
      ['Box MILES', 'Installation dans le slot inactif, redémarrage planifié.'],
    ],
    iso: [
      ['Dépôt privé', 'L’ISO vérifiée reste dans le dépôt privé, jamais publique.'],
      ['Approbation', 'L’autre fondateur valide la demande de mise à jour.'],
      ['Signature', 'Après accord, GitHub Actions signe le manifeste ISO public.'],
      ['Publication', 'L’ISO reste téléchargeable dans le dépôt privé.'],
    ],
  };

  function updateTimelineKind(kind) {
    const texts = TIMELINE_TEXT[kind === 'iso' ? 'iso' : 'bundle'];
    $$('#publish-timeline li').forEach((li, index) => {
      const strong = $('strong', li);
      const para = $('p', li);
      if (strong && texts[index]) strong.textContent = texts[index][0];
      if (para && texts[index]) para.textContent = texts[index][1];
    });
  }

  function publishDefaultLabel() {
    if (state.fileKind === 'iso') return 'Envoyer l’ISO et demander l’approbation';
    if (state.fileKind === 'bundle') return 'Envoyer le bundle';
    return 'Envoyer et demander l’approbation';
  }

  function setPublishBusy(busy) {
    state.publishing = !!busy;
    if (!busy) state.cancelBusy = false;
    const btn = $('#publish-btn');
    if (btn) {
      btn.disabled = !!busy || !state.selectedFileValid;
      const label = $('.btn-label', btn);
      if (label) label.textContent = busy ? 'Envoi en cours…' : publishDefaultLabel();
    }
    const cancelBtn = $('#cancel-btn');
    if (cancelBtn) {
      cancelBtn.hidden = !busy;
      cancelBtn.disabled = !busy || state.cancelBusy;
      cancelBtn.textContent = state.cancelBusy ? 'Annulation…' : 'Annuler l’envoi';
    }
    const dz = $('#bundle-drop');
    if (dz) dz.classList.toggle('busy', !!busy);
  }

  function renderPublishPlaceholder(title, subtitle, tone = '') {
    const area = $('#bundle-result');
    if (!area) return;
    area.innerHTML = '';
    const box = document.createElement('div');
    box.className = 'placeholder-box';
    const strong = document.createElement('strong');
    strong.textContent = title;
    const span = document.createElement('span');
    span.textContent = subtitle;
    if (tone === 'accent') strong.style.color = 'var(--accent-soft)';
    box.append(strong, span);
    area.append(box);
  }

  function renderPublishResult(ev) {
    const area = $('#bundle-result');
    if (!area) return;
    area.innerHTML = '';
    const valid = !!ev.valid;
    const kind = ev.kind || 'bundle';
    const result = ev.result || {};
    const box = document.createElement('div');
    box.className = `result-box ${valid ? 'ok' : 'bad'}`;

    const head = document.createElement('div');
    head.className = 'result-head';
    const orb = document.createElement('div');
    orb.className = 'result-orb';
    orb.innerHTML = iconSvg(valid ? 'check' : 'x');
    const headText = document.createElement('div');
    headText.className = 'result-head-text';
    const strong = document.createElement('strong');
    if (valid) {
      strong.textContent = kind === 'iso' ? 'ISO complète — prête à envoyer' : 'Bundle OTA prêt à être envoyé';
    } else {
      strong.textContent = kind === 'iso' ? 'ISO refusée' : 'Fichier refusé';
    }
    const span = document.createElement('span');
    const fileName = result.name || ev.name || 'Fichier';
    const sizeText = result.size_text || '';
    span.textContent = sizeText ? `${fileName} · ${sizeText}` : fileName;
    headText.append(strong, span);
    head.append(orb, headText);
    box.append(head);

    if (valid) {
      const chips = document.createElement('div');
      chips.className = 'chip-row';
      const version = result.version_text || result.version || ev.version || '—';
      chips.append(makeChip(`Version ${version}`, 'cyan'));
      if (kind === 'iso') {
        const checks = result.checks && typeof result.checks === 'object' ? result.checks : {};
        const abPreseed = checks.ab_preseed !== undefined ? !!checks.ab_preseed : !!result.ab_install;
        if (result.ab_install || checks.ab_preseed) {
          const abOk = !!result.ab_install && abPreseed;
          chips.append(makeChip(abOk ? 'A/B prêt' : 'A/B partiel', abOk ? 'green' : 'gold'));
        }
        if (checks.rauc) chips.append(makeChip('RAUC', 'green'));
        if (checks.preseed) chips.append(makeChip('Preseed', 'green'));
        if (checks.payload) chips.append(makeChip('Payload', 'green'));
      } else {
        chips.append(makeChip('Bundle OTA', 'green'));
      }
      box.append(chips);
      if (result.sha256) {
        const shaBlock = document.createElement('div');
        shaBlock.className = 'sha-block';
        const label = document.createElement('span');
        label.className = 'sha-label';
        label.textContent = 'SHA-256';
        const shaBox = document.createElement('div');
        shaBox.className = 'sha-box';
        shaBox.textContent = result.sha256;
        shaBlock.append(label, shaBox);
        box.append(shaBlock);
      }
    } else {
      const errors = Array.isArray(result.errors) && result.errors.length ? result.errors : [ev.subtitle || 'Fichier refusé'];
      const list = document.createElement('ul');
      list.className = 'error-list';
      for (const err of errors.slice(0, 6)) {
        const li = document.createElement('li');
        li.textContent = `• ${err}`;
        list.append(li);
      }
      box.append(list);
    }
    area.append(box);
  }

  function applyFileChecking(ev) {
    const dz = $('#bundle-drop');
    const title = $('#bundle-drop-title');
    const sub = $('#bundle-drop-sub');
    state.fileKind = 'iso';
    state.selectedFileValid = false;
    if (dz) {
      dz.classList.remove('valid', 'invalid');
      dz.classList.add('busy');
    }
    if (title) title.textContent = ev.name || 'Analyse de l’ISO…';
    if (sub) sub.textContent = 'Analyse de l’ISO en cours…';
    const versionInput = $('#bundle-version');
    if (versionInput) {
      versionInput.value = '';
      versionInput.disabled = true;
    }
    const hint = $('#bundle-version-hint');
    if (hint) hint.textContent = 'Version lue dans l’ISO';
    renderPublishPlaceholder('Analyse en cours', 'Lecture de la structure ISO et calcul de l’empreinte…', 'accent');
    updateTimelineKind('iso');
    applyProgress('publish', 0, null, { text: `Analyse de ${ev.name || 'l’ISO'}…`, tone: 'accent' }, 'accent');
    setPublishBusy(false);
  }

  function applyFileSelection(ev) {
    const dz = $('#bundle-drop');
    const title = $('#bundle-drop-title');
    const sub = $('#bundle-drop-sub');
    if (!dz || !title || !sub) return;
    const kind = ev.kind || 'bundle';
    state.fileKind = kind;
    state.selectedFileValid = !!ev.valid;
    dz.classList.remove('valid', 'invalid', 'busy');
    dz.classList.add(ev.valid ? 'valid' : 'invalid');
    title.textContent = ev.name || (ev.valid ? 'Fichier sélectionné' : 'Fichier refusé');
    sub.textContent = ev.subtitle || '';
    const versionInput = $('#bundle-version');
    const hint = $('#bundle-version-hint');
    if (kind === 'iso') {
      if (versionInput) {
        versionInput.value = ev.version || (ev.result && ev.result.version_text) || '';
        versionInput.disabled = true;
        versionInput.placeholder = 'détectée';
      }
      if (hint) hint.textContent = 'Version lue dans l’ISO';
    } else if (kind === 'bundle') {
      if (versionInput) {
        versionInput.disabled = false;
        versionInput.placeholder = '1.1.1';
        if (ev.valid) versionInput.value = ev.version || (ev.result && ev.result.version_text) || '';
        else versionInput.value = '';
      }
      if (hint) hint.textContent = 'miles-ab-X.Y.Z.raucb';
    } else if (versionInput) {
      versionInput.value = '';
      versionInput.disabled = true;
    }
    renderPublishResult(ev);
    updateTimelineKind(kind);
    if (ev.valid) {
      applyProgress('publish', 0, null, { text: 'Prêt à envoyer pour approbation.', tone: '' }, '');
    } else {
      applyProgress('publish', 0, null, { text: ev.subtitle || 'Fichier refusé.', tone: 'danger' }, 'danger');
    }
    setPublishBusy(state.publishing);
  }

  function applyBundleSelection(ev) {
    applyFileSelection(Object.assign({ kind: 'bundle' }, ev));
  }

  function updateDecisionButtons() {
    const selected = selectedPendingItem();
    const hasSel = !!selected;
    const canApprove = !!(selected && selected.can_approve !== false);
    const label = $('#selected-label');
    if (label) {
      if (!hasSel) label.textContent = 'Aucune publication sélectionnée';
      else if (canApprove) label.textContent = `Exécution #${selected.run_id} sélectionnée`;
      else {
        const reviewers = Array.isArray(selected.reviewers) && selected.reviewers.length ? selected.reviewers.join(' ou ') : 'l’autre fondateur';
        label.textContent = `Exécution #${selected.run_id} — approbation réservée à ${reviewers} · téléchargement possible`;
      }
      label.classList.toggle('muted', !hasSel || !canApprove);
    }
    const disabled = !hasSel || state.decisionBusy || !canApprove;
    const approve = $('#approve-btn');
    const refuse = $('#refuse-btn');
    if (approve) {
      approve.disabled = disabled;
      const kind = selected ? (selected.kind || (selected.workflow === 'publish-iso.yml' ? 'iso' : 'bundle')) : 'bundle';
      const labelSpan = approve.querySelector('span');
      if (labelSpan) labelSpan.textContent = kind === 'bundle' ? 'Approuver et pousser' : 'Approuver';
      approve.title = kind === 'bundle'
        ? 'Approuver le bundle : publication puis poussée automatique vers les box configurées'
        : 'Approuver la publication de l’ISO';
    }
    if (refuse) refuse.disabled = disabled;
    updateApproveNote(selected);
    updateApprovalDownloadButtons();
  }

  // ---------------------------------------------------------------------
  // Détails d'une demande : inspection, téléchargement, sandbox
  // ---------------------------------------------------------------------

  function updateApprovalDownloadButtons() {
    const hasSel = state.selectedRunId !== null && state.pending.some((i) => i.run_id === state.selectedRunId);
    const details = state.approvalDetails;
    const ready = !!(hasSel && details && details.run_id === state.selectedRunId && details.asset_id);
    const dbtn = $('#approval-download-btn');
    const sbtn = $('#approval-sandbox-btn');
    if (dbtn) dbtn.disabled = !ready || state.downloadBusy;
    if (sbtn) sbtn.disabled = !ready || state.downloadBusy;
    const cbtn = $('#approval-cancel-download-btn');
    if (cbtn) cbtn.hidden = !state.downloadBusy;
    const obtn = $('#approval-open-folder-btn');
    if (obtn) obtn.hidden = !(state.downloadResult && state.downloadResult.run_id === state.selectedRunId);
  }

  function renderApprovalDetailsPlaceholder(text, tone = '') {
    const card = $('#approval-details-card');
    if (card) card.hidden = false;
    const ghBtn = $('#approval-github-btn');
    if (ghBtn) ghBtn.hidden = true;
    const grid = $('#approval-details');
    if (!grid) return;
    grid.innerHTML = '';
    const ph = document.createElement('div');
    ph.className = 'approval-details-placeholder';
    if (tone === 'danger') ph.style.color = 'var(--red)';
    ph.textContent = text;
    grid.append(ph);
    updateApprovalDownloadButtons();
  }

  function renderApprovalDetails(details) {
    if (!details) return;
    const card = $('#approval-details-card');
    if (card) card.hidden = false;
    const kindEl = $('#approval-detail-kind');
    const kind = details.kind === 'iso' ? 'iso' : 'bundle';
    if (kindEl) {
      kindEl.textContent = kind === 'iso' ? 'ISO' : 'Bundle OTA';
      kindEl.className = `chip ${kind === 'iso' ? 'cyan' : 'green'}`;
    }
    const grid = $('#approval-details');
    if (!grid) return;
    grid.innerHTML = '';
    const rows = [
      ['Demande', `Exécution #${details.run_id}` + (details.created_text ? ` · ${details.created_text}` : ''), false, false],
      ['Fichier', details.asset_name || '—', false, false],
      ['Type', kind === 'iso' ? 'ISO MILES — flash manuel sur clé USB (pas de flash automatique)' : 'Bundle OTA — mise à jour en ligne automatique de la box', false, true],
      ['Taille', details.size_text || '—', false, false],
      ['Version', details.version || '—', false, false],
    ];
    if (details.sha256) {
      rows.push(['SHA-256', details.sha256, true, true]);
    } else {
      rows.push(['SHA-256', details.checksum_available === false ? 'Empreinte absente du dépôt privé' : '—', false, true]);
    }
    for (const [label, value, mono, wide] of rows) {
      const row = document.createElement('div');
      row.className = 'approval-detail-row' + (wide ? ' wide' : '');
      const lab = document.createElement('span');
      lab.className = 'approval-detail-label';
      lab.textContent = label;
      const val = document.createElement('span');
      val.className = 'approval-detail-value' + (mono ? ' mono' : '');
      val.textContent = value;
      row.append(lab, val);
      grid.append(row);
    }
    const ghBtn = $('#approval-github-btn');
    if (ghBtn) ghBtn.hidden = !details.html_url;
    updateApproveNote(selectedPendingItem());
    updateApprovalDownloadButtons();
  }

  function requestApprovalDetails(item) {
    if (!item) return;
    const card = $('#approval-details-card');
    if (card) card.hidden = false;
    const kindEl = $('#approval-detail-kind');
    if (kindEl) {
      const kind = item.kind || (item.workflow === 'publish-iso.yml' ? 'iso' : 'bundle');
      kindEl.textContent = kind === 'iso' ? 'ISO' : 'Bundle OTA';
      kindEl.className = `chip ${kind === 'iso' ? 'cyan' : 'green'}`;
    }
    if (state.approvalDetails && state.approvalDetails.run_id === item.run_id) {
      renderApprovalDetails(state.approvalDetails);
      return;
    }
    state.approvalDetailsRunId = item.run_id;
    renderApprovalDetailsPlaceholder('Chargement des détails du fichier dans le dépôt privé…');
    if (state.api && state.api.fetch_request_details) {
      state.api.fetch_request_details(item.run_id, item.workflow).catch(() => {});
    } else {
      renderApprovalDetailsPlaceholder('Détails indisponibles avec cette version du service local.', 'danger');
    }
  }

  function resetApprovalSelectionState() {
    state.approvalDetails = null;
    state.approvalDetailsRunId = null;
    state.downloadResult = null;
    state.downloadInfo = '';
    const card = $('#approval-details-card');
    if (card) card.hidden = true;
    const ghBtn = $('#approval-github-btn');
    if (ghBtn) ghBtn.hidden = true;
    const note = $('#approval-approve-note');
    if (note) {
      note.hidden = true;
      note.textContent = '';
    }
    const wrap = $('#approval-download-progress-wrap');
    if (wrap) wrap.hidden = true;
    const info = $('#approval-download-info');
    if (info) {
      info.textContent = '';
      info.className = 'feedback';
    }
    const bar = $('#approval-download-bar');
    if (bar) bar.style.width = '0%';
    const pct = $('#approval-download-percent');
    if (pct) pct.textContent = '';
    const st = $('#approval-download-status');
    if (st) {
      st.textContent = '';
      st.className = 'status-text';
    }
    updateApprovalDownloadButtons();
  }

  function applyDownloadProgress(ev) {
    if (ev.run_id !== state.selectedRunId) return;
    const wrap = $('#approval-download-progress-wrap');
    if (wrap) wrap.hidden = false;
    const prog = $('#approval-download-progress');
    const bar = $('#approval-download-bar');
    const st = $('#approval-download-status');
    const pct = $('#approval-download-percent');
    const value = Math.max(0, Math.min(100, Number(ev.value) || 0));
    if (bar) bar.style.width = `${value}%`;
    if (prog) {
      prog.classList.remove('running', 'success', 'error');
      const tone = ev.status ? ev.status.tone : '';
      if (tone === 'success') prog.classList.add('success');
      else if (tone === 'danger') prog.classList.add('error');
      else prog.classList.add('running');
    }
    if (st) {
      st.textContent = ev.status ? ev.status.text || '' : '';
      st.className = `status-text ${ev.status && ev.status.tone ? ev.status.tone : ''}`.trim();
    }
    if (pct) pct.textContent = ev.percent === null || ev.percent === undefined ? '' : `${Math.round(ev.percent)} %`;
  }

  function renderDownloadDone(ev) {
    const info = $('#approval-download-info');
    const parts = [];
    if (ev.message) parts.push(ev.message);
    if (ev.path) parts.push(`Fichier : ${ev.path}`);
    if (ev.sha256) parts.push(`SHA-256 ${ev.sha256_ok === false ? 'INCORRECT' : 'vérifié'}.`);
    if (ev.sandbox && ev.defender) parts.push(`Windows Defender : ${ev.defender}.`);
    if (ev.path) parts.push('Le fichier n’est jamais exécuté automatiquement ; double-cliquez sur l’ISO pour la monter en lecture seule si besoin.');
    if (info) {
      info.textContent = parts.join(' ');
      const bad = ev.sha256_ok === false || ev.defender === 'menace';
      info.className = 'feedback ' + (bad ? 'error' : ev.sha256_ok || ev.sandbox ? 'ok' : '');
    }
  }

  async function onApprovalDownload(sandbox) {
    const item = state.pending.find((i) => i.run_id === state.selectedRunId);
    if (!item || state.downloadBusy) return;
    if (!state.api || !state.api.download_request) {
      showToast('warn', 'Téléchargement indisponible', 'Service local trop ancien.');
      return;
    }
    state.downloadResult = null;
    state.downloadInfo = '';
    const info = $('#approval-download-info');
    if (info) {
      info.textContent = '';
      info.className = 'feedback';
    }
    const wrap = $('#approval-download-progress-wrap');
    if (wrap) wrap.hidden = false;
    applyDownloadProgress({
      run_id: item.run_id,
      value: 0,
      percent: 0,
      status: {
        text: sandbox ? 'Préparation du téléchargement en sandbox…' : 'Préparation du téléchargement…',
        tone: 'accent',
      },
    });
    try {
      const res = await state.api.download_request(item.run_id, item.workflow, !!sandbox);
      if (res && res.ok === false) {
        if (res.open_view) switchView(res.open_view);
        if (res.error) showToast('warn', 'Téléchargement impossible', res.error);
      }
    } catch (_err) {
      showToast('error', 'Téléchargement impossible', 'Impossible de contacter le service local.');
    }
  }

  async function onCancelApprovalDownload() {
    if (!state.api || !state.api.cancel_download) return;
    try {
      const res = await state.api.cancel_download();
      if (res && res.ok === false && res.error) showToast('info', 'Annulation', res.error);
    } catch (_err) {
      /* ignore */
    }
  }

  async function onOpenApprovalFolder() {
    if (!state.api || !state.api.open_download_folder || state.selectedRunId === null) return;
    try {
      const res = await state.api.open_download_folder(state.selectedRunId);
      if (res && res.ok === false && res.error) showToast('warn', 'Ouverture impossible', res.error);
    } catch (_err) {
      showToast('error', 'Ouverture impossible', 'Impossible de contacter le service local.');
    }
  }

  async function onOpenRequestOnGitHub() {
    const url = state.approvalDetails && state.approvalDetails.html_url;
    if (!url) return;
    try {
      if (state.api && state.api.open_external_url) {
        const res = await state.api.open_external_url(url);
        if (res && res.ok === false && res.error) showToast('warn', 'Ouverture impossible', res.error);
      } else {
        window.open(url, '_blank', 'noopener');
      }
    } catch (_err) {
      showToast('error', 'Ouverture impossible', 'Impossible d’ouvrir le navigateur.');
    }
  }

  function renderApprovals() {
    const list = $('#approvals-list');
    if (!list) return;
    const scrollTop = list.scrollTop;
    list.innerHTML = '';
    if (!state.pending.length) {
      const empty = document.createElement('div');
      empty.className = 'empty-state';
      empty.innerHTML = `<div class="empty-orb">${iconSvg('check')}</div><strong>Tout est à jour</strong><span></span>`;
      const emptyText = empty.querySelector('span');
      if (emptyText) {
        const login = state.tokenInfo && state.tokenInfo.login ? ` pour le compte ${state.tokenInfo.login}` : '';
        emptyText.textContent = `Aucune mise à jour n’attend votre approbation${login}.`;
      }
      list.append(empty);
      state.selectedRunId = null;
      resetApprovalSelectionState();
      updateDecisionButtons();
      return;
    }
    for (const item of state.pending) {
      const row = document.createElement('button');
      row.type = 'button';
      row.className = 'approval-row' + (item.run_id === state.selectedRunId ? ' selected' : '');
      row.setAttribute('role', 'option');
      row.setAttribute('aria-selected', item.run_id === state.selectedRunId ? 'true' : 'false');

      const top = document.createElement('div');
      top.className = 'row-top';
      const runId = document.createElement('span');
      runId.className = 'run-id';
      runId.textContent = `Exécution #${item.run_id}`;
      const kind = item.kind || (item.workflow === 'publish-iso.yml' ? 'iso' : 'bundle');
      const kindChip = document.createElement('span');
      kindChip.className = `chip ${kind === 'iso' ? 'cyan' : 'green'}`;
      kindChip.textContent = kind === 'iso' ? 'ISO' : 'Bundle OTA';
      const env = document.createElement('span');
      env.className = 'chip gold';
      env.textContent = item.environment || 'ota-production';
      const date = document.createElement('span');
      date.className = 'row-date';
      date.textContent = item.created_text || '';
      top.append(runId, kindChip, env);
      if (item.can_approve === false) {
        const readOnlyChip = document.createElement('span');
        readOnlyChip.className = 'chip gold';
        readOnlyChip.textContent = 'Téléchargement seul';
        top.append(readOnlyChip);
      }
      top.append(date);

      const title = document.createElement('div');
      title.className = 'row-title';
      title.textContent = item.title || `Exécution ${item.run_id}`;
      const sub = document.createElement('div');
      sub.className = 'row-sub';
      if (item.can_approve === false) {
        const reviewers = Array.isArray(item.reviewers) && item.reviewers.length ? item.reviewers.join(' ou ') : 'un autre compte';
        sub.textContent = `En attente d’approbation par ${reviewers} — fichier téléchargeable dès maintenant.`;
      } else {
        sub.textContent = 'En attente de votre approbation ou de votre refus.';
      }
      row.append(top, title, sub);
      row.addEventListener('click', () => {
        if (state.selectedRunId === item.run_id) return;
        state.selectedRunId = item.run_id;
        resetApprovalSelectionState();
        renderApprovals();
        requestApprovalDetails(item);
      });
      list.append(row);
    }
    list.scrollTop = scrollTop;
    updateDecisionButtons();
  }

  function updatePending(ev) {
    state.pending = Array.isArray(ev.items) ? ev.items : [];
    state.refreshInFlight = false;
    const refreshBtn = $('#refresh-btn');
    if (refreshBtn) refreshBtn.disabled = false;
    const count = state.pending.length;
    const newIds = Array.isArray(ev.new_ids) ? ev.new_ids : [];
    setNavBadge(count, newIds.length > 0 && !ev.first);
    const badge = $('#pending-badge');
    if (badge) badge.textContent = String(count);
    const syncState = $('#sync-state');
    if (syncState) syncState.classList.remove('error');
    const syncText = $('#approvals-sync');
    if (syncText) syncText.textContent = `Synchronisé à ${ev.synced_at || nowTime()} · actualisation toutes les 15 s`;
    const previousSelection = state.selectedRunId;
    if (state.selectedRunId !== null && !state.pending.some((i) => i.run_id === state.selectedRunId)) {
      state.selectedRunId = null;
    }
    if (state.selectedRunId === null && state.pending.length) {
      state.selectedRunId = state.pending[0].run_id;
    }
    if (state.selectedRunId !== previousSelection) {
      resetApprovalSelectionState();
    }
    renderApprovals();
    if (state.selectedRunId !== null) {
      const selectedItem = state.pending.find((i) => i.run_id === state.selectedRunId);
      if (selectedItem && state.approvalDetailsRunId !== selectedItem.run_id && !state.approvalDetails) {
        requestApprovalDetails(selectedItem);
      } else if (selectedItem && state.approvalDetails && state.approvalDetails.run_id === selectedItem.run_id) {
        renderApprovalDetails(state.approvalDetails);
      }
    }
    if (newIds.length > 0 && !ev.first) playChime();
  }

  // ---------------------------------------------------------------------
  // Confirmation d'envoi, Suivi, Ranger, paramètres box
  // ---------------------------------------------------------------------

  function resetPublishForm() {
    state.fileKind = null;
    state.selectedFileValid = false;
    state.cancelBusy = false;
    state.publishing = false;
    state.lastRequest = null;
    const dz = $('#bundle-drop');
    const title = $('#bundle-drop-title');
    const sub = $('#bundle-drop-sub');
    if (dz) dz.classList.remove('valid', 'invalid', 'busy', 'dragging');
    if (title) title.textContent = 'Déposez une ISO ou un bundle .raucb ici';
    if (sub) sub.textContent = 'ou cliquez pour choisir un fichier (pas un dossier)';
    renderPublishPlaceholder(
      'Aucun fichier sélectionné',
      'Glissez une ISO (.iso) ou un bundle miles-ab-X.Y.Z.raucb, ou cliquez sur la zone.'
    );
    const versionInput = $('#bundle-version');
    if (versionInput) {
      versionInput.value = '';
      versionInput.disabled = false;
      versionInput.placeholder = '1.1.1';
    }
    const hint = $('#bundle-version-hint');
    if (hint) hint.textContent = 'miles-ab-X.Y.Z.raucb';
    const notes = $('#bundle-notes');
    if (notes) notes.value = '';
    updateTimelineKind('bundle');
    setTimeline(['idle', 'idle', 'idle', 'idle']);
    applyProgress('publish', 0, null, { text: 'Prêt à envoyer.', tone: '' }, '');
    setPublishBusy(false);
  }

  function makeSuccessDetail(label, value, mono = false) {
    const row = document.createElement('div');
    row.className = 'success-detail';
    const lab = document.createElement('span');
    lab.className = 'success-detail-label';
    lab.textContent = label;
    const val = document.createElement('strong');
    val.className = 'success-detail-value' + (mono ? ' mono' : '');
    val.textContent = value || '—';
    row.append(lab, val);
    return row;
  }

  function showPublishSuccess(ev) {
    const entry = ev && ev.request ? ev.request : null;
    if (!entry) return;
    state.lastRequest = entry;
    state.confirmingPublish = true;
    if (Array.isArray(ev.items)) {
      state.tracking = ev.items;
      state.hasActiveTracking = ev.has_active !== undefined ? !!ev.has_active : state.tracking.some((i) => i.active);
    }
    const form = $('#publish-form');
    const success = $('#publish-success');
    if (form) form.hidden = true;
    if (success) success.hidden = false;
    const kindLabel = entry.kind === 'iso' ? 'ISO MILES' : 'Bundle OTA';
    const title = $('#success-title');
    const subtitle = $('#success-subtitle');
    if (title) title.textContent = 'C’est bien envoyé';
    if (subtitle) {
      subtitle.textContent = `${kindLabel} ${entry.version || ''} · ${entry.name || ''}`;
    }
    const details = $('#success-details');
    if (details) {
      details.innerHTML = '';
      details.append(
        makeSuccessDetail('Type', kindLabel),
        makeSuccessDetail('Version', entry.version || '—'),
        makeSuccessDetail('Fichier', entry.name || '—'),
        makeSuccessDetail('Taille', entry.size_text || '—'),
        makeSuccessDetail('SHA-256', entry.sha256 || '—', true),
        makeSuccessDetail('Envoyé le', entry.created_text || '—'),
        makeSuccessDetail('Statut', entry.status_label || 'En attente d’approbation')
      );
    }
    // L'onglet Suivi n'apparaît qu'au clic sur Ranger (ou à la réouverture).
    if (showSuiviTab() === false) buildNav(state.mode);
  }

  function hidePublishSuccess() {
    state.confirmingPublish = false;
    const form = $('#publish-form');
    const success = $('#publish-success');
    if (success) success.hidden = true;
    if (form) form.hidden = false;
  }

  function statusTone(status) {
    if (status === 'awaiting_approval' || status === 'box_waiting') return 'gold';
    if (status === 'approved' || status === 'box_downloading' || status === 'box_installing' || status === 'box_reboot_pending') return 'cyan';
    if (status === 'published' || status === 'box_installed') return 'green';
    if (status === 'rejected' || status === 'failed' || status === 'cancelled') return 'red';
    return 'cyan';
  }

  function renderTracking() {
    const list = $('#tracking-list');
    if (!list) return;
    list.innerHTML = '';
    if (!state.tracking.length) {
      const empty = document.createElement('div');
      empty.className = 'card empty-state tracking-empty';
      empty.innerHTML = `<div class="empty-orb">${iconSvg('clock')}</div><strong>Rien à suivre pour le moment</strong><span>Rangez une demande depuis l’écran de confirmation pour suivre son avancement ici.</span>`;
      list.append(empty);
      return;
    }
    for (const item of state.tracking) {
      const card = document.createElement('article');
      card.className = 'card tracking-card' + (item.active ? ' active' : ' terminal');
      card.dataset.trackingId = item.id || '';

      const top = document.createElement('div');
      top.className = 'tracking-top';
      const badges = document.createElement('div');
      badges.className = 'tracking-badges';
      const kind = item.kind === 'iso' ? 'iso' : 'bundle';
      badges.append(makeChip(kind === 'iso' ? 'ISO' : 'Bundle OTA', kind === 'iso' ? 'cyan' : 'green'));
      if (item.version) badges.append(makeChip(`Version ${item.version}`, 'gold'));
      const pill = document.createElement('span');
      pill.className = `status-pill ${statusTone(item.status)}`;
      pill.textContent = item.status_label || item.status || '';
      top.append(badges, pill);

      const head = document.createElement('div');
      head.className = 'tracking-head';
      const h3 = document.createElement('h3');
      h3.className = 'tracking-name';
      h3.textContent = item.name || 'Mise à jour';
      const meta = document.createElement('div');
      meta.className = 'tracking-meta mono';
      const metaParts = [item.size_text || ''];
      if (item.created_text) metaParts.push(`envoyé le ${item.created_text}`);
      if (item.run_id) metaParts.push(`exécution #${item.run_id}`);
      if (item.box_checked_at) metaParts.push(`box vérifiée le ${item.box_checked_at}`);
      meta.textContent = metaParts.filter(Boolean).join(' · ');
      head.append(h3, meta);

      const detail = document.createElement('p');
      detail.className = 'tracking-detail';
      detail.textContent = item.detail || '';

      const steps = document.createElement('ol');
      steps.className = 'tracking-steps';
      const labels = Array.isArray(item.step_labels) && item.step_labels.length === 4
        ? item.step_labels
        : (kind === 'iso' ? ['Dépôt privé', 'Approbation', 'Signature', 'Publication'] : ['Dépôt privé', 'Approbation', 'Signature', 'Box MILES']);
      const states = Array.isArray(item.steps) ? item.steps : ['done', 'active', 'idle', 'idle'];
      labels.forEach((label, index) => {
        const st = ['done', 'active', 'error', 'idle'].includes(states[index]) ? states[index] : 'idle';
        const li = document.createElement('li');
        li.className = `tracking-step ${st}`;
        const node = document.createElement('span');
        node.className = 'tracking-node';
        if (st === 'done') node.innerHTML = iconSvg('check', 'icon-sm');
        else if (st === 'error') node.textContent = '!';
        else node.textContent = String(index + 1);
        const text = document.createElement('span');
        text.className = 'tracking-step-label';
        text.textContent = label;
        li.append(node, text);
        steps.append(li);
      });

      card.append(top, head, detail, steps);
      if (item.sha256) {
        const shaBlock = document.createElement('div');
        shaBlock.className = 'sha-block tracking-sha';
        const shaLabel = document.createElement('span');
        shaLabel.className = 'sha-label';
        shaLabel.textContent = 'SHA-256';
        const shaBox = document.createElement('div');
        shaBox.className = 'sha-box';
        shaBox.textContent = item.sha256;
        shaBlock.append(shaLabel, shaBox);
        card.append(shaBlock);
      }
      if (item.notes) {
        const notes = document.createElement('p');
        notes.className = 'tracking-notes';
        notes.textContent = `Notes : ${item.notes}`;
        card.append(notes);
      }
      list.append(card);
    }
  }

  function updateTracking(ev) {
    state.tracking = Array.isArray(ev.items) ? ev.items : [];
    state.hasActiveTracking =
      ev.has_active !== undefined ? !!ev.has_active : state.tracking.some((item) => item.active);
    if (!state.hasActiveTracking && state.view !== 'suivi') {
      state.forceSuiviTab = false;
    }
    if (!state.confirmingPublish && state.api && state.api.refresh_tracking && state.hasToken) {
      // rien de plus : la boucle d'actualisation prend le relais
    }
    const hasTab = !!$('.nav-item[data-nav="suivi"]');
    const shouldHave = showSuiviTab();
    if (hasTab !== shouldHave) {
      buildNav(state.mode);
    }
    renderTracking();
  }

  async function onRanger() {
    const entry = state.lastRequest;
    if (!entry) return;
    const btn = $('#ranger-btn');
    if (btn) btn.disabled = true;
    try {
      let res = null;
      if (state.api && state.api.ranger) res = await state.api.ranger(entry.id);
      if (res && res.ok === false) {
        showToast('warn', 'Rangement impossible', res.error || 'Réessayez.');
        if (btn) btn.disabled = false;
        return;
      }
      if (res && Array.isArray(res.items)) {
        state.tracking = res.items;
        state.hasActiveTracking = res.has_active !== undefined ? !!res.has_active : state.tracking.some((item) => item.active);
      } else if (!state.tracking.some((item) => item.id === entry.id)) {
        state.tracking.unshift(entry);
        state.hasActiveTracking = true;
      }
      state.forceSuiviTab = true;
      hidePublishSuccess();
      resetPublishForm();
      buildNav(state.mode, { revealSuivi: true });
      switchView('suivi', true);
      renderTracking();
      if (state.api && state.api.refresh_tracking) {
        state.api.refresh_tracking().catch(() => {});
      }
    } catch (_err) {
      showToast('error', 'Rangement impossible', 'Impossible de contacter le service local.');
      if (btn) btn.disabled = false;
    }
  }

  function updateBoxSettingsFeedback() {
    const feedback = $('#box-settings-feedback');
    if (!feedback) return;
    if (state.boxConfigured) {
      feedback.textContent = `Suivi box actif : ${state.boxUrl}`;
      feedback.className = 'feedback ok';
    } else if (state.boxUrl || state.boxTokenSaved) {
      feedback.textContent = 'Suivi box partiel : renseignez l’URL du Companion et le jeton de lecture.';
      feedback.className = 'feedback warn';
    } else {
      feedback.textContent = 'Suivi box non configuré (les étapes box affichent l’estimation horaire).';
      feedback.className = 'feedback';
    }
  }

  function renderAppUpdateUI() {
    const versionEl = $('#app-version');
    if (versionEl) versionEl.textContent = `v${state.appVersion}`;
    const chipEl = $('#app-update-chip');
    if (chipEl) chipEl.textContent = `v${state.appVersion}`;
    const majBadge = document.getElementById('nav-maj-badge');
    if (majBadge) majBadge.classList.toggle('hidden', !(state.appUpdate && state.appUpdate.available));
    const statusEl = $('#app-update-status');
    const installBtn = $('#app-update-install-btn');
    const checkBtn = $('#app-update-check-btn');
    const notesEl = $('#app-update-notes');
    const wrap = $('#app-update-progress-wrap');
    const update = state.appUpdate;
    if (statusEl) {
      if (state.appUpdateStatus) {
        statusEl.textContent = state.appUpdateStatus;
      } else if (update) {
        statusEl.textContent = update.available
          ? `Mise à jour disponible : v${update.latest} (installée : v${state.appVersion})`
          : `Le logiciel est à jour (v${state.appVersion}).`;
      } else {
        statusEl.textContent = 'Vérification non effectuée.';
      }
    }
    if (installBtn) {
      installBtn.hidden = !(update && update.available && !state.appUpdateBusy);
      installBtn.disabled = state.appUpdateBusy;
      if (update && update.available) installBtn.textContent = `Installer la version ${update.latest}`;
    }
    if (checkBtn) checkBtn.disabled = state.appUpdateBusy;
    if (notesEl) {
      if (update && update.available) {
        const parts = [];
        if (update.size_text) parts.push(`Taille : ${update.size_text}`);
        if (update.notes) parts.push(update.notes);
        notesEl.textContent = parts.join(' · ');
      } else {
        notesEl.textContent = '';
      }
    }
    if (wrap) wrap.hidden = !state.appUpdateBusy;
  }

  function applyAppUpdateProgress(ev) {
    state.appUpdateBusy = !!ev.busy;
    const wrap = $('#app-update-progress-wrap');
    if (wrap) wrap.hidden = !state.appUpdateBusy && !(ev.text && ev.tone === 'danger');
    const bar = $('#app-update-bar');
    const pct = $('#app-update-percent');
    const st = $('#app-update-progress-status');
    const prog = $('#app-update-progress');
    const value = Math.max(0, Math.min(100, Number(ev.percent) || 0));
    if (bar) bar.style.width = `${value}%`;
    if (pct) pct.textContent = ev.busy ? `${value} %` : '';
    if (st) {
      st.textContent = ev.text || '';
      st.className = `status-text ${ev.tone || ''}`.trim();
    }
    if (prog) {
      prog.classList.remove('running', 'success', 'error');
      if (ev.tone === 'success') prog.classList.add('success');
      else if (ev.tone === 'danger') prog.classList.add('error');
      else if (state.appUpdateBusy) prog.classList.add('running');
    }
    if (ev.text) state.appUpdateStatus = ev.text;
    renderAppUpdateUI();
  }

  async function onCheckAppUpdate() {
    if (state.appUpdateBusy || !state.api || !state.api.check_app_update) return;
    state.appUpdateStatus = 'Vérification en cours…';
    renderAppUpdateUI();
    try {
      const res = await state.api.check_app_update();
      if (res && res.ok === false) {
        state.appUpdateStatus = 'Vérification impossible.';
        renderAppUpdateUI();
      }
    } catch (_err) {
      state.appUpdateStatus = 'Vérification impossible (service local injoignable).';
      renderAppUpdateUI();
    }
  }

  async function onInstallAppUpdate() {
    const update = state.appUpdate;
    if (!update || !update.available || state.appUpdateBusy) return;
    if (!state.api || !state.api.install_app_update) return;
    state.appUpdateBusy = true;
    state.appUpdateStatus = 'Préparation de la mise à jour…';
    renderAppUpdateUI();
    try {
      const res = await state.api.install_app_update(update.url, update.sha256, update.latest);
      if (res && res.ok === false) {
        state.appUpdateBusy = false;
        state.appUpdateStatus = 'Échec : ' + (res.error || 'installation impossible');
        renderAppUpdateUI();
        showToast('warn', 'Mise à jour impossible', res.error || 'Réessayez plus tard.');
      }
    } catch (_err) {
      state.appUpdateBusy = false;
      state.appUpdateStatus = 'Échec : service local injoignable.';
      renderAppUpdateUI();
    }
  }

  async function onSaveBoxSettings() {
    const urlInput = $('#box-url-input');
    const tokenInput = $('#box-token-input');
    if (!urlInput || !tokenInput) return;
    const url = urlInput.value.trim();
    const token = tokenInput.value.trim();
    try {
      const res = await state.api.save_box_settings(url, token);
      if (res && res.ok) {
        if (token) tokenInput.value = '';
        state.boxUrl = res.box_url || url;
        state.boxTokenSaved = res.box_token_saved !== undefined ? !!res.box_token_saved : state.boxTokenSaved;
        state.boxConfigured = res.box_configured !== undefined ? !!res.box_configured : !!(state.boxUrl && state.boxTokenSaved);
        updateBoxSettingsFeedback();
        if (state.hasToken && state.api.refresh_tracking) requestTrackingRefresh();
      } else {
        showToast('warn', 'Réglages box refusés', (res && res.error) || 'Vérifiez l’URL et le jeton.');
      }
    } catch (_err) {
      showToast('error', 'Enregistrement impossible', 'Impossible de contacter le service local.');
    }
  }

  async function onClearFinished() {
    if (!state.api || !state.api.clear_finished_tracking) return;
    try {
      const res = await state.api.clear_finished_tracking();
      if (res && res.ok) {
        state.tracking = Array.isArray(res.items) ? res.items : [];
        state.hasActiveTracking = !!res.has_active;
        if (!state.hasActiveTracking) state.forceSuiviTab = false;
        const hasTab = !!$('.nav-item[data-nav="suivi"]');
        if (hasTab !== showSuiviTab()) buildNav(state.mode);
        renderTracking();
      }
    } catch (_err) {
      /* non critique */
    }
  }

  function playChime() {
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      const ctx = new Ctx();
      const now = ctx.currentTime;
      [
        [880, 0],
        [1174.6, 0.12],
      ].forEach(([freq, delay]) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'sine';
        osc.frequency.value = freq;
        gain.gain.setValueAtTime(0.0001, now + delay);
        gain.gain.linearRampToValueAtTime(0.055, now + delay + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + delay + 0.36);
        osc.connect(gain).connect(ctx.destination);
        osc.start(now + delay);
        osc.stop(now + delay + 0.4);
      });
      setTimeout(() => {
        try {
          ctx.close();
        } catch (_e) {
          /* ignore */
        }
      }, 900);
    } catch (_e) {
      /* audio non critique */
    }
  }

  // ---------------------------------------------------------------------
  // ISO
  // ---------------------------------------------------------------------

  function makeChip(text, cls) {
    const chip = document.createElement('span');
    chip.className = `chip ${cls}`;
    chip.textContent = text;
    return chip;
  }

  function setIsoBusy(busy) {
    state.isoSending = !!busy;
    const btn = $('#iso-send-btn');
    if (btn) {
      btn.disabled = !!busy || !state.isoCurrentOk;
      const label = $('.btn-label', btn);
      if (label) label.textContent = busy ? 'Envoi en cours…' : 'Envoyer l’ISO au dépôt privé';
    }
  }

  function renderIsoPlaceholder(title, subtitle, tone = '') {
    const area = $('#iso-result');
    if (!area) return;
    area.innerHTML = '';
    const box = document.createElement('div');
    box.className = 'placeholder-box';
    const strong = document.createElement('strong');
    strong.textContent = title;
    const span = document.createElement('span');
    span.textContent = subtitle;
    if (tone === 'accent') strong.style.color = 'var(--accent-soft)';
    box.append(strong, span);
    area.append(box);
  }

  function renderIsoResult(result, subtitle) {
    const area = $('#iso-result');
    if (!area) return;
    area.innerHTML = '';
    const ok = !!result.ok;
    const box = document.createElement('div');
    box.className = `result-box ${ok ? 'ok' : 'bad'}`;

    const head = document.createElement('div');
    head.className = 'result-head';
    const orb = document.createElement('div');
    orb.className = 'result-orb';
    orb.innerHTML = iconSvg(ok ? 'check' : 'x');
    const headText = document.createElement('div');
    headText.className = 'result-head-text';
    const strong = document.createElement('strong');
    strong.textContent = ok ? 'ISO complète — prête à envoyer' : 'ISO refusée';
    const span = document.createElement('span');
    span.textContent = `${result.name || 'ISO'} · ${result.size_text || ''}`;
    headText.append(strong, span);
    head.append(orb, headText);
    box.append(head);

    const chips = document.createElement('div');
    chips.className = 'chip-row';
    chips.append(makeChip(`Version ${result.version_text || result.version || 'inconnue'}`, 'cyan'));
    const checks = result.checks && typeof result.checks === 'object' ? result.checks : {};
    const abPreseed = checks.ab_preseed !== undefined ? !!checks.ab_preseed : !!result.ab_install;
    if (result.ab_install || checks.ab_preseed) {
      const abOk = !!result.ab_install && abPreseed;
      chips.append(makeChip(abOk ? 'A/B prêt' : 'A/B partiel', abOk ? 'green' : 'gold'));
    }
    if (checks.rauc) chips.append(makeChip('RAUC', 'green'));
    if (checks.preseed) chips.append(makeChip('Preseed', 'green'));
    if (checks.payload) chips.append(makeChip('Payload', 'green'));
    box.append(chips);

    if (result.sha256) {
      const shaBlock = document.createElement('div');
      shaBlock.className = 'sha-block';
      const label = document.createElement('span');
      label.className = 'sha-label';
      label.textContent = 'SHA-256';
      const shaBox = document.createElement('div');
      shaBox.className = 'sha-box';
      shaBox.textContent = result.sha256;
      shaBlock.append(label, shaBox);
      box.append(shaBlock);
    }
    if (Array.isArray(result.errors) && result.errors.length) {
      const list = document.createElement('ul');
      list.className = 'error-list';
      for (const err of result.errors.slice(0, 6)) {
        const li = document.createElement('li');
        li.textContent = `• ${err}`;
        list.append(li);
      }
      box.append(list);
    }
    area.append(box);
    void subtitle;
  }

  function setIsoChecking(name) {
    state.isoChecking = true;
    state.isoCurrentOk = false;
    const dz = $('#iso-drop');
    if (dz) {
      dz.classList.remove('valid', 'invalid');
      dz.classList.add('busy');
    }
    const title = $('#iso-drop-title');
    const sub = $('#iso-drop-sub');
    if (title) title.textContent = name || 'Analyse de l’ISO…';
    if (sub) sub.textContent = 'Analyse de l’ISO en cours…';
    renderIsoPlaceholder('Analyse en cours', 'Lecture de la structure ISO et calcul de l’empreinte…', 'accent');
    applyProgress('iso', 0, null, { text: `Analyse de ${name || 'l’ISO'}…`, tone: 'accent' }, 'accent');
    setIsoBusy(false);
  }

  function applyIsoResult(result, subtitle) {
    state.isoChecking = false;
    state.isoCurrentOk = !!result.ok;
    const dz = $('#iso-drop');
    const title = $('#iso-drop-title');
    const sub = $('#iso-drop-sub');
    if (dz) {
      dz.classList.remove('busy', 'valid', 'invalid');
      dz.classList.add(result.ok ? 'valid' : 'invalid');
    }
    if (title) title.textContent = result.name || 'ISO';
    if (sub) sub.textContent = subtitle || (result.ok ? 'Contrôles OK' : 'Contrôles refusés — voir le détail ci-dessous');
    renderIsoResult(result, subtitle);
    if (result.ok) {
      applyProgress('iso', 0, null, { text: 'Vérifications terminées. Prête à envoyer.', tone: 'success' }, 'success');
    } else {
      applyProgress('iso', 0, null, { text: 'ISO refusée : corrigez le fichier avant l’envoi.', tone: 'danger' }, 'danger');
    }
    setIsoBusy(state.isoSending);
  }

  // ---------------------------------------------------------------------
  // Modale
  // ---------------------------------------------------------------------

  function closeModal() {
    if (!activeModal) return;
    const { backdrop, keyHandler, prevFocus } = activeModal;
    activeModal = null;
    document.removeEventListener('keydown', keyHandler);
    backdrop.classList.add('leaving');
    setTimeout(() => backdrop.remove(), 190);
    if (prevFocus && typeof prevFocus.focus === 'function') {
      try {
        prevFocus.focus();
      } catch (_e) {
        /* ignore */
      }
    }
    setTimeout(flushPendingBoxesRender, 210);
  }

  function openModal({ title, message, details = [], confirmLabel, confirmClass = 'btn btn-primary', onConfirm }) {
    if (activeModal) closeModal();
    const root = $('#modal-root');
    if (!root) return;
    const prevFocus = document.activeElement;
    const backdrop = document.createElement('div');
    backdrop.className = 'modal-backdrop';
    const modal = document.createElement('div');
    modal.className = 'modal';
    modal.setAttribute('role', 'dialog');
    modal.setAttribute('aria-modal', 'true');
    modal.setAttribute('aria-labelledby', 'modal-title');

    const h2 = document.createElement('h2');
    h2.id = 'modal-title';
    h2.textContent = title;
    const p = document.createElement('p');
    p.textContent = message || '';
    modal.append(h2, p);

    if (details.length) {
      const box = document.createElement('div');
      box.className = 'modal-details';
      for (const detail of details) {
        const el = document.createElement(detail.strong ? 'strong' : 'span');
        el.textContent = detail.text;
        box.append(el);
      }
      modal.append(box);
    }

    const actions = document.createElement('div');
    actions.className = 'modal-actions';
    const cancelBtn = document.createElement('button');
    cancelBtn.type = 'button';
    cancelBtn.className = 'btn btn-ghost';
    cancelBtn.textContent = 'Annuler';
    const confirmBtn = document.createElement('button');
    confirmBtn.type = 'button';
    confirmBtn.className = confirmClass;
    confirmBtn.textContent = confirmLabel || 'Confirmer';

    let busy = false;
    cancelBtn.addEventListener('click', closeModal);
    confirmBtn.addEventListener('click', async () => {
      if (busy) return;
      busy = true;
      confirmBtn.disabled = true;
      cancelBtn.disabled = true;
      const original = confirmBtn.textContent;
      confirmBtn.textContent = 'Envoi…';
      try {
        await onConfirm();
        closeModal();
      } catch (err) {
        busy = false;
        confirmBtn.disabled = false;
        cancelBtn.disabled = false;
        confirmBtn.textContent = original;
        showToast('error', 'Action impossible', String(err && err.message ? err.message : err).slice(0, 160));
      }
    });
    actions.append(cancelBtn, confirmBtn);
    modal.append(actions);
    backdrop.append(modal);

    const keyHandler = (event) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        closeModal();
      } else if (event.key === 'Tab') {
        const focusables = $$('button:not(:disabled)', modal);
        if (!focusables.length) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    backdrop.addEventListener('mousedown', (event) => {
      if (event.target === backdrop) closeModal();
    });
    document.addEventListener('keydown', keyHandler);
    root.append(backdrop);
    activeModal = { backdrop, keyHandler, prevFocus };
    confirmBtn.focus();
  }

  // ---------------------------------------------------------------------
  // Événements serveur (poll)
  // ---------------------------------------------------------------------

  function handleEvent(ev) {
    if (!ev || typeof ev !== 'object') return;
    switch (ev.type) {
      case 'log':
        appendLog(ev.level, ev.message, ev.time);
        break;
      case 'toast':
        showToast(ev.kind, ev.title, ev.message);
        break;
      case 'file_checking':
        applyFileChecking(ev);
        break;
      case 'file_selected':
        applyFileSelection(ev);
        break;
      case 'bundle_selected':
        applyBundleSelection(ev);
        break;
      case 'publish_busy':
        setPublishBusy(ev.busy);
        break;
      case 'publish_success':
        showPublishSuccess(ev);
        break;
      case 'tracking':
        updateTracking(ev);
        break;
      case 'notification':
        showToast(ev.kind || 'info', ev.title || 'Miles Updates', ev.message || '');
        playChime();
        break;
      case 'timeline':
        setTimeline(ev.states);
        break;
      case 'publish_progress':
        applyProgress('publish', ev.value, ev.percent, ev.status, ev.status ? ev.status.tone : '');
        break;
      case 'pending':
        updatePending(ev);
        break;
      case 'pending_error': {
        state.refreshInFlight = false;
        const refreshBtn = $('#refresh-btn');
        if (refreshBtn) refreshBtn.disabled = false;
        const syncState = $('#sync-state');
        if (syncState) syncState.classList.add('error');
        const syncText = $('#approvals-sync');
        if (syncText) syncText.textContent = 'Actualisation indisponible — nouvelle tentative dans 15 s';
        break;
      }
      case 'token_info':
        applyTokenInfo(ev);
        break;
      case 'decision_busy':
        state.decisionBusy = !!ev.busy;
        updateDecisionButtons();
        break;
      case 'decision_done':
        state.decisionBusy = false;
        if (ev.ok) {
          state.selectedRunId = null;
          resetApprovalSelectionState();
        }
        updateDecisionButtons();
        break;
      case 'approval_details':
        state.approvalDetails = ev;
        state.approvalDetailsRunId = ev.run_id;
        if (state.selectedRunId === ev.run_id) renderApprovalDetails(ev);
        break;
      case 'approval_details_error':
        if (state.selectedRunId === ev.run_id) {
          state.detailsError = ev.message || 'Détails indisponibles.';
          renderApprovalDetailsPlaceholder('Impossible de charger les détails : ' + (ev.message || 'erreur inconnue'), 'danger');
        }
        break;
      case 'download_busy':
        state.downloadBusy = !!ev.busy;
        state.downloadRunId = ev.busy ? ev.run_id : null;
        updateApprovalDownloadButtons();
        break;
      case 'download_progress':
        applyDownloadProgress(ev);
        break;
      case 'download_info':
        state.downloadInfo = ev.message || '';
        {
          const info = $('#approval-download-info');
          if (info && ev.message) {
            info.textContent = ev.message;
            info.className = 'feedback warn';
          }
        }
        break;
      case 'download_done':
        state.downloadBusy = false;
        state.downloadRunId = null;
        state.downloadResult = ev;
        if (state.selectedRunId === ev.run_id) {
          renderDownloadDone(ev);
          applyDownloadProgress({
            run_id: ev.run_id,
            value: 100,
            percent: 100,
            status: { text: 'Téléchargement terminé.', tone: 'success' },
          });
        }
        updateApprovalDownloadButtons();
        break;
      case 'download_error':
        state.downloadBusy = false;
        state.downloadRunId = null;
        if (state.selectedRunId === ev.run_id) {
          applyDownloadProgress({
            run_id: ev.run_id,
            value: 0,
            percent: null,
            status: { text: 'Échec : ' + (ev.message || 'téléchargement impossible'), tone: 'danger' },
          });
          const info = $('#approval-download-info');
          if (info) {
            info.textContent = ev.message || '';
            info.className = 'feedback error';
          }
        }
        updateApprovalDownloadButtons();
        break;
      case 'boxes':
        state.boxes = Array.isArray(ev.items) ? ev.items : [];
        state.boxesBusy = false;
        {
          const refreshBtn = $('#boxes-refresh-btn');
          if (refreshBtn) refreshBtn.disabled = false;
          const sync = $('#boxes-sync');
          if (sync) {
            sync.textContent = ev.checked_at
              ? `Dernière vérification à ${ev.checked_at}`
              : 'Aucune vérification';
          }
        }
        if (activeModal || isBoxesEditing()) {
          state.boxesPendingRender = true;
        } else {
          renderBoxes();
        }
        break;
      case 'box_action_result':
        state.boxesBusy = false;
        break;
      case 'app_update':
        state.appUpdate = ev;
        state.appUpdateStatus = ev.available
          ? `Mise à jour disponible : v${ev.latest}`
          : 'Le logiciel est à jour.';
        if (ev.available && state.appUpdateNotified !== ev.latest) {
          state.appUpdateNotified = ev.latest;
          showToast(
            'info',
            'Mise à jour disponible',
            `Miles Updates v${ev.latest} est prête : ouvrez l’onglet Mise à jour pour l’installer.`
          );
        }
        renderAppUpdateUI();
        break;
      case 'app_update_error':
        if (!state.appUpdate) {
          state.appUpdateStatus = 'Vérification impossible (hors ligne ou manifeste indisponible).';
          renderAppUpdateUI();
        }
        break;
      case 'app_update_status':
        applyAppUpdateProgress(ev);
        break;
      case 'app_update_restart':
        showToast('success', 'Mise à jour prête', ev.message || 'Le logiciel redémarre…');
        renderAppUpdateUI();
        break;
      case 'download_cancelled':
        state.downloadBusy = false;
        state.downloadRunId = null;
        if (state.selectedRunId === ev.run_id) {
          applyDownloadProgress({
            run_id: ev.run_id,
            value: 0,
            percent: null,
            status: { text: ev.message || 'Téléchargement annulé.', tone: '' },
          });
        }
        updateApprovalDownloadButtons();
        break;
      case 'checking':
        setIsoChecking(ev.name);
        break;
      case 'iso_result':
        applyIsoResult(ev.result || {}, ev.subtitle || '');
        break;
      case 'iso_busy':
        setIsoBusy(ev.busy);
        break;
      case 'iso_progress':
        applyProgress('iso', ev.value, ev.percent, ev.status, ev.status ? ev.status.tone : '');
        break;
      case 'iso_sent':
        if (ev.subtitle) {
          const sub = $('#iso-drop-sub');
          if (sub) sub.textContent = ev.subtitle;
          const dz = $('#iso-drop');
          if (dz) {
            dz.classList.remove('busy', 'invalid');
            dz.classList.add('valid');
          }
        }
        break;
      case 'iso_failed':
        applyProgress('iso', 0, null, { text: ev.message || 'Envoi impossible', tone: 'danger' }, 'danger');
        break;
      default:
        break;
    }
  }

  async function pollOnce() {
    if (state.polling || !state.api) return;
    state.polling = true;
    try {
      const events = await Promise.race([
        state.api.poll(),
        new Promise((_, reject) => setTimeout(() => reject(new Error('poll_timeout')), 4000)),
      ]);
      if (Array.isArray(events)) events.forEach(handleEvent);
    } catch (_err) {
      /* la fenêtre se ferme, API momentanément indisponible ou pont occupé : on réessaiera */
    } finally {
      state.polling = false;
    }
  }

  // ---------------------------------------------------------------------
  // Actions
  // ---------------------------------------------------------------------

  async function requestRefresh() {
    if (!state.api || !state.hasToken) return;
    if (state.refreshInFlight) return;
    state.refreshInFlight = true;
    const refreshBtn = $('#refresh-btn');
    if (refreshBtn) refreshBtn.disabled = true;
    const syncText = $('#approvals-sync');
    if (syncText) syncText.textContent = 'Actualisation en cours…';
    try {
      const res = await state.api.refresh_pending();
      if (!res || res.ok === false) {
        state.refreshInFlight = false;
        if (refreshBtn) refreshBtn.disabled = false;
      }
    } catch (_err) {
      state.refreshInFlight = false;
      if (refreshBtn) refreshBtn.disabled = false;
      const syncState = $('#sync-state');
      if (syncState) syncState.classList.add('error');
      if (syncText) syncText.textContent = 'Actualisation indisponible — nouvelle tentative dans 15 s';
    }
  }

  async function requestTrackingRefresh() {
    if (!state.api || !state.hasToken || !state.api.refresh_tracking) return;
    try {
      await state.api.refresh_tracking();
    } catch (_err) {
      /* réessai à la prochaine actualisation */
    }
  }

  function ensureRefreshLoop() {
    if (state.mode !== 'updates') return;
    if (state.refreshTimer !== null) {
      requestRefresh();
      requestTrackingRefresh();
      return;
    }
    requestRefresh();
    if (state.tracking.length) requestTrackingRefresh();
    state.refreshTimer = setInterval(() => {
      if (state.hasToken) {
        requestRefresh();
        requestTrackingRefresh();
      }
    }, 15000);
  }

  async function onSaveToken() {
    const input = $('#updates-token-input');
    const feedback = $('#updates-token-feedback');
    if (!input) return;
    const token = input.value.trim();
    try {
      const res = await state.api.save_token(token);
      if (res && res.ok) {
        if (token) input.value = '';
        state.hasToken = !!res.has_token;
        state.tokenSaved = !!res.token_saved;
        updateConnection();
        if (state.api && state.api.check_token) state.api.check_token().catch(() => {});
        if (state.hasToken) {
          ensureRefreshLoop();
          switchView('publish', true);
        } else if (feedback && !state.tokenSaved) {
          feedback.textContent = 'Aucun jeton enregistré.';
          feedback.className = 'feedback warn';
        }
      } else if (feedback) {
        feedback.textContent = 'Enregistrement impossible.';
        feedback.className = 'feedback error';
      }
    } catch (_err) {
      showToast('error', 'Enregistrement impossible', 'Impossible de contacter le service local.');
    }
  }

  async function onSaveIsoSettings() {
    const repoInput = $('#iso-repo-input');
    const tokenInput = $('#iso-token-input');
    const feedback = $('#iso-settings-feedback');
    if (!repoInput || !tokenInput) return;
    const repo = repoInput.value.trim();
    const token = tokenInput.value.trim();
    try {
      const res = await state.api.save_settings(repo, token);
      if (res && res.ok) {
        repoInput.value = res.repo || repo;
        if (token) tokenInput.value = '';
        state.repo = res.repo || repo;
        state.hasToken = !!res.has_token;
        state.tokenSaved = !!res.token_saved;
        updateConnection();
        switchView('send', true);
      } else if (feedback) {
        feedback.textContent = 'Enregistrement impossible.';
        feedback.className = 'feedback error';
      }
    } catch (_err) {
      showToast('error', 'Enregistrement impossible', 'Impossible de contacter le service local.');
    }
  }

  async function onBundlePick() {
    if (state.publishing) return;
    try {
      const chooser = state.api.choose_file || state.api.choose_bundle;
      const res = await chooser.call(state.api);
      if (res && res.ok === false && res.error) {
        showToast('warn', 'Sélection impossible', res.error);
      }
    } catch (_err) {
      showToast('error', 'Sélection impossible', 'Impossible d’ouvrir le sélecteur de fichier.');
    }
  }

  async function onPublish() {
    if (state.publishing || !state.selectedFileValid) return;
    const versionInput = $('#bundle-version');
    const notesInput = $('#bundle-notes');
    const version = versionInput ? versionInput.value.trim() : '';
    const notes = notesInput ? notesInput.value.trim() : '';
    try {
      const res = await state.api.publish(version, notes);
      if (res && res.open_view) switchView(res.open_view);
      else if (res && res.ok === false && res.error) {
        showToast('warn', 'Publication impossible', res.error);
      }
    } catch (_err) {
      showToast('error', 'Publication impossible', 'Impossible de contacter le service local.');
    }
  }

  async function onCancelPublish() {
    if (!state.publishing || state.cancelBusy) return;
    state.cancelBusy = true;
    const cancelBtn = $('#cancel-btn');
    if (cancelBtn) {
      cancelBtn.disabled = true;
      cancelBtn.textContent = 'Annulation…';
    }
    try {
      const cancel = state.api.cancel;
      if (!cancel) {
        state.cancelBusy = false;
        return;
      }
      const res = await cancel.call(state.api);
      if (res && res.ok === false) {
        state.cancelBusy = false;
        if (cancelBtn) {
          cancelBtn.disabled = false;
          cancelBtn.textContent = 'Annuler l’envoi';
        }
        if (res.error) showToast('warn', 'Annulation impossible', res.error);
      }
    } catch (_err) {
      state.cancelBusy = false;
      if (cancelBtn) {
        cancelBtn.disabled = false;
        cancelBtn.textContent = 'Annuler l’envoi';
      }
      showToast('error', 'Annulation impossible', 'Impossible de contacter le service local.');
    }
  }

  async function onRefreshClick() {
    const refreshBtn = $('#refresh-btn');
    if (refreshBtn) refreshBtn.disabled = true;
    await requestRefresh();
  }

  function confirmDecision(approve) {
    if (state.decisionBusy) return;
    const item = state.pending.find((i) => i.run_id === state.selectedRunId);
    if (!item) return;
    const isIso = (item.kind || (item.workflow === 'publish-iso.yml' ? 'iso' : 'bundle')) === 'iso';
    openModal({
      title: approve ? 'Approuver cette demande ?' : 'Refuser cette demande ?',
      message: approve
        ? isIso
          ? 'Votre approbation autorise GitHub Actions à signer et publier le manifeste ISO. Cette décision est définitive.'
          : 'Votre approbation autorise GitHub Actions à signer et publier le bundle, puis l’application le pousse automatiquement vers les box configurées (redémarrage immédiat si l’installation dure moins de 120 s, sinon à 03h00). Cette décision est définitive.'
        : 'La demande sera refusée et aucun manifeste ne sera publié.',
      details: [
        { text: `Exécution #${item.run_id}`, strong: true },
        { text: isIso ? 'Type : mise à jour ISO' : 'Type : bundle OTA (mise à jour en ligne)' },
        { text: `Environnement ${item.environment || 'ota-production'}` },
        { text: item.title || '' },
        { text: item.created_text ? `Créée le ${item.created_text}` : '' },
      ].filter((d) => d.text),
      confirmLabel: approve ? (isIso ? 'Approuver' : 'Approuver et pousser') : 'Refuser',
      confirmClass: approve ? 'btn btn-approve' : 'btn btn-danger',
      onConfirm: async () => {
        const res = await state.api.decide(approve, item.run_id);
        if (res && res.ok === false) {
          if (res.open_view) switchView(res.open_view);
          if (res.error) showToast('warn', 'Décision impossible', res.error);
        }
      },
    });
  }

  async function onIsoPick() {
    if (state.isoChecking || state.isoSending) return;
    try {
      const res = await state.api.choose_iso();
      if (res && res.ok === false && res.error) {
        showToast('warn', 'Sélection impossible', res.error);
      }
    } catch (_err) {
      showToast('error', 'Sélection impossible', 'Impossible d’ouvrir le sélecteur de fichier.');
    }
  }

  async function onIsoSend() {
    if (state.isoSending || !state.isoCurrentOk) return;
    try {
      const res = await state.api.send_iso();
      if (res && res.open_view) switchView(res.open_view);
      else if (res && res.ok === false && res.error) {
        showToast('warn', 'Envoi impossible', res.error);
      }
    } catch (_err) {
      showToast('error', 'Envoi impossible', 'Impossible de contacter le service local.');
    }
  }

  // ---------------------------------------------------------------------
  // Parc de box (cartes)
  // ---------------------------------------------------------------------

  function boxOtaText(box) {
    const s = box && box.status ? box.status : null;
    if (!s) return 'Inconnu';
    if (s.pending_reboot && s.pending_reboot.version) {
      return `Installée v${s.pending_reboot.version} — redémarrage planifié`;
    }
    if (s.downloaded && s.downloaded.version) return `Téléchargée v${s.downloaded.version}`;
    if (s.available && s.available.version) return `Mise à jour dispo v${s.available.version}`;
    return 'À jour';
  }

  function isBoxesEditing() {
    const active = document.activeElement;
    if (!active) return false;
    const list = $('#boxes-list');
    if (!list || !list.contains(active)) return false;
    const tag = active.tagName;
    return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || active.isContentEditable;
  }

  function flushPendingBoxesRender() {
    if (!state.boxesPendingRender) return;
    if (activeModal || isBoxesEditing()) return;
    state.boxesPendingRender = false;
    renderBoxes();
  }

  function renderBoxes() {
    const list = $('#boxes-list');
    if (!list) return;
    const previousMission = {};
    list.querySelectorAll('input[data-box-mission-input]').forEach((el) => {
      if (el.dataset.boxId) previousMission[el.dataset.boxId] = el.value;
    });
    const active = document.activeElement;
    const activeMissionId =
      active && active.matches && active.matches('input[data-box-mission-input]') && active.dataset.boxId
        ? active.dataset.boxId
        : '';
    const selectionStart = activeMissionId && typeof active.selectionStart === 'number' ? active.selectionStart : null;
    const selectionEnd = activeMissionId && typeof active.selectionEnd === 'number' ? active.selectionEnd : null;
    list.innerHTML = '';
    state.boxesPendingRender = false;
    const boxes = Array.isArray(state.boxes) ? state.boxes : [];
    const existingIds = new Set(boxes.map((b) => b.id));
    state.selectedBoxIds = state.selectedBoxIds.filter((id) => existingIds.has(id));
    if (!boxes.length) {
      const empty = document.createElement('div');
      empty.className = 'boxes-empty';
      empty.textContent = 'Aucune box enregistrée. Cliquez sur « Ajouter une box » pour créer une carte (URL locale et/ou ngrok, jeton de suivi).';
      list.append(empty);
      updateBoxesBatchBar();
      return;
    }
    const controlMissing = 'Jeton de contrôle requis (Companion 1.2.0).';
    for (const box of boxes) {
      const card = document.createElement('article');
      card.className = 'card box-card';

      const head = document.createElement('div');
      head.className = 'box-card-head';
      const selectLabel = document.createElement('label');
      selectLabel.className = 'box-select';
      selectLabel.title = 'Sélectionner cette box';
      const selectBox = document.createElement('input');
      selectBox.type = 'checkbox';
      selectBox.dataset.boxSelect = '1';
      selectBox.dataset.boxId = box.id;
      selectBox.checked = state.selectedBoxIds.includes(box.id);
      selectBox.setAttribute('aria-label', `Sélectionner ${box.name || 'Box MILES'}`);
      selectLabel.append(selectBox);
      const title = document.createElement('div');
      title.className = 'box-card-title';
      const orb = document.createElement('div');
      orb.className = 'box-orb' + (box.online ? '' : ' offline');
      orb.innerHTML = iconSvg('shield');
      const titleText = document.createElement('div');
      titleText.style.minWidth = '0';
      const strong = document.createElement('strong');
      strong.textContent = box.name || 'Box MILES';
      const urlLine = document.createElement('span');
      urlLine.textContent = box.active_url || box.local_url || box.remote_url || 'Aucune URL';
      titleText.append(strong, urlLine);
      title.append(orb, titleText);
      const stateChip = document.createElement('span');
      stateChip.className = `chip ${box.online ? 'green' : 'gold'}`;
      stateChip.textContent = box.online ? 'En ligne' : 'Hors ligne';
      head.append(selectLabel, title, stateChip);
      card.append(head);

      const chips = document.createElement('div');
      chips.className = 'box-state-row';
      const verChip = document.createElement('span');
      verChip.className = 'chip cyan';
      verChip.textContent = `v${(box.status && box.status.installed) || '—'}`;
      const slotChip = document.createElement('span');
      slotChip.className = 'chip gold';
      slotChip.textContent = `Slot ${(box.status && box.status.slot) || '—'}`;
      const controlChip = document.createElement('span');
      controlChip.className = `chip ${box.control_token_saved ? 'green' : ''}`;
      controlChip.textContent = box.control_token_saved ? 'Contrôle prêt' : 'Suivi seul';
      chips.append(verChip, slotChip, controlChip);
      if (box.remote_url) {
        const remoteChip = document.createElement('span');
        remoteChip.className = 'chip';
        remoteChip.textContent = 'ngrok';
        chips.append(remoteChip);
      }
      card.append(chips);

      const meta = document.createElement('div');
      meta.className = 'box-meta-grid';
      const rows = [
        ['Version système', (box.status && box.status.installed) || '—'],
        ['Slot actif', (box.status && box.status.slot) || '—'],
        ['OTA', boxOtaText(box)],
        ['Dernière vérif.', box.checked_at || '—'],
        ['Latence', box.latency_ms !== null && box.latency_ms !== undefined ? `${box.latency_ms} ms` : '—'],
        ['Jeton contrôle', box.control_token_saved ? 'Enregistré' : 'Absent'],
      ];
      for (const [label, value] of rows) {
        const cell = document.createElement('div');
        cell.className = 'box-meta';
        const lab = document.createElement('span');
        lab.textContent = label;
        const val = document.createElement('strong');
        val.textContent = value;
        cell.append(lab, val);
        meta.append(cell);
      }
      card.append(meta);

      if (box.error) {
        const err = document.createElement('p');
        err.className = 'box-error';
        err.textContent = box.error;
        card.append(err);
      }

      const actions = document.createElement('div');
      actions.className = 'box-actions';
      const addBtn = (label, action, cls = 'btn btn-ghost', opts = {}) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = cls;
        btn.textContent = label;
        btn.dataset.boxAction = action;
        btn.dataset.boxId = box.id;
        if (opts.disabled) {
          btn.disabled = true;
          btn.title = opts.title || '';
        }
        actions.append(btn);
        return btn;
      };
      addBtn('Ouvrir Companion', 'open-local', 'btn btn-primary');
      if (box.remote_url) addBtn('Ouvrir ngrok', 'open-remote', 'btn btn-ghost');
      const noControl = !box.control_token_saved;
      addBtn('Vérifier MAJ', 'ota_check', 'btn btn-ghost', { disabled: noControl, title: controlMissing });
      addBtn('Installer MAJ', 'ota_install', 'btn btn-ghost', { disabled: noControl, title: controlMissing });
      addBtn('Forcer MAJ', 'force_update', 'btn btn-ghost', { disabled: noControl, title: controlMissing });
      addBtn('Revenir au slot précédent', 'rollback', 'btn btn-ghost', { disabled: noControl, title: controlMissing });
      addBtn('Redémarrer', 'reboot', 'btn btn-ghost', { disabled: noControl, title: controlMissing });
      addBtn('Redémarrer services', 'restart_services', 'btn btn-ghost', { disabled: noControl, title: controlMissing });
      addBtn('Couper tunnel', 'tunnel_stop', 'btn btn-ghost', { disabled: noControl, title: controlMissing });
      addBtn('Modifier', 'edit', 'btn btn-ghost');
      addBtn('Supprimer', 'delete', 'btn btn-danger');
      card.append(actions);

      const mission = document.createElement('div');
      mission.className = 'box-mission';
      const mInput = document.createElement('input');
      mInput.type = 'text';
      mInput.placeholder = noControl ? 'Mission (jeton de contrôle requis)' : 'Mission à lancer sur la box…';
      mInput.dataset.boxMissionInput = '1';
      mInput.dataset.boxId = box.id;
      mInput.value = previousMission[box.id] || '';
      mInput.disabled = noControl;
      const mBtn = document.createElement('button');
      mBtn.type = 'button';
      mBtn.className = 'btn btn-ghost';
      mBtn.textContent = 'Lancer';
      mBtn.dataset.boxAction = 'mission';
      mBtn.dataset.boxId = box.id;
      mBtn.disabled = noControl;
      if (noControl) mBtn.title = controlMissing;
      mission.append(mInput, mBtn);
      card.append(mission);

      list.append(card);
    }
    if (activeMissionId) {
      const restored = Array.from(list.querySelectorAll('input[data-box-mission-input]')).find(
        (el) => el.dataset.boxId === activeMissionId
      );
      if (restored && !restored.disabled) {
        try {
          restored.focus();
          if (selectionStart !== null && selectionEnd !== null) {
            restored.setSelectionRange(selectionStart, selectionEnd);
          }
        } catch (_e) {
          /* ignore */
        }
      }
    }
    updateBoxesBatchBar();
  }

  function updateBoxesBatchBar() {
    const boxes = Array.isArray(state.boxes) ? state.boxes : [];
    const count = state.selectedBoxIds.length;
    const selectAll = $('#boxes-select-all');
    if (selectAll) {
      selectAll.disabled = !boxes.length;
      selectAll.checked = boxes.length > 0 && count === boxes.length;
      selectAll.indeterminate = count > 0 && count < boxes.length;
    }
    const countEl = $('#boxes-selected-count');
    if (countEl) {
      countEl.textContent = `${count} sélectionnée${count > 1 ? 's' : ''}`;
    }
    for (const id of ['#boxes-batch-check', '#boxes-batch-install', '#boxes-batch-force']) {
      const btn = $(id);
      if (btn) btn.disabled = count === 0;
    }
  }

  function runBatchBoxAction(action) {
    const ids = state.selectedBoxIds.slice();
    if (!ids.length || !state.api || !state.api.box_action) return;
    const send = () => {
      let sent = 0;
      for (const id of ids) {
        state.api
          .box_action(id, action)
          .then((res) => {
            if (res && res.ok === false) showToast('warn', 'Action impossible', res.error || '');
          })
          .catch(() => showToast('error', 'Action impossible', 'Service local injoignable.'));
        sent += 1;
      }
      if (sent) {
        const labels = {
          ota_check: 'Vérification demandée',
          ota_install: 'Installation demandée',
          force_update: 'Mise à jour forcée demandée',
        };
        showToast('info', labels[action] || 'Action demandée', `${sent} box sélectionnée${sent > 1 ? 's' : ''}.`);
      }
    };
    if (action === 'ota_check') {
      send();
      return;
    }
    const isForce = action === 'force_update';
    openModal({
      title: isForce
        ? `Forcer la mise à jour sur ${ids.length} box ?`
        : `Installer la mise à jour sur ${ids.length} box ?`,
      message: isForce
        ? 'Chaque box installe immédiatement la dernière mise à jour publiée puis redémarre dès que l’installation est prête.'
        : 'Chaque box installe la mise à jour sur le slot inactif et planifie le redémarrage à 03h00.',
      details: [{ text: `${ids.length} box sélectionnée${ids.length > 1 ? 's' : ''}`, strong: true }],
      confirmLabel: isForce ? 'Forcer la mise à jour' : 'Installer',
      confirmClass: 'btn btn-approve',
      onConfirm: send,
    });
  }

  function openBoxForm(box) {
    const card = $('#box-form-card');
    if (!card) return;
    card.hidden = false;
    state.boxEditId = box ? box.id : '';
    const title = $('#box-form-title');
    if (title) title.textContent = box ? `Modifier ${box.name || 'la box'}` : 'Ajouter une box';
    const setVal = (selector, value) => {
      const el = $(selector);
      if (el) el.value = value || '';
    };
    setVal('#box-name-input', box ? box.name : '');
    setVal('#box-local-input', box ? box.local_url : '');
    setVal('#box-remote-input', box ? box.remote_url : '');
    setVal('#box-status-token-input', '');
    setVal('#box-control-token-input', '');
    const st = $('#box-status-token-input');
    const ct = $('#box-control-token-input');
    if (st) st.placeholder = box && box.status_token_saved ? 'Enregistré — laisser vide pour conserver' : 'X-Miles-Box-Token';
    if (ct) ct.placeholder = box && box.control_token_saved ? 'Enregistré — laisser vide pour conserver' : 'X-Miles-Box-Control (Companion 1.2.0)';
    const fb = $('#box-form-feedback');
    if (fb) {
      fb.textContent = '';
      fb.className = 'feedback';
    }
    try {
      card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    } catch (_e) {
      /* ignore */
    }
    setTimeout(() => {
      const nameEl = $('#box-name-input');
      if (nameEl) nameEl.focus();
    }, 60);
  }

  function closeBoxForm() {
    const card = $('#box-form-card');
    if (card) card.hidden = true;
    state.boxEditId = '';
  }

  async function onSaveBox() {
    if (!state.api || !state.api.save_box) return;
    const val = (selector) => {
      const el = $(selector);
      return el ? el.value.trim() : '';
    };
    const name = val('#box-name-input');
    const localUrl = val('#box-local-input');
    const remoteUrl = val('#box-remote-input');
    const statusToken = val('#box-status-token-input');
    const controlToken = val('#box-control-token-input');
    const fb = $('#box-form-feedback');
    if (!localUrl && !remoteUrl) {
      if (fb) {
        fb.textContent = 'Indiquez au moins l’URL locale ou l’URL ngrok de la box.';
        fb.className = 'feedback error';
      }
      return;
    }
    try {
      const res = await state.api.save_box(name, localUrl, remoteUrl, statusToken, controlToken, state.boxEditId || '');
      if (!res || res.ok === false) {
        if (fb) {
          fb.textContent = (res && res.error) || 'Enregistrement impossible.';
          fb.className = 'feedback error';
        }
        return;
      }
      state.boxes = Array.isArray(res.items) ? res.items : state.boxes;
      closeBoxForm();
      renderBoxes();
      requestBoxesRefresh();
    } catch (_err) {
      if (fb) {
        fb.textContent = 'Enregistrement impossible : service local injoignable.';
        fb.className = 'feedback error';
      }
    }
  }

  function onBoxesListClick(event) {
    const btn = event.target.closest('button[data-box-action]');
    if (!btn || btn.disabled || !state.api) return;
    const boxId = btn.dataset.boxId;
    const action = btn.dataset.boxAction;
    const box = state.boxes.find((b) => b.id === boxId);
    if (!box) return;
    if (action === 'edit') {
      openBoxForm(box);
      return;
    }
    if (action === 'delete') {
      openModal({
        title: 'Supprimer cette box ?',
        message: `La carte « ${box.name} » sera retirée du parc et les jetons enregistrés pour cette box sur ce PC seront supprimés.`,
        details: [{ text: box.local_url || box.remote_url || '', strong: true }],
        confirmLabel: 'Supprimer',
        confirmClass: 'btn btn-danger',
        onConfirm: async () => {
          const res = await state.api.delete_box(boxId);
          if (res && res.ok) {
            state.boxes = Array.isArray(res.items) ? res.items : [];
            renderBoxes();
            showToast('info', 'Box supprimée', 'La carte a été retirée du parc.');
          } else if (res && res.error) {
            showToast('warn', 'Suppression impossible', res.error);
          }
        },
      });
      return;
    }
    if (action === 'open-local' || action === 'open-remote') {
      if (!state.api.open_box) return;
      state.api
        .open_box(boxId, action === 'open-remote')
        .then((res) => {
          if (res && res.ok === false) showToast('warn', 'Ouverture impossible', res.error || '');
        })
        .catch(() => showToast('error', 'Ouverture impossible', 'Service local injoignable.'));
      return;
    }
    let payload = null;
    if (action === 'mission') {
      const input = btn.closest('.box-card') ? btn.closest('.box-card').querySelector('[data-box-mission-input]') : null;
      const prompt = input ? input.value.trim() : '';
      if (!prompt) {
        showToast('warn', 'Mission vide', 'Écrivez la mission à lancer sur la box.');
        return;
      }
      payload = { prompt };
    }
    const run = () => {
      if (!state.api.box_action) return;
      state.api
        .box_action(boxId, action, payload)
        .then((res) => {
          if (res && res.ok === false) showToast('warn', 'Action impossible', res.error || '');
        })
        .catch(() => showToast('error', 'Action impossible', 'Service local injoignable.'));
    };
    const confirmations = {
      ota_install: {
        title: 'Installer la mise à jour ?',
        message: 'La box vérifie le manifeste, télécharge le bundle, l’installe sur le slot inactif puis planifie le redémarrage (03h00 par défaut). Action définitive.',
        label: 'Installer',
      },
      force_update: {
        title: 'Forcer la mise à jour maintenant ?',
        message: 'La box installe immédiatement la dernière mise à jour publiée, puis redémarre dès que l’installation est prête. La box sera indisponible quelques instants.',
        label: 'Forcer la mise à jour',
      },
      rollback: {
        title: 'Revenir au slot précédent ?',
        message: 'La box rebascule sur l’autre slot A/B (version précédente conservée) et redémarre dans quelques secondes. Les données utilisateur sont partagées entre les deux slots.',
        label: 'Revenir au slot précédent',
      },
      reboot: { title: 'Redémarrer la box ?', message: 'La box va redémarrer dans quelques secondes.', label: 'Redémarrer' },
      restart_services: {
        title: 'Redémarrer les services MILES ?',
        message: 'MILES, Companion et le backend boîtier seront redémarrés sur la box.',
        label: 'Redémarrer les services',
      },
      tunnel_stop: { title: 'Couper le tunnel ngrok ?', message: 'L’accès distant à la box sera interrompu.', label: 'Couper le tunnel' },
    };
    const conf = confirmations[action];
    if (conf) {
      openModal({
        title: conf.title,
        message: conf.message,
        details: [{ text: box.name, strong: true }, { text: box.active_url || box.local_url || box.remote_url || '' }],
        confirmLabel: conf.label,
        confirmClass: 'btn btn-approve',
        onConfirm: run,
      });
    } else {
      run();
    }
  }

  async function requestBoxesRefresh(silent = false) {
    if (!state.api || !state.api.check_boxes) return;
    const btn = $('#boxes-refresh-btn');
    if (!silent && btn) btn.disabled = true;
    const sync = $('#boxes-sync');
    if (!silent && sync) sync.textContent = 'Vérification des box…';
    try {
      const res = await state.api.check_boxes();
      if (!res || res.ok === false) {
        if (btn) btn.disabled = false;
        if (!silent && sync) sync.textContent = 'Vérification impossible';
      }
    } catch (_err) {
      if (btn) btn.disabled = false;
      if (!silent && sync) sync.textContent = 'Vérification impossible';
    }
  }

  function startBoxesAutoRefresh() {
    if (state.mode !== 'updates' || state.boxesAutoTimer !== null) return;
    state.boxesAutoTimer = setInterval(() => {
      if (state.mode !== 'updates' || document.hidden) return;
      if (!state.boxes.length || activeModal) return;
      if (!state.api || !state.api.check_boxes) return;
      requestBoxesRefresh(true);
    }, 35000);
  }

  function wireEvents() {
    const wm = window.pywebview ? window.pywebview.api : null;
    void wm;
    const minBtn = $('#win-min');
    const maxBtn = $('#win-max');
    const closeBtn = $('#win-close');
    if (minBtn) minBtn.addEventListener('click', () => state.api.window_minimize().catch(() => {}));
    if (maxBtn) {
      maxBtn.addEventListener('click', () => {
        if (!state.introDone) return;
        state.api.window_toggle_maximize().catch(() => {});
      });
    }
    if (closeBtn) closeBtn.addEventListener('click', () => state.api.window_close().catch(() => {}));

    const conn = $('#connection-card');
    if (conn) conn.addEventListener('click', () => switchView('settings'));

    if (state.mode === 'updates') {
      const dz = $('#bundle-drop');
      if (dz) {
        dz.addEventListener('click', onBundlePick);
        ['dragenter', 'dragover'].forEach((evt) => {
          dz.addEventListener(evt, (event) => {
            event.preventDefault();
            if (!state.publishing) dz.classList.add('dragging');
          });
        });
        dz.addEventListener('dragleave', (event) => {
          if (!dz.contains(event.relatedTarget)) dz.classList.remove('dragging');
        });
        dz.addEventListener('drop', (event) => {
          event.preventDefault();
          dz.classList.remove('dragging');
        });
      }
      document.addEventListener('dragover', (event) => event.preventDefault());
      document.addEventListener('drop', (event) => {
        event.preventDefault();
        if (dz) dz.classList.remove('dragging');
      });
      const publishBtn = $('#publish-btn');
      if (publishBtn) publishBtn.addEventListener('click', onPublish);
      const cancelBtn = $('#cancel-btn');
      if (cancelBtn) cancelBtn.addEventListener('click', onCancelPublish);
      const refreshBtn = $('#refresh-btn');
      if (refreshBtn) refreshBtn.addEventListener('click', onRefreshClick);
      const boxesRefreshBtn = $('#boxes-refresh-btn');
      if (boxesRefreshBtn) boxesRefreshBtn.addEventListener('click', () => requestBoxesRefresh(false));
      const boxesAddBtn = $('#boxes-add-btn');
      if (boxesAddBtn) boxesAddBtn.addEventListener('click', () => openBoxForm(null));
      const boxSaveBtn = $('#box-save-btn');
      if (boxSaveBtn) boxSaveBtn.addEventListener('click', onSaveBox);
      const boxCancelBtn = $('#box-cancel-btn');
      if (boxCancelBtn) boxCancelBtn.addEventListener('click', closeBoxForm);
      const boxesListEl = $('#boxes-list');
      if (boxesListEl) {
        boxesListEl.addEventListener('click', onBoxesListClick);
        boxesListEl.addEventListener('change', (event) => {
          const target = event.target;
          if (!target || !target.matches || !target.matches('input[data-box-select]')) return;
          const boxId = target.dataset.boxId || '';
          if (!boxId) return;
          if (target.checked) {
            if (!state.selectedBoxIds.includes(boxId)) state.selectedBoxIds.push(boxId);
          } else {
            state.selectedBoxIds = state.selectedBoxIds.filter((id) => id !== boxId);
          }
          updateBoxesBatchBar();
        });
        boxesListEl.addEventListener('focusout', () => setTimeout(flushPendingBoxesRender, 0));
      }
      const boxesSelectAll = $('#boxes-select-all');
      if (boxesSelectAll) {
        boxesSelectAll.addEventListener('change', () => {
          state.selectedBoxIds = boxesSelectAll.checked ? state.boxes.map((b) => b.id) : [];
          renderBoxes();
        });
      }
      const batchCheck = $('#boxes-batch-check');
      if (batchCheck) batchCheck.addEventListener('click', () => runBatchBoxAction('ota_check'));
      const batchInstall = $('#boxes-batch-install');
      if (batchInstall) batchInstall.addEventListener('click', () => runBatchBoxAction('ota_install'));
      const batchForce = $('#boxes-batch-force');
      if (batchForce) batchForce.addEventListener('click', () => runBatchBoxAction('force_update'));
      document.addEventListener('keydown', (event) => {
        if (event.key === 'F11') {
          event.preventDefault();
          if (state.api && state.api.window_toggle_fullscreen) {
            state.api.window_toggle_fullscreen().catch(() => {});
          }
        }
      });
      const approveBtn = $('#approve-btn');
      if (approveBtn) approveBtn.addEventListener('click', () => confirmDecision(true));
      const refuseBtn = $('#refuse-btn');
      if (refuseBtn) refuseBtn.addEventListener('click', () => confirmDecision(false));
      const approvalDownloadBtn = $('#approval-download-btn');
      if (approvalDownloadBtn) approvalDownloadBtn.addEventListener('click', () => onApprovalDownload(false));
      const approvalSandboxBtn = $('#approval-sandbox-btn');
      if (approvalSandboxBtn) approvalSandboxBtn.addEventListener('click', () => onApprovalDownload(true));
      const approvalOpenFolderBtn = $('#approval-open-folder-btn');
      if (approvalOpenFolderBtn) approvalOpenFolderBtn.addEventListener('click', onOpenApprovalFolder);
      const approvalCancelDownloadBtn = $('#approval-cancel-download-btn');
      if (approvalCancelDownloadBtn) approvalCancelDownloadBtn.addEventListener('click', onCancelApprovalDownload);
      const approvalGithubBtn = $('#approval-github-btn');
      if (approvalGithubBtn) approvalGithubBtn.addEventListener('click', onOpenRequestOnGitHub);
      const saveTokenBtn = $('#updates-save-token-btn');
      if (saveTokenBtn) saveTokenBtn.addEventListener('click', onSaveToken);
      const tokenInput = $('#updates-token-input');
      if (tokenInput) {
        tokenInput.addEventListener('keydown', (event) => {
          if (event.key === 'Enter') onSaveToken();
        });
      }
      const rangerBtn = $('#ranger-btn');
      if (rangerBtn) rangerBtn.addEventListener('click', onRanger);
      const closeAppBtn = $('#close-app-btn');
      if (closeAppBtn) closeAppBtn.addEventListener('click', () => state.api.window_close().catch(() => {}));
      const saveBoxBtn = $('#save-box-btn');
      if (saveBoxBtn) saveBoxBtn.addEventListener('click', onSaveBoxSettings);
      const boxTokenInput = $('#box-token-input');
      if (boxTokenInput) {
        boxTokenInput.addEventListener('keydown', (event) => {
          if (event.key === 'Enter') onSaveBoxSettings();
        });
      }
      const clearFinishedBtn = $('#clear-finished-btn');
      if (clearFinishedBtn) clearFinishedBtn.addEventListener('click', onClearFinished);
      const appUpdateCheckBtn = $('#app-update-check-btn');
      if (appUpdateCheckBtn) appUpdateCheckBtn.addEventListener('click', onCheckAppUpdate);
      const appUpdateInstallBtn = $('#app-update-install-btn');
      if (appUpdateInstallBtn) appUpdateInstallBtn.addEventListener('click', onInstallAppUpdate);
      const versionInput = $('#bundle-version');
      if (versionInput) {
        versionInput.addEventListener('input', () => {
          const status = $('#publish-status');
          if (status && !state.publishing && state.fileKind !== 'iso') {
            status.textContent = 'Prêt à envoyer pour approbation.';
            status.className = 'status-text';
          }
        });
      }
    } else {
      const dz = $('#iso-drop');
      if (dz) dz.addEventListener('click', onIsoPick);
      const sendBtn = $('#iso-send-btn');
      if (sendBtn) sendBtn.addEventListener('click', onIsoSend);
      const saveBtn = $('#iso-save-settings-btn');
      if (saveBtn) saveBtn.addEventListener('click', onSaveIsoSettings);
      const tokenInput = $('#iso-token-input');
      if (tokenInput) {
        tokenInput.addEventListener('keydown', (event) => {
          if (event.key === 'Enter') onSaveIsoSettings();
        });
      }
    }

    const copyBtn = $('#copy-log-btn');
    if (copyBtn) {
      copyBtn.addEventListener('click', async () => {
        const text = state.logLines.join('\n');
        if (!text) {
          showToast('info', 'Journal vide', 'Aucune ligne à copier.');
          return;
        }
        try {
          await navigator.clipboard.writeText(text);
          showToast('success', 'Journal copié', 'Le contenu du journal est dans le presse-papiers.');
        } catch (_err) {
          const list = $('#log-list');
          if (list) {
            const range = document.createRange();
            range.selectNodeContents(list);
            const sel = window.getSelection();
            sel.removeAllRanges();
            sel.addRange(range);
          }
          showToast('warn', 'Copie manuelle', 'Le texte du journal est sélectionné : Ctrl+C pour copier.');
        }
      });
    }
  }

  // ---------------------------------------------------------------------
  // Animation d'ouverture (vidéo 3D, passable avec Échap ou un clic)
  // ---------------------------------------------------------------------

  // ---------------------------------------------------------------------
  // Initialisation
  // ---------------------------------------------------------------------

  async function init() {
    state.api = await resolveApi();
    const boot = await state.api.bootstrap();
    state.mode = boot.mode === 'iso' ? 'iso' : 'updates';
    state.hasToken = !!boot.has_token;
    state.tokenSaved = !!boot.token_saved;
    state.repo = boot.repo || '';
    state.tracking = Array.isArray(boot.tracking) ? boot.tracking : [];
    state.hasActiveTracking = !!boot.has_active_tracking;
    state.boxUrl = boot.box_url || '';
    state.boxTokenSaved = !!boot.box_token_saved;
    state.boxConfigured = !!boot.box_configured;
    state.boxes = Array.isArray(boot.boxes) ? boot.boxes : [];
    state.appVersion = boot.version || state.appVersion;

    document.title =
      state.mode === 'updates'
        ? 'Miles Updates — publication et approbation'
        : 'Miles ISO Drop — envoi privé des ISO MILES';
    const titlebarTag = $('#titlebar-tag');
    if (titlebarTag) titlebarTag.textContent = state.mode === 'updates' ? 'Updates' : 'ISO Drop';
    const brandTag = $('#brand-tag');
    if (brandTag) brandTag.textContent = state.mode === 'updates' ? 'UPDATES CONSOLE' : 'ISO DROP';

    applyMode(state.mode);
    buildNav(state.mode);
    if (state.mode === 'iso') {
      const repoInput = $('#iso-repo-input');
      if (repoInput) repoInput.value = state.repo || 'Miles-corp/miles-iso-private';
    }
    if (state.mode === 'updates') {
      const boxUrlInput = $('#box-url-input');
      if (boxUrlInput) boxUrlInput.value = state.boxUrl || '';
      updateBoxSettingsFeedback();
    }
    wireEvents();
    if (state.mode === 'updates') {
      renderBoxes();
      startBoxesAutoRefresh();
      if (state.boxes.length) {
        setTimeout(() => {
          if (state.api && state.api.check_boxes) state.api.check_boxes().catch(() => {});
        }, 800);
      }
    }
    const initialView = boot.initial_view || (state.mode === 'iso' ? 'send' : 'settings');
    if (initialView === 'suivi') state.forceSuiviTab = true;
    switchView(initialView, false);
    updateConnection();
    if (state.mode === 'updates') {
      renderTracking();
      renderAppUpdateUI();
      if (state.api && state.api.check_app_update) {
        setTimeout(() => {
          if (state.api && state.api.check_app_update) state.api.check_app_update().catch(() => {});
        }, 700);
      }
    }

    if (boot.welcome && boot.welcome.title) {
      setTimeout(() => showToast('info', boot.welcome.title, boot.welcome.message), 380);
    }

    if (state.mode === 'updates') {
      if (state.hasToken) {
        ensureRefreshLoop();
        if (state.api && state.api.check_token) state.api.check_token().catch(() => {});
      } else {
        const syncText = $('#approvals-sync');
        if (syncText) syncText.textContent = 'Enregistrez un jeton dans Réglages pour actualiser les approbations.';
        applyTokenInfo({ ok: false, has_token: false, login: '', error: 'Aucun jeton enregistré.' });
      }
    }

    setInterval(pollOnce, 250);
    pollOnce();
  }

  document.addEventListener('DOMContentLoaded', () => {
    state.introDone = true;
    init().catch((err) => {
      const title = $('#page-title');
      const sub = $('#page-subtitle');
      if (title) title.textContent = 'Interface indisponible';
      if (sub) sub.textContent = 'Impossible de démarrer le pont local : ' + String(err && err.message ? err.message : err).slice(0, 180);
      showToast('error', 'Interface indisponible', 'Fermez puis relancez l’application.');
    });
  });
})();
