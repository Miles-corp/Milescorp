(() => {
  'use strict';

  const KB = (window.MILES_KB && Array.isArray(window.MILES_KB.articles)) ? window.MILES_KB.articles : [];
  const articlesById = new Map(KB.map((a) => [a.id, a]));

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  function escapeHtml(value) {
    return String(value || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function formatInline(text) {
    return escapeHtml(text).replace(/`([^`]+)`/g, '<code>$1</code>');
  }

  function norm(value) {
    return String(value || '')
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLowerCase()
      .replace(/[^a-z0-9./_-]+/g, ' ')
      .replace(/\s+/g, ' ')
      .trim();
  }

  function tokenize(value) {
    return norm(value)
      .split(/[^a-z0-9_]+/)
      .map((t) => t.replace(/^(l|le|la|les|un|une|des|de|du|d|au|aux|a|et|ou|pour|sur|en|avec|est|ce|cette|que|qui|quoi|comment|mon|ma|mes|ton|ta|tes|son|sa|ses|je|tu|il|on|nous|vous|ils|dans|par|plus|pas|ne|se|sur|sous|entre|comme|quand|quel|quelle|quels|quelles)$/u, ''))
      .filter(Boolean);
  }

  const STOPWORDS = new Set([
    'le', 'la', 'les', 'un', 'une', 'des', 'de', 'du', 'd', 'au', 'aux', 'a', 'et', 'ou', 'pour', 'sur', 'en',
    'avec', 'est', 'ce', 'cette', 'que', 'qui', 'quoi', 'comment', 'mon', 'ma', 'mes', 'ton', 'ta', 'tes',
    'son', 'sa', 'ses', 'je', 'tu', 'il', 'on', 'nous', 'vous', 'ils', 'dans', 'par', 'plus', 'pas', 'ne',
    'se', 'sous', 'entre', 'comme', 'quand', 'quel', 'quelle', 'quels', 'quelles', 'the', 'to', 'how', 'where',
    'is', 'it', 'of', 'and', 'for', 'do', 'can', 'i', 'my', 'we', 'you', 'what', 'why', 'ca', 'cela', 'cest',
    'c', 'est', 'sont', 'etre', 'avoir', 'fait', 'faire', 'peut', 'peux', 'veux', 'faut', 'il', 'y', 'en', 'un'
  ]);

  const SYNONYMS = {
    maj: ['mise', 'jour', 'update', 'mettre', 'mise'],
    update: ['mise', 'jour', 'maj', 'mettre'],
    mise: ['maj', 'update', 'jour'],
    jour: ['maj', 'update'],
    maj: ['mise', 'jour', 'update'],
    logiciel: ['application', 'app', 'miles', 'updates'],
    application: ['logiciel', 'app', 'miles'],
    app: ['logiciel', 'application'],
    collegue: ['collegues', 'fondateur', 'iopjklad', 'collaborateur'],
    collegues: ['collegue', 'fondateur', 'iopjklad'],
    fondateur: ['collegue', 'iopjklad', 'dripmind'],
    recevoir: ['recoit', 'arrive', 'telecharge', 'installer'],
    automatique: ['auto', 'seul', 'demarre'],
    jeton: ['token', 'secret', 'cle', 'github'],
    token: ['jeton', 'secret', 'github'],
    github: ['token', 'jeton', 'release', 'workflow'],
    box: ['boite', 'miles', 'companion', 'controleur', 'mini'],
    boite: ['box', 'miles'],
    ssh: ['connexion', 'connecter', 'cle', 'miles-box', 'terminal'],
    connecter: ['connexion', 'ssh', 'miles'],
    ou: ['trouve', 'emplacement', 'chemin', 'fichier'],
    trouve: ['ou', 'chemin', 'emplacement'],
    fichier: ['chemin', 'fichier', 'etc'],
    iso: ['image', 'flash', 'rufus', 'usb', 'ab8', 'installation'],
    image: ['iso', 'installation'],
    flash: ['flasher', 'iso', 'usb', 'rufus', 'ab8'],
    flasher: ['flash', 'iso', 'usb', 'rufus'],
    flashee: ['flash', 'iso', 'ab8'],
    raucb: ['bundle', 'ota', 'colis', 'paquet', 'enligne'],
    bundle: ['raucb', 'ota', 'enligne'],
    ota: ['bundle', 'raucb', 'enligne'],
    enligne: ['ota', 'bundle', 'box', 'distance', 'sans'],
    distance: ['enligne', 'ota'],
    approuver: ['approbation', 'valider', 'accepter', 'confirmer', 'decision'],
    approbation: ['approuver', 'valider', 'accepter', 'workflow'],
    approbations: ['approuver', 'demande', 'attente'],
    approuve: ['approuver', 'approbation', 'valider'],
    valider: ['approuver', 'accepter', 'approbation'],
    accepter: ['approuver', 'valider', 'approbation'],
    telecharger: ['download', 'recuperer', 'sandbox', 'verifier'],
    telechargement: ['telecharger', 'download'],
    sandbox: ['isole', 'virus', 'defender', 'tester', 'securise', 'sandbox'],
    virus: ['sandbox', 'isole', 'defender', 'securite'],
    isole: ['sandbox', 'isole', 'defender'],
    bloque: ['blocage', 'bloquer', '89', '88', 'concurrence', 'attente'],
    bloquer: ['bloque', 'blocage', 'concurrence', 'attente'],
    blocage: ['bloque', 'bloquer', 'concurrence'],
    demande: ['demande', 'approbation', 'requete', 'workflow'],
    demande: ['approbation', 'requete', 'workflow'],
    installer: ['installation', 'paquet', 'zip', 'logiciel'],
    installation: ['installer', 'paquet', 'logiciel'],
    paquet: ['zip', 'logiciel', 'installer'],
    version: ['maj', 'mise', 'jour', 'update', 'ab8', 'ab9', '1.0'],
    ab9: ['miles', 'update', '1.0', 'prochaine', 'version'],
    ab8: ['iso', 'flash', 'version', '1.1.0'],
    prochaine: ['ab9', '1.0', 'future', 'version'],
    suivi: ['ranger', 'progression', 'tracking', 'notifications'],
    ranger: ['suivi', 'onglet', 'progression'],
    notification: ['notifications', 'reouverture', 'alerte', 'toast'],
    notifications: ['notification', 'reouverture', 'alerte'],
    erreur: ['depannage', 'probleme', 'bug', 'traceback'],
    probleme: ['depannage', 'erreur', 'bug'],
    plantage: ['crash', 'bug', 'lancement', 'video', 'webview2'],
    crash: ['plantage', 'bug', 'lancement'],
    lancement: ['demarrage', 'lancer', 'ouvrir'],
    video: ['intro', 'animation', 'webview2'],
    intro: ['video', 'animation'],
    doc: ['documentation', 'guide', 'recherche'],
    documentation: ['recherche', 'guide'],
    token: ['jeton', 'github', 'secret'],
    status: ['status.token', 'companion', 'suivi', 'jeton'],
    companion: ['box', 'status', 'suivi', '8787'],
    jaune: [], orange: []
  };

  const INTENTS = [
    {
      id: 'maj-app',
      weight: 10,
      test: (q) => /(collegue|collegues|fondateur|iopjklad)/.test(q) && /(logiciel|application|app|mise a jour|maj|update|recevoir|recoit)/.test(q)
    },
    {
      id: 'maj-logiciel-collegues',
      weight: 7,
      test: (q) => /(mettre a jour|mise a jour|maj|update)/.test(q) && /(logiciel|application|app|collegue|collegues|fondateur)/.test(q)
    },
    {
      id: 'box-ssh-jeton',
      weight: 10,
      test: (q) => /(github\.token|miles-ab-update|\/etc\/|status\.token|status token)/.test(q) || (/(jeton|token)/.test(q) && /(box|ssh|ou|trouve|lecture)/.test(q))
    },
    {
      id: 'maj-box-en-ligne',
      weight: 7,
      test: (q) => /(box|boite)/.test(q) && /(en ligne|ota|bundle|raucb|sans usb|automatique|telecharge)/.test(q)
    },
    {
      id: 'depannage-envoi',
      weight: 8,
      test: (q) => /(89|88|90|bloque|blocage|concurrence|pending|voit pas|pas recu|pas de demande)/.test(q) && /(envoi|iso|approb|demande|collegue|workflow)/.test(q)
    },
    {
      id: 'approuver-demande',
      weight: 6,
      test: (q) => /(sandbox|virus|isole|telecharger|verifier|approuver|refuser|accepter la demande)/.test(q) && /(iso|bundle|demande|approb|fichier|sandbox)/.test(q)
    },
    {
      id: 'miles-update-1-0',
      weight: 9,
      test: (q) => /(ab9|miles update 1\.0|1\.0|prochaine version|nouvelle version systeme)/.test(q)
    },
    {
      id: 'flash-ab8',
      weight: 6,
      test: (q) => /(ab8|flashe|flashee|flasher|flash)/.test(q) && /(iso|box|verifier|provision|systeme)/.test(q)
    },
    {
      id: 'depannage-app',
      weight: 7,
      test: (q) => /(installateur|traceback|python|webview|plante|plantage|fermer le programme|crash|bug)/.test(q) && !/(logiciel.*collegue|mettre a jour.*collegue)/.test(q)
    },
    {
      id: 'publier-bundle',
      weight: 6,
      test: (q) => /(bundle|raucb|ota|ab-latest)/.test(q) && /(publier|envoyer|mettre|jour|creer)/.test(q)
    },
    {
      id: 'publier-iso',
      weight: 6,
      test: (q) => /(iso|image)/.test(q) && /(publier|envoyer|deposer|glisser|flash|rufus)/.test(q)
    },
    {
      id: 'suivi-ranger',
      weight: 6,
      test: (q) => /(suivi|ranger|tracking|notification)/.test(q)
    },
    {
      id: 'tokens-github',
      weight: 5,
      test: (q) => /(jeton|token|fine-grained|permissions)/.test(q) && /(creer|permission|compte|pc|collegue)/.test(q)
    },
    {
      id: 'intro-video',
      weight: 5,
      test: (q) => /(intro|video|animation|photorealiste)/.test(q)
    }
  ];

  function expandTokens(tokens) {
    const out = new Map();
    for (const token of tokens) {
      if (!token || STOPWORDS.has(token)) continue;
      out.set(token, Math.max(out.get(token) || 0, 1));
      const syns = SYNONYMS[token] || [];
      for (const syn of syns) {
        if (syn && !STOPWORDS.has(syn)) out.set(syn, Math.max(out.get(syn) || 0, 0.55));
      }
    }
    return out;
  }

  function articleText(article) {
    return [
      article.title || '',
      (article.tags || []).join(' '),
      article.summary || '',
      article.note || '',
      article.category || '',
      ...(article.steps || [])
    ].join(' ');
  }

  function tokenFrequency(tokens) {
    const map = new Map();
    for (const t of tokens) map.set(t, (map.get(t) || 0) + 1);
    return map;
  }

  const DOCS = KB.map((article) => {
    const title = tokenize(article.title || '');
    const tags = tokenize((article.tags || []).join(' '));
    const summary = tokenize(article.summary || '');
    const steps = tokenize((article.steps || []).join(' '));
    const all = tokenize(articleText(article));
    return {
      article,
      titleSet: tokenFrequency(title),
      tagSet: tokenFrequency(tags),
      summarySet: tokenFrequency(summary),
      stepSet: tokenFrequency(steps),
      allSet: tokenFrequency(all),
      length: all.length
    };
  });

  function searchArticles(query) {
    const qNorm = norm(query);
    const rawTokens = tokenize(query);
    const expanded = expandTokens(rawTokens);
    const intentHits = INTENTS.filter((intent) => intent.test(qNorm));
    const scored = [];
    for (const doc of DOCS) {
      let score = 0;
      const a = doc.article;
      for (const [token, weight] of expanded.entries()) {
        let hit = 0;
        if (doc.titleSet.has(token)) hit += 5.0;
        if (doc.tagSet.has(token)) hit += 3.4;
        if (doc.summarySet.has(token)) hit += 2.2;
        if (doc.stepSet.has(token)) hit += 1.25;
        if (hit > 0) {
          const tfTitle = doc.titleSet.get(token) || 0;
          const tfTag = doc.tagSet.get(token) || 0;
          const tfAll = doc.allSet.get(token) || 0;
          score += weight * (hit + Math.min(2, tfAll * 0.18) + (tfTitle ? 0.8 : 0) + (tfTag ? 0.4 : 0));
        }
      }
      const titleNorm = norm(a.title || '');
      const summaryNorm = norm(a.summary || '');
      if (qNorm.length > 4 && (titleNorm.includes(qNorm) || summaryNorm.includes(qNorm))) score += 6;
      for (const intent of intentHits) {
        if (intent.id === a.id) score += intent.weight;
        else if (intent.id === 'maj-app' && a.id === 'maj-logiciel-collegues') score += intent.weight + 2;
      }
      // Bonus pour les fiches dont tous les mots-clés importants sont présents.
      if (score > 0 && rawTokens.length >= 2) {
        const meaningful = rawTokens.filter((t) => !STOPWORDS.has(t));
        const present = meaningful.filter((t) => doc.allSet.has(t) || (SYNONYMS[t] || []).some((s) => doc.allSet.has(s)));
        if (meaningful.length && present.length === meaningful.length) score += 2.0;
      }
      if (score > 0) scored.push({ article: a, score });
    }
    scored.sort((x, y) => y.score - x.score);
    return { results: scored, intentHits, qNorm };
  }

  // ------------------------------- Rendu du guide -------------------------------

  let currentArticleId = null;

  function renderNav(filter = '') {
    const nav = $('#guide-nav');
    if (!nav) return;
    nav.innerHTML = '';
    const needle = norm(filter);
    const categories = [];
    const byCat = new Map();
    for (const article of KB) {
      const text = norm([article.title, article.category, (article.tags || []).join(' '), article.summary].join(' '));
      if (needle && !text.includes(needle)) continue;
      if (!byCat.has(article.category)) {
        byCat.set(article.category, []);
        categories.push(article.category);
      }
      byCat.get(article.category).push(article);
    }
    for (const category of categories) {
      for (const article of byCat.get(category)) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'nav-item' + (article.id === currentArticleId ? ' active' : '');
        btn.dataset.article = article.id;
        const cat = document.createElement('span');
        cat.className = 'cat';
        cat.textContent = category;
        const title = document.createElement('span');
        title.textContent = article.title;
        btn.append(cat, title);
        btn.addEventListener('click', () => showArticle(article.id));
        nav.append(btn);
      }
    }
    if (!nav.children.length) {
      const empty = document.createElement('div');
      empty.className = 'empty-search';
      empty.textContent = 'Aucun guide ne correspond à cette recherche.';
      nav.append(empty);
    }
  }

  function renderHome() {
    currentArticleId = null;
    renderNav(($('#guide-search') || {}).value || '');
    const view = $('#article-view');
    if (!view) return;
    const cards = KB.map((a) => `
      <article class="card" data-article="${escapeHtml(a.id)}">
        <span class="tag">${escapeHtml(a.category)}</span>
        <strong>${escapeHtml(a.title)}</strong>
        <span>${escapeHtml(a.summary)}</span>
      </article>`).join('');
    view.innerHTML = `
      <div class="hero">
        <div class="kicker">MILES · Documentation interactive</div>
        <h1>Comment fonctionnent les outils MILES</h1>
        <p class="article-summary">Ce guide local explique Miles Updates, l’envoi et l’approbation des ISO et bundles OTA, le suivi, les jetons, la box MILES et la prochaine version <strong>Miles Update 1.0</strong> (ex-ab9). Cliquez sur un guide ou posez directement une question à l’assistant à droite.</p>
        <div class="related">
          <button type="button" data-article="maj-logiciel-collegues">Mettre à jour les logiciels des collègues</button>
          <button type="button" data-article="box-ssh-jeton">Jeton box github.token</button>
          <button type="button" data-article="maj-box-en-ligne">Mise à jour box en ligne</button>
          <button type="button" data-article="approuver-demande">Approuver / sandbox</button>
        </div>
      </div>
      <div class="kicker" style="margin: 4px 0 10px;">Tous les guides</div>
      <div class="cards">${cards}</div>`;
    bindArticleLinks(view);
  }

  function bindArticleLinks(root) {
    $$('[data-article]', root).forEach((el) => {
      if (el.dataset.bound === '1') return;
      el.dataset.bound = '1';
      el.addEventListener('click', (event) => {
        event.preventDefault();
        const id = el.getAttribute('data-article');
        if (id && articlesById.has(id)) showArticle(id);
      });
    });
  }

  function showArticle(id) {
    const article = articlesById.get(id);
    if (!article) return;
    currentArticleId = id;
    renderNav(($('#guide-search') || {}).value || '');
    const view = $('#article-view');
    if (!view) return;
    const steps = (article.steps || []).map((step) => `<li>${formatInline(step)}</li>`).join('');
    const related = (article.related || [])
      .map((rid) => articlesById.get(rid))
      .filter(Boolean)
      .map((a) => `<button type="button" data-article="${escapeHtml(a.id)}">${escapeHtml(a.title)}</button>`)
      .join('');
    const noteClass = article.noteTone === 'ok' ? ' note ok' : article.noteTone === 'danger' ? ' note danger' : ' note';
    view.innerHTML = `
      <div class="article-card">
        <div class="article-meta">
          <span class="chip">${escapeHtml(article.category)}</span>
          <span class="chip green">Guide MILES</span>
        </div>
        <h1 class="article-title">${escapeHtml(article.title)}</h1>
        <p class="article-summary">${formatInline(article.summary)}</p>
        <h3>Comment faire</h3>
        <ol class="steps">${steps}</ol>
        ${article.note ? `<div class="${noteClass.trim()}">${formatInline(article.note)}</div>` : ''}
        ${related ? `<h3>Voir aussi</h3><div class="related">${related}</div>` : ''}
        <h3>Poser une question</h3>
        <p class="muted">L’assistant à droite répond à partir de ce guide. Essayez par exemple : « Comment mettre à jour les logiciels des collègues ? ».</p>
      </div>`;
    bindArticleLinks(view);
    view.scrollTop = 0;
    if (window.location.hash !== '#' + id) {
      history.replaceState(null, '', '#' + id);
    }
  }

  // ------------------------------- Assistant local -------------------------------

  function appendMessage(role, html) {
    const list = $('#chat-messages');
    if (!list) return null;
    const msg = document.createElement('div');
    msg.className = `chat-msg ${role}`;
    msg.innerHTML = html;
    list.append(msg);
    list.scrollTop = list.scrollHeight;
    bindArticleLinks(msg);
    return msg;
  }

  function buildAnswer(query) {
    const clean = norm(query);
    if (!clean) return '<p class="muted">Posez une question sur les outils MILES (mise à jour, ISO, bundle, jeton box, approbation, sandbox…).</p>';
    if (/^(bonjour|salut|hello|coucou|bonsoir)\b/.test(clean)) {
      return '<p>Bonjour ! Je réponds à partir du guide local MILES. Posez-moi par exemple : « Comment mettre à jour les logiciels des collègues ? », « Où se trouve /etc/miles-ab-update/github.token ? » ou « Comment approuver une ISO en sandbox ? ».</p>';
    }
    if (/^(merci|thanks|ok merci)\b/.test(clean)) {
      return '<p>Avec plaisir. Dites-moi si vous voulez des précisions sur une autre procédure MILES.</p>';
    }
    const { results } = searchArticles(query);
    if (!results.length) {
      return `<p>Je n’ai pas trouvé de fiche correspondant précisément à « ${escapeHtml(query)} ».</p>
        <p class="muted">Reformulez avec un mot-clé : ISO, bundle .raucb, approbation, sandbox, jeton box, SSH, ab8, Miles Update 1.0, mise à jour du logiciel, suivi, Ranger…</p>`;
    }
    const top = results[0];
    const article = top.article;
    const steps = (article.steps || []).slice(0, 6);
    const related = (results.slice(1, 3).map((r) => r.article)).filter((a) => a && a.id !== article.id);
    const answer = [];
    answer.push(`<p><strong>${escapeHtml(article.title)}</strong></p>`);
    answer.push(`<p>${formatInline(article.summary)}</p>`);
    if (steps.length) {
      answer.push('<ol>' + steps.map((s) => `<li>${formatInline(s)}</li>`).join('') + '</ol>');
    }
    if (article.note) {
      answer.push(`<p class="muted">ℹ️ ${formatInline(article.note)}</p>`);
    }
    answer.push(`<button type="button" class="source-btn" data-article="${escapeHtml(article.id)}">Ouvrir le guide : ${escapeHtml(article.title)}</button>`);
    if (related.length) {
      answer.push('<p class="muted" style="margin-top:8px;">Voir aussi : ' + related.map((a) => `<button type="button" class="source-btn" data-article="${escapeHtml(a.id)}">${escapeHtml(a.title)}</button>`).join(' ') + '</p>');
    }
    return answer.join('');
  }

  function askQuestion(question) {
    const text = String(question || '').trim();
    if (!text) return;
    appendMessage('user', escapeHtml(text));
    const input = $('#chat-input');
    if (input) input.value = '';
    const thinking = appendMessage('bot', '<span class="muted">Recherche dans le guide…</span>');
    setTimeout(() => {
      if (thinking) {
        thinking.innerHTML = buildAnswer(text);
        bindArticleLinks(thinking);
        const list = $('#chat-messages');
        if (list) list.scrollTop = list.scrollHeight;
      }
    }, 140);
  }

  // ------------------------------- Initialisation -------------------------------

  function init() {
    renderHome();
    const navSearch = $('#guide-search');
    if (navSearch) {
      navSearch.addEventListener('input', () => renderNav(navSearch.value));
      navSearch.addEventListener('keydown', (event) => {
        if (event.key === 'Enter') {
          const { results } = searchArticles(navSearch.value);
          if (results.length) showArticle(results[0].article.id);
        }
      });
    }
    const form = $('#chat-form');
    const input = $('#chat-input');
    if (form && input) {
      form.addEventListener('submit', (event) => {
        event.preventDefault();
        askQuestion(input.value);
      });
    }
    $$('#chat-suggestions button').forEach((btn) => {
      btn.addEventListener('click', () => askQuestion(btn.dataset.q || btn.textContent));
    });
    appendMessage(
      'bot',
      '<p><strong>Assistant MILES</strong></p><p>Je lis les fiches de ce guide et je réponds localement, sans Internet. Demandez-moi par exemple comment mettre à jour les logiciels des collègues, où trouver <code>/etc/miles-ab-update/github.token</code>, comment approuver une ISO ou comment mettre à jour la box en ligne.</p>'
    );
    const hash = window.location.hash.replace(/^#/, '');
    if (hash && articlesById.has(hash)) {
      showArticle(hash);
    }
  }

  document.addEventListener('DOMContentLoaded', init);
})();
