"""
ComfyUI Custom Node: sd-webui-prompt-all-in-one
=================================================
- 后台启动 FastAPI 服务（独立 API，端口 17861）
- Web 扩展（菜单按钮打开提示词工作台）
- PromptBuilder 节点（输出正/反向提示词文本）

独立运行：启动.bat 直接启动 app.py（端口 17860）
"""

import os
import sys
import threading
import subprocess
import logging

NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}
WEB_DIRECTORY = "web"

# ComfyUI 2.x 兼容：注册 web 扩展目录
try:
    import nodes
    custom_node_dir = os.path.dirname(os.path.realpath(__file__))
    web_js_dir = os.path.join(custom_node_dir, "web")
    if hasattr(nodes, 'EXTENSION_WEB_DIRS'):
        nodes.EXTENSION_WEB_DIRS["ComfyUI-prompt-helper"] = web_js_dir
except ImportError:
    pass

_api_port = 17861
_api_proc = None
logger = logging.getLogger("PromptAllInOne")


def _start_api_server():
    """后台启动 FastAPI 服务"""
    global _api_proc
    if _api_proc and _api_proc.poll() is None:
        return  # 已在运行

    base_dir = os.path.dirname(os.path.abspath(__file__))
    env = os.environ.copy()
    env["APP_PORT"] = str(_api_port)

    _api_proc = subprocess.Popen(
        [sys.executable, os.path.join(base_dir, "app.py")],
        env=env, cwd=base_dir,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    logger.info(f"API server started on port {_api_port} (pid={_api_proc.pid})")


class PromptBuilder:
    """提示词构建器 — 点击「🎨 打开工作台」按钮呼出内嵌提示词工作台"""

    OUTPUT_NODE = True

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "positive_prompt": ("STRING", {
                    "multiline": True, "default": "",
                    "placeholder": "正向提示词..."
                }),
                "negative_prompt": ("STRING", {
                    "multiline": True,
                    "default": "lowres, bad anatomy, bad hands, error",
                    "placeholder": "反向提示词..."
                }),
            },
        }

    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("positive", "negative")
    FUNCTION = "build"
    CATEGORY = "prompt"
    OUTPUT_TOOLTIPS = ("正向提示词文本", "反向提示词文本")

    def build(self, positive_prompt, negative_prompt):
        return (positive_prompt.strip(), negative_prompt.strip())


NODE_CLASS_MAPPINGS["PromptBuilder"] = PromptBuilder
NODE_DISPLAY_NAME_MAPPINGS["PromptBuilder"] = "🎨 提示词构建器 (All-in-One)"

# ComfyUI 启动时自动启动后台 API
try:
    import comfy.utils

    # 尝试复用 ComfyUI 内置的 WD14 模型
    try:
        from . import reverse_prompt
        model_path, tags_path = reverse_prompt._find_comfyui_wd14_model()
        if model_path:
            reverse_prompt.set_model_paths(model_path, tags_path)
            logger.info(f"Reusing ComfyUI WD14 model: {model_path}")
        else:
            logger.info("WD14 model not found in ComfyUI, will download on first use")
    except Exception as e:
        logger.warning(f"WD14 model detection skipped: {e}")

    _start_api_server()
except ImportError:
    pass

print(f"[OK] sd-webui-prompt-all-in-one loaded (API port: {_api_port})")
