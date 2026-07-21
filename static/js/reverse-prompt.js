/**
 * 图片提示词反推 (Image Prompt Reverse Engineering)
 * 上传图片 → EVA02 ONNX 模型分析 → 分类标签文本框
 */
(function() {
    'use strict';

    var initialized = false;
    var currentResults = null;
    var imageFile = null;
    var isAnalyzing = false;

    // 分类配置：key 对应 API 返回字段，label 为中文名
    var CATEGORIES = [
        { key: 'characters',  label: '👤 角色' },
        { key: 'background',  label: '🏞️ 背景' },
        { key: 'clothing',    label: '👗 服装' },
        { key: 'pose',        label: '🧍 姿势' },
        { key: 'expression',  label: '😊 表情' },
        { key: 'general',     label: '🏷️ 通用' },
        { key: 'rating',      label: '🔞 分级' },
    ];

    // DOM refs
    var $zone, $fileInput, $previewWrap, $previewImg;
    var $analyzeBtn, $clearBtn, $importBtn, $copyBtn, $importModeRv;
    var $threshSlider, $threshVal, $charThreshSlider, $charThreshVal;
    var $status, $modelStatus;
    var $results, $resultsTextarea;
    var $toast;

    function init() {
        if (initialized) return;
        initialized = true;

        $zone = document.getElementById('rv-upload-zone');
        $fileInput = document.getElementById('rv-file-input');
        $previewWrap = document.getElementById('rv-preview-wrap');
        $previewImg = document.getElementById('rv-preview-img');
        $analyzeBtn = document.getElementById('rv-analyze-btn');
        $clearBtn = document.getElementById('rv-clear-btn');
        $importBtn = document.getElementById('rv-import-btn');
        $importModeRv = document.getElementById('rv-import-mode');
        $copyBtn = document.getElementById('rv-copy-btn');
        $threshSlider = document.getElementById('rv-thresh');
        $threshVal = document.getElementById('rv-thresh-val');
        $charThreshSlider = document.getElementById('rv-char-thresh');
        $charThreshVal = document.getElementById('rv-char-thresh-val');
        $status = document.getElementById('rv-status');
        $modelStatus = document.getElementById('rv-model-status');
        $results = document.getElementById('rv-results');
        $resultsTextarea = document.getElementById('rv-results-textarea');
        $toast = document.getElementById('rv-toast');

        // Slider display
        if ($threshSlider && $threshVal) {
            $threshSlider.addEventListener('input', function() { $threshVal.textContent = this.value; });
        }
        if ($charThreshSlider && $charThreshVal) {
            $charThreshSlider.addEventListener('input', function() { $charThreshVal.textContent = this.value; });
        }

        // Upload zone
        if ($zone) {
            $zone.addEventListener('click', function() { if ($fileInput) $fileInput.click(); });
            $zone.addEventListener('dragover', function(e) { e.preventDefault(); $zone.classList.add('drag-over'); });
            $zone.addEventListener('dragleave', function(e) { e.preventDefault(); $zone.classList.remove('drag-over'); });
            $zone.addEventListener('drop', function(e) {
                e.preventDefault(); $zone.classList.remove('drag-over');
                var files = e.dataTransfer.files;
                if (files && files.length > 0) handleFile(files[0]);
            });
        }
        if ($fileInput) {
            $fileInput.addEventListener('change', function() {
                if (this.files && this.files.length > 0) handleFile(this.files[0]);
            });
        }

        // Buttons
        if ($analyzeBtn) $analyzeBtn.addEventListener('click', doAnalyze);
        if ($clearBtn) $clearBtn.addEventListener('click', clearAll);
        if ($importBtn) $importBtn.addEventListener('click', importToPrompt);
        if ($copyBtn) $copyBtn.addEventListener('click', copyAllTags);

        checkModelStatus();
    }

    function handleFile(file) {
        var validTypes = ['image/png', 'image/jpeg', 'image/webp', 'image/gif', 'image/bmp'];
        if (validTypes.indexOf(file.type) === -1 && !file.type.startsWith('image/')) {
            setStatus('不支持的图片格式，请上传 PNG/JPEG/WebP/GIF/BMP', 'error'); return;
        }
        if (file.size > 20 * 1024 * 1024) {
            setStatus('图片过大（' + (file.size/1024/1024).toFixed(1) + 'MB），最大 20MB', 'error'); return;
        }
        imageFile = file;
        var reader = new FileReader();
        reader.onload = function(e) {
            if ($previewImg) $previewImg.src = e.target.result;
            if ($previewWrap) $previewWrap.style.display = 'block';
        };
        reader.readAsDataURL(file);
        if ($analyzeBtn) $analyzeBtn.disabled = false;
        if ($clearBtn) $clearBtn.style.display = 'inline-block';
        setStatus('图片已加载：' + file.name + ' (' + formatSize(file.size) + ')  — 点击「分析图片」', 'success');
    }

    function doAnalyze() {
        if (isAnalyzing) return;
        if (!imageFile) { setStatus('请先上传图片', 'error'); return; }
        isAnalyzing = true;
        if ($analyzeBtn) { $analyzeBtn.disabled = true; $analyzeBtn.textContent = '分析中...'; }
        if ($results) $results.style.display = 'none';
        setStatus('正在分析图片，模型推理中...', '');

        var formData = new FormData();
        formData.append('file', imageFile);
        formData.append('threshold', $threshSlider ? $threshSlider.value : '0.35');
        formData.append('character_threshold', $charThreshSlider ? $charThreshSlider.value : '0.85');
        formData.append('max_tags', '9999');

        fetch('/api/reverse-prompt', { method: 'POST', body: formData })
        .then(function(r) { return r.json(); })
        .then(function(data) {
            if (data.error) {
                setStatus(data.error, 'error');
                if (data.hint) showToast(data.hint);
                if ($importBtn) $importBtn.style.display = 'none';
                if ($copyBtn) $copyBtn.style.display = 'none';
                return;
            }
            currentResults = data;
            renderResults(data);
            if ($results) $results.style.display = 'block';
            if ($importBtn) $importBtn.style.display = 'inline-block';
            if ($copyBtn) $copyBtn.style.display = 'inline-block';
            var catCounts = [];
            CATEGORIES.forEach(function(c) {
                var tags = data[c.key];
                if (tags && tags.length > 0) catCounts.push(c.label + '×' + tags.length);
            });
            setStatus('检测到 ' + data.tag_count + ' 个标签（' + catCounts.join(' / ') + '）', 'success');
            showToast('检测到 ' + data.tag_count + ' 个标签');
        })
        .catch(function(e) {
            setStatus('网络错误: ' + e.message, 'error');
            showToast('请求失败: ' + e.message);
        })
        .finally(function() {
            isAnalyzing = false;
            if ($analyzeBtn) { $analyzeBtn.disabled = false; $analyzeBtn.textContent = '分析图片'; }
        });
    }

    function renderResults(data) {
        if (!$resultsTextarea) return;
        var lines = [];

        CATEGORIES.forEach(function(cat) {
            var tags = data[cat.key];
            if (!tags || tags.length === 0) return;
            // 类别标题（中文）
            lines.push('【' + cat.label + '】');
            // 标签列表：英文名 (置信度%)
            var tagStrs = [];
            for (var i = 0; i < tags.length; i++) {
                var t = tags[i];
                var name = t.tag.replace(/_/g, ' ');
                var pct = Math.round(t.confidence * 100);
                var zh = t.name_zh ? ' [' + t.name_zh + ']' : '';
                tagStrs.push(name + ' (' + pct + '%' + zh + ')');
            }
            lines.push(tagStrs.join(', '));
            lines.push(''); // 空行分隔
        });

        $resultsTextarea.value = lines.join('\n');
    }

    function importToPrompt() {
        if (!currentResults || !currentResults.all_tags_string) {
            showToast('没有可导入的标签'); return;
        }
        var commaSpace = true;
        try { if (typeof window._ts_getCommaSpace === 'function') commaSpace = window._ts_getCommaSpace(); } catch(e) {}
        var tags = currentResults.all_tags_string;
        if (!commaSpace) tags = tags.replace(/, /g, ',');
        appendToPrompt(tags);
        showToast('已导入 ' + currentResults.tag_count + ' 个标签');
    }

    function copyAllTags() {
        if (!$resultsTextarea || !$resultsTextarea.value) {
            showToast('没有可复制的标签'); return;
        }
        copyToClipboard($resultsTextarea.value);
        showToast('已复制全部标签（含分类和置信度）');
    }

    function clearAll() {
        imageFile = null; currentResults = null;
        if ($fileInput) $fileInput.value = '';
        if ($previewWrap) $previewWrap.style.display = 'none';
        if ($previewImg) $previewImg.src = '';
        if ($analyzeBtn) { $analyzeBtn.disabled = true; $analyzeBtn.textContent = '分析图片'; }
        if ($clearBtn) $clearBtn.style.display = 'none';
        if ($importBtn) $importBtn.style.display = 'none';
        if ($copyBtn) $copyBtn.style.display = 'none';
        if ($results) $results.style.display = 'none';
        if ($resultsTextarea) $resultsTextarea.value = '';
        setStatus('', '');
    }

    function checkModelStatus() {
        if (!$modelStatus) return;
        $modelStatus.textContent = '检查中...';
        $modelStatus.style.color = 'var(--ts-text-muted)';
        fetch('/api/reverse-prompt/status')
            .then(function(r) { return r.json(); })
            .then(function(data) {
                $modelStatus.textContent = data.model_ready ? '模型就绪' : '模型未安装';
                $modelStatus.style.color = data.model_ready ? '#27ae60' : '#e67e22';
            })
            .catch(function() {
                $modelStatus.textContent = '检查失败';
                $modelStatus.style.color = '#e74c3c';
            });
    }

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

    function setStatus(msg, cls) {
        if (!$status) return;
        $status.textContent = msg;
        $status.className = 'rv-status' + (cls ? ' ' + cls : '');
    }

    function showToast(msg) {
        if (!$toast) return;
        $toast.textContent = msg; $toast.style.display = 'block';
        clearTimeout($toast._timeout);
        $toast._timeout = setTimeout(function() { $toast.style.display = 'none'; }, 3000);
    }

    function copyToClipboard(text) {
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(text).catch(function() { fallbackCopy(text); });
        } else { fallbackCopy(text); }
    }
    function fallbackCopy(text) {
        var ta = document.createElement('textarea');
        ta.value = text; ta.style.position = 'fixed'; ta.style.left = '-9999px';
        document.body.appendChild(ta); ta.select();
        try { document.execCommand('copy'); } catch(e) {}
        document.body.removeChild(ta);
    }

    function formatSize(bytes) {
        if (bytes < 1024) return bytes + ' B';
        if (bytes < 1024*1024) return (bytes/1024).toFixed(1) + ' KB';
        return (bytes/(1024*1024)).toFixed(1) + ' MB';
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else { init(); }
})();
