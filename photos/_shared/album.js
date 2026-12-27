/* Shared album page script. Each album page defines ALBUM before loading this file:
   ALBUM = {title, media (R2 base incl. slug/), download (bool), items: [
     {id, w, h, hl (highlight), v (video: 1), d (seconds), o (original file extension),
      cap (optional short tag, such as where it was taken)} ]} */
(function () {
  var A = window.ALBUM, M = A.media;
  var photos = A.items.filter(function (i) { return !i.v; });
  var videos = A.items.filter(function (i) { return i.v; });
  var order = photos.concat(videos), cur = 0;
  function thumb(i) { return M + 't/' + i.id + '.jpg'; }
  function web(i) { return M + 'w/' + i.id + '.jpg'; }
  function fmt(d) { d = Math.round(d || 0); return Math.floor(d / 60) + ':' + ('0' + (d % 60)).slice(-2); }
  function tile(i) {
    var div = document.createElement('div');
    div.className = 'gallery-item' + (i.v ? ' video' : '');
    var img = document.createElement('img');
    img.src = thumb(i); img.loading = 'lazy';
    img.alt = (i.v ? 'Video from ' : 'Photo from ') + A.title;
    if (i.w && i.h) { img.width = 480; img.height = Math.round(480 * i.h / i.w); }
    div.appendChild(img);
    if (i.v) { var s = document.createElement('span'); s.className = 'dur'; s.textContent = fmt(i.d); div.appendChild(s); }
    if (i.cap) { var c = document.createElement('span'); c.className = 'tag'; c.textContent = i.cap; div.appendChild(c); img.alt = i.cap; }
    div.onclick = function () { open(order.indexOf(i)); };
    return div;
  }
  function section(title, list, best) {
    if (!list.length) return;
    var body = document.getElementById('album-body');
    var lab = null;
    if (title) { lab = document.createElement('div'); lab.className = 'section-label'; lab.textContent = title; }
    var grid = document.createElement('div'); grid.className = 'gallery-grid' + (best ? ' best' : '');
    list.forEach(function (i) { grid.appendChild(tile(i)); });
    if (lab) body.appendChild(lab);
    body.appendChild(grid);
  }
  var best = A.items.filter(function (i) { return i.hl; });
  section('Highlights', best, true);
  section(best.length ? 'All Photos' : '', photos);  // no heading needed unless Highlights sit above
  section(videos.length === 1 ? 'Video' : 'Videos', videos);

  var lb = document.getElementById('lightbox'), content = document.getElementById('lightbox-content'),
      actions = document.getElementById('lightbox-actions'), counter = document.getElementById('lightbox-counter');
  function show(k) {
    var i = order[k];
    if (i.v) {
      content.innerHTML = '<video controls autoplay playsinline preload="metadata" poster="' + M + 't/' + i.id + '-large.jpg" src="' + M + 'v/' + i.id + '.mp4"></video>';
    } else {
      content.innerHTML = '<img src="' + web(i) + '" alt="Photo from ' + A.title.replace(/"/g, '&quot;') + '">';
    }
    if (i.cap) { var c = document.createElement('div'); c.className = 'lightbox-tag'; c.textContent = i.cap; content.appendChild(c); }
    actions.innerHTML = (A.download && i.o) ? '<a class="dl" href="' + M + 'o/' + i.id + '.' + i.o + '" download>Download full resolution</a>' : '';
    counter.textContent = (k + 1) + ' / ' + order.length;
  }
  function open(k) { cur = k; lb.classList.add('open'); document.body.style.overflow = 'hidden'; show(k); }
  window.closeLightbox = function () { lb.classList.remove('open'); document.body.style.overflow = ''; content.innerHTML = ''; };
  window.navLightbox = function (d) { cur = (cur + d + order.length) % order.length; show(cur); };
  lb.addEventListener('click', function (e) { if (e.target === lb) closeLightbox(); });
  document.addEventListener('keydown', function (e) {
    if (!lb.classList.contains('open')) return;
    if (e.key === 'Escape') closeLightbox();
    if (e.key === 'ArrowLeft') navLightbox(-1);
    if (e.key === 'ArrowRight') navLightbox(1);
  });
  var x0 = null;
  lb.addEventListener('touchstart', function (e) { x0 = e.touches[0].clientX; }, {passive: true});
  lb.addEventListener('touchend', function (e) {
    if (x0 === null) return; var dx = e.changedTouches[0].clientX - x0; x0 = null;
    if (Math.abs(dx) > 50 && !(order[cur].v && e.target.tagName === 'VIDEO')) navLightbox(dx < 0 ? 1 : -1);
  });
  // Open a photo directly from a link like /photos/<album>/#<photo-id> (used by the /photos banner).
  var h = decodeURIComponent((location.hash || '').slice(1));
  if (h) { for (var n = 0; n < order.length; n++) { if (order[n].id === h) { open(n); break; } } }
})();
