// 에이치런 공통 상단 메뉴: 드롭다운·모바일 메뉴·현재 페이지 표시
(function () {
  var nav = document.querySelector('.gnav'); if (!nav) return;
  var path = (location.pathname.split('/').pop() || 'index.html');
  nav.querySelectorAll('.gm a[href]').forEach(function (a) {
    var h = a.getAttribute('href').split('#')[0] || 'index.html';
    if (h === './') h = 'index.html';
    if (h === path && a.getAttribute('href').indexOf('#') < 0) { a.setAttribute('aria-current', 'page'); var li = a.closest('.sub'); if (li) li.parentElement.classList.add('cur'); }
  });
  function closeAll(except) { nav.querySelectorAll('.gm>li.open').forEach(function (li) { if (li !== except) { li.classList.remove('open'); li.querySelector('button').setAttribute('aria-expanded', 'false'); } }); }
  nav.querySelectorAll('.gm>li>button').forEach(function (b) {
    b.addEventListener('click', function (e) { e.stopPropagation(); var li = b.parentElement, o = !li.classList.contains('open'); closeAll(li); li.classList.toggle('open', o); b.setAttribute('aria-expanded', o); });
  });
  var ham = nav.querySelector('.gham');
  if (ham) ham.addEventListener('click', function () { var o = !nav.classList.contains('mopen'); nav.classList.toggle('mopen', o); ham.setAttribute('aria-expanded', o); });
  document.addEventListener('click', function (e) { if (!nav.contains(e.target)) { closeAll(); } });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') { closeAll(); nav.classList.remove('mopen'); if (ham) ham.setAttribute('aria-expanded', 'false'); } });
  nav.querySelectorAll('.gm a').forEach(function (a) { a.addEventListener('click', function () { nav.classList.remove('mopen'); closeAll(); }); });
})();
