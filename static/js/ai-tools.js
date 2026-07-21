/**
 * AI Tools — 随机标签抽取 + LLM 提示词扩写
 */
(function() {
    'use strict';

    var initialized = false;
    var underscoreToSpace = false;
    var commaSpaceEnabled = false;
    var isExpanding = false;

    // ===== Random Tags State =====
    var randomResults = [];
    var randomCount = 10;
    var randomWeighted = false;
    var randomNsfw = false;
    var randomStructured = false;
    var randomLang = 'en';
    var randomGender = 'any';
    var randomSelected = {}; // {tag_en: true}

    // ===== LLM Expand State =====
    var expandMode = 'expand';
    var expandStyle = '';
    var expandTemperature = 0.8;

    // ===== DOM refs =====
    var $randCount, $randCountVal, $randWeighted, $randNsfw, $randStructured,
        $randLang, $randGender, $randBtn, $randResults, $randCount2, $randCountVal2,
        $randSelectedInfo, $randCopySel, $randClearSel, $randRefresh, $randCopyAll;

    var $expandInput, $expandMode, $expandStyle, $expandTemp, $expandTempVal,
        $expandBtn, $expandOutput, $expandCopy, $expandStatus;

    var $toast;

    function init() {
        if (initialized) return;
        initialized = true;

        try {

        // ===== Import mode =====
        window._promptImportMode = 'append';
        var $importMode = document.getElementById('import-mode');
        if ($importMode) {
            $importMode.addEventListener('change', function() {
                window._promptImportMode = this.value;
                window._syncImportModeUI();
            });
        }
        // 同步所有导入模式选择器的 UI
        window._syncImportModeUI = function() {
            var mode = window._promptImportMode || 'append';
            // 同步主选择器
            var mainSel = document.getElementById('import-mode');
            if (mainSel && mainSel.value !== mode) mainSel.value = mode;
            // 同步所有 class=ai-import-mode-sel 的选择器
            var allSels = document.querySelectorAll('.ai-import-mode-sel');
            for (var i = 0; i < allSels.length; i++) {
                if (allSels[i].value !== mode) allSels[i].value = mode;
            }
            // 同步图片反推选择器
            var rvSel = document.getElementById('rv-import-mode');
            if (rvSel && rvSel.value !== mode) rvSel.value = mode;
        };

        // ===== Random Tags DOM =====
        $randCount = document.getElementById('rand-count');
        // 同步 DOM 初始值到 JS 变量
        if ($randCount) randomCount = parseInt($randCount.value) || 10;
        $randCountVal = document.getElementById('rand-count-val');
        $randWeighted = document.getElementById('rand-weighted');
        $randNsfw = document.getElementById('rand-nsfw');
        $randStructured = document.getElementById('rand-structured');
        $randLang = document.getElementById('rand-lang');
        $randGender = document.getElementById('rand-gender');
        $randBtn = document.getElementById('rand-btn');
        $randResults = document.getElementById('rand-results');
        $randCount2 = document.getElementById('rand-count2');
        $randCountVal2 = document.getElementById('rand-count-val2');
        $randSelectedInfo = document.getElementById('rand-selected-info');
        $randCopySel = document.getElementById('rand-copy-sel');
        $randClearSel = document.getElementById('rand-clear-sel');
        $randRefresh = document.getElementById('rand-refresh');
        $randCopyAll = document.getElementById('rand-copy-all');

        // ===== LLM Expand DOM =====
        $expandInput = document.getElementById('expand-input');
        $expandMode = document.getElementById('expand-mode');
        $expandStyle = document.getElementById('expand-style');
        $expandTemp = document.getElementById('expand-temp');
        $expandTempVal = document.getElementById('expand-temp-val');
        $expandBtn = document.getElementById('expand-btn');
        $expandOutput = document.getElementById('expand-output');
        $expandCopy = document.getElementById('expand-copy');
        $expandStatus = document.getElementById('expand-status');

        // ===== API Settings DOM =====
        var $apiKey = document.getElementById('api-key-input');
        var $apiBase = document.getElementById('api-base-input');
        var $apiModel = document.getElementById('api-model-input');
        var $apiSave = document.getElementById('api-save-btn');
        var $apiTest = document.getElementById('api-test-btn');
        var $apiStatus = document.getElementById('api-status');

        $toast = document.getElementById('ai-toast');

        // ===== Read global settings =====
        readGlobalSettings();

        // ===== Events =====
        if ($randCount) {
            $randCount.addEventListener('input', function() {
                randomCount = parseInt(this.value) || 10;
                if ($randCountVal) $randCountVal.textContent = randomCount;
                if ($randCount2) $randCount2.value = randomCount;
                if ($randCountVal2) $randCountVal2.textContent = randomCount;
            });
        }
        if ($randCount2) {
            $randCount2.addEventListener('input', function() {
                randomCount = parseInt(this.value) || 10;
                if ($randCountVal2) $randCountVal2.textContent = randomCount;
                if ($randCount) $randCount.value = randomCount;
                if ($randCountVal) $randCountVal.textContent = randomCount;
            });
        }
        if ($randWeighted) {
            $randWeighted.addEventListener('change', function() {
                randomWeighted = this.checked;
            });
        }
        if ($randNsfw) {
            $randNsfw.addEventListener('change', function() {
                randomNsfw = this.checked;
            });
        }
        if ($randStructured) {
            $randStructured.addEventListener('change', function() {
                randomStructured = this.checked;
            });
        }
        if ($randLang) {
            $randLang.addEventListener('change', function() {
                randomLang = this.value;
            });
        }
        if ($randGender) {
            $randGender.addEventListener('change', function() {
                randomGender = this.value;
            });
        }
        if ($randBtn) $randBtn.addEventListener('click', fetchRandomTags);
        if ($randRefresh) $randRefresh.addEventListener('click', fetchRandomTags);
        if ($randCopyAll) $randCopyAll.addEventListener('click', copyAllRandomTags);
        if ($randCopySel) $randCopySel.addEventListener('click', copySelectedRandomTags);
        if ($randClearSel) $randClearSel.addEventListener('click', clearRandomSelection);

        if ($expandBtn) $expandBtn.addEventListener('click', doExpand);
        if ($expandCopy) $expandCopy.addEventListener('click', copyExpanded);
        if ($expandTemp) {
            $expandTemp.addEventListener('input', function() {
                expandTemperature = parseFloat(this.value) || 0.8;
                if ($expandTempVal) $expandTempVal.textContent = expandTemperature.toFixed(1);
            });
        }
        if ($expandMode) {
            $expandMode.addEventListener('change', function() {
                expandMode = this.value;
                updateExpandPlaceholder();
            });
        }

        // ===== API Settings Events =====
        // Load saved settings from localStorage
        if ($apiKey) {
            var saved = localStorage.getItem('ts_llm_config');
            if (saved) {
                try {
                    var cfg = JSON.parse(saved);
                    if (cfg.key) $apiKey.value = cfg.key;
                    if (cfg.base) $apiBase.value = cfg.base;
                    if (cfg.model) $apiModel.value = cfg.model;
                } catch(e) {}
            }
        }
        // 加载 Danbooru 凭据
        var dbSaved = localStorage.getItem('ts_danbooru_config');
        if (dbSaved) {
            try {
                var dbCfg = JSON.parse(dbSaved);
                var dbUserEl = document.getElementById('danbooru-user-input');
                var dbKeyEl = document.getElementById('danbooru-key-input');
                if (dbUserEl && dbCfg.user) dbUserEl.value = dbCfg.user;
                if (dbKeyEl && dbCfg.key) dbKeyEl.value = dbCfg.key;
            } catch(e) {}
        }
        if ($apiSave) {
            $apiSave.addEventListener('click', function() {
                var cfg = {
                    key: $apiKey ? $apiKey.value.trim() : '',
                    base: $apiBase ? $apiBase.value.trim() : 'https://api.deepseek.com/v1',
                    model: $apiModel ? $apiModel.value.trim() : 'deepseek-chat'
                };
                localStorage.setItem('ts_llm_config', JSON.stringify(cfg));
                // 保存 Danbooru 凭据
                var dbUser = document.getElementById('danbooru-user-input');
                var dbKey = document.getElementById('danbooru-key-input');
                var dbCfg = {
                    user: dbUser ? dbUser.value.trim() : '',
                    key: dbKey ? dbKey.value.trim() : ''
                };
                localStorage.setItem('ts_danbooru_config', JSON.stringify(dbCfg));
                if ($apiStatus) { $apiStatus.textContent = '✅ 设置已保存（仅存储在浏览器本地）'; $apiStatus.style.color = '#27ae60'; }
                showToast('✅ API 设置已保存');
            });
        }
        if ($apiTest) {
            $apiTest.addEventListener('click', function() {
                var key = $apiKey ? $apiKey.value.trim() : '';
                var base = $apiBase ? $apiBase.value.trim() : 'https://api.deepseek.com/v1';
                var model = $apiModel ? $apiModel.value.trim() : 'deepseek-chat';
                if (!key) {
                    if ($apiStatus) { $apiStatus.textContent = '⚠️ 请先填写 API Key'; $apiStatus.style.color = '#e67e22'; }
                    return;
                }
                if ($apiStatus) { $apiStatus.textContent = '⏳ 正在测试连接...'; $apiStatus.style.color = 'var(--ts-text-muted)'; }
                fetch('/api/expand-prompt', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ prompt: '1girl', mode: 'expand', temperature: 0.5,
                        _api_key: key, _api_base: base, _api_model: model })
                })
                .then(function(r) { return r.json(); })
                .then(function(data) {
                    if (data.error && data.error.indexOf('API key') >= 0) {
                        if ($apiStatus) { $apiStatus.textContent = '❌ API Key 无效，请检查'; $apiStatus.style.color = '#e74c3c'; }
                    } else if (data.error) {
                        if ($apiStatus) { $apiStatus.textContent = '⚠️ ' + data.error; $apiStatus.style.color = '#e67e22'; }
                    } else {
                        if ($apiStatus) { $apiStatus.textContent = '✅ 连接成功！模型: ' + (data.model || '?'); $apiStatus.style.color = '#27ae60'; }
                    }
                })
                .catch(function(e) {
                    if ($apiStatus) { $apiStatus.textContent = '❌ 网络错误: ' + e.message; $apiStatus.style.color = '#e74c3c'; }
                });
            });
        }

        } catch(e) {
            console.error('[ai-tools] init error:', e);
            initialized = false;
        }
    }

    function readGlobalSettings() {
        // Try to read settings from unified-search module if available
        try {
            if (typeof window._ts_getUnderscoreToSpace === 'function') {
                underscoreToSpace = window._ts_getUnderscoreToSpace();
            }
            if (typeof window._ts_getCommaSpace === 'function') {
                commaSpaceEnabled = window._ts_getCommaSpace();
            }
        } catch(e) {}
    }

    // ===== Random Tag Fetch =====
    function fetchRandomTags() {
        if ($randBtn) $randBtn.disabled = true;
        if ($randBtn) $randBtn.textContent = '⏳ 抽取中...';
        readGlobalSettings();

        var params = 'count=' + randomCount + '&weighted=' + (randomWeighted ? 'true' : 'false') + '&nsfw=' + (randomNsfw ? 'true' : 'false') + '&structured=' + (randomStructured ? 'true' : 'false') + '&lang=' + randomLang + '&character_gender=' + randomGender;
        fetch('/api/random-tags?' + params)
            .then(function(r) { return r.json(); })
            .then(function(data) {
                if (data.error) { showToast('⚠️ ' + data.error); return; }
                randomResults = data.results;
                randomSelected = {};
                renderRandomResults();
                if (data.weighted && data.count > 0) {
                    showToast('✅ 已抽取 ' + data.count + ' 个标签（频率加权，总词库 ' + data.total_pool.toLocaleString() + ' 条）');
                } else {
                    showToast('✅ 已抽取 ' + data.count + ' 个标签（总词库 ' + data.total_pool.toLocaleString() + ' 条）');
                }
            })
            .catch(function(e) {
                showToast('⚠️ 请求失败: ' + e.message);
            })
            .finally(function() {
                if ($randBtn) $randBtn.disabled = false;
                if ($randBtn) $randBtn.textContent = '🎲 随机抽取';
            });
    }

    function renderRandomResults() {
        if (!$randResults) return;

        var sep = commaSpaceEnabled ? ', ' : ',';
        var html = '';
        for (var i = 0; i < randomResults.length; i++) {
            var tag = randomResults[i];
            var en = tag.en || '';
            var zh = tag.zh || '';
            var isSelected = randomSelected[en] || false;
            var displayEn = underscoreToSpace ? en.replace(/_/g, ' ') : en;
            var titleText = displayEn;
            if (zh) titleText += ' — ' + zh;
            html += '<div class="ai-rand-tag' + (isSelected ? ' selected' : '') + '" data-tag="' + escAttr(en) + '" title="' + escAttr(titleText) + '" onclick="window._aiToggleTag(this)">';
            html += '<span class="ai-rand-en">' + escHtml(displayEn) + '</span>';
            if (zh) {
                html += '<span class="ai-rand-zh">' + escHtml(zh) + '</span>';
            }
            html += '</div>';
        }
        $randResults.innerHTML = html;
        updateRandomSelectionInfo();
    }

    function escHtml(s) { return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
    function escAttr(s) { return s.replace(/&/g,'&amp;').replace(/"/g,'&quot;').replace(/'/g,'&#39;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }

    window._aiToggleTag = function(el) {
        var tag = el.getAttribute('data-tag');
        if (randomSelected[tag]) {
            delete randomSelected[tag];
            el.classList.remove('selected');
        } else {
            randomSelected[tag] = true;
            el.classList.add('selected');
        }
        updateRandomSelectionInfo();
    };

    function updateRandomSelectionInfo() {
        var count = Object.keys(randomSelected).length;
        if ($randSelectedInfo) {
            $randSelectedInfo.textContent = count > 0 ? '已选 ' + count + ' 个' : '';
        }
        if ($randCopySel) $randCopySel.disabled = count === 0;
        if ($randClearSel) $randClearSel.disabled = count === 0;
    }

    function getSelectedTags() {
        var tags = [];
        for (var i = 0; i < randomResults.length; i++) {
            var en = randomResults[i].en;
            if (randomSelected[en]) {
                tags.push(underscoreToSpace ? en.replace(/_/g, ' ') : en);
            }
        }
        return tags;
    }

    function copySelectedRandomTags() {
        var tags = getSelectedTags();
        if (tags.length === 0) return;
        copyToClipboard(tags.join(commaSpaceEnabled ? ', ' : ','));
        showToast('📋 已复制 ' + tags.length + ' 个选中标签');
    }

    function clearRandomSelection() {
        randomSelected = {};
        var items = $randResults ? $randResults.querySelectorAll('.ai-rand-tag') : [];
        for (var i = 0; i < items.length; i++) {
            items[i].classList.remove('selected');
        }
        updateRandomSelectionInfo();
    }

    function copyAllRandomTags() {
        if (randomResults.length === 0) return;
        var tags = [];
        for (var i = 0; i < randomResults.length; i++) {
            var en = randomResults[i].en;
            tags.push(underscoreToSpace ? en.replace(/_/g, ' ') : en);
        }
        copyToClipboard(tags.join(commaSpaceEnabled ? ', ' : ','));
        showToast('📋 已复制全部 ' + tags.length + ' 个标签');
    }

    // ===== LLM Expand =====
    function updateExpandPlaceholder() {
        if (!$expandInput) return;
        var placeholders = {
            'expand': '输入基础提示词，AI 自动补充细节...',
            'translate_cn2en': '输入中文描述，AI 翻译为英文标签...',
            'translate_en2cn': '输入英文标签，AI 翻译为中文...',
            'variation': '输入提示词，AI 生成创意变体...'
        };
        $expandInput.placeholder = placeholders[expandMode] || placeholders['expand'];
    }

    function doExpand() {
        if (isExpanding) return;
        var prompt = ($expandInput ? $expandInput.value : '').trim();
        if (!prompt) { showToast('⚠️ 请先输入提示词'); return; }

        isExpanding = true;
        if ($expandBtn) { $expandBtn.disabled = true; $expandBtn.textContent = '⏳ AI思考中...'; }
        if ($expandOutput) $expandOutput.value = '';
        if ($expandStatus) $expandStatus.textContent = '⏳ 正在调用 AI 模型，请稍候...';
        if ($expandStatus) $expandStatus.style.color = 'var(--ts-text-muted)';

        // Read API config from localStorage
        var apiCfg = {};
        try { var s = localStorage.getItem('ts_llm_config'); if (s) apiCfg = JSON.parse(s); } catch(e) {}

        fetch('/api/expand-prompt', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                prompt: prompt,
                mode: expandMode,
                style: ($expandStyle ? $expandStyle.value : '').trim(),
                temperature: expandTemperature,
                _api_key: apiCfg.key || '',
                _api_base: apiCfg.base || '',
                _api_model: apiCfg.model || ''
            })
        })
        .then(function(r) { return r.json(); })
        .then(function(data) {
            if (data.error) {
                if ($expandStatus) { $expandStatus.textContent = '❌ ' + data.error; $expandStatus.style.color = '#e74c3c'; }
                showToast('⚠️ ' + data.error);
                return;
            }
            if ($expandOutput) $expandOutput.value = data.expanded;
            if ($expandStatus) { $expandStatus.textContent = '✅ 扩写完成（模型: ' + data.model + '）'; $expandStatus.style.color = '#27ae60'; }
            if ($expandCopy) $expandCopy.style.display = 'inline-block';
            showToast('✅ AI 扩写完成！');
        })
        .catch(function(e) {
            if ($expandStatus) { $expandStatus.textContent = '❌ 请求失败: ' + e.message; $expandStatus.style.color = '#e74c3c'; }
            showToast('⚠️ 网络错误: ' + e.message);
        })
        .finally(function() {
            isExpanding = false;
            if ($expandBtn) { $expandBtn.disabled = false; $expandBtn.textContent = '✨ AI 扩写'; }
        });
    }

    function copyExpanded() {
        if (!$expandOutput) return;
        var text = $expandOutput.value.trim();
        if (!text) return;
        copyToClipboard(text);
        showToast('📋 已复制扩写结果');
    }

    // ===== 导入到提示词 =====
    window._aiImportToPrompt = function(source) {
        var tags;
        if (source === 'random-selected') {
            tags = getSelectedTags();
            if (tags.length === 0) { showToast('⚠️ 请先选中标签'); return; }
        } else if (source === 'random-all') {
            tags = [];
            for (var i = 0; i < randomResults.length; i++) {
                var en = randomResults[i].en;
                tags.push(underscoreToSpace ? en.replace(/_/g, ' ') : en);
            }
            if (tags.length === 0) { showToast('⚠️ 请先抽取标签'); return; }
        } else if (source === 'expand') {
            if (!$expandOutput) return;
            tags = $expandOutput.value.trim();
            if (!tags) { showToast('⚠️ 请先进行扩写'); return; }
            // For expand output, it's already a comma-separated string
            appendToPrompt(tags);
            showToast('📥 已导入到正向提示词');
            return;
        }

        var promptText = tags.join(commaSpaceEnabled ? ', ' : ',');
        appendToPrompt(promptText);
        showToast('📥 已导入 ' + tags.length + ' 个标签到正向提示词');
    };

    function appendToPrompt(text) {
        var ta = document.querySelector('#txt2img_prompt textarea');
        if (!ta) ta = document.querySelector('#tab_txt2img textarea');
        if (!ta) return;
        if (window._promptImportMode === 'overwrite') {
            ta.value = text;
        } else {
            var cur = ta.value.trim();
            ta.value = cur ? cur + ', ' + text : text;
        }
        ta.dispatchEvent(new Event('input', { bubbles: true }));
        ta.dispatchEvent(new Event('change', { bubbles: true }));
    }

    // ===== Utility =====
    function copyToClipboard(text) {
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(text).catch(function() {
                fallbackCopy(text);
            });
        } else {
            fallbackCopy(text);
        }
    }

    function fallbackCopy(text) {
        var ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.left = '-9999px';
        document.body.appendChild(ta);
        ta.select();
        try { document.execCommand('copy'); } catch(e) {}
        document.body.removeChild(ta);
    }

    function showToast(msg) {
        if (!$toast) return;
        $toast.textContent = msg;
        $toast.style.display = 'block';
        clearTimeout($toast._timeout);
        $toast._timeout = setTimeout(function() {
            $toast.style.display = 'none';
        }, 2500);
    }

    // ===== Init on DOM ready =====
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
    // 后备：如果 init() 因 DOM 未就绪而失败，window.load 时重试
    window.addEventListener('load', function() {
        if (!initialized) init();
    });
})();
