/**
 * ComfyUI Web Extension — sd-webui-prompt-all-in-one
 * 
 * WeiLin 兼容模式：
 * - beforeRegisterNodeDef 拦截 PromptBuilder 节点
 * - 节点按钮 → 内嵌可拖拽面板（iframe 加载 FastAPI Web UI）
 * - postMessage 桥接实现节点 ↔ 编辑器双向数据同步
 * - 浮动按钮 + Ctrl+Alt 快捷键
 */
(function() {

// ===== 防止重复注册 =====
if (window._paiRegistered) return;
window._paiRegistered = true;

const API_PORT = 17861;
const FALLBACK_PORT = 17860;
const VERSION = '2.0.0';

let _apiUrl = null;
let _app = null;

// ===== 全局 UI 管理器状态 =====
let _panelEl = null;       // 面板容器
let _iframeEl = null;      // iframe 元素
let _headerEl = null;      // 拖拽标题栏
let _overlayEl = null;     // 背景遮罩
let _panelVisible = false;
let _dragState = null;
let _resizeState = null;
let _currentNodeData = null; // { positiveWidget, negativeWidget, node }

// postMessage bridge: 当前连接到哪个 iframe
let _bridgeWindow = null;
let _bridgeOrigin = null;  // 由 sendToIframe 动态获取，确保使用正确的 API origin

function getBridgeOrigin() {
    return _apiUrl || ("http://127.0.0.1:" + API_PORT);
}

function log(msg) { console.log("[PromptAllInOne] " + msg); }

// ===== WeiLin 风格 waitForApp =====
function waitForApp(callback, maxAttempts) {
    maxAttempts = maxAttempts || 50;
    var attempts = 0;
    var check = function() {
        attempts++;
        var a = (window.comfyAPI && window.comfyAPI.app && window.comfyAPI.app.app) || window.app || window.comfyApp;
        if (a) { _app = a; callback(a); }
        else if (attempts < maxAttempts) { setTimeout(check, 100); }
        else { log("ERROR: failed to find app after " + maxAttempts + " attempts"); }
    };
    check();
}

// ===== API 检测 =====
function detectApi() {
    var ports = [API_PORT, FALLBACK_PORT];
    var i = 0;
    function next() {
        if (i >= ports.length) return Promise.resolve(null);
        var port = ports[i++];
        return fetch("http://127.0.0.1:" + port + "/api/health")
            .then(function(r) { if (r.ok) { _apiUrl = "http://127.0.0.1:" + port; return _apiUrl; } return next(); })
            .catch(function() { return next(); });
    }
    return next();
}

async function detectWithRetry(maxRetries) {
    maxRetries = maxRetries || 30;
    for (var i = 0; i < maxRetries; i++) {
        var url = await detectApi();
        if (url) return url;
        await new Promise(function(r) { setTimeout(r, 2000); });
    }
    return null;
}

// ===== 获取 API URL（带缓存） =====
function getApiUrl() {
    return _apiUrl || ("http://127.0.0.1:" + API_PORT);
}

// ===== 创建内嵌面板 =====
function createPanel() {
    if (_panelEl) return;

    // 遮罩层
    _overlayEl = document.createElement("div");
    _overlayEl.id = "pai-overlay";
    _overlayEl.style.cssText = [
        "display:none",
        "position:fixed;top:0;left:0;width:100%;height:100%",
        "background:rgba(0,0,0,.45);z-index:99990",
        "transition:opacity .2s"
    ].join(";");
    _overlayEl.addEventListener("click", function(e) {
        if (e.target === _overlayEl) hidePanel();
    });
    document.body.appendChild(_overlayEl);

    // 面板容器
    _panelEl = document.createElement("div");
    _panelEl.id = "pai-panel";
    _panelEl.style.cssText = [
        "display:none",
        "position:fixed;top:5%;left:5%;width:90%;height:85%",
        "z-index:99991",
        "border-radius:10px;overflow:hidden",
        "box-shadow:0 8px 40px rgba(0,0,0,.55)",
        "background:#1e1e1e",
        "flex-direction:column",
        "min-width:480px;min-height:320px"
    ].join(";");
    
    // 标题栏
    _headerEl = document.createElement("div");
    _headerEl.id = "pai-header";
    _headerEl.style.cssText = [
        "display:flex;align-items:center;justify-content:space-between",
        "padding:8px 14px;background:#2a2a2a;color:#e0e0e0",
        "font-size:13px;font-weight:500;cursor:move;user-select:none",
        "border-bottom:1px solid #333;flex-shrink:0"
    ].join(";");
    _headerEl.innerHTML = [
        '<span style="display:flex;align-items:center;gap:6px">',
        '  <span style="font-size:16px">🎨</span>',
        '  <span>提示词工作台</span>',
        '  <small style="color:#888;font-size:11px;margin-left:4px">v' + VERSION + '</small>',
        '</span>',
        '<span style="display:flex;gap:6px;align-items:center">',
        '  <button id="pai-btn-popout" title="在浏览器中打开" style="background:none;border:none;color:#aaa;cursor:pointer;font-size:15px;padding:4px 8px;border-radius:4px">🔗</button>',
        '  <button id="pai-btn-min" title="最小化" style="background:none;border:none;color:#aaa;cursor:pointer;font-size:15px;padding:4px 8px;border-radius:4px">─</button>',
        '  <button id="pai-btn-close" title="关闭" style="background:none;border:none;color:#e74c3c;cursor:pointer;font-size:16px;padding:4px 8px;border-radius:4px;font-weight:700">✕</button>',
        '</span>'
    ].join('');
    
    // 标题栏事件
    _headerEl.addEventListener("mousedown", startDrag);
    
    // iframe
    _iframeEl = document.createElement("iframe");
    _iframeEl.id = "pai-iframe";
    _iframeEl.style.cssText = [
        "flex:1;border:none;width:100%;background:#1a1a1a"
    ].join(";");
    _iframeEl.setAttribute("sandbox", "allow-scripts allow-forms allow-same-origin allow-popups");
    _iframeEl.setAttribute("allow", "clipboard-read;clipboard-write");
    
    // 调整大小手柄
    var resizeHandle = document.createElement("div");
    resizeHandle.style.cssText = [
        "position:absolute;bottom:0;right:0;width:16px;height:16px",
        "cursor:nwse-resize;z-index:10"
    ].join(";");
    resizeHandle.addEventListener("mousedown", startResize);
    
    _panelEl.appendChild(_headerEl);
    _panelEl.appendChild(_iframeEl);
    _panelEl.appendChild(resizeHandle);
    document.body.appendChild(_panelEl);
    
    // 按钮事件
    document.getElementById("pai-btn-close").addEventListener("click", function(e) {
        e.stopPropagation();
        hidePanel();
    });
    document.getElementById("pai-btn-min").addEventListener("click", function(e) {
        e.stopPropagation();
        hidePanel();
    });
    document.getElementById("pai-btn-popout").addEventListener("click", function(e) {
        e.stopPropagation();
        popoutWindow();
    });
}

// ===== 拖拽面板 =====
function startDrag(e) {
    if (e.target.tagName === "BUTTON") return;
    _dragState = {
        sx: e.clientX - _panelEl.offsetLeft,
        sy: e.clientY - _panelEl.offsetTop
    };
    e.preventDefault();
}

function onMouseMove(e) {
    if (_dragState) {
        var x = Math.max(0, Math.min(e.clientX - _dragState.sx, window.innerWidth - 100));
        var y = Math.max(0, Math.min(e.clientY - _dragState.sy, window.innerHeight - 40));
        _panelEl.style.left = x + "px";
        _panelEl.style.top = y + "px";
        _panelEl.style.right = "auto";
        _panelEl.style.bottom = "auto";
    }
    if (_resizeState) {
        var w = Math.max(480, e.clientX - _resizeState.sx);
        var h = Math.max(320, e.clientY - _resizeState.sy);
        _panelEl.style.width = w + "px";
        _panelEl.style.height = h + "px";
    }
}

function onMouseUp() {
    _dragState = null;
    _resizeState = null;
}

function startResize(e) {
    _resizeState = {
        sx: _panelEl.getBoundingClientRect().left,
        sy: _panelEl.getBoundingClientRect().top
    };
    e.stopPropagation();
    e.preventDefault();
}

window.addEventListener("mousemove", onMouseMove);
window.addEventListener("mouseup", onMouseUp);

// ===== 面板显示/隐藏 =====
let _iframeLoaded = false;

function showPanel(nodeData) {
    if (!_panelEl) createPanel();
    
    _currentNodeData = nodeData;
    _panelVisible = true;
    
    // 只在首次打开时加载 iframe，后续复用保留状态
    if (!_iframeLoaded) {
        var url = getApiUrl() + "/?__theme=dark&embedded=1&v=" + VERSION;
        _iframeEl.src = url;
        
        // 监听 iframe 加载完成，建立 postMessage 桥接
        _iframeEl.onload = function() {
            _iframeLoaded = true;
            _bridgeWindow = _iframeEl.contentWindow;
            // 发送当前提示词到 iframe
            syncPromptToIframe();
        };
    } else {
        // iframe 已加载，直接推送当前节点提示词
        _bridgeWindow = _iframeEl.contentWindow;
        syncPromptToIframe();
    }
    
    _overlayEl.style.display = "block";
    _panelEl.style.display = "flex";
    _panelEl.style.left = "5%";
    _panelEl.style.top = "5%";
    _panelEl.style.width = "90%";
    _panelEl.style.height = "85%";
    
    log("Panel opened");
}

function syncPromptToIframe() {
    if (_currentNodeData && _currentNodeData.positiveWidget) {
        sendToIframe({
            type: 'pai_set_prompt',
            positive: _currentNodeData.positiveWidget.value || '',
            negative: _currentNodeData.negativeWidget ? (_currentNodeData.negativeWidget.value || '') : ''
        });
    }
}

function hidePanel() {
    _panelVisible = false;
    if (_overlayEl) _overlayEl.style.display = "none";
    if (_panelEl) _panelEl.style.display = "none";
    _bridgeWindow = null;
    log("Panel hidden");
}

function togglePanel(nodeData) {
    if (_panelVisible && _panelEl && _panelEl.style.display !== "none") {
        hidePanel();
    } else {
        showPanel(nodeData);
    }
}

function popoutWindow() {
    var url = getApiUrl() + "/?__theme=dark&v=" + VERSION;
    var w = window.open(url, "PromptWorkbench", "width=1400,height=900");
    if (w) {
        hidePanel();
        // 新窗口也建立 postMessage 桥接
        _bridgeWindow = w;
    }
}

// ===== postMessage 桥接 =====
function sendToIframe(data) {
    if (_bridgeWindow) {
        try {
            var targetOrigin = _bridgeOrigin || getBridgeOrigin();
            _bridgeWindow.postMessage(data, targetOrigin);
        } catch(e) {
            // 跨域等错误静默处理
        }
    }
}

// 接收来自 iframe 的消息
window.addEventListener("message", function(event) {
    // 安全检查：验证消息来源
    if (!_bridgeWindow) return;
    if (event.source !== _bridgeWindow && (!_iframeEl || event.source !== _iframeEl.contentWindow)) return;
    
    // 验证 origin：必须是我们的 API 服务器或同源
    var expectedOrigin = getBridgeOrigin();
    if (event.origin !== expectedOrigin && 
        event.origin !== "http://127.0.0.1:" + API_PORT &&
        event.origin !== "http://127.0.0.1:" + FALLBACK_PORT &&
        event.origin !== "http://localhost:" + API_PORT &&
        event.origin !== "http://localhost:" + FALLBACK_PORT &&
        event.origin !== window.location.origin) {
        return;
    }
    
    var data = event.data;
    if (!data || !data.type) return;
    
    if (data.type === 'pai_update_prompt') {
        // iframe 发来更新的提示词
        var pos = data.positive || '';
        var neg = data.negative || '';
        updateNodePrompt(pos, neg);
    } else if (data.type === 'pai_ready') {
        // iframe 加载完成
        log("iframe ready signal received");
        if (_currentNodeData && _currentNodeData.positiveWidget) {
            sendToIframe({
                type: 'pai_set_prompt',
                positive: _currentNodeData.positiveWidget.value || '',
                negative: _currentNodeData.negativeWidget ? (_currentNodeData.negativeWidget.value || '') : ''
            });
        }
    }
});

// ===== 更新节点提示词 =====
function updateNodePrompt(positive, negative) {
    if (!_currentNodeData) return;
    
    var graph = _app.graph;
    if (!graph) return;
    
    var changed = false;
    
    // 更新当前连接的节点
    if (_currentNodeData.positiveWidget && positive !== undefined) {
        var pw = _currentNodeData.positiveWidget;
        if (pw.value !== positive) {
            pw.value = positive;
            if (pw.element) pw.element.value = positive;
            changed = true;
        }
    }
    if (_currentNodeData.negativeWidget && negative !== undefined) {
        var nw = _currentNodeData.negativeWidget;
        if (nw.value !== negative) {
            nw.value = negative;
            if (nw.element) nw.element.value = negative;
            changed = true;
        }
    }
    
    // 同时更新图中所有 PromptBuilder 节点
    if (graph && graph.nodes) {
        for (var i = 0; i < graph.nodes.length; i++) {
            var n = graph.nodes[i];
            if (n.type !== "PromptBuilder") continue;
            if (n === _currentNodeData.node) continue; // 已更新
            
            var pw2 = null, nw2 = null;
            for (var j = 0; j < n.widgets.length; j++) {
                if (n.widgets[j].name === "positive_prompt") pw2 = n.widgets[j];
                if (n.widgets[j].name === "negative_prompt") nw2 = n.widgets[j];
            }
            if (pw2 && positive !== undefined && pw2.value !== positive) {
                pw2.value = positive;
                if (pw2.element) pw2.element.value = positive;
                changed = true;
            }
            if (nw2 && negative !== undefined && nw2.value !== negative) {
                nw2.value = negative;
                if (nw2.element) nw2.element.value = negative;
                changed = true;
            }
        }
    }
    
    if (changed) {
        graph.setDirtyCanvas(true, true);
    }
}

// ===== 浮动按钮 =====
function createFloatingButton() {
    var btn = document.createElement("button");
    btn.id = "pai-float-btn";
    btn.textContent = "🎨";
    btn.title = "提示词工作台 (Ctrl+Alt)";
    btn.style.cssText = [
        "position:fixed;bottom:20px;right:20px;z-index:99999",
        "width:48px;height:48px;border-radius:50%;border:none",
        "background:#6c5ce7;color:#fff;font-size:22px;cursor:pointer",
        "box-shadow:0 4px 16px rgba(108,92,231,.5)",
        "display:flex;align-items:center;justify-content:center",
        "transition:transform .15s,box-shadow .15s"
    ].join(";");
    btn.addEventListener("mouseenter", function() {
        btn.style.transform = "scale(1.1)";
        btn.style.boxShadow = "0 6px 24px rgba(108,92,231,.6)";
    });
    btn.addEventListener("mouseleave", function() {
        btn.style.transform = "scale(1)";
        btn.style.boxShadow = "0 4px 16px rgba(108,92,231,.5)";
    });
    btn.addEventListener("click", function() {
        // 找到当前选中的 PromptBuilder 节点
        var nodeData = findSelectedPromptBuilderNode();
        togglePanel(nodeData);
    });
    document.body.appendChild(btn);
}

// ===== 查找 PromptBuilder 节点 =====
function findSelectedPromptBuilderNode() {
    var graph = _app.graph;
    if (!graph) return null;
    
    // 优先找选中的节点
    for (var i = 0; i < graph.nodes.length; i++) {
        var n = graph.nodes[i];
        if (n.type === "PromptBuilder" && n.isSelected && n.isSelected()) {
            var pw = null, nw = null;
            for (var j = 0; j < n.widgets.length; j++) {
                if (n.widgets[j].name === "positive_prompt") pw = n.widgets[j];
                if (n.widgets[j].name === "negative_prompt") nw = n.widgets[j];
            }
            return { node: n, positiveWidget: pw, negativeWidget: nw };
        }
    }
    // 没有选中节点时，返回第一个 PromptBuilder
    for (var i = 0; i < graph.nodes.length; i++) {
        var n = graph.nodes[i];
        if (n.type === "PromptBuilder") {
            var pw = null, nw = null;
            for (var j = 0; j < n.widgets.length; j++) {
                if (n.widgets[j].name === "positive_prompt") pw = n.widgets[j];
                if (n.widgets[j].name === "negative_prompt") nw = n.widgets[j];
            }
            return { node: n, positiveWidget: pw, negativeWidget: nw };
        }
    }
    return null;
}

// ===== 快捷键 =====
function setupHotkey() {
    window.addEventListener("keydown", function(e) {
        if (e.ctrlKey && e.altKey && !e.repeat) {
            var t = e.target.tagName;
            if (t === "INPUT" || t === "TEXTAREA" || e.target.isContentEditable) return;
            e.preventDefault();
            var nodeData = findSelectedPromptBuilderNode();
            togglePanel(nodeData);
        }
    });
}

// ===== 轮询同步（兼容旧版 HTTP 同步） =====
var _pollTimer = null;
var _lastUpdateTs = 0;

function startPolling() {
    if (_pollTimer) return;
    _pollTimer = setInterval(function() {
        if (!_apiUrl) return;
        fetch(_apiUrl + "/api/live-prompt?since=" + _lastUpdateTs)
            .then(function(r) { return r.json(); })
            .then(function(d) {
                if (d.updated_at && d.updated_at > _lastUpdateTs) {
                    _lastUpdateTs = d.updated_at;
                    var pos = d.positive || "";
                    var neg = d.negative || "";
                    var graph = _app.graph;
                    if (!graph) return;
                    var changed = false;
                    for (var j = 0; j < graph.nodes.length; j++) {
                        var n = graph.nodes[j];
                        if (n.type !== "PromptBuilder") continue;
                        var pw = null, nw = null;
                        for (var k = 0; k < n.widgets.length; k++) {
                            if (n.widgets[k].name === "positive_prompt") pw = n.widgets[k];
                            if (n.widgets[k].name === "negative_prompt") nw = n.widgets[k];
                        }
                        if (pw && pos !== undefined && pw.value !== pos) { pw.value = pos; if (pw.element) pw.element.value = pos; changed = true; }
                        if (nw && neg !== undefined && nw.value !== neg) { nw.value = neg; if (nw.element) nw.element.value = neg; changed = true; }
                    }
                    if (changed) graph.setDirtyCanvas(true, true);
                }
            }).catch(function() {});
    }, 2000);
}

// ===== 隐藏 widget（WeiLin 风格） =====
function hideWidgetForGood(node, widget) {
    if (!widget) return;
    widget.origType = widget.type;
    widget.origComputeSize = widget.computeSize;
    widget.origSerializeValue = widget.serializeValue;
    widget.computeSize = function() { return [0, -4]; };
    widget.type = "converted-widget-pai";
    if (widget.element) {
        widget.element.style.display = 'none';
    }
    widget.serializeValue = function() { return widget.value; };
    if (widget.linkedWidgets) {
        for (var i = 0; i < widget.linkedWidgets.length; i++) {
            hideWidgetForGood(node, widget.linkedWidgets[i]);
        }
    }
}

// ===== 主入口 =====
waitForApp(function(app) {
    
    // 检测 API 并初始化
    detectWithRetry(30).then(function(apiUrl) {
        if (apiUrl) {
            createFloatingButton();
            setupHotkey();
            startPolling();
            log("Ready — API: " + apiUrl + " | Float: OK | Hotkey: Ctrl+Alt | Poll: 2s");
        } else {
            log("WARNING: API not detected after retries. Float button + hotkey still available.");
            createFloatingButton();
            setupHotkey();
        }
    });
    
    app.registerExtension({
        name: "PromptAllInOne",
        
        async setup() {
            log("Extension setup complete");
        },
        
        async beforeRegisterNodeDef(nodeType, nodeData, app) {
            // 只处理 PromptBuilder 节点
            if (nodeData.name !== "PromptBuilder") return;
            
            log("Intercepting PromptBuilder node...");
            
            var onNodeCreated = nodeType.prototype.onNodeCreated;
            nodeType.prototype.onNodeCreated = function() {
                var r = onNodeCreated ? onNodeCreated.apply(this, arguments) : undefined;
                
                var self = this;
                
                // 等待 widget 就绪
                setTimeout(function() {
                    var posWidget = null, negWidget = null;
                    for (var i = 0; i < self.widgets.length; i++) {
                        if (self.widgets[i].name === "positive_prompt") posWidget = self.widgets[i];
                        if (self.widgets[i].name === "negative_prompt") negWidget = self.widgets[i];
                    }
                    
                    if (!posWidget) return;
                    
                    var nodeData = {
                        node: self,
                        positiveWidget: posWidget,
                        negativeWidget: negWidget
                    };
                    
                    // 添加 "打开工作台" 按钮
                    self.addWidget("button", "🎨 打开工作台", "", function() {
                        togglePanel(nodeData);
                    });
                    
                    // 双击节点打开工作台（保留原有行为）
                    var origDblClick = self.onDblClick;
                    self.onDblClick = function(e) {
                        togglePanel(nodeData);
                        if (origDblClick) return origDblClick.call(this, e);
                        return true;
                    };
                    
                    // 节点删除时清理
                    var origOnRemoved = self.onRemoved;
                    self.onRemoved = function() {
                        if (origOnRemoved) origOnRemoved.apply(this);
                        if (_currentNodeData && _currentNodeData.node === self) {
                            _currentNodeData = null;
                        }
                    };
                    
                }, 100);
                
                return r;
            };
            
            // 节点执行后更新 UI
            var onExecuted = nodeType.prototype.onExecuted;
            nodeType.prototype.onExecuted = function(message) {
                onExecuted && onExecuted.apply(this, arguments);
                // 同步到 iframe
                if (_bridgeWindow && _currentNodeData && _currentNodeData.node === this) {
                    var pw = this.widgets.find(function(w) { return w.name === "positive_prompt"; });
                    var nw = this.widgets.find(function(w) { return w.name === "negative_prompt"; });
                    sendToIframe({
                        type: 'pai_set_prompt',
                        positive: pw ? pw.value : '',
                        negative: nw ? nw.value : ''
                    });
                }
            };
        }
    });
    
    log("Extension registered via waitForApp");
});

})();
