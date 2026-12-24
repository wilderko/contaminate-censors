(() => {
  const csrfMeta = document.querySelector('meta[name="csrf-token"]');
  const baseMeta = document.querySelector('meta[name="base-path"]');
  const csrfToken = csrfMeta ? csrfMeta.getAttribute('content') || '' : '';
  const basePath = baseMeta ? baseMeta.getAttribute('content') || '' : '';

  function showToast(msg, isError = false) {
    const el = document.getElementById('toast');
    if (!el) return;
    el.textContent = msg;
    el.style.borderColor = isError ? '#ef4444' : '#3b82f6';
    el.classList.remove('hidden');
    clearTimeout(el._timer);
    el._timer = setTimeout(() => el.classList.add('hidden'), 4500);
  }

  async function apiPost(path, payload) {
    const resp = await fetch(`${basePath}${path}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRF-Token': csrfToken,
      },
      credentials: 'same-origin',
      body: JSON.stringify(payload || {}),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.detail || `HTTP ${resp.status}`);
    }
    return data;
  }

  // Shadow / Live mode toggle
  const modeBtn = document.getElementById('toggle-mode-btn');
  if (modeBtn) {
    modeBtn.addEventListener('click', async () => {
      const current = modeBtn.dataset.currentMode || 'shadow';
      const target = current === 'shadow' ? 'live' : 'shadow';
      const confirmMsg = target === 'live'
        ? 'Prepnutím na LIVE začne agent automaticky odosielať rutinné/FAQ odpovede a blokovať vulgárne účty. Pokračovať?'
        : 'Prepnúť späť na bezpečný SHADOW režim (všetko na ručné schválenie)?';
      if (!window.confirm(confirmMsg)) return;
      try {
        await apiPost('/api/mode', { mode: target });
        window.location.reload();
      } catch (err) {
        showToast(`Chyba prepnutia režimu: ${err.message}`, true);
      }
    });
  }

  // Review item actions
  document.querySelectorAll('.item-card').forEach((card) => {
    const itemId = card.dataset.itemId;
    const textarea = card.querySelector('.draft-textarea');
    const promptInput = card.querySelector('.prompt-input');
    const scopeSelect = card.querySelector('.scope-select');
    const saveRuleCheck = card.querySelector('.save-rule-check');
    const learnedNote = card.querySelector('.learned-note');

    const approveBtn = card.querySelector('.btn-approve');
    if (approveBtn && textarea) {
      approveBtn.addEventListener('click', async () => {
        const text = textarea.value.trim();
        if (!text) {
          showToast('Odpoveď nesmie byť prázdna.', true);
          return;
        }
        approveBtn.disabled = true;
        try {
          await apiPost(`/api/items/${itemId}/approve`, { reply_text: text });
          showToast(`Odpoveď #${itemId} odoslaná.`);
          card.remove();
        } catch (err) {
          showToast(`Odoslanie zlyhalo: ${err.message}`, true);
          approveBtn.disabled = false;
        }
      });
    }

    const promptBtn = card.querySelector('.btn-prompt');
    if (promptBtn && promptInput && textarea) {
      promptBtn.addEventListener('click', async () => {
        const prompt = promptInput.value.trim();
        if (!prompt) {
          showToast('Napíš najprv inštrukciu pre agenta.', true);
          return;
        }
        promptBtn.disabled = true;
        promptBtn.textContent = 'Generujem...';
        try {
          const res = await apiPost(`/api/items/${itemId}/prompt`, {
            prompt,
            save_rule: saveRuleCheck ? saveRuleCheck.checked : true,
            scope_account: scopeSelect ? scopeSelect.value : '*',
          });
          textarea.value = res.draft_reply || textarea.value;
          promptInput.value = '';
          if (res.rule && learnedNote) {
            learnedNote.textContent = `✓ Uložené pravidlo #${res.rule.id}: ${res.rule.condition_summary}`;
            learnedNote.classList.remove('hidden');
          }
          showToast('Návrh prepracovaný. Skontroluj ho a klikni Schváliť.');
        } catch (err) {
          showToast(`Chyba generovania: ${err.message}`, true);
        } finally {
          promptBtn.disabled = false;
          promptBtn.textContent = 'Prepracovať promptom';
        }
      });
    }

    const blockBtn = card.querySelector('.btn-block');
    if (blockBtn) {
      blockBtn.addEventListener('click', async () => {
        if (!window.confirm('Naozaj zablokovať tohto používateľa na danej platforme?')) return;
        blockBtn.disabled = true;
        try {
          const res = await apiPost(`/api/items/${itemId}/block`, {});
          showToast(res.platform_executed ? 'Používateľ zablokovaný na platforme.' : 'Zaznamenané do blocklistu (platforma nepodporuje API block).');
          card.remove();
        } catch (err) {
          showToast(`Blokovanie zlyhalo: ${err.message}`, true);
          blockBtn.disabled = false;
        }
      });
    }

    const dismissBtn = card.querySelector('.btn-dismiss');
    if (dismissBtn) {
      dismissBtn.addEventListener('click', async () => {
        dismissBtn.disabled = true;
        try {
          await apiPost(`/api/items/${itemId}/dismiss`, {});
          showToast(`Položka #${itemId} uzavretá.`);
          card.remove();
        } catch (err) {
          showToast(`Chyba: ${err.message}`, true);
          dismissBtn.disabled = false;
        }
      });
    }
  });

  // Rules management
  const newRuleForm = document.getElementById('new-rule-form');
  if (newRuleForm) {
    newRuleForm.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const fd = new FormData(newRuleForm);
      try {
        await apiPost('/api/rules', {
          condition_summary: fd.get('condition_summary'),
          scope_account: fd.get('scope_account'),
          scope_topic: fd.get('scope_topic'),
          instruction: fd.get('instruction'),
        });
        window.location.reload();
      } catch (err) {
        showToast(`Chyba: ${err.message}`, true);
      }
    });
  }

  document.querySelectorAll('.rule-card').forEach((card) => {
    const rid = card.dataset.ruleId;
    const delBtn = card.querySelector('.btn-rule-delete');
    if (delBtn) {
      delBtn.addEventListener('click', async () => {
        if (!window.confirm(`Zmazať pravidlo #${rid}?`)) return;
        try {
          await apiPost(`/api/rules/${rid}/delete`, {});
          card.remove();
          showToast(`Pravidlo #${rid} zmazané.`);
        } catch (err) {
          showToast(`Chyba: ${err.message}`, true);
        }
      });
    }
  });

  // Audit page buttons
  const pollBtn = document.getElementById('btn-poll-now');
  if (pollBtn) {
    pollBtn.addEventListener('click', async () => {
      pollBtn.disabled = true;
      pollBtn.textContent = 'Kontrolujem kanály...';
      try {
        const res = await apiPost('/api/poll-now', {});
        const summary = res.summary || {};
        const errors = Object.entries(summary)
          .filter(([, info]) => info && info.error)
          .map(([id, info]) => `${id}: ${info.error}`);
        if (errors.length > 0) {
          showToast(`Poll dokončený s chybami — ${errors.join(' | ')}`, true);
        } else {
          showToast(`Poll hotový: ${JSON.stringify(summary)}`);
        }
        setTimeout(() => window.location.reload(), 1500);
      } catch (err) {
        showToast(`Poll zlyhal: ${err.message}`, true);
      } finally {
        pollBtn.disabled = false;
        pollBtn.textContent = 'Spustiť poll všetkých kanálov';
      }
    });
  }

  const kbBtn = document.getElementById('btn-reindex-kb');
  if (kbBtn) {
    kbBtn.addEventListener('click', async () => {
      kbBtn.disabled = true;
      kbBtn.textContent = 'Indexujem...';
      try {
        const res = await apiPost('/api/kb/reindex', {});
        showToast(`KB preindexovaná: ${JSON.stringify(res.stats)}`);
        setTimeout(() => window.location.reload(), 1500);
      } catch (err) {
        showToast(`Indexácia zlyhala: ${err.message}`, true);
      } finally {
        kbBtn.disabled = false;
        kbBtn.textContent = 'Preindexovať Knowledge Base';
      }
    });
  }

  // ------------------------------------------------------------------
  // WebAuthn / Passkeys (strict CSP, zero inline JS)
  // ------------------------------------------------------------------
  function b64urlToBuf(b64url) {
    const pad = '='.repeat((4 - (b64url.length % 4)) % 4);
    const b64 = (b64url + pad).replace(/-/g, '+').replace(/_/g, '/');
    const raw = window.atob(b64);
    const out = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out.buffer;
  }

  function bufToB64url(buf) {
    const bytes = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
    let bin = '';
    for (let i = 0; i < bytes.byteLength; i++) bin += String.fromCharCode(bytes[i]);
    return window.btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  }

  function toB64url(val) {
    if (!val) return '';
    if (typeof val === 'string') {
      return val.trim().replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    }
    if (ArrayBuffer.isView(val)) {
      return bufToB64url(new Uint8Array(val.buffer, val.byteOffset, val.byteLength));
    }
    if (
      val instanceof ArrayBuffer ||
      Object.prototype.toString.call(val) === '[object ArrayBuffer]' ||
      (typeof val === 'object' && typeof val.byteLength === 'number')
    ) {
      return bufToB64url(val);
    }
    if (Array.isArray(val)) {
      return bufToB64url(new Uint8Array(val));
    }
    return '';
  }

  function validAttachment(val) {
    return val === 'platform' || val === 'cross-platform' ? val : undefined;
  }

  function parseCreationOptions(opts) {
    const copy = Object.assign({}, opts);
    copy.challenge = b64urlToBuf(opts.challenge);
    copy.user = Object.assign({}, opts.user, { id: b64urlToBuf(opts.user.id) });
    if (Array.isArray(opts.excludeCredentials)) {
      copy.excludeCredentials = opts.excludeCredentials.map((c) => Object.assign({}, c, { id: b64urlToBuf(c.id) }));
    }
    return copy;
  }

  function parseRequestOptions(opts) {
    const copy = Object.assign({}, opts);
    copy.challenge = b64urlToBuf(opts.challenge);
    if (Array.isArray(opts.allowCredentials)) {
      copy.allowCredentials = opts.allowCredentials.map((c) => Object.assign({}, c, { id: b64urlToBuf(c.id) }));
    }
    return copy;
  }

  function serializeRegistrationCredential(cred) {
    const resp = cred && cred.response ? cred.response : {};
    let json = null;
    try {
      if (typeof cred.toJSON === 'function') json = cred.toJSON();
    } catch (_) {
      json = null;
    }
    const jResp = json && json.response ? json.response : {};
    const rawId = toB64url(cred.rawId) || toB64url(json && json.rawId) || toB64url(cred.id) || '';
    const clientDataJSON = toB64url(resp.clientDataJSON) || toB64url(jResp.clientDataJSON);
    const attestationObject = toB64url(resp.attestationObject) || toB64url(jResp.attestationObject);
    let transports = [];
    try {
      if (typeof resp.getTransports === 'function') transports = resp.getTransports() || [];
    } catch (_) {
      transports = [];
    }
    if (!transports.length && Array.isArray(jResp.transports)) transports = jResp.transports;
    let extResults = {};
    try {
      if (typeof cred.getClientExtensionResults === 'function') extResults = cred.getClientExtensionResults() || {};
    } catch (_) {
      extResults = (json && json.clientExtensionResults) || {};
    }
    return {
      id: toB64url(cred.id) || rawId,
      rawId,
      type: cred.type || 'public-key',
      authenticatorAttachment: validAttachment(cred.authenticatorAttachment || (json && json.authenticatorAttachment)),
      response: {
        clientDataJSON,
        attestationObject,
        transports,
      },
      clientExtensionResults: extResults,
    };
  }

  function serializeAuthenticationCredential(cred) {
    const resp = cred && cred.response ? cred.response : {};
    let json = null;
    try {
      if (typeof cred.toJSON === 'function') json = cred.toJSON();
    } catch (_) {
      json = null;
    }
    const jResp = json && json.response ? json.response : {};
    const rawId = toB64url(cred.rawId) || toB64url(json && json.rawId) || toB64url(cred.id) || '';
    const userHandle = toB64url(resp.userHandle) || toB64url(jResp.userHandle) || null;
    let extResults = {};
    try {
      if (typeof cred.getClientExtensionResults === 'function') extResults = cred.getClientExtensionResults() || {};
    } catch (_) {
      extResults = (json && json.clientExtensionResults) || {};
    }
    return {
      id: toB64url(cred.id) || rawId,
      rawId,
      type: cred.type || 'public-key',
      authenticatorAttachment: validAttachment(cred.authenticatorAttachment || (json && json.authenticatorAttachment)),
      response: {
        clientDataJSON: toB64url(resp.clientDataJSON) || toB64url(jResp.clientDataJSON),
        authenticatorData: toB64url(resp.authenticatorData) || toB64url(jResp.authenticatorData),
        signature: toB64url(resp.signature) || toB64url(jResp.signature),
        userHandle,
      },
      clientExtensionResults: extResults,
    };
  }

  const webauthnSupported = Boolean(window.PublicKeyCredential && navigator.credentials);

  // Passkey registration (/passkeys page)
  const pkRegForm = document.getElementById('passkey-register-form');
  const pkUnsupported = document.getElementById('passkey-unsupported');
  if (pkRegForm) {
    const regBtn = document.getElementById('btn-passkey-register');
    const labelInput = document.getElementById('passkey-label');
    if (!webauthnSupported) {
      if (pkUnsupported) pkUnsupported.classList.remove('hidden');
      if (regBtn) regBtn.disabled = true;
    } else {
      pkRegForm.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        if (regBtn) {
          regBtn.disabled = true;
          regBtn.textContent = 'Čakám na Passkey...';
        }
        try {
          const start = await apiPost('/api/passkeys/register/options', {});
          const publicKey = parseCreationOptions(start.options);
          const cred = await navigator.credentials.create({ publicKey });
          if (!cred) throw new Error('Registrácia passkey bola zrušená.');
          const payload = serializeRegistrationCredential(cred);
          const label = labelInput ? labelInput.value.trim() : '';
          await apiPost('/api/passkeys/register/verify', {
            challenge_id: start.challenge_id,
            credential: payload,
            label,
          });
          showToast('Passkey úspešne pridaný.');
          setTimeout(() => window.location.reload(), 600);
        } catch (err) {
          const msg = err && err.name === 'NotAllowedError'
            ? 'Registrácia passkey bola zrušená alebo vypršala.'
            : (err && err.message ? err.message : String(err));
          showToast(`Chyba: ${msg}`, true);
        } finally {
          if (regBtn) {
            regBtn.disabled = false;
            regBtn.textContent = '+ Pridať Passkey';
          }
        }
      });
    }
  }

  // Delete registered passkey
  document.querySelectorAll('.passkey-row').forEach((row) => {
    const pkId = row.dataset.passkeyId;
    const delBtn = row.querySelector('.btn-passkey-delete');
    if (delBtn) {
      delBtn.addEventListener('click', async () => {
        if (!window.confirm('Naozaj zmazať tento Passkey?')) return;
        delBtn.disabled = true;
        try {
          await apiPost(`/api/passkeys/${pkId}/delete`, {});
          row.remove();
          showToast('Passkey zmazaný.');
        } catch (err) {
          showToast(`Chyba: ${err.message}`, true);
          delBtn.disabled = false;
        }
      });
    }
  });

  // Passkey login (/login page)
  const pkLoginBtn = document.getElementById('btn-passkey-login');
  const pkLoginErr = document.getElementById('passkey-login-error');
  if (pkLoginBtn) {
    if (!webauthnSupported) {
      pkLoginBtn.disabled = true;
      pkLoginBtn.textContent = '🔑 Passkey nepodporovaný v tomto prehliadači';
    } else {
      pkLoginBtn.addEventListener('click', async () => {
        if (pkLoginErr) pkLoginErr.classList.add('hidden');
        pkLoginBtn.disabled = true;
        pkLoginBtn.textContent = '🔑 Čakám na overenie Passkey...';
        try {
          const start = await apiPost('/api/passkeys/login/options', {});
          const publicKey = parseRequestOptions(start.options);
          const cred = await navigator.credentials.get({ publicKey });
          if (!cred) throw new Error('Prihlásenie cez Passkey bolo zrušené.');
          const payload = serializeAuthenticationCredential(cred);
          const res = await apiPost('/api/passkeys/login/verify', {
            challenge_id: start.challenge_id,
            credential: payload,
          });
          window.location.href = res.redirect || `${basePath}/`;
        } catch (err) {
          const msg = err && err.name === 'NotAllowedError'
            ? 'Overenie Passkey bolo zrušené alebo vypršalo.'
            : (err && err.message ? err.message : String(err));
          if (pkLoginErr) {
            pkLoginErr.textContent = msg;
            pkLoginErr.classList.remove('hidden');
          } else {
            showToast(`Prihlásenie zlyhalo: ${msg}`, true);
          }
          pkLoginBtn.disabled = false;
          pkLoginBtn.textContent = '🔑 Prihlásiť sa cez Passkey';
        }
      });
    }
  }
})();
