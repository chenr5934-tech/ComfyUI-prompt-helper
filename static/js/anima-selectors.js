/**
 * Anima Selectors — 视觉标签选择器（画师/角色/姿态/背景/服装）
 * 数据来源: Comfyui-Anima-Tools
 */
(function() {
    'use strict';

    var initDone = false, underscoreToSpace = false, commaSpaceEnabled = false;
    var curTab = 'artist', curCat = 'all', searchQ = '', selTags = {}, dataCache = {}, catCache = {};
    var favs = {}, formatMode = 'sdxl'; // {tab: {tagKey: true}}  localStorage持久化

    var $c, $tb, $cs, $si, $g, $sb, $st, $sc, $cpy, $clr, $cpa, $imp, $fmt, $toast, $ld;

    var CFG = {
        artist:   { v: 'galleryData',    f: 'data.js' },
        character:{ v: 'characterData',  f: 'character_data.js' },
        pose:     { v: 'poseData',       f: 'pose_data.js' },
        background:{v: 'backgroundData', f: 'background_data.js' },
        clothing: { v: 'clothingData',   f: 'clothing_data.js' }
    };

    var ARTIST_CDN = 'https://fastly.jsdelivr.net/gh/ThetaCursed/Anima-Assets@main/images';
    var CHAR_CDN = 'https://blobs.animadex.net/Outputs/thumbs';

    // ===== Favorites (localStorage) =====
    function loadFavs() {
        try { var s = localStorage.getItem('ts_anima_favs'); if (s) favs = JSON.parse(s); } catch(e) { favs = {}; }
    }
    function saveFavs() {
        try { localStorage.setItem('ts_anima_favs', JSON.stringify(favs)); } catch(e) {}
    }
    function isFav(tab, tag) { return favs[tab] && favs[tab][tag]; }
    function toggleFav(tab, tag) {
        if (!favs[tab]) favs[tab] = {};
        if (favs[tab][tag]) { delete favs[tab][tag]; saveFavs(); return false; }
        else { favs[tab][tag] = true; saveFavs(); return true; }
    }

    function init() {
        if (initDone) return; initDone = true;
        loadFavs();
        $c = document.getElementById('anima-container'); if (!$c) return;
        $tb = $c.querySelectorAll('.anima-tab-btn');
        $cs = document.getElementById('anima-category');
        $si = document.getElementById('anima-search');
        $g = document.getElementById('anima-gallery');
        $sb = document.getElementById('anima-selected-bar');
        $st = document.getElementById('anima-selected-tags');
        $sc = document.getElementById('anima-selected-count');
        $cpy = document.getElementById('anima-copy-sel');
        $clr = document.getElementById('anima-clear-sel');
        $cpa = document.getElementById('anima-copy-all');
        $imp = document.getElementById('anima-import');
        $fmt = document.getElementById('anima-format');
        $toast = document.getElementById('anima-toast');
        $ld = document.getElementById('anima-loading');

        try {
            if (typeof window._ts_getUnderscoreToSpace === 'function') underscoreToSpace = window._ts_getUnderscoreToSpace();
            if (typeof window._ts_getCommaSpace === 'function') commaSpaceEnabled = window._ts_getCommaSpace();
        } catch(e) {}

        $tb.forEach(function(b) { b.addEventListener('click', function() { switchTab(this.dataset.tab); }); });
        if ($cs) $cs.addEventListener('change', function() { curCat = this.value; render(); });
        var $favBtn = document.getElementById('anima-fav-btn');
        if ($favBtn) $favBtn.addEventListener('click', function() {
            if (curCat === 'fav') { curCat = 'all'; if ($cs) $cs.value = 'all'; }
            else { curCat = 'fav'; if ($cs) $cs.value = 'fav'; }
            $favBtn.classList.toggle('on', curCat === 'fav');
            render();
        });
        if ($si) { var t; $si.addEventListener('input', function() { clearTimeout(t); var s = this; t = setTimeout(function() { searchQ = s.value.trim().toLowerCase(); render(); }, 200); }); }
        if ($cpy) $cpy.addEventListener('click', copySel);
        if ($clr) $clr.addEventListener('click', clearSel);
        if ($cpa) $cpa.addEventListener('click', copyAll);
        if ($imp) $imp.addEventListener('click', importSel);
        if ($fmt) { $fmt.addEventListener('change', function() { formatMode = this.value; }); formatMode = $fmt.value; }
        switchTab('artist');
    }

    function switchTab(t) {
        curTab = t; curCat = 'all'; searchQ = '';
        if ($si) $si.value = ''; if ($cs) $cs.value = 'all';
        $tb.forEach(function(b) { b.classList.toggle('active', b.dataset.tab === t); });
        loadData(t);
    }

    function loadData(t) {
        var cfg = CFG[t]; if (!cfg) return;
        if (dataCache[t]) { buildCats(t); render(); return; }
        var raw = window[cfg.v];
        if (raw && raw.length > 0) { dataCache[t] = raw; buildCats(t); render(); return; }
        if ($ld) $ld.style.display = 'block';
        var s = document.createElement('script');
        s.src = './data/' + cfg.f + '?v=3';
        s.onload = function() { dataCache[t] = window[cfg.v] || []; buildCats(t); render(); if ($ld) $ld.style.display = 'none'; };
        s.onerror = function() { dataCache[t] = []; render(); if ($ld) $ld.style.display = 'none'; toast('Failed: ' + cfg.f); };
        document.head.appendChild(s);
    }

    function buildCats(t) {
        var d = dataCache[t] || [], cats = ['all'];
        // Add "Favorites" as first category after "all"
        var hasAnyFav = favs[t] && Object.keys(favs[t]).length > 0;
        if (hasAnyFav || true) cats.push('fav');
        if (t === 'artist') { /* no categories */ }
        else if (t === 'character') { d.forEach(function(i) { if (i.copyright && cats.indexOf(i.copyright)<0) cats.push(i.copyright); }); }
        else { d.forEach(function(i) { if (i.categories) i.categories.forEach(function(c) { if (cats.indexOf(c)<0) cats.push(c); }); }); }
        catCache[t] = cats;
        if ($cs) {
            $cs.innerHTML = '';
            cats.forEach(function(c) {
                var o = document.createElement('option');
                o.value = c;
                o.textContent = c === 'all' ? 'All' : c === 'fav' ? '★ Favorites (' + (favs[t]?Object.keys(favs[t]).length:0) + ')' : c;
                $cs.appendChild(o);
            });
            $cs.value = curCat === 'fav' && !cats.includes('fav') ? 'all' : curCat;
        }
    }

    function render() {
        if (!$g) return;
        var d = dataCache[curTab] || [];
        if (!d.length) { $g.innerHTML = '<div class="anima-empty">No data loaded</div>'; return; }
        var f = filter(d), disp = f.slice(0, 200), h = '<div class="anima-gallery-grid">';
        disp.forEach(function(i) { h += card(i); });
        h += '</div>';
        if (f.length > 200) h += '<div class="anima-gallery-more">Showing 200 / ' + f.length.toLocaleString() + '</div>';
        $g.innerHTML = h; updateBar();
    }

    function filter(d) {
        var r = d;
        if (curCat === 'fav') {
            var tabFavs = favs[curTab] || {};
            r = d.filter(function(i) { return tabFavs[(i.name||'')]; });
        } else if (curTab === 'character') {
            if (curCat !== 'all') r = d.filter(function(i) { return i.copyright === curCat; });
            if (searchQ) r = r.filter(function(i) { return (i.name||'').toLowerCase().indexOf(searchQ)>=0 || (i.copyright||'').toLowerCase().indexOf(searchQ)>=0; });
        } else if (curTab === 'artist') {
            if (searchQ) r = d.filter(function(i) { return (i.name||'').toLowerCase().indexOf(searchQ)>=0; });
        } else {
            if (curCat !== 'all') r = d.filter(function(i) { return i.categories && i.categories.indexOf(curCat)>=0; });
            if (searchQ) r = r.filter(function(i) {
                var n=(i.name||'').toLowerCase(), nz=(i.name_zh||'').toLowerCase(), tg=(i.tags||'').toLowerCase();
                return n.indexOf(searchQ)>=0 || nz.indexOf(searchQ)>=0 || tg.indexOf(searchQ)>=0;
            });
        }
        return r;
    }

    function card(item) {
        var name = item.name || '', tagKey = name, sel = !!selTags[tagKey], preview = '', info = '';
        var displayName = underscoreToSpace ? name.replace(/_/g, ' ') : name;
        var favorited = isFav(curTab, tagKey);

        if (curTab === 'artist') {
            preview = ARTIST_CDN + '/' + (item.p||1) + '/' + (item.id||'') + '.webp';
            info = '<span class="anima-cs">' + (item.post_count||0).toLocaleString() + 'w</span>' +
                   '<span class="anima-cs anima-cs-u">' + (item.uniqueness_score||0).toFixed(1) + '</span>';
        } else if (curTab === 'character') {
            var rawName = item.copyright ? (item.name + ', ' + item.copyright) : item.name;
            preview = CHAR_CDN + '/' + encodeURIComponent(rawName) + '.webp';
            var parts = [];
            if (item.copyright) parts.push(item.copyright);
            if (item.post_count) parts.push((item.post_count).toLocaleString() + ' posts');
            info = parts.join(' · ');
        } else {
            preview = item.preview || '';
            var nz = item.name_zh || '';
            info = nz;
        }

        var h = '<div class="anima-card' + (sel?' selected':'') + '" data-tag="' + escA(tagKey) + '" onclick="window._atc(this)">';
        // Star button
        h += '<div class="anima-fav' + (favorited?' active':'') + '" data-fav="' + escA(curTab + '|' + tagKey) + '" onclick="event.stopPropagation();window._afv(this)" title="' + (favorited?'Remove favorite':'Add to favorites') + '">' + (favorited?'★':'☆') + '</div>';
        if (preview) {
            h += '<div class="anima-card-img"><img src="' + escA(preview) + '" loading="lazy" onerror="this.parentElement.innerHTML=\'<div class=anima-noimg>?</div>\'"></div>';
        } else {
            h += '<div class="anima-card-noimg">' + escH(displayName.substring(0,2).toUpperCase()) + '</div>';
        }
        h += '<div class="anima-card-info"><div class="anima-card-name" title="' + escA(displayName) + '">' + escH(displayName) + '</div>';
        if (info) h += '<div class="anima-card-zh">' + info + '</div>';
        h += '</div></div>';
        return h;
    }

    function escH(s) { return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
    function escA(s) { return String(s).replace(/&/g,'&amp;').replace(/"/g,'&quot;').replace(/</g,'&lt;'); }

    // ===== Global handlers =====
    window._atc = function(el) {
        var tag = el.getAttribute('data-tag') || '';
        if (selTags[tag]) { delete selTags[tag]; el.classList.remove('selected'); }
        else { selTags[tag] = true; el.classList.add('selected'); }
        updateBar();
    };

    window._afv = function(el) {
        var parts = (el.getAttribute('data-fav')||'').split('|');
        var tab = parts[0], tag = parts[1];
        if (!tab || !tag) return;
        var nowFav = toggleFav(tab, tag);
        el.classList.toggle('active', nowFav);
        el.innerHTML = nowFav ? '★' : '☆';
        el.title = nowFav ? 'Remove favorite' : 'Add to favorites';
        // Update category dropdown count
        buildCats(curTab);
        if (curCat === 'fav') render();
        toast(nowFav ? '★ Added to favorites' : '☆ Removed from favorites');
    };

    function updateBar() {
        if (!$sb||!$st||!$sc) return;
        var keys = Object.keys(selTags);
        $sc.textContent = keys.length;
        if (!keys.length) { $sb.style.display = 'none'; return; }
        $sb.style.display = 'flex';
        $st.innerHTML = keys.map(function(t) {
            return '<span class="anima-sel-tag" onclick="window._art(\'' + escA(t) + '\')">' + escH(t) + ' x</span>';
        }).join('');
        if ($cpy) $cpy.disabled = false;
        if ($clr) $clr.disabled = false;
        if ($imp) $imp.disabled = false;
    }

    window._art = function(t) { delete selTags[t]; updateBar();
        var cards = $g ? $g.querySelectorAll('.anima-card') : [];
        cards.forEach(function(c) { if (c.getAttribute('data-tag') === t) c.classList.remove('selected'); });
    };

    function formatTag(tag) {
        if (formatMode !== 'anima') return underscoreToSpace ? tag.replace(/_/g, ' ') : tag;
        var data = dataCache[curTab] || [];
        var item = null;
        for (var i = 0; i < data.length; i++) {
            if (data[i].name === tag) { item = data[i]; break; }
        }
        if (curTab === 'artist') {
            return '@' + (underscoreToSpace ? tag.replace(/_/g, ' ') : tag);
        } else if (curTab === 'character' && item && item.copyright) {
            var namePart = underscoreToSpace ? tag.replace(/_/g, ' ') : tag;
            var copyrightPart = underscoreToSpace ? item.copyright.replace(/_/g, ' ') : item.copyright;
            return namePart + ' \\(' + copyrightPart + '\\)';
        } else {
            return underscoreToSpace ? tag.replace(/_/g, ' ') : tag;
        }
    }

    function copySel() {
        var tags = Object.keys(selTags), sep = commaSpaceEnabled ? ', ' : ',';
        if (!tags.length) return;
        copy(tags.map(function(t) { return formatTag(t); }).join(sep));
        toast('Copied ' + tags.length + ' (' + (formatMode === 'anima' ? 'Anima' : 'SDXL') + ')');
    }
    function clearSel() { selTags = {}; updateBar(); var cards = $g?$g.querySelectorAll('.anima-card'):[]; cards.forEach(function(c){c.classList.remove('selected');}); }
    function copyAll() {
        var cards = $g?$g.querySelectorAll('.anima-card'):[], tags = [];
        cards.forEach(function(c) { var t = c.getAttribute('data-tag'); if (t && tags.indexOf(t)<0) tags.push(t); });
        if (!tags.length) return;
        var sep = commaSpaceEnabled ? ', ' : ',';
        copy(tags.map(function(t){return underscoreToSpace?t.replace(/_/g,' '):t;}).join(sep));
        toast('Copied all ' + tags.length);
    }
    function importSel() {
        var tags = Object.keys(selTags);
        if (!tags.length) { toast('Select first'); return; }
        var sep = commaSpaceEnabled ? ', ' : ',';
        var text = tags.map(function(t) { return formatTag(t); }).join(sep);
        var ta = document.querySelector('#txt2img_prompt textarea') || document.querySelector('#tab_txt2img textarea');
        if (ta) { var cur = ta.value.trim(); ta.value = cur ? cur + sep + text : text; ta.dispatchEvent(new Event('input',{bubbles:true})); }
        toast('Imported ' + tags.length + ' (' + (formatMode === 'anima' ? 'Anima' : 'SDXL') + ')');
    }

    function toast(m) { if(!$toast)return; $toast.textContent=m; $toast.style.display='block'; clearTimeout($toast._t); $toast._t=setTimeout(function(){$toast.style.display='none';},2500); }
    function copy(t) { if(navigator.clipboard){navigator.clipboard.writeText(t).catch(function(){});}else{var ta=document.createElement('textarea');ta.value=t;ta.style.position='fixed';ta.style.left='-9999px';document.body.appendChild(ta);ta.select();try{document.execCommand('copy')}catch(e){}document.body.removeChild(ta);} }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
