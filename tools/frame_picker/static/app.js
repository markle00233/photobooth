(function () {
  const state = {
    photos: [],
    frames: [],
    photoOrder: [],
    selectedFrame: null,
    frameGroupFilter: '',
    requiredCount: null,
    compositeDataUrl: null,
    frameHint: 'japanese',
    dragFromIndex: null,
  };

  const $ = (sel) => document.querySelector(sel);

  function photoByRel(rel) {
    return state.photos.find((p) => p.rel === rel);
  }

  function photoOrderIndex(rel) {
    const i = state.photoOrder.indexOf(rel);
    return i >= 0 ? i + 1 : 0;
  }

  function usesSlotNumbers() {
    return state.requiredCount >= 3;
  }

  function slotMarkersHtml(slots) {
    if (!slots || !slots.length) return '';
    let html = '<div class="frame-slots">';
    slots.forEach((slot, i) => {
      const [x, y, w, h] = slot;
      html +=
        '<span class="slot-marker" style="left:' +
        x * 100 +
        '%;top:' +
        y * 100 +
        '%;width:' +
        w * 100 +
        '%;height:' +
        h * 100 +
        '%">' +
        (i + 1) +
        '</span>';
    });
    html += '</div>';
    return html;
  }

  async function loadCatalog() {
    const [pRes, fRes] = await Promise.all([
      fetch('/api/photos'),
      fetch('/api/frames'),
    ]);
    const photosPayload = await pRes.json();
    const framesPayload = await fRes.json();
    state.photos = photosPayload.items || [];
    state.frames = framesPayload.items || [];
    state.frameHint = framesPayload.hint || 'japanese';
    $('#photos-dir').textContent = photosPayload.dir || '';
    renderPhotos();
    renderFrames();
    renderOrderBar();
    autoPickDefaultFrame();
    updateUI();
  }

  function autoPickDefaultFrame() {
    const hinted = state.frames.filter((f) => f.hint_match);
    const pick = hinted[0] || state.frames.find((f) => f.group === 1);
    if (pick && !state.selectedFrame) {
      selectFrame(pick, false);
    }
  }

  function renderPhotos() {
    const grid = $('#photo-grid');
    grid.innerHTML = '';
    const empty = $('#photo-empty');
    if (!state.photos.length) {
      empty.hidden = false;
      return;
    }
    empty.hidden = true;
    const multi = usesSlotNumbers();
    state.photos.forEach((p) => {
      const ord = photoOrderIndex(p.rel);
      const card = document.createElement('button');
      card.type = 'button';
      let cls = 'card';
      if (ord) cls += ' selected has-order';
      else if (state.photoOrder.includes(p.rel)) cls += ' selected';
      card.className = cls;
      card.dataset.rel = p.rel;
      const badge =
        multi && ord
          ? '<span class="order-num">' + ord + '</span>'
          : '<span class="check">✓</span>';
      card.innerHTML =
        '<img src="' +
        esc(p.url) +
        '" alt="" loading="lazy" />' +
        badge +
        '<span class="label">' +
        esc(p.name) +
        '</span>';
      card.addEventListener('click', () => togglePhoto(p.rel));
      grid.appendChild(card);
    });
  }

  function renderFrames() {
    const grid = $('#frame-grid');
    grid.innerHTML = '';
    const list = state.frameGroupFilter
      ? state.frames.filter((f) => String(f.group) === state.frameGroupFilter)
      : state.frames;
    list.forEach((f) => {
      const card = document.createElement('button');
      card.type = 'button';
      let cls = 'card frame-card';
      if (state.selectedFrame && state.selectedFrame.rel === f.rel) cls += ' selected';
      if (f.hint_match) cls += ' recommended';
      card.className = cls;
      const slotsOverlay =
        f.group >= 3 && f.slots ? slotMarkersHtml(f.slots) : '';
      card.innerHTML =
        '<img src="' +
        esc(f.url) +
        '" alt="" loading="lazy" />' +
        slotsOverlay +
        '<span class="check">✓</span>' +
        '<span class="label">' +
        esc(f.name) +
        (f.group ? ' · ' + f.group + ' ảnh' : '') +
        '</span>';
      card.addEventListener('click', () => selectFrame(f, true));
      grid.appendChild(card);
    });
  }

  function trimPhotoOrder(max) {
    if (!max) return;
    while (state.photoOrder.length > max) {
      state.photoOrder.pop();
    }
  }

  function togglePhoto(rel) {
    const need = state.requiredCount;
    const idx = state.photoOrder.indexOf(rel);
    if (idx >= 0) {
      state.photoOrder.splice(idx, 1);
    } else {
      if (need && state.photoOrder.length >= need) {
        state.photoOrder.shift();
      }
      state.photoOrder.push(rel);
    }
    renderPhotos();
    renderOrderBar();
    updateUI();
  }

  function movePhotoInOrder(fromIndex, toIndex) {
    if (fromIndex === toIndex || fromIndex < 0 || toIndex < 0) return;
    const item = state.photoOrder.splice(fromIndex, 1)[0];
    state.photoOrder.splice(toIndex, 0, item);
    renderPhotos();
    renderOrderBar();
    updateUI();
  }

  function renderOrderBar() {
    const bar = $('#photo-order-bar');
    if (!usesSlotNumbers() || !state.photoOrder.length) {
      bar.hidden = true;
      bar.innerHTML = '';
      return;
    }
    bar.hidden = false;
    const need = state.requiredCount;
    let html =
      '<p class="hint">Số ô trên khung = vị trí ảnh. Kéo thả hoặc dùng ← → để đổi thứ tự ghép.</p><div class="order-row">';
    state.photoOrder.forEach((rel, i) => {
      const p = photoByRel(rel);
      if (!p) return;
      html +=
        '<div class="order-chip" draggable="true" data-index="' +
        i +
        '">' +
        '<span class="slot-label">Ô ' +
        (i + 1) +
        '</span>' +
        '<img src="' +
        esc(p.url) +
        '" alt="" />' +
        '<div class="chip-actions">' +
        '<button type="button" data-move="left" data-index="' +
        i +
        '" ' +
        (i === 0 ? 'disabled' : '') +
        ' title="Lên trước">←</button>' +
        '<button type="button" data-move="right" data-index="' +
        i +
        '" ' +
        (i >= state.photoOrder.length - 1 ? 'disabled' : '') +
        ' title="Xuống sau">→</button>' +
        '</div></div>';
    });
    for (let k = state.photoOrder.length; k < need; k++) {
      html +=
        '<div class="order-chip order-placeholder">' +
        '<span class="slot-label">Ô ' +
        (k + 1) +
        '</span>' +
        '<div class="placeholder-box">?</div></div>';
    }
    html += '</div>';
    bar.innerHTML = html;

    bar.querySelectorAll('.order-chip[draggable]').forEach((chip) => {
      chip.addEventListener('dragstart', (e) => {
        state.dragFromIndex = parseInt(chip.dataset.index, 10);
        chip.classList.add('dragging');
        e.dataTransfer.effectAllowed = 'move';
      });
      chip.addEventListener('dragend', () => {
        chip.classList.remove('dragging');
        state.dragFromIndex = null;
      });
      chip.addEventListener('dragover', (e) => {
        e.preventDefault();
        e.dataTransfer.dropEffect = 'move';
      });
      chip.addEventListener('drop', (e) => {
        e.preventDefault();
        const toIndex = parseInt(chip.dataset.index, 10);
        if (state.dragFromIndex !== null) {
          movePhotoInOrder(state.dragFromIndex, toIndex);
        }
      });
    });

    bar.querySelectorAll('[data-move]').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const i = parseInt(btn.dataset.index, 10);
        if (btn.dataset.move === 'left') movePhotoInOrder(i, i - 1);
        else movePhotoInOrder(i, i + 1);
      });
    });
  }

  function selectFrame(frame, scrollPhotos) {
    state.selectedFrame = frame;
    state.requiredCount = frame.group || null;
    if (frame.group) {
      state.frameGroupFilter = String(frame.group);
      document.querySelectorAll('#frame-tabs button').forEach((btn) => {
        btn.classList.toggle('active', btn.dataset.group === String(frame.group));
      });
      $('#frame-filter-badge').textContent = frame.group + ' ảnh';
      trimPhotoOrder(frame.group);
    }
    renderFrames();
    renderPhotos();
    renderOrderBar();
    updateUI();
    if (scrollPhotos && frame.group) {
      $('#step-photos').scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  function updateUI() {
    const need = state.requiredCount;
    const n = state.photoOrder.length;
    const badge = $('#photo-count-badge');
    if (need) {
      badge.textContent = n + ' / ' + need;
      badge.classList.toggle('ok', n === need);
      if (usesSlotNumbers()) {
        $('#photo-hint').textContent =
          'Frame cần ' +
          need +
          ' ảnh — số trên khung và trên ảnh là vị trí ô (1→' +
          need +
          '). Kéo thanh thứ tự bên dưới để đổi chỗ.';
      } else {
        $('#photo-hint').textContent =
          'Frame đã chọn cần ' + need + ' ảnh. Nhấn từng ô để chọn/bỏ.';
      }
    } else {
      badge.textContent = n + ' ảnh';
      badge.classList.remove('ok');
    }
    const ready = state.selectedFrame && need && n === need;
    $('#apply-btn').disabled = !ready;
    $('#apply-hint').textContent = ready
      ? 'Sẵn sàng ghép ảnh vào khung Japanese Podcast.'
      : 'Chọn frame và đủ số ảnh (1, 3 hoặc 4) để tiếp tục.';
  }

  async function applyComposite() {
    if (!state.selectedFrame || !state.requiredCount) return;
    $('#apply-btn').disabled = true;
    $('#apply-hint').textContent = 'Đang ghép ảnh…';
    try {
      const res = await fetch('/api/composite', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          photos: state.photoOrder.slice(),
          frame: state.selectedFrame.rel,
        }),
      });
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || 'Composite failed');
      state.compositeDataUrl = data.image;
      openPreview();
    } catch (err) {
      alert('Lỗi: ' + err.message);
    } finally {
      updateUI();
    }
  }

  function openPreview() {
    $('#preview-img').src = state.compositeDataUrl;
    $('#preview-overlay').hidden = false;
  }

  function closePreview() {
    $('#preview-overlay').hidden = true;
  }

  function openPrintWindow() {
    if (!state.compositeDataUrl) return;
    const w = window.open('', '_blank', 'width=600,height=900');
    if (!w) {
      alert('Trình duyệt chặn popup — hãy cho phép popup rồi thử lại.');
      return;
    }
    w.document.write(
      '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Xác nhận in — Japanese Podcast</title>' +
        '<style>body{margin:0;display:flex;flex-direction:column;align-items:center;min-height:100vh;font-family:Segoe UI,sans-serif;background:#111;color:#eee}' +
        'h1{font-size:1.1rem;margin:1rem}img{max-width:100%;max-height:75vh;object-fit:contain}' +
        'button{margin:1rem;padding:0.75rem 1.5rem;font-size:1rem;cursor:pointer;border:none;border-radius:8px;background:#ff4d6d;color:#fff}' +
        '@media print{button{display:none}body{background:#fff;color:#000}}</style></head><body>' +
        '<h1>Xác nhận in — Japanese Podcast</h1>' +
        '<img src="' +
        state.compositeDataUrl +
        '" alt="Print preview" />' +
        '<button onclick="window.print()">In ảnh</button></body></html>'
    );
    w.document.close();
  }

  function printInline() {
    if (!state.compositeDataUrl) return;
    let el = document.querySelector('.print-only');
    if (!el) {
      el = document.createElement('div');
      el.className = 'print-only';
      el.style.display = 'none';
      document.body.appendChild(el);
    }
    el.innerHTML = '<img src="' + state.compositeDataUrl + '" alt="" />';
    el.style.display = 'flex';
    window.print();
    setTimeout(() => {
      el.style.display = 'none';
    }, 500);
  }

  function esc(s) {
    return String(s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/"/g, '&quot;');
  }

  $('#frame-tabs').addEventListener('click', (e) => {
    const btn = e.target.closest('button[data-group]');
    if (!btn) return;
    state.frameGroupFilter = btn.dataset.group;
    document.querySelectorAll('#frame-tabs button').forEach((b) => {
      b.classList.toggle('active', b === btn);
    });
    $('#frame-filter-badge').textContent = state.frameGroupFilter
      ? state.frameGroupFilter + ' ảnh'
      : 'Tất cả';
    renderFrames();
  });

  $('#apply-btn').addEventListener('click', applyComposite);
  $('#preview-close').addEventListener('click', closePreview);
  $('#preview-back').addEventListener('click', closePreview);
  $('#preview-print').addEventListener('click', printInline);
  $('#preview-popup').addEventListener('click', openPrintWindow);

  $('#upload-input').addEventListener('change', async (e) => {
    const files = e.target.files;
    if (!files || !files.length) return;
    const fd = new FormData();
    for (let i = 0; i < files.length; i++) {
      fd.append('files', files[i]);
    }
    try {
      const res = await fetch('/api/upload', { method: 'POST', body: fd });
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || 'Upload failed');
      (data.items || []).forEach((p) => state.photos.push(p));
      renderPhotos();
      renderOrderBar();
      updateUI();
    } catch (err) {
      alert('Upload lỗi: ' + err.message);
    }
    e.target.value = '';
  });

  document.querySelector('#frame-tabs button[data-group=""]').classList.add('active');
  loadCatalog().catch((err) => alert('Không tải được dữ liệu: ' + err.message));
})();
